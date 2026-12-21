import datetime as dt
import sqlite3

from conftest import SERIE, bruehstatus, geraetestatus, vom_geraet, warten_bis
from opentemial.verlauf import Eintrag, Verlauf

GUELTIG = {"temperatur": 80, "menge": 300, "ziehzeit": 120, "name": "Grüntee", "farbe": "#c3d500"}


def _eintrag(**werte) -> Eintrag:
    basis = dict(serie=SERIE, quelle="app", name="Grüntee", farbe="#c3d500", tee_id=-20, temperatur=80, menge=300,
                 ziehzeit=120)
    return Eintrag(**(basis | werte))


def test_eintragen_und_nachladen(tmp_path):
    v = Verlauf(tmp_path / "verlauf.sqlite3")
    for i in range(5):
        v.eintragen(_eintrag(aufguss=i + 1, aufguesse=5))
    neueste = v.liste(anzahl=2)
    assert [e.aufguss for e in neueste] == [5, 4]
    assert [e.aufguss for e in v.liste(vor=neueste[-1].id, anzahl=10)] == [3, 2, 1]
    v.schliessen()
    assert len(Verlauf(tmp_path / "verlauf.sqlite3").liste()) == 5          # bleibt nach Neustart
    assert (tmp_path / "verlauf.sqlite3").stat().st_mode & 0o777 == 0o600   # enthält die Seriennummer


def test_loeschen():
    v = Verlauf()
    e = v.eintragen(_eintrag())
    assert v.loeschen(e.id) and not v.loeschen(e.id)
    assert v.liste() == []


def test_statistik():
    v = Verlauf()
    jetzt = dt.datetime(2026, 11, 27, 12, 0).timestamp()
    gestern = jetzt - 86400
    v.eintragen(_eintrag(zeit=jetzt - 60))
    v.eintragen(_eintrag(zeit=jetzt - 30, menge=500))
    v.eintragen(_eintrag(zeit=gestern, quelle="geraet", name=None, farbe=None))
    v.eintragen(_eintrag(zeit=jetzt - 20 * 86400, name="Schwarztee", farbe="#9f3122"))
    v.eintragen(_eintrag(zeit=jetzt, abgebrochen=True))                     # zählt nicht
    s = v.statistik(jetzt)
    assert s["gesamt"]["anzahl"] == 4 and s["gesamt"]["ml"] == 1400
    assert s["heute"] == {"anzahl": 2, "ml": 800}
    assert s["woche"] == 3
    assert len(s["tage"]) == 14 and s["tage"][-1]["datum"] == "2026-11-27" and s["tage"][-2]["anzahl"] == 1
    assert [(x["name"], x["anzahl"]) for x in s["sorten"]][0] == ("Grüntee", 2)
    assert {x["name"] for x in s["sorten"]} == {"Grüntee", None, "Schwarztee"}


def _fertig(unique_id=None, **inhalt):
    basis = next(d for d in vom_geraet("fernbruehen") if d["op"] == "brewingComplete")
    c = basis["content"] | inhalt
    if unique_id is not None:
        c["uniqueId"] = str(unique_id)
    else:
        c.pop("uniqueId", None)
    return basis | {"content": c}


async def _bereit(verbinden, registry):
    fake = await verbinden()
    await fake.schicken(geraetestatus())
    await warten_bis(lambda: SERIE in registry.geraete and registry.geraete[SERIE].geraetestatus is not None)
    return fake


async def _verlauf(api_client):
    return (await (await api_client.get("/api/verlauf")).json())["eintraege"]


async def test_aufguesse_einer_runde_im_verlauf(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 2, "aufwecken": True})
    c = (await fake.empfangen())["content"]
    await fake.schicken(_fertig(c["uniqueId"], temperature=80, volume=300, duration=120, preWashTime=78))
    await warten_bis(lambda: registry.geraete[SERIE].runde.fertig == 1)
    [e] = await _verlauf(api_client)
    assert (e["quelle"], e["name"], e["farbe"], e["aufguss"], e["aufguesse"]) == ("app", "Grüntee", "#c3d500", 1, 2)
    assert (e["temperatur"], e["menge"], e["ziehzeit"], e["aufwecken"], e["abgebrochen"]) == (80, 300, 120, True, False)
    assert "serie" not in e
    await fake.schicken(bruehstatus(3))         # der zweite Aufguss läuft, sonst wäre es eine Wiederholung
    await fake.schicken(_fertig(c["uniqueId"]))
    await warten_bis(lambda: registry.geraete[SERIE].runde.fertig == 2)
    assert [e["aufguss"] for e in await _verlauf(api_client)] == [2, 1]


