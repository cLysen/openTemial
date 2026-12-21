import asyncio
import base64
import os

import pytest

from opentemial import geraet as geraet_modul
from opentemial import protokoll as p

from conftest import SERIE, bruehstatus, geraetestatus, vom_geraet, warten_bis


async def test_handshake_header_in_exakter_schreibweise(geraete_client):
    """Das Gerät liest Header case-sensitiv (docs/protokoll.md). Prüfung auf Byte-Ebene."""
    server = geraete_client.server
    reader, writer = await asyncio.open_connection(server.host, server.port)
    schluessel = base64.b64encode(os.urandom(16)).decode()
    writer.write((f"GET /?deviceId={SERIE} HTTP/1.1\r\nConnection: Upgrade\r\nHost: x:8765\r\n"
                  f"Sec-WebSocket-Key: {schluessel}\r\nSec-WebSocket-Version: 13\r\n"
                  "User-Agent: HTTP-Client\r\nUpgrade: websocket\r\n\r\n").encode())
    await writer.drain()
    kopf = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
    writer.close()
    assert kopf.startswith(b"HTTP/1.1 101 ")
    zeilen = kopf.split(b"\r\n")
    assert b"Upgrade: websocket" in zeilen
    assert b"Connection: Upgrade" in zeilen
    assert any(z.startswith(b"Sec-WebSocket-Accept: ") for z in zeilen)


async def test_ohne_device_id_abgelehnt(geraete_client):
    r = await geraete_client.get("/")
    assert r.status == 400
    r = await geraete_client.get("/?deviceId=../../x")
    assert r.status == 400


async def test_bind_wird_beantwortet(verbinden, registry):
    fake = await verbinden()
    bind = vom_geraet("erstverbindung")[0]
    assert bind["op"] == "bind"
    await fake.schicken(bind)
    antwort = await fake.empfangen()
    assert antwort["op"] == "bindingStatus"
    assert antwort["receiverId"] == f"device://{SERIE}"
    assert antwort["content"]["state"] == "BOUND"
    assert antwort["content"]["code"] == bind["content"]["code"]


async def test_erstverbindung_abspielen(verbinden, registry):
    fake = await verbinden()
    await fake.abspielen(vom_geraet("erstverbindung"))
    await warten_bis(lambda: SERIE in registry.geraete and registry.geraete[SERIE].geraetestatus is not None)
    g = registry.geraete[SERIE]
    assert g.verbunden
    assert g.hindernisse() == []
    assert g.als_json()["software"] == "4.6.4"
    await fake.schliessen()
    await warten_bis(lambda: not g.verbunden)


async def test_kaputte_nachrichten_beenden_die_verbindung_nicht(verbinden, registry):
    fake = await verbinden()
    for muell in ["kein json", "[]", '{"op": 5}', '{"op": "deviceStatus", "content": "x"}', '{"op": "neu"}']:
        await fake.schicken(muell)
    await fake.schicken(vom_geraet("erstverbindung")[0])
    assert (await fake.empfangen())["op"] == "bindingStatus"


async def test_standby_befehl_wartet_auf_naechste_verbindung(verbinden, registry):
    g = registry.geraet(SERIE)
    erledigt = await g.senden(p.OP_BRUEHEN, {"x": 1})
    assert not erledigt.done()
    assert g.als_json()["wartendeBefehle"] == 1

    # Poll im Standby: deviceStatus, nach ca. 2 s messageCountRequest
    fake = await verbinden()
    await fake.abspielen(vom_geraet("standby-polls")[:2])
    n = await fake.empfangen()
    assert n["op"] == "brewTea" and n["content"] == {"x": 1}
    await asyncio.wait_for(erledigt, 1)
    assert g.als_json()["wartendeBefehle"] == 0


async def test_standby_befehl_verfaellt(registry, monkeypatch, verbinden):
    monkeypatch.setattr(geraet_modul, "WARTEZEIT_STANDBY", 0.0)
    g = registry.geraet(SERIE)
    erledigt = await g.senden(p.OP_BRUEHEN, {"x": 1})
    await asyncio.sleep(0.01)
    g.abgelaufene_verwerfen()
    with pytest.raises(TimeoutError):
        await erledigt
    fake = await verbinden()
    await fake.abspielen(vom_geraet("standby-polls")[:2])
    await fake.nichts_empfangen()


async def test_halboffene_alte_verbindung(verbinden, registry):
    """Nach einem Absturz verbindet sich das Gerät neu, während die alte Verbindung noch offen ist."""
    alt = await verbinden()
    await alt.schicken(geraetestatus())
    neu = await verbinden()
    await neu.schicken(geraetestatus())
    await warten_bis(lambda: registry.geraete[SERIE].verbunden)
    await alt.schliessen()
    await asyncio.sleep(0.05)
    g = registry.geraete[SERIE]
    assert g.verbunden
    erledigt = await g.senden(p.OP_BRUEHEN, {"x": 2})
    assert (await neu.empfangen())["content"] == {"x": 2}
    assert erledigt.done()


