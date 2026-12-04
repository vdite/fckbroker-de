# Analyse: f-ck_data_brokers und warum fckbroker-de anders gebaut ist

Untersucht wurde Commit `42bb4a4cf70558f7c22ef14c372ffb12117e4c76` (03.12.2026) von https://github.com/gary23w/f-ck_data_brokers, Lizenz MIT, Version 1.0.0, ~2.600 Zeilen Python ohne Abhängigkeiten. Die Untersuchung war rein statisch: Der Originalcode wurde nicht ausgeführt, kein Broker wurde kontaktiert. Zeilenangaben beziehen sich auf `src/fuck_data_brokers/`.

Das ist **kein vollständiges Audit** im Sinne von `fckbroker.md` (Phasen A–H). Es enthält nur die Befunde, die für den Bau der App und der DE-Liste wichtig waren.

## Brokerlisten

| Datei | Inhalt |
|---|---|
| `data/brokers.json` | 1.647 Einträge, zusammengeführt: Kalifornien 625, Texas 455, Oregon 397, `more_brokers.json` 109, `platforms.json` 61. 749 davon sind als `same_as` Dubletten markiert; übrig bleiben 711 US-Registerfirmen plus Ergänzungen. |
| `data/more_brokers.json` | 109 geprüfte Nicht-Register-Broker mit `evidence` und `checked`, davon 48 mit `only: ["eu"]`. Dazu `looked_at` (303 geprüft und abgelehnt), `dead`, `found`, `same`, `left_out`. |
| `data/platforms.json` | 61 Plattformen (Facebook, Instagram, WhatsApp, Google, LinkedIn, Apple, Amazon fehlt …), „nie angeschrieben, außer namentlich gewählt“. |

Die sieben Kandidaten aus `fckbroker.md`:

| Kandidat | Im Original | In fckbroker-de |
|---|---|---|
| Acxiom Deutschland GmbH | ja, `only: eu`, nur Formular | DE |
| AZ Direct GmbH | ja, `only: eu` | DE |
| Capaneo GmbH | ja, `only: eu` | DE |
| Global Group TDA Germany GmbH | ja, `only: eu`, nur Formular | DE |
| AZ Direct Österreich GmbH | ja, `only: eu` | ausgeschlossen (Adressen von Menschen in AT) |
| LiveRamp Holdings | ja, kalifornisches Register, US-Kontakt | EU/international, Hinweis „EU-Gesellschaft nicht geprüft“ |
| Experian | ja, mehrere US-Einträge; Kontakte teils `ca_drop_*@experian.com` (CA-DROP) | ausgeschlossen: kein geprüfter EU-Kontakt |

Zusätzlich gefunden: **adsquare GmbH** (Berlin), **Semasio GmbH** (Hamburg) und **Dealfront Group GmbH** (Leipzig) stehen im kalifornischen Register. Es sind deutsche Firmen, und sie sind in der DE-Gruppe.

## Befunde im Code, die für Deutschland relevant sind

