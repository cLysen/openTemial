import asyncio
import json
import tomllib
from pathlib import Path

import pytest

from conftest import SERIE, bruehstatus, geraetestatus, warten_bis

GUELTIG = {"temperatur": 80, "menge": 300, "ziehzeit": 120, "name": "Grüntee"}


async def _bereit(verbinden, registry, **status):
    fake = await verbinden()
    await fake.schicken(geraetestatus(**status))
    await warten_bis(lambda: SERIE in registry.geraete and registry.geraete[SERIE].geraetestatus is not None)
    return fake


async def test_geraeteliste(api_client, verbinden, registry):
    assert await (await api_client.get("/api/geraete")).json() == []
    await _bereit(verbinden, registry)
    liste = await (await api_client.get("/api/geraete")).json()
    assert [g["serie"] for g in liste] == [SERIE]
    assert liste[0]["verbunden"] and liste[0]["bereit"]


async def test_unbekanntes_geraet(api_client):
    r = await api_client.post("/api/geraete/GIBTSNICHT/bruehen", json=GUELTIG)
    assert r.status == 404


async def test_bruehen_sendet_brewtea(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json=GUELTIG)
    assert r.status == 202
    assert (await r.json())["status"] == "gesendet"
    n = await fake.empfangen()
    assert n["op"] == "brewTea"
    assert (n["content"]["temperature"], n["content"]["volume"], n["content"]["duration"]) == (80, 300, 120)


@pytest.mark.parametrize("aenderung", [{"temperatur": 50}, {"menge": 100}, {"ziehzeit": 0}, {"qrCode": "x"}])
async def test_bruehen_ausserhalb_der_grenzen_sendet_nichts(api_client, verbinden, registry, aenderung):
    fake = await _bereit(verbinden, registry)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json=GUELTIG | aenderung)
    assert r.status == 422
    assert set((await r.json())["felder"]) == set(aenderung)
    await fake.nichts_empfangen()


async def test_bruehen_kein_json(api_client, verbinden, registry):
    await _bereit(verbinden, registry)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", data="x")
    assert r.status == 400


@pytest.mark.parametrize("status,grund", [
    ({"wasteWaterTankFull": True}, "Abwassertank ist voll"),
    ({"enoughFreshWater": False}, "Zu wenig Wasser im Tank"),
    ({"lidClosed": False}, "Deckel ist offen"),
    ({"deviceState": 2}, "Gerät ist beschäftigt (spült)"),
])
async def test_bruehen_mit_hindernis(api_client, verbinden, registry, status, grund):
    fake = await _bereit(verbinden, registry, **status)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json=GUELTIG)
    assert r.status == 409
    assert grund in (await r.json())["gruende"]
    await fake.nichts_empfangen()


async def test_bruehen_im_standby_wartet(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await fake.schliessen()
    await warten_bis(lambda: not registry.geraete[SERIE].verbunden)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json=GUELTIG)
    assert r.status == 202
    assert (await r.json())["status"] == "wartet"


async def test_pause_und_fortsetzen(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry, deviceState=1)
    assert (await api_client.post(f"/api/geraete/{SERIE}/pause")).status == 409
    await fake.schicken(bruehstatus(3))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 3)
    assert (await api_client.post(f"/api/geraete/{SERIE}/pause")).status == 202
    assert (await fake.empfangen())["content"]["action"] == "pause"
    await fake.schicken(bruehstatus(5))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 5)
    assert (await api_client.post(f"/api/geraete/{SERIE}/fortsetzen")).status == 202
    assert (await fake.empfangen())["content"]["action"] == "resume"


async def test_abbrechen(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry, deviceState=1)
    await fake.schicken(bruehstatus(2))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 2)
    anfrage = asyncio.create_task(api_client.post(f"/api/geraete/{SERIE}/abbrechen"))
    assert (await fake.empfangen())["content"]["action"] == "pause"
    await fake.schicken(bruehstatus(5))
    assert (await fake.empfangen())["content"]["action"] == "cancel"
    assert (await anfrage).status == 202


async def test_grenzen(api_client):
    g = await (await api_client.get("/api/grenzen")).json()
    assert g["temperatur"] == {"min": 65, "max": 100, "stufe": 5, "einheit": "°C"}
    assert g["ziehzeit"]["max"] == 900 and g["aufguesse"]["max"] == 6
    assert g["menge"]["min"] == 200 and g["menge"]["max"] == 500


