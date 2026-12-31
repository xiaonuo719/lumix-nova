#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
base=$PWD/../../..
QEMU_ARM=${QEMU_ARM:-$HOME/.cache/nova-build/vm/usr/bin/qemu-system-aarch64}
if ! command -v go >/dev/null; then export PATH="$HOME/.cache/nova-go/go/bin:$PATH"; fi
arm=${VIRT_ROOT:-"$base/.tmp/arm-virt-419124"}
lab=$base/.tmp/hwsim
sys=$lab/sysroot
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$work/root
mkdir -p "$root"/{bin,sbin,dev,etc,lib,proc,run,sys,tmp,received,card1/DCIM/100,card2/DCIM/100}
cp "$arm/bin/busybox" "$sys/sbin/iw" "$lab/sim_peer" "$root/bin/"
cp "$sys/bin/ip" "$root/sbin/ip"
for so in ld-linux-aarch64.so.1 libc.so.6 libbpf.so.1 libelf.so.1 libmnl.so.0 libbsd.so.0 libcap.so.2 libmd.so.0 libnl-3.so.200 libnl-genl-3.so.200 libz.so.1; do
  cp -L "$(find "$sys" -name "$so" -print -quit)" "$root/lib/$so"
done
cp "$base/dist/arm64/owly" "$root/bin/"
cp "$base/dist/nova-check-arm64" "$root/bin/nova-check"
cp "$base/dist/nova-send-arm64" "$root/bin/nova-send"
cp "$base/dist/nova-overlay-arm64" "$root/bin/nova-overlay"
CGO_ENABLED=0 GOARCH=arm64 GOOS=linux go build -trimpath -ldflags="-s -w" -o "$root/bin/sim-uart" testdata/uart.go
cp init "$root/init"
chmod +x "$root/init"
ffmpeg -v error -f lavfi -i "nullsrc=s=6000x4000,geq=lum=random(1)*255:cb=128:cr=128" -frames:v 1 -q:v 2 "$root/card1/DCIM/100/A.JPG"
ffmpeg -v error -f lavfi -i testsrc2=s=480x320:d=0.1 -frames:v 1 -q:v 3 "$root/card2/DCIM/100/A.JPG"
(cd "$root"; find . -print0 | cpio -0 -o --quiet --owner=0:0 --format=newc) > "$work/guest.cpio"
timeout 300 "$QEMU_ARM" -machine virt,gic-version=3 -cpu cortex-a53 -m 160 -smp 1 -nographic -no-reboot -nodefaults -serial stdio -nic none \
  -device virtio-rng-device -kernel "$arm/boot/vmlinuz-4.19.124-nova-virt" -initrd "$work/guest.cpio" \
  -append 'console=ttyAMA0 panic=1 quiet rdinit=/init mac80211_hwsim.radios=2' | tee "$work/result"
test "$(grep -c '^BLE_PTY_RESTORED' "$work/result")" -eq 6
test "$(grep -c '^RADIO_DOWN_PASS camera' "$work/result")" -eq 2
grep -q '^BLE_REPULSE_PASS' "$work/result"
grep -q '^HWSIM_LATE_DISCOVERY_PASS' "$work/result"
grep -q '^HWSIM_REOPEN_PASS' "$work/result"
grep -q '^NOVA_HWSIM_PASS' "$work/result"
