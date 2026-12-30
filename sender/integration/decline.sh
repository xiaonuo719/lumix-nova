#!/bin/bash
# Run inside an isolated user + network namespace only.
set -euo pipefail
if [[ $(readlink /proc/self/ns/net) == $(readlink /proc/1/ns/net) || $(ls /sys/class/net 2>/dev/null) == "" ]]; then
  echo "Use unshare -rn bash integration/decline.sh" >&2
  exit 2
fi
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent
ip link add awdl0 type veth
ip link set awdl0 up
ip link set veth0 up
sleep 2
tmp=$(mktemp -d)
trap 'if [[ -n ${pid:-} ]]; then kill "$pid" 2>/dev/null || true; fi; rm -rf "$tmp"' EXIT
mkdir "$tmp/in"
ffmpeg -v error -f lavfi -i testsrc2=s=800x600:d=0.1 -frames:v 1 "$tmp/photo.jpg"
owly receive --iface veth0 --name NovaTest --dir "$tmp/in" <<< n > "$tmp/listener" 2>&1 &
pid=$!
sleep 1
if printf '1\nYES\n' | ../dist/nova-send-amd64 -seconds 2 -timeout 15s "$tmp/photo.jpg" > "$tmp/result" 2>&1; then exit 1; fi
cat "$tmp/result"
grep -q '未收到接收确认' "$tmp/result"
test -z "$(ls -A "$tmp/in")"
echo NOVA_DECLINE_PASS
