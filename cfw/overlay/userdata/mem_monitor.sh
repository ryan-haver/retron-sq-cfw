#!/bin/sh
# Manual 5-second RAM samples. Preserve prior sessions and bound disk use.
set -eu
case "${1:-}" in --once|'') ;; *) echo "Usage: $0 [--once]" >&2; exit 2 ;; esac
. /etc/retron-storage.sh
umask 077
exec 9>/run/ram_monitor.lock
flock -n 9 || exit 1
log=$USERDATA/ram_monitor.log

while :; do
    userdata_ready && [ ! -L "$log" ] || exit 1
    if [ -e "$log" ]; then
        [ -f "$log" ] && [ "$(stat -c %s "$log")" -lt 1048576 ] ||
            { echo 'Invalid or full RAM log. Preserve it before restarting.' >&2; exit 1; }
    fi
    available=$(awk '
        $1=="MemAvailable:" {print int($2/1024); found=1}
        END {if (!found) exit 1}' /proc/meminfo)
    pid=$(pidof retroarch || true)
    case "$pid" in
        '') status='RetroArch not running' ;;
        *[!0-9]*) status='Multiple RetroArch processes' ;;
        *)
            status=$(awk -v pid="$pid" '
                $1=="VmSize:" {v=$2}
                $1=="VmRSS:" {r=$2}
                END {
                    if (r=="" || v=="") exit 1
                    printf "RetroArch running (PID: %s, VSZ: %dMB, RSS: %dMB)", pid, v/1024, r/1024
                }' "/proc/$pid/status") || status='Process changed while sampling' ;;
    esac
    line="[$(date '+%Y-%m-%d %H:%M:%S')] Avail Mem: ${available}MB | $status"
    if [ "$available" -lt 15 ]; then line="$line [WARNING: LOW MEMORY]"; fi
    printf '%s\n' "$line" >> "$log"
    printf '%s\n' "$line"
    [ "${1:-}" != --once ] || break
    sleep 5
done
