import json
import time

import pytest

from conftest import SERIE, geraetestatus, vom_geraet, warten_bis
from opentemial import geraet as geraet_modul
from opentemial import planer as planer_modul
from opentemial.planer import Planer

WERTE = {"temperatur": 95, "menge": 500, "ziehzeit": 120, "aufguesse": 2, "name": "Schwarztee", "farbe": "#9f3122"}


def _plan(**aenderung):
    return {"serie": SERIE, "zeit": int(time.time()) + 3600} | WERTE | aenderung


async def _bereit(verbinden, registry, **status):
    fake = await verbinden()
    await fake.schicken(geraetestatus(**status))
    await warten_bis(lambda: SERIE in registry.geraete and registry.geraete[SERIE].geraetestatus is not None)
    return fake


async def _anlegen(api_client, **aenderung):
    r = await api_client.post("/api/geplant", json=_plan(**aenderung))
    assert r.status == 201, await r.text()
    return await r.json()


async def test_anlegen_und_liste(api_client, verbinden, registry):
    await _bereit(verbinden, registry)
    antwort = await _anlegen(api_client, preset="app-20026")
    assert antwort["warnungen"] == []
    plan = antwort["plan"]
    assert plan["status"] == "geplant" and plan["preset"] == "app-20026"
    assert plan["parameter"]["temperatur"] == 95 and "eindeutige_id" not in plan["parameter"]
    liste = await (await api_client.get("/api/geplant")).json()
    assert [pl["id"] for pl in liste] == [plan["id"]]


@pytest.mark.parametrize("aenderung,feld", [
    ({"zeit": int(time.time()) - 10}, "zeit"),
    ({"zeit": int(time.time()) + 8 * 24 * 3600}, "zeit"),
    ({"zeit": "morgen"}, "zeit"),
    ({"temperatur": 50}, "temperatur"),
    ({"startInSeconds": 10}, "startInSeconds"),
    ({"serie": "GIBTSNICHT"}, "serie"),
    ({"preset": "gibts-nicht"}, "preset"),
])
async def test_anlegen_ungueltig(api_client, verbinden, registry, aenderung, feld):
    await _bereit(verbinden, registry)
    r = await api_client.post("/api/geplant", json=_plan(**aenderung))
    assert r.status == 422
    assert feld in (await r.json())["felder"]
    assert await (await api_client.get("/api/geplant")).json() == []


async def test_warnungen_beim_einplanen(api_client, verbinden, registry):
    await _bereit(verbinden, registry, wasteWaterTankFull=True, lidClosed=False)
    erster = await _anlegen(api_client)
    assert set(erster["warnungen"]) == {"Abwassertank ist voll", "Deckel ist offen"}
    zweiter = await _anlegen(api_client, zeit=erster["plan"]["zeit"] + 600)
    assert any("ist schon „Schwarztee“ geplant" in w for w in zweiter["warnungen"])


async def test_warnung_ohne_kontakt(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await fake.schliessen()
    await warten_bis(lambda: not registry.geraete[SERIE].verbunden)
    registry.geraete[SERIE].letzter_kontakt = time.time() - 3 * 3600
    antwort = await _anlegen(api_client)
    assert "Gerät hat sich seit 3 h nicht gemeldet" in antwort["warnungen"]


async def test_faellig_und_bereit_sendet_brewtea(api_client, verbinden, registry, planer):
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client))["plan"]
    await planer.faellige_ausfuehren(plan["zeit"] - 1)
    await fake.nichts_empfangen()
    await planer.faellige_ausfuehren(plan["zeit"])
    n = await fake.empfangen()
    assert n["op"] == "brewTea"
    assert (n["content"]["temperature"], n["content"]["volume"], n["content"]["duration"]) == (95, 500, 120)
    await warten_bis(lambda: planer.plaene[plan["id"]].status == "gestartet")
    assert registry.geraete[SERIE].runde.gesamt == 2
    await planer.faellige_ausfuehren(plan["zeit"] + 5)      # nur einmal senden
    await fake.nichts_empfangen()


async def test_ergebnis_ueber_die_reihe(api_client, verbinden, registry, planer):
    """Der Plan merkt sich die uniqueId des Auftrags. Darüber zeigt /api/geplant, wie viele Aufgüsse laut Verlauf
    fertig sind und ob abgebrochen wurde, und die Web-App erkennt die laufende Teerunde."""
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client, aufguesse=1))["plan"]
    await planer.faellige_ausfuehren(plan["zeit"])
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await warten_bis(lambda: planer.plaene[plan["id"]].status == "gestartet")
    eintrag = (await (await api_client.get("/api/geplant")).json())[0]
    assert eintrag["reihe"] == str(uid) and eintrag["ergebnis"] is None
    assert registry.geraete[SERIE].runde.als_json()["reihe"] == str(uid)

    basis = next(d for d in vom_geraet("fernbruehen") if d["op"] == "brewingComplete")
    await fake.schicken(basis | {"content": basis["content"] | {"uniqueId": str(uid)}})
    await warten_bis(lambda: registry.verlauf.reihen([str(uid)]))
    eintrag = (await (await api_client.get("/api/geplant")).json())[0]
    assert eintrag["ergebnis"] == {"aufguesse": 1, "abgebrochen": False}


async def test_faellig_aber_nicht_bereit(api_client, verbinden, registry, planer):
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client))["plan"]
    await fake.schicken(geraetestatus(enoughFreshWater=False))
    await warten_bis(lambda: registry.geraete[SERIE].geraetestatus["enoughFreshWater"] is False)
    await planer.faellige_ausfuehren(plan["zeit"])
    await fake.nichts_empfangen()
    pl = planer.plaene[plan["id"]]
    assert pl.status == "nicht_gestartet" and pl.gruende == ["Zu wenig Wasser im Tank"]


