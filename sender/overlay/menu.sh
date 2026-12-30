#!/bin/bash
# Build only the upstream user-space menu preview. No device binaries or USB.
set -euo pipefail
cd "$(dirname "$0")"
src=$PWD
core=$(realpath "${LUMIX_CORE:?point to the pinned lumix-core tree}")
mkdir -p ../../dist
out=$(realpath ../../dist)
work=$(mktemp -d "$out/menu.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir -p "$work"/{device/{src,assets,tools},plugins,menu}
(cd "$core"; sha256sum -c "$src/menu.sha256")
cp "$core"/{lumix.h,core.c} "$work/"
cp "$core"/plugins/{thirds,rec_border}.c nova.c nova.h "$work/plugins/"
cp "$core/device/Makefile" "$work/device/"
cp "$core/device/src/"{lx*.[ch],host_main.c} "$work/device/src/"
cp "$core/device/tools/gen_assets.py" "$work/device/tools/"
cp "$core/menu/native.json" "$work/menu/"
cp "${NOVA_FONTS:-$core/device/assets}"/NotoSansSC_{400Regular,700Bold}.ttf "$work/device/assets/"
cd "$work"
patch -s -p1 --fuzz=0 <"$src/lumix-menu.patch"
zig=${ZIG:-zig}
"$zig" cc -target aarch64-linux-musl -std=c11 -O2 -g0 -ffreestanding -nostdlib -fno-builtin \
    -fno-stack-protector -I. -Wall -Wextra -Werror -c plugins/nova.c -o nova-lx-arm64.o
undefined=$(nm -u nova-lx-arm64.o)
test -z "$undefined" || { echo "$undefined"; exit 1; }
cd device
# Omit optional character art. Only render the default theme.
"${PYTHON:-python3}" -B -c 'import tools.gen_assets as assets; assets.CAST_NAMES=[]; assets.main()'
make build/lxhost
bash "$src/test-menu.sh" "$PWD/build/lxhost" "$PWD/build"
mv build/lxhost build/native
make CC="$zig cc -target aarch64-linux-musl -static" build/lxhost
for state in on off recording; do
    case $state in
        on) keys=ttttdde; name=Nova-Lumix-Core ;;
        off) keys=ttttdd; name=Nova-Lumix-Off ;;
        recording) keys=ttttddete; name=Nova-Lumix-Recording ;;
    esac
    build/native --keys "$keys" --out build/host.ppm >/dev/null
    "${QEMU:-qemu-aarch64}" build/lxhost --keys "$keys" --out build/arm64.ppm | tail -1
    cmp build/host.ppm build/arm64.ppm
    ffmpeg -nostdin -loglevel error -i build/arm64.ppm -frames:v 1 "build/$name.png"
done
cp build/Nova-Lumix-*.png ../nova-lx-arm64.o "$out/"
echo NOVA_ARM_MENU_PASS