async def _bruehend(verbinden, registry, phase=2):
    fake = await verbinden()
    await fake.schicken(geraetestatus(deviceState=1, activityState=2, remoteState=1))
    await fake.schicken(bruehstatus(phase))
    await warten_bis(lambda: registry.geraete[SERIE].phase == phase)
    return fake, registry.geraete[SERIE]


async def test_abbruch_ist_pause_dann_cancel(verbinden, registry):
    fake, g = await _bruehend(verbinden, registry)
    abbruch = asyncio.create_task(g.abbrechen())
    n = await fake.empfangen()
    assert n["op"] == "remoteTea" and n["content"]["action"] == "pause"
    await fake.nichts_empfangen()  # cancel erst, wenn das Gerät die Pause meldet
    await fake.schicken(bruehstatus(5))
    n = await fake.empfangen()
    assert n["op"] == "remoteTea" and n["content"]["action"] == "cancel"
    await asyncio.wait_for(abbruch, 1)


async def test_abbruch_aus_der_pause_sendet_nur_cancel(verbinden, registry):
    fake, g = await _bruehend(verbinden, registry, phase=5)
    await g.abbrechen()
    assert (await fake.empfangen())["content"]["action"] == "cancel"
    await fake.nichts_empfangen()


async def test_abbruch_ohne_pausenbestaetigung(verbinden, registry, monkeypatch):
    monkeypatch.setattr(geraet_modul, "WARTEZEIT_PAUSE", 0.2)
    fake, g = await _bruehend(verbinden, registry)
    with pytest.raises(TimeoutError):
        await g.abbrechen()
    assert (await fake.empfangen())["content"]["action"] == "pause"
    await fake.nichts_empfangen()


@pytest.mark.parametrize("phase", [4, 6, 8])
async def test_kein_abbruch_wenn_nichts_laeuft(verbinden, registry, phase):
    fake, g = await _bruehend(verbinden, registry, phase=phase)
    with pytest.raises(geraet_modul.GeraetNichtBereit):
        await g.abbrechen()
    with pytest.raises(geraet_modul.GeraetNichtBereit):
        await g.pausieren()
    await fake.nichts_empfangen()


@pytest.mark.parametrize("name", ["fernbruehen", "pause-fortsetzen", "abbruch"])
async def test_ablaeufe_enden_bereit(verbinden, registry, name):
    """Nach jedem aufgezeichneten Vorgang ist das Gerät wieder bereit und der Vorgang gemeldet."""
    fake = await verbinden()
    nachrichten = vom_geraet(name)
    await fake.abspielen(nachrichten)
    await warten_bis(lambda: SERIE in registry.geraete and registry.geraete[SERIE]._nr == len(nachrichten))
    g = registry.geraete[SERIE]
    assert g.letzter_vorgang is not None
    assert g.phase is None
    assert g.als_json()["zustand"] == "bereit"
    # Nach „pause-fortsetzen“ war im Mitschnitt der Wassertank fast leer, das ist ein echtes Hindernis.
    assert not [h for h in g.hindernisse() if "Tee" in h or "beschäftigt" in h]


async def test_offene_aufgussreihe_erlaubt_naechsten_aufguss(verbinden, registry):
    """Nach einem Aufguss einer Reihe: phase 8 bei deviceState 1, das Gerät bietet den nächsten an."""
    fake, g = await _bruehend(verbinden, registry, phase=8)
    assert g.reihe_offen
    assert g.hindernisse() == []


def test_teerunde_bleibt_nach_neustart_fortsetzbar():
    r = geraet_modul.Teerunde(geraet_modul.p.Bruehparameter(temperatur=80, menge=300, ziehzeit=60, aufguesse=3),
                              fertig=1, beendet=True, fortsetzbar=True)
    assert geraet_modul.Teerunde.laden(r.sichern()) == r
    alt = r.sichern()
    del alt["fortsetzbar"]                            # Zustand von 1.1.x
    assert not geraet_modul.Teerunde.laden(alt).fortsetzbar


async def test_zustand_uebersteht_neustart(tmp_path, verbinden, registry):
    fake, g = await _bruehend(verbinden, registry, phase=8)
    registry.datei = tmp_path / "zustand.json"
    registry.sichern()
    g.runde = geraet_modul.Teerunde(geraet_modul.p.Bruehparameter(temperatur=80, menge=300, ziehzeit=60, aufguesse=3),
                                    fertig=1)
    registry.sichern()
    neu = geraet_modul.Registry(tmp_path / "zustand.json")
    assert neu.geraete[SERIE].reihe_offen
    assert neu.geraete[SERIE].runde == g.runde
    assert neu.geraete[SERIE].naechster_aufguss_moeglich
    assert neu.geraete[SERIE].geraetestatus == g.geraetestatus


async def test_veraltete_phase_blockiert_nicht(verbinden, registry):
    """Fehlt phase 8 (z. B. Verbindung weg), gibt deviceState 0 das Gerät trotzdem frei."""
    fake, g = await _bruehend(verbinden, registry, phase=4)
    assert g.hindernisse()
    await fake.schicken(geraetestatus())
    await warten_bis(lambda: g.phase is None)
    assert g.hindernisse() == []
