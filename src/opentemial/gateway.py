"""Geräte-Gateway: nimmt die WebSocket-Verbindung des Temial an (`GET /?deviceId=<Seriennummer>`)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from . import protokoll as p
from .geraet import Registry

log = logging.getLogger(__name__)

REGISTRY = web.AppKey("registry", Registry)

PING_INTERVALL = 30.0          # das Gerät antwortet auf Ping sofort mit Pong
MAX_NACHRICHT = 256 * 1024     # die größten beobachteten Nachrichten haben unter 2 KB


class Mitschnitt:
    """Schreibt alle Nachrichten als JSONL. Der Pairing-Code aus `bind` wird vorher entfernt."""

    def __init__(self, ordner: Path):
        ordner.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("mitschnitt-%Y-%m-%d-%H%M%S.jsonl")
        self.pfad = ordner / name
        # Die Datei enthält die Seriennummer, daher nur für den eigenen Benutzer lesbar.
        fd = os.open(self.pfad, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self._datei = os.fdopen(fd, "a", encoding="utf-8")

    def schreiben(self, serie: str, richtung: str, daten: Any) -> None:
        if isinstance(daten, dict) and daten.get("op") == p.OP_BIND and isinstance(daten.get("content"), dict):
            daten = daten | {"content": daten["content"] | {"code": "<entfernt>"}}
        if isinstance(daten, dict) and daten.get("op") == p.OP_BINDUNGSSTATUS:
            daten = daten | {"content": (daten.get("content") or {}) | {"code": "<entfernt>"}}
        zeile = {"zeit": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 "serie": serie, "richtung": richtung, "daten": daten}
        self._datei.write(json.dumps(zeile, ensure_ascii=False) + "\n")
        self._datei.flush()

    def schliessen(self) -> None:
        self._datei.close()


MITSCHNITT = web.AppKey("mitschnitt", Mitschnitt)  # Wert darf None sein


async def _header_wie_original(request: web.Request, response: web.StreamResponse) -> None:
    """Das Gerät liest Header case-sensitiv. Erprobt ist `Connection: Upgrade`, aiohttp schreibt `upgrade`."""
    if response.status == 101:
        response.headers["Connection"] = "Upgrade"
        response.headers["Upgrade"] = "websocket"


async def verbinden(request: web.Request) -> web.StreamResponse:
    serie = request.query.get("deviceId", "")
    if not p.SERIE_MUSTER.match(serie):
        log.warning("Verbindung ohne gültige deviceId von %s abgelehnt", request.remote)
        return web.Response(status=400, text="deviceId fehlt\n")

    ws = web.WebSocketResponse(heartbeat=PING_INTERVALL, max_msg_size=MAX_NACHRICHT, autoclose=True)
    if not ws.can_prepare(request).ok:
        return web.Response(status=400, text="WebSocket erwartet\n")
    await ws.prepare(request)

    registry = request.app[REGISTRY]
    mitschnitt = request.app[MITSCHNITT]
    geraet = registry.geraet(serie)
    kurz = p.serie_maskiert(serie)

    async def senden(nachricht: dict[str, Any]) -> None:
        if ws.closed:
            raise ConnectionError("Verbindung geschlossen")
        await ws.send_str(json.dumps(nachricht, ensure_ascii=False))
        if mitschnitt:
            mitschnitt.schreiben(serie, "aus", nachricht)

    log.info("%s verbunden von %s", kurz, request.remote)
    geraet.verbindung_auf(senden)
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                log.warning("%s: unerwarteter Frame-Typ %s", kurz, msg.type)
                continue
            try:
                n = p.einlesen(msg.data)
            except p.ProtokollFehler as e:
                log.warning("%s: Nachricht verworfen (%s)", kurz, e)
                continue
            if mitschnitt:
                try:
                    mitschnitt.schreiben(serie, "ein", json.loads(msg.data))
                except Exception:
                    log.exception("Mitschnitt fehlgeschlagen")
            if n.absender and n.absender != serie:
                log.warning("%s: senderId passt nicht zur deviceId der Verbindung", kurz)
            try:
                if n.op == p.OP_BIND:
                    await senden(p.bindungsstatus(serie, n.inhalt.get("code")))
                    log.info("%s: bind beantwortet", kurz)
                await geraet.nachricht(n)
            except ConnectionError:
                break
            except Exception:
                # Ein einzelnes Paket darf die Verbindung nie beenden.
                log.exception("%s: Fehler bei %s", kurz, n.op)
    finally:
        geraet.verbindung_zu(senden)
        log.info("%s getrennt (Code %s)", kurz, ws.close_code)
    return ws


def app(registry: Registry, mitschnitt: Mitschnitt | None = None) -> web.Application:
    a = web.Application()
    a[REGISTRY] = registry
    a[MITSCHNITT] = mitschnitt
    a.on_response_prepare.append(_header_wie_original)
    a.router.add_get("/", verbinden)
    return a
