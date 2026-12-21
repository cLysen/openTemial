# Offene Fragen

Status: **offen** · **in Arbeit** · **beantwortet**. Antworten bitte mit Kennzeichnung und Quelle eintragen
(siehe [README.md](README.md)).

## Cloud / Protokoll

### C1 Welchen Host kontaktiert das Gerät im Betrieb?
- Status: **teilweise beantwortet** (Hostname bekannt, Port und Protokoll offen)
- Antwort: Laut DNS-Log (Pi-hole, 2026-11-25, ca. 18 Minuten nach dem Einschalten, 177 Anfragen) **[belegt]**:

  | Domain | Anfragen | Ergebnis |
  |---|---|---|
  | `devicesocket.prod.temial.de` | 173 | NXDOMAIN (existiert nicht mehr) |
  | `ts.prod.temial.de` | 2 | NXDOMAIN |
  | `ts.il.temial.com.cn` | 2 | löst auf (2026-11-25: `52.80.108.248`, AWS China) |

  - Ablauf beim Start: zuerst `ts.prod.temial.de` und gleich danach `ts.il.temial.com.cn`, ca. 40 s später beginnt
    die Schleife auf `devicesocket.prod.temial.de` (alle ca. 5–6 s, solange keine Verbindung zustande kommt). **[belegt]**
  - `devicesocket.prod.temial.de` ist sehr wahrscheinlich der WebSocket-Endpunkt (entspricht dem `BaseHost`). **[abgeleitet]**
  - `ts` ist ein **Zeitserver (NTP)**. Im Firewall-Log (OPNsense) folgt sekundengenau auf jede DNS-Anfrage nach
    `ts.il.temial.com.cn` ein UDP-Paket an `52.80.108.248:123`. Anderer Verkehr zu diesem Host ist nicht zu sehen.
    **[belegt]** (Firewall-Log, 2026-11-25) Die `.de`-Variante ist tot, `ts.il.temial.com.cn` dient als Fallback.
    Ob der Server antwortet, ist **[offen]**: Antworten laufen über den State und werden nicht geloggt.
  - Für eine Prüfung von TLS-Zertifikaten braucht das Gerät die korrekte Uhrzeit. Deshalb besser einen lokalen
    NTP-Server bereitstellen (DNS-Eintrag für beide `ts`-Namen auf einen lokalen NTP-Server), statt NTP nur zu sperren.
    **[abgeleitet]**
  - **Port 443/TCP.** Nach der DNS-Umleitung von `devicesocket.prod.temial.de` auf einen eigenen Host schickt das Gerät
    TCP-SYNs an Port 443. Es versucht es mehrfach (1 s, 2 s, 4 s Abstand) und startet dann mit neuem Quellport von
    vorn. **[belegt]** (tcpdump, 2026-11-25) Daraus folgt sehr wahrscheinlich TLS (`wss://`). **[abgeleitet]**
  - Es ist **TLS**, und die SNI lautet `devicesocket.prod.temial.de`. Details siehe C2.
  - Weitere Hostnamen der alten Cloud aus den Zertifikaten (crt.sh) **[belegt]**: `appsocket`, `callback`, `gui`,
    `tearex`, `teeberater`, `connect`, `km` jeweils unter `prod.temial.de`, dazu eine Staging-Umgebung `*.pre.temial.de`.
    Vermutlich war `appsocket` der Endpunkt der App und `teeberater`/`tearex` der Tee-Katalog. **[abgeleitet]**

### C2 TLS: verbindet das Gerät mit `ws://`/`http://`? Prüft es Zertifikate, und welche CA akzeptiert es?
- Status: **teilweise beantwortet** (`ws://` geht, Vertrauen in die LE-Kette `Root YR` noch offen)
- Antwort: **Mit einem `http://`-BaseHost verbindet sich das Gerät unverschlüsselt per `ws://`.** **[belegt]**
  (2026-11-25, siehe [protokoll.md](protokoll.md))
