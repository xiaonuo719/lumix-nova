#!/bin/bash
# Isolated guest only. No host device passthrough or network.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/root"/{bin,dev,sys,proc,tmp}
cp "$ARM_ROOT"/bin/busybox "$work/root/bin/"
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o "$work/root/bin/guest-tap" testdata/tap.go
cp "$ARM_ROOT"/lib/modules/*/kernel/drivers/net/tun.ko "$work/root/"
cp "$ARM_OWLY" "$work/root/bin/owly"
cp ../../dist/nova-check-arm64 "$work/root/bin/nova-check"
cat > "$work/root/init" <<'INIT'
#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
trap 'poweroff -f' EXIT
set -e
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
nova-check >/tmp/before
cat /tmp/before
grep -q '"arch":"arm64"' /tmp/before
grep -q '"board_hint":"virt"' /tmp/before
grep -q '"tun_node":"absent"' /tmp/before
insmod /tun.ko
nova-check >/tmp/after
cat /tmp/after
grep -q '"tun_node":"present"' /tmp/after
grep -q '"sys_module_tun":"present"' /tmp/after
NOVA_VM=guest guest-tap &
sleep 1
ip link set awdl0 up
sleep 2
for i in 1 2 3 4; do if ip addr show dev awdl0 | grep -q "inet6 fe80:"; then break; fi; sleep 1; done
ip addr show dev awdl0 | grep -q "inet6 fe80:"
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent
owly browse --iface awdl0 --name NovaLab --seconds 2 --no-ble --json >/tmp/events
test ! -s /tmp/events
echo TAP_BROWSE_EMPTY_PASS
echo NOVA_CHECK_PASS
INIT
chmod +x "$work/root/init"
(cd "$work/root"; find . -print0 | cpio -0 -o --quiet --owner=0:0 --format=newc) > "$work/root.cpio"
timeout 60 "$QEMU_ARM" -machine virt -cpu cortex-a53 -m 256 -smp 2 -nographic -no-reboot -nodefaults -serial stdio -nic none -kernel "$ARM_ROOT"/boot/vmlinuz-* -initrd "$work/root.cpio" -append 'console=ttyAMA0 panic=1 quiet rdinit=/init' | tee "$work/result"
grep -q TAP_BROWSE_EMPTY_PASS "$work/result"
grep -q NOVA_CHECK_PASS "$work/result"
