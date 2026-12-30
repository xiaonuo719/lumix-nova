#!/bin/bash
# NAS-only Owly discovery. Default is a fake radio in an offline container.
set -euo pipefail
cd "$(dirname "$0")"
base=${NOVA_BUILD:-$HOME/.cache/nova-build}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
extra=()
opts=(--network none)
case ${1:-offline} in
  offline|fail) ;;
  virtual) opts+=(--cap-add NET_ADMIN --cap-add NET_RAW) ;;
  live|ble)
    test "$(cat /sys/class/net/wlp6s0/device/device)" = 0x7920
    test "$(cat /sys/class/net/wlp6s0/operstate)" = down
    test -z "$(ip route show table all dev wlp6s0)"
    test -z "$(ip -6 route show table all dev wlp6s0)"
    test ! -e /sys/class/net/wlp6s0/master
    test ! -e /sys/class/net/awdl0
    if [[ $1 == ble ]]; then
      test "$(ls /sys/class/bluetooth)" = hci0
      ! pgrep -x bluetoothd >/dev/null || exit 2
      bt="$base/radio-check"
      "$bt/bin/hciconfig" hci0 | grep -qw DOWN
      extra=("$bt/usr/libexec/bluetooth/bluetoothd" "$bt/bin/hciconfig" /usr/bin/dbus-send)
    fi
    opts=(--network host --cap-add NET_ADMIN --cap-add NET_RAW --device /dev/net/tun --device /dev/rfkill)
    ;;
  *) exit 2;;
esac
if [[ ${1:-offline} == ble ]]; then opts+=(--cap-add NET_BIND_SERVICE --tmpfs /var/lib/bluetooth); fi
mkdir "$tmp"/{bin,lib,conf}
for exe in "${extra[@]}" "$base"/owly/target/debug/{owly,owlyd} "$base"/radio-check/usr/sbin/rfkill /usr/bin/{ip,dbus-daemon}; do
  cp "$exe" "$tmp/bin/"
  ldd "$exe" | awk '$2=="=>" && $3~/^\// {print $3}' | xargs -r cp -Lt "$tmp/lib/"
done
cp /usr/share/dbus-1/session.conf "$tmp/"
cp m1-session.sh "$tmp/"
printf '%s\n' 'station = "wlp6s0"' 'channels = [6]' 'allow_untested = true' 'reconnect_after = false' > "$tmp/conf/radio.toml"
chmod 755 "$tmp"; chmod -R a+rX "$tmp"/{lib,bin,conf} "$tmp"/*.sh "$tmp"/*.conf
docker run --name nova-m1-probe --rm --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  "${opts[@]}" --tmpfs /tmp --tmpfs /run -v "$tmp:/lab:ro" -v "$tmp/conf:/etc/owly:ro" \
  -v /lib64/ld-linux-x86-64.so.2:/lib64/ld-linux-x86-64.so.2:ro \
  alpine:3.20 sh /lab/m1-session.sh "${1:-offline}"
