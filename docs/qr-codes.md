# QR-Codes (Temial-Codes)

## Quelle

Vorwerk hat vor der Abschaltung ein PDF „Temial-Codes für deine Lieblingsteesorten“ veröffentlicht (erstellt
2023-10-13). Es liegt nicht im Repo, weil es Material von Vorwerk ist; wer es braucht, muss es im Netz suchen. Die
dekodierten Inhalte stehen in [referenz/vorwerk/temial-codes.json](referenz/vorwerk/temial-codes.json).

- Auf dem PDF steht: „Bitte beachte, dass deine Temial die Softwareversion 4.6.4 benötigt.“ **[belegt]**
- Es gibt 9 Teesorten mit je 2 Codes, beide Spalten sind inhaltlich gleich. Ein zusätzliches Symbol (Blatt mit
  Tropfen) steht **je Sorte in beiden Spalten** bei Gelbtee, Grüntee, Oolongtee und Pu-Erh-Tee und bedeutet
  **Aufwecken**. **[belegt]** (PDF bei 300 dpi geprüft; die frühere Annahme „rechte Spalte = Vorspülen“ war falsch.)
  Das PDF sagt: „Druck dir einfach die Liste … aus, beschrifte sie für
  deinen Tee“. Da das Gerät den Aufguss-Stand je Code führt, sind zwei Codes je Sorte wohl für zwei verschiedene Tees
  derselben Sorte gedacht. **[abgeleitet]** (siehe [protokoll.md](protokoll.md), „Aufwecken und mehrere Aufgüsse“).
  Angedruckt sind Ziehzeit, Temperatur und Anzahl der Aufgüsse:

| Tee | Zeit | Temp. | Aufgüsse | Aufwecken | teaId |
|---|---|---|---|---|---|
| Früchtetee | 10 min | 100 °C | 1 | – | 20020 |
| Gelbtee | 1 min | 80 °C | 3 | ja | 20021 |
| Grüntee | 1:30 min | 80 °C | 2 | ja | 20022 |
| Kräutertee | 10 min | 100 °C | 1 | – | 20023 |
| Pu-Erh-Tee | 0:30 min | 100 °C | 6 | ja | 20024 |
| Rooibostee | 10 min | 100 °C | 1 | – | 20025 |
| Schwarztee | 2 min | 95 °C | 2 | – | 20026 |
| Weißtee | 2 min | 95 °C | 2 | – | 20027 |
| Oolongtee | 1:30 min | 85 °C | 4 | ja | 20028 |

## Format

Inhalt: der Text `VORWERK2`, gefolgt von 82 Zeichen Base32 (RFC 4648, ohne Padding), das ergibt **51 Bytes**. **[belegt]**

| Bytes | Wert | Bedeutung |
|---|---|---|
| 0–1 | `01 38` | bei allen Codes gleich: Format- bzw. Typkennung **[offen]** |
| 2–5 | u32 little-endian | **`uniqueId`**, pro Code verschieden **[belegt]** |
| 6–7 | u16 little-endian | **`teaId`**, pro Teesorte, bei beiden Varianten gleich **[belegt]** |
| 8–10 | `0f 2f 24` | bei allen Codes gleich **[offen]** |
| 11–50 | 40 Bytes | wirken zufällig: vermutlich verschlüsselte Parameter und/oder Signatur/MAC **[abgeleitet]** |

Beleg für `uniqueId`/`teaId`: Der gescannte Code „Schwarztee ohne Vorspülen“ enthält `uniqueId` 189156735 und `teaId`
20026. Genau diese Werte meldet das Gerät in `brewingComplete` bzw. `brewStatus`. **[belegt]** (2026-11-25)

Brühparameter wie Temperatur, Zeit, Aufgüsse und Vorspülen stehen **nicht im Klartext** im Code. Sie stecken
vermutlich in den 40 Bytes oder in einer Tabelle im Gerät. **[offen]** Die 40 Bytes würden zu einer
160-Bit-ECDSA-Signatur (r‖s) passen. Das ist reine Spekulation.

## Verhalten am Gerät (Firmware 4.6.4)

- **Ein Vorwerk-Code funktioniert offline:** Nach dem Scan zeigt das Gerät Name und Parameter an, ein Druck auf
  „Start“ brüht. Am Ende wird der zweite Aufguss angeboten. Vom Server kam dabei keine Antwort. **[belegt]**
- Das Gerät meldet den Scan an den Server: `deviceStatus` enthält das Feld **`QRCodeContent`** mit dem kompletten
  QR-Text. Es erscheint mit dem Scan und verschwindet nach dem Brühen wieder. **[belegt]**
- Details zum Brühvorgang: [protokoll.md](protokoll.md), Abschnitt „Brühen“.

### Test mit veränderten und fremden Codes (2026-11-25)

| Code | Inhalt | Display | Netzwerk |
|---|---|---|---|
| A | `OPENTEMIAL1:TEST-001` (fremd) | „Ungültiger Code – Bitte nur Temial-Codes verwenden“ | nichts |
| B | Schwarztee-Code, `uniqueId` + 1 | dasselbe | nichts |
| C | Schwarztee-Code, letztes Byte gekippt | dasselbe | nichts |

**[belegt]** Das Gerät war währenddessen durchgehend verbunden. Es kam weder ein `deviceStatus` noch ein
`QRCodeContent`.

Folgerungen **[abgeleitet]**:
- Das Gerät prüft die Codes **lokal und kryptografisch**. Schon eine Änderung im Klartextteil (`uniqueId`) macht den
  Code ungültig. Die 40 Bytes sind also eine Signatur oder ein MAC über den gesamten Inhalt.
- Eigene Codes im Vorwerk-Format lassen sich ohne den Schlüssel nicht erzeugen.
- Fremde Codes erreichen den Server nicht. Ein eigenes QR-Format scheidet damit aus.

## Folgen für eigene QR-Presets (M3)

Aussichtsreicher Weg: **Original-Codes als „Tasten“ umbelegen.**
- Jeder gültige Vorwerk-Code wird per `QRCodeContent` gemeldet und hat eine eindeutige `uniqueId`. **[belegt]**
- openTemial könnte einer `uniqueId` ein eigenes Preset zuordnen und beim Scan per `brewTea` eigene Parameter
  senden. Allein mit dem PDF wären das 18 Plätze, mit weiteren Original-Codes (Sachets, Karten) mehr.
- `brewTea` funktioniert grundsätzlich. **[belegt]** Solange das Scan-Ergebnis angezeigt wird, ignoriert das Gerät
  `brewTea` jedoch. **[belegt]** (siehe [protokoll.md](protokoll.md))
- Möglicher Ablauf: **Code scannen → am Gerät abbrechen → openTemial startet das zugeordnete Preset** (der Server
  merkt sich das zuletzt gemeldete `QRCodeContent`). Alternativ fragt die App nach dem Scan nach. Beides ist noch
  zu erproben. **[abgeleitet]**
