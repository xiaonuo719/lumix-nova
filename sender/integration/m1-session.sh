#!/bin/sh
set -eu
export HOME=/tmp PATH=/lab/bin:$PATH LD_LIBRARY_PATH=/lab/lib
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/tmp/nova-bus
dbus-daemon --config-file=/lab/session.conf --address="$DBUS_SYSTEM_BUS_ADDRESS" --fork
release() {
  if [ -n "${lease:-}" ]; then
    kill -TERM "$lease" 2>/dev/null || :
    wait "$lease" || echo LEASE_EXIT_ERROR >&2
  fi
  if [ -n "${daemon:-}" ]; then
    kill -TERM "$daemon" 2>/dev/null || :
    wait "$daemon" || echo DAEMON_EXIT_ERROR >&2
  fi
  if [ -n "${blue:-}" ]; then
    kill -TERM "$blue" 2>/dev/null || :
    wait "$blue" || :
    if ! hciconfig hci0 | grep -qw DOWN; then hciconfig hci0 down || echo BT_RESTORE_ERROR; fi
    hciconfig hci0 | grep -qw DOWN && echo BT_DOWN_RESTORED
  fi
  if [ -n "${idx:-}" ]; then
    rfkill block "$idx"
    ip link set wlp6s0 down
    test "$(cat "$radio/soft")" = 1
    test ! -e /sys/class/net/awdl0
    echo WLAN_BLOCK_RESTORED
  fi
}
trap release EXIT
trap 'exit 130' INT TERM
case "$1" in
  offline|fail|virtual)
    mkdir -p /tmp/mock/owly-fake
    if [ "$1" = fail ]; then echo '4 test unavailable' >/tmp/mock/owly-fake/up.fail; fi
    owlyd --fake /tmp/mock --bus "$DBUS_SYSTEM_BUS_ADDRESS" >/tmp/log 2>&1 &
    ;;
  live|ble)
    if [ "$1" = ble ]; then
      hciconfig hci0 | grep -qw DOWN
      printf '[General]\nDiscoverableTimeout=60\nAlwaysPairable=false\n[Policy]\nAutoEnable=false\n' >/tmp/main.conf
      bluetoothd -n -f /tmp/main.conf -P input,network,audio,sap,policy >/tmp/blue-log 2>&1 &
      blue=$!
      sleep 2
      kill -0 "$blue" || { tail -5 /tmp/blue-log; exit 4; }
      dbus-send --system --print-reply --dest=org.bluez / org.freedesktop.DBus.ObjectManager.GetManagedObjects \
        | grep -q org.bluez.LEAdvertisingManager1 || { tail -5 /tmp/blue-log; exit 4; }
    fi
    radio=/sys/class/net/wlp6s0/phy80211/rfkill1
    test "$(cat "$radio/type")" = wlan
    test "$(cat "$radio/soft")" = 1
    test "$(cat "$radio/hard")" = 0
    test "$(cat /sys/class/net/wlp6s0/flags)" = 0x1002
    for i in awdl0 owlymon0 owlyibss0 owlyap0 owlygo0; do test ! -e "/sys/class/net/$i"; done
    idx=$(cat "$radio/index")
    rfkill unblock "$idx"
    test "$(cat "$radio/soft")" = 0
    owlyd --bus "$DBUS_SYSTEM_BUS_ADDRESS" >/tmp/log 2>&1 &
    ;;
  *) exit 2;;
esac
daemon=$!
sleep 1
kill -0 "$daemon"
owly radio up --for 70 --json >/tmp/event 2>/tmp/status &
lease=$!
for i in $(seq 1 20); do
  if grep -q '"ready"' /tmp/event; then break; fi
  kill -0 "$lease" 2>/dev/null || break
  sleep 1
done
if ! grep -q '"ready"' /tmp/event; then
  echo LEASE_UNAVAILABLE >&2
  head -3 /tmp/status >&2
  exit 3
fi
if [ "$1" = virtual ]; then
  test "$(ls /sys/class/net | grep -vx bonding_masters)" = lo
  ip link add awdl0 type veth peer name veth0
  ip link set awdl0 up
  ip link set veth0 up
  sleep 2
  mkdir /tmp/in
  owly receive --iface veth0 --name NovaTest --dir /tmp/in >/tmp/listener 2>&1 &
  listener=$!
  sleep 1
  timeout 10 owly browse --no-ble --name Nova --seconds 4 --json >/tmp/events
  kill "$listener" || { cat /tmp/listener; exit 1; }
  grep -q NovaTest /tmp/events || { cat /tmp/listener /tmp/events; ip -6 addr; exit 1; }
  test -z "$(ls -A /tmp/in)"
  echo VIRTUAL_DISCOVERY_OK
fi
if [ "$1" = live ] || [ "$1" = ble ]; then
  test -e /sys/class/net/awdl0
  echo RADIO_READY
  flag=--no-ble
  if [ "$1" = ble ]; then flag=; fi
  timeout 36 owly browse $flag --name Nova --seconds 30 --json >/tmp/events 2>/tmp/browse-status &
  browse=$!
  if [ "$1" = ble ]; then
    sleep 6
    if dbus-send --system --print-reply --dest=org.bluez /org/bluez/hci0 \
      org.freedesktop.DBus.Properties.Get string:org.bluez.LEAdvertisingManager1 string:ActiveInstances | grep -Eq 'byte [1-9]'; then
      echo BLE_REGISTERED
    else
      echo BLE_NOT_CONFIRMED
      grep 'not advertising over Bluetooth' /tmp/browse-status || :
    fi
  fi
  wait "$browse"
  kill -0 "$lease"
  # Report only coarse link state, never peer names or addresses.
  awk '/^peers: / {seen=1; if ($0!="peers: none") found=1}
       END {print "AWDL_PEER_OBSERVED=" (found?"yes":seen?"no":"unknown")}' /tmp/status
  echo "AWDL_RX_PACKETS=$(cat /sys/class/net/awdl0/statistics/rx_packets)"
  awk '/"event" *: *"receiver"/ {n++} END {print "RECEIVER_COUNT=" n+0}' /tmp/events
else
  release
  trap - EXIT
  grep -qx up /tmp/mock/owly-fake/calls
  grep -qx down /tmp/mock/owly-fake/calls
  echo OFFLINE_LEASE_RELEASED
fi
