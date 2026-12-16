#!/bin/sh
# PID 1 in the isolated USB reader guest. No physical storage is attached.
[ "$$" = 1 ] || exit 1
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
fail() {
    echo "READER-FAIL $*"
    cat /proc/mounts /proc/partitions /sys/bus/usb/devices/2-1.1/idVendor \
        /sys/bus/usb/devices/2-1.1/idProduct /tmp/probe.log 2>/dev/null
    while :; do sleep 5; done
}
mount -t proc proc /proc || fail proc
grep -qw sq_reader_test=1 /proc/cmdline || fail wrong-guest
mount -t sysfs sysfs /sys || fail sysfs
mount -t tmpfs tmpfs /tmp || fail tmp
mount -t tmpfs tmpfs /run || fail run
mount -t tmpfs tmpfs /userdata || fail userdata
[ -c /dev/null ] || mount -t devtmpfs devtmpfs /dev || fail dev
. /etc/retron-storage.sh || fail policy

wait_for() {
    left=100
    until "$@"; do
        left=$((left - 1))
        [ "$left" -gt 0 ] || fail "timeout $*"
        sleep 0.1
    done
}
check_copy() {
    wait_for test -b "/dev/$1"
    udevadm settle --timeout=10 || fail "udev settle"
    udevadm info -q property -n "/dev/$1" | grep -qx "ID_FS_VERSION=$2" || fail "udev $2"
    [ "$(cat "$SYS_BLOCK/${1%1}/size")" = 243712 ] &&
        [ "$(cat "$SYS_BLOCK/$1/start")" = 2048 ] &&
        [ "$(cat "$SYS_BLOCK/$1/size")" = 161792 ] || fail "fixture geometry"
    [ "$(cat "$SYS_BLOCK/$1/ro")" = 0 ] || fail "fixture must be writable"
    initial=$(reader_identity "$1") || fail "fixture identity"
    echo "READER-OK $1 $2 zero writes after udev"
    for mode in archive probe; do
        copy=$(/usr/bin/cartridge_mount.sh "$mode" 2>/tmp/probe.log) || fail "$mode $1"
        grep -q "^Reader candidate $1 after " /tmp/probe.log || fail "wrong disk"
        grep -qx 'Read-only loop verified. Reader writes zero before copy' /tmp/probe.log || fail isolation
        grep -qx 'Reader writes zero after release' /tmp/probe.log || fail "backing writes"
        grep -qx 'Read-only reader mount released' /tmp/probe.log || fail cleanup
        if grep -q " $CART " /proc/mounts; then fail "stale reader"; fi
        [ ! -e "$SYS_BLOCK/loop0/loop/backing_file" ] || fail "stale loop"
        [ "$(reader_identity "$1")" = "$initial" ] || fail "changed backing"
        case "$mode" in
            archive) [ -z "$copy" ] || fail "archive launched" ;;
            probe) [ "$copy" = "$expected" ] || fail "incorrect local path" ;;
        esac
        cmp "/sqpath.$ext" "$expected" || fail "archive bytes"
        if [ "$scenario" != basic ]; then check_save "$2" "$mode"; fi
        echo "READER-OK $1 $mode zero backing writes"
    done
    # Check the direct-game lifetime separately on the packed kernel.
    held=$(check_media "$1" "$CART" vfat ro acquire) || fail "hold reader"
    check_media "$1" "$CART" vfat ro check || fail "check live loop"
    grep -q "^/dev/loop0 $CART vfat ro," /proc/mounts || fail "raw mount"
    # 4.4 checks read-only block access at write_iter, not at open(2).
    # Only this QEMU guest has the synthetic snapshot. Offer the
    # view its own first sector and require the actual write to fail.
    [ "$(cat /sys/bus/usb/devices/2-1.1/idVendor)" = 46f4 ] &&
        [ "$(cat /sys/bus/usb/devices/2-1.1/idProduct)" = 0001 ] &&
        [ "$(cat /sys/class/block/loop0/size)" = 161792 ] || fail "unrecognized guest"
    busybox dd if=/dev/loop0 of=/tmp/sector bs=512 count=1 2>/dev/null || fail "test read"
    [ "$(stat -c %s /tmp/sector)" = 512 ] || fail "short sector"
    if busybox dd if=/tmp/sector of=/dev/loop0 bs=512 count=1 2>/tmp/refused; then
        fail "writable loop"
    fi
    grep -q 'Operation not permitted' /tmp/refused || fail "unexpected rejection"
    echo "READER-OK $1 write rejected"
    if check_media "$1" "$CART" vfat ro acquire; then fail "borrowed loop"; fi
    if release_reader "99$held"; then fail "wrong receipt"; fi
    cmp "$CART/sqpath.$ext" "/sqpath.$ext" || fail "direct content"
    if [ "$scenario" != basic ]; then
        cmp "$CART/sqpath.sav" "/battery${2#FAT}" || fail "reader save changed"
    fi
    release_reader "$held" || fail "release held"
    if release_reader "$held"; then fail "double release"; fi
    [ "$(reader_identity "$1")" = "$initial" ] || fail "writes after handoff"
    echo "READER-OK $1 protected handoff"
}
check_save() {
    # Compare both snapshots again on the second insertion. The same ROM
    # arrives with changed battery contents and the SQ has its own progress.
    for bits in 16 32; do
        if [ "$bits" = 32 ] && [ "$1" = FAT16 ]; then break; fi
        sum=$(sha256sum < "/battery$bits") || fail "fixture hash"
        cmp "/battery$bits" "/userdata/cart-saves/$romhash/${sum%% *}.sav" || fail "snapshot"
    done
    if [ "$scenario" = max-gba ]; then
        [ ! -e "$active" ] || fail "unconfirmed GBA save imported"
        if [ "$2" = probe ]; then
            grep -qx 'Battery format unconfirmed. Snapshot only.' /tmp/probe.log || fail "GBA warning"
        fi
        echo "READER-OK $scenario $1 $2 snapshot only"
    elif [ "$1" = FAT16 ] && [ "$2" = archive ]; then
        [ ! -e "$active" ] || fail "archive seeded local RAM"
    elif [ "$1" = FAT16 ]; then
        cmp /battery16 "$active" || fail "missing local seed"
        cp /progress "$active" || fail "simulate progress"
        echo "READER-OK $scenario seeded local RAM"
    else
        cmp /progress "$active" || fail "overwrote local progress"
        echo "READER-OK $scenario $1 $2 retained local progress and both snapshots"
    fi
}
read -r scenario romhash < /reader-fixture || fail "fixture identity"
case "$scenario" in
    basic|max-gba) ext=gba; platform='Game Boy Advance' ;;
    gb) ext=gb; platform='Game Boy' ;;
    gbc) ext=gbc; platform='Game Boy Color' ;;
    *) fail "unexpected reader scenario" ;;
