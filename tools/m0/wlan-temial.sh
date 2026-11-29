#!/usr/bin/env bash
# Temporäres WLAN-Profil für das offene Setup-WLAN des Temial (M0).
#
# Das Profil setzt keine Default-Route, übernimmt kein DNS, verbindet sich nicht automatisch und
# nutzt kein IPv6. Das LAN (z. B. über das Dock) bleibt damit die einzige Route nach draußen.
#
#   tools/m0/wlan-temial.sh up Temial-12345 [wlan-interface]
#   tools/m0/wlan-temial.sh status
#   tools/m0/wlan-temial.sh down
set -euo pipefail

CON=opentemial-setup
IFACE_DEFAULT=$(nmcli -t -f DEVICE,TYPE device | awk -F: '$2=="wifi"{print $1; exit}')

case "${1:-}" in
  up)
    SSID="${2:?SSID fehlt, z. B. Temial-12345}"
    IFACE="${3:-$IFACE_DEFAULT}"
    nmcli connection delete "$CON" >/dev/null 2>&1 || true
    nmcli connection add type wifi ifname "$IFACE" con-name "$CON" ssid "$SSID" \
      connection.autoconnect no \
      ipv4.method auto ipv4.never-default yes ipv4.ignore-auto-dns yes ipv4.route-metric 900 \
      ipv6.method disabled >/dev/null
    nmcli connection up "$CON"
    "$0" status
    ;;
  status)
    echo "--- Routen";  ip -4 route
    echo "--- WLAN";    nmcli -t -f DEVICE,STATE,CONNECTION device | grep -E 'wifi|wl' || true
    ip -4 -o addr show dev "${IFACE_DEFAULT}" 2>/dev/null || true
    echo "--- Default-Route muss weiterhin über das LAN laufen:"
    ip -4 route show default
    ;;
  down)
    nmcli connection down "$CON" >/dev/null 2>&1 || true
    nmcli connection delete "$CON" >/dev/null 2>&1 || true
    echo "Profil $CON entfernt."
    ip -4 route show default
    ;;
  *)
    echo "Verwendung: $0 up <SSID> [iface] | status | down" >&2
    exit 2
    ;;
esac
