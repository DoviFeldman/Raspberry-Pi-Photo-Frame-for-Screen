#!/bin/bash
# Full HD fix for TVs that don't tell the Pi what they are.
# Symptom: the TV picture is 1024x768 (soft, maybe stretched) and
#   cat /sys/class/drm/card0-HDMI-A-1/edid | wc -c   says 0.
# The Pi then can't pick 1080p by itself (and the forced video= mode is
# refused). This gives it a standard 1920x1080 @ 60 Hz screen description
# (EDID) to use instead, which every modern TV accepts.
# Run on the Pi:  sudo ./fix-tv-resolution.sh     (restarts the Pi)
# Undo:           sudo ./fix-tv-resolution.sh --undo
set -euo pipefail
if [ "$(id -u)" != 0 ]; then echo "Please run with sudo"; exit 1; fi
HERE="$(cd "$(dirname "$0")" && pwd)"
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot
CMDLINE="$BOOT/cmdline.txt"
ARG="drm.edid_firmware=HDMI-A-1:edid/pitv-1080p.bin"

if [ "${1:-}" = "--undo" ]; then
  sed -i "s| $ARG||" "$CMDLINE"
  echo "Removed. Restarting in 5 seconds."; sleep 5; systemctl reboot; exit 0
fi

mkdir -p /lib/firmware/edid
python3 "$HERE/tools/make-edid.py" /lib/firmware/edid/pitv-1080p.bin
cp -n "$CMDLINE" "$CMDLINE.before-edid" || true
grep -q "drm.edid_firmware" "$CMDLINE" || sed -i "1 s|\$| $ARG|" "$CMDLINE"
echo "Done. Restarting in 5 seconds; the TV should then get full HD."
sleep 5
systemctl reboot