esac
short=$(printf '%.12s' "$romhash")
expected="/userdata/rom/Nintendo - $platform/sqpath [$short].$ext"
active="/userdata/saves/sqpath [$short].srm"
echo "READER-SCENARIO $scenario $(stat -c %s "/sqpath.$ext") bytes"
/etc/init.d/S10udev start || fail udev
echo READER-FIRST
check_copy sdb1 FAT16
held=$(check_media sdb1 "$CART" vfat ro acquire) || fail "hold during unplug"
echo READER-UNPLUG
wait_for test ! -e /sys/class/block/sdb
if check_media sdb1 "$CART" vfat ro check 2>/dev/null; then fail "accepted unplugged reader"; fi
# The counter check must decline after removal. Still release our own
# mount and mapping so the next physical device can be identified afresh.
if release_reader "$held" 2>/tmp/probe.log; then fail "confirmed missing backing"; fi
if grep -q " $CART " /proc/mounts || [ -e "$SYS_BLOCK/loop0/loop/backing_file" ]; then
    fail "stale after unplug"
fi
echo READER-OK disconnected-cleanup
# An unrelated device occupies the old disk name on another port.
echo READER-OTHER
wait_for test -b /dev/sdb1
if /usr/bin/cartridge_mount.sh archive 2>/tmp/probe.log; then fail "other port accepted"; fi
grep -qx 'No disk at the internal reader path' /tmp/probe.log || fail "other port probed"
echo READER-RETURN
check_copy sdc1 FAT32
echo READER-PASS
while :; do sleep 5; done
