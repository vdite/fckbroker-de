"""Can my data be found? Exposure level from self-checks and broker replies.

The app fetches nothing itself. The check links open in your own browser; you mark the result.
The level is a rough guide, not a measurement: it counts only what you checked or a company confirmed.
"""

import urllib.parse

from . import deadlines

# weight: points per finding. Public findings (directory, people search, search engine) weigh more than a leak.
CHECKS = [
    {'id': 'dasoertliche', 'group': 'Telefon- und Adressverzeichnisse', 'name': 'Das Örtliche', 'url': 'https://www.dasoertliche.de/', 'weight': 2,
     'what': 'Nach deinem Namen und Ort suchen.',
     'if_found': 'Einträge in Telefonverzeichnissen kommen von deinem Telefonanbieter. Dort kannst du den Eintrag ändern oder löschen lassen.'},
    {'id': 'dastelefonbuch', 'group': 'Telefon- und Adressverzeichnisse', 'name': 'Das Telefonbuch', 'url': 'https://www.dastelefonbuch.de/', 'weight': 2,
     'what': 'Nach deinem Namen und Ort suchen.',
     'if_found': 'Wie bei Das Örtliche: Eintrag über deinen Telefonanbieter ändern oder löschen lassen.'},
    {'id': '11880', 'group': 'Telefon- und Adressverzeichnisse', 'name': '11880.com', 'url': 'https://www.11880.com/', 'weight': 2,
     'what': 'Nach deinem Namen und Ort suchen.',
     'if_found': 'Eintrag über deinen Telefonanbieter oder direkt bei 11880 löschen lassen.'},
    {'id': 'yasni', 'group': 'Personensuche', 'name': 'yasni', 'url': 'https://www.yasni.de/', 'weight': 2,
     'what': 'Nach deinem Namen suchen.',
     'if_found': 'yasni steht in deiner Empfängerliste (Deutschland): Löschanfrage stellen.'},
    {'id': 'northdata', 'group': 'Firmen- und Registerdaten', 'name': 'North Data', 'url': 'https://www.northdata.de/', 'weight': 1,
     'what': 'Nur relevant, wenn du Geschäftsführer, Gesellschafter oder Inhaber bist oder warst.',
     'if_found': 'Die Angaben stammen meist aus Handelsregister und Bekanntmachungen. Eine Löschung ist dort oft nicht durchsetzbar; '
                 'ein Widerspruch nach Art. 21 DSGVO beim Betreiber ist möglich (als eigenen Empfänger anlegen).'},
    {'id': 'ddg_name', 'group': 'Suchmaschinen', 'name': 'DuckDuckGo: dein Name', 'search': 'name', 'engine': 'https://duckduckgo.com/?q=', 'weight': 2,
     'what': 'Die ersten Ergebnisseiten durchsehen: Treffen sie auf dich zu?',
     'if_found': 'Treffer zeigen auf Websites. Bitte zuerst den Betreiber der Website um Löschung. Suchmaschinen entfernen Treffer zu deinem Namen '
                 'auf Antrag (Recht auf Vergessenwerden, Art. 17 DSGVO) über ihr eigenes Formular.'},
    {'id': 'bing_name', 'group': 'Suchmaschinen', 'name': 'Bing: dein Name', 'search': 'name', 'engine': 'https://www.bing.com/search?q=', 'weight': 2,
     'what': 'Die ersten Ergebnisseiten durchsehen: Treffen sie auf dich zu?',
     'if_found': 'Wie bei DuckDuckGo: erst beim Betreiber der Website löschen lassen, dann bei Bing die Entfernung des Treffers beantragen.'},
    {'id': 'ddg_email', 'group': 'Suchmaschinen', 'name': 'DuckDuckGo: deine E-Mail-Adressen', 'search': 'emails', 'engine': 'https://duckduckgo.com/?q=', 'weight': 2,
     'what': 'Stehen deine Adressen öffentlich auf Websites oder in Listen?',
     'if_found': 'Betreiber der Website um Löschung bitten; bei Listen von Adresshändlern eine Löschanfrage stellen.'},
    {'id': 'hibp', 'group': 'Datenlecks', 'name': 'Have I Been Pwned', 'url': 'https://haveibeenpwned.com/', 'weight': 1,
     'what': 'Jede deiner E-Mail-Adressen einzeln eingeben. Der Dienst ist seriös, erfährt aber die Adresse.',
     'if_found': 'Ein Leak lässt sich nicht löschen. Passwörter der betroffenen Dienste ändern und die Zwei-Faktor-Anmeldung einschalten.'},
]
RESULTS = {'gefunden': 'gefunden', 'nicht_gefunden': 'nicht gefunden', 'offen': 'noch nicht geprüft'}
LEVELS = {
    'unbekannt': ('Unbekannt', 'Noch nichts geprüft und keine Antworten. Starte mit dem Selbstcheck.'),
    'niedrig': ('Niedrig', 'Bisher keine Funde. Das heißt nicht, dass nirgends Daten liegen: Nicht jeder Broker ist öffentlich durchsuchbar.'),
    'mittel': ('Mittel', 'Einzelne Funde. Kümmere dich zuerst um öffentlich sichtbare Einträge.'),
    'hoch': ('Hoch', 'Mehrere Funde oder Firmen, die Daten über dich bestätigt haben. Arbeite die Liste unten ab.'),
}


