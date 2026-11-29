"""Erzeugt die Screenshots für die README (docs/bilder/) mit einem Fake-Gerät und ausgedachtem Verlauf.

Startet openTemial im Prozess auf freien Ports (Daten in einem Temp-Ordner), verbindet ein Fake-Gerät mit den
anonymisierten Testdaten aus tests/daten/ und fotografiert die Web-App mit Chromium (headless, Handy-Format).
Keine echten Gerätedaten.

    uv run python tools/screenshots.py [--chromium /usr/bin/chromium]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import aiohttp
from aiohttp import web

from opentemial import api, gateway
from opentemial.geraet import Registry
from opentemial.presets import VORWERK_SORTEN, Einstellungen, PresetSpeicher
from opentemial.verlauf import Eintrag, Verlauf

REPO = Path(__file__).resolve().parent.parent
TESTDATEN = REPO / "tests" / "daten"
ZIEL = REPO / "docs" / "bilder"
SERIE = "TESTSERIE00000001"


def frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def vom_geraet(name: str) -> list[dict]:
    with open(TESTDATEN / f"{name}.jsonl", encoding="utf-8") as f:
        return [z["daten"] for z in map(json.loads, f) if z["richtung"] == "ein"]


def verlauf_fuellen(verlauf: Verlauf) -> None:
    """Zwei Wochen ausgedachter Teegenuss, damit Verlauf und Statistik etwas zeigen."""
    zufall = random.Random(7)
    sorten = {s[0]: s for s in VORWERK_SORTEN}
    lieblinge = ["Grüntee", "Grüntee", "Schwarztee", "Gelbtee", "Rooibostee", "Oolongtee", "Kräutertee"]
    jetzt = time.time()
    for tag in range(13, -1, -1):
        for _ in range(zufall.choice([0, 1, 1, 2, 2, 3])):
            name = zufall.choice(lieblinge)
            s = sorten[name]
            zeit = jetzt - tag * 86400 - zufall.randint(1, 10) * 3600
            if zeit > jetzt - 600:
                continue
            for aufguss in range(1, min(s[4], 2) + 1):
                verlauf.eintragen(Eintrag(serie=SERIE, quelle=zufall.choice(["app", "app", "qr"]), name=name,
                                          farbe=s[6], tee_id=s[1], temperatur=s[3], menge=zufall.choice([300, 400, 500]),
                                          ziehzeit=s[2], aufwecken=s[5], aufguss=aufguss, aufguesse=min(s[4], 2),
                                          zeit=zeit + (aufguss - 1) * 400))
    verlauf.wartung_eintragen(SERIE, "kurzspuelung", jetzt - 3 * 86400, jetzt - 3 * 86400 + 60)


def fotografieren(chromium: str, url: str, datei: Path, dunkel: bool) -> None:
    """Blockiert, deshalb per asyncio.to_thread aufrufen (der Server läuft in derselben Event-Loop)."""
    with tempfile.TemporaryDirectory() as profil:
        befehl = [chromium, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                  f"--user-data-dir={profil}", "--window-size=390,844", "--force-device-scale-factor=2",
                  "--timeout=4000", f"--screenshot={datei}"]
        if dunkel:
            befehl.append("--blink-settings=preferredColorScheme=0")
        subprocess.run(befehl + [url], check=True, capture_output=True, timeout=60)
    if shutil.which("pngquant"):    # verlustbehaftet, aber kaum sichtbar; etwa ein Drittel der Größe
        subprocess.run(["pngquant", "--force", "--skip-if-larger", "--quality=80-95", "--strip", "--ext", ".png",
                        str(datei)], check=False, capture_output=True, timeout=60)
    print("  ", datei.relative_to(REPO), f"{datei.stat().st_size // 1024} KB")


async def main(chromium: str) -> None:
    ZIEL.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as daten:
        daten = Path(daten)
        verlauf = Verlauf(daten / "verlauf.sqlite3")
        verlauf_fuellen(verlauf)
        registry = Registry(daten / "zustand.json", verlauf)
        gp, wp = frei(), frei()
        laeufer = []
        for anwendung, port in ((gateway.app(registry, None), gp),
                                (api.app(registry, PresetSpeicher(daten / "presets.json"),
                                         Einstellungen(daten / "einstellungen.json")), wp)):
            r = web.AppRunner(anwendung, access_log=None, shutdown_timeout=0.5)
            await r.setup()
            await web.TCPSite(r, "127.0.0.1", port).start()
            laeufer.append(r)
        basis = f"http://127.0.0.1:{wp}"

        async with aiohttp.ClientSession() as http:
            ws = await http.ws_connect(f"ws://127.0.0.1:{gp}/?deviceId={SERIE}", headers={"User-Agent": "HTTP-Client"})
            lesen = asyncio.create_task(_wegwerfen(ws))
            for n in vom_geraet("erstverbindung"):
                await ws.send_str(json.dumps(n))
            await asyncio.sleep(0.5)

            for name, pfad, dunkel in (("uebersicht", "#/", False), ("bruehen", "#/bruehen", False),
                                       ("verlauf", "#/verlauf", False), ("uebersicht-dunkel", "#/", True)):
                await asyncio.to_thread(fotografieren, chromium, f"{basis}/{pfad}", ZIEL / f"{name}.png", dunkel)

            # Ein Tee zieht gerade: Auftrag über die API, dann meldet das Fake-Gerät die Ziehphase
            antwort = await http.post(f"{basis}/api/geraete/{SERIE}/bruehen",
                                      json={"temperatur": 80, "menge": 300, "ziehzeit": 90, "name": "Grüntee",
                                            "farbe": "#c3d500", "aufguesse": 2})
            antwort.raise_for_status()
            await asyncio.sleep(0.3)
            status = next(d for d in vom_geraet("fernbruehen") if d["op"] == "brewStatus")
            for phase, gezogen in ((2, 0), (3, 52)):
                await ws.send_str(json.dumps(status | {"content": status["content"] | {
                    "phase": phase, "temperature": 79.6, "currentTimeBrewing": gezogen, "estimatedTimeBrewing": 90,
                    "pumpedVolume": 300 if phase == 3 else 120}}))
            await asyncio.sleep(0.5)
            await asyncio.to_thread(fotografieren, chromium, f"{basis}/#/", ZIEL / "ziehen.png", False)

            lesen.cancel()
            await ws.close()
        for r in reversed(laeufer):
            await r.cleanup()
        verlauf.schliessen()


async def _wegwerfen(ws) -> None:
    async for _ in ws:
        pass


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--chromium", default=shutil.which("chromium") or shutil.which("google-chrome") or "chromium")
    asyncio.run(main(a.parse_args().chromium))
