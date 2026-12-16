#!/bin/sh
. /etc/retron-storage.sh

first_boot() (
    # Only the separately selected universal edition contains this binary.
    [ -x /usr/bin/sq-provision ] || exit 0
    [ -f "$USERDATA/.sq-new" ] && [ ! -L "$USERDATA/.sq-new" ] &&
        [ "$(head -c 64 "$USERDATA/.sq-new")" = 'RetroN SQ universal 01' ] || exit 0
    if [ -e "$USERDATA/.sq-attempt" ] || [ -L "$USERDATA/.sq-attempt" ]; then
        echo 'Earlier first-boot result. No new setup attempted.'
        [ -f "$USERDATA/.sq-attempt/result.txt" ] &&
            [ ! -L "$USERDATA/.sq-attempt" ] &&
            [ ! -L "$USERDATA/.sq-attempt/result.txt" ] &&
            head -c 1024 "$USERDATA/.sq-attempt/result.txt"
        exit 0
    fi
    # Already expanded by the Windows installer or another boot.
    [ "$(cat "$SYS_BLOCK/mmcblk0p6/size")" = 133983 ] || exit 0
    userdata_ready && grep -qx 'PARTNAME=ROMS' "$SYS_BLOCK/mmcblk0p6/uevent" || exit 1
    id=$(block_id mmcblk0p6) || exit 1
    mount_state "$ROMS" "$id" vfat absent || exit 1
    # Claim the attempt before any write. On interruption, never try again.
    mkdir "$USERDATA/.sq-attempt" && sync || exit 1
    /usr/bin/sq-provision > "$USERDATA/.sq-attempt/result.txt" 2>&1
    status=$?
    head -c 1024 "$USERDATA/.sq-attempt/result.txt"
    sync || exit 1
    exit "$status"
)

case "$1" in
    start|'')
        umask 077
        mkdir -p /run/retron || exit 1
        if [ -x /usr/bin/sq-clock ]; then /usr/bin/sq-clock start || :; fi
        check_media mmcblk0p5 "$USERDATA" ext2 rw mount && prepare_userdata || exit 1
        if [ -x /usr/bin/sq-clock ]; then /usr/bin/sq-clock resume || :; fi
        /usr/bin/sq-report START || echo 'Startup report unavailable.' >&2
        # A compact image may have a blank p6. This must not prevent menu boot.
        if [ -b "$DEV/mmcblk0p6" ]; then
            first_boot > /run/retron/storage.log 2>&1 ||
                echo 'First boot did not complete. Check the card report.' >> /run/retron/storage.log
            if check_media mmcblk0p6 "$ROMS" vfat ro mount 2>>/run/retron/storage.log; then
                echo 'ROMS: verified read-only FAT' >> /run/retron/storage.log
            else
                echo 'ROMS unavailable. Using local userdata.' | tee -a /run/retron/storage.log >&2
            fi
        fi ;;
    stop) : ;;  # BusyBox inittab unmounts filesystems after rcK.
    status) userdata_ready ;;
    *) exit 2 ;;
esac
