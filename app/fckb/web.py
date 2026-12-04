"""Web interface (standard library only). Basic Auth, CSRF token, strict security headers, no external resources."""

import base64
import hmac
import html
import json
import os
import re
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import VERSION, brokers, cases, deadlines, exposure, letters, mailer, store

STATIC = Path(__file__).resolve().parent / 'static'
MAX_BODY = 64 * 1024
HEADERS = {
    'Content-Security-Policy': "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; form-action 'self'; "
                               "base-uri 'none'; frame-ancestors 'none'",
    'X-Frame-Options': 'DENY',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Cache-Control': 'no-store',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
}


def e(value):
    return html.escape(str(value if value is not None else ''), quote=True)


PLACEHOLDERS = {'bitte-aendern', 'changeme'}
MIN_PASSWORD = 12


def password_problem():
    """Why the configured password cannot be used, or '' if it can."""
    value = mailer.env('FCKB_PASSWORD').strip()
    if not value:
        return 'FCKB_PASSWORD ist nicht gesetzt.'
    if value.lower() in PLACEHOLDERS:
        return 'FCKB_PASSWORD steht noch auf dem Platzhalter aus der Vorlage.'
    if len(value) < MIN_PASSWORD:
        return 'FCKB_PASSWORD ist kürzer als ' + str(MIN_PASSWORD) + ' Zeichen.'
    return ''


def password():
    """The login password, or '' while it is missing, a placeholder or too short: then the UI stays locked."""
    return '' if password_problem() else mailer.env('FCKB_PASSWORD').strip()


def csrf_token():
    return hmac.new(store.secret().encode(), b'csrf-v1', 'sha256').hexdigest()[:40]


class Redirect(Exception):
    def __init__(self, location, flash=''):
        super().__init__(location)
        path, _, anchor = location.partition('#')
        self.location = (path + (('&' if '?' in path else '?') + 'hinweis=' + urllib.parse.quote(flash) if flash else '') +
                         ('#' + anchor if anchor else ''))


def anchor(broker_id):
    return 'b-' + re.sub(r'[^A-Za-z0-9_-]', '-', str(broker_id))


# ---------------------------------------------------------------- HTML building blocks

def layout(title, body, flash='', error=''):
    smtp = mailer.ready()
    nav = ''.join('<a href="' + href + '">' + label + '</a>' for href, label in
                  (('/', 'Übersicht'), ('/exposure', 'Exposure'), ('/profil', 'Profil'), ('/empfaenger', 'Empfänger'), ('/anfragen', 'Anfragen'), ('/daten', 'Daten')))
    mode = ('<span class="mode on">Versand per SMTP: an (einzeln, nach Bestätigung)</span>' if smtp else
            '<span class="mode">Versand: aus. Es entstehen nur Entwürfe, die du selbst verschickst.</span>')
    notes = (('<p class="flash">' + e(flash) + '</p>') if flash else '') + (('<p class="error">' + e(error) + '</p>') if error else '')
    return ('<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>' + e(title) + ' · fckbroker-de</title><link rel="stylesheet" href="/static/style.css"></head><body>'
            '<header><strong>fckbroker-de</strong><nav>' + nav + '</nav>' + mode + '</header><main><h1>' + e(title) + '</h1>' + notes + body +
            '</main><footer>fckbroker-de ' + VERSION + ' · keine Rechtsberatung · „gelöscht“ heißt hier immer: laut Firma</footer>'
            '<script src="/static/app.js"></script></body></html>')


def form(action, inner, cls=''):
    return ('<form method="post" action="' + e(action) + '"' + (' class="' + cls + '"' if cls else '') + '>'
            '<input type="hidden" name="_csrf" value="' + csrf_token() + '">' + inner + '</form>')


def button(action, label, fields=None, cls='', confirm=''):
    hidden = ''.join('<input type="hidden" name="' + e(k) + '" value="' + e(v) + '">' for k, v in (fields or {}).items())
    extra = (' data-confirm="' + e(confirm) + '"') if confirm else ''
    return form(action, hidden + '<button' + (' class="' + cls + '"' if cls else '') + extra + '>' + e(label) + '</button>', 'inline')


def ext_link(url, label=None):
    url = brokers.https_url(url) or (url if str(url).startswith('http://') else '')
    return '<a href="' + e(url) + '" target="_blank" rel="noopener noreferrer">' + e(label or url) + '</a>' if url else '–'


def copy_box(ident, text, rows=8):
    return ('<div class="copy"><textarea id="' + e(ident) + '" rows="' + str(rows) + '" readonly>' + e(text) + '</textarea>'
            '<button type="button" data-copy="' + e(ident) + '">Kopieren</button></div>')


def mailto(to, subject, body):
    q = lambda s: urllib.parse.quote(s.replace('\r\n', '\n').replace('\n', '\r\n'), safe='')
    return 'mailto:' + urllib.parse.quote(to, safe='@') + '?subject=' + q(subject) + '&body=' + q(body)


def badge(text, cls=''):
    return '<span class="badge ' + cls + '">' + e(text) + '</span>'


# ---------------------------------------------------------------- Pages

