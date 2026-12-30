#!/bin/bash
# Only run with unshare -rn, using a synthetic JPEG inside a veth pair.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(readlink /proc/self/ns/net) != $(readlink /proc/1/ns/net) ]] || exit 2
[[ $(ip -br link | cut -d" " -f1) == lo ]] || exit 2
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent
ip link add awdl0 type veth peer name veth0
ip link set awdl0 up
ip link set veth0 up
tmp=$(mktemp -d)
trap 'if [[ -n ${pid:-} ]]; then kill "$pid" 2>/dev/null || true; fi; rm -rf "$tmp"' EXIT
mkdir "$tmp/in"
ffmpeg -v error -f lavfi -i color=c=red:s=1080x1080 -frames:v 1 "$tmp/red.jpg"
sleep 2
owly receive --iface veth0 --name NovaTest --dir "$tmp/in" --accept >"$tmp/log" 2>&1 &
pid=$!
sleep 1
for mode in -quick=false -quick=true; do
  printf '1\nYES\n' | ../dist/nova-send-amd64 "$mode" -seconds 5 -timeout 15s "$tmp/red.jpg" | tee "$tmp/out"
  grep -q '接受后至发送命令结束用时' "$tmp/out"
  cmp "$tmp/red.jpg" "$tmp/in/red.jpg"
  rm "$tmp/in/red.jpg"
done
echo NOVA_QUICK_PASS
