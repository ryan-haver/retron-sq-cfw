#!/bin/sh
# The builder installs this as /etc/reset-btn.sh in read-only SquashFS.
exec /etc/init.d/S50retroarch reset