def page_home(state, query):
    reqs = list(state['requests'].values())
    listed = brokers.all_brokers(state)
    approved = sum(1 for b in listed.values() if brokers.approval_status(state, b) == 'approved')
    changed = [b for b in listed.values() if brokers.approval_status(state, b) == 'changed']
    late = [r for r in reqs if cases.overdue(r)]
    counts = {}
    for r in reqs:
        counts[r['status']] = counts.get(r['status'], 0) + 1
    steps = [
        ('Profil ausfüllen', bool(state.get('profile')), '/profil'),
        ('Empfänger einzeln prüfen und freigeben', approved > 0, '/empfaenger'),
        ('Anfrage erstellen, Vorschau prüfen, selbst senden', any(r['status'] != 'entwurf' for r in reqs), '/empfaenger'),
        ('Antworten eintragen, nach Fristablauf erinnern', any(r['status'] in cases.CLOSED for r in reqs), '/anfragen'),
    ]
    body = exposure_box(state, link=True)
    body += '<ol class="steps">' + ''.join('<li class="' + ('done' if ok else '') + '"><a href="' + href + '">' + e(text) + '</a></li>' for text, ok, href in steps) + '</ol>'
    body += '<div class="cards">'
    body += '<div class="card"><b>' + str(approved) + '</b> von ' + str(len(listed)) + ' Empfängern freigegeben</div>'
    body += '<div class="card"><b>' + str(len(reqs)) + '</b> Anfragen</div>'
    body += '<div class="card ' + ('warn' if late else '') + '"><b>' + str(len(late)) + '</b> mit abgelaufener Frist</div></div>'
    if changed:
        body += '<p class="error">Bei ' + str(len(changed)) + ' Empfängern haben sich Kontaktdaten seit deiner Freigabe geändert: ' + \
                e(', '.join(b['name'] for b in changed)) + '. Die Freigabe gilt nicht mehr; bitte neu prüfen.</p>'
    if counts:
        body += '<h2>Stand</h2><ul>' + ''.join('<li>' + e(cases.STATUS[k]) + ': ' + str(v) + '</li>' for k, v in sorted(counts.items())) + '</ul>'
    if late:
        body += '<h2>Frist abgelaufen</h2><ul>' + ''.join('<li><a href="/anfrage/' + e(r['ref']) + '">' + e(r['broker_name']) + '</a>, Frist war ' +
                                                         e(letters.german_date(r['due_on'])) + '</li>' for r in late) + '</ul>'
    body += ('<h2>Wichtig</h2><ul class="small">'
             '<li>Jede Anfrage verrät dem Empfänger deinen Namen und deine E-Mail-Adresse. Eine Firma, die bisher nichts über dich hatte, '
             'hat danach diese Angaben. Schreib deshalb nur an Firmen, bei denen das das Risiko wert ist.</li>'
             '<li>„Gelöscht“ oder „keine Daten“ ist eine Aussage der Firma, kein Nachweis.</li>'
             '<li>Die Liste aktualisiert sich nicht selbst. Neue Empfänger kommen nur mit einer neuen Version der App, und auch dann erst nach deiner Freigabe.</li></ul>')
    return layout('Übersicht', body, query.get('hinweis', ''))


def page_profile(state, query, error=''):
    p = state.get('profile') or {}
    field = lambda name, label, value, kind='text', hint='', req=False: (
        '<label>' + e(label) + (' *' if req else '') + '<input type="' + kind + '" name="' + name + '" value="' + e(value) + '"' + (' required' if req else '') +
        ' maxlength="200" autocomplete="off"></label>' + ('<small>' + e(hint) + '</small>' if hint else ''))
    inner = (field('name', 'Vollständiger Name', p.get('name', ''), req=True, hint='So, wie Firmen dich kennen dürften.') +
             field('email', 'E-Mail-Adresse', p.get('email', ''), 'email', 'Antworten kommen hierhin. Am besten eine eigene Adresse nur für diesen Zweck. '
                   'Achtung: Eine neue Adresse kennt der Broker noch nicht. Sie hilft beim Zuordnen nur, wenn du die alte Adresse als weitere E-Mail angibst.', True) +
             '<fieldset><legend>Weitere E-Mail-Adressen (optional, bis zu ' + str(store.MAX_EXTRA_EMAILS) + ')</legend>' +
             ''.join(field('extra' + str(i + 1), str(i + 1) + '.', (p.get('emails_extra') or [])[i] if i < len(p.get('emails_extra') or []) else '', 'email')
                     for i in range(store.MAX_EXTRA_EMAILS)) +
             '<small>Alte oder andere Adressen, unter denen Firmen dich kennen könnten. Jede wird nur übermittelt, wenn du sie pro Anfrage ankreuzt.</small></fieldset>' +
             field('ort', 'Ort (optional, ohne Straße)', p.get('ort', ''), hint='Wird nur übermittelt, wenn du es pro Anfrage ankreuzt.') +
             '<button>Speichern</button>')
    body = ('<p>Die App fragt bewusst nicht nach Anschrift, Geburtsdatum, Telefonnummer oder Ausweis. Name und E-Mail gehen in jede Anfrage, '
            'alles andere nur nach Auswahl.</p>' + form('/profil', inner, 'stack'))
    return layout('Profil', body, query.get('hinweis', ''), error)


def post_profile(state, data):
    name = ' '.join(data.get('name', '').split())[:200]
    mail = data.get('email', '').strip().lower()[:200]
    extra = []
    for i in range(store.MAX_EXTRA_EMAILS):
        value = data.get('extra' + str(i + 1), '').strip().lower()[:200]
        if value and not brokers.EMAIL.match(value):
            raise ValueError('Weitere E-Mail ' + str(i + 1) + ' sieht nicht wie eine E-Mail-Adresse aus.')
        if value and value != mail and value not in extra:
            extra.append(value)
    if not any(c.isalpha() for c in name):
        raise ValueError('Bitte einen Namen angeben.')
    if not brokers.EMAIL.match(mail):
        raise ValueError('Das sieht nicht wie eine E-Mail-Adresse aus.')
    old = state.get('profile') or {}
    state['profile'] = {'name': name, 'email': mail, 'emails_extra': extra, 'ort': ' '.join(data.get('ort', '').split())[:100]}
    if old and old != state['profile']:  # drafts carry the old details in their text
        drafts = [r for r in state['requests'].values() if r['status'] == 'entwurf']
        for r in drafts:
            del state['requests'][r['ref']]
        if drafts:
            raise Redirect('/profil', 'Gespeichert. ' + str(len(drafts)) + ' ungesendete Entwürfe mit den alten Angaben wurden gelöscht.')
    raise Redirect('/profil', 'Gespeichert.')


def requests_by_broker(state):
    """All requests per recipient, newest first (by send date, otherwise creation date)."""
    out = {}
    for r in state['requests'].values():
        out.setdefault(r['broker_id'], []).append(r)
    for items in out.values():
        items.sort(key=lambda r: (r.get('sent_on') or r.get('created_on') or '', r['ref']), reverse=True)
    return out


