#!/bin/sh
# Wired IPv4. Never wait for USB, link or DHCP on the boot path.
umask 077
run=/run/sq-ethernet
lib=/usr/lib/sq-ethernet
mkdir -p "$run" || exit 1

case "$1" in
    start)
        rm -f "$run/stop"
        "$0" monitor </dev/null >/dev/null 2>&1 &
        exit 0 ;;
    stop) : > "$run/stop"; exit 0 ;;
    monitor) ;;
    *) exit 2 ;;
esac
exec 9>"$run/lock"
flock -n 9 || exit 0

# A bench card can opt in at boot. Only accept a file on the SD ROMS volume
# that S21 mounted read-only. The helper validates the entire record and
# only sends to a directly attached private subnet. Never source card text.
rm -f "$run/live" "$run/client" "$run/display" "$run/pending"
if [ -f /mnt/sdcard/SQ-LIVE.TXT ] && [ ! -L /mnt/sdcard/SQ-LIVE.TXT ]; then
    (
        . /etc/retron-storage.sh
        roms_ready && head -c 65 "$ROMS/SQ-LIVE.TXT" > "$run/live" || exit 1
        if [ -f "$ROMS/SQ-SSH.PUB" ] && [ ! -L "$ROMS/SQ-SSH.PUB" ]; then
            head -c 128 "$ROMS/SQ-SSH.PUB" > "$run/client"
        fi
    ) || rm -f "$run/live" "$run/client"
fi

server=
binding=
stop_bench() {
    if [ -n "$server" ]; then
        kill "$server" 2>/dev/null
        wait "$server" 2>/dev/null
        server=
    fi
    rm -f "$run/display" "$run/pending"
    binding=
}

update_bench() {
    [ -s "$run/client" ] || return 0
    case "$state" in "DHCP WAIT"|"NO LINK") stop_bench; return ;; esac
    addresses=$("$lib/live" address) || { stop_bench; return; }
    if [ "$binding" != "$addresses" ]; then
        stop_bench
        binding=$addresses
        : > "$run/pending"
        # The helper returns two verified, canonical private IPv4 addresses.
        "$lib/bench-start" "${binding% *}" "${binding#* }" 9>&- &
        server=$!
    elif [ -n "$server" ] && ! kill -0 "$server" 2>/dev/null; then
        # A bad key or failed start waits for a new link, avoiding a retry loop.
        wait "$server" 2>/dev/null
        server=
        rm -f "$run/display" "$run/pending"
    fi
    if [ -n "$server" ] && [ -s /run/sq-ssh/link-test ]; then
        : > /run/sq-ssh/link-test
        if [ "$state" = "LAN READY" ]; then : > "$run/request"; fi
    fi
}

show() {
    [ "$last" != "$1" ] || return 0
    echo "$1" > "$run/status.new" && mv -f "$run/status.new" "$run/status" && last=$1
}

# Match the SQ's external host by controller, never by a presumed eth0 or
# USB bus number. The internal cartridge reader is on a different controller.
select_adapter() {
    for net in /sys/class/net/*; do
        [ -L "$net/device/driver" ] || continue
        path=$(readlink -f "$net/device") || continue
        port=${path##*/}
        bus=${port%%-*}
        case "$bus" in ''|*[!0-9]*) continue ;; esac
        case "$path" in
            */10180000.usb/usb"$bus"/*) ;;
            *)
                node=$(readlink -f "/sys/bus/usb/devices/usb$bus/../of_node") || continue
                [ "${node##*/}" = usb@10180000 ] || continue ;;
        esac
        driver=$(readlink -f "$net/device/driver") || continue
        driver=${driver##*/}
        case "$driver" in
            r8152|asix|ax88179_178a|cdc_ether|cdc_ncm|smsc95xx|dm9601|sr9700|lan78xx) ;;
            *) continue ;;
        esac
        read -r index < "$net/ifindex" && ifconfig "${net##*/}" up || continue
        iface=${net##*/}
        echo "$iface" > "$run/interface"
        echo "$index" > "$run/index"
        echo "$driver" > "$run/driver"
        return 0
    done
    return 1
}

same_device() {
    [ -r "$net/ifindex" ] && read -r current < "$net/ifindex" && [ "$current" = "$index" ]
}

disconnect() {
    stop_bench
    if [ -n "$client" ]; then
        kill "$client" 2>/dev/null
        wait "$client" 2>/dev/null
        client=
        if same_device; then
            interface=$iface "$lib/lease" deconfig
        else
            rm -f /tmp/resolv.conf
        fi
    fi
    rm -f "$run/lease" "$run/result" "$run/request"
}

# Only a deliberate hold in SQ Check requests a bounded DNS + TCP test.
check_link() {
    state="DHCP WAIT"
    if [ -s "$run/lease" ]; then IFS= read -r state < "$run/lease"; fi
    update_bench
    if [ "$state" = "LAN READY" ]; then
        if [ -f "$run/request" ]; then
            rm -f "$run/request"
            show "TESTING"
            "$lib/check"
            case $? in
                0) result="TCP OK" ;;
                1) result="DNS FAIL" ;;
                2) result="TCP FAIL" ;;
                *) result="TIMEOUT" ;;
            esac
            echo "$result" > "$run/result"
        fi
        if [ -s "$run/result" ]; then IFS= read -r state < "$run/result"; fi
    fi
    show "$state"
    if [ -s "$run/live" ]; then "$lib/live" || :; fi
}

show "STARTING"
: > "$run/failed"
while read -r module; do
    [ -d "/sys/module/$module" ] || insmod "$lib/$module.ko" ||
        echo "$module" >> "$run/failed"
done < "$lib/modules"

trap 'disconnect; exit 0' INT TERM
while [ ! -e "$run/stop" ]; do
    if ! select_adapter; then
        if [ -s "$run/failed" ]; then show "DRIVER ERROR"; else show "NO ADAPTER"; fi
        sleep 2
        continue
    fi
    while [ ! -e "$run/stop" ] && same_device; do
        if ! read -r carrier < "$net/carrier" || [ "$carrier" != 1 ]; then
            [ -z "$client" ] || disconnect
            show "NO LINK"
        else
            if [ -n "$client" ] && ! kill -0 "$client" 2>/dev/null; then disconnect; fi
            if [ -z "$client" ]; then
                udhcpc -f -i "$iface" -s "$lib/lease" -t 3 -T 3 -A 10 9>&- &
                client=$!
            fi
            check_link
        fi
        sleep 2
    done
    disconnect
    if same_device; then ifconfig "$iface" down; fi
    rm -f "$run/driver" "$run/interface" "$run/index"
done
show "STOPPED"
