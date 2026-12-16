#!/bin/sh
# PID 1 in the disposable QEMU guest only.
[ "$$" = 1 ] && [ -f /guest-sq-fixture ] || exit 1
export PATH=/usr/bin:/bin:/sbin:/usr/sbin HOME=/root LC_ALL=C XDG_RUNTIME_DIR=/run
mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t tmpfs tmpfs /tmp
mount -t tmpfs tmpfs /run
mkdir -p /run/udev /dev/pts
for module in hid hid-generic uhid; do
    insmod "/test/$module.ko" || poweroff -f
done
/sbin/udevd --daemon --children-max=3
udevadm trigger --type=subsystems --action=add
udevadm trigger --type=devices --action=add
/test/joystick &
sleep 1
udevadm settle --timeout=5
for device in /dev/input/event*; do
    udevadm info -q property -n "$device" | grep ID_INPUT_JOYSTICK
done
/usr/bin/retroarch --version | head -3
frames=600
if [ -f /test/ports.nes ] || [ -f /test/ports.sfc ]; then
    frames=12500
    if [ -f /test/ports.nes ]; then
        set -- -L /usr/lib/libretro/fceumm_libretro.so /test/ports.nes
    else
        set -- -L /usr/lib/libretro/snes9x2005_libretro.so /test/ports.sfc
    fi
    mkdir -p /userdata/saves /userdata/states
    (
        sleep 2
        touch /tmp/start-pad
    ) &
else
    set -- -L /test/core.so
fi
/usr/bin/retroarch --verbose --config /test/ra.cfg --max-frames="$frames" "$@" > /tmp/core.log 2>&1
echo "SQ core exit $?"
grep -Ei 'plugged pad|autoconf|Joypad SInput|SQ BUTTON|SQ RESULT' /tmp/core.log | tail -36
if [ -f /test/ports.nes ] || [ -f /test/ports.sfc ]; then
    grep -Ei 'udev.*Pad #|checksum|Saving RAM|Saved successfully' /tmp/core.log | tail -12
    /test/joystick /userdata/saves/ports.srm || tail -15 /tmp/core.log
fi
echo 'SQ guest finished'
poweroff -f
