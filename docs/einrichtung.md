# Anleitung: Temial mit openTemial verbinden

Diese Anleitung führt Schritt für Schritt durch die Einrichtung: Danach spricht dein Temial nicht mehr mit der
(abgeschalteten) Vorwerk-Cloud, sondern mit deinem eigenen openTemial-Server. Rechne mit etwa 15 Minuten. Ein
Werksreset ist nicht nötig, und du kannst die Einrichtung jederzeit wiederholen, zum Beispiel nach einem Umzug des
Servers.

> [!NOTE]
> **Warum ein Laptop und nicht nur das Handy?** Zum Einrichten muss ein Rechner direkt mit dem Setup-WLAN des Temial
> verbunden sein und dort ein eigenes Netzwerkprotokoll sprechen (TCP-Port 4478). Ein Browser kann das nicht, auch
> nicht als installierte Web-App. Und solange das Handy im Setup-WLAN hängt, erreicht es deinen Server nicht. Deshalb
> braucht es für diesen einen Schritt einen Rechner mit WLAN. Danach läuft alles über die Web-App auf dem Handy.

## Was du brauchst

| | |
|---|---|
| **Temial** | mit Firmware 4.6.4 (nur damit erprobt), Wasser im Tank |
| **Server** | läuft schon mit openTemial, siehe [Schnellstart](../README.md#schnellstart). Er braucht eine **feste IP-Adresse** im Heimnetz (statisch oder per DHCP-Reservierung im Router) |
| **Laptop** | mit WLAN, [uv](https://docs.astral.sh/uv/getting-started/installation/) und [git](https://git-scm.com/) (uv braucht git für die Installation von GitHub). Linux, macOS oder Windows. Kann auch der Server selbst sein, wenn er WLAN hat |
| **Handy** | mit einer QR-Scanner-App (die Kamera-App reicht oft) |
| **Heim-WLAN** | Name (SSID) und Passwort des WLANs, in das der Temial soll |

Notiere dir vorab die **IP-Adresse deines Servers** und den Geräte-Port (Standard `8765`). Daraus wird der
`BaseHost`, zum Beispiel `http://192.168.0.20:8765`. Der Laptop muss diese Adresse nicht erreichen können, der Temial
schon.

## Schritt 1: Setup-Werkzeug auf dem Laptop installieren

Einmalig, solange der Laptop noch im Heim-WLAN ist:

```sh
uv tool install 'opentemial[setup] @ git+https://github.com/cLysen/openTemial'
opentemial setup --help
```

Der erste Befehl installiert openTemial samt Setup-Werkzeug direkt von GitHub (ein Klonen ist nicht nötig), der
zweite zeigt die Hilfe. Ab hier braucht der Laptop kein Internet mehr. Meldet die Shell `opentemial` nicht gefunden,
einmal `uv tool update-shell` ausführen und ein neues Terminal öffnen.

Wer das Repo ohnehin geklont hat, kann stattdessen im Repo-Ordner `uv run --extra setup opentemial setup …`
verwenden. Auf den neuesten Stand bringen: `uv tool upgrade opentemial` (nötig nur, wenn der
[Changelog](../CHANGELOG.md) es sagt, siehe [aktualisieren.md](aktualisieren.md#setup-werkzeug-auf-dem-laptop)).
Später entfernen: `uv tool uninstall opentemial`.

## Schritt 2: Am Temial „Connect“ wählen

1. Am Display oben auf den **grauen Balken** tippen.
2. **„Connect“** wählen.
3. Der Temial zeigt einen **QR-Code** und öffnet gleichzeitig ein eigenes, offenes WLAN namens `Temial-XXXXX`
   (die X sind die letzten fünf Stellen der Seriennummer).

Lass den QR-Code auf dem Display stehen.

## Schritt 3: QR-Code auslesen und auf den Laptop bringen

1. Den QR-Code mit dem Handy scannen. Heraus kommt eine Zeile Text in dieser Form:

   ```
   XXXX:12345678901234567:0:DE:abcdefghijklmnopqrstuvwxyz012345
   ```

   Das letzte Feld ist der **Pairing-Code**, gleichzeitig der Schlüssel für die Einrichtung. Behandle den Text wie
   ein Passwort und poste ihn nirgends öffentlich.
2. Den Text **jetzt** auf den Laptop bringen, solange der Laptop noch Internet hat: zum Beispiel als Notiz, die sich
   synchronisiert, oder als Nachricht an dich selbst. Abtippen geht auch, ist bei 32 Zeichen aber mühsam.

> [!IMPORTANT]
> Der QR-Code ist bei **jedem** „Connect“ neu. Brichst du ab und wählst später erneut „Connect“, musst du ihn neu
> scannen.

## Schritt 4: Laptop mit dem Temial-WLAN verbinden

1. In den WLAN-Einstellungen des Laptops `Temial-XXXXX` wählen. Es ist offen, ein Passwort gibt es nicht.
2. Das Betriebssystem meldet wahrscheinlich „kein Internet“. Das ist richtig so. Achte darauf, dass der Laptop
   **nicht von selbst zurück ins Heim-WLAN wechselt**. Fragt das System, ob die Verbindung trotzdem bestehen bleiben
   soll, mit Ja antworten.
3. **LAN-Kabel abziehen und VPN ausschalten.** Der Temial ist im Setup-WLAN unter `192.168.1.1` erreichbar, ein
   anderes Netz mit derselben Adresse würde stören.

## Schritt 5: Probelauf (ändert nichts)

Auf dem Laptop:

```sh
opentemial setup --nur-lesen
```

Füge bei der Frage nach dem QR-Inhalt den Text aus Schritt 3 ein. Er wird nicht angezeigt. Wenn alles passt, siehst du:

```
Gerät …34567 gefunden, Seriennummer passt zum QR-Code.
Gerät sucht WLANs …
  MeinWLAN                          WPA2/WPA3   Signal 84
  …
Nur gelesen, am Gerät nichts geändert.
```

Prüfe, dass dein Heim-WLAN in der Liste steht. Danach zeigt der Temial **„Verbindungsfehler“**. Das ist harmlos: Er
behält seine bisherige Einstellung. Den Probelauf kannst du auch überspringen.

> [!TIP]
> Nach dem Probelauf am Temial die Meldung wegtippen und erneut **„Connect“** wählen. Den **neuen** QR-Code wie in
> Schritt 3 auf den Laptop bringen. Dafür muss der Laptop kurz zurück ins Heim-WLAN, falls du den Text übers
> Internet schickst. Danach weiter mit Schritt 4.

## Schritt 6: Einrichten

```sh
opentemial setup --ssid "MeinWLAN" --basehost http://192.168.0.20:8765
```

- `--ssid`: Name deines Heim-WLANs, genau so geschrieben wie in der Liste aus Schritt 5. Mit Leerzeichen in
  Anführungszeichen.
- `--basehost`: Adresse deines Servers mit Geräte-Port, höchstens 64 Zeichen.

Das Werkzeug fragt nach dem **QR-Inhalt** und dem **WLAN-Passwort** (beides wird nicht angezeigt). Den
Sicherheitstyp des WLANs übernimmt es aus der Liste des Temial. Vor dem Senden fasst es alles zusammen und fragt
`Senden? [j/N]`. Mit `j` bestätigen. Am Ende steht:

```
Gerät hat die Einstellungen übernommen und verbindet sich jetzt mit dem BaseHost.
```

## Schritt 7: Prüfen

1. Den Laptop wieder mit dem Heim-WLAN verbinden (und LAN/VPN wie gewohnt).
2. Die Web-App öffnen: `http://<server>:8080`. Nach etwa 10 Sekunden steht dort **„Verbunden“** und **„Dein Temial
   ist bereit“**.
3. Kanne unterstellen und einen ersten Tee brühen.

Fertig. Ab jetzt reicht das Handy: Web-App öffnen und brühen. Wie du sie als App auf den Startbildschirm legst, steht
in der [README](../README.md#als-app-installieren).

## Wenn etwas nicht klappt

| Meldung oder Verhalten | Ursache und Abhilfe |
|---|---|
| `Keine Verbindung zu 192.168.1.1:4478` | Laptop ist nicht (mehr) im WLAN `Temial-XXXXX`, der QR-Code wird am Temial nicht mehr angezeigt, oder ein LAN-Kabel/VPN stört. Schritt 2 und 4 wiederholen. |
| `Antwort beginnt nicht mit „CT“` oder `Prüfsumme der Antwort stimmt nicht` | Der QR-Inhalt ist alt oder falsch kopiert. Neu scannen (Schritt 3). |
| `Seriennummer des Geräts passt nicht zum QR-Code` | QR-Code von einem anderen Temial oder ein alter QR-Code. Neu scannen. |
| `Das Gerät sieht das WLAN nicht` | Name falsch geschrieben (Groß-/Kleinschreibung zählt) oder das WLAN ist außer Reichweite. Bei einem versteckten WLAN zusätzlich `--sicherheit 4` (WPA2/WPA3) bzw. `3` (WPA2) angeben. |
| `Gerät meldet Fehler …` | Das Gerät hat die Einstellungen abgelehnt, möglicherweise wegen eines falschen WLAN-Passworts. Passwort prüfen und mit neuem QR-Code wiederholen. |
| `… ist N Byte lang, erlaubt sind höchstens …` | SSID (32), WLAN-Passwort (63) oder BaseHost (64) zu lang. Umlaute zählen doppelt. |
| `Für das Setup fehlt das Paket „cryptography“` | Ohne das Extra installiert: `uv tool install` wie in Schritt 1 mit `[setup]` wiederholen, im geklonten Repo `uv run --extra setup` verwenden. |
| Web-App zeigt das Gerät nicht als verbunden | Läuft der Server (`docker compose ps`)? Stimmt die IP im BaseHost? Lässt die Firewall des Servers Port 8765 aus dem Heimnetz zu? Im Log nachsehen: `docker compose logs -f`. Notfalls die Einrichtung mit der richtigen Adresse wiederholen. |

## Für Fortgeschrittene

- **Ohne Abfragen:** QR-Inhalt, WLAN und BaseHost können auch aus Umgebungsvariablen kommen (`TEMIAL_QR`,
  `TEMIAL_WIFI_SSID`, `TEMIAL_WIFI_KEY`, `TEMIAL_BASEHOST`), etwa aus einer Datei, die nur du lesen kannst:
  `(set -a; . ./setup.env; opentemial setup --ja)` bzw. im Repo `uv run --extra setup --env-file setup.env opentemial setup --ja`. Passwort und Pairing-Code nie als
  Kommandozeilen-Argument übergeben, sie landen sonst in der Shell-History.
- **Was genau passiert:** Das Protokoll (AES-256-CTR, Rahmen, Prüfsumme) ist in
  [protokoll.md](protokoll.md#setup-lokal-tcp-4478) beschrieben.
