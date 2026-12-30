#!/bin/bash
# Test the upstream lxhost interface, with the real third plugin compiled in.
set -euo pipefail
host=${1:?absolute path to patched lxhost}
assets=${2:?generated asset directory}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
frame() {
    local name=$1 keys=$2
    "$host" --assets "$assets" --keys "$keys" --out "$work/$name.ppm" | tail -1 > "$work/$name.txt"
}
frame off ttttdd
grep -q 'nova=0' "$work/off.txt"
frame on ttttdde
grep -q 'nova=1' "$work/on.txt"
grep -q 'nova_rects=3' "$work/on.txt"
frame recording ttttddete
grep -q 'rec=1' "$work/recording.txt"
grep -q 'nova_rects=0' "$work/recording.txt"
frame resumed ttttddetee
grep -q 'nova_rects=3' "$work/resumed.txt"
frame disabled ttttddee
grep -q 'nova_rects=0' "$work/disabled.txt"
cmp "$work/off.ppm" "$work/disabled.ppm"
frame full_off ttttddf
frame full_on ttttddef
if cmp -s "$work/full_off.ppm" "$work/full_on.ppm"; then exit 1; fi
frame full_rec_off ttttddtef
frame full_rec_on ttttddetef
cmp "$work/full_rec_off.ppm" "$work/full_rec_on.ppm"
echo NOVA_MENU_PASS
