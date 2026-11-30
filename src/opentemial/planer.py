"""Geplanter Tee: einmalige Brühaufträge zu einer festen Zeit, gespeichert auf dem Server (`geplant.json`).

Die Web-App legt Pläne an, ändert und löscht sie. Zur geplanten Zeit sendet der Server einen normalen Brühauftrag über
`Geraet.bruehen()`, mit denselben Prüfungen wie beim Start von Hand. Ist das Gerät dann nicht bereit, startet nichts:
Der Plan bekommt den Status `nicht_gestartet` mit Grund (kein Nachholen, siehe docs/entscheidungen.md).
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import sqlite3
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Callable

from . import protokoll as p
from .geraet import GeraetNichtBereit, Registry
from .presets import DATEN_VERSION, _atomar_schreiben, _version_pruefen

log = logging.getLogger(__name__)

MAX_OFFEN = 20               # offene Pläne insgesamt
MAX_ERLEDIGT = 10            # erledigte Pläne bleiben für „Erneut einplanen“ stehen
VORLAUF_MIN = 60             # frühestens so viele Sekunden in der Zukunft
VORLAUF_MAX = 7 * 24 * 3600  # spätestens in 7 Tagen
NACHHOLFRIST = 600           # so lange nach der Zeit wird ein Plan noch gesendet (Neustart, hängender Dienst)
KEIN_KONTAKT = 300           # ab so vielen Sekunden ohne Meldung des Geräts warnt das Einplanen
ABSTAND = 1200               # Pläne desselben Geräts mit weniger Abstand lösen eine Warnung aus

OFFEN = ("geplant", "sendet")
EMPFEHLUNG_TEXT = {"entkalken": "Entkalken", "kurzspuelung": "Kurzspülung", "reinigung": "Reinigung",
                   "filter": "Filterwechsel"}
PARAMETER_FELDER = ("temperatur", "menge", "ziehzeit", "aufguesse", "ziehzeit_plus", "aufwecken", "name",
                    "beschreibung", "farbe")


class PlanNichtOffen(RuntimeError):
    """Der Plan wurde schon ausgeführt (oder wird gerade gesendet) und lässt sich nicht mehr ändern."""


@dataclass
class GeplanterTee:
    id: str
    serie: str
    zeit: int                       # Unix-Sekunden; die Web-App rechnet die Ortszeit um
    parameter: dict[str, Any]       # Werte wie im Brühauftrag, ohne uniqueId (entsteht erst beim Senden)
    preset: str | None = None       # nur zur Anzeige und für „Erneut einplanen“
    status: str = "geplant"         # geplant | sendet | gestartet | nicht_gestartet
    gruende: list[str] = field(default_factory=list)
    angelegt: float = 0.0
    ausgefuehrt: float | None = None
    reihe: str | None = None        # uniqueId des gesendeten Auftrags: verbindet den Plan mit Teerunde und Verlauf

    @property
    def offen(self) -> bool:
        return self.status in OFFEN

    def als_json(self) -> dict[str, Any]:
        return asdict(self)


def _parameter(b: p.Bruehparameter) -> dict[str, Any]:
    return {f: getattr(b, f) for f in PARAMETER_FELDER}


def _dauer(sekunden: float) -> str:
    minuten = int(sekunden // 60)
    if minuten < 120:
        return f"{minuten} min"
    stunden = minuten // 60
    return f"{stunden} h" if stunden < 48 else f"{stunden // 24} Tagen"


class Planer:
    def __init__(self, datei: Path | None, registry: Registry, uhr: Callable[[], float] = time.time):
        self.datei = datei
        self.registry = registry
        self.uhr = uhr
        self.plaene: dict[str, GeplanterTee] = {}
        self._laden()

    # --- Speicher -----------------------------------------------------------------------------------

    def _laden(self) -> None:
        if not self.datei or not self.datei.exists():
            return
        try:
            daten = json.loads(self.datei.read_text(encoding="utf-8"))
            _version_pruefen(self.datei, daten)
            eintraege = daten.get("plaene", [])
        except (ValueError, AttributeError) as e:
            log.warning("Pläne in %s nicht lesbar: %s", self.datei, e)
            return
        geaendert = False
        bekannt = {f.name for f in fields(GeplanterTee)}
        for d in eintraege:
            try:
                # Felder einer neueren Version überspringen, statt den ganzen Plan zu verwerfen
                plan = GeplanterTee(**{k: v for k, v in d.items() if k in bekannt})
                p.Bruehparameter.aus_json(plan.parameter)
                if not isinstance(plan.zeit, int) or plan.status not in OFFEN + ("gestartet", "nicht_gestartet"):
                    raise ValueError("Zeit oder Status ungültig")
            except (TypeError, ValueError, p.UngueltigeParameter) as e:
                log.warning("Plan in %s übersprungen: %s", self.datei, e)
                continue
            if plan.status == "sendet":
                # Der Dienst wurde beendet, während der Befehl auf das Gerät wartete: Die Warteschlange ist weg.
                plan.status, plan.gruende = "nicht_gestartet", ["Server wurde beim Senden neu gestartet"]
                geaendert = True
            self.plaene[plan.id] = plan
        if geaendert:
            self._schreiben()

    def _schreiben(self) -> None:
        if self.datei:
            # Rechte 600 (mkstemp): Die Pläne enthalten die Seriennummer des Geräts.
            _atomar_schreiben(self.datei, {"version": DATEN_VERSION,
                                           "plaene": [pl.als_json() for pl in self.plaene.values()]})

    def _geaendert(self) -> None:
        try:
            self._schreiben()
        except OSError as e:
            log.warning("Pläne nicht gespeichert: %s", e)
        self.registry.verteilen({"art": "geplant", "geplant": self.liste_json()})

    def _aufraeumen(self) -> None:
        erledigt = sorted((pl for pl in self.plaene.values() if not pl.offen),
                          key=lambda pl: (pl.ausgefuehrt or pl.zeit), reverse=True)
        for pl in erledigt[MAX_ERLEDIGT:]:
            del self.plaene[pl.id]

    # --- Anlegen, ändern, löschen -------------------------------------------------------------------

    def liste(self) -> list[GeplanterTee]:
        """Offene zuerst (die nächste oben), danach erledigte (die jüngste oben)."""
        offen = sorted((pl for pl in self.plaene.values() if pl.offen), key=lambda pl: pl.zeit)
        erledigt = sorted((pl for pl in self.plaene.values() if not pl.offen), key=lambda pl: pl.zeit, reverse=True)
        return offen + erledigt

    def liste_json(self) -> list[dict[str, Any]]:
        """Mit `ergebnis` für gestartete Pläne: fertige Aufgüsse laut Verlauf und ob abgebrochen wurde (None, solange
        noch kein Aufguss fertig ist)."""
        plaene = self.liste()
        try:
            ergebnisse = self.registry.verlauf.reihen([pl.reihe for pl in plaene if pl.reihe])
        except sqlite3.Error as e:
            log.warning("Ergebnis der Pläne nicht gelesen: %s", e)
            ergebnisse = {}
        return [pl.als_json() | {"ergebnis": ergebnisse.get(pl.reihe) if pl.reihe else None} for pl in plaene]

    def _pruefen(self, daten: Any) -> tuple[str, int, dict[str, Any], str | None]:
        if not isinstance(daten, dict):
            raise p.UngueltigeParameter({"anfrage": "erwartet ein JSON-Objekt"})
        fehler: dict[str, str] = {}
        serie = daten.get("serie")
        if not isinstance(serie, str) or serie not in self.registry.geraete:
            fehler["serie"] = "unbekanntes Gerät"
        zeit = daten.get("zeit")
        jetzt = self.uhr()
        if isinstance(zeit, bool) or not isinstance(zeit, int):
            fehler["zeit"] = "Unix-Zeit in Sekunden erwartet"
        elif zeit < jetzt + VORLAUF_MIN:
            fehler["zeit"] = "muss mindestens eine Minute in der Zukunft liegen"
        elif zeit > jetzt + VORLAUF_MAX:
            fehler["zeit"] = "höchstens 7 Tage im Voraus"
        preset = daten.get("preset")
        if preset is not None and (not isinstance(preset, str) or len(preset) > 64):
            fehler["preset"] = "unbekannt"
        werte = {k: v for k, v in daten.items() if k not in ("serie", "zeit", "preset")}
        try:
            b = p.Bruehparameter.aus_json(werte)
        except p.UngueltigeParameter as e:
            fehler.update(e.fehler)
        if fehler:
            raise p.UngueltigeParameter(fehler)
        return serie, zeit, _parameter(b), preset

    def anlegen(self, daten: Any) -> GeplanterTee:
        serie, zeit, parameter, preset = self._pruefen(daten)
        if sum(pl.offen for pl in self.plaene.values()) >= MAX_OFFEN:
            raise p.UngueltigeParameter({"anfrage": f"höchstens {MAX_OFFEN} geplante Tees"})
        plan = GeplanterTee(id=secrets.token_hex(6), serie=serie, zeit=zeit, parameter=parameter, preset=preset,
                            angelegt=self.uhr())
        self.plaene[plan.id] = plan
        log.info("%s: Tee „%s“ geplant für %s", p.serie_maskiert(serie), parameter["name"],
                 time.strftime("%d.%m. %H:%M", time.localtime(zeit)))
        self._geaendert()
        return plan

    def aendern(self, id: str, daten: Any) -> GeplanterTee | None:
        plan = self.plaene.get(id)
        if plan is None:
            return None
        if plan.status != "geplant":
            raise PlanNichtOffen(id)
        plan.serie, plan.zeit, plan.parameter, plan.preset = self._pruefen(daten)
        self._geaendert()
        return plan

    def loeschen(self, id: str) -> bool:
        plan = self.plaene.get(id)
        if plan is None:
            return False
        if plan.status == "sendet":
            raise PlanNichtOffen(id)     # der Befehl wartet schon auf das Gerät
        del self.plaene[id]
        self._geaendert()
        return True

    def warnungen(self, plan: GeplanterTee) -> list[str]:
        """Was jetzt schon gegen einen Start spricht. Blockiert nichts: Abends ist z. B. der Deckel beim Befüllen offen."""
        g = self.registry.geraete.get(plan.serie)
        if g is None:
            return []
        warnungen = list(g.geraete_hindernisse())
        warnungen += [f"{EMPFEHLUNG_TEXT.get(e['art'], e['art'])} erforderlich"
                      for e in g.empfehlungen() if e["stufe"] == 2]
        jetzt = self.uhr()
        if not g.verbunden and g.letzter_kontakt is not None and jetzt - g.letzter_kontakt > KEIN_KONTAKT:
            warnungen.append(f"Gerät hat sich seit {_dauer(jetzt - g.letzter_kontakt)} nicht gemeldet")
        for anderer in self.plaene.values():
            if anderer.id != plan.id and anderer.offen and anderer.serie == plan.serie \
                    and abs(anderer.zeit - plan.zeit) < ABSTAND:
                uhrzeit = time.strftime("%H:%M", time.localtime(anderer.zeit))
                warnungen.append(f"Um {uhrzeit} ist schon „{anderer.parameter['name']}“ geplant")
        return warnungen

    # --- Ausführen ----------------------------------------------------------------------------------

    async def faellige_ausfuehren(self, jetzt: float | None = None) -> None:
        jetzt = self.uhr() if jetzt is None else jetzt
        faellig = sorted((pl for pl in self.plaene.values() if pl.status == "geplant" and pl.zeit <= jetzt),
                         key=lambda pl: pl.zeit)
        for plan in faellig:
            if jetzt - plan.zeit > NACHHOLFRIST:
                self._beenden(plan, ["Server war zur geplanten Zeit nicht erreichbar"], jetzt)
            else:
                await self._ausfuehren(plan, jetzt)

    async def _ausfuehren(self, plan: GeplanterTee, jetzt: float) -> None:
        g = self.registry.geraete.get(plan.serie)
        if g is None:
            return self._beenden(plan, ["Gerät unbekannt"], jetzt)
        try:
            auftrag = p.Bruehparameter.aus_json(plan.parameter)
        except p.UngueltigeParameter as e:
            return self._beenden(plan, [f"Ungültige Werte ({', '.join(e.fehler)})"], jetzt)
        plan.status, plan.ausgefuehrt, plan.reihe = "sendet", jetzt, str(auftrag.eindeutige_id)
        self._geaendert()
        try:
            erledigt = await g.bruehen(auftrag)
        except GeraetNichtBereit as e:
            log.info("%s: geplanter Tee „%s“ nicht gestartet: %s", p.serie_maskiert(plan.serie),
                     plan.parameter["name"], e)
            return self._beenden(plan, e.gruende, jetzt)
        except p.UngueltigeParameter as e:
            return self._beenden(plan, [f"Ungültige Werte ({', '.join(e.fehler)})"], jetzt)
        erledigt.add_done_callback(lambda f: self._gesendet(plan, f))

    def _gesendet(self, plan: GeplanterTee, f: asyncio.Future[None]) -> None:
        if self.plaene.get(plan.id) is not plan:
            return
        if f.cancelled() or f.exception() is not None:
            self._beenden(plan, ["Gerät hat sich nicht rechtzeitig gemeldet"], plan.ausgefuehrt or self.uhr())
        else:
            log.info("%s: geplanter Tee „%s“ gestartet", p.serie_maskiert(plan.serie), plan.parameter["name"])
            self._beenden(plan, [], plan.ausgefuehrt or self.uhr(), "gestartet")

    def _beenden(self, plan: GeplanterTee, gruende: list[str], jetzt: float, status: str = "nicht_gestartet") -> None:
        plan.status, plan.gruende, plan.ausgefuehrt = status, gruende, jetzt
        self._aufraeumen()
        self._geaendert()

    async def laufen(self, intervall: float = 5.0) -> None:
        """Hintergrund-Task: sendet fällige Pläne."""
        while True:
            try:
                await self.faellige_ausfuehren()
            except Exception:       # ein Fehler darf den Planer nicht beenden
                log.exception("Planer")
            await asyncio.sleep(intervall)
