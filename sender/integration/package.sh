#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
name=nova-send-0.3-linux-arm64
mkdir "$tmp/$name"
cp ../dist/nova-send-arm64 "$tmp/$name/nova-send"
cp README.md ../dist/arm64/{owly,owlyd,OWLY-LICENSE} integration/owly-musl.patch "$tmp/$name/"
(cd "$tmp/$name"; sha256sum * > SHA256SUMS)
tar -czf "../dist/$name.tar.gz" -C "$tmp" "$name"
