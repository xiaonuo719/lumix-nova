#!/bin/bash
# Build the aarch64 device menu host (upstream lumix-core + Nova third plugin).
#
# Inputs (env):
#   LUMIX_CORE  pinned doubleloves/lumix-core tree (commit 853d3fb1...)
#   NOVA_FONTS  dir with NotoSansSC_400Regular.ttf and NotoSansSC_700Bold.ttf
#               (Noto Sans CJK SC Regular/Bold OTF renamed, OFL 1.1)
#   ZIG         zig 0.14.1 binary (or `pip install ziglang==0.14.1`)
#   OUT         output ELF (default ../../dist/lumix-core-nova-arm64.elf)
#
# What it does: copies the pinned core, applies sender/overlay/lumix-menu.patch
# (registers the "Nova 传输进度" toggle under 监看辅助), fixes the upstream
# blobs_dev.c .incbin quoting, generates bundled assets, builds `make dev`
# (freestanding aarch64, no libc), strips it.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NOVA="$(cd "$HERE/../.." && pwd)"
core=$(realpath "${LUMIX_CORE:?set LUMIX_CORE to the pinned lumix-core tree}")
fonts="${NOVA_FONTS:?set NOVA_FONTS to the directory holding the two font files}"
zig="${ZIG:-zig}"
out="${OUT:-$NOVA/dist/lumix-core-nova-arm64.elf}"

(cd "$core"; sha256sum -c "$NOVA/sender/overlay/menu.sha256")

work=$(mktemp -d /tmp/nova-host.XXXXXX)
trap 'rm -rf "$work"' EXIT
cp -a "$core"/. "$work"/
cd "$work"
patch -s -p1 --fuzz=0 < "$NOVA/sender/overlay/lumix-menu.patch"
cp "$NOVA/sender/overlay/nova.c" "$NOVA/sender/overlay/nova.h" plugins/
cp "$fonts/NotoSansSC_400Regular.ttf" device/assets/NotoSansSC_400Regular.ttf
cp "$fonts/NotoSansSC_700Bold.ttf" device/assets/NotoSansSC_700Bold.ttf
# upstream blobs_dev.c is missing the closing quote of each .incbin path
sed -i 's#build/font.bin/"#build/font.bin\\"#; s#build/native.bin/"#build/native.bin\\"#; s#build/cast.bin/"#build/cast.bin\\"#' device/src/blobs_dev.c
cd device
python3 -B tools/gen_assets.py
make CC="$zig cc -target aarch64-linux-gnu" \
     DEVFLAGS="-ffreestanding -nostdlib -fno-builtin -fno-stack-protector -fno-pie -static -Wl,-e,_start" \
     dev
mkdir -p "$(dirname "$out")"
if command -v llvm-strip >/dev/null 2>&1; then
    llvm-strip --strip-all build/lumix-core.elf -o "$out"
else
    cp build/lumix-core.elf "$out"
fi
ls -l "$out"
file "$out"
sha256sum "$out"
