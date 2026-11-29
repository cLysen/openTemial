"""HTTP-API und Live-Updates (Server-Sent Events) für die Web-App."""

from __future__ import annotations

import asyncio
import json
import logging
from importlib import resources
from typing import Any

from aiohttp import web

from . import REVISION, __version__
from . import protokoll as p
from .geraet import Geraet, GeraetNichtBereit, Registry
from .planer import Planer, PlanNichtOffen
from .presets import APP_PRESETS, Einstellungen, PresetSpeicher

log = logging.getLogger(__name__)

REGISTRY = web.AppKey("registry", Registry)
PRESETS = web.AppKey("presets", PresetSpeicher)
EINSTELLUNGEN = web.AppKey("einstellungen", Einstellungen)
PLANER = web.AppKey("planer", Planer)
SSE_KEEPALIVE = 15.0


def _json(daten: Any, status: int = 200) -> web.Response:
    return web.json_response(daten, status=status, dumps=lambda d: json.dumps(d, ensure_ascii=False))


def _fehler(status: int, meldung: str, **mehr: Any) -> web.Response:
    return _json({"fehler": meldung, **mehr}, status=status)


def _geraet(request: web.Request) -> Geraet:
    serie = request.match_info["serie"]
    g = request.app[REGISTRY].geraete.get(serie)
    if g is None:
        raise web.HTTPNotFound(text=json.dumps({"fehler": "Gerät unbekannt"}), content_type="application/json")
    return g


async def geraete(request: web.Request) -> web.Response:
    return _json([g.als_json() for g in request.app[REGISTRY].geraete.values()])


async def geraet(request: web.Request) -> web.Response:
    return _json(_geraet(request).als_json())


def _antwort_nach_senden(g: Geraet, erledigt: asyncio.Future[None]) -> web.Response:
    if erledigt.done():
        return _json({"status": "gesendet", "geraet": g.als_json()}, status=202)
    return _json({"status": "wartet", "hinweis": "Gerät ist im Standby, der Befehl geht bei der nächsten "
                  "Verbindung raus (meist innerhalb einer Minute)", "geraet": g.als_json()}, status=202)


async def bruehen(request: web.Request) -> web.Response:
    g = _geraet(request)
    daten = await _json_lesen(request)
    if isinstance(daten, dict) and "preset" in daten:
        # Nur zur Anzeige der Herkunft; die Werte kommen aus der Anfrage.
        if request.app[PRESETS].finden(str(daten["preset"])) is None:
            return _fehler(422, "Ungültige Parameter", felder={"preset": "unbekannt"})
        daten = {k: v for k, v in daten.items() if k != "preset"}
    try:
        parameter = p.Bruehparameter.aus_json(daten)
        erledigt = await g.bruehen(parameter)
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Parameter", felder=e.fehler)
    except GeraetNichtBereit as e:
        return _fehler(409, "Gerät nicht bereit", gruende=e.gruende)
    return _antwort_nach_senden(g, erledigt)


async def pause(request: web.Request) -> web.Response:
    g = _geraet(request)
    try:
        erledigt = await g.pausieren()
    except GeraetNichtBereit as e:
        return _fehler(409, "Nicht möglich", gruende=e.gruende)
    return _antwort_nach_senden(g, erledigt)


async def fortsetzen(request: web.Request) -> web.Response:
    g = _geraet(request)
    try:
        erledigt = await g.fortsetzen()
    except GeraetNichtBereit as e:
        return _fehler(409, "Nicht möglich", gruende=e.gruende)
    return _antwort_nach_senden(g, erledigt)


async def naechster_aufguss(request: web.Request) -> web.Response:
    g = _geraet(request)
    try:
        erledigt = await g.naechster_aufguss()
    except GeraetNichtBereit as e:
        return _fehler(409, "Nicht möglich", gruende=e.gruende)
    return _antwort_nach_senden(g, erledigt)


async def aufguesse_beenden(request: web.Request) -> web.Response:
    g = _geraet(request)
    try:
        erledigt = await g.aufguesse_beenden()
    except GeraetNichtBereit as e:
        return _fehler(409, "Nicht möglich", gruende=e.gruende)
    return _antwort_nach_senden(g, erledigt)