async def _sse_ereignis(antwort):
    art = daten = None
    while True:
        zeile = (await asyncio.wait_for(antwort.content.readline(), 2)).decode().rstrip("\n")
        if zeile.startswith("event: "):
            art = zeile[7:]
        elif zeile.startswith("data: "):
            daten = json.loads(zeile[6:])
        elif zeile == "" and art:
            return art, daten


async def test_live_ereignisse(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    antwort = await api_client.get("/api/ereignisse")
    assert antwort.headers["Content-Type"].startswith("text/event-stream")
    art, daten = await _sse_ereignis(antwort)
    assert art == "stand" and daten["geraet"]["serie"] == SERIE
    await fake.schicken(geraetestatus(lidClosed=False))
    art, daten = await _sse_ereignis(antwort)
    assert art == "geraetestatus"
    assert "Deckel ist offen" in daten["geraet"]["hindernisse"]
    antwort.close()


async def test_healthz(api_client):
    r = await api_client.get("/healthz")
    assert r.status == 200 and await r.json() == {"status": "ok"}


async def test_startseite(api_client):
    r = await api_client.get("/")
    assert r.status == 200
    assert "openTemial" in await r.text()


async def test_bruehen_mit_app_preset_ohne_vorwerk_code(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3, "preset": "app-20021"})
    assert r.status == 202
    c = (await fake.empfangen())["content"]
    assert (c["teaId"], c["qrCode"], c["increments"]) == (-20, None, 1)
    assert (c["temperature"], c["volume"]) == (80, 300)


async def test_bruehen_unbekanntes_preset(api_client, verbinden, registry):
    await _bereit(verbinden, registry)
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "preset": "gibtsnicht"})
    assert r.status == 422


async def _aufguss_fertig(fake, registry, unique_id):
    """Das Gerät meldet den Aufguss fertig, es wird serviert, danach „Erneut aufgießen?“ (phase 8, deviceState 1)."""
    await fake.schicken(_fertig_meldung(unique_id))
    await fake.schicken(geraetestatus(deviceState=1))
    await fake.schicken(bruehstatus(8))


def _fertig_meldung(unique_id):
    from conftest import vom_geraet
    basis = next(d for d in vom_geraet("fernbruehen") if d["op"] == "brewingComplete")
    return basis | {"content": basis["content"] | {"uniqueId": str(unique_id)}}


async def test_runde_zaehlt_selbst_und_schliesst_mit_fertig(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 409
    r = await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 2, "aufwecken": True})
    assert r.status == 202
    erster = (await fake.empfangen())["content"]
    assert erster["preWashTime"] == 10

    await _aufguss_fertig(fake, registry, erster["uniqueId"])
    await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["runde"] == {"name": "Grüntee", "fertig": 1, "gesamt": 2, "beendet": False, "reihe": str(erster["uniqueId"])}
    await fake.nichts_empfangen()                     # nach Aufguss 1 noch kein „Fertig“

    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 202
    zweiter = (await fake.empfangen())["content"]
    assert zweiter["uniqueId"] == erster["uniqueId"] and zweiter["preWashTime"] == 0

    # letzter Aufguss: openTemial beendet „Erneut aufgießen?“ selbst
    await fake.schicken(geraetestatus(deviceState=1))
    await fake.schicken(bruehstatus(3))
    await _aufguss_fertig(fake, registry, erster["uniqueId"])
    n = await fake.empfangen()
    assert n["op"] == "remoteTea" and n["content"]["action"] == "done"
    assert registry.geraete[SERIE].runde.beendet


async def test_doppelte_abschlussmeldung_zaehlt_einmal(api_client, verbinden, registry):
    """Im Betrieb kam `brewingComplete` zweimal kurz hintereinander (2026-12-14, 2026-12-21). Die Runde stand danach
    auf 2 von 2, und openTemial hat „Erneut aufgießen?“ nach dem ersten Aufguss mit „Fertig“ beendet."""
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 2})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(3))
    await fake.schicken(_fertig_meldung(uid))
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
    assert registry.geraete[SERIE].runde.fertig == 1
    assert [(e.aufguss, e.aufguesse) for e in registry.verlauf.liste()] == [(1, 2)]
    await fake.nichts_empfangen()                     # kein „Fertig“

    # Der zweite Aufguss ist ein neuer Vorgang und zählt wieder
    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 202
    await fake.empfangen()
    await fake.schicken(bruehstatus(3))
    await _aufguss_fertig(fake, registry, uid)
    n = await fake.empfangen()
    assert n["op"] == "remoteTea" and n["content"]["action"] == "done"
    assert registry.geraete[SERIE].runde.fertig == 2
    assert [(e.aufguss, e.aufguesse) for e in registry.verlauf.liste()] == [(2, 2), (1, 2)]