async def test_tee_vom_geraet_und_per_vorwerk_code(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await fake.schicken(_fertig(None, teaId=-20, temperature=70, volume=250, duration=120))   # am Gerät eingestellt
    await fake.schicken(bruehstatus(0))
    await fake.schicken(_fertig(2520993764, teaId=20026, increment=1, increments=2))          # Schwarztee-Code
    await warten_bis(lambda: len(registry.verlauf.liste()) == 2)
    qr, manuell = await _verlauf(api_client)
    assert (manuell["quelle"], manuell["name"], manuell["menge"], manuell["reihe"]) == ("geraet", None, 250, None)
    assert (qr["quelle"], qr["name"], qr["farbe"], qr["aufguss"], qr["aufguesse"]) == ("qr", "Schwarztee", "#9f3122", 2, 2)


async def test_abbruch_im_verlauf(api_client, verbinden, registry):
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "aufguesse": 3})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(0))
    await fake.schicken(bruehstatus(6))
    await fake.schicken(_fertig(uid))
    await warten_bis(lambda: registry.geraete[SERIE].runde.beendet)
    [e] = await _verlauf(api_client)
    assert e["abgebrochen"] and e["aufguss"] == 1
    # der nächste Tee ist wieder ein normaler
    await fake.schicken(bruehstatus(0))
    await fake.schicken(_fertig(None))
    await warten_bis(lambda: len(registry.verlauf.liste()) == 2)
    assert not (await _verlauf(api_client))[0]["abgebrochen"]


async def test_api_verlauf_seiten_und_loeschen(api_client, registry):
    for i in range(3):
        registry.verlauf.eintragen(_eintrag(aufguss=i + 1, aufguesse=3))
    r = await (await api_client.get("/api/verlauf?anzahl=2")).json()
    assert [e["aufguss"] for e in r["eintraege"]] == [3, 2] and r["mehr"]
    r = await (await api_client.get(f"/api/verlauf?vor={r['eintraege'][-1]['id']}")).json()
    assert [e["aufguss"] for e in r["eintraege"]] == [1] and not r["mehr"]
    assert (await api_client.get("/api/verlauf?vor=x")).status == 400
    id = r["eintraege"][0]["id"]
    assert (await api_client.delete(f"/api/verlauf/{id}")).status == 204
    assert (await api_client.delete(f"/api/verlauf/{id}")).status == 404
    assert (await api_client.delete("/api/verlauf/abc")).status == 404
    s = await (await api_client.get("/api/statistik")).json()
    assert s["gesamt"]["anzahl"] == 2 and len(s["tage"]) == 14


async def test_ziehen_vorzeitig_beendet(api_client, verbinden, registry):
    """Abbruch während des Ziehens: Das Gerät beendet nur das Ziehen und meldet brewingComplete mit der geplanten
    Dauer (Test 2026-11-28). Im Verlauf steht die tatsächlich gezogene Zeit, kein Abbruch."""
    fake = await _bereit(verbinden, registry)
    await api_client.post(f"/api/geraete/{SERIE}/bruehen", json={**GUELTIG, "ziehzeit": 30})
    uid = (await fake.empfangen())["content"]["uniqueId"]
    await fake.schicken(bruehstatus(0))
    zieht = bruehstatus(2)
    zieht["content"] |= {"currentTimeBrewing": 0}
    await fake.schicken(zieht)
    await warten_bis(lambda: registry.geraete[SERIE].phase == 2)
    assert not (await (await api_client.get(f"/api/geraete/{SERIE}")).json())["ziehenBegonnen"]
    zieht = bruehstatus(3)
    zieht["content"] |= {"currentTimeBrewing": 5}
    await fake.schicken(zieht)
    await warten_bis(lambda: registry.geraete[SERIE].phase == 3)
    assert (await (await api_client.get(f"/api/geraete/{SERIE}")).json())["ziehenBegonnen"]
    pause = bruehstatus(5)
    pause["content"] |= {"currentTimeBrewing": 10}
    await fake.schicken(pause)
    await warten_bis(lambda: registry.geraete[SERIE].phase == 5)
    assert registry.geraete[SERIE].ziehen_begonnen
    await fake.schicken(_fertig(uid, duration=30))
    await warten_bis(lambda: len(registry.verlauf.liste()) == 1)
    [e] = await _verlauf(api_client)
    assert e["ziehzeit"] == 10 and not e["abgebrochen"]


def test_schemaversion(tmp_path, caplog):
    datei = tmp_path / "verlauf.sqlite3"
    Verlauf(datei).schliessen()
    assert sqlite3.connect(datei).execute("PRAGMA user_version").fetchone()[0] == 1
    # Datenbank einer neueren Version (z. B. nach der Rückkehr zu einer älteren): Warnung, Version bleibt
    db = sqlite3.connect(datei)
    db.execute("PRAGMA user_version = 7")
    db.commit()
    db.close()
    Verlauf(datei).schliessen()
    assert "neueren openTemial-Version" in caplog.text
    assert sqlite3.connect(datei).execute("PRAGMA user_version").fetchone()[0] == 7