async def abbrechen(request: web.Request) -> web.Response:
    g = _geraet(request)
    try:
        await g.abbrechen()
    except GeraetNichtBereit as e:
        return _fehler(409, "Nicht möglich", gruende=e.gruende)
    except TimeoutError:
        return _fehler(504, "Gerät hat die Pause nicht bestätigt, Abbruch nicht gesendet")
    return _json({"status": "gesendet", "geraet": g.als_json()}, status=202)


async def healthz(request: web.Request) -> web.Response:
    """Erreichbarkeit für Healthchecks und Reverse-Proxys: ohne Gerätedaten, damit sie auch ohne Anmeldung offen sein darf."""
    return _json({"status": "ok"})


async def info(request: web.Request) -> web.Response:
    """Version des Servers: Die Web-App erkennt daran nach einem Neustart, dass sie neu laden sollte."""
    return _json({"version": __version__, "revision": REVISION})


async def grenzen(request: web.Request) -> web.Response:
    """Grenzen für das Formular der Web-App (eine Quelle für Server und UI)."""
    return _json({
        "temperatur": {"min": p.TEMPERATUR_MIN, "max": p.TEMPERATUR_MAX, "stufe": p.TEMPERATUR_STUFE, "einheit": "°C"},
        "menge": {"min": p.MENGE_MIN, "max": p.MENGE_MAX, "stufe": p.MENGE_STUFE, "einheit": "ml"},
        "ziehzeit": {"min": p.ZIEHZEIT_MIN, "max": p.ZIEHZEIT_MAX, "stufe": p.ZIEHZEIT_STUFE, "einheit": "s"},
        "aufguesse": {"min": p.AUFGUESSE_MIN, "max": p.AUFGUESSE_MAX, "stufe": 1},
        "ziehzeit_plus": {"min": 0, "max": p.ZIEHZEIT_PLUS_MAX, "stufe": p.ZIEHZEIT_PLUS_STUFE, "einheit": "s"},
        "name": {"max": p.NAME_MAX, "sichtbar": 10},
    })


async def _json_lesen(request: web.Request) -> Any:
    try:
        return await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text=json.dumps({"fehler": "JSON erwartet"}), content_type="application/json")


async def presets_liste(request: web.Request) -> web.Response:
    """Eigene Presets, danach die eingeblendeten App-Presets (`?alle=1`: alle, mit Feld `sichtbar`)."""
    e = request.app[EINSTELLUNGEN]
    liste = [pr.als_json() for pr in request.app[PRESETS].liste()]
    alle = request.query.get("alle") == "1"
    for pr in APP_PRESETS.values():
        if alle or e.app_preset_sichtbar(pr.id):
            liste.append(pr.als_json() | {"sichtbar": e.app_preset_sichtbar(pr.id)})
    return _json(liste)


def _app_preset_fest(request: web.Request) -> web.Response | None:
    if request.match_info["id"] in APP_PRESETS:
        return _fehler(403, "App-Presets sind fest. Als Vorlage für ein eigenes Preset verwenden.")
    return None


async def preset_anlegen(request: web.Request) -> web.Response:
    try:
        pr = request.app[PRESETS].anlegen(await _json_lesen(request))
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Parameter", felder=e.fehler)
    return _json(pr.als_json(), status=201)


async def preset_aendern(request: web.Request) -> web.Response:
    if fest := _app_preset_fest(request):
        return fest
    try:
        pr = request.app[PRESETS].aendern(request.match_info["id"], await _json_lesen(request))
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Parameter", felder=e.fehler)
    if pr is None:
        return _fehler(404, "Preset unbekannt")
    return _json(pr.als_json())


async def preset_loeschen(request: web.Request) -> web.Response:
    if fest := _app_preset_fest(request):
        return fest
    if not request.app[PRESETS].loeschen(request.match_info["id"]):
        return _fehler(404, "Preset unbekannt")
    return web.Response(status=204)


def _ganzzahl(text: str | None, standard: int | None, kleinste: int, groesste: int) -> int | None:
    if text is None:
        return standard
    try:
        wert = int(text)
    except ValueError:
        raise web.HTTPBadRequest(text=json.dumps({"fehler": "Zahl erwartet"}), content_type="application/json")
    return min(groesste, max(kleinste, wert))