1. **Bei Wohnort „EU“ gehen Briefe an alle US-Registerbroker.** `tracker.py:20`: Ein Broker ohne `only` gilt für alle Orte (`broker.get('only', laws.PLACES)`). Für jemanden in Deutschland heißt das: Standardmäßig bekommen rund 700 US-Firmen Name und E-Mail, die meisten ohne erkennbaren Bezug zu Deutschland. Das README sagt das offen („Am I handing my details to brokers who never heard of me? Sometimes, yes.“). Begrenzen lässt es sich nur per Ausschluss (`skip`) oder `--match`, nicht per Allowlist.
2. **Listen-Updates erzeugen automatisch neue Empfänger.** `tracker.py:159-162`: `auto` lädt erst die Liste neu (`roster.load_brokers`, live vom kalifornischen Register, `roster.py:38`) und schreibt dann die nächsten 20 Briefe. Ein neu registrierter oder geänderter Kontakt wird ohne Prüfung zum Empfänger. Im Repository aktualisiert ein GitHub-Workflow die Liste stündlich (`.github/workflows/update-brokers.yml`, `cron: '23 * * * *'`). Wer per `pip install -U` aktualisiert, bekommt also ungeprüfte Kontaktänderungen.
3. **Frist 30 Tage statt „ein Monat“.** `laws.py:35` setzt für die DSGVO 30 Tage. Der Brief selbst nennt korrekt „within one month“. Nach Art. 12 Abs. 3 DSGVO ist ein Kalendermonat maßgeblich (Verordnung 1182/71); je nach Monat weicht das um ein bis zwei Tage ab.
4. **Briefe nur auf Englisch** (`templates.py:21`, `laws.py`). Das ist rechtlich zulässig, für deutsche Adresshändler aber unüblich.
5. **CA-DROP-Adressen als Empfänger.** Vier Registereinträge nutzen `ca_drop_*@experian.com`. Das sind Adressen für Kaliforniens DROP-System, nicht für DSGVO-Anfragen.
6. **KI kann senden.** Das MCP-Tool `fdb_send` (`mcp_server.py:85-88`) sendet bis zu 20 Mails, sobald `FDB_SMTP_PASS` gesetzt ist. Die Rückfrage bei der Person ist nur eine Anweisung an die KI, keine technische Sperre.
7. **Netzwerkziele:** Registerabruf (`registry.py:95`), Abruf von Formularseiten beim Broker (`formcheck.py:99`, nur auf Anfrage, ohne Cookies, mit Domain-Prüfung bei Weiterleitungen), SMTP und IMAP zum eigenen Mailprovider. Telemetrie oder sonstige Ziele habe ich nicht gefunden.
8. **Positiv:** Das Passwort wird nicht gespeichert (`outbound.py`), TLS mit Zertifikatsprüfung, `state.json` bekommt 0600 (`storage.py:33`, allerdings erst nach dem Schreiben; Entwürfe in `outbox/` behalten die Standardrechte). Keine Anschrift, kein Geburtsdatum, kein Ausweis. Die IMAP-Auswertung handelt nur bei Mails von der Broker-Domain mit Referenz. Links in Antworten werden nie geklickt. Es gibt Tests; laut README prüft die CI außerdem auf geleakte Daten (nicht nachgeprüft).

## Konsequenzen für fckbroker-de

| Befund | Umsetzung |
|---|---|
| 1 | Allowlist statt Ausschlussliste; standardmäßig ist nichts freigegeben (`brokers.py`, `cases.need_approved`) |
| 2 | Keine Listen-Updates zur Laufzeit; die Freigabe hängt an einem Fingerabdruck aus Name, E-Mail und Formular. Vor dem Senden wird erneut geprüft (`cases.check_unchanged`) |
| 3 | Kalendermonat mit Monatsende-Regel (`deadlines.py`), Verlängerung auf drei Monate |
| 4 | Deutsche Schreiben, Art. 15 und Art. 17 + 21 getrennt wählbar, Plattform-Variante ohne Kontolöschung |
| 5 | Experian/Tapad ausgeschlossen, Begründung in `brokers_de.json` → `excluded` |
| 6 | Keine KI-Schnittstelle. SMTP standardmäßig aus, eine Mail pro bestätigtem Klick, Tageslimit |
| 7 | Keine ausgehenden Verbindungen außer SMTP (wenn eingeschaltet); CSP `default-src 'none'`, `Referrer-Policy: no-referrer` |
| Wunsch | Meta, Google, LinkedIn: zuerst ausgeschlossen und im Code gesperrt. Ab 0.2.3 wieder als normale Plattformen enthalten, weil ohnehin jeder Empfänger einzeln freigegeben werden muss |

## Was die DE-Liste nicht leistet

- Die Kontakte wurden **nicht neu verifiziert**. Sie stammen aus dem Original (Firmenseiten, gelesen 27.11. bis 02.12.2026) oder aus dem kalifornischen Register (ohne Prüfdatum).
- Die Einstufung „EU/international“ beruht auf dem Geschäftsmodell, nicht auf einem Beleg, dass gerade Daten über Menschen in Deutschland verarbeitet werden.
- Deutschland-relevante Firmen, die weder im Original noch in einem US-Register stehen, fehlen. Beispiele zum Recherchieren: Dun & Bradstreet Deutschland, Auskunfteien (nur Art. 15 sinnvoll), weitere Adressverlage. Das Original hat einige davon geprüft und abgelehnt; die Gründe stehen in `brokers_de.json` → `excluded`.
