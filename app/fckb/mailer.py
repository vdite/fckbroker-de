"""Building email files and sending them optionally via SMTP.

Sending is off by default. It needs FCKB_SEND_ENABLED=1 plus host, user and password, and still happens
only one email at a time after an explicit click. Passwords come from the environment or a
secret file (FCKB_SMTP_PASS_FILE) and are never written to state.json or the logs.
"""

import email.utils
import os
import smtplib
import ssl
from email.message import EmailMessage

from . import deadlines


def env(name, default=''):
    file = os.environ.get(name + '_FILE')
    if file:
        try:
            with open(file, encoding='utf-8') as handle:
                return handle.read().strip()
        except OSError:
            return default
    return os.environ.get(name, default)


def settings():
    return {
        'enabled': env('FCKB_SEND_ENABLED') == '1',
        'host': env('FCKB_SMTP_HOST'),
        'port': int(env('FCKB_SMTP_PORT', '587') or 587),
        'user': env('FCKB_SMTP_USER'),
        'password': env('FCKB_SMTP_PASS'),
        'sender': env('FCKB_SMTP_FROM'),
        'max_per_day': int(env('FCKB_MAX_PER_DAY', '10') or 10),
    }


def ready():
    s = settings()
    return s['enabled'] and bool(s['host'] and s['user'] and s['password'])


def make(sender, to, subject, body):
    message = EmailMessage()
    message['From'], message['To'], message['Subject'] = sender, to, subject
    message['Date'] = email.utils.formatdate(localtime=True)
    message['Message-ID'] = email.utils.make_msgid(domain=sender.rsplit('@', 1)[-1])
    message.set_content(body)
    return message


def eml(sender, to, subject, body):
    message = make(sender, to, subject, body)
    message['X-Unsent'] = '1'  # Outlook/Thunderbird open it as a draft
    return bytes(message)


def sent_today(state):
    today = deadlines.today().isoformat()
    return sum(1 for day in state.get('sent_log', []) if day == today)


def send(state, sender, to, subject, body):
    s = settings()
    if not ready():
        raise RuntimeError('Der Versand per SMTP ist nicht eingeschaltet.')
    if sent_today(state) >= s['max_per_day']:
        raise RuntimeError('Tageslimit erreicht (' + str(s['max_per_day']) + ' E-Mails). Morgen weiter.')
    message = make(s['sender'] or sender, to, subject, body)
    context = ssl.create_default_context()
    if s['port'] == 465:
        server = smtplib.SMTP_SSL(s['host'], s['port'], local_hostname='localhost', timeout=60, context=context)
    else:
        server = smtplib.SMTP(s['host'], s['port'], local_hostname='localhost', timeout=60)
    with server:
        if s['port'] != 465:
            server.starttls(context=context)
        server.login(s['user'], s['password'])
        refused = server.send_message(message)
    if refused:
        raise RuntimeError('Der Mailserver hat den Empfänger abgelehnt.')
    state.setdefault('sent_log', []).append(deadlines.today().isoformat())
    state['sent_log'] = state['sent_log'][-500:]
