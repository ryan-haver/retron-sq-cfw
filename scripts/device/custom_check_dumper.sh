#!/bin/sh
# Compatibility library for callers that source this file. Require the real
# service so installing this shim in its place cannot recursively start it.
if grep -q '^service_action() (' /etc/check_dumper.sh; then
    . /etc/check_dumper.sh
else
    echo 'Install the CFW launcher on the read-only root first.' >&2
    # A sourced file reports failure to its caller without exiting the shell.
    false
fi
