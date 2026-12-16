#!/bin/sh
# Snapshot only standard test progress and this boot's bounded SQ reports.
# Runs locally, receives no arguments or data from the network.
set -eu
umask 027
home=/run/sq-ssh
net=/run/sq-ethernet
run=/run/retron
. /etc/retron-storage.sh
[ -d "$home/reports" ] || exit 1
exec 7>"$net/snapshot.lock"
n=0
until flock -n 7; do
    n=$((n+1))
    [ "$n" -lt 20 ] || exit 1
    sleep 0.1
done

save() {
    tmp=$(mktemp "$home/.capture-XXXXXX") || return 1
    cat > "$tmp" && chown 0:727 "$tmp" && chmod 640 "$tmp" &&
        mv -f "$tmp" "$home/$1" || { rm -f "$tmp"; return 1; }
}

show() {
    printf '%s ' "$1"
    if [ -r "$2" ] && [ ! -L "$2" ]; then
        head -c 128 "$2" | tr -cd 'A-Za-z0-9 ./_-'
    else
        printf 'unknown'
    fi
    printf '\n'
}

inputs() {
    for node in /sys/bus/usb/devices/*; do
        case "$(readlink -f "$node")" in
            */10180000.usb/*) ;;
            *) continue ;;
        esac
        [ -r "$node/idVendor" ] && [ -r "$node/idProduct" ] || continue
        printf 'USB %s %s:%s\n' "${node##*/}" "$(cat "$node/idVendor")" "$(cat "$node/idProduct")"
    done
    grep -E '^(I:|H:|B: (EV|ABS)=)' /proc/bus/input/devices 2>/dev/null | head -c 3072
}

status() {
    show build /etc/sq-build
    show boot "$run/report.number"
    show uptime /proc/uptime
    show sq "$run/status"
    show driver "$net/driver"
    show network "$net/status"
    show exit "$run/exited"
    # Only fixed labels and numbers. Do not expose process arguments,
    # save names, raw RTC identifiers or arbitrary sysfs contents.
    if [ -f "$run/clock.log" ] && [ ! -L "$run/clock.log" ]; then
        awk -F= '
            /^clock_source=(build|kernel|unset)$/ { source=$2 }
            /^clock_resumed_from=[0-9]+$/ { resumed=1 }
            END { if (source) print "clock", (source=="build" && resumed ? "report" : source) }
        ' "$run/clock.log"
    fi
    # Compare repeated menu returns with the same core and display mode.
    # Shared pages, anonymous memory and the contiguous pool can move
    # independently of the frontend's resident size. These figures overlap.
    awk '
        BEGIN {
            label["MemAvailable:"]="available_kib"
            label["Shmem:"]="shared_kib"
            label["AnonPages:"]="anonymous_kib"
            label["Cached:"]="cached_kib"
            label["SUnreclaim:"]="unreclaimable_slab_kib"
            label["CmaFree:"]="cma_free_kib"
            label["SwapFree:"]="swap_free_kib"
        }
        NF==3 && ($1 in label) && $2~/^[0-9]+$/ && length($2)<=10 && $3=="kB" {
            print label[$1], $2
            delete label[$1]
        }
    ' /proc/meminfo 2>/dev/null || :
    for metric in cpu_khz gpu_hz; do
        case "$metric" in
            cpu_khz) file=/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq ;;
            gpu_hz) file=/sys/class/devfreq/10091000.gpu/cur_freq ;;
        esac
        awk -v label="$metric" 'NR==1 && /^[0-9]+$/ && length($1)<=10 {
            print label, $1
        }' "$file" 2>/dev/null || :
    done
    for flag in started stop.request sync.failed report.late recovery.log; do
        if [ -e "$run/$flag" ]; then echo "flag $flag"; fi
    done
    if [ -s "$run/exited" ] && grep -qx 0 "$run/exited" &&
       [ -f "$run/userdata.unmounted" ] && [ ! -e "$run/sync.failed" ] &&
       awk '$5=="/" {root=1} $5=="/userdata" {busy=1} END {exit !(root && !busy)}' /proc/self/mountinfo; then
        echo 'userdata RELEASED'
    elif userdata_ready; then
        echo 'userdata MOUNTED'
    else
        echo 'userdata UNKNOWN'
    fi
    # Never report process arguments, arbitrary paths or a user's game title.
    if [ -r "$run/game.pid" ] && [ ! -e "$run/exited" ] &&
       read -r pid birth < "$run/game.pid"; then
        case "$pid" in ''|*[!0-9]*) return 0 ;; esac
        case "$birth" in ''|*[!0-9]*) return 0 ;; esac
        # RESET can replace the frontend between snapshots. Match the
        # launcher's start tick, even when the name contains spaces or ')'.
        awk -v birth="$birth" '
            sub(/^.*\) /, "") && NF >= 20 && $1 != "Z" && $20 == birth { ok=1 }
            END { exit !(NR == 1 && ok) }
        ' "/proc/$pid/stat" 2>/dev/null || return 0
        case "$(readlink "/proc/$pid/exe" 2>/dev/null)" in
            /usr/bin/retroarch) echo 'frontend retroarch' ;;
            /usr/bin/sq-rescue) echo 'frontend recovery' ;;
            *) return 0 ;;
        esac
        awk 'NF==3 && $2~/^[0-9]+$/ && length($2)<=10 && $3=="kB" {
            if ($1=="VmRSS:" && !rss++) print "frontend_kib", $2
            if ($1=="VmSize:" && !size++) print "frontend_virtual_kib", $2
        }' "/proc/$pid/status" 2>/dev/null || :
        awk '$NF ~ /^\/usr\/lib\/libretro\/(sqcheck|mgba|gpsp|vbam|snes9x2005|fceumm|gambatte)_libretro\.so$/ {
            split($NF, a, "/"); print "core " a[5]; exit
        }' "/proc/$pid/maps" 2>/dev/null || :
    fi
}

