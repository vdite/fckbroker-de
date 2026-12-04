"""Tests with made-up people (example.invalid). Nothing is sent, nothing is downloaded.

    cd fckbroker-de && python3 -m unittest discover -s tests
"""

import base64
import datetime
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))

from fckb import brokers, cases, deadlines, exposure, letters, mailer, store, web  # noqa: E402

PROFILE = {'name': 'Erika Mustermann', 'email': 'erika@example.invalid', 'emails_extra': ['alt@example.invalid', 'uralt@example.invalid'], 'ort': 'Musterstadt'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'FCKB_DATA': self.tmp.name, 'FCKB_PASSWORD': 'test-passwort-123', 'FCKB_SEND_ENABLED': ''}, clear=False)
        self.env.start()
        os.environ.pop('FCKB_BROKERS', None)
        self.state = store.empty()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class ShippedList(Base):
    def test_big_platforms_listed_but_not_approved(self):
        listed = brokers.all_brokers(self.state)
        for key in ('app-facebook', 'app-instagram', 'app-whatsapp', 'app-google', 'app-linkedin'):
            self.assertEqual(listed[key]['tier'], 'plattform')
            self.assertEqual(brokers.approval_status(self.state, listed[key]), 'open')

    def test_every_entry_valid_and_nothing_approved(self):
        data = brokers.load_list()
        self.assertTrue(data['brokers'])
        for b in data['brokers']:
            self.assertTrue(brokers.valid(b), b['name'])
            self.assertIn(b['tier'], ('de', 'eu', 'plattform'))
        listed = brokers.all_brokers(self.state)
        self.assertEqual(len(listed), len(data['brokers']))
        self.assertTrue(all(brokers.approval_status(self.state, b) == 'open' for b in listed.values()))

    def test_no_us_only_registry_dump(self):
        data = brokers.load_list()
        self.assertLess(len(data['brokers']), 100)
        self.assertGreater(data['summary']['us_registry_companies_not_taken'], 500)


class CustomEntries(Base):
    def test_any_company_can_be_added_but_starts_unapproved(self):
        key = brokers.add_custom(self.state, 'LinkedIn Ireland', 'dpo@example.invalid', '', 'https://www.linkedin.com', '')
        entry = brokers.all_brokers(self.state)[key]
        self.assertEqual(brokers.approval_status(self.state, entry), 'open')
        with self.assertRaises(ValueError):
            brokers.add_custom(self.state, 'Ohne Kontakt', '', '', '', '')

    def test_invalid_entry_in_edited_list_is_dropped(self):
        path = Path(self.tmp.name) / 'list.json'
        path.write_text(json.dumps({'brokers': [
            {'id': 'a', 'name': 'Kaputt', 'tier': 'de', 'email': 'keine-adresse', 'form_url': ''},
            {'id': 'b', 'name': 'Gute Daten GmbH', 'tier': 'de', 'email': 'datenschutz@gute.example', 'form_url': ''}]}), encoding='utf-8')
        os.environ['FCKB_BROKERS'] = str(path)
        self.assertEqual(list(brokers.all_brokers(self.state)), ['b'])


