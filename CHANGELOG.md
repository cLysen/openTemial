# Changelog

Alle Änderungen, die Nutzer betreffen. Neue Versionen oben. Versionen nach [Semver](https://semver.org/lang/de/):
Eine neue erste Stelle (1.x → 2.0) kann einen Handgriff verlangen, neue zweite und dritte Stellen nicht.

Einträge mit **Aktion nötig** verlangen beim Update etwas von dir (z. B. eine Zeile in der `.env`, das Setup-Werkzeug
aktualisieren oder das Gerät neu einrichten). Alles andere läuft mit `docker compose pull && docker compose up -d` von
selbst. Ablauf: [docs/aktualisieren.md](docs/aktualisieren.md).

## 1.2.0 – 2026-12-21

### Neu

- **Nächster Aufguss auch später:** Beendet das Gerät eine Reihe von Aufgüssen vor dem letzten (etwa wenn „Erneut
  aufgießen?“ nach einer Weile verschwindet), bietet die Übersicht den nächsten Aufguss weiter an, mit Namen und Stand
  („Aufguss 1 von 2 fertig“). Er startet mit den Werten des nächsten Aufgusses, ohne Aufwecken. Das Angebot bleibt,
  bis ein anderer Tee fertig ist oder du „Fertig“ tippst. „Fertig“ ändert dann am Gerät nichts.

## 1.1.2 – 2026-12-21

### Behoben

- Bei Tees mit mehreren Aufgüssen meldet das Gerät einen fertigen Aufguss manchmal zweimal. openTemial zählte dann
  doppelt: Nach dem ersten von zwei Aufgüssen stand die Runde schon auf „2 von 2“, „Nächster Aufguss“ fehlte, und
  openTemial konnte die Reihe am Gerät mit „Fertig“ beenden. Auch im Verlauf und in der Statistik stand der Aufguss
  doppelt. Jetzt zählt jeder Aufguss einmal. Doppelte Einträge aus der Zeit davor kannst du im Verlauf löschen.

## 1.1.1 – 2026-11-30

### Behoben

- Ein geplanter Tee zeigte nach dem Start dauerhaft „Gestartet“, auch wenn er längst fertig war. Jetzt steht dort
  „Läuft“, solange der Tee am Gerät läuft, danach „Fertig“ bzw. „Abgebrochen“. Gilt für Tees, die ab dieser Version
  eingeplant und gestartet werden.

## 1.1.0 – 2026-11-30

### Neu

- **Eigene Farbe für Presets:** Neben den festen Farben öffnet ein bunter Knopf den Farbwähler.
- **Später starten** zeigt die aktuelle Uhrzeit mit Zeitzone, damit du prüfen kannst, ob die Startzeit stimmt. Ist
  Aufwecken an, erinnert ein Hinweis daran, vorher den Abwassertank zu leeren: Aufwecken spült Wasser hinein, und ist
  er fast voll, hält das Gerät an.

### Geändert

- Ein neues Preset beginnt mit 5:00 min, 100 °C, 500 ml, einem Aufguss und ohne Aufwecken.
- Der Hinweis beim Namen nennt etwa 12 sichtbare Zeichen am Gerät statt 10.
- Am Desktop schließen die Schnellstart-Kacheln bündig mit „Geplant“ ab.

### Behoben

- Nach dem Einschalten (z. B. nach einem Stromausfall) zeigte die Web-App während der verlangten Kurzspülung oder
  Reinigung „Bricht ab“. Jetzt steht dort „Wartung nach Neustart“, und die Wartung erscheint im Verlauf.
- Die gewählte Farbe eines Presets war nach dem Antippen nicht markiert.

## 1.0.0 – 2026-11-29

### Neu

- **Fertige Images** für amd64 und arm64 unter `ghcr.io/clysen/opentemial`. Zum Betrieb reicht die
  `docker-compose.yml`, Klonen und Bauen sind nicht mehr nötig. Update mit `docker compose pull && docker compose up -d`,
  eine Version lässt sich mit `OPENTEMIAL_VERSION` in der `.env` festhalten.
- **Später starten:** einen Tee für eine feste Zeit einplanen. Der Server startet ihn, warnt schon beim Einplanen (z. B.
  zu wenig Wasser) und zeigt, falls er nicht starten konnte, den Grund.
- Die Web-App zeigt die **Version** (Einstellungen → Über openTemial) und nach einem Update **„openTemial wurde
  aktualisiert – Neu laden“**. Die Version steht auch im Log und unter `/api/info`.

### Geändert

- Meldet sich das Gerät länger nicht, zeigt die Übersicht „Nicht erreichbar“ mit der letzten Meldung statt „bereit“.
- Nach einem Update reicht einmal Neuladen, die Web-App holt ihre Dateien zuerst vom Server.

### Aktion nötig

- **Nur wer bisher das Repo geklont hat:** einmal `git pull`, danach `docker compose pull && docker compose up -d`.
  Wer das Repo in einen Ordner mit anderem Namen als `openTemial` geklont hat, muss die Daten einmalig umziehen, siehe
  [Umstieg vom geklonten Repo](docs/aktualisieren.md#umstieg-vom-geklonten-repo-bis-version-010).
- Das Setup-Werkzeug muss nicht aktualisiert, das Gerät nicht neu eingerichtet werden.

## 0.1.0 – 2026-11-29

Erste Veröffentlichung: lokale Cloud für den Temial, Web-App (PWA) mit Fernbrühen, mehreren Aufgüssen, Pause,
Abbruch, Presets, Verlauf und Wartungsanzeige, dazu `opentemial setup` zum Umstellen des Geräts.
