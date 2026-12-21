"""Zustand der Geräte, Warteschlange für Befehle im Standby und die Abläufe Brühen und Abbrechen."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import protokoll as p
from .presets import VORWERK_SORTEN
from .verlauf import Eintrag, Verlauf

log = logging.getLogger(__name__)

# Vorwerk-Sorten nach teaId, für den Verlauf von Tees, die per Code gestartet wurden
SORTEN_NACH_TEE_ID = {s[1]: (s[0], s[6]) for s in VORWERK_SORTEN}

Senden = Callable[[dict[str, Any]], Awaitable[None]]

# Im Standby meldet sich das Gerät etwa alle 41 s für ca. 15 s. Ein Befehl wartet so lange auf die nächste
# Verbindung, danach verfällt er (ein Tee, der Minuten später startet, wäre eine Überraschung).
WARTEZEIT_STANDBY = 120.0
# So lange wartet der Abbruch nach `pause` auf phase 5, bevor er aufgibt.
WARTEZEIT_PAUSE = 30.0
# Nach einem brewTea gilt ein deviceState 0 so lange als Übergang zum nächsten Aufguss und nicht als Ende der Runde.
START_FRIST = 30.0


class GeraetNichtBereit(RuntimeError):
    """Das Gerät kann gerade nicht brühen. `gruende` nennt die Ursachen für die Anzeige."""

    def __init__(self, gruende: list[str]):
        super().__init__("; ".join(gruende))
        self.gruende = gruende


@dataclass
class Auftrag:
    nachricht: dict[str, Any]
    angelegt: float
    erledigt: asyncio.Future[None]

    def abgelaufen(self, jetzt: float) -> bool:
        return jetzt - self.angelegt > WARTEZEIT_STANDBY


@dataclass
class Teerunde:
    """Eine Reihe von Aufgüssen desselben Tees. openTemial zählt sie selbst: Jeder Aufguss ist ein Einzeltee mit
    derselben `uniqueId`, gezählt wird jede Abschlussmeldung mit dieser `uniqueId` (auch „Erneut aufgießen“ am Gerät).

    Beendet das Gerät die Reihe vor dem letzten Aufguss („Beenden“ oder Zeitablauf bei „Erneut aufgießen?“), bleibt
    sie `fortsetzbar`: Der nächste Aufguss lässt sich weiter starten, bis ein anderer Tee läuft oder „Fertig“ kommt.
    """

    auftrag: p.Bruehparameter
    fertig: int = 0              # abgeschlossene Aufgüsse
    abbruch: bool = False        # im laufenden Aufguss wurde abgebrochen
    beendet: bool = False        # letzter Aufguss fertig, „Fertig“ gesendet, abgebrochen oder am Gerät beendet
    fortsetzbar: bool = False    # am Gerät vor dem letzten Aufguss beendet, weitere Aufgüsse bleiben möglich

    @property
    def gesamt(self) -> int:
        return self.auftrag.aufguesse

    def als_json(self) -> dict[str, Any]:
        return {"name": self.auftrag.name, "fertig": self.fertig, "gesamt": self.gesamt, "beendet": self.beendet,
                "reihe": str(self.auftrag.eindeutige_id)}

    def sichern(self) -> dict[str, Any]:
        return {"auftrag": dataclasses.asdict(self.auftrag), "fertig": self.fertig, "abbruch": self.abbruch,
                "beendet": self.beendet, "fortsetzbar": self.fortsetzbar}

    @classmethod
    def laden(cls, d: dict[str, Any]) -> "Teerunde":
        auftrag = p.Bruehparameter(**d["auftrag"])
        auftrag.pruefen()
        return cls(auftrag, int(d.get("fertig", 0)), bool(d.get("abbruch")), bool(d.get("beendet")),
                   bool(d.get("fortsetzbar")))


class Geraet:
    def __init__(self, serie: str, melden: Callable[["Geraet", str], None]):
        self.serie = serie
        self._melden = melden
        self.geraetestatus: dict[str, Any] | None = None
        self.bruehstatus: dict[str, Any] | None = None
        self.letzter_vorgang: dict[str, Any] | None = None
        self.letzter_eintrag: Eintrag | None = None   # für den Verlauf, aus der letzten Abschlussmeldung
        self._abbruch_gesehen = False                  # phase 6 seit dem Start des laufenden Vorgangs
        self._abschluss_gezaehlt = False               # brewingComplete des laufenden Vorgangs schon verarbeitet
        self.wartung: tuple[str, float] | None = None  # laufende Wartung (Art, Beginn)
        self.letzte_wartung: tuple[str, float, float] | None = None   # zuletzt beendete (Art, Beginn, Ende)
        self.runde: Teerunde | None = None
        self._bruehstatus_nr = 0      # Reihenfolge der Meldungen, um eine veraltete Phase zu erkennen
        self._bereit_nr = 0           # Nummer der letzten Meldung mit deviceState 0
        self._nr = 0
        self._start_erwartet: float | None = None   # brewTea gesendet, noch kein brewStatus danach (monotonic)
        self.letzter_kontakt: float | None = None
        self.verbunden_seit: float | None = None
        self._senden: Senden | None = None
        self._warteschlange: list[Auftrag] = []
        self._phase_geaendert = asyncio.Condition()

    # --- Verbindung -------------------------------------------------------------------------------

    @property
    def verbunden(self) -> bool:
        return self._senden is not None

    def verbindung_auf(self, senden: Senden) -> None:
        self._senden = senden
        self.verbunden_seit = time.time()
        self._melden(self, "verbindung")

    def verbindung_zu(self, senden: Senden) -> None:
        # Nur die eigene Verbindung abmelden. Nach einem Absturz kann die alte noch halb offen sein,
        # während das Gerät schon neu verbunden ist.
        if self._senden is senden:
            self._senden = None
            self.verbunden_seit = None
            self._melden(self, "verbindung")

    async def nachricht(self, n: p.Nachricht) -> None:
        """Verarbeitet eine Nachricht des Geräts (außer `bind`, das beantwortet das Gateway)."""
        self.letzter_kontakt = time.time()
        self._nr += 1
        if n.op == p.OP_GERAETESTATUS:
            self.geraetestatus = n.inhalt
            if n.inhalt.get("deviceState") == 0:
                self._bereit_nr = self._nr
                self._runde_am_geraet_beendet()
            self._wartung_verfolgen(n.inhalt.get("deviceState"))
            self._melden(self, "geraetestatus")
        elif n.op == p.OP_BRUEHSTATUS:
            self.bruehstatus = n.inhalt
            self._bruehstatus_nr = self._nr
            self._start_erwartet = None
            if n.inhalt.get("phase") == 0:
                self._abbruch_gesehen = False
            if n.inhalt.get("phase") in p.PHASEN_VORGANG_BEGINNT:
                self._abschluss_gezaehlt = False
            if n.inhalt.get("phase") == p.PHASE_ABBRUCH:
                self._abbruch_gesehen = True
                if self.runde and not self.runde.beendet:
                    self.runde.abbruch = True
            async with self._phase_geaendert:
                self._phase_geaendert.notify_all()
            self._melden(self, "bruehstatus")
        elif n.op == p.OP_BRUEHEN_FERTIG and self._abschluss_gezaehlt:
            # Das Gerät schickt die Abschlussmeldung manchmal zweimal kurz hintereinander (2026-12-14 und 2026-12-21,
            # 1 bzw. 3 s Abstand, dieselbe Verbindung). Doppelt gezählt wäre die Runde zu früh „fertig“.
            log.info("%s: Abschlussmeldung wiederholt, nicht gezählt (uniqueId %s)",
                     p.serie_maskiert(self.serie), n.inhalt.get("uniqueId"))
        elif n.op == p.OP_BRUEHEN_FERTIG:
            self._abschluss_gezaehlt = True
            self.letzter_vorgang = n.inhalt | {"zeit": time.time()}
            self.letzter_eintrag = self._verlaufseintrag(n.inhalt)
            self._abbruch_gesehen = False
            self._runde_zaehlen(n.inhalt)
            self._melden(self, "vorgang")
        await self._runde_abschliessen()
        # Erst jetzt ist die Verbindung sicher nutzbar, auch die kurze Poll-Verbindung im Standby.
        await self._warteschlange_leeren()

    # --- Senden -------------------------------------------------------------------------------------

    async def senden(self, op: str, inhalt: Any) -> asyncio.Future[None]:
        """Sendet sofort oder bei der nächsten Verbindung. Die Future ist erfüllt, wenn gesendet wurde."""
        loop = asyncio.get_running_loop()
        auftrag = Auftrag(p.umschlag(self.serie, op, inhalt), time.monotonic(), loop.create_future())
        auftrag.erledigt.add_done_callback(self._auftrag_beendet)
        self._warteschlange.append(auftrag)
        if self.verbunden:
            await self._warteschlange_leeren()
        else:
            log.info("%s: im Standby, %s wartet auf die nächste Verbindung", p.serie_maskiert(self.serie), op)
            self._melden(self, "warteschlange")
        return auftrag.erledigt

    def _auftrag_beendet(self, f: asyncio.Future[None]) -> None:
        if not f.cancelled() and f.exception() is not None:
            log.warning("%s: Befehl verfallen (%s)", p.serie_maskiert(self.serie), f.exception())
            self._melden(self, "verfallen")

    async def _warteschlange_leeren(self) -> None:
        jetzt = time.monotonic()
        while self._warteschlange and self._senden is not None:
            auftrag = self._warteschlange.pop(0)
            if auftrag.abgelaufen(jetzt):
                auftrag.erledigt.set_exception(TimeoutError("Gerät hat sich nicht rechtzeitig gemeldet"))
                continue
            try:
                await self._senden(auftrag.nachricht)
            except ConnectionError:
                self._warteschlange.insert(0, auftrag)
                return
            log.info("%s: %s gesendet", p.serie_maskiert(self.serie), auftrag.nachricht["op"])
            if not auftrag.erledigt.done():
                auftrag.erledigt.set_result(None)
        self._melden(self, "warteschlange")

    def abgelaufene_verwerfen(self) -> None:
        jetzt = time.monotonic()
        rest = []
        for auftrag in self._warteschlange:
            if auftrag.abgelaufen(jetzt):
                auftrag.erledigt.set_exception(TimeoutError("Gerät hat sich nicht rechtzeitig gemeldet"))
            else:
                rest.append(auftrag)
        if len(rest) != len(self._warteschlange):
            self._warteschlange = rest
            self._melden(self, "warteschlange")

    # --- Abläufe ------------------------------------------------------------------------------------

    @property
    def phase(self) -> int | None:
        """Aktuelle Phase des Brühvorgangs, None wenn keiner läuft.

        Nach jedem Vorgang meldet das Gerät phase 8 und danach deviceState 0 (Mitschnitte 2026-11-25).
        Kommt deviceState 0 nach dem letzten brewStatus, ist dessen Phase überholt, auch wenn phase 8 fehlt.
        """
        if self.bruehstatus is None or self._bereit_nr > self._bruehstatus_nr:
            return None
        phase = self.bruehstatus.get("phase")
        return phase if isinstance(phase, int) else None

    def geraete_hindernisse(self) -> list[str]:
        """Was am Gerät selbst nicht passt (Deckel, Kammer, Tanks). Das Gerät pausiert z. B. von selbst, wenn der
        Abwassertank während eines Vorgangs voll wird (2026-11-25), und setzt erst danach fort."""
        s = self.geraetestatus
        if s is None:
            return ["Noch kein Status vom Gerät empfangen"]
        gruende = []
        if s.get("lidClosed") is not True:
            gruende.append("Deckel ist offen")
        if s.get("chamberPresent") is not True:
            gruende.append("Brühkammer fehlt")
        if s.get("enoughFreshWater") is not True:
            gruende.append("Zu wenig Wasser im Tank")
        if s.get("wasteWaterTankPresent") is not True:
            gruende.append("Abwassertank fehlt")
        if s.get("wasteWaterTankFull") is not False:
            gruende.append("Abwassertank ist voll")
        fehler = s.get("errorNumber")
        if isinstance(fehler, int) and not isinstance(fehler, bool):
            gruende.append(f"Gerätefehler {fehler}")        # Original-App: „Fehler <Nummer>“, Kundenservice
        return gruende

    def empfehlungen(self) -> list[dict[str, Any]]:
        """Was das Gerät empfiehlt (Entkalken, Reinigung, Filter): Stufe 1 empfohlen, 2 erforderlich."""
        s = self.geraetestatus or {}
        return [{"art": art, "stufe": s[feld]} for feld, art in p.EMPFEHLUNGEN.items()
                if s.get(feld) in (1, 2)]

    def hindernisse(self) -> list[str]:
        """Gründe, warum gerade kein Brühvorgang gestartet werden soll (leer = bereit)."""
        gruende = self.geraete_hindernisse()
        s = self.geraetestatus
        if s is None:
            return gruende
        zustand = s.get("deviceState")
        # Nach einem Aufguss einer Reihe bleibt das Gerät in phase 8 mit deviceState 1 und bietet den nächsten
        # Aufguss an (Test 2026-11-25). Dann ist ein weiterer brewTea erlaubt, wie in der Original-App.
        reihe_offen = self.phase == p.PHASE_FERTIG and zustand == 1
        if self.phase in p.PHASEN_AKTIV or (zustand == 1 and not reihe_offen):
            gruende.append("Es läuft gerade ein Tee")
        elif zustand != 0 and not reihe_offen:
            gruende.append("Gerät ist beschäftigt (" + p.ZUSTAENDE_TEXT.get(zustand, f"Zustand {zustand}") + ")")
        return gruende

    async def bruehen(self, parameter: p.Bruehparameter, neue_runde: bool = True) -> asyncio.Future[None]:
        parameter.pruefen()
        gruende = self.hindernisse()
        if gruende:
            raise GeraetNichtBereit(gruende)
        erledigt = await self.senden(p.OP_BRUEHEN, parameter.inhalt())
        erledigt.add_done_callback(self._bruehen_gesendet)
        if neue_runde:
            self.runde = Teerunde(parameter)
        self._melden(self, "auftrag")
        return erledigt

    def _wartung_verfolgen(self, zustand: Any) -> None:
        """Beginn und Ende einer Wartung (deviceState 2–6) für den Verlauf. Das Gerät schickt dabei weder brewStatus
        noch Restzeit, nur den Zustand (Test 2026-11-28)."""
        art = p.WARTUNGEN.get(zustand) if isinstance(zustand, int) else None
        if self.wartung and self.wartung[0] != art:
            self.letzte_wartung = (self.wartung[0], self.wartung[1], time.time())
            log.info("%s: Wartung „%s“ beendet", p.serie_maskiert(self.serie), self.wartung[0])
            self.wartung = None
            self._melden(self, "wartung")
        if art and not self.wartung:
            self.wartung = (art, time.time())
            log.info("%s: Wartung „%s“ läuft", p.serie_maskiert(self.serie), art)

    def _bruehen_gesendet(self, f: asyncio.Future[None]) -> None:
        if not f.cancelled() and f.exception() is None:
            self._start_erwartet = time.monotonic()

    def _runde_am_geraet_beendet(self) -> None:
        """Wird am Gerät „Fertig“ getippt (oder läuft „Erneut aufgießen?“ ab), meldet es deviceState 0: Die Reihe am
        Gerät ist vorbei. Sind noch Aufgüsse übrig, bleibt die Runde fortsetzbar. Ausnahme: Direkt nach einem brewTea
        in der offenen Reihe meldet das Gerät kurz deviceState 0, bevor der Aufguss startet (Mitschnitte 2026-11-25)."""
        r = self.runde
        if r is None or r.beendet or r.fertig == 0:
            return
        if self._start_erwartet is not None and time.monotonic() - self._start_erwartet < START_FRIST:
            return
        # Ein Aufguss nach dem Ende am Gerät wartet im Standby noch auf die Verbindung, die mit deviceState 0 beginnt
        if any(a.nachricht.get("op") == p.OP_BRUEHEN for a in self._warteschlange):
            return
        r.beendet = True
        r.fortsetzbar = r.fertig < r.gesamt and not r.abbruch
        log.info("%s: Runde am Gerät beendet (%d von %d Aufgüssen)%s", p.serie_maskiert(self.serie), r.fertig, r.gesamt,
                 ", der nächste bleibt möglich" if r.fortsetzbar else "")

    def _verlaufseintrag(self, inhalt: dict[str, Any]) -> Eintrag:
        """Woher der Tee kam: openTemial (uniqueId der laufenden Runde), Vorwerk-Code (teaId > 0) oder das Gerät."""
        def zahl(feld: str) -> int | None:
            v = inhalt.get(feld)
            return v if isinstance(v, int) and not isinstance(v, bool) else None

        tee_id, uid = zahl("teaId"), inhalt.get("uniqueId")
        ziehzeit = zahl("duration")
        # Ziehen vorzeitig beendet (pause → cancel): Das Gerät meldet die geplante Dauer, gezogen hat er kürzer
        gezogen = (self.bruehstatus or {}).get("currentTimeBrewing")
        if self.phase == p.PHASE_PAUSIERT and isinstance(gezogen, int) and ziehzeit and 0 < gezogen < ziehzeit:
            ziehzeit = gezogen
        e = Eintrag(serie=self.serie, quelle="geraet", name=None, farbe=None, tee_id=tee_id,
                    temperatur=zahl("temperature"), menge=zahl("volume"), ziehzeit=ziehzeit,
                    aufwecken=(zahl("preWashTime") or 0) > 0, abgebrochen=self._abbruch_gesehen,
                    reihe=str(uid) if uid is not None else None, zeit=time.time())
        r = self.runde
        if r and not r.beendet and uid is not None and str(uid) == str(r.auftrag.eindeutige_id):
            e.quelle, e.name, e.farbe = "app", r.auftrag.name, r.auftrag.farbe
            e.aufguss, e.aufguesse = r.fertig + 1, r.gesamt
        elif tee_id is not None and tee_id > 0:
            e.quelle = "qr"
            e.name, e.farbe = SORTEN_NACH_TEE_ID.get(tee_id, (None, None))
            gesamt = zahl("increments") or 1
            e.aufguss, e.aufguesse = min((zahl("increment") or 0) + 1, gesamt), gesamt
        return e

    def _runde_zaehlen(self, inhalt: dict[str, Any]) -> None:
        r = self.runde
        if r is None:
            return
        if str(inhalt.get("uniqueId")) != str(r.auftrag.eindeutige_id):
            r.fortsetzbar = False  # inzwischen lief ein anderer Tee
            return
        if r.beendet:
            return
        if r.abbruch:
            r.beendet = True       # abgebrochen: die Runde ist vorbei
        else:
            r.fertig += 1

    async def _runde_abschliessen(self) -> None:
        """Nach dem letzten Aufguss laut Preset fragt das Gerät „Erneut aufgießen?“. openTemial beendet das mit
        `remoteTea done`, sodass nur so viele Aufgüsse möglich sind wie eingestellt (Test 2026-11-25)."""
        r = self.runde
        if r is None or r.beendet or not self.reihe_offen or r.fertig < r.gesamt:
            return
        r.beendet = True
        log.info("%s: Runde mit %d Aufgüssen fertig, sende „Fertig“", p.serie_maskiert(self.serie), r.fertig)
        await self.senden(p.OP_FERNSTEUERUNG, p.fernsteuerung("done"))

    @property
    def ziehen_begonnen(self) -> bool:
        """Der Tee zieht schon (auch pausiert). Dann bricht `pause` → `cancel` nicht ab, sondern beendet das Ziehen
        sofort: brewingComplete, danach Servieren (Test 2026-11-28). Vorher (Aufwecken, Aufheizen) ist es ein echter
        Abbruch mit phase 6."""
        if self.phase == p.PHASE_ZIEHEN:
            return True
        zeit = (self.bruehstatus or {}).get("currentTimeBrewing")
        return self.phase == p.PHASE_PAUSIERT and isinstance(zeit, int) and zeit > 0

    @property
    def naechster_aufguss_moeglich(self) -> bool:
        """In der offenen Reihe („Erneut aufgießen?“) oder, wenn das Gerät die Reihe vorher beendet hat, in Ruhe."""
        r = self.runde
        if r is None or r.fertig >= r.gesamt:
            return False
        if r.fortsetzbar:
            return (self.geraetestatus or {}).get("deviceState") == 0
        return self.reihe_offen and not r.beendet

    async def naechster_aufguss(self) -> asyncio.Future[None]:
        """Nächster Aufguss der laufenden Runde: derselbe Einzeltee (gleiche uniqueId) ohne Aufwecken."""
        if not self.naechster_aufguss_moeglich:
            raise GeraetNichtBereit(["Es wartet kein weiterer Aufguss"])
        assert self.runde is not None
        r = self.runde
        # Weitere Aufgüsse ohne Aufwecken und je nach Preset länger. Am Gerät „Erneut aufgießen“ nimmt dagegen die
        # Werte des letzten Aufgusses.
        auftrag = dataclasses.replace(r.auftrag, aufwecken=False, ziehzeit=r.auftrag.ziehzeit_fuer(r.fertig + 1),
                                      ziehzeit_plus=0)
        # Nach dem Ende am Gerät ist es ein normaler Start aus der Ruhe, die Runde läuft damit wieder
        fortsetzen = r.fortsetzbar
        if fortsetzen:
            r.beendet = r.fortsetzbar = False
        try:
            return await self.bruehen(auftrag, neue_runde=False)
        except Exception:
            if fortsetzen:
                r.beendet = r.fortsetzbar = True
            raise

    def _verbunden_pruefen(self) -> None:
        if not self.verbunden:
            raise GeraetNichtBereit(["Gerät ist nicht verbunden"])

    async def pausieren(self) -> asyncio.Future[None]:
        self._verbunden_pruefen()
        if self.phase not in p.PHASEN_UNTERBRECHBAR:
            raise GeraetNichtBereit(["Es läuft kein Vorgang, der pausiert werden kann"])
        return await self.senden(p.OP_FERNSTEUERUNG, p.fernsteuerung("pause"))

    async def fortsetzen(self) -> asyncio.Future[None]:
        self._verbunden_pruefen()
        if self.phase != p.PHASE_PAUSIERT:
            raise GeraetNichtBereit(["Der Vorgang ist nicht pausiert"])
        if gruende := self.geraete_hindernisse():
            raise GeraetNichtBereit(gruende)   # sonst ignoriert das Gerät das Fortsetzen
        return await self.senden(p.OP_FERNSTEUERUNG, p.fernsteuerung("resume"))

    async def aufguesse_beenden(self) -> asyncio.Future[None]:
        """Beendet eine Reihe von Aufgüssen (`remoteTea done`, wie „fertig“ in der Original-App)."""
        r = self.runde
        if r and r.fortsetzbar:
            # Am Gerät ist die Reihe schon zu Ende: nur das Angebot des nächsten Aufgusses zurückziehen
            r.fortsetzbar = False
            self._melden(self, "auftrag")
            erledigt: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            erledigt.set_result(None)
            return erledigt
        self._verbunden_pruefen()
        if self.runde:
            self.runde.beendet = True
        return await self.senden(p.OP_FERNSTEUERUNG, p.fernsteuerung("done"))

    async def abbrechen(self) -> None:
        """`cancel` wirkt nur aus der Pause, Ablauf daher `pause` → warten auf phase 5 → `cancel`.

        Vor dem Ziehen ist das ein echter Abbruch (phase 6). Zieht der Tee schon, beendet es nur das Ziehen sofort und
        der Tee wird serviert (siehe `ziehen_begonnen`).
        """
        self._verbunden_pruefen()
        if self.phase not in p.PHASEN_UNTERBRECHBAR | {p.PHASE_PAUSIERT}:
            raise GeraetNichtBereit(["Es läuft kein Vorgang, der abgebrochen werden kann"])
        if self.phase != p.PHASE_PAUSIERT:
            await (await self.pausieren())

            async with self._phase_geaendert:
                await asyncio.wait_for(
                    self._phase_geaendert.wait_for(lambda: self.phase == p.PHASE_PAUSIERT), WARTEZEIT_PAUSE)
        await (await self.senden(p.OP_FERNSTEUERUNG, p.fernsteuerung("cancel")))

    # --- Ansicht ------------------------------------------------------------------------------------

    @property
    def reihe_offen(self) -> bool:
        """Eine Reihe von Aufgüssen wartet auf den nächsten Aufguss."""
        return self.phase == p.PHASE_FERTIG and (self.geraetestatus or {}).get("deviceState") == 1

    def zustand_sichern(self) -> dict[str, Any]:
        return {"geraetestatus": self.geraetestatus, "bruehstatus": self.bruehstatus,
                "letzterVorgang": self.letzter_vorgang, "letzterKontakt": self.letzter_kontakt,
                "runde": self.runde.sichern() if self.runde else None,
                "wartung": list(self.wartung) if self.wartung else None,
                "nr": [self._nr, self._bruehstatus_nr, self._bereit_nr]}

    def zustand_laden(self, d: dict[str, Any]) -> None:
        self.geraetestatus = d.get("geraetestatus")
        self.bruehstatus = d.get("bruehstatus")
        self.letzter_vorgang = d.get("letzterVorgang")
        self.letzter_kontakt = d.get("letzterKontakt")
        self._nr, self._bruehstatus_nr, self._bereit_nr = d.get("nr", [0, 0, 0])
        w = d.get("wartung")
        if isinstance(w, list) and len(w) == 2 and w[0] in p.WARTUNGEN.values() and isinstance(w[1], (int, float)):
            self.wartung = (w[0], float(w[1]))      # läuft eine Wartung über einen Neustart, bleibt ihr Beginn
        if d.get("runde"):
            try:
                self.runde = Teerunde.laden(d["runde"])
            except (TypeError, KeyError, ValueError, p.UngueltigeParameter) as e:
                log.warning("Teerunde nicht übernommen: %s", e)

    def als_json(self) -> dict[str, Any]:
        s = self.geraetestatus or {}
        b = self.bruehstatus or {}
        return {
            "serie": self.serie,
            "verbunden": self.verbunden,
            "letzterKontakt": self.letzter_kontakt,
            "wartendeBefehle": len(self._warteschlange),
            "bereit": not self.hindernisse(),
            "reiheOffen": self.reihe_offen,
            "naechsterAufgussMoeglich": self.naechster_aufguss_moeglich,
            "ziehenBegonnen": self.ziehen_begonnen,
            "runde": self.runde.als_json() if self.runde else None,
            "hindernisse": self.hindernisse(),
            "geraeteHindernisse": self.geraete_hindernisse() if self.geraetestatus else [],
            "zustand": p.GERAETEZUSTAENDE.get(s.get("deviceState")),
            "wartung": {"art": self.wartung[0], "seit": self.wartung[1]} if self.wartung else None,
            "empfehlungen": self.empfehlungen(),
            "phase": p.PHASEN.get(self.phase) if self.phase is not None else None,
            "geraetestatus": self.geraetestatus,
            "bruehstatus": self.bruehstatus,
            "letzterVorgang": self.letzter_vorgang,
            "software": s.get("softwareVersion"),
            "temperatur": b.get("temperature"),
        }


class Registry:
    """Alle bekannten Geräte und die Abonnenten für Live-Updates (SSE)."""

    def __init__(self, datei: Path | None = None, verlauf: Verlauf | None = None) -> None:
        """`datei`: letzter bekannter Zustand je Gerät, damit ein Neustart des Dienstes nichts vergisst.
        `verlauf`: hier landet jeder abgeschlossene Aufguss (ohne Angabe nur im Speicher)."""
        self.geraete: dict[str, Geraet] = {}
        self.verlauf = verlauf or Verlauf()
        self._abonnenten: set[asyncio.Queue[dict[str, Any]]] = set()
        self.datei = datei
        if datei and datei.exists():
            try:
                for serie, d in json.loads(datei.read_text(encoding="utf-8")).items():
                    if p.SERIE_MUSTER.match(serie):
                        self.geraet(serie).zustand_laden(d)
            except (ValueError, TypeError, AttributeError) as e:
                log.warning("Zustand in %s nicht lesbar: %s", datei, e)

    def sichern(self) -> None:
        if not self.datei:
            return
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.datei.parent, prefix=".zustand-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({s: g.zustand_sichern() for s, g in self.geraete.items()}, f, ensure_ascii=False)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.datei)
        except BaseException:
            os.unlink(tmp)
            raise

    def geraet(self, serie: str) -> Geraet:
        if serie not in self.geraete:
            self.geraete[serie] = Geraet(serie, self._melden)
            log.info("Neues Gerät %s", p.serie_maskiert(serie))
        return self.geraete[serie]

    def _melden(self, geraet: Geraet, art: str) -> None:
        if art == "wartung" and geraet.letzte_wartung is not None:
            try:
                self.verlauf.wartung_eintragen(geraet.serie, *geraet.letzte_wartung)
            except Exception as e:
                log.warning("Wartung nicht gespeichert: %s", e)
        if art == "vorgang" and geraet.letzter_eintrag is not None:
            try:
                self.verlauf.eintragen(geraet.letzter_eintrag)
            except Exception as e:      # sqlite3.Error, volle Platte …: der Betrieb geht vor
                log.warning("Verlauf nicht gespeichert: %s", e)
        if art in ("geraetestatus", "bruehstatus", "vorgang", "auftrag"):
            try:
                self.sichern()
            except OSError as e:
                log.warning("Zustand nicht gesichert: %s", e)
        self.verteilen({"art": art, "geraet": geraet.als_json()})

    def verteilen(self, ereignis: dict[str, Any]) -> None:
        """Schickt ein Ereignis an alle Abonnenten der Live-Updates (`art` wird der Name des SSE-Ereignisses)."""
        for q in list(self._abonnenten):
            if q.full():
                # Ein hängender Client verliert alte Ereignisse statt den Server zu bremsen.
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(ereignis)

    def abonnieren(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._abonnenten.add(q)
        return q

    def abbestellen(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._abonnenten.discard(q)

    async def aufraeumen(self, intervall: float = 10.0) -> None:
        """Läuft im Hintergrund und verwirft abgelaufene Befehle."""
        while True:
            await asyncio.sleep(intervall)
            for g in self.geraete.values():
                g.abgelaufene_verwerfen()