- Zur Original-Cloud: ClientHello des Geräts (Mitschnitt, 2026-11-25) **[belegt]**:
  - TLS 1.2 (`client_version 0x0303`), keine Session-ID, keine ALPN-Angabe.
  - SNI: `devicesocket.prod.temial.de`.
  - Cipher Suites: **nur statischer RSA-Schlüsseltausch**, kein (EC)DHE:
    `TLS_RSA_WITH_AES_128_CBC_SHA256`, `…_AES_128_CBC_SHA`, `…_AES_128_GCM_SHA256`, `…_AES_256_CBC_SHA256`,
    `…_AES_256_CBC_SHA`, `…_AES_256_GCM_SHA384`, plus `EMPTY_RENEGOTIATION_INFO_SCSV`.
  - Signaturalgorithmen: `rsa_pkcs1_sha512`, `rsa_pkcs1_sha256`, `rsa_pkcs1_sha1`.
  - Extensions: nur `signature_algorithms` und `server_name` (also kein `supported_groups`, kein
    `extended_master_secret`, kein `renegotiation_info` als Extension).
- Folgen **[abgeleitet]**:
  - Der Server braucht ein **RSA-Zertifikat** und muss **TLS 1.2 mit RSA-Schlüsseltausch** anbieten. Viele moderne
    Standardkonfigurationen haben das abgeschaltet (z. B. Go ab 1.22, nur per `GODEBUG=tlsrsakex=1` wieder aktivierbar;
    manche Reverse-Proxy-Presets). Das ist bei der Wahl von Sprache und Proxy zu berücksichtigen.
  - Ein schlanker Client-Stack (Embedded-TLS) ist wahrscheinlich.
- **Das Gerät prüft Zertifikate.** Auf ein selbstsigniertes RSA-Zertifikat (CN/SAN `devicesocket.prod.temial.de`)
  antwortet es mit dem TLS-Alert `fatal unknown_ca` und bricht ab. **[belegt]** (`openssl s_server`, 2026-11-25)
- Die Original-Zertifikate kamen von **Let's Encrypt** (Zwischenzertifikate R10/R11, ausgestellt bis mindestens
  2025-06-30, gültig bis 2025-09-28). **[belegt]** (crt.sh) Im Vertrauensspeicher des Geräts ist also sehr
  wahrscheinlich *ISRG Root X1*. Denkbar ist auch, dass es nur ein Zwischenzertifikat bzw. einen Schlüssel pinnt.
  **[abgeleitet]**
- **Hostnamenprüfung:** Ein gültiges Let's-Encrypt-RSA-Zertifikat für eine *andere* Domain (Kette
  `YR2` → `Root YR` → cross-signiert von `ISRG Root X1`) beantwortet das Gerät mit `fatal bad_certificate`. Auf das
  selbstsignierte Zertifikat mit passendem Namen kam dagegen `unknown_ca`. **[belegt]** (2026-11-25, zwei Versuche)
  - Deutung **[abgeleitet]**: Das Gerät prüft den Hostnamen. Bei mbedTLS, das bei Embedded-Geräten üblich ist, hat ein
    Namensfehler (`CN_MISMATCH` → `bad_certificate`) Vorrang vor „CA unbekannt“ (`unknown_ca`). Dazu passen beide
    Ergebnisse. Welcher TLS-Stack wirklich läuft, ist **[offen]**.
  - Damit ist **noch offen**, ob das Gerät der neuen Let's-Encrypt-Kette (`Root YR`) vertraut. Das lässt sich erst mit
    passendem Hostnamen testen, also nach einem Setup mit eigenem `BaseHost`.

