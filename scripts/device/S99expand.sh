#!/bin/sh
# Compatibility hook for older manual installs. Storage is provisioned offline.
case "$1" in
    start|stop) exit 0 ;;
    *) echo "Usage: $0 {start|stop}" >&2; exit 2 ;;
esac
