# Protokoll: am eigenen Gerät beobachtet

Hier steht nur, was am echten Gerät beobachtet wurde. Fremdwissen steht in [referenz/freemial.md](referenz/freemial.md).
Seriennummer und Pairing-Code sind durch `<SERIAL>` und `<PAIRING>` ersetzt.

Gerät: Temial, Firmware **4.6.4**, Hardware **5.0** (aus `deviceStatus`). Stand der Beobachtungen: 2026-11-25.

## Verhalten vor dem Setup (Original-Konfiguration)

- Im Betrieb lauscht das Gerät auf keinem TCP-Port, auch nicht auf 4478. **[belegt]**
- DNS beim Start: `ts.prod.temial.de`, dann `ts.il.temial.com.cn` (beides NTP), danach eine Schleife auf
  `devicesocket.prod.temial.de` (alle 5–6 s, solange keine Verbindung zustande kommt). **[belegt]**
- Die Cloud-Verbindung läuft über TLS 1.2 auf 443 mit SNI `devicesocket.prod.temial.de`, nur mit RSA-Schlüsseltausch.
  Das Gerät prüft CA und Hostnamen. Details in [offene-fragen.md](offene-fragen.md) C2. **[belegt]**
- mDNS: `temial._http._tcp.local` und `temial._iot._tcp.local` auf Port 80 (TXT `dev=temial` bzw. `ver=1.0.0.0`).
  Port 80 lehnt trotzdem ab. **[belegt]**

## Setup (lokal, TCP 4478)

Durchgeführt mit `@freemial/cli@1.0.4` über [tools/m0/](../tools/m0/README.md), **ohne Werksreset**, nur über das
Menü „Connect“. **[belegt]** Ein zweites Setup mit anderem BaseHost (2026-11-29) lief genauso; der QR-Inhalt und
mit ihm der Pairing-Code waren dabei neu. **[belegt]** Seit 2026-11-29 mit dem eigenen `opentemial setup` erprobt:
Nach dem Senden schloss das Gerät die alte Verbindung zum Server und war 11 s später mit `bind` beim BaseHost.
**[belegt]** Schon beim Aufruf von „Connect“ schickte das Gerät über die bestehende Verbindung ein neues `bind`
(zweimal beobachtet). **[belegt]**

- QR-Inhalt: 5 durch `:` getrennte Felder. Die Seriennummer hat 17 Stellen, Land `DE`, der Pairing-Code ist
  32 Zeichen lang (passt zu AES-256). **[belegt]**
- Das Setup-WLAN `Temial-XXXXX` ist offen. Das Gerät ist `192.168.1.1` und vergibt per DHCP Adressen aus
  `192.168.1.0/24` mit nur **120 s** Lease. **[belegt]**
- Ablauf: SERIAL_NUMBER (Seriennummer stimmt mit dem QR überein) → SSID_LIST → CHECK_WIFI_CONNECTION. Danach
  verbindet sich das Gerät in Sekunden mit dem neuen BaseHost. **[belegt]**
