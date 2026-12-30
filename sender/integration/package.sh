#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
name=nova-send-0.5-lab-linux-arm64
mkdir "$tmp/$name"
cp ../dist/nova-send-arm64 "$tmp/$name/nova-send"
cp ../dist/nova-ble-wake-arm64 "$tmp/$name/nova-ble-wake"
cp ../dist/nova-overlay-arm64 "$tmp/$name/nova-overlay"
cp overlay/LUMIX-CORE-LICENSE integration/patches/*.patch "$tmp/$name/"
cp README.md ../dist/arm64/{owly,owlyd,OWLY-LICENSE} integration/owly-musl.patch "$tmp/$name/"
(cd "$tmp/$name"; sha256sum * > SHA256SUMS)
tar -czf "../dist/$name.tar.gz" -C "$tmp" "$name"
