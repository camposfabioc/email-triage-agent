#!/usr/bin/env bash
# Network watchdog for the EmailTriage Pi.
#
# Runs from root's cron every 5 minutes (/etc/cron.d/net-watchdog). If the default
# gateway stops answering, it reconnects the cable (eth0) and Wi-Fi (wlan0)
# interfaces. If the gateway is still unreachable
# after FAIL_LIMIT consecutive checks, it reboots. It reboots at most once per
# REBOOT_COOLDOWN seconds, so a long router outage can't cause a reboot loop.
#
# Install: see docs/runbook.md, section "Hardening".
# Logs:    journalctl -t net-watchdog

set -u

IFACES="eth0 wlan0"    # interfaces missing on this machine are skipped
FAIL_LIMIT=3            # 3 checks x 5 min = ~15 min without network before rebooting
MIN_UPTIME=600          # leave the network alone for the first 10 min after boot
REBOOT_COOLDOWN=3600    # at most one watchdog reboot per hour

STATE_DIR=/var/lib/net-watchdog
FAILS_FILE=$STATE_DIR/fails
REBOOT_FILE=$STATE_DIR/last-reboot

log() { logger -t net-watchdog "$*"; }

mkdir -p "$STATE_DIR"
fails=$(cat "$FAILS_FILE" 2>/dev/null || echo 0)

gw=$(ip -4 route show default | awk '{print $3; exit}')
if [ -n "$gw" ] && ping -c 3 -W 2 -q "$gw" >/dev/null 2>&1; then
    [ "$fails" -ne 0 ] && log "gateway $gw reachable again after $fails failed check(s)"
    echo 0 > "$FAILS_FILE"
    exit 0
fi

uptime_s=$(cut -d. -f1 /proc/uptime)
[ "$uptime_s" -lt "$MIN_UPTIME" ] && exit 0

fails=$((fails + 1))
echo "$fails" > "$FAILS_FILE"

now=$(date +%s)
last_reboot=$(cat "$REBOOT_FILE" 2>/dev/null || echo 0)

if [ "$fails" -ge "$FAIL_LIMIT" ] && [ $((now - last_reboot)) -ge "$REBOOT_COOLDOWN" ]; then
    log "gateway ${gw:-<none>} unreachable for $fails checks, rebooting"
    echo 0 > "$FAILS_FILE"
    echo "$now" > "$REBOOT_FILE"
    systemctl reboot
    exit 0
fi

for iface in $IFACES; do
    [ -e "/sys/class/net/$iface" ] || continue
    log "gateway ${gw:-<none>} unreachable (check $fails/$FAIL_LIMIT), reconnecting $iface"
    nmcli device disconnect "$iface" >/dev/null 2>&1
    sleep 5
    nmcli device connect "$iface" >/dev/null 2>&1 || log "nmcli device connect $iface failed"
done