async def verlauf_liste(request: web.Request) -> web.Response:
    """Aufgüsse, neueste zuerst. `?vor=<id>` lädt ältere nach, `?anzahl=` 1–100 (Standard 50)."""
    anzahl = _ganzzahl(request.query.get("anzahl"), 50, 1, 100)
    vor = _ganzzahl(request.query.get("vor"), None, 0, 2**62)
    eintraege = request.app[REGISTRY].verlauf.liste(vor, anzahl + 1)
    return _json({"eintraege": [e.als_json() for e in eintraege[:anzahl]], "mehr": len(eintraege) > anzahl})


async def verlauf_loeschen(request: web.Request) -> web.Response:
    try:
        id = int(request.match_info["id"])
    except ValueError:
        return _fehler(404, "Eintrag unbekannt")
    if not request.app[REGISTRY].verlauf.loeschen(id):
        return _fehler(404, "Eintrag unbekannt")
    return web.Response(status=204)


async def wartung(request: web.Request) -> web.Response:
    """Letzte Wartung je Art (Unix-Zeit des Endes) und die jüngsten Wartungen."""
    return _json(request.app[REGISTRY].verlauf.wartungen())


async def statistik(request: web.Request) -> web.Response:
    return _json(request.app[REGISTRY].verlauf.statistik())


async def einstellungen_lesen(request: web.Request) -> web.Response:
    return _json(request.app[EINSTELLUNGEN].werte)


async def einstellungen_aendern(request: web.Request) -> web.Response:
    try:
        return _json(request.app[EINSTELLUNGEN].aendern(await _json_lesen(request)))
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Einstellung", felder=e.fehler)


async def geplant_liste(request: web.Request) -> web.Response:
    """Geplante Tees: offene zuerst (die nächste oben), danach erledigte."""
    return _json(request.app[PLANER].liste_json())


def _plan_daten(request: web.Request, daten: Any) -> Any:
    """Ein angegebenes Preset muss existieren (nur zur Anzeige, die Werte kommen aus der Anfrage)."""
    if isinstance(daten, dict) and daten.get("preset") is not None:
        if not isinstance(daten["preset"], str) or request.app[PRESETS].finden(daten["preset"]) is None:
            raise p.UngueltigeParameter({"preset": "unbekannt"})
    return daten


async def geplant_anlegen(request: web.Request) -> web.Response:
    planer = request.app[PLANER]
    try:
        plan = planer.anlegen(_plan_daten(request, await _json_lesen(request)))
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Parameter", felder=e.fehler)
    return _json({"plan": plan.als_json(), "warnungen": planer.warnungen(plan)}, status=201)


async def geplant_aendern(request: web.Request) -> web.Response:
    planer = request.app[PLANER]
    try:
        plan = planer.aendern(request.match_info["id"], _plan_daten(request, await _json_lesen(request)))
    except p.UngueltigeParameter as e:
        return _fehler(422, "Ungültige Parameter", felder=e.fehler)
    except PlanNichtOffen:
        return _fehler(409, "Der Tee wurde schon gestartet und lässt sich nicht mehr ändern")
    if plan is None:
        return _fehler(404, "Plan unbekannt")
    return _json({"plan": plan.als_json(), "warnungen": planer.warnungen(plan)})


async def geplant_loeschen(request: web.Request) -> web.Response:
    try:
        if not request.app[PLANER].loeschen(request.match_info["id"]):
            return _fehler(404, "Plan unbekannt")
    except PlanNichtOffen:
        return _fehler(409, "Der Befehl wartet schon auf das Gerät")
    return web.Response(status=204)


