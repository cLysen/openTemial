# Referenz: Freemial

> **Fremdwissen, ungetestet.** Alles hier stammt aus dem Code und der Doku des Projekts Freemial (Stand 2026-11-25).
> Nichts davon ist am eigenen Gerät bestätigt. **[belegt]** heißt hier „im Freemial-Code bzw. in der Doku gelesen“.
> Freemial (`@freemial/cli` und `@freemial/connect` 1.0.4, Repo `freemial/freemial-ts`) steht unter
> **AGPL-3.0-or-later**. openTemial steht unter MIT, deshalb wird **kein Code übernommen**, auch nicht übersetzt.
> Dieses Dokument beschreibt nur das Protokoll.

## Überblick

| Teil | Version / Commit | Letzte Änderung |
|---|---|---|
| github.com/freemial/freemial-ts (Monorepo: connect, cli, freemial-server, firmware-downloader) | HEAD a4cc48a | 2025-07-19 |
| github.com/freemial/freemial-server-go | HEAD 2a088c2, 2 Commits | 2025-07-19 |
| npm @freemial/server | 1.0.1 | |
| npm @freemial/cli | 1.0.4 | |
| npm @freemial/connect | 1.0.3 | |
| github.com/freemial/temial-buddy (PWA-Companion-App, „Beta“) | **nicht erreichbar** (HTTP 404 am 2026-11-25) | |

- Seit Juli 2025 keine Commits, 0 Stars, keine Releases beim Go-Server. **[belegt]**
- Der TS-Server ist laut README nur ein „known-good“-Referenzbeispiel. Er speichert nichts und beantwortet nur `bind`. **[belegt]**
- Nicht abgedeckt: Teedatenbank, QR-Katalog, Nutzerkonten, Profile, Timer, Statistik, Firmware-Auslieferung. **[belegt]**
- Zum **Scannen von Sachet-QR-Codes** enthält Freemial nichts. **[belegt]**
- Die npm-Pakete sind unauffällig: keine Install-Skripte, keine Telemetrie. Die CLI spricht nur mit dem Gerät
  (`192.168.1.1:4478`). Abhängigkeiten: `ws`, `crc`, `commander`. **[belegt]**
- Der `firmware-downloader` verbindet sich als Fake-Gerät mit einer zufälligen 17-stelligen `deviceId`. Das ist ein
  brauchbares Vorbild für ein eigenes Test-Fake-Gerät. **[belegt]**
- Laut Freemial-README hat Vorwerk die vernetzten Dienste im Juli 2025 abgeschaltet. **[belegt]** (nur nachgelesen)

## Teil A: Einrichtung (lokal, TCP)

Quelle: `packages/connect/technical-docs.md` und `packages/connect/src/*.ts` in freemial-ts.

1. Am Gerät: grauer Balken oben, „Connect“. Ein QR-Code erscheint.
2. QR-Inhalt, durch `:` getrennt: `identifier:serialNumber:wifiStatus:countryCode:pairingCode`. **[belegt]**
3. Das Gerät spannt ein **offenes** WLAN `Temial-XXXXX` auf (XXXXX = letzte 5 Stellen der Seriennummer). **[belegt]**
4. TCP-Socket zu `192.168.1.1:4478`. **[belegt]**
5. Verschlüsselung: AES-256-CTR, Schlüssel = pairingCode als Bytes, IV = 16 Nullbytes. Je Sitzung gibt es eine
   Cipher- und eine Decipher-Instanz, die durchlaufen. **[belegt]** Weil AES-256 32 Byte Schlüssel braucht, ist der
   Pairing-Code vermutlich 32 Zeichen lang. **[abgeleitet]**
