#!/bin/sh
# Erzeugt die PNG-Icons der PWA aus den eigenen SVGs (src/opentemial/web/icon.svg und icons/maskable.svg) mit
# Chrome/Chromium ohne Oberfläche. Nur nach einer Änderung an den SVGs nötig; die PNGs liegen im Repo.
#   sh tools/pwa-icons.sh            (Browser über CHROME=… wählbar, Standard google-chrome)
set -eu
CHROME=${CHROME:-google-chrome}
WEB=$(cd "$(dirname "$0")/../src/opentemial/web" && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

png() {  # png <svg> <größe> <ziel>
  printf '<!doctype html><style>html,body{margin:0;background:transparent}img{display:block;width:%spx;height:%spx}</style><img src="file://%s">' \
    "$2" "$2" "$1" > "$TMP/seite.html"
  "$CHROME" --headless --disable-gpu --hide-scrollbars --default-background-color=00000000 \
    --window-size="$2,$2" --screenshot="$3" "file://$TMP/seite.html" >/dev/null 2>&1
  echo "$3"
}

png "$WEB/icon.svg" 192 "$WEB/icons/icon-192.png"
png "$WEB/icon.svg" 512 "$WEB/icons/icon-512.png"
png "$WEB/icons/maskable.svg" 512 "$WEB/icons/maskable-512.png"
png "$WEB/icons/maskable.svg" 180 "$WEB/icons/apple-touch-icon.png"   # iOS rundet selbst ab