class Approval(Base):
    def entry(self, email='datenschutz@gute.example'):
        return {'id': 'x', 'name': 'Gute Daten GmbH', 'email': email, 'form_url': '', 'tier': 'de', 'fingerprint': brokers.fingerprint({'name': 'Gute Daten GmbH', 'email': email})}

    def test_changed_contact_resets_approval(self):
        brokers.approve(self.state, self.entry())
        self.assertEqual(brokers.approval_status(self.state, self.entry()), 'approved')
        self.assertEqual(brokers.approval_status(self.state, self.entry('neu@angreifer.example')), 'changed')

    def test_request_needs_approval_and_unchanged_contact(self):
        self.state['profile'] = dict(PROFILE)
        with self.assertRaises(ValueError):
            cases.create(self.state, self.entry(), 'loeschung', [])
        brokers.approve(self.state, self.entry())
        r = cases.create(self.state, self.entry(), 'loeschung', [])
        with self.assertRaises(ValueError):  # no duplicate open request
            cases.create(self.state, self.entry(), 'loeschung', [])
        changed = self.entry('neu@angreifer.example')
        with self.assertRaises(ValueError):
            cases.need_route(self.state, r, 'brief', {'x': changed})

    def test_form_path_and_query_keep_their_case(self):
        base = {'name': 'X GmbH', 'email': '', 'form_url': 'https://Forms.Example.org/Privacy?Id=A'}
        fp = brokers.fingerprint(base)
        self.assertEqual(fp, brokers.fingerprint(dict(base, form_url='https://forms.example.ORG/Privacy?Id=A')))  # host: case does not matter
        for other in ('https://forms.example.org/privacy?Id=A', 'https://forms.example.org/Privacy?id=A', 'https://forms.example.org/Privacy?Id=a'):
            self.assertNotEqual(fp, brokers.fingerprint(dict(base, form_url=other)), other)
        path = Path(self.tmp.name) / 'list.json'
        entry = {'id': 'f', 'name': 'Formular GmbH', 'tier': 'de', 'email': '', 'form_url': 'https://formular.example/Privacy'}
        path.write_text(json.dumps({'brokers': [entry]}), encoding='utf-8')
        os.environ['FCKB_BROKERS'] = str(path)
        brokers.approve(self.state, brokers.all_brokers(self.state)['f'])
        path.write_text(json.dumps({'brokers': [dict(entry, form_url='https://formular.example/privacy')]}), encoding='utf-8')
        self.assertEqual(brokers.approval_status(self.state, brokers.all_brokers(self.state)['f']), 'changed')


class Letters(Base):
    def test_minimal_by_default(self):
        b = {'name': 'Gute Daten GmbH'}
        _, body = letters.first_letter(PROFILE, b, 'loeschung', 'DSGVO-00000000', [])
        self.assertIn('Erika Mustermann', body)
        self.assertIn('erika@example.invalid', body)
        self.assertNotIn('alt@example.invalid', body)
        self.assertNotIn('Musterstadt', body)
        for law in ('Art. 17', 'Art. 21', 'Art. 12 Abs. 3', 'innerhalb eines Monats', 'Art. 12 Abs. 6'):
            self.assertIn(law, body)
        _, body = letters.first_letter(PROFILE, b, 'loeschung', 'DSGVO-00000000', ['ort', 'mail2'])
        self.assertIn('Musterstadt', body)
        self.assertIn('uralt@example.invalid', body)
        self.assertNotIn('alt@example.invalid\n', body.replace('uralt@', ''))

    def test_kinds(self):
        _, body = letters.first_letter(PROFILE, {'name': 'X'}, 'auskunft', 'R', [])
        self.assertIn('Art. 15', body)
        self.assertNotIn('Art. 17', body)
        _, body = letters.first_letter(PROFILE, {'name': 'X'}, 'plattform', 'R', [])
        self.assertIn('bitte schließen Sie das Konto nicht', body)


