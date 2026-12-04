"""Local state: a single JSON file in the data directory, written atomically, readable only by the owner."""

import json
import os
import secrets
import threading
from pathlib import Path

LOCK = threading.RLock()


def data_dir():
    path = Path(os.environ.get('FCKB_DATA') or Path.home() / '.fckbroker-de')
    path.mkdir(parents=True, exist_ok=True)
    return path


def empty():
    return {'version': 3, 'profile': None, 'approvals': {}, 'custom_brokers': [], 'requests': {}, 'sent_log': [], 'selfcheck': {}}


MAX_EXTRA_EMAILS = 5


def migrate(state):
    """Version 1 had a single 'email2'; from version 2 on there is a list of up to five further addresses.
    Version 3 compares form addresses case-sensitively in path and query (see brokers.upgrade_fingerprints)."""
    profile = state.get('profile')
    if profile is not None:
        extra = profile.get('emails_extra') or ([profile['email2']] if profile.get('email2') else [])
        profile.pop('email2', None)
        profile['emails_extra'] = extra[:MAX_EXTRA_EMAILS]
    if state.get('version', 1) < 3:
        from . import brokers  # late import: only this step needs the recipient list
        brokers.upgrade_fingerprints(state, brokers.all_brokers(state))
    state['version'] = 3
    return state


def load():
    file = data_dir() / 'state.json'
    if not file.exists():
        return empty()
    state = json.loads(file.read_text(encoding='utf-8'))
    for key, value in empty().items():
        if key != 'version':  # a missing version means the oldest format
            state.setdefault(key, value)
    return migrate(state)


def save(state):
    file = data_dir() / 'state.json'
    temp = file.with_suffix('.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        json.dump(state, out, indent=1, ensure_ascii=False)
    os.replace(temp, file)


def wipe():
    """Delete all local personal data (profile, requests, approvals). The installation secret stays."""
    for name in ('state.json', 'state.tmp'):
        try:
            (data_dir() / name).unlink()
        except FileNotFoundError:
            pass


def secret():
    """Per-installation secret for CSRF tokens. Created on first start."""
    file = data_dir() / 'secret.key'
    if not file.exists():
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as out:
            out.write(secrets.token_hex(32))
    return file.read_text().strip()
