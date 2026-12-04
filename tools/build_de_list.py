#!/usr/bin/env python3
"""Builds app/data/brokers_de.json from a checkout of the upstream project f-ck_data_brokers.

Reads only local JSON files and runs none of the upstream code. Which entries count as
relevant for Germany is decided by hand in the tables below, not by keyword matching.
Every decision carries a reason. Run it again on a newer upstream commit and compare the
output with `git diff`/`diff`: a new or changed recipient never slips in unnoticed.

    python3 -I tools/build_de_list.py ../upstream/f-ck_data_brokers > app/data/brokers_de.json
"""

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

# --- Manual decisions -------------------------------------------------------------------------
# tier: "de"        German company, or consumer data about people in Germany shown on its own pages
#       "eu"        international/EU company whose business makes processing of people in Germany
#                   plausible; not shown individually. Look before approving.
#       "plattform" not a data broker: a service you may hold an account with. Request limited to data outside the account.
# category: adresshandel | personensuche | adtech | b2b-kontaktdaten | marketing | plattform

DE = {
    'more-acxiom-deutschland': ('adresshandel', 'Verbraucher- und Firmendatenbank (Deutschland). Anfragen nur über das Webformular.'),
    'more-arnold-demmerer-partner': ('adresshandel', 'Vermietet Privatadressen (zielgruppenmarketing.de). Datenschutz-E-Mail ist eine Personenadresse.'),
    'more-az-direct': ('adresshandel', 'Adressverlag von Bertelsmann, postalische Werbung.'),
    'more-bedirect-kg': ('adresshandel', 'Adress- und Marketingdaten (Gemeinschaftsunternehmen Bertelsmann/Deutsche Post).'),
    'more-capaneo': ('adresshandel', 'B2C-Zielgruppendaten; früher Schober Information Group.'),
    'more-deutsche-post-direkt': ('adresshandel', 'Consumer-Adressen und Zielgruppendaten der Deutschen Post.'),
    'more-geno-media-circle': ('adresshandel', 'Adressverlag.'),
    'more-global-group-tda-germany': ('adresshandel', 'Adressverlag. Anfragen nur über das Webformular.'),
    'more-media-information-systems-deutschland': ('adresshandel', 'Adress- und Lifestyledaten.'),
    'more-panadress-marketing-intelligence': ('adresshandel', 'Mikrogeografische Daten und Adressdaten.'),
    'more-quadress': ('adresshandel', 'Zielgruppendaten; eigene Sperrseite vorhanden.'),
    'more-rb-information-services': ('adresshandel', 'Adressdaten. Datenschutz-E-Mail ist eine Personenadresse.'),
    'more-egentic': ('marketing', 'Leadgenerierung/E-Mail-Marketing. Im Original ohne Regionsangabe.'),
    'more-yasni': ('personensuche', 'Personensuchmaschine.'),
    'ca-1037': ('adtech', 'adsquare GmbH, Berlin: mobile Standort- und Zielgruppendaten. Steht im kalifornischen Register.'),
    'ca-1118': ('adtech', 'Semasio GmbH, Hamburg: Zielgruppen-/Targetingdaten. Steht im kalifornischen Register. Kontakt ist eine allgemeine info@-Adresse.'),
    'ca-1528': ('b2b-kontaktdaten', 'Dealfront Group GmbH (früher Echobot/Leadfeeder): berufliche Kontaktdaten. Relevant, wenn du berufstätig bist.'),
}

EU = {
    'ca-1416': ('adtech', 'Criteo (frz. Konzern): Retargeting. Kontakt ist der Konzern-DSB.'),
    'more-trade-desk': ('adtech', 'The Trade Desk: Werbeeinkauf, UID2. Anfragen nur über das Formular (TrustArc).'),
    'ca-1464': ('adtech', 'ID5: Identitätsgraph für Werbung, EU-weit aktiv.'),
    'ca-1319': ('adtech', 'Teads/Outbrain: Content-Empfehlungen und Werbung.'),
    'ca-1354': ('adtech', 'Taboola: Content-Empfehlungen und Werbung.'),
    'ca-1089': ('adtech', 'LiveRamp: Identitätsgraph. Registerkontakt ist der US-Kundendienst; EU-Gesellschaft nicht geprüft.'),
    'ca-1066': ('adtech', 'Magnite: Supply-Side-Plattform.'),
    'ca-1350': ('adtech', 'PubMatic: Supply-Side-Plattform.'),
    'ca-1527': ('adtech', 'Eyeota (gehört zu Dun & Bradstreet): Zielgruppendaten-Marktplatz mit Europa-Schwerpunkt.'),
    'ca-1352': ('adtech', 'OnAudience: Zielgruppendaten (PL/UK).'),
    'ca-1710': ('adtech', 'Onfocus SAS / Adagio (FR): Werbeplattform.'),
    'more-companydata-com-consumer-data-b-v': ('adresshandel', 'CompanyData.com (NL): internationale Verbraucherdaten. Kontakt ist eine allgemeine info@-Adresse.'),
    'ca-1137': ('b2b-kontaktdaten', 'ZoomInfo: berufliche Kontakte, auch DACH. Relevant, wenn du berufstätig bist.'),
    'ca-1213': ('b2b-kontaktdaten', 'Cognism (UK): berufliche Kontakte mit Europa-Schwerpunkt. Relevant, wenn du berufstätig bist.'),
    'ca-1052': ('b2b-kontaktdaten', 'Lusha: berufliche Kontakte und Telefonnummern. Relevant, wenn du berufstätig bist.'),
    'ca-1088': ('b2b-kontaktdaten', 'Apollo.io: berufliche Kontakte. Relevant, wenn du berufstätig bist.'),
    'ca-1178': ('b2b-kontaktdaten', 'RocketReach: berufliche Kontakte. Relevant, wenn du berufstätig bist.'),
}

