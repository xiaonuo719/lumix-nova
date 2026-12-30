#!/bin/bash
# Host-side isolated guest test. No shared mounts, storage or USB passthrough.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p .tmp
work=$(mktemp -d "$PWD/.tmp/lite.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
root=$work/root
mkdir -p "$root"/{bin,proc,tmp,dev}
cp "$ARM_ROOT"/bin/busybox "$root/bin/"
(cd dist && sha256sum -c nova-lite-dual.sha256)
tar -xOf dist/nova-lite-dual-linux.tar.gz nova-lite-arm64 >"$root/lite"
cmp "$root/lite" dist/nova-lite-arm64
mkdir -p "$root"/{a,b}/DCIM/100
ffmpeg -v error -f lavfi -i testsrc2=s=6000x4000 -frames:v 1 -q:v 2 "$root/a/DCIM/100/P1000001.JPG"
cp "$root/a/DCIM/100/P1000001.JPG" "$root/b/DCIM/100/P1000001.JPG"
cat >"$root/init" <<'INIT'
#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
trap 'poweroff -f' EXIT
set -e
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t tmpfs -o size=12m,nodev,nosuid tmpfs /tmp
grep -q ' /tmp tmpfs ' /proc/mounts
ip link set lo up
cp /lite /tmp/lite
chmod 700 /tmp/lite
/tmp/lite -self-test
/tmp/lite -dcim /a/DCIM /b/DCIM >/tmp/address &
pid=$!
for i in 1 2 3 4 5; do test ! -s /tmp/address || break; sleep 1; done
base=$(cat /tmp/address)
wget -qO /tmp/list "$base/api/list"
grep -q '"n":"C2_' /tmp/list
alias_path=$(sed -n 's|.*"p":"\(DCIM/C1_[^"]*\)".*|\1|p' /tmp/list)
test -n "$alias_path"
wget -qO /tmp/thumb "$base/api/thumb?p=$alias_path"
test -s /tmp/thumb
wget -qO /tmp/download "$base/api/file?p=$alias_path"
cmp /tmp/download /a/DCIM/100/P1000001.JPG
kill -TERM "$pid"
wait "$pid"
echo NOVA_LITE_DUAL_CARD_PASS
test "$base" = "http://127.0.0.1:8989"
/tmp/lite -self-test -port 8989
echo NOVA_LITE_RESTART_PASS
rm /tmp/address /tmp/list /tmp/thumb /tmp/download
rm /tmp/lite
test -z "$(ls -A /tmp)"
umount /tmp
echo TMPFS_EXIT_PASS
INIT
chmod +x "$root/init"
(cd "$root";find . -print0|cpio -0 -o --quiet --owner=0:0 --format=newc) >"$work/ramfs"
timeout 60 "$QEMU_ARM" -machine virt -cpu cortex-a53 -m 160 -smp 2 -nographic -no-reboot -nodefaults -serial stdio -nic none -kernel "${KERNEL:-$(echo "$ARM_ROOT"/boot/vmlinuz-*)}" -initrd "$work/ramfs" -append 'cma=0 console=ttyAMA0 panic=1 quiet rdinit=/init' |tee "$work/result"
grep -q NOVA_LITE_SELFTEST_PASS "$work/result"
grep -q NOVA_LITE_RESTART_PASS "$work/result"
grep -q TMPFS_EXIT_PASS "$work/result"
grep -q NOVA_LITE_DUAL_CARD_PASS "$work/result"
