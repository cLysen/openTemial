# Release erstellen

Für Maintainer. Nutzer bekommen ein Release über `docker compose pull` (siehe [aktualisieren.md](aktualisieren.md)),
das Image baut `.github/workflows/image.yml` aus dem Tag.

## Version wählen

Semver:

- **x.y.z → x.y.(z+1)**: nur Fehlerbehebungen. Wer `OPENTEMIAL_VERSION=x.y` gepinnt hat, bekommt sie automatisch.
- **x.y → x.(y+1)**: neue Funktionen, aber nichts mit **Aktion nötig**. Kommt bei `OPENTEMIAL_VERSION=x` mit.
- **x → x+1**: etwas mit **Aktion nötig** (neue Pflicht-Einstellung, Setup-Werkzeug,
  Neueinrichtung, geänderte Ports oder Pfade).

Datenformate ändern: Ältere Daten müssen weiter lesbar sein und werden beim Start umgestellt. Für den Verlauf
`SCHEMA_VERSION` in `verlauf.py` erhöhen und die Umstellung in `_umstellen` ergänzen, für `presets.json` und
`geplant.json` `DATEN_VERSION` in `presets.py`. Jede Umstellung bekommt einen Test mit einer Datei im alten Format.

## Ablauf

1. `main` ist grün (Tests-Workflow).
2. Version in `pyproject.toml` setzen, dann `uv lock` (schreibt die Version in `uv.lock`).
3. In `CHANGELOG.md` einen Abschnitt `## <version> – <datum>` mit **Neu**, **Geändert**, **Behoben** und, falls nötig,
   **Aktion nötig** anlegen. Für Nutzer schreiben, nicht für Entwickler.
4. Commit, zum Beispiel „Release 1.1.0“, und pushen.
5. Tag setzen und pushen:

   ```sh
   git tag -a v1.1.0 -m "openTemial 1.1.0"
   git push origin v1.1.0
   ```

6. Der Workflow „Image“ läuft: Tests, Abgleich Tag ↔ `pyproject.toml`, Image für amd64 und arm64. Danach gibt es
   `ghcr.io/clysen/opentemial:1.1.0`, `:1.1`, `:1` und `:latest`.
7. Release auf GitHub anlegen (Releases → „Draft a new release“, Tag wählen) und den Abschnitt aus `CHANGELOG.md`
   als Text einfügen.
8. Prüfen in einem leeren Ordner:

   ```sh
   curl -fsSLO https://raw.githubusercontent.com/cLysen/openTemial/main/docker-compose.yml
   docker compose pull && docker compose up -d
   curl -s localhost:8080/api/info
   ```

## Einmalig beim ersten Image

Ein neues Paket auf GHCR ist zunächst privat. Nach dem ersten Lauf auf GitHub unter **Packages → opentemial →
Package settings** die Sichtbarkeit auf **Public** stellen und prüfen, dass das Paket mit dem Repo verknüpft ist (das
Label `org.opencontainers.image.source` erledigt das normalerweise).

## Wenn etwas schiefgeht

- **Tag passt nicht zur Version:** Tag löschen (`git push --delete origin v1.1.0 && git tag -d v1.1.0`), Version
  korrigieren, neu taggen.
- **Fehlerhaftes Image veröffentlicht:** nicht dasselbe Tag neu bauen, sondern eine neue Fehlerbehebungs-Version
  (z. B. 1.1.1) veröffentlichen. So bekommen alle mit `docker compose pull` sicher den neuen Stand.
