"""Einstieg: `opentemial` bzw. `python -m opentemial`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
from pathlib import Path

from aiohttp import web

from . import api, gateway, version_text
from .geraet import Registry
from .planer import Planer
from .presets import Einstellungen, PresetSpeicher
from .verlauf import Verlauf

log = logging.getLogger("opentemial")


def _umgebung(name: str, standard: str) -> str:
    return os.environ.get(f"OPENTEMIAL_{name}", standard)


def _datenordner() -> Path:
    basis = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(basis) / "opentemial"


def argumente(argv: list[str] | None = None) -> argparse.Namespace:
    a = argparse.ArgumentParser(prog="opentemial", description="Lokale Cloud für die Teemaschine Temial",
                                epilog="Gerät einrichten (WLAN und BaseHost setzen): opentemial setup --help")
    a.add_argument("--version", action="version", version=f"openTemial {version_text()}")
    a.add_argument("--host", default=_umgebung("HOST", "0.0.0.0"),
                   help="Adresse für beide Ports (Standard 0.0.0.0, Umgebung OPENTEMIAL_HOST)")
    a.add_argument("--geraete-port", type=int, default=int(_umgebung("GERAETE_PORT", "8765")),
                   help="Port, mit dem sich das Gerät verbindet (BaseHost), Standard 8765")
    a.add_argument("--web-port", type=int, default=int(_umgebung("WEB_PORT", "8080")),
                   help="Port für Web-App und API, Standard 8080")
    a.add_argument("--daten", type=Path, default=Path(_umgebung("DATEN", str(_datenordner()))),
                   help="Ordner für Presets (Standard ~/.local/share/opentemial, Umgebung OPENTEMIAL_DATEN)")
    a.add_argument("--mitschnitt", type=Path, default=_umgebung("MITSCHNITT", "") or None,
                   help="Ordner für einen JSONL-Mitschnitt aller Nachrichten (enthält die Seriennummer)")
    a.add_argument("--log", default=_umgebung("LOG", "INFO"), help="Log-Stufe (DEBUG, INFO, WARNING)")
    return a.parse_args(argv)


async def laufen(args: argparse.Namespace) -> None:
    verlauf = Verlauf(args.daten / "verlauf.sqlite3")
    registry = Registry(args.daten / "zustand.json", verlauf)
    presets = PresetSpeicher(args.daten / "presets.json")
    einstellungen = Einstellungen(args.daten / "einstellungen.json")
    planer = Planer(args.daten / "geplant.json", registry)
    log.info("openTemial %s", version_text())
    log.info("Daten in %s (%d eigene Presets, %d geplante Tees)", args.daten, len(presets.liste()),
             sum(pl.offen for pl in planer.liste()))
    mitschnitt = gateway.Mitschnitt(args.mitschnitt) if args.mitschnitt else None
    if mitschnitt:
        log.info("Mitschnitt nach %s", mitschnitt.pfad)

    laeufer = []
    for name, anwendung, port in (("Gerät", gateway.app(registry, mitschnitt), args.geraete_port),
                                  ("Web", api.app(registry, presets, einstellungen, planer), args.web_port)):
        runner = web.AppRunner(anwendung, access_log=None, shutdown_timeout=2.0)
        await runner.setup()
        await web.TCPSite(runner, args.host, port).start()
        laeufer.append(runner)
        log.info("%s: http://%s:%d", name, args.host, port)

    aufraeumen = asyncio.create_task(registry.aufraeumen())
    planen = asyncio.create_task(planer.laufen())
    stopp = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stopp.set)
    try:
        await stopp.wait()
    finally:
        log.info("Beende …")
        aufraeumen.cancel()
        planen.cancel()
        for runner in reversed(laeufer):
            await runner.cleanup()
        if mitschnitt:
            mitschnitt.schliessen()
        verlauf.schliessen()


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["setup"]:   # `opentemial setup …`: Geräte-Setup statt Server
        from . import einrichtung
        sys.exit(einrichtung.main(argv[1:]))
    args = argumente(argv)
    logging.basicConfig(level=args.log.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(laufen(args))


if __name__ == "__main__":
    main()
