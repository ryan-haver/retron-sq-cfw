#!/bin/sh
# Stock RunGame/KillGame/ResetROM interface, restricted to local recovery.
# RQ_ROOT is a disposable host-test root; production leaves it empty.
RQ_ROOT=${RQ_ROOT:-}
USERDATA="$RQ_ROOT/userdata"
RUN="$RQ_ROOT/run/retron-recovery"
RETROARCH_BIN="$RQ_ROOT/usr/bin/retroarch"
RETROARCH_CON="$USERDATA/retroarch/retroarch.cfg"

fail() { echo "recovery: $*" >&2; return 1; }

userdata_device() {
    dev="$RQ_ROOT/dev/mmcblk0p5"
    [ -b "$dev" ] || { fail 'userdata block node absent'; return 1; }
    [ "$(cat "$RQ_ROOT/sys/class/block/mmcblk0/device/type")" = SD ] || {
        fail 'userdata device is not the dedicated SD; refusing eMMC'; return 1;
    }
}

userdata_mount_state() {
    # A failed/empty/malformed read is never evidence of an absent mount.
    # Count every covering row, regardless of its type or row order. Reject
    # child mounts and aliases of p5 too; they can redirect content/save paths.
    awk -v mode="$1" -v id="${identity:-}" -v dest="$USERDATA" '
      function rw(opts) {return opts ~ /(^|,)rw(,|$)/ && opts !~ /(^|,)ro(,|$)/}
      function access_mode(opts,    n,a,j,count) {
        n=split(opts,a,","); count=0
        for (j=1; j<=n; j++) if (a[j] == "rw" || a[j] == "ro") count++
        return count == 1
      }
      {
        sep=0
        for (i=7; i<=NF; i++) if ($i == "-") {if (sep) bad=1; sep=i}
        if (NF < 10 || sep < 7 || sep != NF-3 ||
            $1 !~ /^[0-9]+$/ || $2 !~ /^[0-9]+$/ ||
            $3 !~ /^[0-9]+:[0-9]+$/ || $4 !~ /^\// || $5 !~ /^\// ||
            seen_id[$1]++ ||
            !access_mode($6) || !access_mode($NF)) bad=1
        if ($5 == "/") root++
        if ($5 == dest) {
          count++; mounted_id=$1
          if ($3 != id || $4 != "/" || !rw($6) ||
              $(sep+1) != "ext2" || !rw($NF)) bad_target=1
        }
        if (index($5, dest "/") == 1) bad=1
        if ($3 == id) devices++
        # An ambiguous ancestor can hide the target as well.
        if ($5 == "/" || index(dest "/", $5 "/") == 1) {
          if (cover[$5]++) bad=1
          if (length($5) > backing_length) {backing_length=length($5); backing_id=$1}
        }
      }
      END {
        if (bad || !root) exit 1
        if (mode == "absent") {
          if (count != 0 || devices != 0) exit 1
          print backing_id; exit 0
        }
        if (count != 1 || devices != 1 || bad_target) exit 1
        print mounted_id
      }' "$RQ_ROOT/proc/self/mountinfo"
}

userdata_effective_mount() {
    [ -d "$USERDATA" ] || return 1
    [ "$(readlink -f "$USERDATA")" = "$USERDATA" ] || return 1
    # Open the actual path and compare its effective mount ID, not merely a
    # matching mountinfo row that may be hidden behind an ancestor overmount.
    # Linux 4.4 exposes mnt_id in fdinfo; ash supports inherited fd 3. Missing
    # kernel evidence fails closed. This opens a directory read-only.
    awk -v id="$1" '
      $1 == "mnt_id:" {count++; if (NF != 2 || $2 != id) bad=1}
      END {exit count != 1 || bad}' "$RQ_ROOT/proc/self/fdinfo/3" 3< "$USERDATA" || {
        fail 'effective userdata mount identity is unverified'; return 1;
    }
}

userdata_ready() {
    userdata_device || return 1
    hex=$(stat -c '%t %T' "$dev") || return 1
    case "$hex" in *[!0-9a-fA-F\ ]*|'') return 1;; esac
    set -- $hex
    [ "$#" -eq 2 ] || return 1
    major=$(printf '%d' "0x$1") || return 1
    minor=$(printf '%d' "0x$2") || return 1
    identity="$major:$minor"
    mount_id=$(userdata_mount_state ready) || {
        fail 'userdata is not an unambiguous writable ext2 SD p5 mount'; return 1;
    }
    userdata_effective_mount "$mount_id"
}

lock_owner() {
    mkdir -p "$RUN" || return 1
    mkdir "$RUN/action.lock" 2>/dev/null || { fail 'lifecycle busy'; return 75; }
    trap 'rmdir "$RUN/action.lock"' EXIT
    trap 'exit 1' HUP INT TERM
}

process_birth() {
    # comm can contain spaces and parentheses; strip through its final ') '.
    [ -r "$RQ_ROOT/proc/$1/stat" ] || return 1
    line=$(cat "$RQ_ROOT/proc/$1/stat") || return 1
    line=${line##*) }
    set -- $line
    [ "$1" != Z ] || return 1
    shift 19
    printf '%s\n' "$1"
}

game_alive() {
    [ -f "$RUN/game.pid" ] || return 1
    read -r game_pid game_birth < "$RUN/game.pid" || return 1
    case "$game_pid:$game_birth" in *[!0-9:]*|:*) return 1;; esac
    current_birth=$(process_birth "$game_pid") || return 1
    [ "$current_birth" = "$game_birth" ]
}

