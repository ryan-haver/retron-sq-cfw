#!/bin/sh
# Installed as /etc/check_dumper.sh, not sourced from writable userdata.
# The action lock, PID birth check and bounded logger follow the project's
# recovery lifecycle. Only the service owns emulator startup and termination.
. /etc/retron-storage.sh
RUN=/run/retron
PROC=/proc
EMU=/usr/bin/retroarch
RESCUE=/usr/bin/sq-rescue
CORES=/usr/lib/libretro
PROBE=/usr/bin/cartridge_mount.sh
AUDIO=/usr/bin/drm-hotplug.sh
CFG="$USERDATA/retroarch/retroarch.cfg"

process_birth() (
    case "$1" in ''|*[!0-9]*|0|1) exit 1 ;; esac
    line=$(cat "$PROC/$1/stat" 2>/dev/null) || exit 1
    # proc stat field 2 is parenthesized and may include spaces and ')'.
    set -f
    # Split the numeric fields after the final parenthesis, with globbing off.
    # shellcheck disable=SC2086
    set -- ${line##*) }
    [ "$#" -ge 20 ] && [ "$1" != Z ] || exit 1
    shift 19
    case "$1" in ''|*[!0-9]*) exit 1 ;; esac
    printf '%s\n' "$1"
)

game_alive() {
    [ -f "$RUN/game.pid" ] || return 1
    read -r pid birth < "$RUN/game.pid" || return 1
    current=$(process_birth "$pid") || return 1
    [ "$birth" = "$current" ]
}

handles_term() {
    # The stock frontend installs its exit handler during display setup.
    # Before then SIGTERM can bypass the save path. Require signal 15 in
    # Linux's caught-signal mask (bit 14), then recheck the process birth.
    awk '
        $1=="SigCgt:" {
            n++
            if (NF==2 && length($2)==16 && $2~/^[[:xdigit:]]+$/ &&
                substr($2,13,1)~/^[4567cdefCDEF]$/) caught=1
        }
        END {exit n!=1 || !caught}' "$PROC/$1/status"
}

write_game_config() {
    # RetroArch 1.7.4 reloads the base config when it finds a core-specific
    # .cfg, discarding appended save paths. Keep automatic overrides for menu
    # sessions only. Both directories must exist before the frontend starts.
    for dir in "$USERDATA/saves/$1" "$USERDATA/states/$1"; do
        [ ! -L "$dir" ] && mkdir -p "$dir" || return 1
    done
    printf 'auto_overrides_enable = "false"\nsavefile_directory = "%s"\nsavestate_directory = "%s"\n' \
        "$USERDATA/saves/$1" "$USERDATA/states/$1"
}

drop_direct_reader() {
    if [ -n "$held" ]; then
        finish_reader "$held" 2>>"$RUN/cartridge.log" || :
    fi
}