def request_line(r):
    """One short line: what, when, where it stands."""
    kind = letters.KINDS[r['kind']].split(' (')[0]
    if r['status'] == 'entwurf':
        text = kind + ': Entwurf vom ' + letters.german_date(r['created_on']) + ', nicht gesendet'
    else:
        text = kind + ': gesendet am ' + letters.german_date(r['sent_on'])
        if r['status'] in cases.CLOSED:
            text += ' · ' + cases.STATUS[r['status']]
        elif r.get('due_on'):
            text += ' · Frist ' + letters.german_date(r['due_on'])
        if r.get('reminder') and r['reminder'].get('sent_on'):
            text += ' · erinnert am ' + letters.german_date(r['reminder']['sent_on'])
    cls = 'warn' if cases.overdue(r) else 'ok' if r['status'] in cases.CLOSED else ''
    return ('<a class="last ' + cls + '" href="/anfrage/' + e(r['ref']) + '">' + e(text) + '</a>' +
            (' ' + badge('Frist abgelaufen', 'warn') if cases.overdue(r) else ''))


def broker_row(state, b, history=()):
    status = brokers.approval_status(state, b)
    label = {'approved': badge('freigegeben', 'ok'), 'changed': badge('geändert – neu prüfen', 'warn'), 'open': badge('nicht freigegeben')}[status]
    label += ''.join('<br>' + request_line(r) for r in history[:3])
    contact = (e(b['email']) if b['email'] else badge('nur Webformular, kein E-Mail-Versand', 'warn')) + ('<br><small>' + ext_link(b['form_url'], 'Datenschutzseite/Formular') + '</small>' if b['form_url'] else '')
    checked = e(letters.german_date(b['checked'])) if b.get('checked') else 'Registereintrag'
    new_link = '/anfrage/neu?broker=' + e(urllib.parse.quote(b['id']))
    actions = ('<a class="btn" href="/anfrage/' + e(history[0]['ref']) + '">Anfrage ansehen</a>') if history else ''
    actions += (button('/empfaenger/freigabe', 'Freigeben', {'id': b['id'], 'aktion': 'an'}) if status != 'approved' else
                '<a class="btn' + (' secondary' if history else '') + '" href="' + new_link + '">' + ('Weitere Anfrage' if history else 'Anfrage erstellen') + '</a>' +
                button('/empfaenger/freigabe', 'Freigabe entziehen', {'id': b['id'], 'aktion': 'aus'}, 'secondary'))
    if b['tier'] == 'eigene':
        actions += button('/empfaenger/entfernen', 'Entfernen', {'id': b['id']}, 'secondary', 'Eigenen Eintrag entfernen?')
    asked = any(r['status'] != 'entwurf' for r in history)
    return ('<tr id="' + anchor(b['id']) + '"' + (' class="asked"' if asked else '') + '><td><b>' + e(b['name']) + '</b><br><small>' + e(brokers.CATEGORIES.get(b.get('category'), '')) + '</small></td>'
            '<td>' + contact + '</td><td class="small">' + e(b.get('note', '')) + '<br>Beleg: ' + ext_link(b.get('evidence'), 'Quelle') +
            ' · geprüft: ' + checked + '</td><td>' + label + '</td><td class="actions">' + actions + '</td></tr>')


def page_brokers(state, query):
    listed = brokers.all_brokers(state)
    history = requests_by_broker(state)
    data = brokers.load_list()
    meta = data.get('generated_from', {})
    body = ('<p>Keiner dieser Einträge ist vorab freigegeben. Prüfe die Empfänger (Firma, Adresse, Beleg) und gib sie einzeln frei, '
            'die deutschen auf Wunsch auch alle auf einmal. Freigeben heißt nur, dass du an sie schreiben darfst; gesendet wird nichts. '
            'Ändern sich später Name, E-Mail oder Formularadresse, verfällt die Freigabe automatisch.</p>'
            '<p class="small">Liste erzeugt am ' + e(meta.get('generated', '?')) + ' aus f-ck_data_brokers, Commit ' + e(meta.get('commit', '?')[:10]) +
            '.</p>')
    for tier, title in brokers.TIERS.items():
        rows = [b for b in listed.values() if b['tier'] == tier]
        if not rows and tier != 'eigene':
            continue
        open_attr = ' open' if tier in ('de', 'eigene') else ''
        asked = sum(1 for b in rows if any(r['status'] != 'entwurf' for r in history.get(b['id'], [])))
        body += ('<details' + open_attr + '><summary><h2>' + e(title) + ' (' + str(len(rows)) + ')</h2>' +
                 (' <span class="small">· ' + str(asked) + ' davon angeschrieben</span>' if asked else '') + '</summary>')
        if tier == 'de':
            pending = [b for b in rows if brokers.approval_status(state, b) != 'approved']
            body += ('<div class="toolbar">' + (
                button('/empfaenger/freigabe-alle', 'Alle deutschen Broker freigeben (' + str(len(pending)) + ')', {'tier': 'de', 'aktion': 'an'},
                       confirm='Alle ' + str(len(pending)) + ' noch nicht freigegebenen deutschen Empfänger freigeben? Freigeben heißt nur: Du darfst an sie '
                               'schreiben. Gesendet wird erst, wenn du eine Anfrage erstellst und abschickst.') if pending else
                button('/empfaenger/freigabe-alle', 'Alle deutschen Freigaben entziehen', {'tier': 'de', 'aktion': 'aus'}, 'secondary',
                       'Freigabe für alle deutschen Empfänger entziehen? Bestehende Anfragen bleiben erhalten.')) + '</div>')
        if tier == 'eu':
            body += '<p class="small">Internationale Firmen, bei denen die Verarbeitung von Daten über Menschen in Deutschland zu ihrem Geschäft passt, aber nicht einzeln belegt ist. Kontakte stammen teils aus US-Registern.</p>'
        if tier == 'plattform':
            body += '<p class="small">Keine Datenbroker. Nutze dafür die Plattform-Variante: Sie lässt dein Konto in Ruhe und betrifft nur Daten außerhalb des Kontos und Werbung. Für eine vollständige Kontolöschung nutzt du besser die Funktion im Konto selbst.</p>'
        if rows:
            body += '<table><thead><tr><th>Firma</th><th>Kontakt</th><th>Hinweis</th><th>Status</th><th></th></tr></thead><tbody>'
            body += ''.join(broker_row(state, b, history.get(b['id'], [])) for b in sorted(rows, key=lambda b: b['name'].lower())) + '</tbody></table>'
        if tier == 'eigene':
            body += form('/empfaenger/eigener', '<label>Name *<input name="name" required maxlength="200"></label>'
                         '<label>Datenschutz-E-Mail<input name="email" type="email" maxlength="200"></label>'
                         '<label>Formular (https)<input name="form_url" maxlength="500"></label>'
                         '<label>Website (https)<input name="website" maxlength="300"></label>'
                         '<label>Notiz / Beleg<input name="note" maxlength="500"></label><button>Hinzufügen</button>', 'stack narrow')
        body += '</details>'
    excluded = data.get('excluded', [])
    body += ('<details><summary><h2>Bewusst nicht aufgenommen (' + str(len(excluded)) + ')</h2></summary><ul class="small">' +
             ''.join('<li><b>' + e(x['name']) + '</b>: ' + e(x['reason']) + '</li>' for x in excluded) +
             '<li>Außerdem ' + e(data.get('summary', {}).get('us_registry_companies_not_taken', '')) +
             ' Firmen aus den US-Registern (Kalifornien, Oregon, Texas) ohne erkennbaren Deutschland-Bezug.</li></ul></details>')
    return layout('Empfänger', body, query.get('hinweis', ''))