# Platforms with a global or EU request route that are commonly used in Germany. Not data brokers.
PLATFORMS = ['app-adobe', 'app-airbnb', 'app-aliexpress', 'app-apple', 'app-booking-com', 'app-bumble', 'app-discord', 'app-dropbox',
             'app-ebay', 'app-etsy', 'app-microsoft', 'app-netflix', 'app-openai', 'app-paypal', 'app-pinterest', 'app-shop-shopify',
             'app-snapchat', 'app-spotify', 'app-steam-valve', 'app-stripe-and-link', 'app-telegram', 'app-temu', 'app-tiktok',
             'app-tinder', 'app-twitch', 'app-uber', 'app-x-twitter', 'app-zoom',
             'app-facebook', 'app-instagram', 'app-whatsapp', 'app-google', 'app-linkedin']


# Looked at and deliberately left out, so nobody has to check them twice.
EXCLUDED = {
    'ca-1094': 'Experian (US): nur US-Kontakte; der kalifornische Eintrag ist eine DROP-Adresse. Zuständige EU-Gesellschaft nicht geprüft.',
    'ca-1335': 'Experian Marketing Solutions (US): nur US-/CA-DROP-Kontakte; EU-Gesellschaft nicht geprüft.',
    'ca-1340': 'Tapad (Experian): CA-DROP-Adresse; EU-Weg nicht geprüft.',
    'ca-1175': 'Acxiom LLC (US): für Deutschland steht stattdessen die Acxiom Deutschland GmbH auf der Liste.',
    'ca-1507': 'Dun & Bradstreet Inc. (US): für DE bräuchte es den Datenschutzkontakt der D&B Deutschland GmbH; nicht im Original, nicht geprüft.',
    'ca-1026': 'Epsilon (US): Verbrauchergeschäft in Deutschland nicht erkennbar; das Original listet nur die UK-Gesellschaft Abacus.',
    'ca-1520': 'eXelate/Nielsen: Datenmarktplatz, aktuelles DE-Geschäft nicht erkennbar.',
    'ca-1552': 'Nielsen (US): DE-Geschäft sind vor allem Panels mit Einwilligung.',
    'ca-1287': 'Online Advertising Network (PL): polnischsprachiges Werbenetzwerk, kein DE-Schwerpunkt erkennbar.',
    'more-az-direct-sterreich': 'AZ Direct Österreich: Adressen von Menschen in Österreich; nur bei Wohnsitz in AT relevant.',
    'more-sterreichische-post-ag': 'Österreichische Post: Adressen von Menschen in Österreich.',
    'more-dpit': 'DPIT GmbH (AT): Adressen von Menschen in Österreich.',
    'more-az-direct-ag': 'AZ Direct AG (CH): Adressen von Menschen in der Schweiz.',
}

# Reviewed and rejected by upstream (more_brokers.json "looked_at"); German companies, documented here as well.
UPSTREAM_LOOKED_AT_DE = ['HEROLD Business Data GmbH', 'CRIF GmbH', 'Nexiga GmbH', 'Deutsche Post Adress GmbH & Co. KG', 'Regis24 GmbH',
                         'SCHUFA Holding', 'infoscore AG', 'DTM Deutsche Tele Medien GmbH', 'Uniserv GmbH', 'B2B Monster UG haftungsbeschränkt',
                         'Dun & Bradstreet Deutschland GmbH', 'Schober Information Group Deutschland GmbH']

# Contacts checked by hand on the companies' own pages. Win over the upstream values.
VERIFIED = {
    'more-acxiom-deutschland': {
        'email': 'datenschutz@acxiom.com',
        'evidence': 'https://www.acxiom.de/datenschutz/datenschutzinformationen-fuer-verbraucher-und-firmendatenbank/',
        'checked': '2026-12-04',
        'note': 'Verbraucher- und Firmendatenbank (Deutschland). E-Mail der Datenschutzbeauftragten laut Datenschutzinformation für Verbraucher, '
                'Abschnitt 2 und 7 („Der Widerspruch kann formfrei erfolgen … alternativ per E-Mail“). Das Webformular ist optional.',
    },
    'more-global-group-tda-germany': {
        'checked': '2026-12-04',
        'note': 'Adressverlag. Nur Webformular, keine Datenschutz-E-Mail veröffentlicht (Impressum nennt nur info@global-group.de). '
                'Das Formular verlangt Name und Postanschrift (Straße, PLZ, Ort). Für eine reine Werbesperre gibt es eine sofort wirkende Sperrseite: '
                'https://www.global-group.de/sofortige-sperrung',
    },
}

