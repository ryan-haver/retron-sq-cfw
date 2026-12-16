#!/bin/sh
# Both login shell and forced command. Only exact verbs select local files.
set -eu
umask 077
PATH=/bin:/usr/bin
export PATH
[ "$#" = 2 ] && [ "$1" = -c ] && [ "$2" = /usr/lib/sq-ethernet/bench-query ] || exit 2
[ "$(id -u)" = 727 ] || exit 2
cd /run/sq-ssh
case "${SSH_ORIGINAL_COMMAND:-}" in
    status) exec cat status ;;
    progress) exec cat progress ;;
    inputs) exec cat inputs ;;
    reports) exec cat reports/index ;;
    report-start) file=START ;;
    report-ready) file=READY ;;
    report-late) file=LATE ;;
    report-cart) file=CART ;;
    report-fault) file=FAULT ;;
    report-reset) file=RESET ;;
    report-exit) file=EXIT ;;
    test-link)
        grep -Eq '^network (LAN READY|DNS FAIL|TCP FAIL|TCP OK|TIMEOUT)$' status ||
            { echo 'Wait for a usable IPv4 lease and DNS.' >&2; exit 4; }
        echo 1 > link-test
        echo 'Requested SQ link check. Use status to see the result.'
        exit 0 ;;
    *) echo 'Choose status, progress, inputs, reports, report-PHASE or test-link.' >&2; exit 2 ;;
esac
[ -s "reports/$file" ] || exit 3
exec cat "reports/$file"