def find_broker(state, broker_id):
    b = brokers.all_brokers(state).get(str(broker_id))
    if not b:
        raise ValueError('Unbekannter Empfänger.')
    return b


def post_approval(state, data):
    b = find_broker(state, data.get('id'))
    if data.get('aktion') == 'an':
        brokers.approve(state, b)
        raise Redirect('/empfaenger#' + anchor(b['id']), b['name'] + ' freigegeben.')
    brokers.revoke(state, b['id'])
    raise Redirect('/empfaenger#' + anchor(b['id']), 'Freigabe für ' + b['name'] + ' entzogen.')


def post_bulk_approval(state, data):
    """Only for the group 'Deutschland'. Blocked entries are already missing from all_brokers."""
    if data.get('tier') != 'de':
        raise ValueError('Sammelfreigabe gibt es nur für die deutschen Empfänger.')
    group = [b for b in brokers.all_brokers(state).values() if b['tier'] == 'de']
    if data.get('aktion') == 'an':
        todo = [b for b in group if brokers.approval_status(state, b) != 'approved']
        for b in todo:
            brokers.approve(state, b)
        raise Redirect('/empfaenger', str(len(todo)) + ' deutsche Empfänger freigegeben.')
    for b in group:
        brokers.revoke(state, b['id'])
    raise Redirect('/empfaenger', 'Freigabe für alle deutschen Empfänger entzogen.')


def post_custom(state, data):
    brokers.add_custom(state, data.get('name', ''), data.get('email', ''), data.get('form_url', ''), data.get('website', ''), data.get('note', ''))
    raise Redirect('/empfaenger', 'Eintrag hinzugefügt. Er ist noch nicht freigegeben.')


def post_custom_remove(state, data):
    brokers.remove_custom(state, str(data.get('id', '')))
    raise Redirect('/empfaenger', 'Eintrag entfernt.')


def page_new_request(state, query):
    b = find_broker(state, query.get('broker', ''))
    profile = cases.need_profile(state)
    cases.need_approved(state, b)
    kinds = ['plattform', 'auskunft'] if b['tier'] == 'plattform' else ['loeschung', 'auskunft']
    radios = ''.join('<label class="row"><input type="radio" name="kind" value="' + k + '"' + (' checked' if i == 0 else '') + '> ' + e(letters.KINDS[k]) + '</label>'
                     for i, k in enumerate(kinds))
    optional = ''.join('<label class="row"><input type="checkbox" name="include" value="' + e(k) + '"> ' + e(label) + ': <i>' + e(value) + '</i></label>'
                       for k, label, value in letters.optional_fields(profile))
    route = ('E-Mail an <b>' + e(b['email']) + '</b>' if b['email'] else 'nur Webformular ' + ext_link(b['form_url']) +
             '. Die App kann hier nichts senden; du füllst das Formular selbst aus und kopierst den Text hinein.')
    earlier = requests_by_broker(state).get(b['id'], [])
    body = ('<p>Empfänger: <b>' + e(b['name']) + '</b> · Weg: ' + route + '</p>' +
            ('<p class="small"><b>Bisher an diese Firma:</b><br>' + '<br>'.join(request_line(r) for r in earlier) + '</p>' if earlier else '') +
            '<table class="kv"><tr><th>Wird immer übermittelt</th><td>Name: ' + e(profile['name']) + '<br>E-Mail: ' + e(profile['email']) + '</td></tr>'
            '<tr><th>Wird nie übermittelt</th><td>Anschrift, Geburtsdatum, Telefonnummer, Ausweis</td></tr></table>' +
            form('/anfrage/neu', '<input type="hidden" name="broker" value="' + e(b['id']) + '"><fieldset><legend>Art der Anfrage</legend>' + radios + '</fieldset>' +
                 ('<fieldset><legend>Zusätzlich übermitteln (nur wenn nötig, damit sie dich finden)</legend>' + optional + '</fieldset>' if optional else '') +
                 '<p class="small">Tipp: Eine Auskunft (Art. 15) zeigt dir, ob und was die Firma über dich hat. Auch sie verrät der Firma Name und E-Mail.</p>'
                 '<button>Entwurf erstellen</button>', 'stack'))
    return layout('Neue Anfrage', body)


def post_new_request(state, data, multi):
    b = find_broker(state, data.get('broker', ''))
    request = cases.create(state, b, data.get('kind', ''), multi.get('include', []))
    raise Redirect('/anfrage/' + request['ref'], 'Entwurf erstellt. Bitte Text und Empfänger prüfen.')