prepare_userdata() {
    userdata_ready || return 1
    [ ! -L "$USERDATA/retroarch" ] || return 1
    # Never source scripts from writable userdata or overwrite existing assets.
    for d in rom retroarch/saves retroarch/states retroarch/system; do
        [ ! -L "$USERDATA/$d" ] || { fail "symlink storage path: $d"; return 1; }
        mkdir -p "$USERDATA/$d" || return 1
        [ "$(readlink -f "$USERDATA/$d")" = "$USERDATA/$d" ] || return 1
    done
    [ -r "$RETROARCH_CON" ] || { fail 'stock-derived configuration missing'; return 1; }
}

start_locked() {
    selection=${1:-menu}
    case "$selection" in
      menu) [ "$#" -le 1 ] || return 2 ;;
      vbam|mgba) [ "$#" -eq 2 ] || return 2 ;;
      *) fail 'select menu, vbam or mgba explicitly'; return 2;;
    esac
    if game_alive; then
        [ "$selection" = menu ] && return 0
        fail 'emulator busy; run S50ui stop successfully before S50ui play'
        return 75
    fi
    # A supervisor must finish wait + sync before another game can start.
    if [ -f "$RUN/game.pid" ] && [ ! -f "$RUN/exited" ]; then
        fail 'previous exit is unconfirmed; refusing concurrent restart'; return 1
    fi
    prepare_userdata || return 1
    [ -x "$RETROARCH_BIN" ] || return 1
    case "$selection" in
      menu) set -- --menu ;;
      vbam|mgba)
        core="$RQ_ROOT/usr/lib/libretro/${selection}_libretro.so"
        content=$(readlink -f "$2") || return 1
        case "$content" in "$USERDATA/rom/"*.gb|"$USERDATA/rom/"*.gbc) ;;
          *) fail 'only local GB/GBC content is enabled'; return 1;; esac
        [ -f "$content" ] && [ -r "$core" ] || return 1
        content_hash=$(sha256sum "$content") || return 1
        content_hash=${content_hash%% *}
        save="$USERDATA/retroarch/saves/$content_hash"
        state="$USERDATA/retroarch/states/$content_hash"
        [ ! -L "$save" ] && [ ! -L "$state" ] || return 1
        mkdir -p "$save" "$state" || return 1
        # Separate directories per content digest avoid equal-basename collisions.
        printf 'savefile_directory = "%s"\nsavestate_directory = "%s"\n' \
            "$save" "$state" > "$RUN/content.cfg" || return 1
        set -- --appendconfig "$RUN/content.cfg" -L "$core" "$content" ;;
      *) fail 'select menu, vbam or mgba explicitly'; return 1;;
    esac
    rm -f "$RUN/game.pid" "$RUN/exited" "$RUN/log.pipe" "$RUN/stop.request"
    mkfifo "$RUN/log.pipe" || return 1
    # Keep the first 128 KiB per launch and continuously drain the rest. No
    # SIGPIPE, unbounded logger, or file-size limit on the emulator/save writer.
    (
        trap - EXIT HUP INT TERM
        (head -c 131072 > "$RUN/retroarch.log"; cat > /dev/null) < "$RUN/log.pipe" &
        log_pid=$!
        HOME="$USERDATA" XDG_CONFIG_HOME="$USERDATA" \
            "$RETROARCH_BIN" -v -c "$RETROARCH_CON" "$@" \
            < /dev/null > "$RUN/log.pipe" 2>&1 &
        child=$!
        birth=$(process_birth "$child") || {
            wait "$child"; result=$?; wait "$log_pid"; sync
            printf '%s\n' "$result" > "$RUN/exited"; exit 1;
        }
        printf '%s %s\n' "$child" "$birth" > "$RUN/game.pid"
        wait "$child"; result=$?
        wait "$log_pid"
        sync
        printf '%s\n' "$result" > "$RUN/exited"
    ) < /dev/null > /dev/null 2>&1 &
    attempts=0
    while [ "$attempts" -lt 30 ]; do
        [ ! -f "$RUN/exited" ] || { fail 'emulator exited during start'; return 1; }
        game_alive && return 0
        sleep 0.1
        attempts=$((attempts + 1))
    done
    fail 'emulator did not acknowledge start'
}

stop_locked() {
    if game_alive; then
        # RetroArch's signal handler requests normal deinit/save flushing.
        # A second signal forces exit in the stock handler, so retries must not
        # resend TERM to the same process after a timeout.
        request="$game_pid $game_birth"
        previous=$(cat "$RUN/stop.request" 2>/dev/null) || previous=
        if [ "$previous" != "$request" ]; then
            printf '%s\n' "$request" > "$RUN/stop.request" || return 1
            kill -TERM "$game_pid" || return 1
        fi
    elif [ ! -f "$RUN/game.pid" ]; then
        return 0
    fi
    attempts=0
    while [ "$attempts" -lt 100 ]; do
        if [ -f "$RUN/exited" ] && ! game_alive; then
            rm -f "$RUN/game.pid" "$RUN/log.pipe"
            return 0
        fi
        sleep 0.1
        attempts=$((attempts + 1))
    done
    fail 'graceful exit unconfirmed; leaving current process untouched'
}

RunGame() ( lock_owner && start_locked "$@"; )
KillGame() ( lock_owner && stop_locked; )
ResetROM() ( lock_owner && stop_locked && start_locked menu; )
