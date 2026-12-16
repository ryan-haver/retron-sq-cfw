#!/bin/sh
# PID 1 of the disposable emulator filesystem. No console storage attached.
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t tmpfs tmpfs /tmp
mount -t tmpfs tmpfs /run
run=/run/sq-ethernet
service=/etc/init.d/S41ethernet
fail() {
    echo "SQ-FAIL $*"
    while :; do sleep 5; done
}
expect_state() {
    n=0
    while ! grep -qx "$1" "$run/status" 2>/dev/null; do
        n=$((n+1))
        [ "$n" -lt 20 ] || fail "expected $1, got $(cat "$run/status")"
        sleep 1
    done
}
verify_lan() {
    expect_state "LAN READY"
    grep -qx cdc_ether "$run/driver" || fail driver
    grep -q '^nameserver 10\.0\.2\.3$' /etc/resolv.conf || fail resolver
    ip route | grep -q '^default via 10\.0\.2\.2 dev usb0' || fail route
    ping -c 1 -W 2 10.0.2.2 >/dev/null || fail gateway
    grep -qi 'QEMU USB Keyboard' /proc/bus/input/devices || fail keyboard
}

if [ -f /live-test ]; then
    mkdir -p /run/retron
    echo 7 > /run/retron/report.number
    echo "ROMS OK  LOG OK  KERNEL OK  CART LOADER" > /run/retron/status
    touch /run/retron/game.pid
fi
if [ -f /ssh-test ]; then
    dir=/tmp/userdata
    mkdir -p "$dir/SQREPORT" "$dir/saves" "$dir/states"
    printf 'RetroN SQ report v1\nboot=7\nphase=START\n\n[end]\n' > "$dir/SQREPORT/B3START.TXT"
    printf 'RetroN SQ report v1\nboot=7\nphase=READY\n\n[end]\n' > "$dir/SQREPORT/B3READY.TXT"
    (printf 'SQC1\001'; head -c 27 /dev/zero) > "$dir/saves/SQ Hardware Check.srm"
    (printf 'SQP\001\002\375'; head -c 32762 /dev/zero) > "$dir/saves/SQ Path.srm"
fi
"$service" start || fail startup
expect_state "NO ADAPTER"
if [ -f /live-test ]; then
    [ -s "$run/live" ] || fail "missing status destination"
else
    [ ! -e "$run/live" ] || fail "unsolicited live configuration"
fi
[ ! -s "$run/failed" ] || fail insmod
while read -r mod; do [ -d "/sys/module/$mod" ] || fail "$mod"; done < /usr/lib/sq-ethernet/modules
echo SQ-ATTACH
verify_lan
[ ! -e "$run/result" ] || fail "unsolicited probe"
if [ -f /ssh-test ]; then
    n=0
    while [ ! -s "$run/display" ]; do
        n=$((n+1))
        if [ "$n" -ge 90 ]; then
            fail "SSH display"
        fi
        if [ $((n % 10)) = 2 ]; then
            echo "SQ key pending, kernel entropy $(cat /proc/sys/kernel/random/entropy_avail)"
            for p in /proc/[0-9]*/comm; do
                if grep -qx dropbearkey "$p" 2>/dev/null; then
                    echo "key state $(cat "${p%/comm}/wchan")"
                fi
            done
        fi
        sleep 1
    done
    # Let the PC see STARTED before simulating an automatic menu recovery.
    sleep 3
    echo 'private diagnostic text' > /run/retron/recovery.log
    # A guest-side snapshot failure closes the connection before SSH can
    # send its host key. Check the packaged helper independently first.
    /usr/lib/sq-ethernet/bench-snapshot || fail "local diagnostic snapshot"
    grep -qx 'boot 7' /run/sq-ssh/status || fail "local boot status"
    grep -qx 'marker 001' /run/sq-ssh/progress || fail "local marker"
    grep -qx 'score 02' /run/sq-ssh/progress || fail "local score"
    if grep -q 'private diagnostic text' /run/sq-ssh/status; then fail "private status"; fi
    echo SQ-SNAPSHOT-OK
    echo "SQ-PAIR $(cat "$run/display")"
    if [ -f /online ]; then
        expect_state "TCP OK"
    else
        sleep 20
    fi
else
    [ ! -e "$run/display" ] && [ ! -e /run/sq-ssh ] || fail "unsolicited SSH"
fi
if [ -f /online ]; then
    if [ -x /sq-hold ]; then
        /sq-hold || fail "SQ Check button test $?"
        echo SQ-BUTTON
    elif [ ! -f /ssh-test ]; then
        touch "$run/request"
    fi
    expect_state "TCP OK"
    echo SQ-INTERNET
fi
echo SQ-DETACH
expect_state "NO ADAPTER"
[ ! -f "$run/display" ] || fail "stale SSH binding"
[ ! -s /etc/resolv.conf ] && [ ! -e "$run/result" ] || fail "stale connection"
[ -z "$(ip route)" ] || fail "residual routes"
echo SQ-REATTACH
if [ -f /live-test ]; then
    touch /run/retron/userdata.unmounted
    echo 0 > /run/retron/exited
fi
verify_lan
if [ -f /live-test ]; then sleep 3; fi
"$service" stop
expect_state STOPPED
[ ! -s /etc/resolv.conf ] && [ -z "$(ip route)" ] || fail shutdown
echo SQ-PASS
while :; do sleep 5; done
