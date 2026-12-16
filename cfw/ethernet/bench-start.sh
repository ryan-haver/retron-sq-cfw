#!/bin/sh
# Supervisor has already verified the SD mount and both local addresses.
set -eu
umask 077
run=/run/sq-ethernet
home=/run/sq-ssh
lib=/usr/lib/sq-ethernet
[ "$#" = 2 ] && [ -s "$run/client" ] || exit 1
IFS= read -r iface < "$run/interface"
[ "$("$lib/live" address)" = "$1 $2" ] || exit 1

# Only accept one canonical Ed25519 public key without comments or options.
# Re-encoding and comparing the entire file also rejects appended records.
IFS= read -r key < "$run/client"
printf '%s\n' "$key" | grep -Eq '^ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}$' || exit 1
printf '%s\n' "$key" | cmp - "$run/client" || exit 1
mkdir -p "$home" "$home/reports"
chown 0:727 "$home" "$home/reports"
chmod 750 "$home" "$home/reports"
printf 'restrict %s\n' "$key" > "$home/authorized_keys"
: > "$home/link-test"
chown 0:727 "$home/authorized_keys" "$home/link-test"
chmod 640 "$home/authorized_keys"
chmod 660 "$home/link-test"
# No device host key ever enters the release image, SD card or report backup.
if [ ! -s "$home/host" ]; then
    # While getrandom is waiting, a cable unplug must cancel the child too.
    rm -f "$home/host.new"
    "$lib/dropbearkey" -t ed25519 -f "$home/host.new" >/dev/null &
    keygen=$!
    trap 'kill "$keygen" 2>/dev/null || :; wait "$keygen" || :; exit 1' TERM INT
    wait "$keygen"
    trap - TERM INT
    chown 727:727 "$home/host.new"
    chmod 400 "$home/host.new"
    mv -f "$home/host.new" "$home/host"
fi
"$lib/dropbearkey" -y -f "$home/host" | awk '/^ssh-ed25519 / {print $1, $2}' > "$run/host.pub"
grep -Eq '^ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}$' "$run/host.pub" || exit 1
tag=$(sha256sum "$run/host.pub" | cut -c 1-16 | tr a-f A-F)
[ "${#tag}" = 16 ] || exit 1
printf '%s %s\n' "$1" "$tag" > "$run/display.new"
mv -f "$run/display.new" "$run/display"
rm -f "$run/pending"
exec "$lib/serve" "$1" "$2" "$iface"