### C3 Welche Firmware hat das Gerät? (kommt laut Freemial im `checkUpdate`)
- Status: **beantwortet**
- Antwort: `swVersion` **4.6.4**, `hardwareVersion` **5.0**. Alle anderen Versionsfelder in `checkUpdate` sind
  `0.0.0`. **[belegt]** Die Freemial-Beispiele nennen 6.5.2, dieses Gerät hat also eine ältere Firmware, und der
  Server-Wechsel funktioniert damit trotzdem.

### C4 Was erwartet das Gerät als Antwort auf `checkUpdate`, `messageCountRequest` und `deviceStatus`?
- Status: teilweise
- Antwort: Ohne jede Antwort auf diese drei bleibt die Verbindung stabil (Ping/Pong läuft weiter). **[belegt]**
  Am Display steht „über WLAN verbunden“, das WLAN-Symbol ist aktiv, eine Fehlermeldung erscheint nicht.
  **[belegt]** (Beobachtung am Gerät, 2026-11-25)

### C5 `bindingStatus`: heißt das Feld `receiverId` oder `receivedId`? Welche Werte sind Pflicht?
- Status: teilweise
- Antwort: Eine Antwort mit `receiverId` und `state: BOUND` (Umschlag wie im Freemial-TS-Beispiel) wird ohne
  Fehler hingenommen. Beim nächsten Verbindungsaufbau schickt das Gerät kein `bind` mehr. **[belegt]** Es hat die
  Antwort also wohl akzeptiert. **[abgeleitet]** Welche Felder Pflicht sind, ist **[offen]**.

### C6 Wie verhält sich das Gerät bei Verbindungsabbruch? Reconnect-Intervall, Ping/Pong?
- Status: teilweise
- Antwort: Nach einem Neustart des Servers verbindet sich das Gerät innerhalb weniger Sekunden neu, dann ohne `bind`
  und ohne `checkUpdate`. Den WebSocket-Ping vom Server beantwortet es sofort mit Pong. **[belegt]** Ob das Gerät
  selbst pingt und wie es auf einen „stillen“ Abbruch reagiert (ohne TCP-Reset), ist **[offen]**.
  Im Standby (ab ca. 20 min ohne Bedienung) trennt das Gerät von sich aus und pollt dann im Takt von ca. 41 s (C9).
  **[belegt]**

### C9 Was erwartet das Gerät als Antwort auf `messageCountRequest`? Wie weckt man es aus dem Standby?
- Status: **beantwortet** (Aufwecken), Antwortformat weiterhin offen
- Antwort: Ein `brewTea` während einer Poll-Verbindung (direkt nach `messageCountRequest`) weckt das Gerät und
  startet sofort das Brühen. Eine Antwort auf `messageCountRequest` ist nicht nötig. **[belegt]** (2026-11-25, siehe
  [protokoll.md](protokoll.md), „Standby und Polling“)
- Notiz: Im Standby baut das Gerät alle ca. 41 s eine Kurzverbindung auf, schickt `messageCountRequest` und
  schließt nach ca. 15 s wieder **[belegt]** (siehe [protokoll.md](protokoll.md), „Standby und Polling“). Vermutlich
  erwartet es eine Anzahl wartender Nachrichten und holt sie dann ab **[abgeleitet]**. Freemial kennt dazu keine
  Antwort. Zu testen ist, ob ein `brewTea` bzw. eine andere Nachricht, die während einer Kurzverbindung geschickt
  wird, angenommen wird oder das Gerät aufweckt.
- Antwort:

### C7 Welche Header-Verarbeitung ist zulässig (Groß-/Kleinschreibung)? Funktioniert ein Reverse-Proxy dazwischen?
- Status: **beantwortet** (für nginx)
- Antwort: Antwort-Header in der Schreibweise `Upgrade`, `Connection` und `Sec-WebSocket-Accept` funktionieren.
  **[belegt]** Auch `Connection: upgrade` (klein, wie aiohttp und nginx es schreiben) mit zusätzlichen Headern `Date` und
  `Server` nimmt das Gerät an (Test 2026-11-25, siehe [protokoll.md](protokoll.md)). **[belegt]** **nginx als
  Reverse-Proxy funktioniert:** Das Gerät verbindet sich über nginx (`nginx:stable-alpine`, `proxy_http_version 1.1`,
  `Upgrade`/`Connection` weitergereicht) mit openTemial, `bind`, Status und ein Tee laufen normal (2026-11-29).
  **[belegt]** Caddy und Traefik sind nicht getestet. Request-Header des Geräts: siehe [protokoll.md](protokoll.md).

