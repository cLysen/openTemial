# Komponenten

Stand M1. Sprache und Rahmen: Python mit asyncio und aiohttp (siehe [entscheidungen.md](entscheidungen.md)).
Der Code liegt unter `src/opentemial/`.

```
            Heimnetz
 ┌────────┐  ws://…:8765   ┌──────────────────────── openTemial (ein Prozess) ──────────────────────┐
 │ Temial │ ─────────────▶ │ Geräte-Gateway ─▶ Registry/Gerät ◀─ HTTP-API + SSE ◀─ Web-App (:8080)    │
 └────────┘                │  gateway.py        geraet.py          api.py              web/          │
                           │        └──────── protokoll.py (Umschlag, Werte, Grenzen) ─────┘           │
                           └──────────────────────────────────────────────────────────────────────────┘
```

Gerät und Web-App laufen auf **getrennten Ports**. Das Gerät verbindet sich immer mit dem Wurzelpfad
(`/?deviceId=…`), und vor die Web-App kann ein Reverse-Proxy mit Anmeldung, vor den Geräte-Port nicht
(das Gerät kann sich nicht anmelden).

## Protokoll (`protokoll.py`)
- Umschlag für Nachrichten an das Gerät, Antwort auf `bind`, benannte Phasen und Zustände (aus der Original-App).
- `einlesen()` wirft für jede kaputte Nachricht nur `ProtokollFehler`.
- `Bruehparameter`: prüft Temperatur 65–100 °C, Menge 200–500 ml, Ziehzeit 30–300 s, Name, Farbe. Unbekannte Felder
  werden abgelehnt. Ein Aufguss, kein Vorspülen, Start sofort (`startInSeconds` 0), bis diese Felder getestet sind.

## Geräte-Gateway (`gateway.py`)
- Nimmt die WebSocket-Verbindung an, beantwortet `bind`, reicht alles andere an das Gerät weiter.
- Setzt im Handshake `Connection: Upgrade` in der erprobten Schreibweise (das Gerät nimmt auch die
  Kleinschreibung an, siehe [protokoll.md](protokoll.md)).
- Ping alle 30 s. Ein fehlerhaftes Paket beendet weder Verbindung noch Dienst.
- Optional ein Mitschnitt als JSONL (`--mitschnitt`), ohne Pairing-Code, Dateirechte 600.

## Registry und Gerät (`geraet.py`)
- Je Gerät der letzte `deviceStatus`, `brewStatus` und `brewingComplete`, Verbindungsstatus, letzter Kontakt.
- **Warteschlange:** Im Standby ist das Gerät nur kurz alle ca. 41 s verbunden. Befehle warten bis zu 120 s und
  gehen bei der ersten Nachricht der nächsten Verbindung raus, danach verfallen sie.
- **Vorbedingungen** vor dem Brühen: Deckel zu, Kammer da, genug Wasser, Abwassertank da und nicht voll,
  `deviceState` 0, kein laufender Vorgang.
- **Phase:** Kommt nach dem letzten `brewStatus` ein `deviceStatus` mit `deviceState` 0, ist die Phase überholt.
- **Abbruch:** `pause` → warten auf phase 5 (bis 30 s) → `cancel`. Nur in phase 1–3 bzw. 5.
- **Teerunde:** Mehrere Aufgüsse zählt openTemial selbst. Jeder Aufguss ist ein Einzeltee (`teaId` -20) mit derselben
  `uniqueId`; gezählt wird jede Abschlussmeldung mit dieser `uniqueId`, auch „Erneut aufgießen“ am Gerät. Eine
  Abschlussmeldung ohne neuen Vorgang (phase 0–3) seit der letzten ist eine Wiederholung des Geräts und zählt weder
  in der Runde noch im Verlauf. Nach dem letzten Aufguss sendet openTemial `remoteTea done`, ein Abbruch beendet die
  Runde. Beendet das Gerät die Reihe vorher selbst („Beenden“ oder Zeitablauf bei „Erneut aufgießen?“), bleibt die
  Runde fortsetzbar: „Nächster Aufguss“ startet dann denselben Einzeltee aus der Ruhe (`deviceState` 0), bis ein
  anderer Tee fertig wird oder „Fertig“ kommt. „Fertig“ sendet in diesem Fall nichts ans Gerät, es zieht nur das
  Angebot zurück. Die Runde wird mit dem Zustand in `zustand.json` gesichert.