def send_block(state, request, part):
    """Ways to send for the first letter (part='brief') or the reminder (part='erinnerung')."""
    ref = request['ref']
    letter = request if part == 'brief' else request['reminder']
    subject, text = letter['subject'], letter['body']
    route = cases.send_route(state, request, part, brokers.all_brokers(state))
    if route['blocked']:  # no mailto, .eml, form link or "sent" button; the text stays visible as a record
        return ('<p class="error">' + e(route['blocked']) + ' Bis dahin sind die Versandwege für dieses Schreiben gesperrt. '
                '<a href="/empfaenger#' + anchor(request['broker_id']) + '">Zum Empfänger</a></p>' +
                ('<pre>' + e(text) + '</pre>' if part == 'erinnerung' else ''))
    out = ''
    if route['changed']:
        out += ('<p class="flash">Die erste Anfrage ging ' + ('über das Webformular' if request['via'] == 'formular' else 'an ' + e(request['to_email'])) +
                '. Inzwischen gilt ein anderer, von dir freigegebener Kontaktweg, deshalb geht die Erinnerung ' +
                ('per E-Mail an <b>' + e(route['to_email']) + '</b>' if route['via'] == 'email' else 'über das aktuelle Webformular') + '.</p>')
    if route['via'] == 'email':
        out += ('<p>An: <b>' + e(route['to_email']) + '</b></p><p>'
                '<a class="btn" href="' + e(mailto(route['to_email'], subject, text)) + '">Im Mailprogramm öffnen</a> '
                '<a class="btn secondary" href="/anfrage/' + e(ref) + '.eml?teil=' + part + '">.eml herunterladen</a></p>')
        if mailer.ready():
            out += form('/anfrage/' + ref + '/smtp', '<input type="hidden" name="teil" value="' + part + '"><label class="row"><input type="checkbox" name="geprueft" value="1" required> '
                        'Ich habe Empfänger und Text geprüft und will diese eine E-Mail jetzt senden.</label><button class="danger">Per SMTP senden</button>', 'stack')
    else:
        out += ('<div class="formsteps"><p><b>Diese Firma veröffentlicht keine E-Mail-Adresse für Datenschutzanfragen.</b> Die App kann hier nichts verschicken; '
                'du reichst die Anfrage selbst über das Webformular ein:</p><ol>'
                '<li><a class="btn" href="' + e(brokers.https_url(route['form_url'])) + '" target="_blank" rel="noopener noreferrer">Formular öffnen</a></li>'
                '<li>Felder ausfüllen und den Text unten (Button „Kopieren“) ins Freitextfeld einfügen. Fragt das Formular Angaben ab, '
                'die du nicht geben willst (z. B. Ausweis), brich ab.</li>'
                '<li>Im Formular absenden.</li>'
                '<li>Hier unten „Ich habe es abgeschickt“ klicken. Damit startet die Monatsfrist.</li></ol></div>')
    out += '<label>Betreff</label>' + copy_box(part + '-betreff', subject, 1) + '<label>Text</label>' + copy_box(part + '-text', text, 18)
    sent_label = 'Ich habe es abgeschickt' if route['via'] == 'formular' else 'Ich habe die E-Mail selbst gesendet'
    out += form('/anfrage/' + ref + '/gesendet', '<input type="hidden" name="teil" value="' + part + '"><label>Gesendet am<input type="date" name="datum" value="' +
                deadlines.today().isoformat() + '"></label><button>' + sent_label + '</button>', 'stack narrow')
    return out


def page_request(state, ref, query):
    r = cases.get(state, ref)
    late = cases.overdue(r)
    head = ('<p>' + badge(cases.STATUS[r['status']], 'ok' if r['status'] in cases.CLOSED else '') + (' ' + badge('Frist abgelaufen', 'warn') if late else '') +
            '</p><table class="kv"><tr><th>Empfänger</th><td>' + e(r['broker_name']) + '</td></tr><tr><th>Art</th><td>' + e(letters.KINDS[r['kind']]) + '</td></tr>'
            '<tr><th>Übermittelte Angaben</th><td>' + e(', '.join(r.get('transmitted') or ['Name', 'E-Mail'] + [letters.LEGACY_LABELS.get(k, 'Ort') for k in r['include']])) + '</td></tr>' +
            ('<tr><th>Gesendet</th><td>' + e(letters.german_date(r['sent_on'])) + '</td></tr><tr><th>Frist (Art. 12 Abs. 3)</th><td>' +
             e(letters.german_date(r['due_on'])) + '</td></tr>' if r['sent_on'] else '') + '</table>')
    body = head
    if r['status'] == 'entwurf':
        body += '<h2>' + ('Senden' if r['via'] == 'email' else 'Über das Webformular einreichen') + '</h2>' + send_block(state, r, 'brief') + '<h2>Verwerfen</h2>' + button('/anfrage/' + r['ref'] + '/loeschen', 'Entwurf löschen', cls='secondary', confirm='Entwurf löschen?')
    else:
        options = ''.join('<option value="' + k + '"' + (' selected' if k == r['status'] else '') + '>' + e(v) + '</option>' for k, v in cases.STATUS.items() if k != 'entwurf')
        body += ('<h2>Antwort eintragen</h2>' + form('/anfrage/' + r['ref'] + '/status', '<label>Status<select name="status">' + options + '</select></label>'
                 '<label>Notiz (optional, z. B. Datum und Inhalt der Antwort)<input name="notiz" maxlength="500"></label><button>Speichern</button>', 'stack narrow') +
                 '<p class="small">Verlangt die Firma einen Ausweis oder mehr Daten: Ohne begründete Zweifel an deiner Identität ist das nicht nötig (Art. 12 Abs. 6 DSGVO). '
                 'Klicke keine Links in Antworten an, deren Ziel du nicht geprüft hast.</p>')
        if late and not r.get('reminder'):
            body += '<h2>Erinnerung</h2>' + button('/anfrage/' + r['ref'] + '/erinnerung', 'Erinnerung erstellen')
        if r.get('reminder'):
            body += '<h2>Erinnerung</h2>'
            body += ('<p>Gesendet am ' + e(letters.german_date(r['reminder']['sent_on'])) + '.</p>' if r['reminder']['sent_on'] else send_block(state, r, 'erinnerung'))
        if r['status'] == 'abgelehnt' or (r.get('reminder') and r['reminder']['sent_on'] and late and
                                           deadlines.today() > deadlines.parse(r.get('reminder_until', '9999-12-31'))):
            body += ('<h2>Beschwerde</h2><p>Du kannst dich bei einer Datenschutzaufsichtsbehörde beschweren (Art. 77 DSGVO), insbesondere in dem Mitgliedstaat, '
                     'in dem du wohnst oder arbeitest. In Deutschland ist für Firmen meist die Aufsicht des Bundeslandes zuständig, in dem die Firma sitzt; '
                     'eine Beschwerde bei der Behörde deines eigenen Bundeslands wird weitergeleitet. Liste der Behörden: ' +
                     ext_link('https://www.edpb.europa.eu/about-edpb/about-edpb/members_en', 'EDSA-Mitglieder') +
                     '. Lege deine Anfrage, die Erinnerung und alle Antworten bei. Die App reicht nichts automatisch ein.</p>')
    body += '<h2>Schreiben</h2><pre>' + e(r['body']) + '</pre><h2>Verlauf</h2><ul class="small">' + ''.join('<li>' + e(x) + '</li>' for x in r.get('log', [])) + '</ul>'
    return layout('Anfrage ' + r['ref'], body, query.get('hinweis', ''))


