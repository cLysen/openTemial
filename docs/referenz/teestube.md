# Referenz: teestube (geprüft und widerlegt)

Fremdes Repo `nielsole/teestube` (GitHub, 3 Commits vom 2025-05-02, **ohne Lizenz**), lokal nur gelesen, nichts
ausgeführt, nichts übernommen. Inhalt: README mit einer Byte-Belegung der Temial-QR-Codes, ein Python-Decoder, eine
Decoder- und eine Generator-Seite in HTML. Zum Cloud-Protokoll steht dort nichts.

## Ergebnis der Prüfung (2026-11-25)

Die Feldaufteilung von teestube wurde an den 18 Codes des Vorwerk-PDFs nachgerechnet
([vorwerk/temial-codes.json](vorwerk/temial-codes.json)). Sie ist **widerlegt** **[belegt]**:

| teestube | tatsächlich ([qr-codes.md](../qr-codes.md)) |
|---|---|
| Byte 2 = Teesorte | unterstes Byte der `uniqueId` (die beiden Schwarztee-Codes: 0x7F und 0x88) |
| Bytes 3–4 = Ziehzeit, Byte 5 = Aufgüsse | weitere Bytes der `uniqueId`, passen zu keiner PDF-Angabe |
| Byte 6 Bit 0 = Aufwecken | unteres Byte der `teaId`, bei beiden Codes einer Sorte gleich |
| 56 Bytes, Crockford-Base32 | 51 Bytes, Base32 nach RFC 4648 |
| Generator für eigene Codes | funktioniert nicht (falscher Kopf, Platzhalter statt Signatur); das Gerät lehnt schon ein geändertes Byte ab |

Die Sortentabelle von teestube stammt offenbar aus denselben PDF-Codes (linke Spalte); „0x05 Rote Beeren“ ist der
Pu-Erh-Code. Die `teaId` in Bytes 6–7 ist durch `brewingComplete` vom Gerät bestätigt
([protokoll.md](../protokoll.md)).

## Ideen, die nicht verfolgt werden

- Firmware per SWD auslesen bzw. per Glitching entsperren, um den Signaturschlüssel zu finden. Risiko für das
  Gerät; bei einer asymmetrischen Signatur (die 40 Bytes passen zu ECDSA) enthielte die Firmware nur den
  öffentlichen Schlüssel. Für openTemial unnötig: Aufguss-Reihen gehen über `brewTea` mit Vorwerk-Code.
- Hinweis aus dem Repo: § 69e UrhG (Dekompilierung zur Herstellung der Interoperabilität) als rechtlicher Rahmen für
  Reverse Engineering.
