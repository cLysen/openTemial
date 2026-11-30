"""Presets: feste App-Presets (Vorwerk-Liste) und eigene Presets (JSON-Datei im Datenordner)."""

from __future__ import annotations

import json
import logging
import os
import secrets
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import protokoll as p

log = logging.getLogger(__name__)

MAX_PRESETS = 100

# App-Presets: die Teesorten aus dem PDF „Temial-Codes für deine Lieblingsteesorten“ von Vorwerk (docs/qr-codes.md),
# nur die Werte (Ziehzeit, Temperatur, Aufgüsse, Aufwecken-Symbol, Farbe), ohne die Codes. Die Aufgüsse zählt openTemial selbst. Die Menge steht
# nicht im PDF; 500 ml wie beim gescannten Schwarztee. Namen höchstens 10 Zeichen (am Gerät sind etwa 12 sichtbar).
VORWERK_SORTEN = [
    # name, teaId, ziehzeit s, temperatur °C, aufgüsse, aufwecken, farbe (Streifen im PDF)
    ("Schwarztee", 20026, 120, 95, 2, False, "#9f3122"),
    ("Früchtetee", 20020, 600, 100, 1, False, "#e9004b"),
    ("Gelbtee", 20021, 60, 80, 3, True, "#f6ce3c"),
    ("Grüntee", 20022, 90, 80, 2, True, "#c3d500"),
    ("Kräutertee", 20023, 600, 100, 1, False, "#004b44"),
    ("Oolongtee", 20028, 90, 85, 4, True, "#918c10"),
    ("Pu-Erh-Tee", 20024, 30, 100, 6, True, "#52302c"),
    ("Rooibostee", 20025, 600, 100, 1, False, "#e75200"),
    ("Weißtee", 20027, 120, 95, 2, False, "#ebb7ab"),
]
VORWERK_MENGE = 500

# Bis 2026-11-25 legte der erste Start diese fünf eigenen Presets an. Steht genau diese Liste noch unverändert in der
# Datei, wird sie geleert, weil die App-Presets sie ersetzen.
ALTE_STANDARD = [
    ("Grüntee", 80, 300, 120), ("Schwarztee", 95, 300, 240), ("Weißer Tee", 75, 300, 180),
    ("Kräutertee", 100, 300, 300), ("Früchtetee", 100, 300, 300),
]


@dataclass
class Preset:
    id: str
    name: str
    temperatur: int
    menge: int
    ziehzeit: int
    farbe: str
    aufguesse: int = 1
    aufwecken: bool = False
    ziehzeit_plus: int = 0
    beschreibung: str = ""
    quelle: str = "eigen"   # "eigen" (änderbar) oder "app" (fest, Vorlage)

    @classmethod
    def aus_json(cls, daten: Any, id: str | None = None) -> "Preset":
        """Prüft die Werte mit denselben Grenzen wie ein Brühauftrag."""
        if isinstance(daten, dict):
            if "name" not in daten:
                raise p.UngueltigeParameter({"name": "fehlt"})
        b = p.Bruehparameter.aus_json(daten)
        return cls(id=id or secrets.token_hex(6), name=b.name.strip(), temperatur=b.temperatur, menge=b.menge,
                   ziehzeit=b.ziehzeit, farbe=b.farbe, aufguesse=b.aufguesse, aufwecken=b.aufwecken,
                   ziehzeit_plus=b.ziehzeit_plus, beschreibung=b.beschreibung)

    def als_json(self) -> dict[str, Any]:
        return asdict(self)


def app_presets() -> list[Preset]:
    liste = []
    for name, tee_id, zeit, temperatur, aufguesse, aufwecken, farbe in VORWERK_SORTEN:
        pr = Preset(id=f"app-{tee_id}", name=name, temperatur=temperatur, menge=VORWERK_MENGE, ziehzeit=zeit,
                    farbe=farbe, aufguesse=aufguesse, aufwecken=aufwecken, beschreibung="Vorwerk-Teesorte",
                    quelle="app")
        p.Bruehparameter(temperatur=pr.temperatur, menge=pr.menge, ziehzeit=pr.ziehzeit, aufguesse=pr.aufguesse,
                         aufwecken=pr.aufwecken, name=pr.name, farbe=pr.farbe).pruefen()
        liste.append(pr)
    return liste


APP_PRESETS = {pr.id: pr for pr in app_presets()}


DATEN_VERSION = 1
"""Format der JSON-Dateien mit Versionsfeld (presets.json, geplant.json). Neuere openTemial-Versionen lesen ältere
Dateien und stellen sie selbst um; zurück zu einer älteren Version geht nur mit einer Sicherung
(docs/aktualisieren.md)."""


