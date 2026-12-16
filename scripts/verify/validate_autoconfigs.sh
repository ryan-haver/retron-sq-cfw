#!/bin/sh
# Portable controller-profile checks for the CFW overlay.
set -eu
[ "$#" -eq 1 ] && [ -d "$1" ] || { echo "Usage: $0 AUTOCONFIG_DIRECTORY" >&2; exit 2; }
count=0
for file in "$1"/*.cfg; do
    [ -s "$file" ] && [ -f "$file" ] && [ ! -L "$file" ] || {
        echo "Missing or empty controller profile: $file" >&2; exit 1
    }
    LC_ALL=C awk '
        function error(msg) {print FILENAME ":" FNR ": " msg; failed=1}
        /\r/ {error("use LF line endings")}
        /^[[:space:]]*(#|$)/ {next}
        {
            if ($0 !~ /^[[:space:]]*[a-zA-Z0-9_]+[[:space:]]*=[[:space:]]*("[^"]*"|[-+a-zA-Z0-9_]+)[[:space:]]*(#.*)?$/) {
                error("malformed setting"); next
            }
            key=$0; sub(/=.*/, "", key); gsub(/[[:space:]]/, "", key)
            if (key in fields) error("duplicate " key)
            value=$0; sub(/^[^=]*=[[:space:]]*/, "", value)
            if (sub(/^"/, "", value)) sub(/".*$/, "", value)
            else sub(/[[:space:]#].*$/, "", value)
            fields[key]=value
        }
        END {
            if (fields["input_device"] !~ /[^[:space:]]/) error("missing device")
            if (fields["input_driver"]!="udev") error("expected udev driver")
            split("input_vendor_id input_product_id", keys, " ")
            for (n in keys) {
                v=fields[keys[n]]
                if (v !~ /^[0-9]+$/ || v+0 > 65535) error("invalid decimal " keys[n])
            }
            exit failed ? 1 : 0
        }' "$file" >&2
    count=$((count + 1))
done
echo "Validated $count controller profiles."