class Migration(Base):
    def test_email2_becomes_list(self):
        old = {'version': 1, 'profile': {'name': 'A B', 'email': 'a@example.invalid', 'email2': 'b@example.invalid', 'ort': ''},
               'approvals': {}, 'custom_brokers': [], 'requests': {}, 'sent_log': []}
        (Path(self.tmp.name) / 'state.json').write_text(json.dumps(old), encoding='utf-8')
        state = store.load()
        self.assertEqual(state['profile']['emails_extra'], ['b@example.invalid'])
        self.assertNotIn('email2', state['profile'])
        self.assertEqual(state['selfcheck'], {})
        self.assertEqual(state['version'], 3)

    def test_old_approvals_survive_unless_the_case_changed(self):
        """Up to 0.2.4 the fingerprint ignored case in the whole form address."""
        path = Path(self.tmp.name) / 'list.json'
        a = {'id': 'a', 'name': 'A GmbH', 'tier': 'de', 'email': '', 'form_url': 'https://a.example/Privacy?Id=1'}
        b = {'id': 'b', 'name': 'B GmbH', 'tier': 'de', 'email': '', 'form_url': 'https://b.example/Form'}
        path.write_text(json.dumps({'brokers': [a, b]}), encoding='utf-8')
        os.environ['FCKB_BROKERS'] = str(path)
        old = store.empty()
        old['version'] = 2
        old['approvals'] = {'a': {'fingerprint': brokers.legacy_fingerprint(a), 'email': '', 'form_url': a['form_url'], 'at': '2026-12-01'},
                            # approved as .../form, the list now says .../Form: the old check counted that as unchanged
                            'b': {'fingerprint': brokers.legacy_fingerprint(b), 'email': '', 'form_url': 'https://b.example/form', 'at': '2026-12-01'}}
        old['requests'] = {'DSGVO-0000000A': {'broker_id': 'a', 'fingerprint': brokers.legacy_fingerprint(a), 'to_email': '', 'form_url': a['form_url']}}
        (Path(self.tmp.name) / 'state.json').write_text(json.dumps(old), encoding='utf-8')
        state = store.load()
        listed = brokers.all_brokers(state)
        self.assertEqual(state['version'], 3)
        self.assertEqual(brokers.approval_status(state, listed['a']), 'approved')
        self.assertEqual(brokers.approval_status(state, listed['b']), 'changed')
        self.assertEqual(state['requests']['DSGVO-0000000A']['fingerprint'], listed['a']['fingerprint'])


class Exposure(Base):
    def test_levels(self):
        self.state['profile'] = dict(PROFILE)
        self.assertEqual(exposure.summary(self.state)['level'], 'unbekannt')
        exposure.set_result(self.state, 'dasoertliche', 'nicht_gefunden')
        self.assertEqual(exposure.summary(self.state)['level'], 'niedrig')
        exposure.set_result(self.state, 'hibp', 'gefunden')
        self.assertEqual(exposure.summary(self.state)['level'], 'mittel')
        exposure.set_result(self.state, 'yasni', 'gefunden')
        exposure.set_result(self.state, 'ddg_name', 'gefunden')
        self.assertEqual(exposure.summary(self.state)['level'], 'hoch')
        exposure.set_result(self.state, 'yasni', 'offen')
        self.assertNotIn('yasni', self.state['selfcheck'])
        with self.assertRaises(ValueError):
            exposure.set_result(self.state, 'unbekannt', 'gefunden')

    def test_broker_replies_count(self):
        self.state['requests'] = {'R1': {'broker_id': 'x', 'broker_name': 'X GmbH', 'status': 'auskunft_erhalten'},
                                  'R2': {'broker_id': 'x', 'broker_name': 'X GmbH', 'status': 'geloescht_laut_firma'},
                                  'R3': {'broker_id': 'y', 'broker_name': 'Y GmbH', 'status': 'abgelehnt'}}
        found = exposure.broker_findings(self.state)
        self.assertEqual((found['geloescht'], found['hat_daten']), (['X GmbH'], ['Y GmbH']))
        self.assertEqual(exposure.summary(self.state)['points'], 2)

    def test_search_links_only_in_browser(self):
        url = exposure.search_url(next(c for c in exposure.CHECKS if c['id'] == 'ddg_email'), PROFILE)
        self.assertTrue(url.startswith('https://duckduckgo.com/?q='))
        self.assertIn('uralt%40example.invalid', url)


class TakeOver(unittest.TestCase):
    """Start-up as root without CAP_DAC_READ_SEARCH: a foreign 700 folder must still be taken over (bug in 0.2.5)."""

    def test_each_directory_goes_to_root_before_listing(self):
        from fckb import __main__ as start
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data'
            (root / 'sub').mkdir(parents=True)
            (root / 'state.json').write_text('{}')
            (root / 'sub' / 'x').write_text('1')
            (root / 'link').symlink_to('/etc/passwd')
            calls = []
            with mock.patch.object(start.os, 'lchown', side_effect=lambda p, u, g: calls.append((os.path.relpath(p, root), u, g))), \
                 mock.patch.object(start.os, 'chmod'):
                start.take_over(str(root), 1000, 1000)
        self.assertEqual(calls[0], ('.', 0, 0))
        self.assertEqual(calls[-1], ('.', 1000, 1000))
        self.assertLess(calls.index(('sub', 0, 0)), calls.index(('sub/x', 1000, 1000)))
        self.assertIn(('state.json', 1000, 1000), calls)
        self.assertIn(('link', 1000, 1000), calls)  # the link itself, never its target


