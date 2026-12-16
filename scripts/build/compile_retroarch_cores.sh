#!/bin/bash
# Use the SDK's pinned packages and target compiler, never the host's default
# cross compiler or a mutable clone of an upstream repository.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
tree="$here/../../buildroot"
out=
output=
usage() { echo "Usage: $0 [--buildroot TREE] --out-of-tree CONFIGURED_BUILD --output NEW_DIRECTORY"; }
while (($#)); do
    case "$1" in
        -b|--buildroot) tree=${2:?missing Buildroot tree}; shift 2 ;;
        --out-of-tree) out=${2:?missing Buildroot output}; shift 2 ;;
        -o|--output) output=${2:?missing core output}; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
[[ -n "$out" && -f "$out/.config" && -n "$output" && ! -e "$output" ]] ||
    { usage >&2; exit 2; }
out=$(cd -- "$out" && pwd)
bash "$here/../verify/check_buildroot_config.sh" "$out/.config"
cores=(gpsp gambatte fceumm snes9x2005)
make -C "$tree" "O=$out" "BR2_PRIMARY_SITE=file://$(realpath "$tree")/dl" "${cores[@]/#/libretro-}"
# Catch old host-selected interpreter builds that still satisfy the ARM ABI.
gpsp=("$out"/build/libretro-gpsp-*)
[[ ${#gpsp[@]} == 1 && -s "${gpsp[0]}/cpu_threaded.o" && -s "${gpsp[0]}/arm/arm_stub.o" ]] ||
    { echo 'Missing gpSP ARM backend. Use a fresh RetroN SQ SDK directory.' >&2; exit 1; }
for core in "${cores[@]}"; do
    file="$out/target/usr/lib/libretro/${core}_libretro.so"
    [[ -f "$file" && -s "$file" && ! -L "$file" ]] ||
        { echo "Missing Buildroot output: $file" >&2; exit 1; }
done
mkdir -- "$output"
for core in "${cores[@]}"; do
    install -m 755 "$out/target/usr/lib/libretro/${core}_libretro.so" "$output/"
done