async def ereignisse(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events: zuerst der aktuelle Stand aller Geräte, danach jede Änderung."""
    registry = request.app[REGISTRY]
    antwort = web.StreamResponse(headers={
        "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })
    await antwort.prepare(request)
    q = registry.abonnieren()
    try:
        for g in registry.geraete.values():
            await _sse(antwort, {"art": "stand", "geraet": g.als_json()})
        while True:
            try:
                ereignis = await asyncio.wait_for(q.get(), SSE_KEEPALIVE)
            except TimeoutError:
                await antwort.write(b": keepalive\n\n")
                continue
            await _sse(antwort, ereignis)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    finally:
        registry.abbestellen(q)
    return antwort


async def _sse(antwort: web.StreamResponse, daten: dict[str, Any]) -> None:
    text = json.dumps(daten, ensure_ascii=False)
    await antwort.write(f"event: {daten['art']}\ndata: {text}\n\n".encode())


async def startseite(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(_web_ordner() / "index.html")


async def manifest(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(_web_ordner() / "manifest.webmanifest",
                            headers={"Content-Type": "application/manifest+json", "Cache-Control": "no-cache"})


async def service_worker(request: web.Request) -> web.StreamResponse:
    # Liegt unter / statt /static/, damit er für die ganze App gilt. no-cache: Updates kommen beim nächsten Start an.
    return web.FileResponse(_web_ordner() / "sw.js",
                            headers={"Content-Type": "text/javascript; charset=utf-8", "Cache-Control": "no-cache"})


async def _cache_regeln(request: web.Request, antwort: web.StreamResponse) -> None:
    # Ohne Cache-Control raten Browser eine Haltbarkeit aus Last-Modified und liefern nach einem Update alte Dateien.
    # Eigene Dateien deshalb immer nachfragen (ETag, meist 304), die versionierten Fremddateien dürfen ewig bleiben.
    # Ausnahme ist das Lucide-Sprite: tools/lucide.py baut es bei jedem neuen Icon neu, unter demselben Pfad.
    pfad = request.path
    if pfad.startswith("/static/vendor/") and not pfad.endswith("/sprite.svg"):
        antwort.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
    elif pfad == "/" or pfad.startswith("/static/"):
        antwort.headers.setdefault("Cache-Control", "no-cache")


def _web_ordner():
    return resources.files("opentemial") / "web"


def app(registry: Registry, presets: PresetSpeicher, einstellungen: Einstellungen,
        planer: Planer | None = None) -> web.Application:
    a = web.Application(client_max_size=64 * 1024)
    a[REGISTRY] = registry
    a[PRESETS] = presets
    a[EINSTELLUNGEN] = einstellungen
    a[PLANER] = planer or Planer(None, registry)
    a.on_response_prepare.append(_cache_regeln)
    r = a.router
    r.add_get("/api/geraete", geraete)
    r.add_get("/api/geraete/{serie}", geraet)
    r.add_post("/api/geraete/{serie}/bruehen", bruehen)
    r.add_post("/api/geraete/{serie}/pause", pause)
    r.add_post("/api/geraete/{serie}/fortsetzen", fortsetzen)
    r.add_post("/api/geraete/{serie}/abbrechen", abbrechen)
    r.add_post("/api/geraete/{serie}/aufguesse-beenden", aufguesse_beenden)
    r.add_post("/api/geraete/{serie}/naechster-aufguss", naechster_aufguss)
    r.add_get("/healthz", healthz)
    r.add_get("/api/info", info)
    r.add_get("/api/grenzen", grenzen)
    r.add_get("/api/presets", presets_liste)
    r.add_post("/api/presets", preset_anlegen)
    r.add_put("/api/presets/{id}", preset_aendern)
    r.add_delete("/api/presets/{id}", preset_loeschen)
    r.add_get("/api/einstellungen", einstellungen_lesen)
    r.add_put("/api/einstellungen", einstellungen_aendern)
    r.add_get("/api/verlauf", verlauf_liste)
    r.add_delete("/api/verlauf/{id}", verlauf_loeschen)
    r.add_get("/api/statistik", statistik)
    r.add_get("/api/wartung", wartung)
    r.add_get("/api/geplant", geplant_liste)
    r.add_post("/api/geplant", geplant_anlegen)
    r.add_put("/api/geplant/{id}", geplant_aendern)
    r.add_delete("/api/geplant/{id}", geplant_loeschen)
    r.add_get("/api/ereignisse", ereignisse)
    r.add_get("/", startseite)
    r.add_get("/manifest.webmanifest", manifest)
    r.add_get("/sw.js", service_worker)
    r.add_static("/static/", str(_web_ordner()), follow_symlinks=False)
    return a
