#!/usr/bin/env python3
"""Baut einen Befehl für das Gerät und schickt ihn über den Steuer-Port des Lauschers (M0).

Ohne --senden wird der Befehl nur angezeigt. Befehle mit Hardware-Wirkung nur unter Aufsicht am Gerät senden!

Beispiele:
    python3 tools/m0/senden.py brew --volume 200 --temperature 65 --duration 30            # nur anzeigen
    python3 tools/m0/senden.py brew --volume 200 --temperature 65 --duration 30 --senden   # senden
    python3 tools/m0/senden.py raw '{"op": "getDeviceStatus", "content": {}}' --senden
"""

import argparse
import json
import socket
import sys
import time


def brew_content(a):
    # Feldsatz wie brewTea in der Freemial-Protokollbeschreibung. Semantik teils noch offen (offene-fragen C8).
    return {
        "duration": a.duration, "temperature": a.temperature, "volume": a.volume, "preWashTime": a.prewash,
        "name": a.name, "changeDate": int(time.time() * 1000), "color": a.color, "description": a.description,
        "increment": a.increment, "increments": a.increments, "presetId": a.preset_id, "qrCode": None,
        "startInSeconds": a.start_in, "teaId": a.tea_id, "timerId": 0, "uniqueId": a.unique_id, "userId": 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--senden", action="store_true", help="wirklich senden (sonst nur anzeigen)")
    p.add_argument("--grenztest", action="store_true",
                   help="raw-brewTea außerhalb der bekannten Grenzen erlauben (kann das Gerät abstürzen lassen)")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("brew", help="brewTea")
    b.add_argument("--volume", type=int, required=True, help="ml")
    b.add_argument("--temperature", type=int, required=True, help="°C")
    b.add_argument("--duration", type=int, required=True, help="Ziehzeit in s")
    b.add_argument("--prewash", type=int, default=0, help="Vorspülzeit in s, 0 = aus")
    b.add_argument("--increments", type=int, default=1, help="Anzahl Aufgüsse")
    b.add_argument("--increment", type=int, default=0, help="Index des Aufgusses (0-basiert)")
    b.add_argument("--name", default="openTemial Test")
    b.add_argument("--description", default="openTemial")
    b.add_argument("--color", default="#b1b2b3")
    b.add_argument("--tea-id", type=int, default=-20)
    b.add_argument("--preset-id", type=int, default=0)
    b.add_argument("--unique-id", type=int, default=123)
    b.add_argument("--start-in", type=int, default=10, help="startInSeconds (Semantik offen)")

    r = sub.add_parser("raw", help="beliebige Nachricht als JSON {op, content}")
    r.add_argument("json")

    a = p.parse_args()
    if a.cmd == "brew":
        if not 65 <= a.temperature <= 100:
            sys.exit("Temperatur außerhalb 65–100 °C (Gerätegrenzen). Für Grenztests 'raw' verwenden.")
        if not 200 <= a.volume <= 500:
            sys.exit("Menge außerhalb 200–500 ml (UI-Grenzen). Für Grenztests 'raw' mit --grenztest verwenden.")
        req = {"op": "brewTea", "content": brew_content(a)}
    else:
        req = json.loads(a.json)
        c = req.get("content") or {}
        if req.get("op") == "brewTea" and not a.grenztest and not (
                65 <= c.get("temperature", 0) <= 100 and 200 <= c.get("volume", 0) <= 500):
            sys.exit("brewTea außerhalb der Grenzen. Achtung: 50 °C hat einen Firmware-Absturz ausgelöst "
                     "(docs/protokoll.md). Nur mit --grenztest senden.")

    print(json.dumps(req, ensure_ascii=False, indent=1))
    if not a.senden:
        print("\n(nur angezeigt – mit --senden wirklich senden)")
        return
    with socket.create_connection(("127.0.0.1", a.port), timeout=5) as s:
        s.sendall((json.dumps(req) + "\n").encode())
        print(s.makefile().readline().strip())


if __name__ == "__main__":
    main()
