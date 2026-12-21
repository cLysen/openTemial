"""Nachrichten zwischen Gerät und Server: Umschlag, Einlesen, benannte Werte und Grenzen.

Grundlage ist das beobachtete Verhalten (docs/protokoll.md) und die Auswertung der Original-App
(docs/referenz/temial-app.md). Kein Freemial-Code.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

# Gerät → Server
OP_BIND = "bind"
OP_GERAETESTATUS = "deviceStatus"
OP_BRUEHSTATUS = "brewStatus"
OP_BRUEHEN_FERTIG = "brewingComplete"
OP_UPDATE_PRUEFEN = "checkUpdate"
OP_NACHRICHTEN_ZAEHLEN = "messageCountRequest"

# Server → Gerät
OP_BINDUNGSSTATUS = "bindingStatus"
OP_BRUEHEN = "brewTea"
OP_FERNSTEUERUNG = "remoteTea"

# `phase` aus brewStatus (Namen aus der Original-App)
PHASEN = {
    0: "bereit",          # NO_BREWING
    1: "vorspuelen",      # PREWASH
    2: "aufheizen",       # HEATING
    3: "ziehen",          # STEEPING
    4: "servierbereit",   # DISPENSE: wartet auf Servieren am Gerät
    5: "pausiert",        # PAUSED
    6: "abbruch",         # CANCELATION
    7: "fehler",          # ERROR
    8: "fertig",          # COMPLETED
}
PHASE_ZIEHEN = 3
PHASE_PAUSIERT = 5
PHASE_ABBRUCH = 6
PHASE_FERTIG = 8
PHASEN_AKTIV = {1, 2, 3, 4, 5, 6}
# Mit diesen Phasen beginnt ein Vorgang. Nach `brewingComplete` meldet das Gerät nur noch 4, 6 oder 8, bis ein neuer
# Vorgang startet (alle Abschlussmeldungen in den Mitschnitten vom 2026-11-25 und 2026-11-28).
PHASEN_VORGANG_BEGINNT = {0, 1, 2, 3}
# Pause und Abbruch aus der Ferne: erprobt in phase 0 und 2 (docs/protokoll.md). In phase 4 ist der Tee fertig
# und wartet aufs Servieren am Gerät, in phase 6 läuft der Abbruch schon.
PHASEN_UNTERBRECHBAR = {1, 2, 3}

# `deviceState` aus deviceStatus
GERAETEZUSTAENDE = {
    0: "bereit",          # INACTIVE
    1: "bruehen",         # BREWING
    2: "kurzspuelung",    # CLEANING_SHORT (am Gerät „Kurzspülung“)
    3: "reinigung",       # CLEANING_LONG
    4: "entkalken",       # DESCALING
    5: "restentleerung",  # PUMP_EMPTY (am Gerät „Restentleerung“, Test 2026-11-28)
    # CANCELING laut Original-App. Beobachtet nur nach dem Einschalten bzw. einem Absturz, solange das Gerät die
    # verlangte Kurzspülung oder Reinigung ausführt (2026-11-25, 2026-11-29). Ein Abbruch per Fernsteuerung bleibt
    # bei deviceState 1 mit phase 6 (docs/protokoll.md).
    6: "neustart",
}

# Für Meldungen an Menschen
ZUSTAENDE_TEXT = {1: "brüht", 2: "spült", 3: "reinigt", 4: "entkalkt", 5: "Restentleerung", 6: "Wartung nach Neustart"}

# Wartungen, die das Gerät als deviceState meldet: Menü „Wartung“ am Gerät (2–5) und die Wartung, die es nach dem
# Einschalten verlangt (6). „Ausgusskammer leeren“ bleibt bei 0.
WARTUNGEN = {2: "kurzspuelung", 3: "reinigung", 4: "entkalken", 5: "restentleerung", 6: "neustart"}
# Empfehlungsfelder in deviceStatus: 0 nicht nötig, 1 empfohlen, 2 erforderlich (Original-App)
EMPFEHLUNGEN = {"descaling": "entkalken", "cleaningShort": "kurzspuelung", "cleaningLong": "reinigung",
                "filterChange": "filter"}

# `positionOutlet` aus deviceStatus
AUSLASS = {
    0: "hinten_offen", 1: "hinten_zu", 2: "vorne_zu", 3: "vorne_offen",
    4: "bewegt_sich", 5: "fehler", 6: "gesperrt",
}

# Grenzen für brewTea. Die Firmware prüft nicht selbst: 50 °C hat sie zum Absturz gebracht.
# Bereiche und Stufen wie in der Original-App 3.0.4 (BrewParameterType) und am Display: nur Werte senden, die auch
# die Original-App senden konnte (docs/referenz/temial-app.md).
TEMPERATUR_MIN, TEMPERATUR_MAX, TEMPERATUR_STUFE = 65, 100, 5      # °C
MENGE_MIN, MENGE_MAX, MENGE_STUFE = 200, 500, 50                   # ml
ZIEHZEIT_MIN, ZIEHZEIT_MAX, ZIEHZEIT_STUFE = 30, 900, 10           # s (bis 15 min)
AUFGUESSE_MIN, AUFGUESSE_MAX = 1, 6
ZIEHZEIT_PLUS_MAX, ZIEHZEIT_PLUS_STUFE = 300, 10                   # s mehr je weiterem Aufguss (eigene Wahl)
AUFWECKEN_PREWASH = 10   # preWashTime, den die Original-App beim ersten Aufguss mit Aufwecken sendet
NAME_MAX = 40                                 # Zeichen; im Verlauf am Gerät sind nur ca. 10 sichtbar
FARBE_MUSTER = re.compile(r"^#[0-9a-fA-F]{6}$")
SERIE_MUSTER = re.compile(r"^[A-Za-z0-9]{1,64}$")

# teaId -20: „manueller Tee“ der Original-App, immer genau ein Aufguss. openTemial sendet jeden Aufguss so und zählt
# Reihen selbst; mit Vorwerk-teaId und QR-Code würde das Gerät je Code zählen, ohne dass sich das zurücksetzen lässt
# (docs/protokoll.md, docs/entscheidungen.md).
TEE_ID_MANUELL = -20


class ProtokollFehler(ValueError):
    """Eine Nachricht vom Gerät ist kein gültiges JSON-Objekt im erwarteten Format."""


class UngueltigeParameter(ValueError):
    """Brühparameter liegen außerhalb der Gerätegrenzen. `fehler` nennt die Felder."""

    def __init__(self, fehler: dict[str, str]):
        super().__init__("; ".join(f"{k}: {v}" for k, v in fehler.items()))
        self.fehler = fehler


@dataclass(frozen=True)
class Nachricht:
    """Eine eingelesene Nachricht des Geräts."""

    op: str
    inhalt: dict[str, Any]
    absender: str | None  # Seriennummer aus `senderId`, falls vorhanden


def einlesen(text: str | bytes) -> Nachricht:
    """Liest eine Nachricht des Geräts. Wirft ProtokollFehler, nie etwas anderes."""
    try:
        daten = json.loads(text)
    except (ValueError, UnicodeDecodeError) as e:
        raise ProtokollFehler(f"kein JSON: {e}") from None
    if not isinstance(daten, dict):
        raise ProtokollFehler("kein JSON-Objekt")
    op = daten.get("op")
    if not isinstance(op, str) or not op:
        raise ProtokollFehler("Feld `op` fehlt")
    inhalt = daten.get("content")
    if inhalt is None:
        inhalt = {}
    if not isinstance(inhalt, dict):
        raise ProtokollFehler("Feld `content` ist kein Objekt")
    absender = daten.get("senderId")
    serie = None
    if isinstance(absender, str) and absender.startswith("device://"):
        serie = absender.removeprefix("device://") or None
    return Nachricht(op=op, inhalt=inhalt, absender=serie)


def jetzt_ms() -> int:
    return int(time.time() * 1000)


def umschlag(serie: str, op: str, inhalt: Any, dauerhaft: bool = True) -> dict[str, Any]:
    """Umschlag für Nachrichten an das Gerät, im Feldsatz der Original-Cloud."""
    return {
        "messageId": None, "receiverId": f"device://{serie}", "senderId": "broker://device",
        "clientId": None, "mime": "application/json", "creationDate": jetzt_ms(), "dispatchDate": None,
        "changeDate": None, "timeout": 1800000, "useCaseId": None, "redelivered": 0, "durable": dauerhaft,
        "async": False, "messageStatus": "Pending", "destinationTopic": None, "scheduledDelay": 0,
        "content": inhalt, "softwareVersion": None, "op": op,
    }


def bindungsstatus(serie: str, code: Any) -> dict[str, Any]:
    """Antwort auf `bind`. `code` ist der Pairing-Code und wird nur zurückgegeben, nie geloggt."""
    return umschlag(serie, OP_BINDUNGSSTATUS, {
        "bindingId": 1, "deviceId": serie, "userId": None, "state": "BOUND",
        "changeDate": jetzt_ms(), "code": code, "name": None, "user": None,
    })


@dataclass
class Bruehparameter:
    """Ein Brühauftrag, wie ihn die Web-App schickt. Vor dem Senden immer `pruefen()`."""

    temperatur: int
    menge: int
    ziehzeit: int
    aufguesse: int = 1        # Länge der Reihe; zählt openTemial, ans Gerät geht je Aufguss ein Einzeltee
    aufwecken: bool = False   # Vorspülen, am Gerät „Aufwecken“ (nur beim ersten Aufguss)
    ziehzeit_plus: int = 0    # so viele Sekunden zieht jeder weitere Aufguss länger
    name: str = "openTemial"
    beschreibung: str = ""
    farbe: str = "#8a6a3b"
    eindeutige_id: int = field(default_factory=lambda: jetzt_ms() % 2_000_000_000)

    @classmethod
    def aus_json(cls, daten: Any) -> "Bruehparameter":
        """Baut die Parameter aus einem JSON-Objekt der API und prüft sie."""
        if not isinstance(daten, dict):
            raise UngueltigeParameter({"anfrage": "erwartet ein JSON-Objekt"})
        fehler: dict[str, str] = {}
        werte: dict[str, Any] = {}
        for feld in ("temperatur", "menge", "ziehzeit", "aufguesse", "ziehzeit_plus"):
            if feld not in daten and feld in ("aufguesse", "ziehzeit_plus"):
                continue
            wert = daten.get(feld)
            if isinstance(wert, bool) or not isinstance(wert, int):
                fehler[feld] = "ganze Zahl erwartet"
            else:
                werte[feld] = wert
        if "aufwecken" in daten:
            if not isinstance(daten["aufwecken"], bool):
                fehler["aufwecken"] = "ja/nein erwartet"
            else:
                werte["aufwecken"] = daten["aufwecken"]
        for feld in ("name", "beschreibung", "farbe"):
            if feld in daten:
                if not isinstance(daten[feld], str):
                    fehler[feld] = "Text erwartet"
                else:
                    werte[feld] = daten[feld]
        unbekannt = set(daten) - {"temperatur", "menge", "ziehzeit", "aufguesse", "ziehzeit_plus", "aufwecken",
                                  "name", "beschreibung", "farbe"}
        for feld in sorted(unbekannt):
            fehler[feld] = "unbekanntes Feld"
        if fehler:
            raise UngueltigeParameter(fehler)
        p = cls(**werte)
        p.pruefen()
        return p

    def pruefen(self) -> None:
        fehler: dict[str, str] = {}
        for feld, unten, oben, stufe, einheit in (
                ("temperatur", TEMPERATUR_MIN, TEMPERATUR_MAX, TEMPERATUR_STUFE, "°C"),
                ("menge", MENGE_MIN, MENGE_MAX, MENGE_STUFE, "ml"),
                ("ziehzeit", ZIEHZEIT_MIN, ZIEHZEIT_MAX, ZIEHZEIT_STUFE, "s")):
            wert = getattr(self, feld)
            if not unten <= wert <= oben or (wert - unten) % stufe:
                fehler[feld] = f"{unten}–{oben} {einheit} in Schritten von {stufe} erlaubt"
        if not AUFGUESSE_MIN <= self.aufguesse <= AUFGUESSE_MAX:
            fehler["aufguesse"] = f"{AUFGUESSE_MIN}–{AUFGUESSE_MAX} Aufgüsse erlaubt"
        if not 0 <= self.ziehzeit_plus <= ZIEHZEIT_PLUS_MAX or self.ziehzeit_plus % ZIEHZEIT_PLUS_STUFE:
            fehler["ziehzeit_plus"] = f"0–{ZIEHZEIT_PLUS_MAX} s in Schritten von {ZIEHZEIT_PLUS_STUFE} erlaubt"
        elif "ziehzeit" not in fehler and "aufguesse" not in fehler and \
                self.ziehzeit_fuer(self.aufguesse) > ZIEHZEIT_MAX:
            fehler["ziehzeit_plus"] = f"der letzte Aufguss würde länger als {ZIEHZEIT_MAX // 60} min ziehen"
        name = self.name.strip()
        if not name:
            fehler["name"] = "darf nicht leer sein"
        elif len(name) > NAME_MAX or not name.isprintable():
            fehler["name"] = f"höchstens {NAME_MAX} druckbare Zeichen"
        if len(self.beschreibung) > 200 or not self.beschreibung.isprintable():
            fehler["beschreibung"] = "höchstens 200 druckbare Zeichen"
        if not FARBE_MUSTER.match(self.farbe):
            fehler["farbe"] = "Format #rrggbb"
        if fehler:
            raise UngueltigeParameter(fehler)

    def ziehzeit_fuer(self, aufguss: int) -> int:
        """Ziehzeit des n-ten Aufgusses (ab 1)."""
        return self.ziehzeit + (aufguss - 1) * self.ziehzeit_plus

    def inhalt(self) -> dict[str, Any]:
        """`content` für brewTea: ein Aufguss als „manueller Tee“ wie in der Original-App, sofortiger Start.
        Aufwecken sendet `preWashTime` 10; für weitere Aufgüsse einer Reihe `aufwecken` auf False setzen."""
        self.pruefen()
        return {
            "duration": self.ziehzeit, "temperature": self.temperatur, "volume": self.menge,
            "preWashTime": AUFWECKEN_PREWASH if self.aufwecken else 0, "name": self.name.strip(),
            "changeDate": jetzt_ms(), "color": self.farbe, "description": self.beschreibung,
            "increment": 0, "increments": 1, "presetId": 0, "qrCode": None, "startInSeconds": 0,
            "teaId": TEE_ID_MANUELL, "timerId": 0, "uniqueId": self.eindeutige_id, "userId": 0,
        }


def fernsteuerung(aktion: str) -> dict[str, Any]:
    """`content` für remoteTea. Bekannte Aktionen: pause, resume, cancel (cancel nur nach pause),
    done (Mehrfachaufguss beenden)."""
    if aktion not in {"pause", "resume", "cancel", "done"}:
        raise ValueError(f"unbekannte Aktion: {aktion}")
    return {"action": aktion, "userId": 0}


def serie_maskiert(serie: str) -> str:
    """Seriennummer für Logs: nur die letzten vier Zeichen."""
    return "…" + serie[-4:] if len(serie) > 4 else "…"