def search_url(check, profile):
    if 'url' in check:
        return check['url']
    if check['search'] == 'name':
        query = '"' + profile['name'] + '"'
    else:
        query = ' OR '.join('"' + mail + '"' for mail in [profile['email']] + profile.get('emails_extra', []))
    return check['engine'] + urllib.parse.quote(query)


def set_result(state, check_id, result, note=''):
    if check_id not in {c['id'] for c in CHECKS} or result not in RESULTS:
        raise ValueError('Unbekannter Selbstcheck.')
    if result == 'offen':
        state['selfcheck'].pop(check_id, None)
    else:
        state['selfcheck'][check_id] = {'result': result, 'on': deadlines.today().isoformat(), 'note': ' '.join(str(note).split())[:300]}


def broker_findings(state):
    """Per company the clearest known state from the replies. 'Deleted' outranks 'holds data'."""
    by_broker = {}
    for r in state['requests'].values():
        by_broker.setdefault(r['broker_id'], {'name': r['broker_name'], 'states': set()})['states'].add(r['status'])
    out = {'hat_daten': [], 'geloescht': [], 'keine_daten': [], 'offen': []}
    for broker in by_broker.values():
        s = broker['states']
        key = ('geloescht' if 'geloescht_laut_firma' in s else 'hat_daten' if s & {'auskunft_erhalten', 'abgelehnt'} else
               'keine_daten' if 'keine_daten' in s else 'offen')
        out[key].append(broker['name'])
    return {k: sorted(v, key=str.lower) for k, v in out.items()}


def summary(state):
    checks = state.get('selfcheck', {})
    found = [c for c in CHECKS if checks.get(c['id'], {}).get('result') == 'gefunden']
    done = [c for c in CHECKS if checks.get(c['id'], {}).get('result') in ('gefunden', 'nicht_gefunden')]
    brokers = broker_findings(state)
    points = sum(c['weight'] for c in found) + 2 * len(brokers['hat_daten'])
    answered = len(brokers['hat_daten']) + len(brokers['geloescht']) + len(brokers['keine_daten'])
    level = 'unbekannt' if not done and not answered else 'niedrig' if points == 0 else 'mittel' if points <= 3 else 'hoch'
    return {'level': level, 'points': points, 'found': found, 'checked': len(done), 'total_checks': len(CHECKS), 'brokers': brokers, 'answered': answered}
