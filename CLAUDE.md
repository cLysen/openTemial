# CLAUDE.md

openTemial ist eine lokale Cloud für die Teemaschine Vorwerk Temial. Die Hauptthemen sind die lokale Cloud und eine
Web-App/PWA zur Fernsteuerung (QR-Presets sind gestrichen). Ziele und Umfang stehen in [docs/vision.md](docs/vision.md), offene Punkte in
[docs/roadmap.md](docs/roadmap.md) (Erledigtes wird dort entfernt, nicht abgehakt).

## Grundsätze

- **Eigenes Projekt.** Freemial ist nur eine Wissensquelle ([docs/referenz/freemial.md](docs/referenz/freemial.md)).
  openTemial steht unter **MIT**. Deshalb keinen Freemial-Code (AGPL-3.0-or-later) kopieren oder übersetzen, nur
  nach der Protokollbeschreibung und eigenen Beobachtungen (Mitschnitte) arbeiten. Die Freemial-CLI nur als Werkzeug
  benutzen, nicht ins Repo legen.
- Entschieden sind Python + aiohttp, eine Web-App ohne Build-Schritt, ein eigenes Repo und Docker Compose als Hauptweg, siehe [docs/entscheidungen.md](docs/entscheidungen.md). Lizenz: MIT. Neue Grundsatzfragen nicht stillschweigend festlegen, sondern nachfragen und dort eintragen.
- Nicht im Umfang: MQTT/Home Assistant, Teedatenbank-Nachbau, Firmware-Verteilung.

## Code

- Paket unter `src/opentemial/`, Aufbau in [docs/komponenten.md](docs/komponenten.md). Tests mit `uv run pytest`.
  Neue Abhängigkeiten nur nach Rückfrage, Versionen über `uv.lock`.
- Bezeichner, Kommentare und Meldungen auf Deutsch. Protokollfelder behalten ihre Originalnamen.
- Testdaten nur über `tools/testdaten.py` aus `captures/` erzeugen.
- Web-App (`src/opentemial/web/`): Handy zuerst, Grün/Weiß nach dem Vorbild des Temial (kein Nachbau der Vorwerk-App).
  Icons nur aus Lucide (`lucide.txt`, dann `python3 -I tools/lucide.py`). Alles im Repo muss frei nutzbar sein:
  keine fremden Bilder, Illustrationen selbst als SVG.

## Doku

- Doku und Code-Kommentare auf Deutsch.
- `docs/` ist die maßgebliche Wissensbasis. `tmp/` ist privat und wird nicht versioniert. `tmp/plan.md` ist nur eine
  Recherche-Notiz und kein Umsetzungsplan.
- Aussagen über Gerät und Protokoll mit **[belegt]**, **[abgeleitet]** oder **[offen]** kennzeichnen und eine Quelle
  angeben. Beantwortete Fragen in [docs/offene-fragen.md](docs/offene-fragen.md) nachtragen.

## Daten und Sicherheit

- Mitschnitte vom echten Gerät enthalten Seriennummer und Pairing-Code. Sie liegen in `captures/` (gitignored). Vor dem
  Einchecken als Testdaten anonymisieren.
- Keine privaten Gerätedaten (Seriennummer, Pairing-Code, IP, Hostname, WLAN-Daten) in versionierte Dateien schreiben.
- Fremde Downloads (Repo-Klone, `npm pack`) außerhalb des Repos ablegen und nichts daraus ausführen. Versionen pinnen,
  kein `npx -y`.
- Befehle mit Hardware-Wirkung (`brewTea`, Setup-Befehle usw.) nur nach Rückfrage und unter Aufsicht am Gerät senden.
- Werte außerhalb der Gerätegrenzen bringen die Firmware zum Absturz (z. B. `brewTea` mit 50 °C, siehe
  `docs/protokoll.md`). Grenztests nur nach ausdrücklicher Freigabe, und Parameter immer serverseitig prüfen.
  Passive Beobachtung (Ping, Portscan, Mitschnitt) ist unkritisch.