async def test_fremde_abschlussmeldung_zaehlt_nicht(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 2})
    await fake.empfangen()
    await _aufguss_fertig(fake, registry, "123")    # z. B. ein Tee, der am Gerät gestartet wurde
    await warten_bis(lambda: registry.geraete[SERIE].reihe_offen)
    assert registry.geraete[SERIE].runde.fertig == 0


async def test_abbruch_beendet_die_runde(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(6))
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].runde.beendet)
    assert not registry.geraete[SERIE].naechster_aufguss_moeglich


async def test_fertig_von_hand(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
    assert (await api_client.post(f"/api/geraete/{SERIE}/aufguesse-beenden")).status == 202
    assert (await fake.empfangen())["content"]["action"] == "done"
    assert registry.geraete[SERIE].runde.beendet


async def test_fortsetzen_mit_vollem_abwassertank_wird_abgelehnt(api_client, verbinden, registry):
    """Das Gerät pausiert selbst, wenn der Abwassertank voll wird, und ignoriert dann „resume“ (2026-11-25)."""
    fake = await _bereit(verbinden, registry, deviceState=1, wasteWaterTankFull=True)
    await fake.schicken(bruehstatus(5))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 5)
    r = await api_client.post(f"/api/geraete/{SERIE}/fortsetzen")
    assert r.status == 409 and "Abwassertank ist voll" in (await r.json())["gruende"]
    await fake.nichts_empfangen()
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["geraeteHindernisse"] == ["Abwassertank ist voll"]



async def test_fertig_am_geraet_beendet_die_runde(api_client, verbinden, registry):
    """„Fertig“ am Gerät statt „Erneut aufgießen“: Das Gerät meldet deviceState 0, die Runde ist vorbei."""
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(2))
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
    await fake.schicken(geraetestatus(deviceState=0))
    await warten_bis(lambda: registry.geraete[SERIE].runde.beendet)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["runde"] == {"name": "Grüntee", "fertig": 1, "gesamt": 3, "beendet": True, "reihe": str(uid)}
    await fake.nichts_empfangen()                     # kein „Fertig“ vom Server nötig


async def _am_geraet_beendet(api_client, fake, registry, **auftrag):
    """Aufguss 1 von 2 fertig, dann beendet das Gerät „Erneut aufgießen?“ selbst (Beenden oder Zeitablauf; im Betrieb
    am 2026-12-05 und 2026-12-21 gut 30 min nach dem Aufguss)."""
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 2, **auftrag})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(3))
    await _aufguss_fertig(fake, registry, uid)
    await fake.schicken(geraetestatus(deviceState=0))
    await warten_bis(lambda: registry.geraete[SERIE].runde.beendet)
    return uid


