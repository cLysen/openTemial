# M0-Werkzeuge (Erkundung)

Wegwerf-Werkzeuge für die Erkundung des Geräts. Sie sind nicht Teil der openTemial-Implementierung. Es gibt keine
externe Abhängigkeit. Das Setup selbst macht `opentemial setup` (siehe README); der frühere Wrapper um die
Freemial-CLI ist entfernt.

> Seit M1 übernimmt `uv run opentemial` die Rolle des Lauschers (gleicher Port 8765, Mitschnitt mit `--mitschnitt`).
> `senden.py` funktioniert nur zusammen mit `lauscher.py`. Mit openTemial geht das über die HTTP-API
> (siehe [README](../../README.md)).

| Datei | Zweck |
|---|---|
| `lauscher.py` | Minimaler WebSocket-Server. Schreibt alles als JSONL nach `captures/` und beantwortet nur `bind` |
| `wlan-temial.sh` | Temporäres WLAN-Profil für `Temial-XXXXX` ohne Default-Route und ohne DNS |
| `senden.py` | Baut Befehle (z. B. `brewTea`) und schickt sie über den lokalen Steuer-Port des Lauschers (`127.0.0.1:8766`). Ohne `--senden` wird nur angezeigt |

## Befehle senden

**Nur unter Aufsicht am Gerät** (Tasse untergestellt, Wasser im Tank):

```
python3 tools/m0/senden.py brew --volume 200 --temperature 65 --duration 30            # nur anzeigen
python3 tools/m0/senden.py --senden brew --volume 200 --temperature 65 --duration 30   # senden
```

Gesendet wird an das zuletzt verbundene Gerät. Im Standby (zwischen zwei Polls) ist keines verbunden, dann kommt
eine Fehlermeldung.

## Voraussetzungen

- In `.env` stehen `TEMIAL_QR`, `TEMIAL_WIFI_SSID`, `TEMIAL_WIFI_KEY` und `TEMIAL_BASEHOST`.
- Die Firewall dieses Rechners lässt den Lauscher-Port für das Gerät zu.

## Ablauf: Setup mit eigenem BaseHost

1. Lauscher starten: `python3 tools/m0/lauscher.py --port 8765`
2. Am Gerät: grauer Balken oben, „Connect“. Den QR-Inhalt als `TEMIAL_QR` in `.env` eintragen. Er ändert sich
   bei jedem Setup (neuer Pairing-Code), also jedes Mal neu auslesen.
3. Mit dem Setup-WLAN verbinden: `tools/m0/wlan-temial.sh up Temial-XXXXX`
   Danach prüfen, dass die Default-Route weiter über das LAN läuft.
4. Setup senden: `uv run --env-file .env opentemial setup` (fragt vor dem Senden nach)
5. Setup-WLAN wieder trennen: `tools/m0/wlan-temial.sh down`
6. Der Temial verbindet sich mit `TEMIAL_BASEHOST`, und der Lauscher schreibt mit.

Mitschnitte in `captures/` enthalten Seriennummer und Pairing-Code. Sie werden nicht eingecheckt.
