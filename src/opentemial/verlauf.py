"""Verlauf: jeder abgeschlossene Aufguss (`brewingComplete`) als Zeile in SQLite, dazu einfache Statistiken.

Auch Tees, die am Gerät oder per Vorwerk-Code gestartet wurden, landen hier. Die Datenbank liegt im Datenordner
(`verlauf.sqlite3`) und enthält die Seriennummer, sie gehört also nicht ins Repo.
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
"""Stand des Schemas (`PRAGMA user_version`). Bei einer Änderung erhöhen und in `_umstellen` nachziehen."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS aufguesse (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit        REAL    NOT NULL,          -- Unix-Zeit der Abschlussmeldung
    serie       TEXT    NOT NULL,
    quelle      TEXT    NOT NULL,          -- app (openTemial), qr (Vorwerk-Code), geraet (am Gerät eingestellt)
    name        TEXT,                      -- Name aus dem Auftrag bzw. der Vorwerk-Sorte, sonst leer
    farbe       TEXT,
    tee_id      INTEGER,
    temperatur  INTEGER,
    menge       INTEGER,
    ziehzeit    INTEGER,
    aufwecken   INTEGER NOT NULL DEFAULT 0,
    aufguss     INTEGER NOT NULL DEFAULT 1, -- Nummer in der Reihe
    aufguesse   INTEGER NOT NULL DEFAULT 1, -- Länge der Reihe
    abgebrochen INTEGER NOT NULL DEFAULT 0,
    reihe       TEXT                       -- uniqueId, verbindet die Aufgüsse einer Reihe
);
CREATE INDEX IF NOT EXISTS aufguesse_zeit ON aufguesse (zeit);
CREATE TABLE IF NOT EXISTS wartungen (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    serie   TEXT NOT NULL,
    art     TEXT NOT NULL,                 -- kurzspuelung, reinigung, entkalken, restentleerung, neustart
    beginn  REAL NOT NULL,
    ende    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS wartungen_ende ON wartungen (ende);
"""

STATISTIK_TAGE = 14
STATISTIK_SORTEN = 6


@dataclass
class Eintrag:
    serie: str
    quelle: str
    name: str | None
    farbe: str | None
    tee_id: int | None
    temperatur: int | None
    menge: int | None
    ziehzeit: int | None
    aufwecken: bool = False
    aufguss: int = 1
    aufguesse: int = 1
    abgebrochen: bool = False
    reihe: str | None = None
    zeit: float = 0.0
    id: int | None = None

    def als_json(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("serie")          # bleibt in der Datenbank, die Web-App braucht sie nicht
        return d


_SPALTEN = [f.name for f in fields(Eintrag) if f.name != "id"]


class Verlauf:
    def __init__(self, datei: Path | None = None) -> None:
        """Ohne `datei` liegt alles nur im Speicher (Tests)."""
        if datei:
            datei.parent.mkdir(parents=True, exist_ok=True)
            neu = not datei.exists()
            self.db = sqlite3.connect(datei)
            if neu:
                datei.chmod(0o600)
        else:
            self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._umstellen(datei)
        self.db.commit()

    def _umstellen(self, datei: Path | None) -> None:
        """Bringt eine Datenbank älterer Versionen auf `SCHEMA_VERSION`. Eine neuere bleibt unangetastet."""
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            log.warning("%s stammt von einer neueren openTemial-Version (Schema %d, bekannt bis %d). "
                        "Besser die Sicherung von vor dem Update zurückspielen.", datei, version, SCHEMA_VERSION)
            return
        # 0 heißt neue Datenbank (seit 0.1.0 trägt jede eine Version): SCHEMA hat schon den neuesten Stand angelegt.
        # Künftige Umstellungen hier anfügen: if 0 < version < 2: ALTER TABLE …
        if version < SCHEMA_VERSION:
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def schliessen(self) -> None:
        self.db.close()

    def eintragen(self, e: Eintrag) -> Eintrag:
        if not e.zeit:
            e.zeit = time.time()
        werte = asdict(e)
        cur = self.db.execute(
            f"INSERT INTO aufguesse ({', '.join(_SPALTEN)}) VALUES ({', '.join('?' * len(_SPALTEN))})",
            [werte[s] for s in _SPALTEN])
        self.db.commit()
        e.id = cur.lastrowid
        return e

    @staticmethod
    def _eintrag(zeile: sqlite3.Row) -> Eintrag:
        d = dict(zeile)
        for s in ("aufwecken", "abgebrochen"):
            d[s] = bool(d[s])
        return Eintrag(**d)

    def liste(self, vor: int | None = None, anzahl: int = 50) -> list[Eintrag]:
        """Neueste zuerst; `vor` ist die kleinste bisher gezeigte ID (zum Nachladen)."""
        sql, args = "SELECT * FROM aufguesse", []
        if vor is not None:
            sql, args = sql + " WHERE id < ?", [vor]
        zeilen = self.db.execute(sql + " ORDER BY id DESC LIMIT ?", [*args, anzahl]).fetchall()
        return [self._eintrag(z) for z in zeilen]

    def loeschen(self, id: int) -> bool:
        cur = self.db.execute("DELETE FROM aufguesse WHERE id = ?", [id])
        self.db.commit()
        return cur.rowcount > 0

    def reihen(self, reihen: list[str]) -> dict[str, dict[str, Any]]:
        """Fertige Aufgüsse je Reihe (uniqueId) und ob einer abgebrochen wurde, z. B. für einen geplanten Tee."""
        if not reihen:
            return {}
        platz = ", ".join("?" * len(reihen))
        return {z["reihe"]: {"aufguesse": z["anzahl"], "abgebrochen": bool(z["abgebrochen"])} for z in self.db.execute(
            f"SELECT reihe, COUNT(*) AS anzahl, MAX(abgebrochen) AS abgebrochen FROM aufguesse "
            f"WHERE reihe IN ({platz}) GROUP BY reihe", reihen)}

    def wartung_eintragen(self, serie: str, art: str, beginn: float, ende: float) -> None:
        self.db.execute("INSERT INTO wartungen (serie, art, beginn, ende) VALUES (?, ?, ?, ?)", [serie, art, beginn, ende])
        self.db.commit()

    def wartungen(self, anzahl: int = 20) -> dict[str, Any]:
        """Letzte Wartung je Art (Ende) und die jüngsten Einträge."""
        letzte = {z["art"]: z["ende"] for z in self.db.execute(
            "SELECT art, MAX(ende) AS ende FROM wartungen GROUP BY art")}
        eintraege = [{"id": z["id"], "art": z["art"], "beginn": z["beginn"], "ende": z["ende"]} for z in self.db.execute(
            "SELECT id, art, beginn, ende FROM wartungen ORDER BY ende DESC LIMIT ?", [anzahl])]
        return {"letzte": letzte, "eintraege": eintraege}

    def statistik(self, jetzt: float | None = None) -> dict[str, Any]:
        """Zählt nur fertige Aufgüsse (ohne abgebrochene). Tage nach der Ortszeit des Servers."""
        jetzt = jetzt or time.time()
        heute = dt.datetime.fromtimestamp(jetzt).date()
        tage = [heute - dt.timedelta(days=i) for i in range(STATISTIK_TAGE - 1, -1, -1)]
        ab = dt.datetime.combine(tage[0], dt.time()).timestamp()

        summe = self.db.execute(
            "SELECT COUNT(*) AS anzahl, COALESCE(SUM(menge), 0) AS ml, MIN(zeit) AS seit FROM aufguesse"
            " WHERE abgebrochen = 0").fetchone()
        je_tag = {t: {"anzahl": 0, "ml": 0} for t in tage}
        for z in self.db.execute("SELECT zeit, menge FROM aufguesse WHERE abgebrochen = 0 AND zeit >= ?", [ab]):
            t = dt.datetime.fromtimestamp(z["zeit"]).date()
            if t in je_tag:
                je_tag[t]["anzahl"] += 1
                je_tag[t]["ml"] += z["menge"] or 0
        sorten = self.db.execute(
            "SELECT name, COUNT(*) AS anzahl,"
            " (SELECT farbe FROM aufguesse b WHERE b.name IS a.name ORDER BY id DESC LIMIT 1) AS farbe"
            " FROM aufguesse a WHERE abgebrochen = 0 GROUP BY name ORDER BY anzahl DESC, MAX(id) DESC LIMIT ?",
            [STATISTIK_SORTEN]).fetchall()
        woche = sum(je_tag[t]["anzahl"] for t in tage[-7:])
        return {
            "gesamt": {"anzahl": summe["anzahl"], "ml": summe["ml"], "seit": summe["seit"]},
            "heute": je_tag[heute],
            "woche": woche,
            "tage": [{"datum": t.isoformat(), **je_tag[t]} for t in tage],
            "sorten": [dict(s) for s in sorten],
        }