- Verteilt jede Änderung an die Abonnenten der Live-Updates.

## HTTP-API (`api.py`)

| Methode und Pfad | Zweck |
|---|---|
| `GET /api/geraete`, `GET /api/geraete/{serie}` | Status (inkl. `bereit`, `hindernisse`, `phase`, Rohstatus) |
| `POST /api/geraete/{serie}/bruehen` | JSON `{temperatur, menge, ziehzeit, aufguesse?, ziehzeit_plus?, aufwecken?, name?, beschreibung?, farbe?, preset?}`. 202 `gesendet`/`wartet`, 422 ungültig, 409 nicht bereit |
| `POST /api/geraete/{serie}/pause`, `…/fortsetzen`, `…/abbrechen` | Fernsteuerung, 409 wenn nicht möglich |
| `POST /api/geraete/{serie}/naechster-aufguss`, `…/aufguesse-beenden` | Teerunde: nächsten Aufguss senden (ohne Aufwecken, Ziehzeit + `ziehzeit_plus` je weiterem Aufguss) bzw. `remoteTea done` (nach dem Ende am Gerät nur das Angebot zurückziehen) |
| `GET /api/geplant`, `POST /api/geplant`, `PUT/DELETE /api/geplant/{id}` | Geplanter Tee, siehe Planer |
| `GET /healthz` | Erreichbarkeit (`{"status": "ok"}`), ohne Gerätedaten, für Healthchecks und Reverse-Proxys |
| `GET /api/info` | `{version, revision}`: Version aus `pyproject.toml`, Git-Commit des Images (`OPENTEMIAL_REVISION`, sonst leer) |
| `GET /api/grenzen` | Grenzen für das Formular |
| `GET /api/ereignisse` | Server-Sent Events: erst `stand` je Gerät, dann jede Änderung |

## Presets (`presets.py`)
- **Eigene Presets:** JSON-Datei `presets.json` im Datenordner (`--daten`, Standard `~/.local/share/opentemial`),
  atomar geschrieben, gleiche Prüfung wie ein Brühauftrag.
- **App-Presets:** 9 Vorwerk-Sorten mit den Werten aus dem PDF, fest im Code, ohne Vorwerk-Codes.
- **Einstellungen:** `einstellungen.json`, derzeit `appPresetsAus` (ausgeblendete App-Presets).
- API: `GET/POST /api/presets` (`?alle=1` mit ausgeblendeten), `PUT/DELETE /api/presets/{id}` (App-Presets: 403),
  `GET/PUT /api/einstellungen`.

## Planer (`planer.py`)
- **Geplanter Tee:** einmalige Brühaufträge zu einer festen Zeit (frühestens in 1 min, höchstens 7 Tage im Voraus), in
  `geplant.json` im Datenordner (Modus 600, enthält die Seriennummer). Gespeichert werden die Werte wie bei einem
  Brühauftrag (gleiche Prüfung) und optional das Preset, die `uniqueId` entsteht erst beim Senden.
- **Ausführen:** Ein Hintergrund-Task prüft alle 5 s. Ein fälliger Plan geht über `Geraet.bruehen()` raus, mit allen
  Vorbedingungen und der Teerunde. Status: `geplant` → `sendet` (wartet im Standby auf den nächsten Poll, bis 120 s) →
  `gestartet` oder `nicht_gestartet` mit Grund (Hindernis am Gerät, Gerät hat sich nicht gemeldet). **Kein
  Nachholen:** Ist das Gerät nicht bereit, startet nichts. Liegt die Zeit mehr als 10 min zurück (Server war aus),
  wird der Plan `nicht_gestartet`, ebenso ein Plan, der beim Neustart noch im Status `sendet` war.