def post_mark_sent(state, ref, data):
    r = cases.get(state, ref)
    day = deadlines.parse(data.get('datum', '')) or deadlines.today()
    if day > deadlines.today():
        raise ValueError('Das Datum liegt in der Zukunft.')
    part = 'erinnerung' if data.get('teil') == 'erinnerung' else 'brief'
    if part == 'erinnerung' and (not r.get('reminder') or r['reminder']['sent_on']):
        raise ValueError('Keine offene Erinnerung.')
    if part == 'brief' and r['status'] != 'entwurf':
        raise ValueError('Diese Anfrage ist bereits als gesendet erfasst.')
    cases.need_route(state, r, part, brokers.all_brokers(state))
    if part == 'erinnerung':
        cases.mark_reminder_sent(state, r)
    else:
        cases.mark_sent(state, r, day)
    raise Redirect('/anfrage/' + ref, 'Erfasst.')


def post_smtp(state, ref, data):
    r = cases.get(state, ref)
    if data.get('geprueft') != '1':
        raise ValueError('Bitte bestätigen, dass du Empfänger und Text geprüft hast.')
    part = 'erinnerung' if data.get('teil') == 'erinnerung' else 'brief'
    if part == 'erinnerung' and (not r.get('reminder') or r['reminder']['sent_on']):
        raise ValueError('Keine offene Erinnerung.')
    if part == 'brief' and r['status'] != 'entwurf':
        raise ValueError('Bereits gesendet.')
    route = cases.need_route(state, r, part, brokers.all_brokers(state))
    if route['via'] != 'email':
        raise ValueError('Dieser Weg läuft über ein Formular; per SMTP geht hier nichts.')
    letter = r['reminder'] if part == 'erinnerung' else r
    mailer.send(state, state['profile']['email'], route['to_email'], letter['subject'], letter['body'])
    if part == 'erinnerung':
        cases.mark_reminder_sent(state, r, 'SMTP an ' + route['to_email'])
        raise Redirect('/anfrage/' + ref, 'Erinnerung gesendet an ' + route['to_email'] + '.')
    cases.mark_sent(state, r, how='SMTP')
    raise Redirect('/anfrage/' + ref, 'Gesendet an ' + route['to_email'] + '.')


def post_status(state, ref, data):
    cases.set_status(state, cases.get(state, ref), data.get('status', ''), data.get('notiz', ''))
    raise Redirect('/anfrage/' + ref, 'Gespeichert.')


def post_reminder(state, ref, data):
    cases.make_reminder(state, cases.get(state, ref))
    raise Redirect('/anfrage/' + ref, 'Erinnerung erstellt. Bitte prüfen und senden.')


def post_delete_request(state, ref, data):
    cases.delete(state, cases.get(state, ref))
    raise Redirect('/anfragen', 'Entwurf gelöscht.')


def exposure_box(state, link=False):
    s = exposure.summary(state)
    title, text = exposure.LEVELS[s['level']]
    facts = [str(len(s['found'])) + ' Funde im Selbstcheck', str(len(s['brokers']['hat_daten'])) + ' Firmen mit bestätigten Daten',
             str(s['checked']) + ' von ' + str(s['total_checks']) + ' Selbstchecks erledigt', str(s['answered']) + ' Firmen haben geantwortet']
    return ('<section class="exposure lvl-' + s['level'] + '"><div><h2>Sind meine Daten zu finden?</h2><p class="small">' + e(' · '.join(facts)) + '</p>'
            '<p>' + e(text) + '</p></div><div class="level"><small>Exposure Level</small><b>' + e(title) + '</b>' +
            ('<a class="btn" href="/exposure">Selbstcheck öffnen</a>' if link else '') + '</div></section>')