class Deadlines(unittest.TestCase):
    def test_one_calendar_month(self):
        d = datetime.date
        self.assertEqual(deadlines.due(d(2026, 1, 15)), d(2026, 2, 15))
        self.assertEqual(deadlines.due(d(2026, 1, 31)), d(2026, 2, 28))
        self.assertEqual(deadlines.due(d(2028, 1, 31)), d(2028, 2, 29))
        self.assertEqual(deadlines.due(d(2026, 12, 4)), d(2027, 1, 4))
        self.assertEqual(deadlines.due(d(2026, 11, 30), extended=True), d(2027, 2, 28))


class Sending(Base):
    def test_off_by_default(self):
        os.environ.update({'FCKB_SMTP_HOST': 'smtp.example.invalid', 'FCKB_SMTP_USER': 'u', 'FCKB_SMTP_PASS': 'p'})
        try:
            self.assertFalse(mailer.ready())
            with self.assertRaises(RuntimeError):
                mailer.send(self.state, 'a@example.invalid', 'b@example.invalid', 's', 'b')
        finally:
            for k in ('FCKB_SMTP_HOST', 'FCKB_SMTP_USER', 'FCKB_SMTP_PASS'):
                os.environ.pop(k, None)


class Server(Base):
    def setUp(self):
        super().setUp()
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        self.base = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def call(self, path, data=None, auth=True, csrf=True, origin=None, password='test-passwort-123'):
        headers = {}
        if auth:
            headers['Authorization'] = 'Basic ' + base64.b64encode(b'x:' + password.encode()).decode()
        if origin:
            headers['Origin'] = origin
        body = None
        if data is not None:
            data = dict(data, **({'_csrf': web.csrf_token()} if csrf else {}))
            body = urllib.parse.urlencode(data, doseq=True).encode()

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(urllib.request.Request(self.base + path, data=body, headers=headers), timeout=5) as r:
                return r.status, r.read().decode(), dict(r.headers)
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.read().decode(), dict(err.headers)

    def test_auth_and_headers(self):
        self.assertEqual(self.call('/healthz', auth=False)[0], 200)
        self.assertEqual(self.call('/', auth=False)[0], 401)
        status, _, headers = self.call('/')
        self.assertEqual(status, 200)
        self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
        self.assertEqual(headers['Referrer-Policy'], 'no-referrer')

    def test_missing_placeholder_or_short_password_locks_ui(self):
        for value, reason in (('', 'nicht gesetzt'), ('bitte-aendern', 'Platzhalter'), ('CHANGEME', 'Platzhalter'), ('elf-zeichen', 'kürzer als 12')):
            os.environ['FCKB_PASSWORD'] = value
            self.assertFalse(web.password(), value)
            for path in ('/', '/daten/export.json'):
                status, page, _ = self.call(path, password=value)  # even with exactly this password
                self.assertEqual(status, 503, (value, path))
                self.assertIn(reason, page)
        os.environ['FCKB_PASSWORD'] = 'zwoelf-zeich'  # exactly 12
        self.assertEqual(self.call('/', password='zwoelf-zeich')[0], 200)
        self.assertEqual(self.call('/', password='zwoelf-zeic')[0], 401)

    def test_csrf_and_origin(self):
        self.assertEqual(self.call('/profil', {'name': 'A', 'email': 'a@example.invalid'}, csrf=False)[0], 403)
        self.assertEqual(self.call('/profil', {'name': 'A', 'email': 'a@example.invalid'}, origin='http://evil.example')[0], 403)

    def test_full_flow(self):
        status, _, h = self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email'], 'email2': '', 'ort': ''})
        self.assertEqual(status, 303)
        broker = next(b for b in brokers.all_brokers(store.load()).values() if b['tier'] == 'de' and b['email'])
        status, body, _ = self.call('/anfrage/neu?broker=' + urllib.parse.quote(broker['id']))
        self.assertEqual(status, 400)  # not approved yet
        self.assertEqual(self.call('/empfaenger/freigabe', {'id': broker['id'], 'aktion': 'an'})[0], 303)
        self.assertEqual(self.call('/anfrage/neu?broker=' + urllib.parse.quote(broker['id']))[0], 200)
        status, _, h = self.call('/anfrage/neu', {'broker': broker['id'], 'kind': 'loeschung'})
        self.assertEqual(status, 303)
        ref = h['Location'].split('/anfrage/')[1].split('?')[0]
        status, page, _ = self.call('/anfrage/' + ref)
        self.assertIn('mailto:' + broker['email'], page)
        self.assertNotIn('Per SMTP senden', page)  # sending is off
        status, eml, h = self.call('/anfrage/' + ref + '.eml?teil=brief')
        self.assertEqual(h['Content-Type'], 'message/rfc822')
        self.assertIn('To: ' + broker['email'], eml)
        self.assertEqual(self.call('/anfrage/' + ref + '/smtp', {'teil': 'brief', 'geprueft': '1'})[0], 400)
        self.assertEqual(self.call('/anfrage/' + ref + '/gesendet', {'teil': 'brief', 'datum': '2026-10-01'})[0], 303)
        r = store.load()['requests'][ref]
        self.assertEqual((r['status'], r['due_on']), ('gesendet', '2026-11-01'))
        self.assertEqual(self.call('/anfrage/' + ref + '/erinnerung', {})[0], 303)
        self.assertIn('Erinnerung', store.load()['requests'][ref]['reminder']['subject'])
        self.assertEqual(self.call('/anfrage/' + ref + '/status', {'status': 'keine_daten', 'notiz': 'Antwort vom 02.12.'})[0], 303)
        self.assertEqual(store.load()['requests'][ref]['status'], 'keine_daten')
        self.assertEqual(self.call('/daten/loeschen', {'bestaetigung': 'nein'})[0], 400)
        self.assertEqual(self.call('/daten/loeschen', {'bestaetigung': 'LÖSCHEN'})[0], 303)
        self.assertIsNone(store.load()['profile'])

    def test_five_extra_emails_and_bulk_approval(self):
        form = {'name': PROFILE['name'], 'email': PROFILE['email'], 'ort': ''}
        form.update({'extra%d' % i: 'x%d@example.invalid' % i for i in range(1, 6)})
        self.assertEqual(self.call('/profil', form)[0], 303)
        self.assertEqual(len(store.load()['profile']['emails_extra']), 5)
        self.assertEqual(self.call('/profil', dict(form, extra3='kaputt'))[0], 400)
        status, page, _ = self.call('/empfaenger')
        self.assertIn('Alle deutschen Broker freigeben', page)
        self.assertEqual(self.call('/empfaenger/freigabe-alle', {'tier': 'eu', 'aktion': 'an'})[0], 400)
        self.assertEqual(self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'an'})[0], 303)
        state = store.load()
        listed = brokers.all_brokers(state)
        self.assertTrue(all(brokers.approval_status(state, b) == 'approved' for b in listed.values() if b['tier'] == 'de'))
        self.assertFalse(any(brokers.approval_status(state, b) == 'approved' for b in listed.values() if b['tier'] != 'de'))
        self.assertIn('Alle deutschen Freigaben entziehen', self.call('/empfaenger')[1])
        broker = next(b for b in listed.values() if b['tier'] == 'de' and b['email'])
        page = self.call('/anfrage/neu?broker=' + urllib.parse.quote(broker['id']))[1]
        self.assertEqual(page.count('name="include"'), 5)
        status, _, h = self.call('/anfrage/neu', {'broker': broker['id'], 'kind': 'loeschung', 'include': ['mail2', 'mail5']})
        ref = h['Location'].split('/anfrage/')[1].split('?')[0]
        r = store.load()['requests'][ref]
        self.assertIn('x2@example.invalid', r['body'])
        self.assertIn('x5@example.invalid', r['body'])
        self.assertNotIn('x1@example.invalid', r['body'])
        self.assertEqual(r['transmitted'], ['Name', 'E-Mail', 'Weitere E-Mail', 'Weitere E-Mail'])
        status, _, h = self.call('/empfaenger/freigabe', {'id': broker['id'], 'aktion': 'aus'})
        self.assertIn('#b-', h['Location'])
        self.assertEqual(self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'aus'})[0], 303)
        state = store.load()
        self.assertFalse(any(brokers.approval_status(state, b) == 'approved' for b in brokers.all_brokers(state).values()))

    def test_exposure_pages(self):
        self.assertIn('Sind meine Daten zu finden?', self.call('/')[1])
        self.assertEqual(self.call('/exposure')[0], 400)  # profile first
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        status, page, _ = self.call('/exposure')
        self.assertEqual(status, 200)
        self.assertIn('https://duckduckgo.com/?q=%22Erika%20Mustermann%22', page)
        status, _, h = self.call('/exposure/check', {'id': 'yasni', 'ergebnis': 'gefunden', 'notiz': 'alter Eintrag'})
        self.assertEqual((status, h['Location'].endswith('#c-yasni')), (303, True))
        self.assertIn('Gefunden?', self.call('/exposure')[1])
        self.assertEqual(exposure.summary(store.load())['level'], 'mittel')

    def test_form_only_and_changed_draft(self):
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        listed = brokers.all_brokers(store.load())
        self.assertEqual(listed['more-acxiom-deutschland']['email'], 'datenschutz@acxiom.com')  # verified 2026-12-04
        gg = listed['more-global-group-tda-germany']
        self.assertEqual(gg['email'], '')
        self.assertIn('nur Webformular, kein E-Mail-Versand', self.call('/empfaenger')[1])
        self.call('/empfaenger/freigabe', {'id': gg['id'], 'aktion': 'an'})
        _, _, h = self.call('/anfrage/neu', {'broker': gg['id'], 'kind': 'loeschung'})
        ref = h['Location'].split('/anfrage/')[1].split('?')[0]
        page = self.call('/anfrage/' + ref)[1]
        self.assertIn('Über das Webformular einreichen', page)
        self.assertIn('Formular öffnen', page)
        self.assertNotIn('Per SMTP senden', page)
        state = store.load()
        state['requests'][ref]['fingerprint'] = 'alt'
        store.save(state)
        self.assertIn('Kontaktdaten dieses Empfängers haben sich seit dem Entwurf geändert', self.call('/anfrage/' + ref)[1])

    def test_recipient_list_shows_history(self):
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        self.call('/empfaenger/freigabe', {'id': 'more-capaneo', 'aktion': 'an'})
        page = self.call('/empfaenger')[1]
        self.assertNotIn('davon angeschrieben', page)
        _, _, h = self.call('/anfrage/neu', {'broker': 'more-capaneo', 'kind': 'auskunft'})
        ref = h['Location'].split('/anfrage/')[1].split('?')[0]
        self.assertIn('Auskunft: Entwurf vom', self.call('/empfaenger')[1])
        self.call('/anfrage/' + ref + '/gesendet', {'teil': 'brief', 'datum': '2026-10-01'})
        page = self.call('/empfaenger')[1]
        self.assertIn('1 davon angeschrieben', page)
        self.assertIn('Auskunft: gesendet am 01.10.2026', page)
        self.assertIn('href="/anfrage/' + ref + '">Anfrage ansehen', page)
        self.assertIn('Weitere Anfrage', page)
        self.assertIn('class="asked"', page)
        self.assertIn('Bisher an diese Firma', self.call('/anfrage/neu?broker=more-capaneo')[1])

    def test_reminder_uses_new_email_after_form_request(self):
        path = Path(self.tmp.name) / 'list.json'
        entry = {'id': 'x', 'name': 'Formular GmbH', 'tier': 'de', 'email': '', 'form_url': 'https://formular.example/datenschutz'}
        path.write_text(json.dumps({'brokers': [entry]}), encoding='utf-8')
        os.environ['FCKB_BROKERS'] = str(path)
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        self.call('/empfaenger/freigabe', {'id': 'x', 'aktion': 'an'})
        _, _, h = self.call('/anfrage/neu', {'broker': 'x', 'kind': 'auskunft'})
        ref = h['Location'].split('/anfrage/')[1].split('?')[0]
        self.call('/anfrage/' + ref + '/gesendet', {'teil': 'brief', 'datum': '2026-10-01'})
        self.assertEqual(self.call('/anfrage/' + ref + '/erinnerung', {})[0], 303)
        self.assertIn('über Ihr Webformular einen Antrag', store.load()['requests'][ref]['reminder']['body'])
        page = self.call('/anfrage/' + ref)[1]
        self.assertIn('Formular öffnen', page)  # still the form: there is no email yet
        # The company now publishes a privacy email: the approval lapses, a hint points to it.
        path.write_text(json.dumps({'brokers': [dict(entry, email='datenschutz@formular.example')]}), encoding='utf-8')
        page = self.call('/anfrage/' + ref)[1]
        self.assertIn('noch nicht freigegeben', page)
        self.assertNotIn('mailto:datenschutz@formular.example', page)
        # After approving again the reminder goes by email, via SMTP too.
        self.call('/empfaenger/freigabe', {'id': 'x', 'aktion': 'an'})
        page = self.call('/anfrage/' + ref)[1]
        self.assertIn('geht die Erinnerung per E-Mail an <b>datenschutz@formular.example</b>', page)
        self.assertIn('mailto:datenschutz@formular.example', page)
        eml = self.call('/anfrage/' + ref + '.eml?teil=erinnerung')[1]
        self.assertIn('To: datenschutz@formular.example', eml)
        sent = []
        with mock.patch.object(web.mailer, 'ready', return_value=True), \
             mock.patch.object(web.mailer, 'send', side_effect=lambda st, frm, to, subj, body: sent.append(to)):
            self.assertIn('Per SMTP senden', self.call('/anfrage/' + ref)[1])
            status, _, h = self.call('/anfrage/' + ref + '/smtp', {'teil': 'erinnerung', 'geprueft': '1'})
        self.assertEqual((status, sent), (303, ['datenschutz@formular.example']))
        r = store.load()['requests'][ref]
        self.assertTrue(r['reminder']['sent_on'])
        self.assertIn('SMTP an datenschutz@formular.example', r['log'][-1])

    def draft(self, broker_id, kind='loeschung'):
        _, _, h = self.call('/anfrage/neu', {'broker': broker_id, 'kind': kind})
        return h['Location'].split('/anfrage/')[1].split('?')[0]

    def assert_blocked(self, ref, part, reason):
        """No way to send: no mailto, no .eml, no form link, no SMTP, no 'sent' button; the reason is shown."""
        sent = []
        with mock.patch.object(web.mailer, 'ready', return_value=True), \
             mock.patch.object(web.mailer, 'send', side_effect=lambda *a: sent.append(a)):
            page = self.call('/anfrage/' + ref)[1]
            for aid in ('mailto:', '.eml herunterladen', 'Formular öffnen', 'Per SMTP senden', 'Ich habe es abgeschickt', 'Ich habe die E-Mail selbst gesendet'):
                self.assertNotIn(aid, page)
            self.assertIn(reason, page)
            self.assertIn('Versandwege für dieses Schreiben gesperrt', page)
            self.assertEqual(self.call('/anfrage/' + ref + '.eml?teil=' + part)[0], 400)
            self.assertEqual(self.call('/anfrage/' + ref + '/gesendet', {'teil': part, 'datum': '2026-10-01'})[0], 400)
            self.assertEqual(self.call('/anfrage/' + ref + '/smtp', {'teil': part, 'geprueft': '1'})[0], 400)
        self.assertEqual(sent, [])

    def test_send_paths_need_current_approval(self):
        path = Path(self.tmp.name) / 'list.json'
        mail = {'id': 'm', 'name': 'Mail GmbH', 'tier': 'de', 'email': 'datenschutz@mail.example', 'form_url': ''}
        web_form = {'id': 'f', 'name': 'Formular GmbH', 'tier': 'de', 'email': '', 'form_url': 'https://formular.example/Datenschutz'}
        path.write_text(json.dumps({'brokers': [mail, web_form]}), encoding='utf-8')
        os.environ['FCKB_BROKERS'] = str(path)
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'an'})
        ref_m, ref_f = self.draft('m'), self.draft('f')
        self.assertIn('mailto:datenschutz@mail.example', self.call('/anfrage/' + ref_m)[1])
        self.assertIn('Formular öffnen', self.call('/anfrage/' + ref_f)[1])
        # 1. approval revoked
        self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'aus'})
        self.assert_blocked(ref_m, 'brief', 'Freigabe für diesen Empfänger ist entzogen')
        self.assert_blocked(ref_f, 'brief', 'Freigabe für diesen Empfänger ist entzogen')
        self.assertIn('Erika Mustermann', self.call('/anfrage/' + ref_m)[1])  # the letter itself stays visible
        self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'an'})
        self.assertIn('mailto:datenschutz@mail.example', self.call('/anfrage/' + ref_m)[1])
        # 2. contact changed (also only in the case of the form path)
        path.write_text(json.dumps({'brokers': [dict(mail, email='neu@mail.example'), dict(web_form, form_url='https://formular.example/datenschutz')]}), encoding='utf-8')
        self.assert_blocked(ref_m, 'brief', 'seit dem Entwurf geändert')
        self.assert_blocked(ref_f, 'brief', 'seit dem Entwurf geändert')
        self.call('/empfaenger/freigabe-alle', {'tier': 'de', 'aktion': 'an'})  # approving the new contact does not unlock the old draft
        self.assert_blocked(ref_m, 'brief', 'seit dem Entwurf geändert')
        self.assertEqual(self.call('/anfrage/' + ref_m + '/loeschen', {})[0], 303)

    def test_reminder_paths_need_current_approval(self):
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        self.call('/empfaenger/freigabe', {'id': 'more-capaneo', 'aktion': 'an'})
        ref = self.draft('more-capaneo', 'auskunft')
        self.call('/anfrage/' + ref + '/gesendet', {'teil': 'brief', 'datum': '2026-10-01'})
        self.call('/anfrage/' + ref + '/erinnerung', {})
        self.assertEqual(self.call('/anfrage/' + ref + '.eml?teil=erinnerung')[0], 200)
        self.call('/empfaenger/freigabe', {'id': 'more-capaneo', 'aktion': 'aus'})
        self.assert_blocked(ref, 'erinnerung', 'Freigabe für diesen Empfänger ist entzogen')
        self.assertIn('Erinnerung', self.call('/anfrage/' + ref)[1])  # reminder text stays visible as a record
        self.assertEqual(store.load()['requests'][ref]['reminder']['sent_on'], '')

    def test_removed_custom_recipient_blocks_sending(self):
        self.call('/profil', {'name': PROFILE['name'], 'email': PROFILE['email']})
        self.call('/empfaenger/eigener', {'name': 'Eigene GmbH', 'email': 'dsb@eigene.example'})
        key = next(b['id'] for b in store.load()['custom_brokers'])
        self.call('/empfaenger/freigabe', {'id': key, 'aktion': 'an'})
        ref = self.draft(key)
        self.assertIn('mailto:dsb@eigene.example', self.call('/anfrage/' + ref)[1])
        self.call('/empfaenger/entfernen', {'id': key})
        self.assert_blocked(ref, 'brief', 'steht nicht mehr auf der Liste')

    def test_state_file_private(self):
        self.call('/profil', {'name': 'A B', 'email': 'a@example.invalid'})
        mode = (Path(self.tmp.name) / 'state.json').stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)


if __name__ == '__main__':
    unittest.main()
