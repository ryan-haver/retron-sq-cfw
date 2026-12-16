#!/bin/sh
# BusyBox udhcpc callback. Use only the selected adapter and numeric IPv4
# options. Ignore host names, search suffixes, vendor data and option scripts.
set -f
umask 077
run=/run/sq-ethernet
[ -n "${interface:-}" ] && [ "$interface" = "$(cat "$run/interface")" ] || exit 1
# A quick unplug/replug can reuse the name before the old client exits.
read -r index < "/sys/class/net/$interface/ifindex" &&
    [ "$index" = "$(cat "$run/index")" ] || exit 1

ipv4() (
    case "$1" in ''|*[!0-9.]*|.*|*.|*..*) exit 1 ;; esac
    IFS=.
    set -- $1
    [ "$#" = 4 ] || exit 1
    for part do
        [ "${#part}" -le 3 ] && [ "$part" -le 255 ] || exit 1
    done
)

lease() {
    echo "$1" > "$run/lease.new" && mv -f "$run/lease.new" "$run/lease"
}

clear_link() {
    ip -4 route del default dev "$interface" 2>/dev/null
    ip -4 addr flush dev "$interface" 2>/dev/null
    rm -f /tmp/resolv.conf "$run/result" "$run/request"
    lease "DHCP WAIT"
}

case "$1" in
    deconfig|nak) clear_link; exit ;;
    bound|renew) ;;
    *) exit 0 ;;
esac

if ! ipv4 "$ip" || [ "$ip" = 0.0.0.0 ] || ! ipv4 "$subnet" ||
   ! ifconfig "$interface" "$ip" netmask "$subnet" up; then
    clear_link
    exit 1
fi

# A lease can be local-only. Do not carry an old route or resolver across
# renewals if the new server no longer offers one.
state="NO ROUTE"
for gateway in $router; do
    ipv4 "$gateway" && [ "$gateway" != 0.0.0.0 ] || continue
    if ip -4 route replace default via "$gateway" dev "$interface"; then
        state="NO DNS"
        break
    fi
done
if [ "$state" = "NO ROUTE" ]; then
    ip -4 route del default dev "$interface" 2>/dev/null
fi
tmp=$(mktemp /tmp/sq-dns.XXXXXX) || { clear_link; exit 1; }
count=0
for server in $dns; do
    ipv4 "$server" && [ "$server" != 0.0.0.0 ] || continue
    printf 'nameserver %s\n' "$server" >> "$tmp" || break
    count=$((count+1))
    [ "$count" -lt 3 ] || break
done
if ! chmod 644 "$tmp" || ! mv -f "$tmp" /tmp/resolv.conf; then
    rm -f "$tmp"
    clear_link
    exit 1
fi
if [ "$state" = "NO DNS" ] && [ "$count" -gt 0 ]; then state="LAN READY"; fi
rm -f "$run/result"
lease "$state"
