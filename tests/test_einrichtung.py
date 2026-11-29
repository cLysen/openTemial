"""Geräte-Setup (`opentemial setup`): CRC, Frames, Inhalte und der Ablauf gegen ein Fake-Gerät.

Die CRC-Testvektoren sind echte Frames aus einem Setup-Mitschnitt (ohne private Daten, siehe docs/protokoll.md).
Seriennummer und Pairing-Code sind ausgedacht.
"""

from __future__ import annotations

import asyncio
import threading

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from opentemial import einrichtung as e

SERIE = "10000000000000001"
CODE = "0123456789abcdef0123456789ABCDEF"
QR = f"T1:{SERIE}:0:DE:{CODE}"


# --- CRC und Frames ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("frame", [
    "4354010000" "d4f6e678",      # Anfrage Seriennummer
    "4354030000" "f62648e6",      # Anfrage SSID-Liste
    "435406010000" "170b9d85",    # Antwort Verbindungsprüfung ok
])
def test_crc_echte_frames(frame):
    roh = bytes.fromhex(frame)
    assert e.crc(roh[:-4]).to_bytes(4, "little") == roh[-4:]


def test_frame_bauen_wie_mitschnitt():
    assert e.frame_bauen(e.TYP_SERIE_ANFRAGE).hex() == "4354010000d4f6e678"
    assert e.frame_bauen(e.TYP_WLAN_ERGEBNIS, b"\x00").hex() == "435406010000170b9d85"


def test_frame_lesen_stueckweise():
    roh = e.frame_bauen(e.TYP_SSIDS, b"abcdefg") + e.frame_bauen(e.TYP_SERIE, b"12345678")
    puffer = bytearray()
    for b in roh[:10]:
        puffer.append(b)
        assert e.frame_lesen(puffer) is None
    puffer += roh[10:]
    assert e.frame_lesen(puffer) == (e.TYP_SSIDS, b"abcdefg")
    assert e.frame_lesen(puffer) == (e.TYP_SERIE, b"12345678")
    assert not puffer


def test_frame_lesen_crc_falsch():
    roh = bytearray(e.frame_bauen(e.TYP_SERIE, b"12345678"))
    roh[6] ^= 1
    with pytest.raises(e.SetupFehler, match="Prüfsumme"):
        e.frame_lesen(roh)


def test_frame_lesen_ohne_magie():
    with pytest.raises(e.SetupFehler, match="CT"):
        e.frame_lesen(bytearray(b"XY\x01\x00\x00abcd"))


# --- Inhalte -------------------------------------------------------------------------------------------------------

def test_qr_lesen():
    qr = e.QrInhalt.lesen(QR + "\n")
    assert (qr.serie, qr.land, qr.code) == (SERIE, "DE", CODE)
    assert CODE not in repr(qr) and SERIE not in repr(qr)


@pytest.mark.parametrize("text", ["a:b:c", f"T1:ABC:0:DE:{CODE}", f"T1:{SERIE}:0:DE:kurz"])
def test_qr_ungueltig(text):
    with pytest.raises(e.SetupFehler):
        e.QrInhalt.lesen(text)


def test_serie_lesen():
    assert e.serie_lesen(int(SERIE).to_bytes(8, "little")) == SERIE
    with pytest.raises(e.SetupFehler):
        e.serie_lesen(b"1234")


def netz_eintrag(index: int, ssid: bytes, sicherheit: int, signal: int) -> bytes:
    return bytes([index, len(ssid)]) + ssid.ljust(32, b"\x00") + bytes([sicherheit, signal])


def test_netze_lesen():
    daten = bytes([2]) + netz_eintrag(0, b"Heimnetz", 4, 84) + netz_eintrag(1, "Gäste".encode(), 1, 30)
    netze = e.netze_lesen(daten)
    assert [(n.index, n.name, n.sicherheit, n.signal) for n in netze] == [(0, "Heimnetz", 4, 84), (1, "Gäste", 1, 30)]
    with pytest.raises(e.SetupFehler):
        e.netze_lesen(daten[:-1])


def test_netz_waehlen_staerkstes_signal():
    netze = [e.Netz(0, b"A", 4, 20), e.Netz(1, b"A", 3, 70), e.Netz(2, b"B", 4, 90)]
    assert e.netz_waehlen(netze, b"A").index == 1
    assert e.netz_waehlen(netze, b"C") is None


def test_wlan_daten_aufbau():
    ssid, schluessel, host = "Café".encode(), "pässwort".encode(), b"http://192.0.2.10:8765"
    d = e.wlan_daten(ssid, 4, schluessel, host)
    assert len(d) == 164
    assert d[0] == len(ssid) == 5 and d[1:6] == ssid and d[6:33] == bytes(27)     # Länge in Bytes, nicht Zeichen
    assert d[33] == 4
    assert d[34] == len(schluessel) and d[35:35 + len(schluessel)] == schluessel
    assert d[98] == 0
    assert d[99] == len(host) and d[100:100 + len(host)] == host and d[100 + len(host):] == bytes(64 - len(host))


