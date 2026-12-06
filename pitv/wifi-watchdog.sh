#!/bin/sh
# Wifi watchdog (home wifi version). Run every minute by
# pitv-wifi-watchdog.timer, first run 3 minutes after boot.
#
# Why: after a weak-signal drop, a reconnect can time out mid handshake.
# wpa_supplicant then calls the password wrong, NetworkManager asks for a
# new one, nobody can answer on a TV, and it stops auto-connecting to that
# wifi ("no-secrets"; autoconnect-retries 0 doesn't cover it). The Pi
# stayed offline for hours until replugged. Bringing a wifi up by hand
# clears that block.
#
# What: if wlan0 has been offline for 2 minutes or more, bring up the
# saved wifis by hand, highest priority first (house wifi 20, hotspot 10,
# others 5), stopping at the first one that works. Does nothing in the own
# wifi version. Logs: journalctl -u pitv-wifi-watchdog
#
# NOTE: rewritten from the notes of the version tested on the Pi on
# Dec 5, 2026 (that file wasn't at hand). Same behaviour, not yet
# tested itself.

OFFLINE_LIMIT=120
STATE=/run/pitv/wifi-offline-since
CONFIG=/var/lib/pitv/config.json

# Only the home wifi version. (Missing setting = own wifi, see common.py.)
MODE=$(python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("network_mode", ""))
except Exception: print("")' "$CONFIG" 2>/dev/null)
[ "$MODE" = "home" ] || exit 0

mkdir -p /run/pitv
NOW=$(date +%s)
STATE_LINE=$(nmcli -g GENERAL.STATE device show wlan0 2>/dev/null)
case "$STATE_LINE" in
  100*)  # 100 (connected)
    rm -f "$STATE"
    exit 0 ;;
esac

if [ ! -f "$STATE" ]; then
  echo "$NOW" > "$STATE"
  exit 0
fi
SINCE=$(cat "$STATE" 2>/dev/null || echo "$NOW")
OFFLINE=$((NOW - SINCE))
[ "$OFFLINE" -ge "$OFFLINE_LIMIT" ] || exit 0

echo "wlan0 offline for ${OFFLINE}s (state: ${STATE_LINE}), reconnecting"

# Saved wifi connections with their priority, highest first. Skip any
# access point connections (those are not wifis to join).
nmcli -t -f NAME,TYPE,AUTOCONNECT-PRIORITY connection show 2>/dev/null |
  awk -F: '$2 == "802-11-wireless" { print $3 "\t" $1 }' |
  sort -t "$(printf '\t')" -k1,1nr |
  cut -f2- |
  while IFS= read -r NAME; do
    [ -n "$NAME" ] || continue
    WMODE=$(nmcli -g 802-11-wireless.mode connection show "$NAME" 2>/dev/null)
    [ "$WMODE" = "ap" ] && continue
    if nmcli -w 40 connection up id "$NAME" >/dev/null 2>&1; then
      echo "reconnected to \"$NAME\""
      rm -f "$STATE"
      exit 0
    fi
    echo "could not join \"$NAME\", trying the next one"
  done

# Still offline: keep the start time, so the next run (1 minute) tries again.
exit 0
