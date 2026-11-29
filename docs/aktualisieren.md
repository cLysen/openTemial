# openTemial aktualisieren

Neue Versionen erscheinen als [Release auf GitHub](https://github.com/cLysen/openTemial/releases), was sich jeweils
ändert, steht im [Changelog](../CHANGELOG.md). Wer benachrichtigt werden möchte, stellt auf GitHub „Watch →
Custom → Releases“ ein. openTemial selbst fragt nirgends nach Updates, es nimmt keine Verbindung ins Internet auf.

## Kurz

Im Ordner mit der `docker-compose.yml`:

```sh
docker compose pull      # neues Image laden
docker compose up -d     # Container mit dem neuen Image neu starten
```

Danach zeigt die Web-App oben **„openTemial wurde aktualisiert“**. Auf **„Neu laden“** tippen, dann läuft auch im
Browser die neue Version. Fertig.

- Presets, Einstellungen, Verlauf und geplante Tees bleiben erhalten. Sie liegen im Docker-Volume `opentemial_daten`
  (bzw. im Ordner aus `DATEN_DIR`), nicht im Container.
- **Das Gerät muss nicht neu eingerichtet werden.** Es verbindet sich nach dem Neustart von selbst wieder, meist nach
  etwa 10 Sekunden, im Standby innerhalb einer Minute.
- Am besten aktualisieren, wenn gerade kein Tee läuft. Ein geplanter Tee, dessen Zeit in den Neustart fällt, wird
  noch bis zu 10 Minuten danach gestartet.

## Vor dem Update

1. **Changelog lesen.** Einträge mit **Aktion nötig** verlangen einen Handgriff, etwa eine neue Zeile in der `.env`
   oder ein Update des Setup-Werkzeugs. Alles andere läuft von selbst.
2. **Daten sichern.** Neuere Versionen übernehmen die Daten älterer Versionen und stellen sie bei Bedarf um. Der Weg
   zurück zu einer älteren Version ist dagegen nicht zugesagt, dafür braucht es die Sicherung.

```sh
docker compose stop
docker compose run --rm -T opentemial tar -C /daten -czf - . > opentemial-sicherung-$(date +%F).tgz
docker compose pull
docker compose up -d
```

Der zweite Befehl packt den Datenordner mit dem noch installierten Image in eine Datei neben der
`docker-compose.yml`. Mit `DATEN_DIR=./daten` reicht stattdessen eine Kopie des Ordners (`cp -a daten
daten-sicherung`).

> [!IMPORTANT]
> Die Sicherung enthält die Seriennummer des Geräts und den Verlauf. Nicht öffentlich teilen.

## Prüfen, welche Version läuft

| Wo | Was |
|---|---|
| Web-App | **Einstellungen → Über openTemial → Version** |
| Log | `docker compose logs opentemial \| grep "openTemial "` zeigt z. B. `openTemial 1.0.0 (1a2b3c4)` |
| API | `curl -s http://<server>:8080/api/info` liefert `{"version": "1.0.0", "revision": "…"}` |
| Container | `docker compose ps`: Status `healthy` heißt, die Web-App antwortet |

Die Angabe in Klammern ist der Git-Commit, aus dem das Image gebaut wurde.

## Bei einer Version bleiben oder zurückgehen

Standard ist immer das neueste Release (`latest`). In der `.env` neben der `docker-compose.yml` lässt sich das ändern:

```sh
OPENTEMIAL_VERSION=1        # bei 1.x bleiben, also nichts, was einen Handgriff verlangt
OPENTEMIAL_VERSION=1.0      # bei 1.0 bleiben, nur Fehlerbehebungen (1.0.1, 1.0.2 …) mitnehmen
OPENTEMIAL_VERSION=1.0.0    # genau diese Version
```

Danach wie oben `docker compose pull && docker compose up -d`.

**Zurück zu einer älteren Version:** die gewünschte Version in die `.env` schreiben und die Sicherung von vor dem
Update zurückspielen:

```sh
docker compose stop
docker compose pull
docker compose run --rm -T opentemial sh -c 'find /daten -mindepth 1 -delete && tar -C /daten -xzf -' \
    < opentemial-sicherung-2026-11-29.tgz
docker compose up -d
```

Ohne Sicherung startet die ältere Version meist trotzdem, meldet im Log aber „stammt von einer neueren
openTemial-Version“, und Neues (etwa Felder, die es damals noch nicht gab) kann fehlen.

## Setup-Werkzeug auf dem Laptop

Das Setup-Werkzeug (`opentemial setup`) wird nur zum Einrichten des Geräts gebraucht. Ein Update ist nur nötig, wenn
der Changelog es sagt oder bevor du das Gerät neu einrichtest:

```sh
uv tool upgrade opentemial
```

Das holt den neuesten Stand von GitHub, das Extra `[setup]` bleibt erhalten.

## Umstieg vom geklonten Repo (bis Version 0.1.0)

Bis 0.1.0 hat die Anleitung das Repo geklont und das Image selbst gebaut. So geht es auf das fertige Image über:

```sh
cd openTemial
git pull                   # holt die neue docker-compose.yml
docker compose pull
docker compose up -d
```

Ab jetzt reicht für Updates `docker compose pull && docker compose up -d`, `git pull` ist nicht mehr nötig. Den Ordner
kannst du behalten. Wer weiter selbst bauen möchte: siehe `docker-compose.bauen.yml`.

Die Daten liegen weiterhin im Volume `opentemial_daten`. Nur wer das Repo in einen Ordner mit **anderem Namen** als
`openTemial` geklont hat, hatte ein Volume (und einen Container) mit anderem Namen. Das zeigt `docker volume ls`.
Dann den alten Container entfernen und die Daten einmalig umziehen (`altername` durch den Ordnernamen in
Kleinbuchstaben ersetzen):

```sh
docker compose -p altername down     # alter Container weg, sein Volume bleibt
docker compose up --no-start         # legt das neue Volume opentemial_daten an
docker run --rm --user 0 -v altername_daten:/von -v opentemial_daten:/nach --entrypoint sh \
    ghcr.io/clysen/opentemial -c 'cp -a /von/. /nach/ && chown -R 1000:1000 /nach'
docker compose up -d
```

## Ohne Docker

Wer openTemial als Python-Paket betreibt (`uv tool install .` im geklonten Repo):

```sh
git pull
uv tool install --force .    # bzw. pipx install --force .
```

Danach den Dienst neu starten. Die Daten liegen in `~/.local/share/opentemial`. Zum Sichern den Ordner kopieren,
solange openTemial nicht läuft.

## Automatische Updates

Werkzeuge wie Watchtower würden openTemial auch mitten in einem Aufguss neu starten und Änderungen mit **Aktion
nötig** übergehen. Besser von Hand aktualisieren, wenn ein neues Release erscheint.
