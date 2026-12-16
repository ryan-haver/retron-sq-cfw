#!/bin/sh
# This release keeps the matching stock library chain. A Wayland-flavoured
# filename alone says nothing about the display context selected at runtime.
set -eu
[ "$#" -eq 1 ] && [ -d "$1/usr/lib" ] || { echo "Usage: $0 ROOTFS" >&2; exit 2; }
lib=$1/usr/lib
blob=libmali-utgard-400-r7p0-r1p1-wayland.so
check_link() {
    [ -L "$lib/$1" ] && [ "$(readlink "$lib/$1")" = "$2" ] || {
        echo "Incorrect graphics link: $1 (expected $2)" >&2
        exit 1
    }
}
check_link libmali.so "$blob"
for name in libMali.so libEGL.so libEGL.so.1 libGLESv1_CM.so libGLESv1_CM.so.1 \
            libGLESv2.so libGLESv2.so.2 libgbm.so libgbm.so.1; do
    check_link "$name" libmali.so
done
[ -s "$lib/$blob" ] && [ ! -L "$lib/$blob" ] || { echo 'Missing stock Mali provider.' >&2; exit 1; }
LC_ALL=C readelf -h "$lib/$blob" | grep -Eq 'Machine: +ARM$' || {
    echo 'Mali provider is not a readable ARM ELF object.' >&2
    exit 1
}
echo 'Stock Mali, EGL, GLES and GBM links verified.'