### C8 Was bedeuten die Felder von `brewTea` genau (Einheiten, `increment(s)`, `startInSeconds`, `teaId`, `presetId`)?
- Status: teilweise
- Antwort: `brewingComplete` enthält dieselben Felder: `volume` 500, `temperature` 95, `duration` 120,
  `preWashTime` 0, `increment` 0, `increments` 2. **[belegt]** Daraus folgt: ml, °C, Sekunden, Aufguss-Index
  (0-basiert) und Anzahl der Aufgüsse. **[abgeleitet]**
- **Bestätigt durch `brewTea`** (2026-11-25): 100 ml / 65 °C / 30 s werden exakt so gebrüht und in `brewingComplete`
  zurückgemeldet, ebenso `uniqueId`. Das Gerät startet sofort, `startInSeconds: 10` verzögert nichts. **[belegt]**
  Laut Original-App gehören `startInSeconds` und `timerId` zur Timer-Funktion. Für einen sofortigen Start sendet die
  App `startInSeconds: 0`, und `uniqueId` ist ein String. **[belegt]** (App-Code, siehe
  [referenz/temial-app.md](referenz/temial-app.md)) Weiter **[offen]**: `presetId`, `color`, `name`/`description`
  (Anzeige?), Pflichtfelder, Timer-Verhalten, mehrere Aufgüsse. Werte außerhalb der Grenzen lassen die Firmware
  abstürzen (siehe [protokoll.md](protokoll.md)).

### C10 Was bewirkt `remoteTea` `cancel`, und wie endet „Erneut aufgießen?“?
- Status: beantwortet
- Antwort: `cancel` wirkt nur aus der Pause (`pause` → phase 5 → `cancel`). Vor dem Ziehen (phase 1/2) ist es ein
  echter Abbruch mit phase 6, während des Ziehens wird der Tee sofort fertig (`brewingComplete`, dann Servieren).
  **[belegt]** (Tests 2026-11-25 und T4/T4b am 2026-11-28). „Beenden“ am Gerät bei „Erneut aufgießen?“ führt wie
  `remoteTea done` zu `deviceState` 0 ohne neuen `brewStatus`. **[belegt]** (T1 am 2026-11-28). Details in
  [protokoll.md](protokoll.md), „Tests am Gerät (2026-11-28)“.

### C11 Lässt sich eine Wartung (Spülen, Entkalken) aus der Ferne starten oder abbrechen?
- Status: beantwortet
- Antwort: Nein. Die Original-App hat dafür keinen Befehl, und `remoteTea` `pause`/`cancel`/`done` ignoriert das
  Gerät während des Entkalkens. **[belegt]** (2026-11-28). Sichtbar sind nur `deviceState` 2–6, die Tanks und die
  Empfehlungsfelder. Offen bleibt, wann das Gerät `descaling` usw. auf 1 oder 2 setzt. Details in
  [protokoll.md](protokoll.md), „Wartung am Gerät (2026-11-28)“.

