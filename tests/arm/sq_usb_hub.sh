#!/bin/sh
# Test init for tests/smoke_usb_hub.py. Only run as PID 1 in its QEMU guest.
[ "$$" = 1 ] || exit 1
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
fail() {
    echo "HUB-FAIL $*"
    while :; do sleep 1; done
}

mount -t proc proc /proc || fail proc
grep -qw 'sq_hub_test=1' /proc/cmdline || fail guest
mount -t sysfs sysfs /sys || fail sysfs
mount -t tmpfs tmpfs /run || fail run
mount -t tmpfs tmpfs /tmp || fail tmp
[ -c /dev/null ] || mount -t devtmpfs devtmpfs /dev || fail dev
. /etc/retron-storage.sh || fail storage-policy
mkdir -p /tmp/slot0 /tmp/slot1 || fail reader
run=/run/sq-ethernet
service=/etc/init.d/S41ethernet
wait_state() {
    n=0
    while ! grep -qx "$1" "$run/status" 2>/dev/null; do
        n=$((n+1))
        [ "$n" -lt 20 ] || fail "expected $1, got $(cat "$run/status")"
        sleep 1
    done
}

find_input() {
    for e in /sys/class/input/event*; do
        if grep -qi "QEMU USB $1" "$e/device/name"; then
            echo "/dev/input/${e##*/}"
            return 0
        fi
    done
    return 1
}

test_game() {
    save=/tmp/"$phase"
    mkdir -p "$save" || fail saves
    case "$phase" in
        disconnected) core=gpsp; source=/tmp/slot1 ;;
        *) core=mgba; source=/tmp/slot0 ;;
    esac
    cat > /tmp/hub.cfg <<EOF
video_driver = "null"
audio_driver = "null"
audio_enable = "false"
midi_driver = "null"
video_vsync = "false"
video_threaded = "false"
input_driver = "udev"
input_player1_right = "right"
input_joypad_driver = "null"
input_autodetect_enable = "false"
config_save_on_exit = "false"
sort_savefiles_enable = "false"
sort_savefiles_by_content_enable = "false"
savefile_directory = "$save"
savestate_directory = "$save"
system_directory = "/tmp"
core_options_path = "/tmp/core.opt"
EOF
    export HOME=/tmp
    # The packaged gpSP profile deliberately shares .srm files with mGBA.
    opt=/tmp/.config/retroarch/config/gpSP
    mkdir -p "$opt" || fail profile
    cp /etc/hub-gpsp.opt "$opt/gpSP.opt" || fail options
    cp /etc/hub-gpsp.opt /tmp/core.opt || fail options
    echo "HUB-PLAY-$phase"
    if ! retroarch -v -c /tmp/hub.cfg --max-frames=360 \
        -L "/usr/lib/libretro/${core}_libretro.so" "$source/sqpath.gba" \
        > /tmp/player.log 2>&1; then
        tail -12 /tmp/player.log
        fail "$phase $core startup"
    fi
    # SQ Path's SRAM starts with SQP, version, score and its complement.
    # A fresh save alone scores zero. One diamond requires input from QEMU.
    actual=$(hexdump -v -n 6 -e '1/1 "%02x"' "$save/sqpath.srm")
    if [ "$actual" != 5351500101fe ]; then
        grep -iE 'udev|keyboar|input driver|mouse|[Ee]rror' /tmp/player.log | tail -20
        ls -l "$save"
        fail "$phase $core SRAM $actual"
    fi
    echo "PLAY $phase $core $source $actual"
    # Let the final timed key release finish before opening new event readers.
    sleep 1
}