6. Frame vor der Verschlüsselung: `"CT"` + Payload + CRC32 (4 Byte, eigene Variante in `crc32.ts`). **[belegt]**
   Die Details der CRC-Variante wurden dort nicht gelesen. Eigene Auswertung am Mitschnitt: siehe
   [protokoll.md](../protokoll.md#rahmenformat-verschlüsselung-und-crc).
7. Befehle (erstes Payload-Byte): `1` SERIAL_NUMBER, `3` SSID_LIST, `5` CHECK_WIFI_CONNECTION. Antworten haben Typ
   `2`, `4` bzw. `6`. Typ `0`/`1` bedeutet „versteht nicht“. **[belegt]**
8. Payload von `CHECK_WIFI_CONNECTION`: `[5, 0xA4, 0x00, SSID(33 B), securityType(1 B), Key(64 B), 0x00, BaseHost(65 B)]`. **[belegt]**
   - Stringfelder: erstes Byte = Länge, danach die Bytes, mit Nullen aufgefüllt.
   - Maximallängen: SSID 32, Key 63, BaseHost 64 Bytes.
   - securityType: 0 NONE, 1 WEP, 2 WPA, 3 WPA2, 4 WPA2MIXED.
   - **Fallstrick:** Die Freemial-CLI schreibt `str.length` (Zeichenzahl) als Längenbyte, nicht die Byte-Länge. Bei
     SSIDs oder Passwörtern mit Nicht-ASCII-Zeichen ist das falsch. **[belegt]**
   - **Fallstrick:** Der Parser für eingehende Frames liest die Länge nur aus Byte 3 und die Payload ab Byte 5. Bei
     langen Antworten (große SSID-Liste) prüfen. **[abgeleitet]**
9. Das Gerät zeigt „Connecting“ und danach Erfolg. Anschließend verbindet es sich per WebSocket mit dem `BaseHost`. **[belegt]**

Referenzaufruf der CLI: `freemial-cli --ssid <ssid> --key <pw> --baseHost http://host:3000 "<QR-Daten>"`.
Für versteckte Netze gibt es `--force --securityType`.
Für M0 ist es eine Option, die CLI in gepinnter Version (`@freemial/cli@1.0.4`) als Werkzeug zu nutzen, statt das Setup
sofort selbst nachzubauen. Das Tool nur zu benutzen bedeutet nicht, seinen Code zu übernehmen.

Sicherheitsrisiken **[belegt]**: offenes Setup-WLAN, Schlüssel im QR-Code, statischer IV, CRC32 statt MAC.

## Teil B: Betrieb (WebSocket zum BaseHost)

Quellen: `packages/freemial-server/src/*.ts`, `freemial-server-go/internal/**`, `firmware-downloader`.

- Das Gerät verbindet sich mit `<baseHost>/?deviceId=<Seriennummer>`. **[belegt]**
- **Fallstrick:** Das Gerät liest HTTP-Header case-sensitiv. Server oder Proxys, die Header kleinschreiben
  (HTTP/2-Proxys, manche Rust-Implementierungen), verhindern die Verbindung. **[belegt]** (README) Ob nginx, Caddy
  oder Traefik betroffen sind, ist **[offen]**.
- TLS: In den Beispielen kommen `http://` und `https://` vor. Ob das Gerät Zertifikate prüft, ist **[offen]**.
- Nachrichten sind JSON mit `op`, `senderId` (`device://<serial>`), `receiverId` und `content`, dazu feste Felder
  (`mime`, `timeout: 1800000`, `durable`, `messageStatus: "Pending"` usw.). **[belegt]**

### Gerät → Server

| `op` | content / Bemerkung |
|---|---|
| `bind` | `{serialNumber, code}` |
| `checkUpdate` | Versionsfelder: `swVersion, blVersion, dbVersion, sbVersion, abVersion, wifiHwVersion, wifiSwVersion, touchHwVersion, touchSwVersion, displayHwVersion, cameraHwVersion, flashHwVersion` |
| `deviceStatus` | `lidClosed, chamberPresent, enoughFreshWater, wasteWaterTankPresent, wasteWaterTankFull, positionElevator, positionOutlet, deviceState, activityState, remoteState, descaling, cleaningShort, cleaningLong, timer, WiFiSSID, wiFiSignalStrength, filterUsed, filterChange, waterHardness, softwareVersion, hardwareVersion, userId` |
| `brewStatus` | `temperature, multibrew, currentTimePrewash/Heating/Brewing, pumpedVolume, estimatedRemainingVolumeFreshWater, teaId, userId, estimatedTimePrewash/Heating/Brewing, remainingTotalTime, phase` |
| `messageCountRequest` | Der TS-Server loggt nur, der Go-Server tut nichts. |
| `brewingComplete`, `getDeviceStatus` | Nur im Go-Server-Router vorgesehen. |
| `startUpdate` | `{swVersion}`. Wird vom firmware-downloader als Fake-Gerät gesendet. Antwort: Firmware als Binärstrom, im Fehlerfall `op: errorUpdateBinary`. |

### Server → Gerät

| `op` | content / Bemerkung |
|---|---|
| `bindingStatus` | `{bindingId: 6805 (im Go-Code „magic number“), deviceId, userId, state: BOUND\|REQUESTED, changeDate, code, name, user}`. Das Go-Beispiel nutzt das Feld `receivedId`, das TS-Beispiel `receiverId`. Was das Gerät erwartet, ist **[offen]**. |
| `notifyUpdate` | Array mit `resourceId, swVersion (Bsp. 6.5.2), version (6005.00002), fileName, type: "firmware", mandatory, status: 30, updateUrl`. Die URL ist im Beispiel fest auf `http://10.0.1.13:3000` gesetzt. Nicht verdrahtet. |
| `brewTea` | `{duration, temperature, volume, preWashTime, name, changeDate, color, description, increment, increments, presetId (Bsp. 0), qrCode (Bsp. null), startInSeconds, teaId (Bsp. -20), timerId, uniqueId, userId}`. Nicht verdrahtet, **Bedeutung der Felder ungetestet**. |

## Schwächen der Freemial-Server (zur Vermeidung)

TS-Server **[belegt, ungetestet]**:
- `JSON.parse` und `senderId.split` laufen im async Handler ohne try/catch. Ein fehlerhaftes Paket aus dem LAN beendet
  vermutlich den Prozess.
- Hört auf allen Interfaces, keine Authentifizierung.

Go-Server **[belegt]**:
- `/login` liefert für jeden feste Fake-Tokens, `/device/bindings` listet alle verbundenen Kanäle, CORS `*`.
- Der Router leitet nur `deviceStatus`, `brewStatus`, `brewingComplete` und `getDeviceStatus` weiter. Für `brewTea`
  gibt es keinen Pfad.
- Map-Änderungen und `close()` laufen unter Read-Lock, außerdem wird auf möglicherweise geschlossene Kanäle gesendet
  (Race-/Panic-Risiko).

## Quellen

- https://freemial.github.io/
- https://github.com/freemial/freemial-ts (u. a. `packages/connect/technical-docs.md`,
  `packages/freemial-server/src/messages.ts`, `packages/freemial-server/src/sendable-messages.ts`)
- https://github.com/freemial/freemial-server-go
- https://github.com/freemial/temial-buddy (am 2026-11-25 HTTP 404)
- npm: @freemial/server 1.0.1, @freemial/cli 1.0.4, @freemial/connect 1.0.3
- Vorwerk Kundenservice (Vertriebsende 30.06.2022): https://temial.vorwerk.de/temial-support/teemaschine
