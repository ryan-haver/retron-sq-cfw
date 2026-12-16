#!/bin/sh
# Validate the resulting init paths, both before packing and after extraction.
# All fixes live in the overlay. Never rewrite the source scripts in place.
set -eu
[ "$#" -eq 1 ] && [ -d "$1/etc/init.d" ] || { echo "Usage: $0 ROOTFS" >&2; exit 2; }
root=$1
for file in etc/init.d/rcS etc/init.d/rcK etc/init.d/S05expand etc/init.d/S10udev \
            etc/init.d/S21mountall.sh etc/init.d/S50retroarch etc/init.d/S99input-event-daemon \
            etc/check_dumper.sh etc/reset-btn.sh etc/retron-storage.sh \
            usr/bin/drm-hotplug.sh usr/bin/cartridge_mount.sh usr/bin/sq-report usr/bin/sq-archive usr/bin/sq-clock; do
    [ -f "$root/$file" ] && [ -x "$root/$file" ] && [ ! -L "$root/$file" ] || {
        echo "Missing executable: $file" >&2; exit 1
    }
    sh -n "$root/$file"
done
for file in "$root"/etc/init.d/S??* "$root"/etc/udev/rules.d/* "$root"/lib/udev/rules.d/* \
            "$root"/etc/usbmount/mount.d/* "$root"/etc/usbmount/umount.d/* \
            "$root"/etc/check_dumper.sh "$root"/etc/reset-btn.sh "$root"/etc/retron-storage.sh \
            "$root"/usr/bin/drm-hotplug.sh "$root"/usr/bin/cartridge_mount.sh "$root"/usr/bin/sq-report "$root"/usr/bin/sq-archive "$root"/usr/bin/sq-clock; do
    [ -f "$file" ] || continue
    # Do not match commented examples in the stock rules.
    awk '
        /^[[:space:]]*#/ {next}
        /(^|[^[:alnum:]_])(mkfs|sfdisk|parted|fsck|e2fsck|resize2fs|fatresize|ntfsfix|ntfsresize|modetest|reboot|hyperkin-loading|hyperkin-crc)([^[:alnum:]_]|$)/ ||
        /killall.*retroarch|\$\(RunGame\)|--bind|usbmount (add|remove)/ {
            print FILENAME ":" FNR ": unexpected boot action"; bad=1
        }
        END {exit bad ? 1 : 0}' "$file" >&2
done
grep -q -- '--children-max=3' "$root/etc/init.d/S10udev"
grep -q 'F3 = /etc/reset-btn.sh' "$root/etc/input-event-daemon.conf"
echo 'Boot actions and launcher entry points verified.'
