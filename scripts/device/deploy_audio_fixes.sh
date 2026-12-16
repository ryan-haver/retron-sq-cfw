#!/bin/sh
# Manual staging helper. Existing, different settings are preserved.
set -eu
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd -P)
exec sh "$here/../../cfw/overlay/userdata/install_profiles.sh" audio "$@"
