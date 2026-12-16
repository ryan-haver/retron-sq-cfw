#!/bin/bash
# Single full release entry point. No source edits, signing or best-effort builds.
set -euo pipefail
export PATH="$PATH:/usr/sbin:/sbin"
here=$(cd -- "$(dirname -- "$0")" && pwd)
if [[ ${1:-} = -h || ${1:-} = --help ]]; then
    exec python3 -B "$here/build_release.py" --help
fi
for tool in python3 unsquashfs mksquashfs mke2fs debugfs e2fsck sgdisk readelf; do
    command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done
if (( EUID != 0 )); then
    command -v fakeroot >/dev/null || { echo "Linux packaging needs fakeroot for /dev/console." >&2; exit 1; }
    exec fakeroot -- python3 -B "$here/build_release.py" "$@"
fi
exec python3 -B "$here/build_release.py" "$@"
