#!/bin/sh
# Optional text telemetry logger. Run on the device after userdata is ready.
set -eu
case "${1:-}" in
    --sample|--once|'') ;;
    *) echo "Usage: $0 [--sample|--once]" >&2; exit 2 ;;
esac

cpu_delta() {
    # Include nice, IRQ and steal ticks. Guest ticks already count in user/nice.
    printf '%s\n%s\n' "$1" "$2" | awk '
        $1!="cpu" || NF<5 {exit 1}
        {
            busy=$2+$3+$4+$7+$8+$9
            idle=$5+$6
            if (NR==1) {b=busy; i=idle; next}
            total=busy-b+idle-i
            if (busy<b || idle<i || total<=0) exit 1
            print int(100*(busy-b)/total)
        }'
}

sample() {
    read -r first < /proc/stat
    sleep 0.1
    read -r second < /proc/stat
    usage=$(cpu_delta "$first" "$second") || return 1
    memory=$(awk '
        $1=="MemTotal:" {total=$2}
        $1=="MemFree:" {free_mem=$2}
        $1=="Buffers:" {buffers=$2}
        $1=="Cached:" {cache=$2}
        END {
            if (!total || free_mem=="" || buffers=="" || cache=="") exit 1
            printf "%dMB/%dMB", (free_mem+buffers+cache)/1024, total/1024
        }' /proc/meminfo) || return 1
    freq=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null || echo 0)
    case "$freq" in ''|*[!0-9]*) freq=0 ;; esac
    gov=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo unknown)
    pid=$(pidof retroarch || true)
    case "$pid" in
        '') status='IDLE (No Emulation Active)' ;;
        *[!0-9]*) echo 'Multiple emulators found, skipping ambiguous sample.' >&2; return 1 ;;
        *)
            status=$(awk -v pid="$pid" '
                $1=="VmRSS:" {rss=$2}
                $1=="Threads:" {threads=$2}
                $1=="State:" {state=$2}
                END {
                    if (rss=="" || !threads || state=="") exit 1
                    printf "RUNNING | PID: %s | RSS: %dMB | Threads: %d | State: %s",
                           pid, rss/1024, threads, state
                }' "/proc/$pid/status") || return 1 ;;
    esac
    printf '[%s] CPU-Load: %s%% | Core0: %sMHz (%s) | Free-RAM: %s | Emulation: %s\n' \
        "$(date '+%Y-%m-%d %H:%M:%S')" "$usage" "$((freq / 1000))" "$gov" "$memory" "$status"
}

# A console display must not mount a volume or start a second logger.
if [ "${1:-}" = --sample ]; then sample; exit $?; fi
. /etc/retron-storage.sh
userdata_ready || { echo 'No verified userdata mount.' >&2; exit 1; }
umask 077
log="$USERDATA/perf_telemetry.log"
[ ! -L "$log" ] && { [ ! -e "$log" ] || [ -f "$log" ]; } || exit 1
exec 9>/run/perf_telemetry.lock
flock -n 9 || exit 1
session=new
while :; do
    userdata_ready || exit 1
    [ ! -L "$log" ] || exit 1
    if [ -e "$log" ]; then
        [ -f "$log" ] && [ "$(stat -c %s "$log")" -lt 1048576 ] ||
            { echo 'Invalid or full telemetry log. Archive it before restarting.' >&2; exit 1; }
    fi
    if line=$(sample); then
        if [ "$session" = new ]; then
            printf '=== Telemetry Logging Session Initialized: %s ===\n' "$(date)" >> "$log"
            session=started
        fi
        printf '%s\n' "$line" >> "$log"
    elif [ "${1:-}" = --once ]; then
        exit 1
    fi
    [ "${1:-}" != --once ] || exit 0
    sleep 15
done