async def test_naechster_aufguss_nach_ende_am_geraet(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    uid = await _am_geraet_beendet(api_client, fake, registry, ziehzeit=60, ziehzeit_plus=30, aufwecken=True)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["naechsterAufgussMoeglich"] and not g["reiheOffen"]
    await fake.nichts_empfangen()                     # kein „Fertig“, die Reihe am Gerät ist schon zu

    # Start aus der Ruhe: derselbe Einzeltee wie in der offenen Reihe, die Runde läuft wieder
    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 202
    c = (await fake.empfangen())["content"]
    assert (c["uniqueId"], c["duration"], c["preWashTime"]) == (uid, 90, 0)
    assert not registry.geraete[SERIE].runde.beendet
    await fake.schicken(geraetestatus(deviceState=0))
    await fake.schicken(bruehstatus(0))
    await fake.schicken(geraetestatus(deviceState=1))
    await fake.schicken(bruehstatus(3))
    await _aufguss_fertig(fake, registry, uid)
    n = await fake.empfangen()
    assert n["op"] == "remoteTea" and n["content"]["action"] == "done"
    assert [(e.aufguss, e.aufguesse, e.name) for e in registry.verlauf.liste()] == [(2, 2, "Grüntee"), (1, 2, "Grüntee")]
    assert not registry.geraete[SERIE].naechster_aufguss_moeglich


async def test_fertig_nach_ende_am_geraet_sendet_nichts(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await _am_geraet_beendet(api_client, fake, registry)
    assert (await api_client.post(f"/api/geraete/{SERIE}/aufguesse-beenden")).status == 202
    await fake.nichts_empfangen()                     # nur das Angebot ist weg
    assert not registry.geraete[SERIE].naechster_aufguss_moeglich
    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 409


async def test_anderer_tee_beendet_das_angebot(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await _am_geraet_beendet(api_client, fake, registry)
    await fake.schicken(geraetestatus(deviceState=1))     # z. B. am Gerät gestartet: solange er läuft, kein Angebot
    await fake.schicken(bruehstatus(2))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 2)
    assert not registry.geraete[SERIE].naechster_aufguss_moeglich
    await fake.schicken(_fertig_meldung("123"))
    await fake.schicken(geraetestatus(deviceState=0))
    await warten_bis(lambda: len(registry.verlauf.liste()) == 2)
    assert not registry.geraete[SERIE].runde.fortsetzbar
    assert not registry.geraete[SERIE].naechster_aufguss_moeglich


async def test_naechster_aufguss_nach_ende_am_geraet_im_standby(api_client, verbinden, registry):
    """Im Standby wartet der brewTea auf die Verbindung. Die beginnt mit deviceState 0, das ist kein Ende der Runde."""
    fake = await _bereit(verbinden, registry)
    uid = await _am_geraet_beendet(api_client, fake, registry)
    await fake.schliessen()
    await warten_bis(lambda: not registry.geraete[SERIE].verbunden)
    r = await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")
    assert r.status == 202 and (await r.json())["status"] == "wartet"
    fake = await verbinden()
    await fake.schicken(geraetestatus(deviceState=0))
    c = (await fake.empfangen())["content"]
    assert c["uniqueId"] == uid
    assert not registry.geraete[SERIE].runde.beendet


async def test_kurzer_bereitschaftsstatus_beim_naechsten_aufguss(api_client, verbinden, registry):
    """Nach brewTea in der offenen Reihe meldet das Gerät kurz deviceState 0 (Mitschnitt 2026-11-25), das ist kein Ende."""
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(2))
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
    assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 202
    await fake.empfangen()
    await fake.schicken(geraetestatus(deviceState=0))
    await fake.schicken(bruehstatus(0))
    await fake.schicken(geraetestatus(deviceState=1))
    await fake.schicken(bruehstatus(2))
    await warten_bis(lambda: registry.geraete[SERIE].phase == 2)
    assert not registry.geraete[SERIE].runde.beendet
    await _aufguss_fertig(fake, registry, uid)
    await warten_bis(lambda: registry.geraete[SERIE].runde.fertig == 2)
    assert registry.geraete[SERIE].naechster_aufguss_moeglich


async def test_info_mit_version_aus_pyproject(api_client):
    # Die Web-App vergleicht die Version nach jedem Wiederverbinden und bietet bei einer neuen das Neuladen an
    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    info = await (await api_client.get("/api/info")).json()
    assert info["version"] == pyproject["project"]["version"]
    assert "revision" in info
    assert await (await api_client.get("/healthz")).json() == {"status": "ok"}    # ohne Version, ist offen


async def test_pwa_dateien(api_client):
    r = await api_client.get("/manifest.webmanifest")
    assert r.status == 200 and r.headers["Content-Type"].startswith("application/manifest+json")
    m = await r.json(content_type=None)
    assert m["start_url"] == "/" and m["display"] == "standalone"
    for icon in m["icons"]:
        assert (await api_client.get(icon["src"])).status == 200
    r = await api_client.get("/sw.js")
    assert r.status == 200 and r.headers["Content-Type"].startswith("text/javascript")
    assert r.headers["Cache-Control"] == "no-cache"
    import re
    huelle = re.search(r"const HUELLE = \[(.*?)\];", await r.text(), re.S).group(1)
    for pfad in re.findall(r'"(/[^"]*)"', huelle):            # alles, was der Service Worker vorab lädt, muss es geben
        assert (await api_client.get(pfad)).status == 200, pfad
    html = await (await api_client.get("/")).text()
    assert 'rel="manifest"' in html and "apple-touch-icon" in html


async def test_cache_regeln(api_client):
    # Eigene Dateien immer nachfragen, sonst sieht die App nach einem Update alte Stände
    for pfad in ("/", "/static/js/app.js", "/static/css/opentemial.css"):
        assert (await api_client.get(pfad)).headers["Cache-Control"] == "no-cache", pfad
    r = await api_client.get("/static/vendor/bootstrap-5.3.8/bootstrap.min.css")
    assert "immutable" in r.headers["Cache-Control"]
    # Das Sprite wächst mit neuen Icons unter demselben Pfad
    assert (await api_client.get("/static/vendor/lucide-1.53.0/sprite.svg")).headers["Cache-Control"] == "no-cache"
    assert "Cache-Control" not in (await api_client.get("/api/presets")).headers


async def test_naechster_aufguss_zieht_laenger(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen",
                          json={**GUELTIG, "ziehzeit": 60, "aufguesse": 3, "ziehzeit_plus": 30, "aufwecken": True})
    erster = (await fake.empfangen())["content"]
    assert erster["duration"] == 60
    for n, erwartet in ((1, 90), (2, 120)):
        await fake.schicken(bruehstatus(3))
        await _aufguss_fertig(fake, registry, erster["uniqueId"])
        await warten_bis(lambda: registry.geraete[SERIE].naechster_aufguss_moeglich)
        assert (await api_client.post(f"/api/geraete/{SERIE}/naechster-aufguss")).status == 202
        c = (await fake.empfangen())["content"]
        assert (c["duration"], c["preWashTime"], c["uniqueId"]) == (erwartet, 0, erster["uniqueId"])
        await fake.schicken(geraetestatus(deviceState=1))
    assert registry.geraete[SERIE].runde.auftrag.ziehzeit == 60       # die Runde behält die Vorgabe


async def test_wartung_wird_erfasst(api_client, verbinden, registry):
    """Kurzspülung (deviceState 2) und Restentleerung (5) wie am Gerät am 2026-11-28: nur der Zustand wechselt."""
    fake = await _bereit(verbinden, registry)
    await fake.schicken(geraetestatus(deviceState=2))
    await warten_bis(lambda: registry.geraete[SERIE].wartung is not None)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["zustand"] == "kurzspuelung" and g["wartung"]["art"] == "kurzspuelung"
    assert "Gerät ist beschäftigt (spült)" in g["hindernisse"]
    await fake.schicken(geraetestatus(deviceState=0))
    await fake.schicken(geraetestatus(deviceState=5, enoughFreshWater=False))
    await fake.schicken(geraetestatus(deviceState=0))
    await warten_bis(lambda: len(registry.verlauf.wartungen()["eintraege"]) == 2)
    w = await (await api_client.get("/api/wartung")).json()
    assert set(w["letzte"]) == {"kurzspuelung", "restentleerung"}
    assert [e["art"] for e in w["eintraege"]] == ["restentleerung", "kurzspuelung"]
    assert (await (await api_client.get(f"/api/geraete/{SERIE}")).json())["wartung"] is None


async def test_wartung_nach_neustart(api_client, verbinden, registry):
    """Nach dem Einschalten verlangt das Gerät eine Kurzspülung oder Reinigung und meldet dabei deviceState 6
    (2026-11-29). Das ist kein Abbruch, sondern eine Wartung."""
    fake = await _bereit(verbinden, registry)
    await fake.schicken(geraetestatus(deviceState=6))
    await warten_bis(lambda: registry.geraete[SERIE].wartung is not None)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["zustand"] == "neustart" and g["wartung"]["art"] == "neustart"
    assert "Gerät ist beschäftigt (Wartung nach Neustart)" in g["hindernisse"]
    await fake.schicken(geraetestatus(deviceState=0))
    await warten_bis(lambda: len(registry.verlauf.wartungen()["eintraege"]) == 1)
    assert set((await (await api_client.get("/api/wartung")).json())["letzte"]) == {"neustart"}


async def test_empfehlungen_und_fehlernummer(api_client, verbinden, registry):
    await _bereit(verbinden, registry, descaling=1, filterChange=2, cleaningShort=0, errorNumber=334)
    g = await (await api_client.get(f"/api/geraete/{SERIE}")).json()
    assert g["empfehlungen"] == [{"art": "entkalken", "stufe": 1}, {"art": "filter", "stufe": 2}]
    assert "Gerätefehler 334" in g["geraeteHindernisse"]