### C12 Was bedeutet `deviceState` 6?
- Status: beantwortet
- Antwort: Die Wartung, die das Gerät nach dem Einschalten verlangt (nach einem Stromausfall oder Absturz), nicht ein
  Abbruch, obwohl die Original-App den Wert CANCELING nennt. Gesehen beim Absturz am 2026-11-25 und nach einem
  Stromausfall am 2026-11-29 (Reinigung gewählt, die ganze Zeit kein `deviceState` 2–5) und am 2026-11-30
  (Kurzspülung gewählt, mitgeschnitten, durchgehend 6). **[belegt]** Kurzspülung und Reinigung nach dem Einschalten
  lassen sich daran also nicht unterscheiden. Die Deutung als „Wartung nach Neustart“ ist **[abgeleitet]**, weil ein
  Abbruch per Fernsteuerung bei `deviceState` 1 bleibt. Details in [protokoll.md](protokoll.md), „Wartung am Gerät“.

### C13 Warum schickt das Gerät `brewingComplete` manchmal doppelt?
- Status: offen
- Notiz: Zweimal im Betrieb gesehen (2026-12-14 und 2026-12-21), jeweils beim ersten von zwei Aufgüssen, 1–3 s
  Abstand, dieselbe Verbindung. **[belegt]** (Verlauf und Log, siehe [protokoll.md](protokoll.md), „`brewingComplete`“)
  Ob das Gerät auf eine Antwort wartet und bei Verzögerung wiederholt, ist **[offen]**. Klären ließe es sich nur mit
  einem Mitschnitt im Betrieb. openTemial ignoriert die Wiederholung, eine Antwort braucht es dafür nicht.
- Antwort:

## QR-Presets

### Q1 Was macht das Gerät beim Scannen eines QR-Codes?
- Status: **für Vorwerk-Codes beantwortet**
- Antwort: Ein Vorwerk-Code (`VORWERK2…`) wird **im Gerät** ausgewertet: Name und Parameter erscheinen, nach „Start“
  wird gebrüht. Zusätzlich meldet das Gerät den kompletten QR-Text im `deviceStatus`-Feld `QRCodeContent`.
  **[belegt]** Siehe [qr-codes.md](qr-codes.md).

### Q2 Funktioniert der Scan heute (ohne Cloud) überhaupt noch? Welche Meldung erscheint am Display?
- Status: **beantwortet**
- Antwort: Ja, die Vorwerk-Codes aus dem PDF funktionieren offline mit Firmware 4.6.4. Es erscheint keine
  Fehlermeldung. **[belegt]** (2026-11-25)

