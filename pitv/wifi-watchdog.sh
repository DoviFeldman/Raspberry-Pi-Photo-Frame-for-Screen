#!/bin/sh
# Pi Photo TV wifi watchdog (home wifi version only).
# Why: if a reconnect to the house wifi times out during the WPA handshake
# (weak signal), wpa_supplicant calls it a wrong password, NetworkManager asks
# for a new one, nobody answers, and it blocks that wifi until a reboot
# ("no-secrets"). autoconnect-retries 0 does not cover that case.
# What: runs every minute; if wlan0 has been offline for 2+ minutes, it brings
# the saved wifis up by hand, highest priority first, which clears the block.

CONFIG=/var/lib/pitv/config.json
STAMP=/run/pitv-wifi-offline-since
GRACE=120

# Own wifi version: wlan0 being off a hotspot is normal there, leave it alone.
grep -q '"network_mode": *"home"' "$CONFIG" 2>/dev/null || exit 0

state=$(nmcli -t -g GENERAL.STATE device show wlan0 2>/dev/null)
case "$state" in
  100*) rm -f "$STAMP"; exit 0 ;;   # connected
esac

now=$(date +%s)
[ -f "$STAMP" ] || echo "$now" > "$STAMP"
since=$(cat "$STAMP")
[ $((now - since)) -ge $GRACE ] || exit 0

echo "wlan0 offline for $((now - since))s (state: $state), reconnecting"
nmcli -t -g UUID,TYPE,AUTOCONNECT-PRIORITY connection show |
  awk -F: '$2 == "802-11-wireless" {print $3, $1}' | sort -rn |
  while read -r prio uuid; do
    [ "$(nmcli -g 802-11-wireless.mode connection show "$uuid")" = "ap" ] && continue
    name=$(nmcli -g connection.id connection show "$uuid")
    if nmcli --wait 40 connection up "$uuid" >/dev/null 2>&1; then
      echo "reconnected to \"$name\""
      rm -f "$STAMP"
      exit 0
    fi
    echo "could not join \"$name\" (not in range, or failed)"
  done
exit 0