- SSID-Liste des Geräts: Ein WPA2/WPA3-Mischnetz meldet es als `securityType 4` (WPA2MIXED). Ein **offenes** Netz
  meldete es als `1` (laut Freemial WEP). Die Zuordnung der Typen ist also nicht sicher. **[belegt]**/**[offen]**

### Rahmenformat, Verschlüsselung und CRC

Quelle: eigene Auswertung des Mitschnitts vom zweiten Setup (2026-11-29, TCP 4478, 6 Frames), ohne Freemial-Code.
Alles hier ist an diesen Frames **[belegt]**, sofern nicht anders markiert.

- **Verschlüsselung:** AES-256-CTR, Schlüssel = Pairing-Code als ASCII (32 Byte), IV/Zähler = 16 Nullbytes. Je
  Richtung läuft **ein** Schlüsselstrom über die ganze Verbindung durch (nicht je Frame neu), und **beide Richtungen
  beginnen bei Zähler 0**, benutzen also denselben Schlüsselstrom. Das ist eine Schwäche des Protokolls: Wer mithört,
  bekommt aus den beiden Richtungen das XOR der Klartexte, auch ohne Pairing-Code.
- **Frame (Klartext):** `"CT"` (0x43 0x54), Typ (1 B), Länge der Daten (2 B, little-endian), Daten, CRC (4 B,
  little-endian). Verschlüsselt wird der ganze Frame einschließlich `CT` und CRC. Ein TCP-Segment enthielt jeweils
  genau einen Frame; verlassen sollte man sich darauf nicht **[abgeleitet]**.
- **CRC:** über `CT` + Typ + Länge + Daten. Polynom `0x04C11DB7` ohne Bitspiegelung (MSB zuerst), Startwert
  `0xFFFFFFFF`, Schluss-XOR `0xFFFFFFFF`. Die Daten werden als **32-Bit-Worte little-endian** verarbeitet, ein
  unvollständiges letztes Wort wird mit `0xFF` aufgefüllt. Bis auf das Schluss-XOR entspricht das der Hardware-CRC
  der STM32-Mikrocontroller **[abgeleitet]**. Keine der üblichen byteweisen CRC-32-Varianten passt.
  Testvektoren (Klartext ohne private Daten, CRC wie übertragen):

  | Frame | Bytes |
  |---|---|
  | Anfrage Seriennummer | `43 54 01 00 00` + `d4 f6 e6 78` |
  | Anfrage SSID-Liste | `43 54 03 00 00` + `f6 26 48 e6` |
  | Antwort Verbindungsprüfung „ok“ | `43 54 06 01 00 00` + `17 0b 9d 85` |

- **Typ 1 → 2, Seriennummer:** Anfrage ohne Daten. Antwort: 8 Byte, die Seriennummer als **uint64
  little-endian** (die 17 Ziffern als Zahl, nicht als Text).
- **Typ 3 → 4, SSID-Liste:** Anfrage ohne Daten. Antwort: Anzahl (1 B), dann je Netz 36 Byte: Index (1 B, ab 0),
  SSID-Länge (1 B), SSID (32 B, mit Nullen aufgefüllt), Sicherheitstyp (1 B), ein weiteres Byte (Werte 24–84, beim
  nächsten Netz am höchsten, vermutlich Signalstärke **[abgeleitet]**). Im Mitschnitt waren es 6 Netze. Das Gerät
  sucht dafür einige Sekunden (5,6 s).
- **Typ 5 → 6, WLAN und BaseHost setzen:** Daten 164 Byte: SSID (1 B Länge + 32 B), Sicherheitstyp (1 B),
  Schlüssel (1 B Länge + 63 B), ein Byte `0x00` (Bedeutung **[offen]**), BaseHost (1 B Länge + 64 B). Längen in
  Bytes, Felder mit Nullen aufgefüllt. Antwort: 1 Byte, `0x00` bei Erfolg (danach verband sich das Gerät mit dem
  neuen BaseHost). Andere Werte **[offen]**.
- **Nur lesen** (Typ 1 und 3, ohne Typ 5; `opentemial setup --nur-lesen`, 2026-11-29): Das Gerät antwortet wie beim
  vollen Setup. Nach dem Schließen der Verbindung zeigt es „Verbindungsfehler – Es konnte keine Verbindung hergestellt
  werden“, **behält aber die bisherige Einstellung** und verband sich etwa 6 s später wieder mit dem alten BaseHost.
  **[belegt]**
- **Zeiten:** Seriennummer nach 3,4 s, SSID-Liste nach 5,6 s, Antwort auf Typ 5 nach 0,6 s. Danach schließt das
  Gerät die Verbindung (FIN) nach etwa 1 s. Der TCP-Aufbau brauchte mehrere SYN-Wiederholungen, rund 3 s.

## Betrieb (WebSocket, BaseHost `http://…`)

### Verbindungsaufbau

Mit einem `http://`-BaseHost verbindet sich das Gerät unverschlüsselt per `ws://`. **[belegt]**

```
GET /?deviceId=<SERIAL> HTTP/1.1
Connection: Upgrade
Host: <host>:<port>
Sec-WebSocket-Key: …
Sec-WebSocket-Version: 13
User-Agent: HTTP-Client
Upgrade: websocket
```

- Kein `Origin`, kein `Sec-WebSocket-Protocol`. Die Frames vom Gerät sind maskiert, wie es der Standard für Clients
  vorsieht. **[belegt]**
- Eine Antwort `101` mit den Headern `Upgrade: websocket`, `Connection: Upgrade` und `Sec-WebSocket-Accept` in genau
  dieser Schreibweise wird akzeptiert. **[belegt]**
- Ebenso akzeptiert wird die Antwort von aiohttp 3.14 ohne Korrektur: `Connection: upgrade` (Wert klein) und zusätzlich
  `Date` und `Server`. Das Gerät schickt danach wie gewohnt `deviceStatus` und `messageCountRequest`. **[belegt]**
  (Test 2026-11-25 mit mehreren Standby-Polls). openTemial setzt trotzdem `Connection: Upgrade`, weil das die
  zuerst erprobte Schreibweise ist.
- WebSocket-Ping vom Server beantwortet das Gerät sofort mit Pong (ca. 7 ms). **[belegt]**

### Nachrichtenfolge

Erste Verbindung nach dem Setup **[belegt]**:

| t | Richtung | `op` |
|---|---|---|
| 0,0 s | Gerät → Server | `bind` |
| 0,0 s | Server → Gerät | `bindingStatus` (state `BOUND`, Feld `receiverId`) |
| 0,0 s | Gerät → Server | `deviceStatus` |
| 0,3 s | Gerät → Server | `checkUpdate` |
| 1,5 s | Gerät → Server | `messageCountRequest` |

Nach einem Neustart des Servers verbindet sich das Gerät innerhalb weniger Sekunden neu. Es schickt dann **kein**
`bind` und kein `checkUpdate`, sondern nur `deviceStatus` und `messageCountRequest`. **[belegt]** Daraus folgt
wahrscheinlich, dass es die Bindung gespeichert hat. **[abgeleitet]**

Auf `checkUpdate` und `messageCountRequest` hat der Lauscher nicht geantwortet. Die Verbindung blieb trotzdem stehen.
**[belegt]**

### Standby und Polling

Beobachtung vom 2026-11-25 **[belegt]**:

1. Etwa **20 Minuten nach der letzten Bedienung** (letzte Statusänderung 10:05:46) schließt das Gerät die
   Verbindung selbst, sauber mit Close-Code `1000` (10:25:48).
2. Danach meldet es sich in einem festen Takt: TCP-Verbindung → WebSocket-Upgrade → nach ca. 2 s
   `messageCountRequest` → nach ca. **15 s** Close `1000` → ca. **26 s** Pause. Ein Zyklus dauert also etwa 41 s.
   In diesen Kurzverbindungen gibt es kein `deviceStatus`.
3. Wird das Gerät bedient (aufgeweckt), verbindet es sich neu, schickt `deviceStatus` und **`checkUpdate`** und
   bleibt verbunden.

Deutung **[abgeleitet]**: `messageCountRequest` fragt im Standby, ob Nachrichten für das Gerät vorliegen. Der
Server sollte ein Gerät im Polling-Takt als „Standby“ anzeigen, nicht als „offline“.

**Aufwecken aus dem Standby (2026-11-25)** **[belegt]**: Ein `brewTea` (200 ml, 65 °C, 30 s), das während einer
Poll-Verbindung direkt nach `messageCountRequest` gesendet wurde, **weckt das Gerät und startet sofort das Brühen**.
Eine Antwort auf `messageCountRequest` ist dafür nicht nötig.

| Zeit | Ereignis |
|---|---|
| 12:56:40,4 | Poll-Verbindung aufgebaut, `deviceStatus` (`deviceState` 0, `remoteState` 1) |
| 12:56:42,0 | `messageCountRequest` |
| 12:56:42,2 | `brewTea` gesendet |
| 12:56:44,7 | `deviceState` 1, `activityState` 2: Gerät wach, Display an |
| 12:56:45,1 | `brewStatus` `phase` 0, ab 12:56:50 `phase` 2. Die Verbindung bleibt offen |

Folgen für den Server **[abgeleitet]**: Befehle für ein Gerät im Standby in eine Warteschlange legen und beim nächsten
Poll senden (spätestens nach ca. 41 s). Eine Antwort auf `messageCountRequest` scheint nicht nötig zu sein.

Beobachtung zu `remoteState` **[belegt]**: Im ersten Standby (10:25) enthielten die Poll-Verbindungen kein
`deviceStatus`. Nach den Fernsteuerungstests (ab ca. 12:40) kam in jeder Poll-Verbindung ein `deviceStatus` mit
`remoteState` 1. Ob `remoteState` 1 „Fernsteuerung aktiv bzw. gekoppelt“ bedeutet und nach einem `brewTea`
bestehen bleibt, ist **[offen]**.

### Spülen und voller Abwassertank

Test vom 2026-11-25: am Gerät gespült, bis der Abwassertank voll war, dann geleert **[belegt]**:

| Zeit | Ereignis | Änderung |
|---|---|---|
| 10:29:42 | Gerät aufgeweckt, Spülen gestartet | `deviceState` 0 → 2, `activityState` 0 → 2, `positionElevator` 5 → 2, dazu `checkUpdate` |
| 10:29:42–10:30:34 | Spülen | `positionOutlet` wechselt zwischen 4, 0 und 1, `positionElevator` 2 → 4 → 5 → 1 |
| 10:30:34 | Spülen beendet | `deviceState` 2 → 0, `activityState` 2 → 0 |
| 10:34:44 | erneutes Spülen | `deviceState`/`activityState` → 2, Auslauf und Elevator bewegen sich |
| 10:35:14 | **Abwassertank voll** (während des Spülens) | `wasteWaterTankFull` → `true`, `deviceState` bleibt 2 |
| 10:35:43 | Tank entnommen | erst `wasteWaterTankFull` → `false`, 1 s später `wasteWaterTankPresent` → `false` |
| 10:36:51 | Tank geleert eingesetzt | `wasteWaterTankPresent` → `true`. Das Gerät setzt das Spülen fort |
| 10:37:37 | Spülen beendet | `deviceState`/`activityState` → 0 |

- Das Display zeigt „Abwassertank voll“ zur selben Zeit an, zu der `wasteWaterTankFull: true` gemeldet wird.
  **[belegt]** (Beobachtung am Gerät) Die Pause zwischen den Spülgängen lag an der Bedienung, nicht am Gerät.
- Beim Spülen kommt **kein `brewStatus`**. **[belegt]**
- `deviceState`/`activityState` = `2` bedeutet wohl „Gerät arbeitet“, `0` „bereit“. **[abgeleitet]**
- `wasteWaterTankFull` wird beim Entnehmen zuerst `false`. Ein `false` bedeutet also nicht automatisch „Tank leer“,
  sondern muss zusammen mit `wasteWaterTankPresent` gelesen werden. **[abgeleitet]**
- Bedeutung der Elevator-Positionen: `5` nach dem Standby, `1` im Ruhezustand, `2`/`4` während des Spülens.
  Genauer ist das noch **[offen]**.

### Umschlag (Gerät → Server)

```json
{"op": "…", "async": true, "durable": false, "receiverId": "broker://device", "senderId": "device://<SERIAL>", "content": { … }}
```

### `bind`

```json
{"serialNumber": "<SERIAL>", "code": "<PAIRING>"}
```

`code` ist **identisch mit dem Pairing-Code aus dem QR**. **[belegt]** Er gilt deshalb als Geheimnis und wird
im Log maskiert.

### `deviceStatus` (Beispiel, Gerät in Ruhe)

```json
{"lidClosed": true, "chamberPresent": true, "enoughFreshWater": true, "wasteWaterTankPresent": true,
 "wasteWaterTankFull": false, "positionElevator": 1, "positionOutlet": 1, "deviceState": 0, "activityState": 2,
 "remoteState": 0, "descaling": 0, "cleaningShort": 0, "cleaningLong": 0, "timer": 0, "WiFiSSID": "",
 "wiFiSignalStrength": 82, "filterUsed": false, "filterChange": 0, "waterHardness": "B",
 "softwareVersion": "4.6.4", "hardwareVersion": "5.0", "userId": 0}
```

- `WiFiSSID` ist leer, obwohl das Gerät im WLAN ist. `waterHardness` ist ein Buchstabe. **[belegt]**
- **Ereignisgesteuert:** Das Gerät schickt bei jeder Änderung sofort ein vollständiges `deviceStatus`, ohne Anfrage
  und ohne festes Intervall. **[belegt]**

Test vom 2026-11-25: Teile nacheinander entnommen und in umgekehrter Reihenfolge wieder eingesetzt **[belegt]**:

| Aktion | Änderung |
|---|---|
| Deckel öffnen | `lidClosed` → `false` |
| Brühkammer entnehmen | `chamberPresent` → `false` |
| Ablassbehälter (Abwasser) entnehmen | `wasteWaterTankPresent` → `false` |
| Wassertank entnehmen | `enoughFreshWater` → `false` (es gibt kein eigenes Feld „Tank vorhanden“) |
| Wassertank einsetzen | `enoughFreshWater` → `true` |
| Ablassbehälter einsetzen | `wasteWaterTankPresent` → `true`, dabei ca. 1 s lang `wasteWaterTankFull: true` |
| Brühkammer einsetzen | `chamberPresent` → `true` |
| Deckel schließen | `lidClosed` → `true`, danach automatisch `positionOutlet` 1 → 3 → 0 → 1 innerhalb von ca. 5 s |

- Folgen **[abgeleitet]**: Sicherheitsprüfungen vor dem Brühen dürfen Werte nicht sofort übernehmen, kurze Ausschläge
  wie das 1-s-`wasteWaterTankFull` müssen herausgefiltert werden. Nach dem Schließen des Deckels fährt der Auslauf
  wohl eine Referenzfahrt.
- `activityState` wechselte ohne Bedienung von `2` auf `0`, etwa 30 s nach dem Verbindungsaufbau. Das ist
  vermutlich der Wechsel des Displays in den Ruhezustand. **[abgeleitet]**
- Die Bedeutung von `deviceState`, `remoteState`, `positionElevator` und der Werte von `positionOutlet`
  ist **[offen]**.

### Brühen (Vorwerk-QR-Code „Schwarztee“, 2026-11-25)

Ablauf **[belegt]**:

| Zeit | Ereignis |
|---|---|
| 11:12:42 | QR-Code gescannt: `deviceStatus` mit neuem Feld `QRCodeContent` (kompletter QR-Text), `activityState` 2 |
| 11:12:46 | „Start“ gedrückt: `deviceState` 0 → **1**, erster `brewStatus` (`phase` 0) |
| ab 11:12:51 | `phase` **2**: Wasser pumpen und heizen (`pumpedVolume` steigt bis ca. 500, Temperatur steigt) |
| 11:15:23 | `phase` **3**: Ziehen (`currentTimeBrewing` zählt bis 120) |
| 11:17:19 | **`brewingComplete`** |
| 11:17:21 | `phase` **4** (fertig), danach nur noch die Temperatur |
| 11:17:49 | `QRCodeContent` verschwindet aus `deviceStatus`, der Auslauf fährt (Positionen 4, 3, 6, 4, 1) |
| 11:18:52 | `phase` **8**, `activityState` → 0 |
| 11:19:33 | `deviceState` 1 → 0 |

- Die Phasen sind in der Original-App benannt: 0 NO_BREWING, 1 PREWASH, 2 HEATING, 3 STEEPING, 4 DISPENSE
  (bereit zum Servieren), 5 PAUSED, 6 CANCELATION, 7 ERROR, 8 COMPLETED. Ebenso `deviceState`: 0 INACTIVE,
  1 BREWING, 2 CLEANING_SHORT, 3 CLEANING_LONG, 4 DESCALING, 5 PUMP_EMPTY, 6 CANCELING (siehe
  [referenz/temial-app.md](referenz/temial-app.md)). **[belegt]** (App-Code)
- `brewStatus` kommt während des Brühens **etwa alle 5 s**, auch danach noch bis zur Rückkehr in den Ruhezustand. **[belegt]**
- `deviceState`: `0` bereit, **`1` Tee-Programm**, `2` Spülen. **[abgeleitet]** (aus Brüh- und Spültest)
- `estimatedTimeHeating` (154) wurde genau eingehalten. `remainingTotalTime` zählt sauber herunter. **[belegt]**
- `pumpedVolume` und `estimatedRemainingVolumeFreshWater` sind vermutlich in ml (350 → 23 bei ca. 500 gepumpt).
  `enoughFreshWater` wurde während des Pumpens `false`, das Display meldete „Wassertank fast leer“. **[belegt]**
- `temperature` ist eine Messung, kein Sollwert. Sie fällt beim Ziehen von 96 auf ca. 78. **[belegt]**

Erster `brewStatus`:

```json
{"temperature": 32.8, "multibrew": 2, "currentTimePrewash": 0, "currentTimeHeating": 0, "currentTimeBrewing": 0,
 "pumpedVolume": 78, "estimatedRemainingVolumeFreshWater": 350, "teaId": 20026, "userId": 0,
 "estimatedTimePrewash": 0, "estimatedTimeHeating": 154, "estimatedTimeBrewing": 120, "remainingTotalTime": 274,
 "phase": 0}
```

### `brewingComplete` (Gerät → Server)

```json
{"userId": 0, "teaId": 20026, "volume": 500, "temperature": 95, "duration": 120, "preWashTime": 0,
 "increment": 0, "increments": 2, "uniqueId": "189156735"}
```

- Die Felder entsprechen denen von `brewTea` aus der Freemial-Referenz. Daraus lassen sich Einheiten ableiten:
  `volume` in ml, `temperature` in °C, `duration` in s. `increment` ist der Index des Aufgusses (0-basiert),
  `increments` die Anzahl der Aufgüsse. **[abgeleitet]**
- `uniqueId` (als String) und `teaId` stammen direkt aus dem QR-Code (siehe [qr-codes.md](qr-codes.md)). **[belegt]**
- Die Menge von 500 ml steht nicht auf dem PDF. Sie ist im Code verschlüsselt oder ein Gerätestandard. **[offen]**
- **Manchmal kommt die Meldung doppelt.** Im Betrieb meldete das Gerät den ersten Aufguss einer Reihe zweimal kurz
  hintereinander, über dieselbe Verbindung und ohne `brewStatus` dazwischen: am 2026-12-14 im Abstand von 1 s, am
  2026-12-21 von 3 s (2 Aufgüsse, `teaId` -20, beide Male gleiche `uniqueId` und Werte). **[belegt]** (Verlauf und
  Log auf dem Server, ohne Mitschnitt) Bei den übrigen vier Tees im Verlauf und in allen 18 Abschlussmeldungen der
  Mitschnitte vom 2026-11-25 und 2026-11-28 kam sie nur einmal. Auslöser **[offen]**.
- Nach einer Abschlussmeldung folgt in allen Mitschnitten als nächster `brewStatus` phase 4 oder 6, nie 0–3. Ein
  neuer Vorgang beginnt immer mit phase 0–3. **[belegt]** openTemial zählt deshalb eine Abschlussmeldung ohne neuen
  Vorgang seit der letzten nicht noch einmal.

### Manuelles Brühen (Preset „Kräutertee“, 200 ml, 65 °C, „Aufwecken“ an, 2026-11-25)

Phasen **[belegt]**:

| Zeit | `phase` | Bedeutung **[abgeleitet]** |
|---|---|---|
| 11:42:06 | 0 | Start (`deviceState` → 1) |
| 11:42:11 | **1** | **Vorspülen („Aufwecken“)**, `currentTimePrewash` zählt bis 78 (geschätzt waren 72) |
| 11:43:27 | 2 | Pumpen und Heizen (52 s) |
| 11:44:18 | 3 | Ziehen, 300 s |
| 11:49:20 | 4 | fertig |

`brewingComplete`:

```json
{"userId": 0, "teaId": -20, "volume": 200, "temperature": 65, "duration": 300, "preWashTime": 78,
 "increment": 0, "increments": 1}
```

- `volume`, `temperature` und `duration` stimmen mit den Einstellungen am Gerät überein: ml, °C, s. **[belegt]**
- `preWashTime` ist die **tatsächliche** Vorspülzeit in s (78), nicht die geschätzte (72). **[belegt]**
- Ohne QR-Code gibt es **kein `uniqueId`**. **[belegt]**
- **Widerspruch bei `teaId`:** `brewStatus` meldet durchgehend `-10`, `brewingComplete` dagegen `-20`. **[belegt]**
  Negative `teaId`s stehen vermutlich für eingebaute Presets bzw. manuelles Brühen. Was `-10` und `-20` genau
  bedeuten, ist **[offen]**. Das Freemial-Beispiel für `brewTea` nutzt ebenfalls `-20`.

### `brewTea` (Server → Gerät), erster Test 2026-11-25

Gesendet über `tools/m0/senden.py`. Gerät wach, `deviceState` 0. **[belegt]**

```json
{"op": "brewTea", "receiverId": "device://<SERIAL>", "senderId": "broker://device", "durable": true, "async": false,
 "messageStatus": "Pending", "timeout": 1800000, "mime": "application/json", "…": "übrige Umschlagfelder null/0",
 "content": {"duration": 30, "temperature": 65, "volume": 100, "preWashTime": 0, "name": "openTemial Test",
             "changeDate": 1795…, "color": "#b1b2b3", "description": "openTemial", "increment": 0, "increments": 1,
             "presetId": 0, "qrCode": null, "startInSeconds": 10, "teaId": -20, "timerId": 0, "uniqueId": 123,
             "userId": 0}}
```

Reaktion **[belegt]**:

| Zeit | Ereignis |
|---|---|
| +0,5 s | `brewStatus` `phase` 0, `teaId` -20, `multibrew` 1, Schätzung 33 s Heizen + 30 s Ziehen = 63 s |
| +0,5 s | `deviceStatus`: `deviceState` 1, **`remoteState` 1**, Auslauf und Elevator fahren |
| +5 s | `phase` 2 (Pumpen/Heizen) |
| +31 s | `phase` 3 (Ziehen) |
| +61 s | `brewingComplete`, danach `phase` 4 |

```json
{"userId": 0, "teaId": -20, "volume": 100, "temperature": 65, "duration": 30, "preWashTime": 0,
 "increment": 0, "increments": 1, "uniqueId": "123"}
```

- **Das Gerät startet sofort**, ohne Bestätigung am Display. `startInSeconds: 10` hat den Start **nicht** verzögert.
  Was das Feld bedeutet, ist **[offen]**. **[belegt]**
- `volume`, `temperature` und `duration` werden exakt übernommen (gepumpt: 103 ml). `uniqueId` kommt als String
  zurück. **[belegt]**
- `remoteState` = 1 kennzeichnet einen ferngesteuerten Vorgang. **[abgeleitet]**
- **Das Gerät übernimmt `name` in seinen Verlauf.** Das Feld ist sehr klein, ein langer Name wird abgeschnitten
  („openTemial …“). Neben unseren Einträgen stehen dort z. B. „Schwarztee“ (QR-Code) und „Manueller Tee“
  (manuelles Brühen). **[belegt]** (Beobachtung am Gerät, 2026-11-25)
- Folge für die App: **Preset-Namen kurz halten**, etwa 12 Zeichen sind lesbar. **[abgeleitet]** (zuerst 10 geschätzt,
  nach Beobachtung von Marcel am 2026-11-30 auf 12 angehoben)
- Ob `color`/`description` irgendwo angezeigt werden und ob sich ein Verlaufseintrag erneut brühen lässt, ist **[offen]**.
- Auch 100 ml funktionieren, obwohl das Display mindestens 200 ml zulässt. **[belegt]**
- **Servieren:** Nach dem Brühen bleibt das Gerät in `phase` 4, bis am Gerät serviert wird (hier ca. 5 min). Beim
  Servieren fährt der Auslauf auf `3` (ca. 25 s Ausgießen), dann 4 → 6 → 4 → 1. Danach kommen `phase` 8,
  `deviceState` 0 und `remoteState` 0. **[belegt]**
- **Sicherheit:** Ein Server-Befehl startet das Brühen ohne Rückfrage am Gerät. Ob eine Tasse bzw. Kanne steht, kann
  das Gerät nicht melden. Die App muss deshalb vor dem Senden ausdrücklich bestätigen lassen und die
  Statusfelder prüfen. **[abgeleitet]**

### `brewTea` während ein QR-Code angezeigt wird, und Abbruch (2026-11-25)

Ablauf **[belegt]**:

| Zeit | Ereignis |
|---|---|
| 12:17:18 | Vorwerk-Code „Oolongtee ohne Vorspülen“ gescannt: `QRCodeContent`, `activityState` 2. Das Display zeigt Oolong |
| 12:17:19 | `brewTea` (70 °C, 250 ml, 60 s) gesendet → **keine Reaktion**, kein Absturz (Ping/Pong läuft weiter). Das Display zeigt weiter Oolong |
| 12:23:59 | Oolong **am Gerät abgebrochen**: `QRCodeContent` verschwindet, `activityState` 0 |
| 12:24:00 | `brewTea` erneut gesendet → sofort angenommen (`deviceState` 1, `remoteState` 1, `phase` 0) |
| 12:24:05 | Vorgang **am Gerät abgebrochen**: `phase` **5**, dann ab 12:24:10 `phase` **6** (Elevator fährt 5 → 2 → 4) |
| 12:24:25 | **`brewingComplete` trotz Abbruch**, mit den *Soll*-Werten (250 ml), obwohl nur ca. 35 ml gepumpt wurden |

Folgerungen:
- Solange das Ergebnis eines QR-Scans angezeigt wird, **ignoriert das Gerät `brewTea` stillschweigend**. **[belegt]**
  Ob es allgemein an Bedienung am Display liegt (`activityState` 2) oder nur am QR-Bildschirm, ist **[offen]**.
- `phase` 5/6 = Abbruch bzw. Abbruch-Ablauf. **[abgeleitet]**
- **`brewingComplete` bedeutet nicht „erfolgreich gebrüht“.** Es kommt auch nach einem Abbruch und enthält dann die
  Soll-Werte. Den Erfolg erkennt man nur an der Phasenfolge (3 → 4 statt 5 → 6) bzw. an `pumpedVolume`. **[belegt]**
- Für das Umbelegen von Original-Codes heißt das: Direkt nach dem Scan geht es nicht. Möglich wäre der Ablauf
  „Code scannen → am Gerät abbrechen → Server startet das eigene Preset“. Dafür muss sich der Server das zuletzt
  gemeldete `QRCodeContent` merken. **[abgeleitet]**
- Der QR-Bildschirm läuft **mindestens 6½ Minuten nicht von selbst ab**. Er wurde dann von Hand abgebrochen, weil es
  zu lange dauerte. **[belegt]** Auf ein Timeout zu warten, ist für das Umbelegen also keine Option.

### `remoteTea` und `getDeviceStatus` (2026-11-25)

Format laut Original-App: `{"op": "remoteTea", "content": {"action": "<aktion>", "userId": 0}}` im üblichen
Server-Umschlag ([referenz/temial-app.md](referenz/temial-app.md)).

Test mit `brewTea` (200 ml, 65 °C, 60 s, `startInSeconds` 0) **[belegt]**:

| Zeit | Ereignis |
|---|---|
| 13:13:22 | `brewTea` → sofortiger Start, `phase` 0 → 2 |
| 13:13:31 | `remoteTea` **`pause`** |
| 13:13:33 | `phase` **5** (PAUSED). Restzeit (109 s) und Pumpmenge (66 ml) bleiben stehen |
| 13:13:43 | `remoteTea` **`resume`** |
| 13:13:48 | `phase` **2**, Pumpen und Countdown laufen weiter |

- `pause` und `resume` funktionieren aus der Ferne. Das Gerät reagiert innerhalb von ca. 2–5 s. **[belegt]**
Test `remoteTea` **`cancel`** ohne vorheriges `pause` (200 ml, 65 °C, 60 s) **[belegt]**:

| Zeit | Ereignis |
|---|---|
| 13:38:32 | `brewTea` → Start, ab 13:38:38 `phase` 2 |
| 13:38:41 | `remoteTea` **`cancel`** (während des Heizens) |
| bis 13:39:29 | **keine sichtbare Reaktion**: Das Gerät heizt und pumpt weiter bis 202 ml |
| 13:39:34 | `phase` 3 (Ziehen), Restzeit 55 s |
| 13:39:37 | **nach ca. 3 s Ziehen** `brewingComplete` (mit den Soll-Werten), dann `phase` 4 (bereit zum Servieren) |

- `cancel` bricht **nicht sofort** ab. Es beendet den laufenden Aufguss vorzeitig: Wasser, das schon gepumpt bzw.
  aufgeheizt wird, landet trotzdem in der Kanne, das Ziehen wird abgekürzt. **[belegt]**
- Das passt zur Original-App: `cancel` gilt dort für „wiederverwendbaren“ Tee (der Aufguss endet, die Blätter bleiben
  für weitere Aufgüsse). Außerdem sendet die App vorher immer `pause`. **[abgeleitet]**
Test **`pause` → `cancel`** (wie in der Original-App) **[belegt]**:

| Zeit | Ereignis |
|---|---|
| 13:53:57 | `brewTea` (200 ml, 65 °C, 60 s) → ab 13:54:03 `phase` 2 |
| 13:54:06 | `remoteTea` `pause` → 13:54:08 `phase` 5, Pumpe stoppt bei 66 ml |
| 13:54:10 | `remoteTea` `cancel` → 13:54:13 **`phase` 6 (CANCELATION)**, kein weiteres Pumpen |
| 13:54:29 | `brewingComplete` (Soll-Werte, wie beim Abbruch am Gerät) |
| danach | `phase` 6 bleibt stehen, `deviceState` 1. Das Display fordert auf, die Kanne zu leeren (Restmenge servieren) |

- **Ein echter Abbruch aus der Ferne geht nur mit `pause` → `cancel`.** Er verläuft wie ein Abbruch am Gerät.
  **[belegt]**, aber nur **vor dem Ziehen** (phase 1/2). Während des Ziehens beendet dieselbe Folge nur das Ziehen,
  siehe „Tests am Gerät (2026-11-28)“ unten.
- Die App sollte „Abbrechen“ immer als `pause`, warten auf `phase` 5, dann `cancel` umsetzen. **[abgeleitet]**

- **`getDeviceStatus`** (`content` `null` oder `{}`) wird vom Gerät **ignoriert**, es kommt keine Antwort. Ping/Pong
  läuft weiter. **[belegt]** Vermutlich hat früher die Cloud diese Anfrage aus ihrem Zwischenspeicher beantwortet.
  Der Server sollte sich also den letzten Status merken. **[abgeleitet]**

### `brewTea` außerhalb der Grenzen: **Absturz** (2026-11-25)

Gesendet: wie oben, aber **`temperature: 50`** (das Display erlaubt mindestens 65 °C), 100 ml, 30 s. **[belegt]**

| Zeit | Ereignis |
|---|---|
| 12:05:06 | `brewTea` gesendet. Danach keine Nachricht mehr, der nächste WebSocket-Ping bleibt unbeantwortet, und das Gerät quittiert nicht einmal mehr TCP-Pakete |
| 12:05:34 | **Neue Verbindung** (die alte bleibt halboffen), `deviceStatus` mit **`deviceState` 6**, `checkUpdate`, `messageCountRequest` |
| ab 12:05:37 | Das Gerät **fordert eine Spülung** und führt sie aus (Elevator 2, Auslauf wechselt 4/0/1), `deviceState` bleibt 6 |
| 12:11:49 | Spülung beendet, `deviceState` 0, Gerät wieder bereit (Wasser ok, Abwassertank nicht voll) |

Das Display zeigte **keine Fehlermeldung**, nach dem Neustart direkt die Pflicht-Spülung. Zwischendurch musste
der Abwassertank geleert werden, deshalb dauerte die Spülung insgesamt ca. 6 min. **[belegt]** (Beobachtung am Gerät)

Folgerungen:
- Ein Wert außerhalb des zulässigen Bereichs bringt die Firmware zum **Absturz und Neustart** (ca. 28 s). **[belegt]**
  Die Firmware prüft den Befehl also nicht. **[abgeleitet]**
- `deviceState` 6 = Pflicht-Spülung nach Neustart bzw. Fehler. Eine selbst gestartete Spülung ist `2`. **[abgeleitet]**
  Nach einem Stromausfall ebenso (2026-11-29, siehe „Wartung am Gerät“).
- **Der Server muss alle Parameter selbst gegen die Gerätegrenzen prüfen**, bevor er `brewTea` sendet.
  Festgelegt: nur innerhalb der UI-Grenzen senden, also **65–100 °C und 200–500 ml** (siehe
  [entscheidungen.md](entscheidungen.md)). 100 ml liefen zwar, werden aber nicht genutzt.
- Ein Server, dem eine Verbindung wegbricht, darf nicht auf das Schließen der alten Verbindung warten: Beim Neustart
  kommt eine neue Verbindung, während die alte noch halboffen ist. **[belegt]**

### `checkUpdate`

```json
{"swVersion": "4.6.4", "blVersion": "0.0.0", "dbVersion": "0.0.0", "sbVersion": "0.0.0", "abVersion": "0.0.0",
 "wifiHwVersion": "0.0.0", "wifiSwVersion": "0.0.0", "touchHwVersion": "0.0.0", "touchSwVersion": "0.0.0",
 "displayHwVersion": "0.0.0", "cameraHwVersion": "0.0.0", "flashHwVersion": "0.0.0"}
```

### `messageCountRequest`

`content` ist leer (`{}`). **[belegt]**

### Test der openTemial-API am Gerät (2026-11-25)

Ablauf über die HTTP-API von openTemial (M1), 200 ml, 65 °C, 60 s **[belegt]**:

| t | API | Gerät |
|---|---|---|
| 0 s | `POST …/bruehen` → 202 `gesendet` (Gerät war gerade zum Poll verbunden) | |
| 3–8 s | | `phase` 0, `deviceState` 1, dann `phase` 2 |
| 11 s | `POST …/pause` | nach ca. 2,5 s `phase` 5 |
| 19 s | `POST …/fortsetzen` | nach ca. 5 s wieder `phase` 2 |
| 27 s | `POST …/abbrechen` (Server: `pause`, warten auf `phase` 5, `cancel`) | nach 1,7 s pausiert, dann `phase` 6 und `brewingComplete` |

Damit sind Pause und Fortsetzen auch über den Server erprobt und der Abbruch-Ablauf wie in M0 bestätigt.

### Aufwecken und mehrere Aufgüsse per `brewTea` (2026-11-25)

Werte immer 200 ml, 65 °C, 30 s. Das Gerät übernimmt die gesendeten Werte, auch bei einer Vorwerk-`teaId`
(geschätzte Zeiten passen zu 65 °C und 30 s, nicht zur Datenbank). **[belegt]**

| Test | `teaId` | `qrCode` | `increments` | Ergebnis |
|---|---|---|---|---|
| 1 | -20 | – | 6, `preWashTime` 10 | Aufwecken läuft (phase 1, 78 s, geschätzt 72). `multibrew` 1, `brewingComplete` meldet `increments` 1. Am Ende nur die übliche Frage „Erneut aufgießen?“ |
| 2 | 20026 (Schwarztee) | Schwarztee Code 1 | 2 | Titel „Schwarztee“, `multibrew` 2. Ende: „Aufguss 2/2 abgeschlossen“, `increment` 1. Der Code war morgens schon gescannt und einmal gebrüht |
| 3 | 20021 (Gelbtee) | Gelbtee Code 1 | 3 | `multibrew` 3, `increment` 0, Display „1/3 fertig“ und Angebot für den nächsten Aufguss |
| A | 20021 | Gelbtee Code 1 | 3 | während das Angebot offen ist gesendet: wird angenommen, `increment` 1, „2/3“ |
| B | 20021 | Gelbtee Code 2 | 3 | `increment` 0, „1/3“ |
| C | 20021 | Gelbtee Code 1 | 3 | `increment` 2, „3/3“, danach nur „Fertig“ |
| – | `remoteTea done` | | | Reihe beendet, `deviceState` 0, `remoteState` 0 |

Folgerungen:
- **Aufwecken** per `brewTea`: `preWashTime` 10 beim ersten Aufguss (so sendet es die Original-App). **[belegt]**
- `teaId` -20 ist „manueller Tee“ und immer ein Aufguss. **[belegt]**
- **Mit `teaId` und `qrCode` einer Vorwerk-Sorte führt das Gerät die Aufgüsse selbst**, wie nach einem Scan. Es
  zählt **je Code** (`uniqueId`) und merkt sich den Stand **mehrerer Codes gleichzeitig**. Das gesendete
  `increment` 0 überschreibt den Zähler nicht. **[belegt]**
- **Offene Reihe:** Nach einem Aufguss bleibt das Gerät in phase 8 mit `deviceState` 1 und bietet den nächsten
  Aufguss an. Ein `brewTea` in diesem Zustand startet ihn sofort, ohne Bedienung am Gerät. **[belegt]**
- `remoteTea done` schließt die Reihe. **[belegt]**
- Offen: `teaId` -30 ohne Code (eigenes Preset der Original-App), Rücksetzen eines Zählers nach „3/3“. Das
  Zusatzsymbol ist inzwischen geklärt: Aufwecken je Sorte, in beiden Spalten ([qr-codes.md](qr-codes.md)).
  **[offen]**

### Zähler zurücksetzen? Einzeltee mit „Fertig“ (2026-11-25)

| Test | Befehl | Ergebnis |
|---|---|---|
| R1 | Pu-Erh Code 1 (`teaId` 20024, 6 Aufgüsse) | `increment` 0, „1/6“ |
| R2 | `remoteTea done` in die offene Reihe, danach Pu-Erh Code 1 erneut | `increment` 1, „2/6“ |
| Y | Pu-Erh Code 1 mit `increment` 5 | `increment` 2, „3/6“ |
| 4 | Einzeltee `teaId` -20, nach dem Servieren `remoteTea done` | „Erneut aufgießen?“ verschwindet, Startbildschirm, `deviceState` 0 |

Folgerungen **[belegt]**:
- `done` schließt nur die offene Reihe, der Zähler eines Codes bleibt. Das gesendete `increment` wird ignoriert,
  das Gerät zählt ausschließlich selbst. Einen Code-Zähler kann der Server nicht zurücksetzen.
- Auch nach einem Einzeltee bleibt das Gerät während „Erneut aufgießen?“ in phase 8 mit `deviceState` 1. `done`
  beendet das und kehrt zum Startbildschirm zurück.
- Entscheidung daraus: openTemial zählt Aufgüsse selbst und sendet ohne Vorwerk-Code (siehe
  [entscheidungen.md](entscheidungen.md)).
- `brewTea` in die offene Reihe (phase 8, `deviceState` 1): Etwa eine Sekunde danach meldet das Gerät kurz
  `deviceState` 0, dann phase 0 und `deviceState` 1, und der Aufguss läuft (Mitschnitte 2026-11-25, 16:11 bis 16:17
  und 16:40 bis 16:44). `deviceState` 0 heißt hier also nicht „Reihe beendet“. **[belegt]**
- Endet „Erneut aufgießen?“ am Gerät („Fertig“ getippt) bzw. per `done`, folgt `deviceState` 0 ohne neuen
  `brewStatus`. **[belegt]** für `done` (Test 4 oben) und für „Beenden“ am Gerät (T1 am 2026-11-28). openTemial wertet
  `deviceState` 0 ohne vorherigen `brewTea` (30 s) als Ende der Runde.
- Im Betrieb kam dieses `deviceState` 0 auch ohne Bedienung aus der Ferne, gut 30 min nach dem ersten von zwei
  Aufgüssen (2026-12-05: 31 min, 2026-12-21: 35 min). **[belegt]** (Log auf dem Server) Ob „Erneut aufgießen?“ dort
  nach einer festen Zeit abläuft oder am Gerät „Beenden“ getippt wurde, ist **[offen]**. openTemial bietet danach
  den nächsten Aufguss weiter an, als `brewTea` aus der Ruhe mit derselben `uniqueId`. Dass das Gerät eine schon
  benutzte `uniqueId` bei `teaId` -20 einfach übernimmt, ist **[abgeleitet]** (es zählt nur bei Vorwerk-Codes selbst).

### Abwassertank wird während des Aufweckens voll (2026-11-25)

Tee mit Aufwecken und 2 Aufgüssen per App. **[belegt]**
- Während phase 1 (Aufwecken) meldet `deviceStatus` plötzlich `wasteWaterTankFull: true`. Eine Sekunde später
  wechselt das Gerät **von selbst** in phase 5 (pausiert), `remainingTotalTime` bleibt stehen. Der Server hatte kein
  `pause` gesendet.
- `remoteTea resume` ignoriert das Gerät, solange der Tank voll ist (fünfmal gesendet, keine Wirkung).
- Tank entnommen, geleert, wieder eingesetzt: Sobald `wasteWaterTankPresent` wieder true ist, macht das Gerät **von
  selbst** weiter (in derselben Sekunde zurück in phase 1). Die Restzeit läuft ab dem Stand vor der Pause.
- Folge für openTemial: Pausen mit vollem Tank, offenem Deckel usw. als „Pausiert vom Gerät“ mit Grund anzeigen
  (Hinweisband oben), `fortsetzen` nicht anbieten (sonst 409 mit Grund); nach dem Beheben läuft es von selbst weiter.


### Tests am Gerät (2026-11-28)

Unter Aufsicht, alle mit 65 °C, 200 ml, 30 s. Mitschnitt `captures/mitschnitt-2026-11-28-112758.jsonl`. **[belegt]**

| Test | Ablauf | Ergebnis |
|---|---|---|
| T1 | `brewTea` „Test“, 2 Aufgüsse; nach Aufguss 1 bei „Erneut aufgießen?“ am Gerät **„Beenden“** | phase 8 → `deviceState` 0, kein weiterer `brewStatus`. openTemial beendet die Runde (1 von 2), Verlauf „Aufguss 1/2“ |
| T2 | Tee am Gerät eingestellt | `brewingComplete` mit `teaId` -20 ohne `uniqueId`, Verlauf „Am Gerät eingestellt“ |
| T3 | Vorwerk-Code Schwarztee, Werte am Gerät geändert (Ziehzeit 2:00 → 0:30, 95 → 65 °C, 500 → 200 ml) | `brewingComplete` mit `teaId` 20026 und den **geänderten** Werten, `increment` 0, `increments` 2 |
| T4 | `brewTea`, in phase 3 (5 s gezogen) `pause` → phase 5 → `cancel` | **kein Abbruch:** sofort `brewingComplete` (`duration` 30, gezogen 10 s), dann phase 4 (Servieren), phase 8 |
| T4b | wie T4, aber `pause` → `cancel` in phase 2 (Aufheizen) | echter Abbruch: phase 5 → 6, `brewingComplete`, Kanne leeren |

- Am Gerät zeigt „Erneut aufgießen?“ zwei Symbole ohne Beschriftung: **„Beenden“** und **„Erneut aufgießen“**.
- Nach einem Vorwerk-Code lassen sich die Werte am Gerät ändern. `brewingComplete` meldet die tatsächlich
  verwendeten Werte, die `teaId` bleibt die der Sorte.
- Der Schwarztee-Code (`uniqueId` 189156735) meldete diesmal `increment` 0, am 2026-11-25 war es schon 1. Der Zähler
  je Code ist also inzwischen verfallen, etwa durch Zeitablauf oder einen Neustart des Geräts. **[abgeleitet]**
- `cancel` aus der Pause hängt von der Phase ab: vor dem Ziehen echter Abbruch, beim Ziehen sofort fertig. Die
  Web-App zeigt deshalb ab dem Ziehen „Ziehen beenden“ statt „Abbrechen“ (`ziehenBegonnen`: phase 3, oder phase 5 mit
  `currentTimeBrewing` > 0). Der Verlauf trägt dann die tatsächlich gezogene Zeit ein.

### Wartung am Gerät (2026-11-28)

Alle Wartungen über das Menü „Wartung“ am Gerät, mitgeschnitten (`captures/mitschnitt-2026-11-28-121939.jsonl` und
`…-130244.jsonl`). Das Menü bietet Restentleerung, Kurzspülung, Reinigung, Entkalken und Ausgusskammer leeren.
**[belegt]**, soweit nicht anders gekennzeichnet.

| Wartung | `deviceState` | Dauer | Beobachtung |
|---|---|---|---|
| Kurzspülung | **2** | ca. 75 s | Lift 4/5/2, Auslauf wechselt zwischen hinten offen (0) und hinten zu (1) |
| Ausgusskammer leeren | bleibt **0** | ca. 36 s | nur der Auslauf fährt nach vorn (3) und zurück |
| Restentleerung | **5** | ca. 90 s | Der Frischwassertank soll entnommen werden, `enoughFreshWater` false |
| Entkalken | **4** | ca. 22 min (mit Entkalker) | siehe unten |
| Reinigung | 3 laut App | – | im Menü nicht getestet |
| Wartung nach dem Einschalten | **6** | – | nach Stromausfall oder Absturz, siehe unten |

- Während keiner Wartung schickt das Gerät `brewStatus`, `brewingComplete` oder eine Restzeit. Von außen sichtbar sind
  nur `deviceState`, die Tanks und die Stellung von Lift und Auslauf.
- Einen eigenen Wert „Frischwassertank eingesetzt“ gibt es nicht. Ein entnommener Tank erscheint als
  `enoughFreshWater: false`.
- `positionOutlet` 6 (laut App LOCKED) kam beim Entkalken für eine Sekunde vor.
- Die Empfehlungsfelder `descaling`, `cleaningShort`, `cleaningLong` und `filterChange` standen vor und nach allen
  Wartungen auf 0. Wann das Gerät 1 (empfohlen) oder 2 (erforderlich) meldet, ist **[offen]**.

**Wartung nach dem Einschalten** (2026-11-29, das Gerät war stromlos): Das Display verlangt wie nach jedem
Stromausfall eine Reinigung oder Kurzspülung. Gewählt wurde Reinigung, ihr erster Schritt ist „Restentleerung der
Pumpe“. Die Web-App zeigte dabei „Bricht ab“, das Gerät meldete also `deviceState` 6. **[belegt]** (Beobachtung von
Marcel) In der Zeit (eine lange Verbindung von etwa 8 min) hat der Server keine Wartung mit `deviceState` 2–5
erkannt. **[belegt]** (Server-Log) Die Reinigung lief also nicht unter 3 (laut App CLEANING_LONG).

- `deviceState` 6 heißt in der Original-App CANCELING, kam bisher aber nur nach dem Einschalten bzw. nach einem
  Absturz vor (siehe „`brewTea` außerhalb der Grenzen“), jeweils während der verlangten Wartung. Ein Abbruch per
  Fernsteuerung bleibt bei `deviceState` 1 mit phase 6. 6 bedeutet also in der Praxis „Wartung nach Neustart“.
  **[abgeleitet]** openTemial erfasst 6 deshalb als Wartung `neustart`.

**Kurzspülung nach dem Einschalten** (2026-11-30): Gerät einige Minuten stromlos, dann Kurzspülung gewählt.
Mitgeschnitten über den Live-Stream des Servers (`captures/neustart-2026-11-30.jsonl`). **[belegt]**

| Zeit | Ereignis |
|---|---|
| 07:59:01 | Gerät verbindet sich neu |
| 07:59:02 | erster `deviceStatus`: **`deviceState` 6**, `activityState` 2, Lift 4 |
| 07:59:06 | Lift 5, dann 2 |
| 07:59:12 bis 08:01:25 | Auslauf wechselt zwischen 4, 0 und 1 (wie die Kurzspülung im Menü und die Pflicht-Spülung nach dem Absturz) |
| 08:01:28 | Lift 4, um 08:01:47 Lift 5 |
| 08:01:47 | **`deviceState` 0**, Lift 1, kurz darauf `activityState` 0 |

- Auch die Kurzspülung nach dem Einschalten läuft durchgehend unter `deviceState` 6, nicht unter 2 wie im Menü.
  Dauer knapp 3 min. **[belegt]**
- `cleaningShort` und `cleaningLong` blieben 0, andere Felder kamen nicht hinzu. **[belegt]**
- Kurzspülung und Reinigung nach dem Einschalten sind also am `deviceState` nicht zu unterscheiden, beide melden 6.
  Unterschiede zeigen sich höchstens in Dauer und Ablauf: die Reinigung am 2026-11-29 dauerte mehrere Minuten länger
  und beginnt mit der Restentleerung. **[abgeleitet]** openTemial nennt beides deshalb „Wartung nach Neustart“.

**Entkalken**, Ablauf laut Display (Notizen von Marcel) und Mitschnitt:
1. Start im Menü, `deviceState` 4. Er bleibt bis zum Ende 4, auch während der Spülgänge und wenn am Display
   „Reinigung“ steht. Zwischen zwei Läufen meldete das Gerät kein `deviceState` 0, solange das Menü offen blieb.
2. Tank entnehmen, entleeren und bis „min“ auffüllen, **Entkalker einfüllen**. Eine Packung Vorwerk-Entkalker enthält
   **15 g**. Bei handelsüblichem Entkalker die Menge hier nachtragen. Wer den Hinweis überliest, bekommt einen
   Durchlauf ohne Entkalker; das Gerät erkennt das nicht.
3. Entkalkerlösung läuft durch, danach „Kammer leeren, nicht trinken“.
4. Drei Spülgänge („Reinigung“, 1/3 bis 3/3) mit frischem Wasser, je Tank entnehmen, ausspülen und auffüllen, jeder
   Gang wird mit „Weiter“ bestätigt.
5. Der Abwassertank meldete gegen Ende `wasteWaterTankFull` dauerhaft (vorher einmal kurz für eine Sekunde).
6. Ende: `deviceState` 4 → 0.

**Fernsteuerung während der Wartung:** `remoteTea` `pause`, `cancel` und `done` während des Entkalkens (Spülgang)
ignoriert das Gerät vollständig, es kommt keine Antwort und keine Statusänderung (Test 13:03 bis 13:04). Am Display
gibt es dort kein Abbrechen, nur „Weiter“. Die Original-App sendet nur `brewTea`, `remoteTea` und
`getDeviceStatus` und hat keinen Befehl für Wartungen (siehe [referenz/temial-app.md](referenz/temial-app.md)).
Wartung lässt sich also nur am Gerät starten und beenden.
