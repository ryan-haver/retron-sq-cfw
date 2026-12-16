#!/bin/bash
# Compatibility entry point. Do not chain it after build_release_image-v2.sh.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
if [[ -n "${BUILD_DIR:-}" ]]; then
    set -- --stock-root "$BUILD_DIR" --release "$BUILD_DIR/release_output" "$@"
fi
exec bash "$here/build_release_image-v2.sh" "$@"