- **Nach dem Start:** Der Plan merkt sich die `uniqueId` des Auftrags als `reihe`. `GET /api/geplant` liefert dazu
  `ergebnis` aus dem Verlauf (`{aufguesse, abgebrochen}`, `null` solange kein Aufguss fertig ist). Die Web-App zeigt
  „Läuft“, solange die Teerunde mit dieser `reihe` am Gerät offen ist (`runde.reihe`), danach „Fertig“ bzw.
  „Abgebrochen“. Nach jedem fertigen Aufguss (SSE `vorgang`) holt sie die Pläne neu.
- **Warnungen beim Einplanen** (in der Antwort von POST/PUT, blockieren nichts): Hindernisse am Gerät (Deckel, Kammer,
  Wasser, Abwasser, Fehler), erforderliche Wartung (Stufe 2), mehr als 5 min ohne Kontakt, ein anderer Plan desselben
  Geräts innerhalb von 20 min. Die Web-App zeigt dieselben Warnungen schon vor dem Speichern.
- Erledigte Pläne bleiben für „Erneut einplanen“ stehen (höchstens 10). Ändern nur im Status `geplant` (sonst 409),
  Löschen außer während `sendet`.
- API: `GET /api/geplant` (offene nach Zeit, dann erledigte), `POST /api/geplant` mit
  `{serie, zeit (Unix-Sekunden), temperatur, menge, ziehzeit, aufguesse?, ziehzeit_plus?, aufwecken?, name?,
  beschreibung?, farbe?, preset?}` → 201 `{plan, warnungen}`, `PUT /api/geplant/{id}` → 200 `{plan, warnungen}`,
  `DELETE /api/geplant/{id}` → 204. Jede Änderung kommt als SSE-Ereignis `geplant` mit der ganzen Liste.

## Verlauf (`verlauf.py`)
- Jede Abschlussmeldung (`brewingComplete`) wird eine Zeile in SQLite (`verlauf.sqlite3` im Datenordner, Modus 600,
  stdlib `sqlite3`): Zeit, Herkunft (`app` = openTemial, `qr` = Vorwerk-Code, `geraet` = am Gerät eingestellt), Name
  und Farbe (aus dem Auftrag bzw. der Vorwerk-Sorte), Werte, Aufguss n/x, abgebrochen (phase 6 gesehen).
- Statistik ohne abgebrochene Aufgüsse: heute, 7 Tage, gesamt (Anzahl, Menge), je Tag der letzten 14 Tage, häufigste
  Sorten. Tage nach der Ortszeit des Servers (`TZ`).
- Schema-Stand in `PRAGMA user_version` (`SCHEMA_VERSION`). Ältere Datenbanken stellt `_umstellen` beim Start um,
  eine neuere (nach der Rückkehr zu einer alten openTemial-Version) bleibt unangetastet, mit Warnung im Log. Ebenso
  warnen `presets.json` und `geplant.json`, wenn ihr Feld `version` neuer ist als `DATEN_VERSION`.
- API: `GET /api/verlauf` (`?vor=<id>&anzahl=1–100`, Antwort `{eintraege, mehr}`), `DELETE /api/verlauf/{id}`,
  `GET /api/statistik`.
- **Wartung:** Beginn und Ende von `deviceState` 2–6 (Kurzspülung, Reinigung, Entkalken, Restentleerung und die
  Wartung, die das Gerät nach dem Einschalten verlangt, Art `neustart`) als Tabelle
  `wartungen`; `GET /api/wartung` liefert die letzte je Art und die jüngsten Einträge. „Ausgusskammer leeren“ meldet
  das Gerät nicht. Das Gerät zeigt außerdem Empfehlungen (`descaling`, `cleaningShort`, `cleaningLong`,
  `filterChange` = 1/2), die die API als `empfehlungen` ausgibt, und ggf. `errorNumber` (als Hindernis
  „Gerätefehler <n>“). Starten oder abbrechen lässt sich eine Wartung nur am Gerät.

## Web-App (`web/`)
- HTML/CSS/JS ohne Build-Schritt, eine Seite mit Hash-Navigation: `#/` Übersicht, `#/bruehen[/<preset>]`,
  `#/presets`, `#/presets/<id>|neu`, `#/geplant[/<id>|/neu/<id>]`, `#/verlauf`, `#/einstellungen`.
  „Später starten“ auf `#/bruehen` öffnet ein Blatt zur Wahl der Zeit; geplante Tees stehen in der Übersicht. Am Handy wechselt der linke Knopf unten zwischen
  Übersicht und Verlauf (angezeigt wird, was nicht offen ist). Live über `EventSource('/api/ereignisse')`.