REGISTRY_PAGES = {'ca': 'https://cppa.ca.gov/data_broker_registry/', 'or': 'https://dfr.oregon.gov/business/licensing/data-broker-registry',
                  'tx': 'https://texas-sos.appianportalsgov.com/data-broker-registry'}


def web(url):
    url = str(url or '').strip().split(';')[0].split()[0] if str(url or '').strip() else ''
    if url and not re.match(r'https?://', url, re.I):
        url = 'https://' + url
    return url if re.match(r'https?://[^\s"<>]+$', url) else ''


def git(repo, *args):
    try:
        return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ''


def main(repo):
    repo = Path(repo)
    data = repo / 'src' / 'fuck_data_brokers' / 'data'
    merged = json.loads((data / 'brokers.json').read_text(encoding='utf-8'))['brokers']
    more = json.loads((data / 'more_brokers.json').read_text(encoding='utf-8'))
    raw_more = {e['name']: e for e in more['brokers']}
    raw_apps = {e['name']: e for e in json.loads((data / 'platforms.json').read_text(encoding='utf-8'))['platforms']}
    dead = {a.lower() for a in more.get('dead', {})}

    out = []
    for tier, table in (('de', DE), ('eu', EU), ('plattform', {k: ('plattform', '') for k in PLATFORMS})):
        for key, (category, note) in table.items():
            if key not in merged:
                sys.exit('Upstream no longer has ' + key + ': review the decision.')
            b = merged[key]
            if b.get('same_as') or key in more.get('left_out', {}):
                sys.exit(key + ' is now a duplicate or left out upstream: review the decision.')
            fix = more.get('found', {}).get(key, {})
            email = '' if b['email'].lower() in dead else b['email']
            email = email or fix.get('email', '')
            raw = raw_more.get(b['name']) or raw_apps.get(b['name']) or {}
            prefix = key.split('-')[0]
            out.append({
                'id': key,
                'name': b['name'],
                'tier': tier,
                'category': category,
                'email': email.lower(),
                'form_url': web(fix.get('rights_url') or b.get('rights_url')) or web(b.get('website')),
                'website': web(b.get('website')),
                'evidence': raw.get('evidence') or REGISTRY_PAGES.get(prefix, ''),
                'checked': raw.get('checked', ''),
                'source': {'ca': 'Kalifornisches Datenbroker-Register', 'more': 'Original: more_brokers.json (geprüft)',
                           'app': 'Original: platforms.json'}.get(prefix, prefix),
                'note': note or ('Plattform, kein Datenbroker. Kontaktweg stammt aus dem Original (oft für US-Nutzer erfasst); '
                                 'vor der Freigabe prüfen, ob es eine EU-/DE-Seite gibt.'),
            })

    for entry in out:
        fix = VERIFIED.get(entry['id'])
        if fix:
            entry.update(fix)
            entry['source'] += ' · Kontakt selbst geprüft am ' + fix['checked']

    excluded = [{'id': k, 'name': merged[k]['name'], 'reason': r} for k, r in EXCLUDED.items() if k in merged]
    excluded += [{'id': 'looked_at', 'name': n, 'reason': 'Im Original geprüft und abgelehnt: ' + more['looked_at'][n]} for n in UPSTREAM_LOOKED_AT_DE if n in more['looked_at']]

    chosen = {b['id'] for b in out}
    registry_total = sum(1 for k, v in merged.items() if k.split('-')[0] in ('ca', 'or', 'tx') and not v.get('same_as'))
    result = {
        'about': 'Allowlist-Kandidaten für Menschen mit Wohnsitz in Deutschland. Kein Eintrag ist freigegeben: Jeder Empfänger '
                 'wird in der App einzeln freigegeben. Ändern sich Name, E-Mail oder Formularadresse, verfällt die Freigabe.',
        'generated_from': {'repo': 'https://github.com/gary23w/f-ck_data_brokers', 'commit': git(repo, 'rev-parse', 'HEAD'),
                           'commit_date': git(repo, 'log', '-1', '--format=%cI'), 'generated': datetime.date.today().isoformat()},
        'license': 'Auswahl und Kommentare: MIT. Quelle: f-ck_data_brokers (MIT); Registereinträge sind öffentliche Register '
                   'der US-Bundesstaaten und fallen nicht unter diese Lizenz.',
        'summary': {'total': len(out), 'de': sum(b['tier'] == 'de' for b in out), 'eu': sum(b['tier'] == 'eu' for b in out),
                    'plattform': sum(b['tier'] == 'plattform' for b in out),
                    'us_registry_companies_not_taken': registry_total - sum(1 for k in chosen if k.split('-')[0] in ('ca', 'or', 'tx'))},
        'brokers': out,
        'excluded': excluded,
    }
    json.dump(result, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write('\n')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
