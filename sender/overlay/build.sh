#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
core=${LUMIX_CORE:?set LUMIX_CORE to the pinned lumix-core directory}
(cd "$core"; sha256sum -c - <<'HASH'
fad948d403fef9d72ec65cd8e7d906b9ab2356daf5d0681051cf3fcf250d0755  core.c
a6ae7ec8eb9dc697735edf4c971740f44633fa4eac6ee0d0f3ad47db66ef2b35  lumix.h
HASH
)
mkdir -p ../../dist
args=(-std=c11 -O2 -Wall -Wextra -Werror -DNOVA_LAB -I"$core" nova.c "$core/core.c")
cc "${args[@]}" -o ../../dist/nova-overlay-native
bash test.sh ../../dist/nova-overlay-native
"${ZIG:-zig}" cc -target aarch64-linux-musl -static "${args[@]}" -o ../../dist/nova-overlay-arm64
