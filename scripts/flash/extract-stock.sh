#!/bin/sh
# Extract only the six known, byte-verified firmware inputs to a fresh directory.
set -eu
[ "$#" -eq 2 ] || { echo "Usage: $0 STOCK_IMAGE NEW_DIRECTORY" >&2; exit 2; }
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
exec python3 -B "$here/../build/release_image.py" extract-stock "$1" "$2"