launch() {
    held=
    selection=$1
    content=$2
    archived=0
    if game_alive; then
        case "$selection" in auto|menu) return 0 ;; esac
        echo 'Emulator busy. Stop it before changing content.' >&2
        return 75
    fi
    if [ -e "$RUN/sync.failed" ] || { [ -e "$RUN/started" ] && [ ! -s "$RUN/exited" ]; }; then
        echo 'Previous start, exit or save sync is unconfirmed.' >&2
        return 1
    fi
    resume_userdata && prepare_userdata && [ -x "$EMU" ] || return 1
    browser="$USERDATA/rom"
    if roms_ready && [ -d "$ROMS/Roms" ]; then browser="$ROMS/Roms"; fi
    if [ "$selection" = auto ]; then
        # A report must never see a partially written probe, especially
        # during the long second read of a 32 MiB cartridge on Reset.
        probe=$(mktemp "$RUN/.probe-XXXXXX") || return 1
        # Only a direct launch needs the USB volume beyond the probe. Pass
        # ownership separately so it can never become part of a game path.
        content=$("$PROBE" probe --handoff 2>"$probe" 3>"$probe.held") || content=
        if [ -s "$probe.held" ]; then
            read -r held < "$probe.held" || return 1
            trap 'drop_direct_reader' EXIT
        fi
        rm -f "$probe.held" || return 1
        mv -f "$probe" "$RUN/cartridge.log" || return 1
        rm -f "$RUN/reader-late.log" || return 1
        if [ -n "$content" ]; then
            name=${content##*/}
            case "$content" in
                "$USERDATA/rom/Nintendo - Game Boy/"?*|\
                "$USERDATA/rom/Nintendo - Game Boy Color/"?*|\
                "$USERDATA/rom/Nintendo - Game Boy Advance/"?*)
                    archived=1
                    [ ! -L "$content" ] && [ "$(readlink -f "$content")" = "$content" ] || return 1
                    name="${name% \[*\].*}.${name##*.}" ;;
                "$CART"/*) ;;
                *) return 1 ;;
            esac
            case "$content" in
                # On the SQ, gpSP can fault after a core switch with its
                # recompiler on. mGBA ran the same game at normal speed.
                *.[gG][bB][aA]) selection=mgba ;;
                *.[gG][bB]|*.[gG][bB][cC]) selection=vbam ;;
                *) return 1 ;;
            esac
            # Preserve the stock compatibility list without treating a
            # cartridge title as a pattern or an option.
            if [ -f "$USERDATA/gb.txt" ] && [ ! -L "$USERDATA/gb.txt" ] &&
                grep -Fqix -e "$name" "$USERDATA/gb.txt"; then
                selection=mgba
            fi
        else
            selection=menu
        fi
    elif [ "$selection" != menu ]; then
        content=$(readlink -f "$content") || return 1
        case "$content" in
            "$USERDATA/rom/"*) ;;
            "$ROMS/Roms/"*) roms_ready || return 1 ;;
            *) echo 'Select a game from local rom or SD Roms.' >&2; return 1 ;;
        esac
    fi
    printf 'rgui_browser_directory = "%s"\n' "$browser" > "$RUN/content.cfg" || return 1
    if [ "$selection" = menu ]; then
        set -- --menu
    else
        case "$selection:$content" in
            vbam:*.[gG][bB]|vbam:*.[gG][bB][cC]|gambatte:*.[gG][bB]|gambatte:*.[gG][bB][cC]|\
            mgba:*.[gG][bB]|mgba:*.[gG][bB][cC]|mgba:*.[gG][bB][aA]|gpsp:*.[gG][bB][aA]|\
            fceumm:*.[nN][eE][sS]|snes9x2005:*.[sS][fmFM][cC]) ;;
            *) echo 'Unsupported core or game extension.' >&2; return 2 ;;
        esac
        core="$CORES/${selection}_libretro.so"
        [ -f "$core" ] && [ -s "$core" ] && [ -f "$content" ] && [ -s "$content" ] || return 1
        # Same filenames on different media must not overwrite each other's saves.
        hash=$(sha256sum < "$content") || return 1
        hash=${hash%% *}
        [ "${#hash}" -eq 64 ] || return 1
        if [ "$archived" = 1 ]; then
            short=$(printf '%.12s' "$hash")
            case "$content" in *" [$short]."*) ;; *) return 1 ;; esac
            # This verified archive name already includes its content hash.
            # The menu and the automatic launch share a single save and state.
            echo 'Verified local cartridge copy' >> "$RUN/cartridge.log"
        else
            write_game_config "$hash" >> "$RUN/content.cfg" || return 1
        fi
        set -- -L "$core" "$content"
    fi
    "$AUDIO" || echo 'Audio routing unavailable.' >&2
    if [ -f "$RUN/splash.time" ]; then /etc/init.d/S12splash handoff || :; fi
    rm -f "$RUN/log.pipe" "$RUN/stop.request" "$RUN/exited" "$RUN/game.pid" \
        "$RUN/video-failure.log" "$RUN/recovery.log" "$RUN/retroarch.last" || return 1
    mkfifo "$RUN/log.pipe" && : > "$RUN/started" || return 1
    (
        frontend=$EMU
        retried=0
        while :; do
            # Keep startup available to READY and LATE. Preserve the last
            # 32 KiB of overflow at exit so a later core switch is visible.
            # Continue draining even on a log write failure.
            (
                head -c 131072 > "$RUN/retroarch.log"
                # Some tail implementations wait on an already drained FIFO.
                # Give tail a fresh pipe. sq-report skips the first partial line.
                { printf '\n'; cat; } | tail -c 32768 > "$RUN/retroarch.last" || cat > /dev/null
            ) < "$RUN/log.pipe" &
            logger=$!
            HOME="$USERDATA" XDG_CONFIG_HOME="$USERDATA" \
                "$frontend" -v -c "$CFG" --appendconfig "$RUN/content.cfg" "$@" \
                < /dev/null > "$RUN/log.pipe" 2>&1 &
            child=$!
            if tick=$(process_birth "$child"); then
                printf '%s %s\n' "$child" "$tick" > "$RUN/game.pid"
            fi
            wait "$child"
            result=$?
            wait "$logger"
            # One recovery attempt per session. Never restart a game, replay
            # a cartridge, or relaunch after Quit, a stop request or a bad sync.
            if [ "$retried" = 0 ] && [ "$result" -eq 1 ] && [ "$frontend" = "$EMU" ] &&
                [ -x "$RESCUE" ] && [ ! -e "$RUN/stop.request" ] &&
                grep -Fq '[ERROR] Fatal error received in: "video_driver_init_internal()"' "$RUN/retroarch.log" &&
                grep -Fq '[ERROR] [Video]:' "$RUN/retroarch.log" &&
                userdata_ready && sync && [ ! -e "$RUN/stop.request" ]; then
                mv "$RUN/retroarch.log" "$RUN/video-failure.log" || break
                rm -f "$RUN/retroarch.last" || break
                echo 'Video startup failed. Opening the stock 1.7.4 menu once.' > "$RUN/recovery.log"
                printf 'rgui_browser_directory = "%s"\n' "$browser" > "$RUN/content.cfg" || break
                frontend=$RESCUE
                set -- --menu
            elif [ "$retried" = 0 ] && [ "$result" -eq 139 ] &&
                [ "$selection" = menu ] && [ "$frontend" = "$EMU" ] &&
                [ -x "$RESCUE" ] && [ ! -e "$RUN/stop.request" ] &&
                grep -Fq 'Loading dynamic libretro core from:' "$RUN/retroarch.log" "$RUN/retroarch.last" &&
                userdata_ready && sync && [ ! -e "$RUN/stop.request" ]; then
                # This was observed on the SQ when switching mGBA -> gpSP.
                # Retain the evidence before a clean, content-free menu start.
                echo 'Core session exited 139. Requesting a fresh menu once.' > "$RUN/recovery.log" || break
                /usr/bin/sq-report FAULT || break
                [ ! -e "$RUN/stop.request" ] || break
                userdata_ready || break
                set -- --menu
            else
                break
            fi
            retried=1
        done
        drop_direct_reader
        # Keep the failure separate from the emulator's own exit status.
        # Never acknowledge a clean exit if we cannot even record the error.
        sync || { : > "$RUN/sync.failed" || exit 1; }
        # Stop waits for exited. Publish it only after the old report has
        # finished, so it cannot race a new probe or replace its status.
        printf '%s\n' "$result" > "$RUN/exit.code" || exit 1
        /usr/bin/sq-report EXIT || :
        if [ "$result" -eq 0 ] && [ ! -e "$RUN/stop.request" ]; then
            release_userdata || :
        fi
        mv -f "$RUN/exit.code" "$RUN/exited" || exit 1
    ) 9>&- < /dev/null > /dev/null 2>&1 &
    # The supervisor owns any direct reader until the frontend exits.
    trap - EXIT
    attempts=0
    while [ "$attempts" -lt 30 ]; do
        sleep 0.1
        [ ! -s "$RUN/exited" ] || { echo 'RetroArch exited during startup.' >&2; return 1; }
        game_alive && return 0
        attempts=$((attempts + 1))
    done
    echo 'RetroArch did not acknowledge startup.' >&2
    return 1
}

stop_game() {
    [ -e "$RUN/started" ] || return 0
    if game_alive && [ ! -e "$RUN/stop.request" ]; then
        if ! handles_term "$pid" || ! game_alive; then
            echo 'Safe exit unavailable. Quit from the RetroArch menu.' >&2
            return 1
        fi
        # A second TERM can force an immediate exit in the stock signal handler.
        : > "$RUN/stop.request" || return 1
        kill -TERM "$pid" || return 1
    fi
    attempts=0
    while [ "$attempts" -lt 100 ]; do
        if [ -s "$RUN/exited" ] && ! game_alive; then
            if [ -e "$RUN/sync.failed" ]; then
                sync || { echo 'Save sync failed. No replacement started.' >&2; return 1; }
                rm -f "$RUN/sync.failed" || return 1
            fi
            rm -f "$RUN/started" "$RUN/game.pid" "$RUN/log.pipe" || return 1
            [ "$(cat "$RUN/exited")" = 0 ] || {
                echo 'Unexpected emulator exit. Check saves before restarting.' >&2
                return 1
            }
            return 0
        fi
        sleep 0.1
        attempts=$((attempts + 1))
    done
    echo 'Save flush or exit unconfirmed. No replacement started.' >&2
    return 1
}

service_action() (
    umask 077
    mkdir -p "$RUN" || exit 1
    exec 9>"$RUN/action.lock"
    flock -n 9 || exit 75
    case "$1" in
        start) shift; launch "$@" ;;
        stop) stop_game ;;
        reset)
            stop_game && launch auto || exit $?
            /usr/bin/sq-report RESET || :
            ;;
    esac
)
RunGame() { service_action start "${1:-auto}" "${2:-}"; }
KillGame() { service_action stop; }
ResetROM() { service_action reset; }
