#!/usr/bin/env python3
"""Macht aus einem Lauscher-Mitschnitt (captures/) anonymisierte Testdaten (tests/daten/).

Seriennummer und Pairing-Code kommen aus TEMIAL_QR in .env und werden durch feste Platzhalter ersetzt,
IP-Adressen durch 192.0.2.x (Dokumentationsnetz). Am Ende prüft das Skript, dass keiner der echten Werte
mehr in der Ausgabe steht, sonst bricht es ab.

Aufruf:
    python3 -I tools/testdaten.py captures/lauscher-….jsonl --von 12:56:30 --bis 13:12:00 \\
        --aus tests/daten/fernbruehen.jsonl
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

TEST_SERIE = "TESTSERIE00000001"
TEST_CODE = "0" * 32
IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def env_lesen(pfad):
    werte = {}
    for zeile in Path(pfad).read_text(encoding="utf-8").splitlines():
        if "=" in zeile and not zeile.lstrip().startswith("#"):
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip().strip("'\"")
    return werte


def ersetzen(wert, geheim):
    if isinstance(wert, str):
        for echt, ersatz in geheim.items():
            wert = wert.replace(echt, ersatz)
        return IP.sub("192.0.2.1", wert)
    if isinstance(wert, dict):
        return {k: ersetzen(v, geheim) for k, v in wert.items()}
    if isinstance(wert, list):
        return [ersetzen(v, geheim) for v in wert]
    return wert


def main():
    a = argparse.ArgumentParser()
    a.add_argument("mitschnitt")
    a.add_argument("--von", required=True, help="Uhrzeit HH:MM:SS (UTC wie im Mitschnitt)")
    a.add_argument("--bis", required=True)
    a.add_argument("--aus", required=True)
    a.add_argument("--env", default=".env")
    args = a.parse_args()

    qr = env_lesen(args.env)["TEMIAL_QR"].split(":")
    serie, code = qr[1], qr[4]
    if len(serie) < 8 or len(code) < 16:
        sys.exit("TEMIAL_QR hat ein unerwartetes Format")
    geheim = {serie: TEST_SERIE, code: TEST_CODE}

    start = None
    zeilen = []
    for zeile in open(args.mitschnitt, encoding="utf-8"):
        d = json.loads(zeile)
        uhrzeit = d["ts"][11:19]
        if not (args.von <= uhrzeit <= args.bis) or d.get("kind") != "json":
            continue
        zeit = datetime.fromisoformat(d["ts"])
        start = start or zeit
        zeilen.append({"t": round((zeit - start).total_seconds(), 3),
                       "richtung": "ein" if d["dir"] == "in" else "aus",
                       "daten": ersetzen(d["data"], geheim)})

    text = "".join(json.dumps(z, ensure_ascii=False) + "\n" for z in zeilen)
    for echt in geheim:
        if echt in text:
            sys.exit("Abbruch: echter Wert steht noch in der Ausgabe")
    Path(args.aus).parent.mkdir(parents=True, exist_ok=True)
    Path(args.aus).write_text(text, encoding="utf-8")
    print(f"{len(zeilen)} Nachrichten nach {args.aus}")


if __name__ == "__main__":
    main()