def _version_pruefen(datei: Path, daten: Any) -> None:
    """Warnt, wenn eine Datei von einer neueren openTemial-Version stammt (z. B. nach der Rückkehr zu einer alten)."""
    version = daten.get("version") if isinstance(daten, dict) else None
    if isinstance(version, int) and version > DATEN_VERSION:
        log.warning("%s stammt von einer neueren openTemial-Version (Format %d, bekannt bis %d); "
                    "Einträge können fehlen. Besser die Sicherung von vor dem Update zurückspielen.",
                    datei, version, DATEN_VERSION)


def _atomar_schreiben(datei: Path, daten: Any) -> None:
    """Schreibt atomar: erst in eine temporäre Datei, dann umbenennen."""
    datei.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=datei.parent, prefix=f".{datei.stem}-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(daten, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, datei)
    except BaseException:
        os.unlink(tmp)
        raise


class PresetSpeicher:
    """Eigene Presets in `presets.json`. Die App-Presets sind fest und werden nicht gespeichert."""

    def __init__(self, datei: Path):
        self.datei = datei
        self.presets: dict[str, Preset] = {}
        self._laden()

    def _laden(self) -> None:
        if not self.datei.exists():
            return
        daten = json.loads(self.datei.read_text(encoding="utf-8"))
        _version_pruefen(self.datei, daten)
        eintraege = daten.get("presets", [])
        if [(d.get("name"), d.get("temperatur"), d.get("menge"), d.get("ziehzeit")) for d in eintraege] == ALTE_STANDARD:
            log.info("Alte Standard-Presets in %s entfernt (ersetzt durch die App-Presets)", self.datei)
            self._schreiben()
            return
        for d in eintraege:
            try:
                werte = {k: v for k, v in d.items() if k not in ("id", "quelle")}
                pr = Preset.aus_json(werte, id=str(d["id"]))
            except (p.UngueltigeParameter, KeyError) as e:
                log.warning("Preset in %s übersprungen: %s", self.datei, e)
                continue
            self.presets[pr.id] = pr

    def _schreiben(self) -> None:
        _atomar_schreiben(self.datei, {"version": DATEN_VERSION, "presets": [pr.als_json() for pr in self.presets.values()]})

    def liste(self) -> list[Preset]:
        return list(self.presets.values())

    def finden(self, id: str) -> Preset | None:
        return self.presets.get(id) or APP_PRESETS.get(id)

    def anlegen(self, daten: Any) -> Preset:
        if len(self.presets) >= MAX_PRESETS:
            raise p.UngueltigeParameter({"anfrage": f"höchstens {MAX_PRESETS} Presets"})
        pr = Preset.aus_json(daten)
        self.presets[pr.id] = pr
        self._schreiben()
        return pr

    def aendern(self, id: str, daten: Any) -> Preset | None:
        if id not in self.presets:
            return None
        pr = Preset.aus_json(daten, id=id)
        self.presets[id] = pr
        self._schreiben()
        return pr

    def loeschen(self, id: str) -> bool:
        if self.presets.pop(id, None) is None:
            return False
        self._schreiben()
        return True


class Einstellungen:
    """Einstellungen der Web-App für alle Nutzer, in `einstellungen.json`.

    `appPresetsAus`: IDs der App-Presets, die nicht angezeigt werden.
    """

    def __init__(self, datei: Path):
        self.datei = datei
        self.werte: dict[str, Any] = {"appPresetsAus": []}
        if datei.exists():
            gelesen = json.loads(datei.read_text(encoding="utf-8"))
            if gelesen.get("appPresetsAnzeigen") is False:          # Stand vor 2026-11-25: alle aus
                self.werte["appPresetsAus"] = sorted(APP_PRESETS)
            aus = gelesen.get("appPresetsAus")
            if isinstance(aus, list):
                self.werte["appPresetsAus"] = [i for i in aus if i in APP_PRESETS]

    def aendern(self, daten: Any) -> dict[str, Any]:
        if not isinstance(daten, dict):
            raise p.UngueltigeParameter({"anfrage": "erwartet ein JSON-Objekt"})
        fehler = {k: "unbekannte Einstellung" for k in daten if k != "appPresetsAus"}
        aus = daten.get("appPresetsAus", self.werte["appPresetsAus"])
        if not isinstance(aus, list) or not all(isinstance(i, str) and i in APP_PRESETS for i in aus):
            fehler["appPresetsAus"] = "Liste von App-Preset-IDs erwartet"
        if fehler:
            raise p.UngueltigeParameter(fehler)
        self.werte["appPresetsAus"] = sorted(set(aus))
        _atomar_schreiben(self.datei, self.werte)
        return self.werte

    def app_preset_sichtbar(self, id: str) -> bool:
        return id not in self.werte["appPresetsAus"]
