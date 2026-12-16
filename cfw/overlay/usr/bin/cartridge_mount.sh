#!/bin/sh
# Detect one readable game on the stock cartridge interface. Never write
# through to the cartridge, run its files or choose an arbitrary USB disk.
. /etc/retron-storage.sh
case "$1" in probe|archive) ;; *) exit 2 ;; esac
reject() { printf '%s\n' "$*" >&2; exit 1; }
# udev can settle before a slow cartridge reports its first partition.
# Wait at most three seconds and only for the internal reader. Never
# mount a whole disk while its partition scan is still in progress.
tries=0
while :; do
    candidate=
    for disk in "$SYS_BLOCK"/sd[a-z]; do
        case "$(readlink -f "$disk")" in
            /sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/*) ;;
            *) continue ;;
        esac
        [ -z "$candidate" ] || reject 'Multiple disks on the internal reader'
        candidate=$(basename "$disk")
        for part in "$disk"[0-9]*; do
            [ -e "$part" ] || continue
            [ "$part" = "$disk"1 ] || reject 'Unexpected reader partition layout'
            candidate="$candidate"1
        done
    done
    case "$candidate" in
        *1) [ -b "$DEV/$candidate" ] && break ;;
        '') [ -d /sys/bus/usb/devices/3-1:1.1 ] || break ;;
    esac
    [ "$tries" -lt 12 ] || break
    tries=$((tries + 1))
    sleep 0.25 || break
done
[ -n "$candidate" ] || reject 'No disk at the internal reader path'
case "$candidate" in sd[a-z]1) ;; *) reject 'Reader partition unavailable' ;; esac
echo "Reader candidate $candidate after $tries waits" >&2
if [ -f "$SYS_BLOCK/$candidate/size" ]; then
    sectors=$(cat "$SYS_BLOCK/$candidate/size") || reject 'Reader unavailable'
    echo "Reader sectors $sectors" >&2
    [ "$sectors" != 0 ] || reject 'Reader reports no media'
fi
owned=$(check_media "$candidate" "$CART" vfat ro acquire) ||
    reject 'Read-only FAT mount or identity check failed'
[ -n "$owned" ] || reject 'Missing reader ownership receipt'
# Release on every menu, local copy and error path. A direct launch
# alone can transfer this responsibility to the frontend supervisor.
trap 'finish_reader "$owned" || exit 1' EXIT
trap 'exit 1' HUP INT TERM
echo 'Read-only reader mount verified' >&2

game=
files=0
battery=0
# The SQ reader can present a literal ".gba" instead of "Boot1.gba".
# Shell '*' omits it. Match only extension-only GB family entries at the
# normal two depths, without walking arbitrary hidden files or directories.
for file in "$CART"/* "$CART"/*/* \
    "$CART"/.[gG][bB] "$CART"/.[gG][bB][aAcC] \
    "$CART"/*/.[gG][bB] "$CART"/*/.[gG][bB][aAcC]; do
    [ ! -L "${file%/*}" ] && [ ! -L "$file" ] && [ -f "$file" ] || continue
    if [ ! -s "$file" ]; then
        case "${file##*/}" in
            .[gG][bB]|.[gG][bB][aAcC]) echo 'Empty untitled cartridge entry' >&2 ;;
        esac
        continue
    fi
    files=$((files + 1))
    case "$file" in
        *.[sS][aA][vV]|*.[sS][rR][mM]) battery=$((battery + 1)) ;;
        *.[gG][bB]|*.[gG][bB][cC]|*.[gG][bB][aA])
            [ -z "$game" ] || reject 'Multiple games found. Select a game manually.'
            case "$file" in *[[:cntrl:]]*) reject 'Unsupported control character in path' ;; esac
            game=$file ;;
    esac
done
echo "Nonempty files $files, battery files $battery" >&2
[ -n "$game" ] || reject 'No supported nonempty cartridge ROM visible'
bytes=$(stat -c %s "$game") || reject 'Could not determine game size'
echo "One .${game##*.} candidate, $bytes bytes" >&2
untitled=0
case "${game##*/}" in
    .[gG][bB]|.[gG][bB][aAcC])
        untitled=1
        echo 'Untitled cartridge entry. Backup only.' >&2 ;;
esac
# This exact EverDrive GBA Pro loader produced a solid blue frame in both
# mGBA and gpSP on the bench. Keep it available for manual inspection.
# A filename or generic game title alone must never suppress a real game.
if [ "$bytes" = 33554432 ]; then
    digest=$(sha256sum < "$game") || reject 'Cartridge read failed'
    if [ "${digest%% *}" = 9b04f600f6336c0f35f07757c2da45f32016d3bb8c64f83d284a5c6862afa435 ]; then
        /usr/bin/sq-archive "$candidate" "$game" || reject 'Loader backup unavailable'
        echo 'Verified cartridge loader backup. Menu only.' >&2
        [ "$1" = archive ] && exit 0
        exit 1
    fi
fi
if [ "$untitled" = 1 ]; then
    # Never fall back to launching an unidentified file on a failed copy.
    /usr/bin/sq-archive "$candidate" "$game" || reject 'Untitled cartridge backup declined'
    echo 'Verified untitled cartridge backup. Menu only.' >&2
    [ "$1" = archive ] && exit 0
    exit 1
fi
if [ "$1" = archive ]; then
    # No --launch, active save import, or path returned to the frontend.
    /usr/bin/sq-archive "$candidate" "$game" || reject 'Late archive declined'
    echo 'Verified late cartridge backup' >&2
    exit 0
fi
if [ -x /usr/bin/sq-archive ]; then
    if copy=$(/usr/bin/sq-archive "$candidate" "$game" --launch); then
        [ -n "$copy" ] || reject 'Missing verified local copy'
        game=$copy
    else
        code=$?
        [ "$code" != 2 ] || reject 'ROM failed header checks. Returning to menu.'
        echo 'Archive skipped. Using read-only reader.' >&2
    fi
fi
case "$game" in
    "$CART"/*)
        [ "${2:-}" = --handoff ] || reject 'Direct reader needs a supervisor'
        check_media "$candidate" "$CART" vfat ro check || reject 'Reader isolation lost'
        printf '%s\n' "$owned" >&3 || exit 1
        trap - EXIT ;;
esac
printf '%s\n' "$game"
