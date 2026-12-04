"""Die Schreiben: Löschung + Widerspruch (Art. 17/21), Auskunft (Art. 15), Plattform-Variante, Erinnerung.

Datenminimierung: Pflicht sind nur Name und E-Mail. Zweite E-Mail und Ort werden nur eingefügt, wenn
du sie für die konkrete Anfrage ankreuzt. Keine Anschrift, kein Geburtsdatum, keine Telefonnummer, kein Ausweis.
"""

KINDS = {
    'loeschung': 'Löschung und Widerspruch (Art. 17 und 21 DSGVO)',
    'auskunft': 'Auskunft (Art. 15 DSGVO)',
    'plattform': 'Plattform: Widerspruch und Löschung außerhalb des Kontos (Art. 17 und 21 DSGVO)',
}
SUBJECTS = {
    'loeschung': 'Antrag auf Löschung (Art. 17 DSGVO) und Widerspruch (Art. 21 DSGVO)',
    'auskunft': 'Antrag auf Auskunft (Art. 15 DSGVO)',
    'plattform': 'Widerspruch (Art. 21 DSGVO) und Antrag auf Löschung (Art. 17 DSGVO)',
}
# Optional details, chosen per request: 'mail1' … 'mail5' (further email addresses in profile order) and 'ort'.
LEGACY_LABELS = {'email2': 'Weitere E-Mail'}


def optional_fields(profile):
    """[(key, label, value)] of the optional details present in the profile."""
    fields = [('mail' + str(i + 1), 'Weitere E-Mail', mail) for i, mail in enumerate(profile.get('emails_extra', []))]
    if profile.get('ort'):
        fields.append(('ort', 'Ort (ohne Straße)', profile['ort']))
    return fields

ID_HINT = ('Ein Ausweisdokument sende ich nicht unaufgefordert. Sollten Sie begründete Zweifel an meiner Identität haben '
           '(Art. 12 Abs. 6 DSGVO), nennen Sie mir bitte die konkret erforderliche, möglichst geringe zusätzliche Angabe.')
PURPOSE = 'Bitte verwenden Sie diese Angaben ausschließlich zur Bearbeitung dieses Antrags (Art. 5 Abs. 1 lit. b DSGVO).'
SAME_NAME = 'Bitte beziehen Sie den Antrag nur auf Datensätze, die eindeutig mir zuzuordnen sind, nicht auf namensgleiche Personen.'

BODY = {
    'loeschung': [
        '1. Widerspruch: Gemäß Art. 21 Abs. 2 DSGVO widerspreche ich der Verarbeitung meiner personenbezogenen Daten zum Zweck der '
        'Direktwerbung einschließlich des damit verbundenen Profilings. Gemäß Art. 21 Abs. 1 DSGVO widerspreche ich außerdem jeder weiteren '
        'Verarbeitung, die Sie auf berechtigte Interessen stützen, insbesondere der Vermietung, dem Verkauf und jeder sonstigen Übermittlung an Dritte.',
        '2. Löschung: Gemäß Art. 17 Abs. 1 DSGVO verlange ich die unverzügliche Löschung aller mich betreffenden personenbezogenen Daten. '
        'Soweit Sie die Daten offengelegt haben, teilen Sie die Löschung bitte gemäß Art. 19 DSGVO den Empfängern mit und nennen Sie mir diese Empfänger.',
        'Stehen einer Löschung gesetzliche Aufbewahrungspflichten entgegen, bitte ich um Einschränkung der Verarbeitung (Art. 18 DSGVO) und um Nennung '
        'der konkreten Rechtsgrundlage. Eine Werbesperrdatei mit den mindestens erforderlichen Angaben, die eine erneute Aufnahme meiner Daten '
        'verhindert, ist mit diesem Antrag vereinbar.',
    ],
    'auskunft': [
        'Gemäß Art. 15 Abs. 1 DSGVO bitte ich um Bestätigung, ob Sie mich betreffende personenbezogene Daten verarbeiten. Falls ja, bitte ich um '
        'Auskunft über diese Daten und über die Verarbeitungszwecke, die Kategorien der Daten, die Empfänger oder Kategorien von Empfängern, '
        'die geplante Speicherdauer, die Herkunft der Daten, soweit Sie sie nicht bei mir erhoben haben (Art. 15 Abs. 1 lit. g), sowie über eine '
        'etwaige automatisierte Entscheidungsfindung einschließlich Profiling (lit. h).',
        'Bitte stellen Sie mir gemäß Art. 15 Abs. 3 DSGVO eine Kopie der Daten zur Verfügung; die erste Kopie ist unentgeltlich.',
    ],
    'plattform': [
        'Ich habe bei Ihnen möglicherweise ein Nutzerkonto. Dieser Antrag betrifft nicht das Konto selbst und nicht die Inhalte, die ich darin '
        'gespeichert habe; bitte schließen Sie das Konto nicht.',
        '1. Widerspruch: Gemäß Art. 21 Abs. 2 DSGVO widerspreche ich der Verarbeitung meiner personenbezogenen Daten für Direktwerbung, '
        'personalisierte Werbung und das damit verbundene Profiling.',
        '2. Löschung: Gemäß Art. 17 Abs. 1 DSGVO verlange ich die Löschung der personenbezogenen Daten über mich, die Sie außerhalb dieses Kontos '
        'verarbeiten, insbesondere Daten, die Sie von anderen Unternehmen, von anderen Websites und Apps oder von anderen Personen erhalten haben.',
        'Falls Sie solche Daten nicht verarbeiten, genügt eine kurze Bestätigung.',
    ],
}