# The root disk is sda. Only our two read-only LUNs are hotplugged in this VM.
# Do not use sdX names or these synthetic paths for physical SQ media selection.
mount_slot() (
    disk=$1
    path=$(readlink -f "/sys/class/block/$disk") || fail missing-disk
    case "$path" in
        */2-1.4/2-1.4:1.0/*|*/2-1.1.4/2-1.1.4:1.0/*) ;;
        *) fail unexpected-disk ;;
    esac
    case "$path" in
        *:0/block/*) slot=0 ;;
        *:1/block/*) slot=1 ;;
        *) fail unexpected-lun ;;
    esac
    [ "$(cat "/sys/class/block/$disk/ro")" = 1 ] || fail writable-disk
    if check_media "$disk" "$CART" vfat ro mount; then fail front-cart; fi
    if grep -q "/dev/$disk " /proc/mounts; then fail mounted-disk; fi
    dest=/tmp/slot$slot
    mount -t vfat -o ro,nodev,nosuid,noexec "/dev/$disk" "$dest" || fail vfat
    [ "$(cat "$dest/hubtest.txt")" = "SQ-HUB-$slot" ] || fail wrong-slot
)

# An ARMv7 Linux input_event record is 16 bytes. Check key A down/up and
# relative X movement on new evdev readers, independent of game input.
check_input() {
    key=$(find_input Keyboard) || fail keyboard
    ptr=$(find_input Mouse) || fail mouse
    [ -c "$key" ] && [ -c "$ptr" ] || fail input-nodes
    cat "$key" > /tmp/k & kpid=$!
    cat "$ptr" > /tmp/m & mpid=$!
    sleep 1
    echo "HUB-INPUT-$phase"
    n=0
    while :; do
        hexdump -v -e '16/1 "%02x" "\n"' /tmp/k > /tmp/kh || fail kdump
        hexdump -v -e '16/1 "%02x" "\n"' /tmp/m > /tmp/mh || fail mdump
        if grep -q '01001e0001000000$' /tmp/kh && grep -q '01001e0000000000$' /tmp/kh &&
           grep -q '0200000004000000$' /tmp/mh; then break; fi
        n=$((n+1))
        if [ "$n" -gt 8 ]; then
            tail /tmp/kh /tmp/mh
            fail "input $phase"
        fi
        sleep 1
    done
    kill "$kpid" "$mpid" 2>/dev/null
    wait "$kpid" 2>/dev/null
    wait "$mpid" 2>/dev/null
    echo "HUB-OK-$phase"
}

probe() {
    phase=$1
    mount_slot sdb || fail sdb
    mount_slot sdc || fail sdc
    test_game
    umount /tmp/slot0 || fail unmount0
    umount /tmp/slot1 || fail unmount1
    check_input
}

verify_net() {
    if [ -f /local-only ]; then
        wait_state "NO ROUTE"
        if ip route | grep -q '^default '; then fail unexpected-route; fi
    else
        wait_state "LAN READY"
        ip route | grep -q '^default via 10\.0\.2\.2 dev usb0' || fail route
    fi
    ip -4 addr show dev usb0 | grep -q 'inet 10\.0\.2\.15/' || fail lease
    grep -qx cdc_ether "$run/driver" || fail driver
    echo "NET $(cat "$run/status")"
    [ ! -s "$run/failed" ] || fail modules
}

"$service" start || fail startup
wait_state "NO ADAPTER"
mkdir -p /run/udev
/sbin/udevd --daemon --children-max=3 || fail udev
udevadm trigger --subsystem-match=input --action=add || fail trigger
udevadm settle --timeout=5 || fail settle
echo HUB-DISK
n=0
while [ ! -b /dev/sdb ] || [ ! -b /dev/sdc ]; do
    n=$((n+1))
    if [ "$n" -ge 20 ]; then dmesg | tail -22; fail hotplug; fi
    sleep 1
done
for disk in sdb sdc; do echo "DISK $(readlink -f "/sys/class/block/$disk")"; done
echo HUB-LAN1
verify_net
for d in /sys/bus/usb/devices/*; do
    [ -f "$d/idVendor" ] || continue
    echo "TOPO ${d##*/} $(cat "$d/idVendor"):$(cat "$d/idProduct") $(cat "$d/speed") $(cat "$d/bMaxPower")"
done
probe online
echo HUB-UNPLUG
wait_state "NO ADAPTER"
[ -z "$(ip route)" ] || fail stale-route
probe disconnected
echo HUB-LAN2
verify_net
probe reconnected
echo HUB-EJECT
n=0
while [ -e /sys/class/block/sdb ] || [ -e /sys/class/block/sdc ]; do
    n=$((n+1))
    [ "$n" -lt 15 ] || fail still-present
    sleep 1
done
verify_net
phase=ejected
check_input
"$service" stop || fail service-stop
wait_state STOPPED
[ -z "$(ip route)" ] || fail stop
echo HUB-PASS
while :; do sleep 1; done
