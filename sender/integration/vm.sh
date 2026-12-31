#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$root"/{bin,dev,proc,sys,tmp,received}
cp "$ARM_ROOT"/bin/busybox "$root/bin/"
cp "$ARM_ROOT"/lib/modules/*/kernel/drivers/net/veth.ko "$root/"
if [[ -n ${BUNDLE:-} ]]; then
  mkdir "$root/pkg"
  tar -xzf "$BUNDLE" -C "$root/pkg" --strip-components=1
  (cd "$root/pkg"; sha256sum -c SHA256SUMS)
  mv "$root/pkg"/{owly,nova-send} "$root/bin/"
  if [[ ${NOVA_OVERLAY:-0} == 1 ]]; then mv "$root/pkg/nova-overlay" "$root/bin/"; fi
  rm -rf "$root/pkg"
else
  cp "$ARM_OWLY" "$root/bin/owly"
  cp ../../dist/nova-send-arm64 "$root/bin/nova-send"
fi
if [[ ${NOVA_OVERLAY:-0} == 1 ]]; then
  test -z "${BUNDLE:-}" || test -x "$root/bin/nova-overlay"
  test -n "${BUNDLE:-}" || cp ../../dist/nova-overlay-arm64 "$root/bin/nova-overlay"
fi
if [[ ${NOVA_PLAYBACK:-0} == 1 ]]; then touch "$root/test-playback"; fi
cp init "$root/"
chmod +x "$root/init"
ffmpeg -v error -f lavfi -i "nullsrc=s=6720x4480,geq=lum=random(1)*255:cb=128:cr=128" -frames:v 1 -q:v 2 "$root/src.jpg"
stat -c "Synthetic JPEG %s bytes" "$root/src.jpg"
test "$(stat -c%s "$root/src.jpg")" -ge 20971520
ffmpeg -v error -f lavfi -i testsrc2=s=800x600:d=0.1 -frames:v 1 -q:v 3 "$root/second JPG.jpeg"
(cd "$root"; find . -print0 | cpio -0 -o --quiet --owner=0:0 --format=newc) > "$root.cpio"
trap 'rm -rf "$root"; rm -f "$root.cpio"' EXIT
timeout 120 "$QEMU_ARM" -machine virt -cpu cortex-a53 -m 160 -smp 4 -nographic -no-reboot -nodefaults -serial stdio -nic none -kernel "$ARM_ROOT"/boot/vmlinuz-* -initrd "$root.cpio" -append 'cma=0 console=ttyAMA0 panic=1 quiet rdinit=/init' | tee "$root/result"
grep -q ARM64_NOVA_PASS "$root/result"
grep -q '已发送 100%' "$root/result"
grep -q NO_LINK_PASS "$root/result"
if [[ ${NOVA_OVERLAY:-0} == 1 ]]; then
  grep -q NOVA_OVERLAY_PASS "$root/result"
fi
if [[ ${NOVA_PLAYBACK:-0} == 1 ]]; then
  grep -q NOVA_PLAYBACK_PASS "$root/result"
fi
