#!/usr/bin/env python3
"""Baut das Icon-Sprite der Web-App aus Lucide (https://lucide.dev, ISC-Lizenz).

    python3 -I tools/lucide.py             Sprite neu bauen (Version und Namen aus src/opentemial/web/lucide.txt)
    python3 -I tools/lucide.py 1.60.0      auf diese Version wechseln

Holt lucide-static von npm, prüft die Prüfsumme (dist.integrity aus der Registry) und liest die Icons aus dem Archiv,
ohne es zu entpacken oder etwas daraus auszuführen. Ins Repo kommen nur die Icons aus lucide.txt als
src/opentemial/web/vendor/lucide-<version>/sprite.svg samt LICENSE. Neue Versionen erst nehmen, wenn sie ein paar
Wochen alt sind.
"""

import base64
import hashlib
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "src" / "opentemial" / "web"
LISTE = WEB / "lucide.txt"
REGISTRY = "https://registry.npmjs.org/lucide-static/"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def liste_lesen():
    version, namen = None, []
    for zeile in LISTE.read_text(encoding="utf-8").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile:
            continue
        if zeile.startswith("version "):
            version = zeile.split()[1]
        elif NAME.match(zeile):
            namen.append(zeile)
        else:
            sys.exit(f"lucide.txt: „{zeile}“ ist kein Icon-Name")
    if not version:
        sys.exit("lucide.txt: Zeile „version <x.y.z>“ fehlt")
    return version, sorted(set(namen))


def holen(url):
    with urllib.request.urlopen(url, timeout=60) as antwort:
        return antwort.read()


def paket_laden(version):
    dist = json.loads(holen(REGISTRY + version))["dist"]
    daten = holen(dist["tarball"])
    algorithmus, _, soll = dist["integrity"].partition("-")
    if algorithmus != "sha512" or base64.b64encode(hashlib.sha512(daten).digest()).decode() != soll:
        sys.exit("Prüfsumme des Pakets stimmt nicht mit der Registry überein - abgebrochen")
    return tarfile.open(fileobj=io.BytesIO(daten), mode="r:gz")


def lesen(archiv, pfad):
    try:
        return archiv.extractfile(f"package/{pfad}").read().decode()
    except KeyError:
        return None


def main():
    version, namen = liste_lesen()
    if len(sys.argv) > 1:
        version = sys.argv[1]
    archiv = paket_laden(version)

    symbole, fehlend = [], []
    for name in namen:
        svg = lesen(archiv, f"icons/{name}.svg")
        if svg is None:
            fehlend.append(name)
            continue
        inhalt = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
        inhalt = " ".join(z.strip() for z in inhalt.splitlines() if z.strip())
        symbole.append(f'  <symbol id="{name}" viewBox="0 0 24 24">{inhalt}</symbol>')
    if fehlend:
        sys.exit(f"In lucide-static {version} nicht vorhanden: {', '.join(fehlend)}")

    ziel = WEB / "vendor" / f"lucide-{version}"
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / "LICENSE").write_text(lesen(archiv, "LICENSE"), encoding="utf-8")
    (ziel / "sprite.svg").write_text(
        f"<!-- Lucide {version} (https://lucide.dev), ISC-Lizenz siehe LICENSE. Erzeugt von tools/lucide.py aus "
        f"src/opentemial/web/lucide.txt, nicht von Hand ändern. -->\n"
        '<svg xmlns="http://www.w3.org/2000/svg">\n' + "\n".join(symbole) + "\n</svg>\n", encoding="utf-8")
    text = LISTE.read_text(encoding="utf-8")
    LISTE.write_text(re.sub(r"(?m)^version \S+", f"version {version}", text), encoding="utf-8")
    print(f"{len(symbole)} Icons -> {ziel.relative_to(WEB.parent.parent.parent)}/sprite.svg")


if __name__ == "__main__":
    main()