progress() {
    show boot "$run/report.number"
    for name in "SQ Hardware Check" "SQ Path"; do
        file="$USERDATA/saves/$name.srm"
        [ -f "$file" ] && [ ! -L "$file" ] || continue
        size=$(stat -c %s "$file") || continue
        case "$name/$size" in
            "SQ Hardware Check/32"|"SQ Path/32768"|"SQ Path/8192") ;;
            *) continue ;;
        esac
        # Accept just the two original test file headers, never a save payload.
        head -c 6 "$file" | hexdump -v -e '6/1 "%u " "\n"' | awk -v name="$name" '
            NF==6 && $1==83 && $2==81 && $3==67 && $4==49 && name=="SQ Hardware Check" {
                printf "marker %03d\n", $5
            }
            NF==6 && $1==83 && $2==81 && $3==80 && $4==1 && name=="SQ Path" && $5+$6==255 {
                printf "score %02d\n", $5
            }'
    done
    file="$USERDATA/states/SQ Hardware Check.state"
    if [ -f "$file" ] && [ ! -L "$file" ] && [ -s "$file" ]; then
        echo 'SQ Check state present'
    fi
}

status | save status
inputs | save inputs
if userdata_ready && [ ! -L "$USERDATA/SQREPORT" ] && [ -s "$run/report.number" ]; then
    read -r boot < "$run/report.number"
    case "$boot" in ''|*[!0-9]*|0*|??????????*) exit 1 ;; esac
    for name in START READY LATE CART RESET FAULT EXIT; do
        file="$USERDATA/SQREPORT/B$((boot%4))$name.TXT"
        [ -f "$file" ] && [ ! -L "$file" ] || continue
        [ "$(stat -c %s "$file")" -le 127000 ] || continue
        # Read one complete revision before validation in case RESET replaces it.
        head -c 127001 "$file" > "$net/report.tmp" || continue
        [ "$(head -n 3 "$net/report.tmp")" = "$(printf 'RetroN SQ report v1\nboot=%s\nphase=%s' "$boot" "$name")" ] &&
            [ "$(tail -n 1 "$net/report.tmp")" = '[end]' ] || continue
        save "reports/$name" < "$net/report.tmp"
    done
    rm -f "$net/report.tmp"
    if [ ! -L "$USERDATA/saves" ] && [ ! -L "$USERDATA/states" ]; then
        progress | save progress
    fi
fi
if [ ! -f "$home/progress" ]; then echo 'progress unavailable' | save progress; fi
for name in START READY LATE CART RESET FAULT EXIT; do
    if [ -s "$home/reports/$name" ]; then
        # Include a digest so the PC can detect incomplete transfers.
        (cd "$home/reports" && sha256sum "$name")
    fi
done | save reports/index
