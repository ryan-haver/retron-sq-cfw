#!/bin/sh
# S21 owns the SD card. The UI service only probes read-only cartridges.
USERDATA=/userdata
ROMS=/mnt/sdcard
CART=/media/usb0
SYS_BLOCK=/sys/class/block
MOUNTINFO=/proc/self/mountinfo
FDINFO=/proc/self/fdinfo/3
DEV=/dev

block_id() (
    node="$1"
    [ -b "$DEV/$node" ] && [ ! -L "$DEV/$node" ] || exit 1
    hex=$(stat -c '%t %T' "$DEV/$node") || exit 1
    case "$hex" in *[!0-9a-fA-F\ ]*|'') exit 1 ;; esac
    case "$hex" in
        ' '*|*' '|*' '*' '*) exit 1 ;;
        *' '*) pair=$(printf '%d:%d' "0x${hex% *}" "0x${hex#* }") || exit 1 ;;
        *) exit 1 ;;
    esac
    [ "$pair" = "$(cat "$SYS_BLOCK/$node/dev")" ] || exit 1
    printf '%s\n' "$pair"
)

# Adapted from the project's stock recovery mount checks. The mount table
# must prove either absence or a single whole-filesystem mount. Check the
# effective mount too, since an overmount can hide a plausible table entry.
mount_state() (
    dest=$1
    [ -d "$dest" ] && [ "$(readlink -f "$dest")" = "$dest" ] || exit 1
    effective=$(awk -v dest="$dest" -v id="$2" -v fs="$3" -v mode="$4" '
        function access(opts, fields, n, i, result) {
            n=split(opts, fields, ",")
            for (i=1; i<=n; i++) {
                if (fields[i]=="") return ""
                if (fields[i]=="ro" || fields[i]=="rw") {
                    if (result!="") return ""
                    result=fields[i]
                }
            }
            return result
        }
        {
            sep=NF-3
            if (NF<10 || $sep!="-" || $1!~/^[0-9]+$/ || $2!~/^[0-9]+$/ ||
                $3!~/^[0-9]+:[0-9]+$/ || $4!~/^\// || $5!~/^\// ||
                seen[$1]++ || !access($6) || !access($NF)) bad=1
            if ($5=="/") root++
            if ($3==id) devices++
            if (index($5,dest "/")==1) bad=1
            if ($5==dest) {
                count++; mounted=$1; ancestor=$2
                if ($3!=id || $4!="/" || $(sep+1)!=fs ||
                    $6!~/(^|,)nodev(,|$)/ || $6!~/(^|,)nosuid(,|$)/ || $6!~/(^|,)noexec(,|$)/ ||
                    access($6)!=mode || access($NF)!=mode) bad=1
            } else if ($5=="/" || index(dest "/", $5 "/")==1) {
                if (cover[$5]++) bad=1
                if (length($5)>longest) {longest=length($5); parent=$1}
            }
        }
        END {
            if (bad || root!=1) exit 1
            if (mode=="absent" && !count && !devices) print parent
            else if (mode!="absent" && count==1 && devices==1 && ancestor==parent) print mounted
            else exit 1
        }' "$MOUNTINFO") || exit 1
    awk -v id="$effective" '
        $1=="mnt_id:" {count++; if (NF!=2 || $2!=id) bad=1}
        END {exit count!=1 || bad}' "$FDINFO" 3< "$dest" || exit 1
    if [ "${5:-}" = identify ]; then printf '%s\n' "$effective"; fi
)

# The physical reader reports itself writable. On SQ 08 the read-only FAT
# mount alone did not keep the partition write counters at zero. Only open
# that partition via losetup -r. FAT must never see the underlying device.
reader_port() {
    [ "$(cat /sys/bus/usb/devices/3-1/idVendor)" = 2e24 ] &&
        [ "$(cat /sys/bus/usb/devices/3-1/idProduct)" = 888c ] &&
        [ "$(cat /sys/bus/usb/devices/3-1:1.1/bInterfaceClass)" = 08 ]
}

reader_identity() (
    case "$1" in sd[a-z]1) ;; *) exit 1 ;; esac
    disk=${1%1}
    path=$(readlink -f "$SYS_BLOCK/$1") || exit 1
    case "$path" in
        /sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/*) ;;
        *) exit 1 ;;
    esac
    [ "$path" = "$(readlink -f "$SYS_BLOCK/$disk")/$1" ] || exit 1
    reader_port && [ "$(cat "$SYS_BLOCK/$1/partition")" = 1 ] || exit 1
    raw=$(block_id "$1") || exit 1
    whole=$(block_id "$disk") || exit 1
    # Never share a raw device with an existing mount elsewhere.
    awk -v raw="$raw" -v whole="$whole" '$3==raw || $3==whole {bad=1}
        END {exit bad || !NR}' "$MOUNTINFO" || exit 1
    for dev in "$disk" "$1"; do
        # Linux 4.4 diskstats. Fields 5 and 7 are writes and written sectors.
        if ! awk 'NF!=11 {bad=1} {for(i=1;i<=NF;i++) if ($i !~ /^[0-9]+$/) bad=1}
                  END {exit NR!=1 || bad || $5!=0 || $7!=0}' "$SYS_BLOCK/$dev/stat"; then
            echo 'Reader zero-write check failed' >&2
            exit 1
        fi
    done
    printf '%s\n' "$raw"
)

reader_mapping() (
    [ "$(block_id loop0)" = 7:0 ] && [ "$(cat "$SYS_BLOCK/loop0/ro")" = 1 ] &&
        [ "$(cat "$SYS_BLOCK/loop0/loop/backing_file")" = "$DEV/$1" ] &&
        [ "$(cat "$SYS_BLOCK/loop0/loop/offset")" = 0 ] &&
        [ "$(cat "$SYS_BLOCK/loop0/loop/sizelimit")" = 0 ] || exit 1
    sectors=$(cat "$SYS_BLOCK/$1/size") || exit 1
    case "$sectors" in ''|*[!0-9]*|0) exit 1 ;; esac
    [ "$(cat "$SYS_BLOCK/loop0/size")" = "$sectors" ]
)

drop_mapping() (
    # BusyBox umount can detach the loop itself. Never detach another
    # mapping or force a busy mount, even after a device disconnect.
    [ "$(block_id loop0)" = 7:0 ] && mount_state "$CART" 7:0 vfat absent || exit 1
    if [ -e "$SYS_BLOCK/loop0/loop/backing_file" ]; then
        case "$(cat "$SYS_BLOCK/loop0/loop/backing_file")" in
            "$DEV/$1"|"$DEV/$1 (deleted)") ;;
            *) exit 1 ;;
        esac
        busybox losetup -d "$DEV/loop0" || exit 1
    fi
    [ ! -e "$SYS_BLOCK/loop0/loop/backing_file" ] &&
        [ "$(cat "$SYS_BLOCK/loop0/size")" = 0 ]
)

reader_view() (
    raw=$(reader_identity "$1") || exit 1
    case "$2" in
        check)
            reader_mapping "$1" && mount_state "$CART" 7:0 vfat ro
            exit $? ;;
        acquire) ;;
        *) exit 1 ;;
    esac
    if [ ! -d "$SYS_BLOCK/loop0" ]; then
        insmod /usr/lib/sq-reader/loop.ko max_loop=1 max_part=0 >&2 || exit 1
    fi
    [ "$(block_id loop0)" = 7:0 ] && [ "$(cat "$SYS_BLOCK/loop0/size")" = 0 ] &&
        [ ! -e "$SYS_BLOCK/loop0/loop/backing_file" ] &&
        mount_state "$CART" 7:0 vfat absent || exit 1
    busybox losetup -r "$DEV/loop0" "$DEV/$1" >&2 || exit 1
    if ! reader_mapping "$1" || [ "$(reader_identity "$1")" != "$raw" ] ||
        ! mount -t vfat -o ro,noatime,nodev,nosuid,noexec "$DEV/loop0" "$CART" >&2; then
        drop_mapping "$1" || echo 'Reader release unconfirmed' >&2
        exit 1
    fi
    mounted=$(mount_state "$CART" 7:0 vfat ro identify) || {
        echo 'Reader release unconfirmed' >&2
        exit 1
    }
    receipt="$mounted:7:0:$1:$raw"
    if ! reader_mapping "$1" || [ "$(reader_identity "$1")" != "$raw" ]; then
        release_reader "$receipt" || echo 'Reader release unconfirmed' >&2
        exit 1
    fi
    echo 'Read-only loop verified. Reader writes zero before copy' >&2
    printf '%s\n' "$receipt"
)

check_media() (
    case "$1" in
        mmcblk0p5|mmcblk0p6)
            [ "${5:-}" != acquire ] || exit 1
            [ "$(cat "$SYS_BLOCK/mmcblk0/device/type")" = SD ] || exit 1
            case "$1:$2:$3:$4" in
                "mmcblk0p5:$USERDATA:ext2:rw") label=userdata ;;
                "mmcblk0p6:$ROMS:vfat:ro") label=ROMS ;;
                *) exit 1 ;;
            esac
            grep -qx "PARTNAME=$label" "$SYS_BLOCK/$1/uevent" || exit 1 ;;
        sd[a-z]1)
            [ "$2:$3:$4" = "$CART:vfat:ro" ] || exit 1
            reader_view "$1" "${5:-}"
            exit $? ;;
        *) exit 1 ;;
    esac
    id=$(block_id "$1") || exit 1
    mount_state "$2" "$id" "$3" "$4" && exit 0
    [ "${5:-}" = mount ] || exit 1
    mount_state "$2" "$id" "$3" absent || exit 1
    mount -t "$3" -o "$4,noatime,nodev,nosuid,noexec" "$DEV/$1" "$2" >&2 || exit 1
    mount_state "$2" "$id" "$3" "$4" && [ "$(block_id "$1")" = "$id" ]
)

# A disconnected reader can return as another disk. Never look up the new
# device to discard an old mount. Verify the same unique, visible, whole,
# read-only mount and use only a normal unmount. Never detach a busy reader.
release_fat_mount() (
    case "$1" in ''|*[!0-9:]*) exit 1 ;; esac
    printf '%s\n' "$1" | grep -Eq '^[0-9]+:[0-9]+:[0-9]+$' || exit 1
    id=${1#*:}
    mounted=$(mount_state "$CART" "$id" vfat ro identify) || exit 1
    [ "$mounted:$id" = "$1" ] || exit 1
    umount "$CART" && mount_state "$CART" "$id" vfat absent
)

release_reader() (
    case "$1" in ''|*[!0-9a-z:]*) exit 1 ;; esac
    printf '%s\n' "$1" | grep -Eq '^[0-9]+:7:0:sd[a-z]1:[0-9]+:[0-9]+$' || exit 1
    source=${1#*:7:0:}
    part=${source%%:*}
    case "$(cat "$SYS_BLOCK/loop0/loop/backing_file")" in
        "$DEV/$part"|"$DEV/$part (deleted)") ;;
        *) exit 1 ;;
    esac
    [ "$(block_id loop0)" = 7:0 ] && [ "$(cat "$SYS_BLOCK/loop0/ro")" = 1 ] &&
        release_fat_mount "${1%%:*}:7:0" && drop_mapping "$part" || exit 1
    [ "$(reader_identity "$part")" = "${source#*:}" ] || exit 1
    echo 'Reader writes zero after release' >&2
)

finish_reader() {
    # Some /bin/sh versions propagate the previous exit code through a
    # subshell inside EXIT traps. Check in a fresh shell so both a failed
    # probe and a busy device get their actual cleanup result.
    # shellcheck disable=SC2016
    if sh -c '. /etc/retron-storage.sh && release_reader "$1"' sh "$1"; then
        echo 'Read-only reader mount released' >&2
    else
        echo 'Reader release unconfirmed' >&2
        return 1
    fi
}

userdata_ready() {
    check_media mmcblk0p5 "$USERDATA" ext2 rw check
}

# A clean menu Quit can release the ext2 card before the power switch cuts
# power. Only a subsequent explicit service start may reopen that mount.
# Reapply the full SD identity and mount checks on every such start.
resume_userdata() {
    if [ -f /run/retron/userdata.unmounted ]; then
        check_media mmcblk0p5 "$USERDATA" ext2 rw mount || return 1
        rm -f /run/retron/userdata.unmounted || return 1
    fi
    userdata_ready
}

release_userdata() (
    # Run outside the launcher lock. Never block Reset, archive work or
    # reporting, and never attempt a forced or lazy unmount.
    live=/run/retron
    [ -e "$live/report.late" ] && [ ! -e "$live/stop.request" ] &&
        [ ! -e "$live/sync.failed" ] || exit 1
    exec 9>"$live/action.lock"
    flock -n 9 || exit 1
    exec 8>"$live/report.lock"
    flock -n 8 || exit 1
    [ ! -e "$live/stop.request" ] && userdata_ready && sync || exit 1
    : > "$live/userdata.unmounted" || exit 1
    umount "$USERDATA" || { rm -f "$live/userdata.unmounted"; exit 1; }
)

roms_ready() {
    check_media mmcblk0p6 "$ROMS" vfat ro check
}

prepare_userdata() (
    userdata_ready || { echo 'Expected a writable ext2 SD userdata partition.' >&2; exit 1; }
    cfg="$USERDATA/retroarch/retroarch.cfg"
    [ ! -L "$USERDATA/retroarch" ] && [ -s "$cfg" ] && [ -f "$cfg" ] && [ ! -L "$cfg" ] || exit 1
    for name in rom saves states retroarch/system; do
        dir="$USERDATA/$name"
        [ ! -L "$dir" ] && mkdir -p "$dir" && [ "$(readlink -f "$dir")" = "$dir" ] || exit 1
    done
)
