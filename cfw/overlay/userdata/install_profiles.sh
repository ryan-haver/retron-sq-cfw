#!/bin/sh
# Manual staging only. The image builder installs these profiles itself.
# Never replace settings from an existing installation.
set -euC
umask 022
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || {
    echo "Usage: $0 {audio|gpsp} [CONFIG_DIRECTORY]" >&2
    exit 2
}
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd -P)
source_dir=$here/retroarch/config
destination=${2:-/userdata/retroarch/config}
case "$destination" in
    /userdata|/userdata/*)
        . /etc/retron-storage.sh
        userdata_ready || { echo 'No verified userdata mount.' >&2; exit 1; } ;;
    /*) ;;
    *) destination=$(pwd -P)/$destination ;;
esac
case "$1" in
    audio) set -- 'Snes9x 2005' Gambatte ;;
    gpsp) set -- gpSP ;;
    *) echo 'Unknown profile selection.' >&2; exit 2 ;;
esac

# Check the complete selection before creating directories or writing files.
# Reject symlinked parent components as well as symlinks at a profile path.
parent=$destination
while [ "$parent" != / ]; do
    [ ! -L "$parent" ] || { echo "Linked destination: $parent" >&2; exit 1; }
    case "$parent" in */..) echo 'Use a direct profile destination.' >&2; exit 1 ;; esac
    parent=$(dirname "$parent")
done
for core do
    [ ! -L "$destination/$core" ] || exit 1
    for extension in cfg opt; do
        source_file=$source_dir/$core/$core.$extension
        profile=$destination/$core/$core.$extension
        [ -s "$source_file" ] && [ -f "$source_file" ] && [ ! -L "$source_file" ] || {
            echo "Missing source profile: $source_file" >&2
            exit 1
        }
        if [ -e "$profile" ] || [ -L "$profile" ]; then
            if [ -L "$profile" ] || [ ! -f "$profile" ] || ! cmp -s "$source_file" "$profile"; then
                echo "Existing profile differs. Preserving $profile" >&2
                exit 1
            fi
        fi
    done
done
for core do
    mkdir -p "$destination/$core"
    for extension in cfg opt; do
        profile=$destination/$core/$core.$extension
        source_file=$source_dir/$core/$core.$extension
        if [ ! -e "$profile" ]; then
            cat "$source_file" > "$profile"
        fi
        cmp -s "$source_file" "$profile" || exit 1
    done
    printf 'Verified %s profiles in %s\n' "$core" "$destination"
done