async def test_faellig_im_standby(api_client, verbinden, registry, planer):
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client))["plan"]
    await fake.schliessen()
    await warten_bis(lambda: not registry.geraete[SERIE].verbunden)
    await planer.faellige_ausfuehren(plan["zeit"])
    assert planer.plaene[plan["id"]].status == "sendet"
    r = await api_client.delete(f"/api/geplant/{plan['id']}")
    assert r.status == 409
    fake = await verbinden()
    await fake.schicken(geraetestatus())
    assert (await fake.empfangen())["op"] == "brewTea"
    await warten_bis(lambda: planer.plaene[plan["id"]].status == "gestartet")


async def test_standby_ohne_kontakt_verfaellt(api_client, verbinden, registry, planer, monkeypatch):
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client))["plan"]
    await fake.schliessen()
    await warten_bis(lambda: not registry.geraete[SERIE].verbunden)
    await planer.faellige_ausfuehren(plan["zeit"])
    monkeypatch.setattr(geraet_modul, "WARTEZEIT_STANDBY", -1.0)
    registry.geraete[SERIE].abgelaufene_verwerfen()
    await warten_bis(lambda: planer.plaene[plan["id"]].status == "nicht_gestartet")
    assert planer.plaene[plan["id"]].gruende == ["Gerät hat sich nicht rechtzeitig gemeldet"]


async def test_zu_spaet_wird_nicht_nachgeholt(api_client, verbinden, registry, planer):
    fake = await _bereit(verbinden, registry)
    plan = (await _anlegen(api_client))["plan"]
    await planer.faellige_ausfuehren(plan["zeit"] + planer_modul.NACHHOLFRIST + 1)
    await fake.nichts_empfangen()
    assert planer.plaene[plan["id"]].gruende == ["Server war zur geplanten Zeit nicht erreichbar"]


async def test_aendern_und_loeschen(api_client, verbinden, registry, planer):
    await _bereit(verbinden, registry, wasteWaterTankFull=True)
    plan = (await _anlegen(api_client))["plan"]
    r = await api_client.put(f"/api/geplant/{plan['id']}", json=_plan(menge=300, zeit=plan["zeit"] + 60))
    assert r.status == 200
    antwort = await r.json()
    assert antwort["plan"]["parameter"]["menge"] == 300 and antwort["plan"]["zeit"] == plan["zeit"] + 60
    assert antwort["warnungen"] == ["Abwassertank ist voll"]      # der Plan stört sich nicht selbst
    assert (await api_client.put("/api/geplant/gibtsnicht", json=_plan())).status == 404
    assert (await api_client.put(f"/api/geplant/{plan['id']}", json=_plan(menge=100))).status == 422

    await planer.faellige_ausfuehren(antwort["plan"]["zeit"])         # Abwassertank voll: nicht gestartet
    assert (await api_client.put(f"/api/geplant/{plan['id']}", json=_plan())).status == 409
    assert (await api_client.delete(f"/api/geplant/{plan['id']}")).status == 204
    assert (await api_client.delete(f"/api/geplant/{plan['id']}")).status == 404


async def test_speichern_neu_laden_und_neustart(tmp_path, verbinden, registry):
    await _bereit(verbinden, registry)
    datei = tmp_path / "plaene" / "geplant.json"
    jetzt = time.time()
    planer = Planer(datei, registry, uhr=lambda: jetzt)
    plan = planer.anlegen(_plan(zeit=int(jetzt) + 120))
    assert datei.stat().st_mode & 0o777 == 0o600
    spaeter = Planer(datei, registry, uhr=lambda: jetzt + 3600)
    assert spaeter.plaene[plan.id].parameter == plan.parameter
    await spaeter.faellige_ausfuehren()
    assert spaeter.plaene[plan.id].status == "nicht_gestartet"
    assert json.loads(datei.read_text())["plaene"][0]["status"] == "nicht_gestartet"


async def test_sendet_beim_neustart(tmp_path, verbinden, registry):
    await _bereit(verbinden, registry)
    datei = tmp_path / "geplant.json"
    planer = Planer(datei, registry)
    plan = planer.anlegen(_plan())
    plan.status = "sendet"
    planer._schreiben()
    assert Planer(datei, registry).plaene[plan.id].status == "nicht_gestartet"


async def test_unbekanntes_feld_wird_uebersprungen(tmp_path, verbinden, registry):
    """Ein Feld aus einer neueren Version verwirft nicht den ganzen Plan."""
    await _bereit(verbinden, registry)
    datei = tmp_path / "geplant.json"
    plan = Planer(datei, registry).anlegen(_plan())
    daten = json.loads(datei.read_text())
    daten["plaene"][0]["kuenftigesFeld"] = 1
    datei.write_text(json.dumps(daten))
    assert Planer(datei, registry).plaene[plan.id].parameter == plan.parameter


async def test_hoechstens_zehn_erledigte(verbinden, registry):
    await _bereit(verbinden, registry, lidClosed=False)
    jetzt = time.time()
    planer = Planer(None, registry, uhr=lambda: jetzt)
    for i in range(12):
        planer.anlegen(_plan(zeit=int(jetzt) + 120 + i))
    await planer.faellige_ausfuehren(jetzt + 200)
    assert len(planer.plaene) == planer_modul.MAX_ERLEDIGT
    assert all(pl.status == "nicht_gestartet" for pl in planer.plaene.values())


async def test_sse_meldet_aenderungen(api_client, verbinden, registry):
    await _bereit(verbinden, registry)
    q = registry.abonnieren()
    plan = (await _anlegen(api_client))["plan"]
    ereignis = q.get_nowait()
    assert ereignis["art"] == "geplant" and ereignis["geplant"][0]["id"] == plan["id"]
