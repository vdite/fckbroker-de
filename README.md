# fckbroker-de

Selbst betriebener Helfer für DSGVO-Anfragen (Auskunft, Löschung, Widerspruch) an Datenbroker, die für Menschen in Deutschland relevant sind. Er läuft als Docker-App auf ZimaOS/CasaOS oder jedem anderen Docker-Host.

Die Idee stammt von [f-ck_data_brokers](https://github.com/gary23w/f-ck_data_brokers) (MIT), die Umsetzung ist aber bewusst anders. Die Gründe stehen in [ANALYSE.md](ANALYSE.md).

| | f-ck_data_brokers | fckbroker-de |
|---|---|---|
| Empfänger | ~1.650 Einträge, vor allem US-Register; bei Wohnort „EU“ gehen Briefe standardmäßig an alle ohne Regionsangabe | 67 kuratierte Kandidaten (17 DE, 17 EU/international, 33 Plattformen), **keiner vorab freigegeben** |
| Freigabe | Ausschlussliste (`skip`) | Allowlist: Empfänger einzeln freigeben (die deutschen auf Wunsch gesammelt), gebunden an Name/E-Mail/Formular. Ändert sich etwas, verfällt die Freigabe |
| Listen-Updates | `auto` lädt stündlich das kalifornische Register nach, neue Broker bekommen automatisch Briefe | keine. Neue Liste nur mit neuer App-Version und dann trotzdem erst nach deiner Freigabe |
| Meta / Google / LinkedIn | als Plattformen enthalten, angeschrieben nur bei Namenssuche | als Plattformen enthalten, getrennt von den Brokern und wie alle anderen erst nach deiner Freigabe |
| Briefe | Englisch | Deutsch, DSGVO Art. 15 / 17 + 21, Frist „ein Monat“ statt 30 Tage |
| Versand | SMTP oder Sendeseite | Standard: Entwurf, `mailto:`-Link, `.eml`-Download. SMTP nur nach Einschalten, eine Mail pro Bestätigungsklick, Tageslimit |
| Oberfläche | CLI, MCP für KI-Assistenten | Weboberfläche, keine KI, keine externen Abrufe |

## So sieht es aus

| Empfänger prüfen und freigeben, Verlauf pro Firma | Anfrage nach dem Versand: Frist und Antwort eintragen |
|---|---|
| ![Empfängerliste mit Freigaben, Versanddatum und Frist](docs/screenshots/empfaenger.jpg) | ![Anfrage an adsquare: gesendet, Frist läuft](docs/screenshots/anfrage.jpg) |

Echte Antworten auf Anfragen aus der App, persönliche Daten geschwärzt:

| adsquare: Eingangsbestätigung mit eigener Request-ID | AZ Direct: automatische Antwort mit Verweis auf die Monatsfrist |
|---|---|
| ![Bestätigung von adsquare, persönliche Daten geschwärzt](docs/screenshots/antwort-adsquare.jpg) | ![Automatische Antwort von AZ Direct, persönliche Daten geschwärzt](docs/screenshots/antwort-az-direct.jpg) |

## Was die App macht und was nicht

**Macht:** Profil mit möglichst wenig Daten (Pflicht: Name und E-Mail, optional: bis zu fünf weitere E-Mail-Adressen und Ort, jeweils pro Anfrage ankreuzbar). Empfänger einzeln oder die deutschen gesammelt freigeben. **Exposure Level** („Sind meine Daten zu finden?“) aus einem Selbstcheck und den Antworten der Firmen. Schreiben erzeugen und vorher anzeigen, welche Angaben an wen gehen. Selbst senden oder per SMTP senden. Antworten als Status eintragen. Frist nach Art. 12 Abs. 3 DSGVO berechnen (ein Kalendermonat, bei Verlängerung drei). Nach Fristablauf eine Erinnerung erzeugen. Hinweis auf die Beschwerde bei der Aufsichtsbehörde geben. Alles exportieren oder löschen.

**Macht nicht:** Postfach lesen, Links in Antworten anklicken, Formulare ausfüllen, CAPTCHAs umgehen, Ausweise schicken, Beschwerden einreichen, Listen aus dem Internet nachladen, Telemetrie senden. „Gelöscht“ heißt in der App immer „laut Firma“.

**Das Grundrisiko bleibt:** Jede Anfrage verrät dem Empfänger deinen Namen und deine E-Mail-Adresse. Eine Firma, die vorher nichts über dich hatte, hat danach genau diese Angaben. Schreib nur an Firmen, bei denen dir das das Risiko wert ist. Am meisten bringen meist die deutschen Adresshändler; die EU-/Adtech-Einträge kennen dich eher über Cookie-IDs als über deinen Namen.

## Woher das Image kommt

GitHub Actions baut das Image bei jeder Version aus dem getaggten Quellcode, für Intel/AMD (amd64) und ARM (arm64), und legt es in die GitHub Container Registry: `ghcr.io/vdite/fckbroker-de:0.2.6`. Den Ablauf siehst du in [`.github/workflows/image.yml`](.github/workflows/image.yml): erst laufen die Tests, dann wird geprüft, dass das Tag zur Version im Code passt, erst dann wird veröffentlicht. Ein `latest`-Tag gibt es bewusst nicht. Deine Installation ändert sich nur, wenn du selbst die Versionsnummer in deiner YAML-Datei änderst.

Wer keiner Registry vertrauen will, baut das Image selbst (siehe [unten](#image-selbst-bauen-ohne-registry)).

## Installation auf ZimaOS

Dafür gibt es die eigene Datei [`zimaos.yml`](zimaos.yml). Sie enthält die ZimaOS-Angaben (Titel, Icon, Port, Beschreibungen der Einstellungen) und legt die Daten unter `/DATA/AppData/fckbroker-de/data` ab.

1. **App anlegen:** App Store → **+** („Benutzerdefinierte App installieren“) → **Importieren** → `zimaos.yml` hochladen oder den Inhalt einfügen.
2. **Vor „Installieren“** in den Umgebungsvariablen `FCKB_PASSWORD` auf ein eigenes Passwort mit mindestens 12 Zeichen setzen. Mit dem Platzhalter oder einem kürzeren Passwort bleibt die Oberfläche gesperrt.
3. **Öffnen:** über die Kachel im Dashboard oder `http://<zimaos-ip>:8417`. Beim Login den Benutzernamen beliebig wählen, als Passwort `FCKB_PASSWORD` eingeben.

**Auf einem echten ZimaOS ist das noch nicht ausprobiert.** Klappt der Import nicht, geht es per SSH: `FCKB_PASSWORD` in `zimaos.yml` setzen, dann `docker compose -f zimaos.yml up -d`.

**Update:** in den App-Einstellungen das Image-Tag auf die neue Version ändern und speichern. Die Daten in `/DATA/AppData/fckbroker-de/data` bleiben erhalten.

## Installation mit Portainer

1. **Stacks → Add stack → Web editor** → Inhalt von [`portainer-stack.yml`](portainer-stack.yml) einfügen und `FCKB_PASSWORD` ändern (mindestens 12 Zeichen) → **Deploy**. Portainer lädt das Image selbst.
2. Öffnen: `http://<host-ip>:8417`.

Die Daten liegen in `/DATA/AppData/fckbroker-de/data`.

**Umzug aus dem alten Docker-Volume** (Stacks bis 0.2.5 vom 04.12.2026 nutzten das Volume `fckbroker-data`): **vor dem nächsten Neustart von ZimaOS**, sonst sind die Daten weg. Am besten zuerst in der App unter **Daten** alles als JSON exportieren, dann per SSH einmal kopieren, dann den Stack mit der aktuellen `portainer-stack.yml` aktualisieren. Die App übernimmt die kopierten Dateien beim Start selbst.
```sh
docker volume ls | grep fckbroker-data          # Name, z. B. fckbroker_fckbroker-data
sudo mkdir -p /DATA/AppData/fckbroker-de/data
docker run --rm -v <volume-name>:/von:ro -v /DATA/AppData/fckbroker-de/data:/nach alpine cp -a /von/. /nach/
```
Wenn alles da ist, kannst du das alte Volume unter **Volumes** löschen. Mit Images bis 0.2.5 muss `PUID`/`PGID` zum Besitzer des kopierten Ordners passen, sonst bricht der Start mit `PermissionError: … /data` ab; ab 0.2.6 übernimmt die App den Ordner selbst.

**Update auf eine neue Version** (z. B. 0.2.0 → 0.2.6): im Stack die Zeile `image:` auf die neue Version ändern → **Update the stack**. Das Volume bleibt erhalten; Profil, Freigaben und Anfragen werden beim Start automatisch übernommen. Das alte Image kannst du danach unter **Images** löschen.

**Ab 0.2.5 gilt:** Solange `FCKB_PASSWORD` fehlt, auf einem Platzhalter (`bitte-aendern`) steht oder kürzer als 12 Zeichen ist, bleibt die Oberfläche gesperrt. Das gilt auch für den Datenexport. Hast du bisher ein kürzeres Passwort, setz vor dem Update ein längeres.

## Installation mit Docker Compose (andere Linux-Hosts)

`FCKB_PASSWORD` in [`docker-compose.yml`](docker-compose.yml) setzen (mindestens 12 Zeichen), dann `docker compose up -d`. Die Daten liegen in `/DATA/AppData/fckbroker-de/data`.

## Image selbst bauen (ohne Registry)

- **Docker Compose:** `docker compose up -d --build` baut das Image aus dem Projektordner.
- **ZimaOS:** Projektordner aufs Gerät kopieren, per SSH `docker build -t fckbroker-de:0.2.6 .`, dann in `zimaos.yml` `image: fckbroker-de:0.2.6` eintragen und importieren. ZimaOS versucht zuerst, das Image aus dem Netz zu laden, meldet einen Fehler und installiert dann mit dem lokalen Image weiter. So steht es im Quellcode der CasaOS-App-Verwaltung, auf der ZimaOS aufbaut.
- **Portainer (Archiv):** auf einem Mac mit Apple-Chip für Intel/AMD-Server bauen:
  `docker buildx build --platform linux/amd64 --provenance=false --sbom=false -t fckbroker-de:0.2.6 --load . && docker save --platform linux/amd64 fckbroker-de:0.2.6 -o dist/fckbroker-de_0.2.6_amd64.tar`
  Dann in Portainer **Images → Import** und im Stack `image: fckbroker-de:0.2.6` eintragen.

## Hinweise zum Betrieb

Die Daten liegen bei allen drei YAML-Dateien in `/DATA/AppData/fckbroker-de/data/state.json` (Rechte 600). Das ist Absicht: Auf ZimaOS überleben nur eigene Ordner unter `/DATA` einen Neustart, benannte Docker-Volumes werden dabei gelöscht. Gehört der Ordner beim ersten Start root, übernimmt die App ihn und läuft danach als `PUID`/`PGID` (ZimaOS setzt meist 1000). Der Container läuft schreibgeschützt, ohne Capabilities außer CHOWN/SETUID/SETGID für diesen einen Schritt und mit `no-new-privileges`.

**Nicht ins Internet freigeben** (keine Portfreigabe, kein Reverse Proxy ohne zusätzliche Anmeldung). Die App spricht nur HTTP mit Basic Auth und ist fürs Heimnetz hinter NAT gedacht.

**Exporte und Mail-Dateien enthalten personenbezogene Daten.** Leg `fckbroker-de-export.json` und heruntergeladene `.eml`-Dateien nicht in den Projektordner. Brauchst du dort Sicherungen, dann nur im Unterordner `backups/`; er ist wie `state.json`, `*.eml` und die Exportdateien von Git und vom Docker-Build ausgeschlossen.

### Versand per SMTP (optional)

Standardmäßig ist der Versand aus. Du öffnest jeden Entwurf über „Im Mailprogramm öffnen“ oder lädst ihn als `.eml` herunter. Zum Einschalten in den App-Einstellungen setzen:

```
FCKB_SEND_ENABLED=1
FCKB_SMTP_HOST=smtp.example.org   # Port 587 = STARTTLS, 465 = TLS
FCKB_SMTP_USER=...
FCKB_SMTP_PASS=...                # App-Passwort; alternativ FCKB_SMTP_PASS_FILE=/run/secrets/...
FCKB_SMTP_FROM=                   # leer = E-Mail aus dem Profil
FCKB_MAX_PER_DAY=10
```

Nimm am besten ein eigenes Postfach nur für diesen Zweck. Bedenke: Eine neue Adresse kennt der Broker nicht. Dass er dich findet, hängt dann an Name und Ort oder an einer alten Adresse, die du als „weitere E-Mail“ mitschickst.

## Bedienung

1. **Profil:** Name und E-Mail eintragen, dazu bei Bedarf bis zu fünf weitere (alte) Adressen.
2. **Exposure:** Die Selbstcheck-Links (Telefonverzeichnisse, yasni, North Data, DuckDuckGo/Bing, Have I Been Pwned) im eigenen Browser öffnen und „gefunden / nicht gefunden“ eintragen. Der Level (unbekannt/niedrig/mittel/hoch) steht auch auf der Übersicht; wie er berechnet wird, steht auf der Seite.
3. **Empfänger:** Einträge ansehen (Hinweis, Beleg-Link, Prüfdatum) und einzeln **freigeben** oder mit „Alle deutschen Broker freigeben“ gesammelt. Die Gruppe „Deutschland“ ist aufgeklappt; „EU/international“ und „Plattformen“ sind eingeklappt und bewusst getrennt.
4. **Anfrage erstellen:** Art wählen (Löschung + Widerspruch oder Auskunft; bei Plattformen eine Variante, die dein Konto unberührt lässt). Optionale Angaben nur ankreuzen, wenn nötig.
5. **Senden:** Mailprogramm, `.eml`, Kopieren oder SMTP. Danach „gesendet“ erfassen. Damit startet die Monatsfrist. Entziehst du eine Freigabe, entfernst du einen eigenen Eintrag oder ändert sich der Kontakt, sperrt die App für betroffene Entwürfe und Erinnerungen alle Versandwege (Mailprogramm, `.eml`, Formular-Link, SMTP, „gesendet“ erfassen) und nennt den Grund. Das Schreiben selbst bleibt als Verlauf sichtbar.
6. **Antworten eintragen:** z. B. „Keine Daten (laut Firma)“, „Identitätsnachweis angefordert“, „Abgelehnt“. Ist die Frist abgelaufen, erzeugt die App eine Erinnerung. Sie geht an die aktuelle, freigegebene E-Mail-Adresse der Firma, auch wenn die erste Anfrage noch über ein Webformular lief. Hilft auch das nicht, zeigt sie dir den Weg zur Aufsichtsbehörde.

## Brokerliste neu erzeugen

`app/data/brokers_de.json` entsteht reproduzierbar aus einem Checkout des Originals. Die Auswahl steht als Tabelle mit Begründung in `tools/build_de_list.py`:

```sh
git clone https://github.com/gary23w/f-ck_data_brokers.git ../upstream/f-ck_data_brokers
python3 -I tools/build_de_list.py ../upstream/f-ck_data_brokers > app/data/brokers_de.json
git diff app/data/brokers_de.json      # Änderungen prüfen, bevor du ein neues Image baust
```

Das Skript führt keinen Code des Originals aus und bricht ab, wenn ein ausgewählter Eintrag dort verschwunden ist oder zur Dublette wurde. Ändert sich durch ein Update ein Kontakt, verfällt in der App die Freigabe für diesen Empfänger. Bei Formularadressen zählt dabei auch Groß-/Kleinschreibung in Pfad und Query (`/Privacy` ≠ `/privacy`); nur Schema und Hostname sind davon ausgenommen.

## Entwicklung

```sh
python3 -m unittest discover -s tests                     # 31 Tests, nur Testdaten
cd app && FCKB_DATA=/tmp/fckb FCKB_PASSWORD=lokal-test-123 FCKB_PORT=8417 python3 -m fckb
```

Nur Python-Standardbibliothek, keine Abhängigkeiten.

**Neue Version veröffentlichen:** `VERSION` in `app/fckb/__init__.py` und die Image-Zeilen in `zimaos.yml`, `portainer-stack.yml` und `docker-compose.yml` hochzählen, committen, dann ein Tag pushen (`git tag v0.2.6 && git push origin v0.2.6`). Der Workflow baut und veröffentlicht nur, wenn die Tests grün sind und das Tag zur `VERSION` passt.

## Grenzen

- Keine Rechtsberatung. Die Schreiben zitieren DSGVO-Artikel; ob ein Anspruch im Einzelfall besteht (z. B. Ausnahmen nach Art. 17 Abs. 3), entscheidet nicht die App.
- Die Kontaktdaten stammen aus dem Original (dort laut `checked` zwischen 27.11. und 02.12.2026 auf den Firmenseiten gelesen) bzw. aus dem kalifornischen Register. Ich habe sie **nicht einzeln neu geprüft**. Dafür ist die Freigabe pro Empfänger da.
- Auskunfteien (SCHUFA, CRIF, Creditreform …) sind nicht enthalten. Dort ist eine kostenlose Selbstauskunft nach Art. 15 meist sinnvoller als ein Löschantrag; die kannst du als eigenen Eintrag mit der Anfrageart „Auskunft“ anlegen.