def page_exposure(state, query):
    profile = cases.need_profile(state)
    s = exposure.summary(state)
    checks = state.get('selfcheck', {})
    body = exposure_box(state)
    body += ('<p>Die Links öffnest du in deinem eigenen Browser. Die jeweilige Seite erfährt dann, wonach du suchst, wie bei jeder normalen Suche. '
             'Die App selbst ruft nichts ab. Trag danach ein, ob du etwas gefunden hast.</p>')
    group = None
    for c in exposure.CHECKS:
        if c['group'] != group:
            body += ('</tbody></table>' if group else '') + '<h2>' + e(c['group']) + '</h2><table class="checks"><tbody>'
            group = c['group']
        done = checks.get(c['id'], {})
        result = done.get('result', 'offen')
        options = ''.join('<label class="row"><input type="radio" name="ergebnis" value="' + k + '"' + (' checked' if k == result else '') + '> ' + e(v) + '</label>'
                          for k, v in exposure.RESULTS.items())
        body += ('<tr id="c-' + e(c['id']) + '"><td><b>' + ext_link(exposure.search_url(c, profile), c['name']) + '</b><br><small>' + e(c['what']) + '</small>' +
                 ('<p class="small hint"><b>Gefunden?</b> ' + e(c['if_found']) + '</p>' if result == 'gefunden' else '') + '</td><td>' +
                 (badge(exposure.RESULTS[result] + (' am ' + letters.german_date(done['on']) if done.get('on') else ''), 'warn' if result == 'gefunden' else 'ok' if result == 'nicht_gefunden' else '')) +
                 (('<br><small>' + e(done['note']) + '</small>') if done.get('note') else '') + '</td><td>' +
                 form('/exposure/check', '<input type="hidden" name="id" value="' + e(c['id']) + '">' + options +
                      '<input name="notiz" maxlength="300" placeholder="Notiz (optional)" value="' + e(done.get('note', '')) + '"><button class="secondary">Speichern</button>', 'check') +
                 '</td></tr>')
    body += '</tbody></table>'
    b = s['brokers']
    lists = [('hat_daten', 'Haben Daten über dich (Auskunft erhalten oder abgelehnt)', 'warn'), ('geloescht', 'Löschung bestätigt (laut Firma)', 'ok'),
             ('keine_daten', 'Keine Daten (laut Firma)', 'ok'), ('offen', 'Noch keine abschließende Antwort', '')]
    body += '<h2>Aus den Antworten der angeschriebenen Firmen</h2>'
    if not any(b.values()):
        body += '<p>Noch keine Anfragen. Eine Auskunftsanfrage (Art. 15) zeigt dir, ob eine Firma Daten über dich hat.</p>'
    for key, label, cls in lists:
        if b[key]:
            body += '<p>' + badge(label, cls) + ' ' + e(', '.join(b[key])) + '</p>'
    body += ('<details><summary><h2>So wird der Level berechnet</h2></summary><p class="small">Jeder Fund in einem Verzeichnis, einer Personensuche oder einer Suchmaschine zählt 2 Punkte, '
             'ein Datenleck oder ein Registereintrag 1 Punkt, jede Firma, die Daten bestätigt und nicht gelöscht hat, 2 Punkte. 0 Punkte = niedrig, 1–3 = mittel, ab 4 = hoch. '
             'Solange nichts geprüft ist und keine Firma geantwortet hat, ist der Level unbekannt. Viele Broker sind nicht öffentlich durchsuchbar: '
             'Ein niedriger Level heißt nicht, dass nirgends Daten liegen.</p></details>')
    return layout('Exposure', body, query.get('hinweis', ''))


def post_exposure(state, data):
    exposure.set_result(state, data.get('id', ''), data.get('ergebnis', ''), data.get('notiz', ''))
    raise Redirect('/exposure#c-' + re.sub(r'[^a-z0-9_]', '', data.get('id', '')), 'Gespeichert.')


def page_requests(state, query):
    reqs = sorted(state['requests'].values(), key=lambda r: (r['status'] in cases.CLOSED, r.get('due_on') or '9999', r['broker_name'].lower()))
    if not reqs:
        body = '<p>Noch keine Anfragen. Gib unter <a href="/empfaenger">Empfänger</a> einen Empfänger frei und erstelle dort eine Anfrage.</p>'
    else:
        body = '<table><thead><tr><th>Referenz</th><th>Empfänger</th><th>Art</th><th>Status</th><th>Gesendet</th><th>Frist</th></tr></thead><tbody>'
        for r in reqs:
            body += ('<tr><td><a href="/anfrage/' + e(r['ref']) + '">' + e(r['ref']) + '</a></td><td>' + e(r['broker_name']) + '</td><td>' +
                     e(letters.KINDS[r['kind']].split(' (')[0]) + '</td><td>' + e(cases.STATUS[r['status']]) + (' ' + badge('Frist abgelaufen', 'warn') if cases.overdue(r) else '') +
                     '</td><td>' + (e(letters.german_date(r['sent_on'])) if r['sent_on'] else '–') + '</td><td>' +
                     (e(letters.german_date(r['due_on'])) if r['due_on'] else '–') + '</td></tr>')
        body += '</tbody></table>'
    return layout('Anfragen', body, query.get('hinweis', ''))


def page_data(state, query):
    body = ('<p>Alles liegt in einer Datei im Datenverzeichnis des Containers (<code>' + e(store.data_dir()) + '/state.json</code>, nur für den App-Benutzer lesbar). '
            'Die App lädt nichts nach, sendet keine Telemetrie und ruft keine fremden Seiten ab. Netzwerkverbindungen baut sie nur zum SMTP-Server auf, '
            'wenn du den Versand eingeschaltet hast.</p>'
            '<p><a class="btn secondary" href="/daten/export.json">Alles als JSON exportieren</a></p>'
            '<h2>Alles löschen</h2>' + form('/daten/loeschen', '<label>Zum Bestätigen LÖSCHEN eintippen<input name="bestaetigung" autocomplete="off"></label>'
                                            '<button class="danger">Profil, Freigaben und Anfragen löschen</button>', 'stack narrow') +
            '<p class="small">Gesendete E-Mails bleiben in deinem Postfach und bei den Empfängern. Das kann diese App nicht zurückholen.</p>')
    return layout('Daten', body, query.get('hinweis', ''))


def post_wipe(state, data):
    if data.get('bestaetigung', '').strip().upper() != 'LÖSCHEN':
        raise ValueError('Bitte LÖSCHEN eintippen.')
    store.wipe()
    state.clear()
    state.update(store.empty())
    raise Redirect('/', 'Alle lokalen Daten gelöscht.')


# ---------------------------------------------------------------- HTTP

GET_ROUTES = [
    (r'/', page_home), (r'/profil', page_profile), (r'/empfaenger', page_brokers), (r'/anfrage/neu', page_new_request),
    (r'/anfragen', page_requests), (r'/daten', page_data), (r'/exposure', page_exposure),
]
POST_ROUTES = [
    (r'/profil', post_profile), (r'/empfaenger/freigabe', post_approval), (r'/empfaenger/eigener', post_custom),
    (r'/empfaenger/entfernen', post_custom_remove), (r'/daten/loeschen', post_wipe),
    (r'/empfaenger/freigabe-alle', post_bulk_approval), (r'/exposure/check', post_exposure),
]
REF_POST = {'gesendet': post_mark_sent, 'smtp': post_smtp, 'status': post_status, 'erinnerung': post_reminder, 'loeschen': post_delete_request}
REF = r'DSGVO-[0-9A-F]{8}'


