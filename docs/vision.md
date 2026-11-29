# Vision

## Problem

Der Vorwerk Temial ist eine vernetzte Teemaschine. Seine besonderen Funktionen hingen an der Vorwerk-Cloud:

- **Tee per QR-Code:** Das Gerät scannte den QR-Code auf einer Tee-Kapsel bzw. einem Sachet und stellte die passenden
  Brühparameter ein.
- **Fernsteuerung:** Über die App ließ sich der Status abrufen und ein Brühvorgang starten.

Der Vertrieb endete am 30.06.2022, die vernetzten Dienste wurden später abgeschaltet (laut Freemial im Juli 2025).
Übrig ist der manuelle Modus am Display (Temperatur, Menge, Ziehzeit). Das ist belegt durch Testberichte
(homeandsmart, etm).

## Ziele

1. **Lokale Cloud:** Ein eigener Server im Heimnetz übernimmt die Rolle der Vorwerk-Cloud. Das Gerät verbindet sich
   damit, meldet seinen Status und nimmt Befehle an.
2. ~~**QR-Presets**~~ **gestrichen** (2026-11-25): Die Vorwerk-Codes funktionieren offline weiter. Eigene Codes
   sind signiert und daher nicht möglich, siehe [qr-codes.md](qr-codes.md) und [entscheidungen.md](entscheidungen.md).
3. **App (v1: Web-UI, PWA optional):**
   - Gerätestatus anzeigen (Wasser, Abwasser, Deckel, Brühphase, Restzeit)
   - Brühvorgang mit Parametern oder per Preset starten
   - Presets anlegen, bearbeiten und löschen

## Nicht-Ziele (vorerst)

- Keine Anbindung an MQTT oder Home Assistant.
- Kein Nachbau der Vorwerk-Teedatenbank oder des Original-QR-Katalogs. Eigene Presets haben Vorrang.
- Keine Verteilung von Firmware.
- Kein Betrieb über das Internet. openTemial läuft nur im Heimnetz.
- Keine Mehrbenutzer-Konten in v1.

## Zielgruppe

Temial-Besitzer, die einen kleinen Dienst im eigenen Netz betreiben können (Container, Heimserver).
Später ist eine Veröffentlichung auf GitHub geplant.
