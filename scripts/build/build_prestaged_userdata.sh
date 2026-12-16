#!/bin/sh
# Populate a fresh directory from verified stock ext2, without a loop mount.
set -eu
[ "$#" -eq 2 ] || { echo "Usage: $0 STOCK_ROOT NEW_STAGING_DIRECTORY" >&2; exit 2; }
if [ "$(id -u)" -ne 0 ]; then
    command -v fakeroot >/dev/null || { echo "Install fakeroot for debugfs extraction." >&2; exit 1; }
    exec fakeroot -- sh "$0" "$@"
fi
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
python3 -B - "$here" "$1" "$2" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from build_release import unpack_user
from prepare_release import install_userdata
from release_image import verify_stock
source = verify_stock(Path(sys.argv[2]))["userdata"]
target = Path(sys.argv[3]).absolute()
unpack_user(source, target)
install_userdata(target)
print(f"Created ext2 userdata staging in {target}")
PY