### Q3 Welches Format haben die Original-QR-Codes? Akzeptiert das Gerät beliebige QR-Inhalte?
- Status: teilweise
- Antwort: Das Format ist `VORWERK2` + Base32 → 51 Bytes mit `uniqueId` und `teaId` im Klartext, dazu 40 Bytes,
  vermutlich verschlüsselt bzw. signiert. **[belegt]**/**[abgeleitet]** Siehe [qr-codes.md](qr-codes.md).
- Fremde und veränderte Codes lehnt das Gerät lokal ab („Ungültiger Code – Bitte nur Temial-Codes verwenden“)
  und meldet sie nicht an den Server. Schon eine geänderte `uniqueId` reicht dafür. **[belegt]** Die Codes sind also
  signiert. **[abgeleitet]** Eigene Presets gehen deshalb nur über das Umbelegen von Original-Codes per `brewTea`
  (siehe [qr-codes.md](qr-codes.md)).

## App

### A1 Reichen `deviceStatus` und `brewStatus` für eine Live-Ansicht, oder muss der Server aktiv nachfragen (`getDeviceStatus`)?
- Status: teilweise
- Antwort: `deviceStatus` kommt bei jeder Änderung ungefragt und vollständig (Deckel, Kammer, Tanks, Auslauf).
  **[belegt]** Für den Gerätezustand reicht das also. Während des Brühens kommt `brewStatus` etwa alle 5 s mit
  Phase, Temperatur, Restzeit und Pumpmenge, am Ende `brewingComplete`. **[belegt]** Für eine Live-Ansicht reicht
  das, aktives Nachfragen ist nicht nötig.

## Setup / Anbindung

### S1 Lauscht das Gerät im Normalbetrieb auf Ports?
- Status: **beantwortet**
- Antwort: Nein. Ein TCP-Scan über alle Ports fand nichts Stabiles. Gezielte Verbindungsversuche (u. a. 80, 443, 4478)
  wurden abgelehnt. **[belegt]** (eigener Scan, 2026-11-25) Daraus folgt: Das Gerät ist im Betrieb reiner Client.
  **[abgeleitet]**

### S5 Was bedeutet der per mDNS angekündigte Dienst auf Port 80?
- Status: offen
- Notiz: Das Gerät kündigt `temial._http._tcp.local` und `temial._iot._tcp.local` an, beide mit Port 80, TXT `dev=temial`
  bzw. `ver=1.0.0.0`. **[belegt]** (mDNS-Mitschnitt, 2026-11-25) Port 80 lehnte bei einem Test aber ab. Möglich wäre,
  dass der Dienst nur in bestimmten Modi aktiv ist oder ein Überbleibsel des WLAN-Moduls ist. **[offen]**
- Antwort:

### S2 Ist eine DNS-Umleitung statt eines neuen Setups möglich?
- Status: **beantwortet: nein** (praktisch ausgeschlossen)
- Antwort: Das Gerät prüft CA und sehr wahrscheinlich auch den Hostnamen (C2). Ein gültiges Zertifikat für
  `devicesocket.prod.temial.de` ist nicht zu bekommen. Die Anbindung muss also über das Setup mit eigenem `BaseHost`
  laufen (S3). **[abgeleitet]**
- Notiz: Die Umleitung per lokalem DNS-Eintrag funktioniert. Das Gerät verbindet sich danach mit dem eigenen Host.
  **[belegt]** Es lehnt aber Zertifikate ab, die nicht von einer vertrauenswürdigen CA stammen (C2). Ein gültiges
  Zertifikat für `devicesocket.prod.temial.de` ist nicht zu bekommen, die Domain gehört Vorwerk. Die DNS-Umleitung
  klappt also nur, falls das Gerät den Hostnamen nicht prüft (Test siehe C2). Sonst bleibt das Setup mit eigenem
  `BaseHost` (S3): entweder `http://` ohne TLS, wie in den Freemial-Beispielen, oder `https://` mit einem
  Let's-Encrypt-Zertifikat für eine eigene Domain.

### S3 Lässt sich der Server-Wechsel per Setup rückgängig machen oder wiederholen?
- Status: **beantwortet**
- Antwort: Das Setup über das Menü „Connect“ funktioniert **ohne Werksreset** an einem Gerät, das vorher an die
  Vorwerk-Cloud gebunden war. **[belegt]** (2026-11-25) Auch ein **zweites Setup** mit anderem BaseHost läuft so
  durch, wieder ohne Werksreset (2026-11-29). **[belegt]** Dabei zeigt „Connect“ einen **neuen QR-Inhalt**: Der
  Pairing-Code ändert sich mit jedem Setup, `TEMIAL_QR` also jedes Mal neu auslesen. **[belegt]** Der neue Server
  bekommt danach ein `bind`. **[belegt]** Ein Werksreset ist damit für einen Serverwechsel nicht nötig.

### S4 Wie lang ist der Pairing-Code, und welche CRC32-Variante wird verwendet?
- Status: beantwortet (2026-11-29)
- Antwort: Der Pairing-Code hat **32 Zeichen** und ist identisch mit `bind.code`. **[belegt]** Die CRC ist ein
  CRC-32 mit Polynom `0x04C11DB7` über 32-Bit-Worte (little-endian, Rest mit `0xFF` aufgefüllt), Start und
  Schluss-XOR `0xFFFFFFFF`, abgelegt little-endian. **[belegt]** Ermittelt aus dem Mitschnitt des zweiten Setups
  (6 Frames, eindeutig), ohne Freemial-Code. Details und Testvektoren in
  [protokoll.md](protokoll.md#rahmenformat-verschlüsselung-und-crc).
