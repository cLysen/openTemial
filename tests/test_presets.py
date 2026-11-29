import json

import pytest

from opentemial import presets as presets_modul
from opentemial.presets import APP_PRESETS, PresetSpeicher

EIGENES = {"name": "Oolong", "temperatur": 90, "menge": 250, "ziehzeit": 180, "farbe": "#aa7744"}


def test_app_presets_aus_der_vorwerk_liste():
    assert len(APP_PRESETS) == 9
    schwarz = APP_PRESETS["app-20026"]
    assert (schwarz.name, schwarz.ziehzeit, schwarz.temperatur, schwarz.aufguesse, schwarz.menge) == \
        ("Schwarztee", 120, 95, 2, 500)
    assert APP_PRESETS["app-20020"].ziehzeit == 600          # Früchtetee 10 min
    assert APP_PRESETS["app-20024"].aufguesse == 6           # Pu-Erh
    # Aufwecken laut Symbol im PDF (je Sorte, in beiden Spalten gleich)
    assert {pr.name for pr in APP_PRESETS.values() if pr.aufwecken} == {"Gelbtee", "Grüntee", "Oolongtee", "Pu-Erh-Tee"}
    assert all(len(pr.name) <= 10 and pr.quelle == "app" for pr in APP_PRESETS.values())
    assert "qr_code" not in schwarz.als_json()               # keine Vorwerk-Codes


def test_erster_start_ohne_eigene_presets(tmp_path):
    s = PresetSpeicher(tmp_path / "daten" / "presets.json")
    assert s.liste() == []


def test_alte_standard_presets_werden_entfernt(tmp_path):
    datei = tmp_path / "presets.json"
    datei.write_text(json.dumps({"presets": [
        {"id": str(i), "name": n, "temperatur": t, "menge": m, "ziehzeit": z, "farbe": "#000000"}
        for i, (n, t, m, z) in enumerate(presets_modul.ALTE_STANDARD)]}))
    assert PresetSpeicher(datei).liste() == []
    assert json.loads(datei.read_text())["presets"] == []


def test_speichern_und_neu_laden(tmp_path):
    datei = tmp_path / "presets.json"
    s = PresetSpeicher(datei)
    pr = s.anlegen(EIGENES | {"aufguesse": 3, "aufwecken": True, "ziehzeit_plus": 30})
    neu = PresetSpeicher(datei)
    assert neu.presets[pr.id] == pr
    assert neu.presets[pr.id].aufguesse == 3 and neu.presets[pr.id].aufwecken
    assert neu.presets[pr.id].ziehzeit_plus == 30


def test_kaputte_eintraege_werden_uebersprungen(tmp_path):
    datei = tmp_path / "presets.json"
    datei.write_text(json.dumps({"presets": [
        {"id": "a", "name": "Gut", "temperatur": 80, "menge": 300, "ziehzeit": 60, "farbe": "#000000"},
        {"id": "b", "name": "Zu kalt", "temperatur": 50, "menge": 300, "ziehzeit": 60, "farbe": "#000000"},
        {"name": "ohne id", "temperatur": 80, "menge": 300, "ziehzeit": 60, "farbe": "#000000"},
    ]}))
    assert [pr.id for pr in PresetSpeicher(datei).liste()] == ["a"]


async def test_api_presets(api_client):
    liste = await (await api_client.get("/api/presets")).json()
    assert len(liste) == 9 and all(p["quelle"] == "app" for p in liste)

    r = await api_client.post("/api/presets", json=EIGENES)
    assert r.status == 201
    pr = await r.json()
    assert pr["quelle"] == "eigen"
    liste = await (await api_client.get("/api/presets")).json()
    assert liste[0]["id"] == pr["id"]                         # eigene zuerst

    r = await api_client.put(f"/api/presets/{pr['id']}", json=EIGENES | {"temperatur": 85})
    assert r.status == 200 and (await r.json())["temperatur"] == 85

    assert (await api_client.delete(f"/api/presets/{pr['id']}")).status == 204
    assert (await api_client.delete(f"/api/presets/{pr['id']}")).status == 404
    assert (await api_client.put("/api/presets/gibtsnicht", json=EIGENES)).status == 404


async def test_app_presets_sind_fest(api_client):
    assert (await api_client.put("/api/presets/app-20026", json=EIGENES)).status == 403
    assert (await api_client.delete("/api/presets/app-20026")).status == 403


async def test_app_presets_einzeln_ausblenden(api_client):
    assert (await (await api_client.get("/api/einstellungen")).json()) == {"appPresetsAus": []}
    r = await api_client.put("/api/einstellungen", json={"appPresetsAus": ["app-20026", "app-20020"]})
    assert r.status == 200
    ids = [p["id"] for p in await (await api_client.get("/api/presets")).json()]
    assert len(ids) == 7 and "app-20026" not in ids
    alle = await (await api_client.get("/api/presets?alle=1")).json()
    assert len(alle) == 9 and [p["sichtbar"] for p in alle if p["id"] == "app-20026"] == [False]
    assert (await api_client.put("/api/einstellungen", json={"appPresetsAus": ["gibtsnicht"]})).status == 422
    assert (await api_client.put("/api/einstellungen", json={"appPresetsAus": "app-20026"})).status == 422
    assert (await api_client.put("/api/einstellungen", json={"unbekannt": 1})).status == 422


def test_alte_einstellung_alle_aus(tmp_path):
    from opentemial.presets import Einstellungen
    (tmp_path / "e.json").write_text('{"appPresetsAnzeigen": false}')
    assert len(Einstellungen(tmp_path / "e.json").werte["appPresetsAus"]) == 9


@pytest.mark.parametrize("daten", [
    {"temperatur": 80, "menge": 300, "ziehzeit": 60},                       # Name fehlt
    {"name": "Kalt", "temperatur": 50, "menge": 300, "ziehzeit": 60},       # Firmware-Absturz
    {"name": "x", "temperatur": 80, "menge": 300, "ziehzeit": 60, "id": "fremd"},
    {"name": "x", "temperatur": 80, "menge": 300, "ziehzeit": 60, "aufguss": 1},
    [1, 2],
])
async def test_api_preset_ungueltig(api_client, daten):
    r = await api_client.post("/api/presets", json=daten)
    assert r.status == 422


async def test_api_preset_kein_json(api_client):
    assert (await api_client.post("/api/presets", data="x")).status == 400


def test_datei_einer_neueren_version(tmp_path, caplog):
    datei = tmp_path / "presets.json"
    datei.write_text(json.dumps({"version": 2, "presets": [EIGENES | {"id": "eigen-1"}]}), encoding="utf-8")
    s = PresetSpeicher(datei)
    assert "neueren openTemial-Version" in caplog.text
    assert [pr.name for pr in s.liste()] == ["Oolong"]          # lesbares wird trotzdem übernommen