@pytest.mark.parametrize("ssid,schluessel,host", [
    (b"x" * 33, b"", b"http://h"), (b"x", b"k" * 64, b"http://h"), (b"x", b"", b"http://" + b"h" * 58), (b"", b"", b"http://h"),
])
def test_wlan_daten_zu_lang(ssid, schluessel, host):
    with pytest.raises(e.SetupFehler):
        e.wlan_daten(ssid, 4, schluessel, host)


def test_basehost_pruefen():
    assert e.basehost_pruefen("http://192.0.2.10:8765") == b"http://192.0.2.10:8765"
    with pytest.raises(e.SetupFehler):
        e.basehost_pruefen("192.0.2.10:8765")


# --- Fake-Gerät ----------------------------------------------------------------------------------------------------

class FakeGeraet:
    """Spielt das Gerät im Setup-Modus: je Richtung ein eigener Schlüsselstrom ab Zähler 0, wie im Mitschnitt."""

    def __init__(self, serie: str = SERIE, ergebnis: bytes = b"\x00", netze: bytes | None = None):
        self.serie, self.ergebnis = serie, ergebnis
        self.netze = netze if netze is not None else (
            bytes([2]) + netz_eintrag(0, b"Heimnetz", 4, 84) + netz_eintrag(1, b"Nachbar", 3, 40))
        self.empfangen: list[tuple[int, bytes]] = []
        self.server: asyncio.Server | None = None

    async def starten(self) -> int:
        self.server = await asyncio.start_server(self._verbindung, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def stoppen(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    async def _verbindung(self, reader, writer):
        c = Cipher(algorithms.AES(CODE.encode()), modes.CTR(b"\x00" * 16))
        ein, aus = c.decryptor(), c.encryptor()
        puffer = bytearray()
        try:
            while stueck := await reader.read(1024):
                puffer += ein.update(stueck)
                while frame := e.frame_lesen(puffer):
                    self.empfangen.append(frame)
                    typ, daten = frame
                    if typ == e.TYP_SERIE_ANFRAGE:
                        antwort = e.frame_bauen(e.TYP_SERIE, int(self.serie).to_bytes(8, "little"))
                    elif typ == e.TYP_SSID_ANFRAGE:
                        antwort = e.frame_bauen(e.TYP_SSIDS, self.netze)
                    elif typ == e.TYP_WLAN:
                        antwort = e.frame_bauen(e.TYP_WLAN_ERGEBNIS, self.ergebnis)
                    else:
                        antwort = e.frame_bauen(0)
                    writer.write(aus.update(antwort))
                    await writer.drain()
                    if typ == e.TYP_WLAN:
                        writer.close()
                        return
        finally:
            writer.close()

    def typen(self) -> list[int]:
        return [t for t, _ in self.empfangen]


@pytest.fixture
async def geraet():
    g = FakeGeraet()
    g.port = await g.starten()
    yield g
    await g.stoppen()


def auftrag(port: int, **felder) -> e.Auftrag:
    return e.Auftrag(qr=e.QrInhalt.lesen(QR), host="127.0.0.1", port=port, **felder)


async def test_nur_lesen(geraet):
    ausgabe = []
    netze = await e.ablauf(auftrag(geraet.port), ausgabe=ausgabe.append)
    assert [n.name for n in netze] == ["Heimnetz", "Nachbar"]
    assert geraet.typen() == [e.TYP_SERIE_ANFRAGE, e.TYP_SSID_ANFRAGE]
    assert any("nichts geändert" in z for z in ausgabe)


async def test_wlan_setzen(geraet):
    ausgabe = []
    a = auftrag(geraet.port, ssid=b"Heimnetz", schluessel=b"geheim123", basehost=b"http://192.0.2.10:8765")
    await e.ablauf(a, ausgabe=ausgabe.append)
    assert geraet.typen() == [e.TYP_SERIE_ANFRAGE, e.TYP_SSID_ANFRAGE, e.TYP_WLAN]
    assert geraet.empfangen[-1][1] == e.wlan_daten(b"Heimnetz", 4, b"geheim123", b"http://192.0.2.10:8765")
    assert not any("geheim123" in z or CODE in z for z in ausgabe)


async def test_sicherheit_aus_liste_oder_erzwungen(geraet):
    await e.ablauf(auftrag(geraet.port, ssid=b"Nachbar", basehost=b"http://h"), ausgabe=lambda _: None)
    assert geraet.empfangen[-1][1][33] == 3
    geraet.empfangen.clear()
    await e.ablauf(auftrag(geraet.port, ssid=b"Versteckt", sicherheit=2, basehost=b"http://h"), ausgabe=lambda _: None)
    assert geraet.empfangen[-1][1][33] == 2


async def test_unbekanntes_netz_ohne_sicherheit(geraet):
    with pytest.raises(e.SetupFehler, match="sieht das WLAN nicht"):
        await e.ablauf(auftrag(geraet.port, ssid=b"Gibtsnicht", basehost=b"http://h"), ausgabe=lambda _: None)
    assert e.TYP_WLAN not in geraet.typen()


async def test_nicht_bestaetigt(geraet):
    await e.ablauf(auftrag(geraet.port, ssid=b"Heimnetz", basehost=b"http://h"), ausgabe=lambda _: None,
                   bestaetigen=lambda: False)
    assert e.TYP_WLAN not in geraet.typen()


async def test_falsche_seriennummer():
    g = FakeGeraet(serie="20000000000000002")
    port = await g.starten()
    try:
        with pytest.raises(e.SetupFehler, match="passt nicht"):
            await e.ablauf(auftrag(port, ssid=b"Heimnetz", basehost=b"http://h"), ausgabe=lambda _: None)
        assert g.typen() == [e.TYP_SERIE_ANFRAGE]
    finally:
        await g.stoppen()


async def test_geraet_meldet_fehler():
    g = FakeGeraet(ergebnis=b"\x01")
    port = await g.starten()
    try:
        with pytest.raises(e.SetupFehler, match="Fehler 01"):
            await e.ablauf(auftrag(port, ssid=b"Heimnetz", basehost=b"http://h"), ausgabe=lambda _: None)
    finally:
        await g.stoppen()


async def test_falscher_pairing_code(geraet):
    a = e.Auftrag(qr=e.QrInhalt.lesen(f"T1:{SERIE}:0:DE:{'x' * 32}"), host="127.0.0.1", port=geraet.port)
    with pytest.raises(e.SetupFehler):
        await asyncio.wait_for(e.ablauf(a, ausgabe=lambda _: None), 30)


async def test_keine_verbindung():
    s = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
    port = s.sockets[0].getsockname()[1]
    s.close()
    await s.wait_closed()
    with pytest.raises(e.SetupFehler, match="Keine Verbindung"):
        await e.ablauf(auftrag(port), ausgabe=lambda _: None)


# --- Befehl --------------------------------------------------------------------------------------------------------

@pytest.fixture
def geraet_im_thread():
    """Fake-Gerät in eigenem Thread, weil main() selbst asyncio.run aufruft."""
    loop = asyncio.new_event_loop()
    g = FakeGeraet()
    bereit = threading.Event()

    def laufen():
        asyncio.set_event_loop(loop)
        g.port = loop.run_until_complete(g.starten())
        bereit.set()
        loop.run_forever()

    t = threading.Thread(target=laufen, daemon=True)
    t.start()
    bereit.wait(5)
    yield g
    asyncio.run_coroutine_threadsafe(g.stoppen(), loop).result(5)
    loop.call_soon_threadsafe(loop.stop)
    t.join(5)


def test_main_mit_umgebung(geraet_im_thread, monkeypatch, capsys):
    g = geraet_im_thread
    monkeypatch.setenv("TEMIAL_QR", QR)
    monkeypatch.setenv("TEMIAL_WIFI_SSID", "Heimnetz")
    monkeypatch.setenv("TEMIAL_WIFI_KEY", "geheim123")
    monkeypatch.setenv("TEMIAL_BASEHOST", "http://192.0.2.10:8765")
    assert e.main(["--ja", "--geraet", "127.0.0.1", "--port", str(g.port)]) == 0
    assert g.typen()[-1] == e.TYP_WLAN
    aus = capsys.readouterr()
    assert "übernommen" in aus.out and "geheim123" not in aus.out + aus.err and CODE not in aus.out + aus.err


def test_main_nur_lesen_fragt_nichts(geraet_im_thread, monkeypatch, capsys):
    g = geraet_im_thread
    monkeypatch.setenv("TEMIAL_QR", QR)
    monkeypatch.delenv("TEMIAL_WIFI_KEY", raising=False)
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("darf nicht fragen"))
    assert e.main(["--nur-lesen", "--geraet", "127.0.0.1", "--port", str(g.port)]) == 0
    assert g.typen() == [e.TYP_SERIE_ANFRAGE, e.TYP_SSID_ANFRAGE]


def test_main_fehler_vor_verbindung(monkeypatch, capsys):
    monkeypatch.setenv("TEMIAL_QR", QR)
    monkeypatch.setenv("TEMIAL_WIFI_SSID", "x" * 40)
    monkeypatch.setenv("TEMIAL_WIFI_KEY", "")
    monkeypatch.setenv("TEMIAL_BASEHOST", "http://192.0.2.10:8765")
    assert e.main(["--ja", "--geraet", "127.0.0.1", "--port", "1"]) == 1
    assert "SSID ist 40 Byte" in capsys.readouterr().err
