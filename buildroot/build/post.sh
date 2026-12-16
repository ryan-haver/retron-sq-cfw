#!/bin/bash

BUILDROOT=$(pwd)
TARGET=$1
if [ "${2:-}" = --retron-sq ]; then
    # This board also installs generic partinit and Hyperkin UI packages.
    # Apply the reviewed media and UI policy after package installation.
    python3 -B "$BUILDROOT/../scripts/build/install_board_ui.py" "$TARGET" || exit 1
fi
NAME=$(whoami)
HOST=$(hostname)
DATETIME=$(date +"%Y-%m-%d %H:%M:%S")
echo "built by $NAME on $HOST at $DATETIME" > "$TARGET/timestamp" || exit 1
exit 0
