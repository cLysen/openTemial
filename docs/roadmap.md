# Roadmap

Hier steht nur, was noch offen ist. Was openTemial heute kann, beschreibt die [README](../README.md), warum es so
gebaut ist, steht in [entscheidungen.md](entscheidungen.md), und was am Gerät beobachtet wurde, in
[protokoll.md](protokoll.md). Offene Protokollfragen sind in [offene-fragen.md](offene-fragen.md) gesammelt.

## Am Gerät klären

- [ ] „Länger ziehen“ (zusätzliche Ziehzeit je Aufguss, `ziehzeit_plus`) am echten Gerät prüfen.
- [ ] Wann setzt das Gerät `descaling`/`cleaningShort`/`cleaningLong`/`filterChange` auf 1 oder 2? Beobachten.
- [ ] Funktioniert das Gerät vollständig, wenn kein Zeitserver (NTP, `ts.prod.temial.de`) erreichbar ist?
- [ ] `https://` mit eigener Domain als BaseHost testen (vertraut das Gerät der Let's-Encrypt-Kette `Root YR`?).
- [ ] `brewTea`: Pflichtfelder, `color`/`description` im Verlauf am Gerät.
- [ ] Wird `brewTea` auch bei Bedienung am Startbildschirm (`activityState` 2, ohne QR) ignoriert?
- [ ] Optional: `teaId` -30 ohne Code, Verhalten eines Codes nach „3/3“.
- [ ] Geplanter Tee: ersten Plan unter Aufsicht testen (Start im Standby innerhalb von ca. 1 min?). Meldet sich das
      Gerät auch nachts zuverlässig etwa alle 41 s?

## Ausbau

- [ ] Update-Prozess dokumentieren: Docker Compose (`git pull`, neu bauen, Daten bleiben im Datenordner), Setup-Werkzeug
      (`uv tool upgrade`), Web-App nach dem Update neu laden (Service Worker), Umgang mit geänderten Datendateien
      (`zustand.json`, `presets.json`, `geplant.json`, `einstellungen.json`, Verlauf) und wie man den laufenden Stand prüft.
- [ ] Idee: Einrichtungs-Assistent in der Web-App (QR per Handyfoto, WLAN-Auswahl), bei dem ein Server mit WLAN das
      Setup selbst ausführt. Nur als optionaler Zusatz, weil er das WLAN des Hosts steuern müsste (siehe
      [entscheidungen.md](entscheidungen.md)).
- [ ] Härtung: nur im LAN erreichbar, Gerät ggf. in eigenem Netzsegment/VLAN ohne Weiterleitung nach außen,
      Logrotation.
