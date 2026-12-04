"""Each request from draft to completion. Status values are what the company says; there is no independent proof of deletion."""

import secrets

from . import brokers, deadlines, letters

STATUS = {
    'entwurf': 'Entwurf, nicht gesendet',
    'gesendet': 'Gesendet, Frist läuft',
    'eingang_bestaetigt': 'Eingang bestätigt',
    'verlaengert': 'Frist verlängert (Art. 12 Abs. 3 S. 2)',
    'nachweis_angefordert': 'Identitätsnachweis angefordert',
    'formular_verlangt': 'Verweis auf Formular',
    'unklar': 'Antwort unklar',
    'keine_daten': 'Keine Daten (laut Firma)',
    'geloescht_laut_firma': 'Löschung bestätigt (laut Firma)',
    'auskunft_erhalten': 'Auskunft erhalten, Daten vorhanden',
    'abgelehnt': 'Abgelehnt',
}
OPEN = ('gesendet', 'eingang_bestaetigt', 'verlaengert', 'nachweis_angefordert', 'formular_verlangt', 'unklar')
CLOSED = ('keine_daten', 'geloescht_laut_firma', 'auskunft_erhalten', 'abgelehnt')


def log(request, text):
    request.setdefault('log', []).append(deadlines.today().isoformat() + '  ' + text)


def need_profile(state):
    if not state.get('profile'):
        raise ValueError('Bitte zuerst das Profil ausfüllen.')
    return state['profile']


def need_approved(state, broker):
    status = brokers.approval_status(state, broker)
    if status != 'approved':
        raise ValueError('Empfänger nicht freigegeben' + (' (Kontaktdaten haben sich seit der Freigabe geändert)' if status == 'changed' else '') + '.')


def create(state, broker, kind, include):
    profile = need_profile(state)
    need_approved(state, broker)
    if kind not in letters.KINDS:
        raise ValueError('Unbekannte Anfrageart.')
    if kind == 'plattform' and broker.get('tier') != 'plattform':
        raise ValueError('Die Plattform-Variante ist nur für Plattformen gedacht.')
    for r in state['requests'].values():
        if r['broker_id'] == broker['id'] and r['kind'] == kind and r['status'] not in CLOSED:
            raise ValueError('Für diesen Empfänger gibt es schon eine offene Anfrage dieser Art: ' + r['ref'])
    include = sorted(set(include) & {key for key, _, _ in letters.optional_fields(profile)})
    ref = 'DSGVO-' + secrets.token_hex(4).upper()
    subject, body = letters.first_letter(profile, broker, kind, ref, include)
    request = {'ref': ref, 'broker_id': broker['id'], 'broker_name': broker['name'], 'kind': kind, 'include': include,
               'to_email': broker['email'], 'form_url': broker['form_url'], 'fingerprint': broker['fingerprint'],
               'transmitted': [label for label, _ in letters.transmitted(profile, include)],
               'via': 'email' if broker['email'] else 'formular', 'subject': subject, 'body': body, 'status': 'entwurf',
               'created_on': deadlines.today().isoformat(), 'sent_on': '', 'due_on': '', 'reminder': None, 'notes': '', 'log': []}
    log(request, 'Entwurf erstellt (' + letters.KINDS[kind] + ').')
    state['requests'][ref] = request
    return request


def get(state, ref):
    request = state['requests'].get(str(ref))
    if not request:
        raise ValueError('Keine Anfrage mit dieser Referenz.')
    return request


def mark_sent(state, request, on=None, how='manuell'):
    if request['status'] != 'entwurf':
        raise ValueError('Diese Anfrage ist bereits als gesendet erfasst.')
    day = on or deadlines.today()
    request.update(status='gesendet', sent_on=day.isoformat(), due_on=deadlines.due(day).isoformat())
    log(request, 'Als gesendet erfasst (' + how + '). Frist bis ' + letters.german_date(request['due_on']) + '.')


def set_status(state, request, status, note=''):
    if status not in STATUS or status == 'entwurf':
        raise ValueError('Unbekannter Status.')
    if request['status'] == 'entwurf':
        raise ValueError('Erst als gesendet erfassen.')
    if status == 'verlaengert' and request['sent_on']:
        request['due_on'] = deadlines.due(deadlines.parse(request['sent_on']), extended=True).isoformat()
    request['status'] = status
    log(request, 'Status: ' + STATUS[status] + ('. ' + note.strip()[:500] if note.strip() else ''))


