#!/usr/bin/env python3
"""Host-side bounded READ-ONLY Wi-Fi watch loop for DC-S5M2X.

Repeatedly runs `hj.py status --json` inside the unprivileged container (which only
sends `version` / `dq` read commands), until `wlan` / `sdhci_milbeaut` is loaded or new
wireless dmesg lines appear, then writes a sanitized snapshot. Never writes to the camera.
"""
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "wifi-recon-snapshot.json")
DEV = "/dev/ttyACM0"
TOTAL_S = int(os.environ.get("WATCH_TOTAL_S", "180"))
POLL_S = 3
SETTLE_S = 3

DOCKER = [
    "docker", "run", "--rm", "--log-driver=none", "--network=none", "--read-only", "--cap-drop=ALL",
    "--user", "1000:20", "--device=/dev/ttyACM0",
    "-v", f"{HERE}:/work:ro", "--entrypoint", "python3",
    "jxxghp/moviepilot-v2:latest", "/work/hj.py", "status", "--json", "/work/kallsyms.txt",
]

MAC_RE = re.compile(r"\b([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
SECRET_RE = re.compile(r"(?i)\b(psk|passphrase|password|pass|key|serial|sn)\s*[=:]\s*\S+")
WIFI_HINT_RE = re.compile(
    r"(?i)\b(wlan\w*|qca\w*|mmc\d*|sdio|WLAN\.TF|firmware|cfg80211|mac80211|hostapd|wpa_supplicant|wlan0)\b"
)


def sanitize(s):
    s = MAC_RE.sub("xx:xx:xx:xx:xx:xx", s)
    s = SECRET_RE.sub(lambda m: f"{m.group(1)}=<redacted>", s)
    return s


def sanitize_obj(o):
    if isinstance(o, str):
        return sanitize(o)
    if isinstance(o, list):
        return [sanitize_obj(x) for x in o]
    if isinstance(o, dict):
        return {k: sanitize_obj(v) for k, v in o.items()}
    return o


def snap_once():
    if not os.path.exists(DEV):
        return None, "device-absent"
    try:
        p = subprocess.run(DOCKER, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    if p.returncode != 0:
        return None, f"rc={p.returncode}: {p.stderr.strip()[-300:]}"
    try:
        return json.loads(p.stdout), "ok"
    except json.JSONDecodeError as e:
        return None, f"json-error: {e}"


def wifi_signals(snap):
    mods = {m["name"] for m in snap["modules"]}
    lines = [l for l in snap["dmesg_wireless"] + snap.get("dmesg_tail", []) if WIFI_HINT_RE.search(l)]
    return ("wlan" in mods or "sdhci_milbeaut" in mods), lines


def main():
    t0 = time.time()
    log = []
    baseline_lines = None
    first = last = None
    triggered_at = None
    while time.time() - t0 < TOTAL_S:
        snap, why = snap_once()
        el = round(time.time() - t0, 1)
        if snap is None:
            log.append({"t": el, "status": why})
            print(f"[{el:6.1f}s] {why}", flush=True)
            time.sleep(POLL_S)
            continue
        last = snap
        if first is None:
            first = snap
        loaded, lines = wifi_signals(snap)
        cur = set(lines)
        if baseline_lines is None:
            baseline_lines = cur
        new_lines = sorted(cur - baseline_lines)
        mods = [m["name"] for m in snap["modules"]]
        log.append({"t": el, "status": "ok", "wlan_or_sdhci_loaded": loaded,
                    "n_modules": len(mods), "new_wifi_dmesg": len(new_lines),
                    "dmesg_total": snap["dmesg_total"]})
        print(f"[{el:6.1f}s] ok mods={len(mods)} wlan/sdhci={loaded} new_wifi_dmesg={len(new_lines)} "
              f"dmesg_total={snap['dmesg_total']}", flush=True)
        if loaded or new_lines:
            if triggered_at is None:
                triggered_at = el
                time.sleep(SETTLE_S)
                continue  # take one more settled snapshot
            break
        time.sleep(POLL_S)

    result = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "readonly": True,
        "note": "Sanitized: MACs and key/password/serial-like tokens redacted. Camera accessed via HJ Shell dq reads only.",
        "watch_seconds": round(time.time() - t0, 1),
        "triggered_at_s": triggered_at,
        "poll_log": log,
    }
    if last is not None:
        loaded, lines = wifi_signals(last)
        base_mods = {m["name"] for m in first["modules"]}
        last_mods = {m["name"] for m in last["modules"]}
        base_procs = {p["comm"] for p in first["procs"]}
        last_procs = {p["comm"] for p in last["procs"]}
        result.update({
            "camera_version": last["camera_version"],
            "kernel_banner": last["kernel_banner"],
            "rtos_hooks": last["rtos_hooks"],
            "wireless_summary": last["wireless_summary"],
            "wlan_or_sdhci_loaded": loaded,
            "modules_added": sorted(last_mods - base_mods),
            "modules_removed": sorted(base_mods - last_mods),
            "procs_added": sorted(last_procs - base_procs),
            "procs_removed": sorted(base_procs - last_procs),
            "modules": [{k: m[k] for k in ("name", "state_name", "core_base", "core_size", "text_size")} for m in last["modules"]],
            "procs": [{k: p[k] for k in ("pid", "comm")} for p in last["procs"]],
            "dmesg_total": last["dmesg_total"],
            "dmesg_wifi_hits": lines,
            "dmesg_wireless": last["dmesg_wireless"],
            "dmesg_tail": last.get("dmesg_tail", []),
        })
    result = sanitize_obj(result)
    with open(OUT, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"wrote {OUT}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
