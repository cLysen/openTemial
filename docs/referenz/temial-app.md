# Referenz: Original-App „Temial“ (Android)

> Ausgewertet wurde `com.vorwerk.temial` Version **3.0.4** (APK, sha256 `81eca925…68bd8`). Die Analyse diente
> der Interoperabilität: dekompiliert mit jadx 1.5.6, nur Konstanten und Datenformate notiert, **kein Code
> übernommen**. Die APK liegt nicht im Repo. Stand 2026-11-25.
> **[belegt]** heißt hier „im App-Code gelesen“, nicht „am Gerät bestätigt“.

## Architektur

- Die App verbindet sich per WebSocket mit `appsocket.<umgebung>`, z. B. `https://appsocket.prod.temial.de:443/`,
  mit den Query-Parametern `appId`, `userId`, `deviceId` und `accessToken`. Die Cloud reicht Befehle an das Gerät
  (`devicesocket.…`) weiter. **[belegt]**
- Umgebungen: `prod`, `pre`, `stage` und `dev` unter `temial.de`, dazu China (`*.il.temialchina.com`,
  `*.eu.vorwerk.com.cn`). **[belegt]**
- Nachricht App → Cloud: `{"op": …, "content": …, "async": "true", "durable": "true"}`. **[belegt]**

## Befehle (App → Cloud → Gerät)

| `op` | `content` | Verwendung in der App |
|---|---|---|
| `brewTea` | `PresetMessage` (siehe unten) | Tee starten |
| `remoteTea` | `{"action": "<aktion>", "userId": <int>}` | Laufenden Vorgang steuern |
| `getDeviceStatus` | keiner (`null`) | Status anfordern, z. B. beim Öffnen der Statusansicht |
| `ping` | – | Konstante vorhanden |

`remoteTea`-Aktionen **[belegt]**:

| `action` | Wann die App sie sendet |
|---|---|
| `pause` | beim Öffnen des Abbrechen-Dialogs während des Brühens |
| `resume` | „Fortsetzen“ im Abbrechen-Dialog |
| `cancel` | „Abbrechen“, wenn der Tee wiederverwendbar ist (weitere Aufgüsse möglich) |
| `finish` | „Abbrechen“, wenn der Tee nicht wiederverwendbar ist |
| `done` | Mehrfachaufguss beenden („fertig“) |

**Ein Befehl zum Servieren (Dispense) existiert nicht.** „Dispense“ kommt nur als Phase und als Anzeige- bzw.
Benachrichtigungstext vor („Tee bereit zum Servieren“). Servieren geht also nur am Gerät. **[belegt]**

## `brewTea`-Inhalt (`PresetMessage`)

Felder: `changeDate` (String), `color`, `description`, `duration`, `increment`, `increments`, `name`,
`preWashTime`, `presetId`, `qrCode` (QR-Inhalt), `startInSeconds` (Long), `teaId`, `temperature`, `timerId`,
`uniqueId` (**String**), `userId`, `volume`. **[belegt]**

- `startInSeconds` gehört zur **Timer-Funktion** (zeitversetzter Start). Für einen sofortigen Start setzt die App
  `startInSeconds = 0`. **[belegt]** Am Gerät hat ein Wert von 10 ohne `timerId` den Start nicht verzögert.
- `timerId` verweist auf einen Timer, die App verwaltet Timer über eine eigene API (`DeleteTimer`). **[belegt]**

## Benannte Zustandswerte

`brewStatus.phase` **[belegt]**:

| Wert | Name |
|---|---|
| 0 | NO_BREWING |
| 1 | PREWASH |
| 2 | HEATING |
| 3 | STEEPING |
| 4 | DISPENSE (bereit zum Servieren) |
| 5 | PAUSED |
| 6 | CANCELATION |
| 7 | ERROR |
| 8 | COMPLETED |

`deviceState` (Konstanten „Status“) **[belegt]**: 0 INACTIVE, 1 BREWING, 2 CLEANING_SHORT, 3 CLEANING_LONG,
4 DESCALING, 5 PUMP_EMPTY, 6 CANCELING. Als „in Benutzung“ gelten 2, 3, 4 und 5.

`remoteState`: 1 = BREWING_STARTED_REMOTE. **[belegt]**

`activityState`: Die Konstante USER_ACTIVE_ON_PARAMETER_SCREEN = 1 existiert. Welche Werte genau zu
`activityState` gehören, ist **[offen]**. Am Gerät wurden bisher nur 0 und 2 beobachtet.

`positionOutlet` **[belegt]**: 0 BACK_OPENED, 1 BACK_CLOSED, 2 FRONT_CLOSED, 3 FRONT_OPENED, 4 MOVING,
5 UNKNOWN_ERROR, 6 LOCKED.

`positionElevator` laut App: 0 UP, 1 DOWN, 2 MOVING, 3 UNKNOWN_ERROR. **Widerspruch:** Am Gerät wurden auch
4 und 5 beobachtet. Diese Liste ist also unvollständig oder anders gemeint. **[offen]**

Empfehlungsstufen (für Filter, Reinigung und Entkalkung): 0 NOT_NECESSARY, 1 RECOMMENDED, 2 REQUIRED. **[belegt]**

## Abgleich mit den Beobachtungen am Gerät

- Der Abbruch am Gerät erzeugte `phase` 5 → 6, also PAUSED → CANCELATION. Das passt zur App-Logik: erst
  pausieren, dann abbrechen.
- `deviceState` 6 nach dem Absturz bei 50 °C ist CANCELING. Der abgestürzte Vorgang wurde abgebrochen, das Gerät
  spülte dabei.
- Die selbst gestartete Spülung war `deviceState` 2 = CLEANING_SHORT.
- Beim Servieren steht der Auslauf auf 3 = FRONT_OPENED.

## Wartung und Hinweise (ausgewertet 2026-11-28)

**[belegt]** aus `DeviceStatusPresenter`, `StatusType` und den deutschen Texten der App:
- Die App startet keine Wartung. An das Gerät gehen nur `brewTea`, `remoteTea` (`done` sowie Pause/Fortsetzen/Abbruch
  beim Tee) und `getDeviceStatus`.
- Läuft eine Wartung (`deviceState` 2–5), zeigt die App „Deine Teemaschine ist gerade beschäftigt.“ mit dem Titel
  Kurzspülung (2), Reinigung (3), Entkalken (4) oder „Restentleerung Wasserpumpe“ (5).
- Hinweise aus `deviceStatus`: Bei `descaling`, `cleaningShort`/`cleaningLong` oder `filterChange` gleich 1 oder 2
  erscheinen „Entkalken empfohlen“, „Reinigung empfohlen“ bzw. „Filterwechsel empfohlen“. Für das Entkalken gibt es
  einen eigenen Bildschirm („Wir empfehlen deine Temial-Teemaschine zu entkalken.“, „Bitte folge den Anweisungen auf
  dem Display deiner Teemaschine.“).
- Ein Feld `errorNumber` in `deviceStatus` führt zu „Fehler <Nummer>“ und „Wir haben ein Problem festgestellt.“ mit
  dem Kundenservice. Am Gerät bisher nicht beobachtet.
- Weitere Felder, die die App aus `deviceStatus` liest: `isCached`, `isOffline`, `timestamp` (vermutlich von der Cloud
  ergänzt), `QRCodeContent`, `teaId`.
