"""Geräte-Setup: WLAN und BaseHost über das Setup-WLAN des Temial setzen (`opentemial setup`).

Das Protokoll steht in docs/protokoll.md („Setup (lokal, TCP 4478)“). Kurz: TCP zu 192.168.1.1:4478, AES-256-CTR mit
dem Pairing-Code als Schlüssel und Null-IV (ein Schlüsselstrom je Richtung über die ganze Verbindung), Frames
`CT` + Typ + Länge (LE) + Daten + CRC (LE).

AES kommt aus `cryptography` (Extra `opentemial[setup]`). Alles außer der Verbindung selbst geht ohne.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from dataclasses import dataclass

MAGIE = b"CT"
KOPF = 5            # CT + Typ + Länge
CRC_LAENGE = 4
MAX_DATEN = 4096    # Schutz gegen kaputte Längenfelder; die größte bekannte Antwort (SSID-Liste) hat 217 Byte

TYP_SERIE_ANFRAGE = 1
TYP_SERIE = 2
TYP_SSID_ANFRAGE = 3
TYP_SSIDS = 4
TYP_WLAN = 5
TYP_WLAN_ERGEBNIS = 6

GERAET = "192.168.1.1"
PORT = 4478

MAX_SSID = 32
MAX_SCHLUESSEL = 63
MAX_BASEHOST = 64
SSID_EINTRAG = 36

SICHERHEIT = {0: "offen", 1: "WEP (?)", 2: "WPA", 3: "WPA2", 4: "WPA2/WPA3"}


class SetupFehler(Exception):
    """Fehler im Setup, Meldung für Menschen."""


# --- CRC und Frames ------------------------------------------------------------------------------------------------

def crc(daten: bytes) -> int:
    """CRC-32 des Setup-Protokolls: Polynom 0x04C11DB7, MSB zuerst, über 32-Bit-Worte (little-endian), ein
    unvollständiges letztes Wort mit 0xFF aufgefüllt, Start 0xFFFFFFFF, Schluss-XOR 0xFFFFFFFF."""
    daten = daten + b"\xff" * (-len(daten) % 4)
    wert = 0xFFFFFFFF
    for i in range(0, len(daten), 4):
        wert ^= int.from_bytes(daten[i:i + 4], "little")
        for _ in range(32):
            wert = ((wert << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if wert & 0x80000000 else (wert << 1) & 0xFFFFFFFF
    return wert ^ 0xFFFFFFFF


def frame_bauen(typ: int, daten: bytes = b"") -> bytes:
    """Klartext-Frame: CT, Typ, Länge (2 Byte LE), Daten, CRC (4 Byte LE)."""
    if len(daten) > 0xFFFF:
        raise ValueError("Daten zu lang")
    rumpf = MAGIE + bytes([typ]) + len(daten).to_bytes(2, "little") + daten
    return rumpf + crc(rumpf).to_bytes(4, "little")


def frame_lesen(puffer: bytearray) -> tuple[int, bytes] | None:
    """Nimmt einen vollständigen Klartext-Frame vorne aus dem Puffer. None, wenn noch Bytes fehlen."""
    if len(puffer) < KOPF:
        return None
    if puffer[:2] != MAGIE:
        raise SetupFehler("Antwort beginnt nicht mit „CT“ (falscher Pairing-Code oder falsches Gerät?)")
    laenge = int.from_bytes(puffer[3:5], "little")
    if laenge > MAX_DATEN:
        raise SetupFehler(f"unplausible Länge {laenge} in der Antwort")
    ende = KOPF + laenge + CRC_LAENGE
    if len(puffer) < ende:
        return None
    rumpf, pruef = bytes(puffer[:KOPF + laenge]), bytes(puffer[KOPF + laenge:ende])
    if crc(rumpf).to_bytes(4, "little") != pruef:
        raise SetupFehler("Prüfsumme der Antwort stimmt nicht")
    del puffer[:ende]
    return rumpf[2], rumpf[KOPF:]


# --- Inhalte -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class QrInhalt:
    """Inhalt des QR-Codes, den das Gerät unter „Connect“ zeigt: kennung:serie:wlan_status:land:pairing_code."""

    kennung: str
    serie: str
    wlan_status: str
    land: str
    code: str

    @classmethod
    def lesen(cls, text: str) -> QrInhalt:
        teile = text.strip().split(":")
        if len(teile) != 5:
            raise SetupFehler("QR-Inhalt hat nicht 5 durch „:“ getrennte Felder")
        qr = cls(*teile)
        if not qr.serie.isdigit():
            raise SetupFehler("Seriennummer im QR-Inhalt ist keine Zahl")
        if len(qr.code.encode()) != 32:
            raise SetupFehler("Pairing-Code im QR-Inhalt ist nicht 32 Zeichen lang")
        return qr

    def __repr__(self) -> str:      # Pairing-Code nie ausgeben
        return f"QrInhalt(serie=…{self.serie[-5:]}, land={self.land})"


@dataclass(frozen=True)
class Netz:
    index: int
    ssid: bytes
    sicherheit: int
    signal: int        # Bedeutung abgeleitet (vermutlich Signalstärke), siehe docs/protokoll.md

    @property
    def name(self) -> str:
        return self.ssid.decode("utf-8", errors="replace")


def serie_lesen(daten: bytes) -> str:
    if len(daten) != 8:
        raise SetupFehler(f"Seriennummer: {len(daten)} statt 8 Byte")
    return str(int.from_bytes(daten, "little"))


def netze_lesen(daten: bytes) -> list[Netz]:
    """SSID-Liste: Anzahl, dann je Netz Index, Länge, SSID (32 B), Sicherheitstyp, Signal."""
    if not daten:
        raise SetupFehler("leere SSID-Liste")
    anzahl = daten[0]
    if len(daten) < 1 + anzahl * SSID_EINTRAG:
        raise SetupFehler(f"SSID-Liste zu kurz für {anzahl} Netze")
    netze = []
    for i in range(anzahl):
        e = daten[1 + i * SSID_EINTRAG:1 + (i + 1) * SSID_EINTRAG]
        laenge = min(e[1], MAX_SSID)
        netze.append(Netz(index=e[0], ssid=bytes(e[2:2 + laenge]), sicherheit=e[34], signal=e[35]))
    return netze


def _feld(wert: bytes, maximal: int, name: str) -> bytes:
    if len(wert) > maximal:
        raise SetupFehler(f"{name} ist {len(wert)} Byte lang, erlaubt sind höchstens {maximal}")
    return bytes([len(wert)]) + wert + b"\x00" * (maximal - len(wert))


def wlan_daten(ssid: bytes, sicherheit: int, schluessel: bytes, basehost: bytes) -> bytes:
    """Daten für TYP_WLAN (164 Byte). Längen in Bytes, nicht in Zeichen."""
    if not ssid:
        raise SetupFehler("SSID fehlt")
    if not 0 <= sicherheit <= 255:
        raise SetupFehler("Sicherheitstyp außerhalb 0–255")
    return (_feld(ssid, MAX_SSID, "SSID") + bytes([sicherheit]) + _feld(schluessel, MAX_SCHLUESSEL, "WLAN-Schlüssel")
            + b"\x00" + _feld(basehost, MAX_BASEHOST, "BaseHost"))


def basehost_pruefen(basehost: str) -> bytes:
    if not basehost.startswith(("http://", "https://")):
        raise SetupFehler("BaseHost muss mit http:// oder https:// beginnen, z. B. http://192.0.2.10:8765")
    roh = basehost.encode()
    if len(roh) > MAX_BASEHOST:
        raise SetupFehler(f"BaseHost ist {len(roh)} Byte lang, erlaubt sind höchstens {MAX_BASEHOST}")
    return roh


def netz_waehlen(netze: list[Netz], ssid: bytes) -> Netz | None:
    """Das Netz mit dieser SSID und dem stärksten Signal (mehrere Access Points möglich)."""
    passend = [n for n in netze if n.ssid == ssid]
    return max(passend, key=lambda n: n.signal) if passend else None


# --- Verbindung ----------------------------------------------------------------------------------------------------

def _cipher(code: str):
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        raise SetupFehler("Für das Setup fehlt das Paket „cryptography“. Installieren mit: "
                          "uv tool install 'opentemial[setup]' bzw. pipx install 'opentemial[setup]'") from None
    return Cipher(algorithms.AES(code.encode()), modes.CTR(b"\x00" * 16))


class Verbindung:
    """Verschlüsselte Setup-Verbindung. Je Richtung ein durchlaufender Schlüsselstrom, beide ab Zähler 0."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, code: str):
        c = _cipher(code)
        self._reader, self._writer = reader, writer
        self._aus, self._ein = c.encryptor(), c.decryptor()
        self._puffer = bytearray()

    @classmethod
    async def oeffnen(cls, code: str, host: str = GERAET, port: int = PORT, timeout: float = 15.0) -> Verbindung:
        _cipher(code)   # fehlendes cryptography melden, bevor eine Verbindung aufgebaut wird
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        except (OSError, asyncio.TimeoutError) as e:
            raise SetupFehler(f"Keine Verbindung zu {host}:{port}. Ist der Rechner mit dem WLAN „Temial-…“ "
                              f"verbunden und zeigt das Gerät den QR-Code unter „Connect“? ({e or 'Zeitüberschreitung'})") from None
        return cls(reader, writer, code)

    async def senden(self, typ: int, daten: bytes = b"") -> None:
        self._writer.write(self._aus.update(frame_bauen(typ, daten)))
        await self._writer.drain()

    async def empfangen(self, timeout: float) -> tuple[int, bytes]:
        async def lesen() -> tuple[int, bytes]:
            while True:
                frame = frame_lesen(self._puffer)
                if frame:
                    return frame
                stueck = await self._reader.read(1024)
                if not stueck:
                    raise SetupFehler("Gerät hat die Verbindung geschlossen")
                self._puffer += self._ein.update(stueck)
        try:
            return await asyncio.wait_for(lesen(), timeout)
        except asyncio.TimeoutError:
            raise SetupFehler(f"keine Antwort vom Gerät innerhalb von {timeout:.0f} s") from None

    async def anfrage(self, typ: int, daten: bytes, antwort: int, timeout: float = 20.0) -> bytes:
        await self.senden(typ, daten)
        erhalten, inhalt = await self.empfangen(timeout)
        if erhalten != antwort:
            raise SetupFehler(f"Gerät antwortet mit Typ {erhalten} statt {antwort} (Befehl nicht verstanden?)")
        return inhalt

    async def schliessen(self) -> None:
        self._writer.close()
        try:
            await self._writer.wait_closed()
        except OSError:
            pass