def transmitted(profile, include):
    """Which personal details this letter contains: always name and email, plus what was chosen."""
    chosen = [(label.replace(' (ohne Straße)', ''), value) for key, label, value in optional_fields(profile) if key in include]
    return [('Name', profile['name']), ('E-Mail', profile['email'])] + chosen


def details(profile, include):
    return ['  ' + label + ': ' + value for label, value in transmitted(profile, include)]


def first_letter(profile, broker, kind, ref, include):
    subject = SUBJECTS[kind] + ' – ' + profile['name'] + ' [' + ref + ']'
    answer = ('Bitte erteilen Sie mir die Auskunft' if kind == 'auskunft' else 'Bitte bestätigen Sie mir die ergriffenen Maßnahmen')
    parts = [
        'An: Datenschutz / Verantwortliche Stelle bei ' + broker['name'],
        'Sehr geehrte Damen und Herren,',
        'hiermit mache ich, ' + profile['name'] + ', meine Rechte als betroffene Person nach der Datenschutz-Grundverordnung (DSGVO) geltend. '
        'Es handelt sich um einen Antrag in eigener Sache.',
        *BODY[kind],
        SAME_NAME,
        'Angaben zur Zuordnung:\n' + '\n'.join(details(profile, include)) + '\n' + PURPOSE,
        answer + ' gemäß Art. 12 Abs. 3 DSGVO unverzüglich, spätestens innerhalb eines Monats nach Eingang dieses Schreibens, an meine oben genannte E-Mail-Adresse. '
        'Falls Sie dem Antrag ganz oder teilweise nicht nachkommen, nennen Sie mir bitte die konkreten Gründe (Art. 12 Abs. 4 DSGVO).',
        ID_HINT,
        'Referenz: ' + ref,
        'Mit freundlichen Grüßen\n' + profile['name'],
    ]
    return subject, '\n\n'.join(parts)


def reminder(profile, broker, request):
    sent = request['sent_on']
    subject = 'Erinnerung: ' + request['subject']
    parts = [
        'An: Datenschutz / Verantwortliche Stelle bei ' + broker['name'],
        'Sehr geehrte Damen und Herren,',
        'am ' + german_date(sent) + ' habe ich ' + ('über Ihr Webformular einen Antrag nach der DSGVO gestellt' if request.get('via') == 'formular' else
                                                      'Ihnen einen Antrag nach der DSGVO gesendet') + ' (' + KINDS[request['kind']] + ', Referenz ' + request['ref'] + '). '
        'Die Frist nach Art. 12 Abs. 3 DSGVO ist am ' + german_date(request['due_on']) + ' abgelaufen, ohne dass ich eine abschließende Antwort erhalten habe.',
        'Bitte erledigen Sie den Antrag nun umgehend und bestätigen Sie mir die ergriffenen Maßnahmen. Falls Sie keine Daten über mich verarbeiten, '
        'genügt eine kurze Mitteilung.',
        'Sollte ich bis zum ' + german_date(request['reminder_until']) + ' keine Antwort erhalten, behalte ich mir eine Beschwerde bei der zuständigen '
        'Datenschutzaufsichtsbehörde vor (Art. 77 DSGVO).',
        'Referenz: ' + request['ref'],
        'Mit freundlichen Grüßen\n' + profile['name'],
    ]
    return subject, '\n\n'.join(parts)


def german_date(iso):
    y, m, d = str(iso).split('-')
    return d + '.' + m + '.' + y
