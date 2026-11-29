<div align="center">

<img src="src/opentemial/web/icon.svg" width="96" alt="openTemial">

# openTemial

**Deine Temial-Teemaschine wieder vernetzt: lokal, privat, ohne Hersteller-Cloud.**

[![Tests](https://img.shields.io/github/actions/workflow/status/cLysen/openTemial/tests.yml?branch=main&style=flat-square&label=Tests&labelColor=0f3d22&color=1f7a35)](https://github.com/cLysen/openTemial/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/cLysen/openTemial?style=flat-square&label=Release&labelColor=0f3d22&color=1f7a35)](CHANGELOG.md)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-8cc63f?style=flat-square&labelColor=0f3d22)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-1f7a35?style=flat-square&logo=python&logoColor=white&labelColor=0f3d22)](pyproject.toml)
[![aiohttp](https://img.shields.io/badge/aiohttp-3.14-1f7a35?style=flat-square&logo=aiohttp&logoColor=white&labelColor=0f3d22)](https://docs.aiohttp.org/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-1f7a35?style=flat-square&logo=docker&logoColor=white&labelColor=0f3d22)](docker-compose.yml)
[![PWA](https://img.shields.io/badge/Web--App-PWA-1f7a35?style=flat-square&logo=pwa&logoColor=white&labelColor=0f3d22)](#als-app-installieren)
<br>
[![Bootstrap 5.3](https://img.shields.io/badge/Bootstrap-5.3-3fa045?style=flat-square&logo=bootstrap&logoColor=white&labelColor=0f3d22)](https://getbootstrap.com/)
[![Lucide Icons](https://img.shields.io/badge/Icons-Lucide-3fa045?style=flat-square&logo=lucide&logoColor=white&labelColor=0f3d22)](https://lucide.dev/)
[![uv](https://img.shields.io/badge/uv-gepinnt-3fa045?style=flat-square&logo=uv&logoColor=white&labelColor=0f3d22)](https://docs.astral.sh/uv/)
[![Ohne Build-Schritt](https://img.shields.io/badge/Build--Schritt-keiner-3fa045?style=flat-square&labelColor=0f3d22)](docs/entscheidungen.md)
[![Vorwerk-Cloud](https://img.shields.io/badge/Vorwerk--Cloud-nicht%20n%C3%B6tig-8cc63f?style=flat-square&labelColor=0f3d22)](#worum-es-geht)

[Schnellstart](#schnellstart) · [Anleitung Einrichtung](docs/einrichtung.md) · [Funktionen](#was-opentemial-kann) · [Doku](docs/README.md) · [English](#english-summary)

</div>

<table align="center">
  <tr>
    <td align="center"><img src="docs/bilder/uebersicht.png" width="160" alt="Übersicht"><br><sub>Übersicht</sub></td>
    <td align="center"><img src="docs/bilder/bruehen.png" width="160" alt="Tee zubereiten"><br><sub>Tee zubereiten</sub></td>
    <td align="center"><img src="docs/bilder/ziehen.png" width="160" alt="Aufguss läuft"><br><sub>Aufguss läuft</sub></td>
    <td align="center"><img src="docs/bilder/verlauf.png" width="160" alt="Verlauf"><br><sub>Verlauf</sub></td>
    <td align="center"><img src="docs/bilder/uebersicht-dunkel.png" width="160" alt="Dunkles Farbschema"><br><sub>Dunkel</sub></td>
  </tr>
</table>

## Worum es geht

Vorwerk hat die vernetzten Dienste des Temial abgeschaltet. Seitdem ist die Fernsteuerung per App tot, am Gerät
bleiben nur die manuellen Einstellungen und die von Vorwerk veröffentlichten QR-Codes.

**openTemial bringt die Fernsteuerung zurück, komplett im eigenen Netz.** Ein kleiner Server ersetzt die
Hersteller-Cloud, eine Web-App auf dem Handy steuert das Gerät. Keine Konten, keine Cloud, keine Telemetrie.

```mermaid
flowchart LR
    handy["📱 Handy<br/>Web-App / PWA"] -- "HTTP + Live-Updates<br/>Port 8080" --> server["🍃 openTemial<br/>Server im Heimnetz"]
    temial["🫖 Temial"] -- "WebSocket<br/>Port 8765" --> server
    laptop["💻 Laptop<br/>nur einmalig"] -. "opentemial setup<br/>Setup-WLAN des Geräts" .-> temial
    classDef gruen fill:#1f7a35,stroke:#0f3d22,color:#ffffff
    classDef hell fill:#8cc63f,stroke:#1d6b30,color:#0f3d22
    classDef leise fill:#f3f1ea,stroke:#8cc63f,color:#0f3d22
    class server gruen
    class handy,temial hell
    class laptop leise
```

## Was openTemial kann

| | |
|---|---|
| 🍵 **Fernbrühen** | Temperatur (65–100 °C), Menge (200–500 ml), Ziehzeit und Aufwecken einstellen und starten |
| ⏰ **Später starten** | abends Tee in die Kammer, „morgen 7:00“ einplanen; der Server startet ihn, warnt schon beim Einplanen (z. B. zu wenig Wasser) und zeigt, falls er nicht starten konnte, den Grund |
| 🔁 **Mehrere Aufgüsse** | Aufguss-Reihen mit bis zu 6 Aufgüssen, „Nächster Aufguss“ per Knopfdruck |
| ⏯️ **Live-Steuerung** | Fortschrittsring in Echtzeit, Pause, Fortsetzen, Ziehen vorzeitig beenden, Abbruch |
| 🔖 **Presets** | die 9 Sorten aus Vorwerks QR-Codes als Vorlage, eigene Presets mit Farbe und Namen |
| 📊 **Verlauf** | alle Aufgüsse mit Statistik: heute, 7 Tage, Lieblingssorte, Tagesbalken |
| 🧽 **Wartung** | Kurzspülung, Reinigung, Entkalken und Restentleerung im Blick, mit den Empfehlungen des Geräts |
| 📲 **App-Gefühl** | Handy zuerst, installierbar als PWA, helles und dunkles Farbschema |
| 🔧 **Eigenes Setup** | `opentemial setup` stellt das Gerät auf deinen Server um, ohne Werksreset |
| 🛡️ **Sicher begrenzt** | der Server prüft alle Werte, bevor sie das Gerät erreichen (die Firmware tut es nicht) |

Die Original-QR-Codes von Vorwerk funktionieren mit Firmware 4.6.4 weiterhin offline (siehe
[docs/qr-codes.md](docs/qr-codes.md)). Vorwerk hatte sie als PDF „Temial-Codes für deine Lieblingsteesorten“ (2023)
veröffentlicht. Das PDF liegt nicht im Repo; wer es braucht, muss es im Netz suchen. Eigene QR-Codes sind nicht
möglich, weil die Codes signiert sind.

## Schnellstart

> [!NOTE]
> **Du brauchst:** einen Temial mit Firmware 4.6.4 (nur damit erprobt), einen Rechner, der dauerhaft im Heimnetz
> läuft (z. B. Raspberry Pi mit 64-Bit-System oder NAS) mit Docker und einer **festen IP-Adresse**, und für das einmalige Setup einen
> Laptop mit WLAN, git und [uv](https://docs.astral.sh/uv/). Die IP-Adresse wird beim Setup fest ins Gerät
> geschrieben. Ändert sie sich, muss das Setup wiederholt werden.

**1. Server starten** (auf dem Server)

```sh
mkdir opentemial && cd opentemial
curl -fsSLO https://raw.githubusercontent.com/cLysen/openTemial/main/docker-compose.yml
docker compose up -d
```

Docker lädt das fertige Image (amd64 und arm64) von `ghcr.io/clysen/opentemial`. Die Web-App läuft jetzt unter
`http://<server>:8080`, das Gerät wird sich auf Port `8765` verbinden.

> [!TIP]
> **Port schon belegt?** Lege neben `docker-compose.yml` eine `.env` an (Vorlage [.env.example](.env.example)), zum
> Beispiel mit `WEB_PORT=8081` oder `GERAETE_PORT=8766`, und rufe `docker compose up -d` erneut auf. Den Geräte-Port
> vor dem Setup festlegen, denn er wird ins Gerät geschrieben.

**2. Gerät umstellen** (einmalig, auf dem Laptop)

Im Heim-WLAN das Setup-Werkzeug installieren:

```sh
uv tool install 'opentemial[setup] @ git+https://github.com/cLysen/openTemial'
```

Dann am Temial „Connect“ wählen, den QR-Code mit dem Handy auslesen, den Laptop mit dem WLAN `Temial-XXXXX`
verbinden und:

```sh
opentemial setup --ssid "<Heim-WLAN>" --basehost http://<server-ip>:8765
```

👉 **Jeder Schritt mit Bildschirmausgaben und Fehlerhilfe: [Anleitung Einrichtung](docs/einrichtung.md).**

**3. Loslegen.** Laptop zurück ins Heim-WLAN, nach etwa 10 Sekunden zeigt die Web-App „Verbunden“. Kanne unterstellen,
Tee brühen. 🍵

> [!IMPORTANT]
> - Die Web-App hat **keine Anmeldung**. Nur im eigenen Netz betreiben oder einen Reverse-Proxy mit Anmeldung
>   davorschalten (siehe [Betrieb](#betrieb)).
> - Das Gerät fragt beim Start die Zeitserver `ts.prod.temial.de` und `ts.il.temial.com.cn` (NTP) an. Ob es ohne
>   erreichbaren Zeitserver vollständig funktioniert, ist nicht geprüft. Wer einen eigenen NTP-Server hat, kann beide
>   Namen per DNS darauf zeigen lassen.

## Betrieb

```sh
docker compose logs -f                          # Log ansehen
docker compose pull && docker compose up -d     # Update auf das neueste Release
```

- **Updates:** Was sich ändert, steht im [Changelog](CHANGELOG.md). Daten sichern, bei einer Version bleiben,
  zurückgehen, Version prüfen: [Anleitung Aktualisieren](docs/aktualisieren.md). Nach einem Update zeigt die Web-App
  „openTemial wurde aktualisiert“ mit „Neu laden“.

- **Einstellungen** über eine `.env` neben `docker-compose.yml` (Vorlage [.env.example](.env.example)): Ports,
  Daten-Ordner, Log-Stufe, Mitschnitt. Die Daten (Presets, Einstellungen, Verlauf, letzter Gerätezustand) liegen im
  Docker-Volume `opentemial_daten`.
- **Firewall:** Docker gibt veröffentlichte Ports an der Host-Firewall (z. B. firewalld) vorbei frei. Durch
  `restart: unless-stopped` startet openTemial nach einem Neustart des Rechners von selbst.
- **Selbst bauen** statt das fertige Image zu laden (im geklonten Repo):
  `docker compose -f docker-compose.yml -f docker-compose.bauen.yml up -d --build`.
- **Ohne Docker:** als Python-Paket mit `uv tool install .` bzw. `pipx install .`, danach `opentemial` (Daten in
  `~/.local/share/opentemial`).

<details>
<summary><b>Hinter einem Reverse-Proxy (nginx o. Ä.)</b></summary>

- Für die Web-App `WEB_BIND=127.0.0.1` setzen und den Proxy mit Anmeldung davorschalten.
- Die Live-Updates (`/api/ereignisse`) sind Server-Sent Events und dürfen nicht gepuffert werden (openTemial sendet
  `X-Accel-Buffering: no`). `/healthz` kann ohne Anmeldung offen bleiben, es antwortet nur `{"status": "ok"}`.
- Auch der Geräte-Port darf hinter nginx liegen (WebSocket: `proxy_http_version 1.1`, `Upgrade` und `Connection`
  weiterreichen), das ist am Gerät erprobt. Der Geräte-Port braucht keine Anmeldung (das Gerät kann sich nicht
  anmelden), sollte aber nur das Gerät durchlassen.

</details>

### Als App installieren

Browser bieten die Installation als PWA nur über **HTTPS** an, also hinter einem Reverse-Proxy mit Zertifikat. Über
`http://` im LAN läuft openTemial ganz normal im Browser. Auf dem iPhone lässt es sich auch dann per „Teilen → Zum
Home-Bildschirm“ ablegen.

## Entwicklung

Voraussetzung ist [uv](https://docs.astral.sh/uv/), die Abhängigkeiten sind in `uv.lock` gepinnt.

```sh
uv sync                     # Umgebung anlegen
uv run pytest               # Tests (mit Fake-Gerät, ohne echte Maschine)
uv run opentemial --help    # Optionen
uv run opentemial           # Gerät auf Port 8765, Web-App und API auf Port 8080
uv run python tools/screenshots.py   # Screenshots für diese README neu erzeugen (Chromium nötig)
```

<details>
<summary><b>HTTP-API ausprobieren</b></summary>

Die API hat **keine Anmeldung**, nur im eigenen Netz betreiben. Beispiel (Wasser im Tank, Kanne untergestellt):

```sh
curl -s localhost:8080/api/geraete
curl -s -X POST localhost:8080/api/geraete/<serie>/bruehen \
     -H 'Content-Type: application/json' -d '{"temperatur": 80, "menge": 300, "ziehzeit": 120, "name": "Grüntee"}'
```

</details>

Aufbau des Codes: [docs/komponenten.md](docs/komponenten.md). Das Geräteprotokoll, aus eigenen Mitschnitten
erschlossen: [docs/protokoll.md](docs/protokoll.md).

## Dokumentation

Die Doku ist auf Deutsch und liegt in [docs/](docs/README.md):

| | |
|---|---|
| [Anleitung Einrichtung](docs/einrichtung.md) | Gerät Schritt für Schritt auf openTemial umstellen |
| [Aktualisieren](docs/aktualisieren.md) · [Changelog](CHANGELOG.md) | Updates einspielen, Daten sichern, Version prüfen; was sich geändert hat |
| [Protokoll](docs/protokoll.md) | was das Gerät sendet und erwartet, Setup-Protokoll mit Prüfsumme |
| [Komponenten](docs/komponenten.md) | Aufbau von Server und Web-App |
| [Roadmap](docs/roadmap.md) · [Offene Fragen](docs/offene-fragen.md) | was noch offen und was noch unklar ist |
| [Entscheidungen](docs/entscheidungen.md) · [Vision](docs/vision.md) | warum es so gebaut ist |

## English summary

openTemial is a self-hosted replacement for the shut-down Vorwerk cloud of the **Temial** tea machine. A small Python
server (aiohttp) takes the place of the manufacturer's device socket, and a mobile-first web app (installable as a
PWA) brings back remote brewing: temperature, amount, steeping time, multiple infusions, scheduled start, pause,
cancel, presets and a brewing history. `opentemial setup` points the machine at your own server via its local setup
protocol, without a factory reset. Runs with Docker Compose (prebuilt images for amd64/arm64 on
`ghcr.io/clysen/opentemial`, update with `docker compose pull && docker compose up -d`) or as a Python package. The documentation is in German; the
[quick start](#schnellstart) and the [setup guide](docs/einrichtung.md) work well with a browser translator.

## Hinweise

> [!WARNING]
> - Inoffizielles Projekt ohne Verbindung zu Vorwerk. „Temial“ ist eine Marke von Vorwerk.
> - Nutzung auf eigenes Risiko. Eingriffe in die Gerätekonfiguration können das Gerät in einen unerwarteten Zustand
>   bringen.
> - Während der Einrichtung spannt das Gerät ein **offenes** WLAN auf. Die Einrichtung deshalb nur zu Hause durchführen.

## Lizenz

[MIT](LICENSE). Bootstrap (MIT) und Lucide (ISC) liegen mit ihren Lizenzdateien unter `src/opentemial/web/vendor/`,
für `opentemial setup` kommt `cryptography` (Apache-2.0/BSD) als optionales Extra dazu.

Das Geräteprotokoll ist nach eigenen Mitschnitten umgesetzt. Das Projekt
[Freemial](https://github.com/freemial/freemial-ts) diente als Protokollbeschreibung, Code daraus enthält openTemial
nicht.
