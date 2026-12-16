#!/bin/sh
# Only mount known userdata. No repair, resize, format, overlays or p6 access.
. "${RQ_ROOT:-}/etc/check_dumper.sh"
case "$1" in
  start|'')
    if ! userdata_ready; then
        # Do not replace a wrong or read-only existing mount.
        parent_id=$(userdata_mount_state absent) || exit 1
        userdata_effective_mount "$parent_id" || exit 1
        userdata_device || exit 1
        mount -t ext2 -o rw,noatime,nosuid,nodev \
            "$RQ_ROOT/dev/mmcblk0p5" "$USERDATA" || exit 1
    fi
    prepare_userdata ;;
  stop) : ;;
  *) exit 2 ;;
esac