- PWA: `manifest.webmanifest` und `sw.js` (beide unter `/`), Icons in `icons/` (aus den eigenen SVGs, erzeugt mit
  `tools/pwa-icons.sh`). Der Service Worker legt die App-Hülle in den Cache (Seite und eigene Dateien: Netz zuerst,
  der Cache nur ohne Verbindung; `vendor/` außer dem Lucide-Sprite: Cache zuerst); `/api/` geht nie über den Cache.
  Passend dazu sendet der Server `Cache-Control: no-cache` für eigene Dateien und `immutable` für die versionierten
  Fremddateien. Browser erlauben Service Worker und Installation nur über HTTPS oder localhost.
- Updates: Die App merkt sich beim Laden `/api/info`. Verbindet sich die Live-Verbindung neu (z. B. nach einem
  Neustart des Servers) und die Version ist eine andere, zeigt sie oben „openTemial wurde aktualisiert“ mit „Neu
  laden“. Die Version steht auch in den Einstellungen. Ablauf für Nutzer: [aktualisieren.md](aktualisieren.md).
- Stil: `css/app.css` (App-Bausteine), `css/opentemial.css` (Farben und eigene Teile).
  Farbschema Auto/Hell/Dunkel (`js/farbschema.js`).
- Fremde Dateien nur frei lizenziert und gepinnt: `vendor/bootstrap-5.3.8` (MIT), `vendor/lucide-1.53.0` (ISC, nur
  die Icons aus `lucide.txt`, erzeugt mit `tools/lucide.py`). Landschaft, Tasse mit losem Tee und Icon sind eigene
  SVG-Zeichnungen.

## Auslieferung
- Version nur in `pyproject.toml`; `opentemial.__version__` liest sie aus den Paket-Metadaten, `REVISION` aus
  `OPENTEMIAL_REVISION` (setzt das Dockerfile aus `ARG REVISION`). Beides steht im Log beim Start und in
  `/api/info`.
- Release-Tag `v<version>` → `.github/workflows/image.yml`: Tests (ruft `tests.yml` auf), Tag gegen
  `pyproject.toml` prüfen, Image für amd64 und arm64 nach `ghcr.io/clysen/opentemial` (Tags `<version>`,
  `<major>.<minor>`, `<major>`, `latest`). Ablauf: [release.md](release.md), Änderungen: [CHANGELOG.md](../CHANGELOG.md).
- `docker-compose.yml` nutzt das fertige Image (`OPENTEMIAL_VERSION`, Standard `latest`) mit festem Projektnamen
  `opentemial`, `docker-compose.bauen.yml` baut stattdessen aus dem Repo.

## Noch offen
- **Setup-Werkzeug** `opentemial setup` (`einrichtung.py`): WLAN und `BaseHost` über das lokale Setup-Protokoll
  setzen (TCP 4478, AES-256-CTR, eigene CRC, siehe [protokoll.md](protokoll.md#rahmenformat-verschlüsselung-und-crc)).
  Ablauf: Seriennummer gegen den QR-Code prüfen, WLAN-Liste holen (Sicherheitstyp daraus), Einstellungen senden.
  `--nur-lesen` ändert nichts. AES aus `cryptography` (Extra `setup`), der Server braucht es nicht.
  Tests gegen ein Fake-Gerät in `tests/test_einrichtung.py`.
- **TLS:** vorerst `ws://` im LAN. Für `wss://` bräuchte es TLS 1.2 mit statischem RSA-Schlüsseltausch
  (siehe [offene-fragen.md](offene-fragen.md) C2).

## Tests (`tests/`)
- Fake-Gerät (`conftest.py`), das sich wie das Temial verbindet und anonymisierte Mitschnitte aus `tests/daten/`
  abspielt: Erstverbindung, Standby-Polls, Fernbrühen, Pause/Fortsetzen, Abbruch.
- `tools/testdaten.py` erzeugt diese Dateien aus `captures/` und prüft, dass keine echten Werte übrig bleiben.
