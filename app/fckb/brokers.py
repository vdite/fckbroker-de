"""The allowlist: shipped candidates plus your own entries, and approvals.

An approval is bound to a fingerprint of the name, email and form address. If one of them changes
(new list, edited entry), the old approval no longer counts and has to be given again. In the form address only
scheme and host ignore case; a different path or query is a different address.
"""

import hashlib
import json
import os
import re
import secrets
from pathlib import Path

from . import deadlines

DEFAULT_LIST = Path(__file__).resolve().parent.parent / 'data' / 'brokers_de.json'

TIERS = {
    'de': 'Deutschland',
    'eu': 'EU / international (DE-Bezug möglich, nicht einzeln belegt)',
    'plattform': 'Plattformen (kein Datenbroker; Konto-Nebenwirkungen beachten)',
    'eigene': 'Eigene Einträge',
}
CATEGORIES = {'adresshandel': 'Adresshandel', 'personensuche': 'Personensuche', 'adtech': 'Werbetechnik', 'b2b-kontaktdaten': 'B2B-Kontaktdaten',
              'marketing': 'Marketing', 'plattform': 'Plattform', 'eigene': 'Eigener Eintrag'}

EMAIL = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$')


def https_url(value):
    url = str(value or '').strip()
    return url if re.match(r'^https://[^\s"<>]+$', url) else ''


def valid(entry):
    """An entry is usable if it has a name and a valid email address or an https form."""
    email = str(entry.get('email') or '').strip()
    return bool(str(entry.get('name') or '').strip()) and (bool(EMAIL.match(email)) or bool(https_url(entry.get('form_url')))) and (not email or bool(EMAIL.match(email)))


def url_key(value):
    """A form address for comparison: scheme and host ignore upper/lower case, path, query and fragment do not."""
    url = str(value or '').strip()
    found = re.match(r'^([A-Za-z][A-Za-z0-9+.-]*://)([^/?#]*)(.*)$', url, re.S)
    if not found:
        return url
    scheme, netloc, rest = found.groups()
    userinfo, at, hostport = netloc.rpartition('@')
    return scheme.lower() + userinfo + at + hostport.lower() + rest


def fingerprint(entry):
    raw = '\n'.join((str(entry.get('name') or '').strip().lower(), str(entry.get('email') or '').strip().lower(), url_key(entry.get('form_url'))))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def legacy_fingerprint(entry):
    """Up to version 0.2.4 the whole form address was lowercased, so /Privacy and /privacy counted as the same."""
    raw = '\n'.join(str(entry.get(k) or '').strip().lower() for k in ('name', 'email', 'form_url'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def upgrade_fingerprints(state, listed):
    """One-time move to the case-sensitive fingerprint. An approval or draft keeps its validity only if the address
    stored with it is exactly the current one; a mere change in case (/Privacy -> /privacy) now resets it."""
    for broker_id, found in state.get('approvals', {}).items():
        b = listed.get(broker_id)
        if (b and found.get('fingerprint') == legacy_fingerprint(b) and found.get('email', '') == b['email']
                and found.get('form_url', '') == b['form_url']):
            found['fingerprint'] = b['fingerprint']
    for r in state.get('requests', {}).values():
        b = listed.get(r.get('broker_id'))
        if (b and r.get('fingerprint') == legacy_fingerprint(b) and r.get('to_email', '') == b['email']
                and r.get('form_url', '') == b['form_url']):
            r['fingerprint'] = b['fingerprint']


def load_list(path=None):
    path = Path(path or os.environ.get('FCKB_BROKERS') or DEFAULT_LIST)
    data = json.loads(path.read_text(encoding='utf-8'))
    return data


def all_brokers(state, path=None):
    """Shipped list + your own entries; invalid entries are dropped."""
    data = load_list(path)
    entries = [dict(b) for b in data.get('brokers', [])] + [dict(b, tier='eigene', category='eigene') for b in state.get('custom_brokers', [])]
    out = {}
    for b in entries:
        if not valid(b) or b.get('id') in out:
            continue
        b['email'] = str(b.get('email') or '').strip().lower()
        b['form_url'] = https_url(b.get('form_url'))
        b['fingerprint'] = fingerprint(b)
        out[b['id']] = b
    return out


def approval_status(state, broker):
    """'approved', 'changed' (was approved, contact changed since) or 'open'."""
    found = state['approvals'].get(broker['id'])
    if not found:
        return 'open'
    return 'approved' if found.get('fingerprint') == broker['fingerprint'] else 'changed'


def approve(state, broker):
    state['approvals'][broker['id']] = {'fingerprint': broker['fingerprint'], 'email': broker['email'], 'form_url': broker['form_url'],
                                        'at': deadlines.today().isoformat()}


def revoke(state, broker_id):
    state['approvals'].pop(broker_id, None)


def add_custom(state, name, email, form_url, website, note):
    entry = {'id': 'eigen-' + secrets.token_hex(4), 'name': ' '.join(str(name).split())[:200], 'email': str(email or '').strip().lower()[:200],
             'form_url': https_url(form_url)[:500], 'website': https_url(website)[:300], 'note': str(note or '').strip()[:500],
             'evidence': '', 'checked': deadlines.today().isoformat(), 'source': 'von dir ergänzt'}
    if not valid(entry):
        raise ValueError('Ein Eintrag braucht einen Namen und eine gültige E-Mail-Adresse oder ein https-Formular.')
    state['custom_brokers'].append(entry)
    return entry['id']


def remove_custom(state, broker_id):
    state['custom_brokers'] = [b for b in state['custom_brokers'] if b['id'] != broker_id]
    revoke(state, broker_id)