# --- Ablauf --------------------------------------------------------------------------------------------------------

@dataclass
class Auftrag:
    qr: QrInhalt
    ssid: bytes | None = None          # None: nur lesen
    schluessel: bytes = b""
    basehost: bytes = b""
    sicherheit: int | None = None      # None: aus der SSID-Liste
    host: str = GERAET
    port: int = PORT


async def ablauf(auftrag: Auftrag, ausgabe=print, bestaetigen=lambda: True) -> list[Netz]:
    """Seriennummer prüfen, SSID-Liste holen und (falls ssid gesetzt) WLAN und BaseHost setzen."""
    v = await Verbindung.oeffnen(auftrag.qr.code, auftrag.host, auftrag.port)
    try:
        serie = serie_lesen(await v.anfrage(TYP_SERIE_ANFRAGE, b"", TYP_SERIE))
        if serie != auftrag.qr.serie:
            raise SetupFehler("Die Seriennummer des Geräts passt nicht zum QR-Code (anderes Gerät oder alter QR-Code?)")
        ausgabe(f"Gerät …{serie[-5:]} gefunden, Seriennummer passt zum QR-Code.")

        ausgabe("Gerät sucht WLANs …")
        netze = netze_lesen(await v.anfrage(TYP_SSID_ANFRAGE, b"", TYP_SSIDS))
        for n in sorted(netze, key=lambda n: -n.signal):
            ausgabe(f"  {n.name:32s}  {SICHERHEIT.get(n.sicherheit, n.sicherheit)!s:10s}  Signal {n.signal}")
        if auftrag.ssid is None:
            ausgabe("Nur gelesen, am Gerät nichts geändert.")
            return netze

        sicherheit = auftrag.sicherheit
        if sicherheit is None:
            netz = netz_waehlen(netze, auftrag.ssid)
            if not netz:
                raise SetupFehler("Das Gerät sieht das WLAN nicht. Name prüfen, oder für ein verstecktes Netz "
                                  "--sicherheit angeben.")
            sicherheit = netz.sicherheit
        daten = wlan_daten(auftrag.ssid, sicherheit, auftrag.schluessel, auftrag.basehost)
        ausgabe(f"Setze WLAN „{auftrag.ssid.decode('utf-8', errors='replace')}“ "
                f"({SICHERHEIT.get(sicherheit, sicherheit)}) und BaseHost {auftrag.basehost.decode()}.")
        if not bestaetigen():
            ausgabe("Abgebrochen, am Gerät nichts geändert.")
            return netze
        ergebnis = await v.anfrage(TYP_WLAN, daten, TYP_WLAN_ERGEBNIS, timeout=60.0)
        if ergebnis != b"\x00":
            raise SetupFehler(f"Gerät meldet Fehler {ergebnis.hex()} (WLAN-Schlüssel falsch?)")
        ausgabe("Gerät hat die Einstellungen übernommen und verbindet sich jetzt mit dem BaseHost.")
        return netze
    finally:
        await v.schliessen()


