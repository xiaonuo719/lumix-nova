#!/bin/sh
# One bounded, locally supervised driver trial. No network configuration.
set -eu
umask 077
export LC_ALL=C
dry=1
explicit_dry=0
mode=0
limit=10
fail_at=
log() { printf '%s\n' "$*" >&2; }
die() { log "$1"; exit 2; }
while [ "$#" -gt 0 ]; do
    case "$1" in
        --dry-run) explicit_dry=1 ;;
        --apply) dry=0 ;;
        --rawmode) shift; mode=${1:-} ;;
        --rawmode=*) mode=${1#*=} ;;
        --seconds) shift; limit=${1:-} ;;
        --simulate-failure) shift; fail_at=${1:-} ;;
        *) die "unknown option" ;;
    esac
    shift
done
if [ "$explicit_dry" = 1 ]; then dry=1; fi
case "$mode" in 0) frame=1 ;; 1) frame=0 ;; *) die "rawmode must be 0 or 1";; esac
case "$limit" in ''|*[!0-9]*) die "invalid duration";; esac
[ "$limit" -ge 1 ] && [ "$limit" -le 180 ] || die "duration must be 1..180"
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
bundle=/tmp/nova-kmod.tar.gz
expected=3d9455192de6df9236445132b418656142fad5bfba960a4b15c1363a0bf9608b
load="compat cfg80211 mac80211 ath ath10k_core ath10k_sdio"
stock="cfg80211 mac80211 wlan"
work=
locked=0
removed=
added=
present() { grep -q "^$1 " /proc/modules; }
original() { modinfo -n "$1"; }
change() {
    log "$1 $2 ${3:-}"
    if [ "$dry" = 0 ]; then "$@" >/dev/null 2>&1; fi
}
rollback() {
    status=$?
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    failed=0
    for m in $added; do
        if [ "$dry" = 1 ] || present "$m"; then
            change rmmod "$m" || failed=1
        fi
    done
    # Do not mix the two ABI sets after an incomplete unload.
    if [ "$failed" = 0 ]; then
        for m in $removed; do
            if [ "$dry" = 1 ]; then
                change insmod "stock/$m.ko"
            elif ! present "$m"; then
                change insmod "$work/stock/$m.ko" || { failed=1; break; }
                present "$m" || { failed=1; break; }
            fi
        done
    fi
    if [ "$failed" != 0 ]; then
        log "ROLLBACK INCOMPLETE: stop testing. Temporary recovery files retained."
        exit 3
    fi
    if [ -n "$work" ]; then rm -rf "$work" || exit 3; fi
    if [ "$locked" = 1 ]; then rmdir /tmp/nova-gate1.lock || exit 3; fi
    exit "$status"
}
trap rollback EXIT
trap 'exit 130' INT
trap 'exit 129' HUP
trap 'exit 143' TERM
if [ "$dry" = 1 ]; then
    log "dry-run only: verify tmpfs, board, kernel, idle stock stack, bundle and firmware"
else
    [ -z "$fail_at" ] || die "simulation is dry-run only"
    [ "$(uname -m)" = aarch64 ] && [ "$(uname -r)" = 4.19.124 ] || die "wrong kernel"
    [ "$(tr -d '\000' </proc/device-tree/model)" = 'Socionext pvc04v MC8223X' ] || die "wrong board"
    [ "${NOVA_CONFIRMED_BUILD:-}" = 0274 ] || die "verify build 0274 first"
    [ "$(stat -f -c %T /tmp)" = tmpfs ] || die "/tmp must be tmpfs"
    [ "$(id -u)" = 0 ] || die "privileged local lab session required"
    for cmd in insmod rmmod modinfo tar sha256sum iw python3; do
        command -v "$cmd" >/dev/null || die "missing prerequisite: $cmd"
    done
    [ -f "$here/probe_nl80211.py" ] || die "missing probe"
    [ -d /sys/bus/sdio/devices/mmc0:0001:1 ] || die "SDIO device unavailable"
    grep -qi '^SDIO_ID=0271:0701$' /sys/bus/sdio/devices/mmc0:0001:1/uevent || die "unverified SDIO ID"
    for iface in /sys/class/net/*; do
        [ -e "$iface/phy80211" ] || continue
        flags=$(cat "$iface/flags")
        [ $((flags & 1)) = 0 ] || die "wireless interface active"
    done
    for m in compat ath ath10k_core ath10k_sdio; do
        [ ! -d "/sys/module/$m" ] || die "test modules already present"
    done
    mkdir /tmp/nova-gate1.lock || die "trial lock exists"
    locked=1
    work=$(mktemp -d /tmp/nova-gate1.XXXXXX)
    mkdir "$work/stock"
    cp "$bundle" "$work/archive"
    (cd "$work" && printf '%s  archive\n' "$expected" | sha256sum -c - >/dev/null &&
        tar -xzf archive && sha256sum -c SHA256SUMS >/dev/null) || die "bundle verification failed"
    (cd /lib/firmware/ath10k/QCA9377/hw1.0 && sha256sum -c "$work/firmware.sha256" >/dev/null) || die "verified firmware unavailable"
    for m in $stock; do
        present "$m" || die "stock baseline incomplete"
        path=$(original "$m")
        case "$path" in /lib/modules/4.19.124/*.ko) ;; *) die "stock file unavailable";; esac
        cp "$path" "$work/stock/$m.ko"
        [ "$(modinfo -F name "$work/stock/$m.ko")" = "$m" ] || die "stock module mismatch"
    done
    [ "${NOVA_STOCK_DEFAULTS_VERIFIED:-}" = yes ] || die "verify stock defaults and stop radio clients first"
    python3 -B "$here/probe_nl80211.py" --mode list >&2
fi
for m in wlan mac80211 cfg80211; do
    removed="$m $removed"
    change rmmod "$m" || die "stock stack busy"
done
for m in $load; do
    [ "$fail_at" != "$m" ] || die "simulated failure"
    if [ "$dry" = 0 ] && present "$m"; then die "unexpected concurrent module load"; fi
    added="$m $added"
    set -- insmod "${work:-trial}/$m.ko"
    if [ "$m" = ath10k_core ]; then set -- "$@" "frame_mode=$frame"; fi
    change "$@" || die "module load failed"
done
if [ "$dry" = 0 ]; then
    sleep "$limit"
    [ "$(cat /sys/module/ath10k_core/parameters/frame_mode)" = "$frame" ] || die "wrong frame mode"
    [ "$(basename "$(readlink /sys/bus/sdio/devices/mmc0:0001:1/driver/module)")" = ath10k_sdio ] || die "driver unbound"
    python3 -B "$here/probe_nl80211.py" --mode list --iface wlan0 >&2
else
    log "probe wlan0; no radio measurements"
fi
# Template only. Do not infer monitor RX from successful module insertion.
for ch in 6 44 149; do
    printf '{"channel":%s,"source":"camera","kind":"monitor_rx","count":0}\n' "$ch"
done
