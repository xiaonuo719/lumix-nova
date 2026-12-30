#!/bin/bash
# Two extracted Panasonic 4.19.124 source trees, in S5M2X then S9 order.
set -euo pipefail
test "$#" = 2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
probe="$(dirname "$0")/../dist/nova-check-amd64"
generate() {
  local tree=$1 board=$2
  make -s -C "$tree" -f Makefile O="$work/$board" ARCH=arm64 "pvc04v_${board}_defconfig"
  "$probe" -config "$work/$board/.config"
}
generate "$1" MC8223X
generate "$2" MC8259
cd "$work"
sha256sum MC*/.config
diff -U0 MC8223X/.config MC8259/.config || test "$?" -eq 1