# --- Befehl --------------------------------------------------------------------------------------------------------

def _wert(arg: str | None, umgebung: str, frage: str | None, geheim: bool = False) -> str | None:
    if arg is not None:
        return arg
    if umgebung in os.environ:     # auch leer gültig (offenes WLAN ohne Schlüssel)
        return os.environ[umgebung]
    if frage is None:
        return None
    return getpass.getpass(f"{frage}: ") if geheim else input(f"{frage}: ")


def argumente(argv: list[str] | None = None) -> argparse.Namespace:
    a = argparse.ArgumentParser(
        prog="opentemial setup",
        description="Temial auf einen eigenen Server umstellen (WLAN und BaseHost setzen). Vorher am Gerät "
                    "„Connect“ wählen und den Rechner mit dem offenen WLAN „Temial-…“ verbinden.",
        epilog="QR-Inhalt und WLAN-Schlüssel werden abgefragt oder aus TEMIAL_QR bzw. TEMIAL_WIFI_KEY gelesen, "
               "nie als Argument übergeben. SSID und BaseHost ebenso aus TEMIAL_WIFI_SSID und TEMIAL_BASEHOST.")
    a.add_argument("--nur-lesen", action="store_true",
                   help="nur Seriennummer prüfen und WLANs auflisten, am Gerät nichts ändern")
    a.add_argument("--ssid", help="WLAN, in das das Gerät soll")
    a.add_argument("--basehost", help="Adresse des openTemial-Servers für das Gerät, z. B. http://192.0.2.10:8765")
    a.add_argument("--sicherheit", type=int, choices=sorted(SICHERHEIT),
                   help="Sicherheitstyp erzwingen (nur für versteckte Netze; sonst aus der WLAN-Liste)")
    a.add_argument("--ja", action="store_true", help="ohne Rückfrage senden")
    a.add_argument("--geraet", default=GERAET, help=argparse.SUPPRESS)
    a.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)
    return a.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = argumente(argv)
    try:
        qr = QrInhalt.lesen(_wert(None, "TEMIAL_QR", "QR-Inhalt vom Gerät (wird nicht angezeigt)", geheim=True) or "")
        auftrag = Auftrag(qr=qr, host=args.geraet, port=args.port, sicherheit=args.sicherheit)
        if not args.nur_lesen:
            ssid = _wert(args.ssid, "TEMIAL_WIFI_SSID", "WLAN-Name (SSID)") or ""
            basehost = _wert(args.basehost, "TEMIAL_BASEHOST", "BaseHost (z. B. http://192.0.2.10:8765)") or ""
            schluessel = _wert(None, "TEMIAL_WIFI_KEY", "WLAN-Schlüssel (leer bei offenem Netz)", geheim=True) or ""
            auftrag.ssid, auftrag.basehost = ssid.encode(), basehost_pruefen(basehost)
            auftrag.schluessel = schluessel.encode()
            wlan_daten(auftrag.ssid, 0, auftrag.schluessel, auftrag.basehost)   # Längen vor dem Verbinden prüfen

        def bestaetigen() -> bool:
            return args.ja or input("Senden? [j/N] ").strip().lower() in ("j", "ja", "y", "yes")

        asyncio.run(ablauf(auftrag, bestaetigen=bestaetigen))
        return 0
    except SetupFehler as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen.", file=sys.stderr)
        return 130