def overdue(request):
    due = deadlines.parse(request.get('due_on'))
    return bool(due and request['status'] in OPEN and deadlines.today() > due)


def not_approved(status):
    if status == 'changed':
        return 'Die Kontaktdaten dieses Empfängers haben sich seit deiner Freigabe geändert. Prüf sie und gib ihn neu frei.'
    return 'Die Freigabe für diesen Empfänger ist entzogen. Gib ihn wieder frei, wenn du ihm schreiben willst.'


def send_route(state, request, part, all_brokers):
    """Where the first letter (part='brief') or the reminder (part='erinnerung') goes, and whether it may go there now.

    Every way of sending (mailto link, .eml file, form link, SMTP, marking as sent) asks this first. 'blocked' holds
    the reason if sending is not allowed: the recipient is gone, its approval was revoked or its contact changed.
    The first letter only goes to the contact the draft was made for. A reminder goes to the recipient's current,
    approved contact: its email address if it has one (even if the first request went through a form), else its form.
    """
    broker = all_brokers.get(request['broker_id'])
    route = {'via': request['via'], 'to_email': request['to_email'], 'form_url': request['form_url'], 'changed': False, 'blocked': ''}
    if not broker:
        return dict(route, blocked='Der Empfänger steht nicht mehr auf der Liste.')
    status = brokers.approval_status(state, broker)
    if part == 'brief':
        if broker['fingerprint'] != request['fingerprint']:
            return dict(route, blocked='Die Kontaktdaten dieses Empfängers haben sich seit dem Entwurf geändert' +
                        (' (jetzt mit E-Mail-Adresse: ' + broker['email'] + ')' if broker['email'] and request['via'] == 'formular' else '') +
                        '. Lösch diesen Entwurf, gib den Empfänger neu frei und erstell die Anfrage neu.')
        return dict(route, blocked=not_approved(status)) if status != 'approved' else route
    if status != 'approved':
        if broker['email'] and request['via'] != 'email':
            return dict(route, blocked='Für diese Firma gibt es inzwischen eine E-Mail-Adresse, sie ist aber noch nicht freigegeben. '
                                       'Gib den Empfänger neu frei, dann geht die Erinnerung per E-Mail.')
        return dict(route, blocked=not_approved(status))
    via = 'email' if broker['email'] else 'formular'
    changed = via != request['via'] or broker['email'] != request['to_email'] or (via == 'formular' and broker['form_url'] != request['form_url'])
    return {'via': via, 'to_email': broker['email'], 'form_url': broker['form_url'], 'changed': changed, 'blocked': ''}


def need_route(state, request, part, all_brokers):
    route = send_route(state, request, part, all_brokers)
    if route['blocked']:
        raise ValueError(route['blocked'])
    return route


def make_reminder(state, request):
    profile = need_profile(state)
    if not overdue(request):
        raise ValueError('Die Frist ist noch nicht abgelaufen.')
    if request.get('reminder'):
        raise ValueError('Es gibt schon eine Erinnerung.')
    until = deadlines.today().toordinal() + deadlines.REMINDER_GRACE_DAYS
    request['reminder_until'] = deadlines.today().fromordinal(until).isoformat()
    subject, body = letters.reminder(profile, {'name': request['broker_name']}, request)
    request['reminder'] = {'subject': subject, 'body': body, 'created_on': deadlines.today().isoformat(), 'sent_on': ''}
    log(request, 'Erinnerung erstellt.')


def mark_reminder_sent(state, request, how='manuell'):
    if not request.get('reminder') or request['reminder']['sent_on']:
        raise ValueError('Keine offene Erinnerung.')
    request['reminder']['sent_on'] = deadlines.today().isoformat()
    log(request, 'Erinnerung als gesendet erfasst (' + how + ').')


def delete(state, request):
    if request['status'] != 'entwurf':
        raise ValueError('Nur Entwürfe können gelöscht werden; gesendete Anfragen bleiben als Nachweis erhalten.')
    del state['requests'][request['ref']]