class Handler(BaseHTTPRequestHandler):
    server_version = 'fckbroker-de'
    sys_version = ''

    def log_message(self, fmt, *args):  # no query strings, no form contents in the log
        pass

    def log_request(self, code='-', size='-'):
        print(self.command, urllib.parse.urlsplit(self.path).path, code, flush=True)

    def send(self, status, body=b'', ctype='text/html; charset=utf-8', extra=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        for k, v in {**HEADERS, 'Content-Type': ctype, 'Content-Length': str(len(body)), **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def authorized(self):
        expected = password()
        if not expected:
            return False
        header = self.headers.get('Authorization', '')
        if not header.startswith('Basic '):
            return False
        try:
            _, _, given = base64.b64decode(header[6:]).decode('utf-8').partition(':')
        except (ValueError, UnicodeDecodeError):
            return False
        return hmac.compare_digest(given.encode(), expected.encode())

    def gate(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == '/healthz':
            self.send(200, 'ok', 'text/plain')
            return None
        if path.startswith('/static/'):
            name = path[len('/static/'):]
            file = STATIC / name
            if name in ('style.css', 'app.js') and file.exists():
                self.send(200, file.read_bytes(), 'text/css; charset=utf-8' if name.endswith('.css') else 'text/javascript; charset=utf-8')
            else:
                self.send(404, 'nicht gefunden', 'text/plain')
            return None
        problem = password_problem()
        if problem:
            self.send(503, layout('Oberfläche gesperrt', '<p>' + e(problem) + ' Setze in den App-Einstellungen die Umgebungsvariable '
                                  '<code>FCKB_PASSWORD</code> auf ein eigenes Passwort mit mindestens ' + str(MIN_PASSWORD) + ' Zeichen und starte die App neu. '
                                  'Bis dahin bleibt die Oberfläche gesperrt.</p>'))
            return None
        if not self.authorized():
            self.send(401, 'Anmeldung erforderlich', 'text/plain; charset=utf-8', {'WWW-Authenticate': 'Basic realm="fckbroker-de", charset="UTF-8"'})
            return None
        return path

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.gate()
        if path is None:
            return
        query = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
        with store.LOCK:
            state = store.load()
            try:
                if path == '/daten/export.json':
                    return self.send(200, json.dumps(state, indent=1, ensure_ascii=False), 'application/json; charset=utf-8',
                                     {'Content-Disposition': 'attachment; filename="fckbroker-de-export.json"'})
                found = re.fullmatch(r'/anfrage/(' + REF + r')\.eml', path)
                if found:
                    r = cases.get(state, found.group(1))
                    part = 'erinnerung' if query.get('teil') == 'erinnerung' else 'brief'
                    if part == 'erinnerung' and not r.get('reminder'):
                        raise ValueError('Es gibt noch keine Erinnerung.')
                    route = cases.need_route(state, r, part, brokers.all_brokers(state))
                    if route['via'] != 'email':
                        raise ValueError('Dieser Weg läuft über ein Formular; es gibt keine E-Mail-Datei.')
                    letter = r['reminder'] if part == 'erinnerung' else r
                    data = mailer.eml(state['profile']['email'], route['to_email'], letter['subject'], letter['body'])
                    return self.send(200, data, 'message/rfc822', {'Content-Disposition': 'attachment; filename="' + r['ref'] + '.eml"'})
                found = re.fullmatch(r'/anfrage/(' + REF + r')', path)
                if found:
                    return self.send(200, page_request(state, found.group(1), query))
                for pattern, handler in GET_ROUTES:
                    if re.fullmatch(pattern, path):
                        return self.send(200, handler(state, query))
                self.send(404, layout('Nicht gefunden', '<p><a href="/">Zur Übersicht</a></p>'))
            except ValueError as problem:
                self.send(400, layout('Hinweis', '<p><a href="/">Zur Übersicht</a></p>', error=str(problem)))

    def do_POST(self):
        path = self.gate()
        if path is None:
            return
        origin = self.headers.get('Origin')
        if origin and origin != 'null' and urllib.parse.urlsplit(origin).netloc != self.headers.get('Host', ''):
            return self.send(403, 'Fremder Ursprung', 'text/plain; charset=utf-8')
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY:
            return self.send(413, 'Zu groß', 'text/plain; charset=utf-8')
        multi = urllib.parse.parse_qs(self.rfile.read(length).decode('utf-8', 'replace'), keep_blank_values=True)
        data = {k: v[0] for k, v in multi.items()}
        if not hmac.compare_digest(data.get('_csrf', ''), csrf_token()):
            return self.send(403, 'Ungültiges Formular-Token. Seite neu laden.', 'text/plain; charset=utf-8')
        with store.LOCK:
            state = store.load()
            try:
                found = re.fullmatch(r'/anfrage/(' + REF + r')/(\w+)', path)
                if found and found.group(2) in REF_POST:
                    REF_POST[found.group(2)](state, found.group(1), data)
                elif path == '/anfrage/neu':
                    post_new_request(state, data, multi)
                else:
                    for pattern, handler in POST_ROUTES:
                        if re.fullmatch(pattern, path):
                            handler(state, data)
                            break
                    else:
                        return self.send(404, layout('Nicht gefunden', ''))
                store.save(state)
                self.send(303, '', extra={'Location': '/'})
            except Redirect as go:
                store.save(state)
                self.send(303, '', extra={'Location': go.location})
            except (ValueError, RuntimeError, OSError) as problem:
                message = str(problem) if not isinstance(problem, OSError) else 'Verbindung zum Mailserver fehlgeschlagen: ' + type(problem).__name__
                if path == '/profil':
                    return self.send(400, page_profile(state, {}, message))
                self.send(400, layout('Nicht ausgeführt', '<p>Mit der Zurück-Taste des Browsers kommst du zum Formular zurück. <a href="/">Zur Übersicht</a></p>', error=message))


def serve():
    host, port = os.environ.get('FCKB_HOST', '127.0.0.1'), int(os.environ.get('FCKB_PORT', '8080'))
    store.secret()
    brokers.load_list()  # fail early if the list is missing or broken
    if password_problem():
        print('GESPERRT: ' + password_problem() + ' Die Oberfläche bleibt gesperrt, bis ein Passwort mit mindestens ' +
              str(MIN_PASSWORD) + ' Zeichen gesetzt ist.', flush=True)
    print('fckbroker-de ' + VERSION + ' auf http://' + host + ':' + str(port) + (' (SMTP-Versand an)' if mailer.ready() else ' (Versand aus)'), flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
