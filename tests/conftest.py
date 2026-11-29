"""Gemeinsame Fixtures: Registry, Gateway, API und ein Fake-Gerät auf Basis der Mitschnitte."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse, WSMsgType

from opentemial import api, gateway
from opentemial.geraet import Registry
from opentemial.planer import Planer
from opentemial.presets import Einstellungen, PresetSpeicher

DATEN = Path(__file__).parent / "daten"
SERIE = "TESTSERIE00000001"


def ablauf(name: str) -> list[dict[str, Any]]:
    """Alle Zeilen eines anonymisierten Mitschnitts aus tests/daten/."""
    with open(DATEN / f"{name}.jsonl", encoding="utf-8") as f:
        return [json.loads(z) for z in f]


def vom_geraet(name: str) -> list[dict[str, Any]]:
    """Nur die Nachrichten, die das Gerät geschickt hat."""
    return [z["daten"] for z in ablauf(name) if z["richtung"] == "ein"]


def geraetestatus(**aenderungen: Any) -> dict[str, Any]:
    """Ein deviceStatus aus dem Mitschnitt (Gerät in Ruhe, alles bereit), mit Änderungen."""
    basis = next(d for d in vom_geraet("erstverbindung") if d["op"] == "deviceStatus")
    return basis | {"content": basis["content"] | aenderungen}


def bruehstatus(phase: int) -> dict[str, Any]:
    basis = next(d for d in vom_geraet("fernbruehen") if d["op"] == "brewStatus")
    return basis | {"content": basis["content"] | {"phase": phase}}


class FakeGeraet:
    """Verbindet sich wie das Temial und schickt aufgezeichnete Nachrichten."""

    def __init__(self, ws: ClientWebSocketResponse):
        self.ws = ws

    async def schicken(self, nachricht: dict[str, Any] | str) -> None:
        await self.ws.send_str(nachricht if isinstance(nachricht, str) else json.dumps(nachricht))

    async def abspielen(self, nachrichten: list[dict[str, Any]]) -> None:
        for n in nachrichten:
            await self.schicken(n)

    async def empfangen(self, timeout: float = 2.0) -> dict[str, Any]:
        msg = await self.ws.receive(timeout=timeout)
        assert msg.type == WSMsgType.TEXT, msg
        return json.loads(msg.data)

    async def nichts_empfangen(self, timeout: float = 0.3) -> None:
        with pytest.raises(asyncio.TimeoutError):
            await self.ws.receive(timeout=timeout)

    async def schliessen(self) -> None:
        await self.ws.close()


@pytest.fixture
def registry() -> Registry:
    return Registry()


@pytest.fixture
async def geraete_client(aiohttp_client, registry):
    return await aiohttp_client(gateway.app(registry))


@pytest.fixture
def presets(tmp_path) -> PresetSpeicher:
    return PresetSpeicher(tmp_path / "presets.json")


@pytest.fixture
def planer(registry, tmp_path) -> Planer:
    return Planer(tmp_path / "geplant.json", registry)


@pytest.fixture
async def api_client(aiohttp_client, registry, presets, planer, tmp_path):
    return await aiohttp_client(api.app(registry, presets, Einstellungen(tmp_path / "einstellungen.json"), planer))


@pytest.fixture
def verbinden(geraete_client):
    """Fabrik für Fake-Geräte: `fake = await verbinden()`."""
    offen: list[FakeGeraet] = []

    async def _verbinden(serie: str = SERIE) -> FakeGeraet:
        ws = await geraete_client.ws_connect(f"/?deviceId={serie}", headers={"User-Agent": "HTTP-Client"})
        fake = FakeGeraet(ws)
        offen.append(fake)
        return fake

    return _verbinden


async def warten_bis(bedingung, timeout: float = 2.0) -> None:
    """Wartet, bis der Server die geschickten Nachrichten verarbeitet hat."""
    ende = asyncio.get_running_loop().time() + timeout
    while not bedingung():
        if asyncio.get_running_loop().time() > ende:
            raise AssertionError("Bedingung nicht erfüllt")
        await asyncio.sleep(0.01)
