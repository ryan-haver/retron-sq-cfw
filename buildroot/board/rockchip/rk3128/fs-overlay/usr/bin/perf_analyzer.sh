#!/bin/sh
# Optional CSV collection for scripts/telemetry/plot_telemetry.py.
# Missing zswap counters are blank. Never mount debugfs or invent readings.
set -eu
case "${1:-}" in --once|'') ;; *) echo "Usage: $0 [--once]" >&2; exit 2 ;; esac
. /etc/retron-storage.sh
userdata_ready || { echo 'No verified userdata mount.' >&2; exit 1; }
umask 077
exec 9>/run/perf_analyzer.lock
flock -n 9 || exit 1
dir=$USERDATA/system
[ ! -L "$dir" ] && mkdir -p "$dir" || exit 1
log=$dir/perf_telemetry.csv
header=timestamp,mem_total,mem_free,mem_avail,mem_cached,swap_total,swap_free,zswap_stored_pages,zswap_pool_size,zswap_limit_hits,zswap_rejects
[ ! -L "$log" ] || exit 1
if [ -e "$log" ]; then
    [ -f "$log" ] && [ "$(head -n 1 "$log")" = "$header" ] ||
        { echo 'Preserving existing file with unexpected CSV header.' >&2; exit 1; }
else
    (set -C; printf '%s\n' "$header" > "$log") || exit 1
fi

counter() {
    value=$(cat "/sys/kernel/debug/zswap/$1" 2>/dev/null) || return 0
    case "$value" in ''|*[!0-9]*) return 0 ;; esac
    printf '%s' "$value"
}

while :; do
    userdata_ready && [ ! -L "$dir" ] && [ ! -L "$log" ] && [ -f "$log" ] || exit 1
    [ "$(stat -c %s "$log")" -lt 1048576 ] ||
        { echo 'CSV reached 1 MiB. Archive it before restarting.' >&2; exit 1; }
    stats=$(awk '
        BEGIN {n=split("MemTotal: MemFree: MemAvailable: Cached: SwapTotal: SwapFree:", keys, " ")}
        $2~/^[0-9]+$/ && $3=="kB" {values[$1]=$2}
        END {
            for (i=1; i<=n; i++) {
                if (!(keys[i] in values)) exit 1
                printf "%s%s", (i>1 ? "," : ""), values[keys[i]]
            }
        }' /proc/meminfo)
    pages=$(counter stored_pages)
    pool=$(counter pool_total_size)
    if [ -z "$pages" ] || [ -z "$pool" ]; then pages=; pool=; fi
    line="$(date '+%Y-%m-%d %H:%M:%S'),$stats,$pages,$pool,$(counter pool_limit_hit),$(counter reject_alloc_fail)"
    printf '%s\n' "$line" >> "$log"
    printf '%s\n' "$line"
    [ "${1:-}" != --once ] || break
    sleep 2
done
