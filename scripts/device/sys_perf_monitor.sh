#!/bin/sh
# Read-only device monitor. Keep perf_telemetry.sh alongside this file.
set -eu
case "${1:-}" in --once|'') ;; *) echo "Usage: $0 [--once]" >&2; exit 2 ;; esac
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd -P)
while :; do
    if [ -t 1 ] && [ "${1:-}" != --once ]; then printf '\033[2J\033[H'; fi
    printf 'RetroN SQ live monitor\n'
    sh "$here/perf_telemetry.sh" --sample || {
        echo 'Could not obtain a consistent sample.' >&2
        [ "${1:-}" != --once ] || exit 1
    }
    printf 'Free RAM includes buffers and cache.\n'
    for core in /sys/devices/system/cpu/cpu[0-9]*; do
        [ -d "$core" ] || continue
        if khz=$(cat "$core/cpufreq/scaling_cur_freq" 2>/dev/null); then
            case "$khz" in ''|*[!0-9]*) continue ;; esac
            printf '%s %s MHz\n' "${core##*/}" "$((khz / 1000))"
        fi
    done
    # The stock audio driver is built in. Inspect the actual PCM endpoints
    # instead of looking for an entry in lsmod.
    found=no
    for params in /proc/asound/card*/pcm*p/sub*/hw_params; do
        [ -r "$params" ] || continue
        found=yes
        printf '%s\n' "$params"
        cat "$params" || echo 'Playback state changed.'
    done
    [ "$found" = yes ] || echo 'ALSA playback information unavailable.'
    [ "${1:-}" != --once ] || break
    sleep 1
done
