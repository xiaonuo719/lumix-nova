#!/usr/bin/env python3
"""Read local nl80211 capabilities through iw. No interface changes."""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

FREQ = {2437: 6, 5220: 44, 5745: 149}
MODES = {"managed", "monitor", "AP", "AP/VLAN", "IBSS", "mesh point",
         "P2P-client", "P2P-GO", "P2P-device", "OCB", "NAN"}


def parse_iw(text, freqs):
    radios = []
    modes = False
    for raw in text.splitlines():
        line = raw.strip()
        if re.fullmatch(r"Wiphy phy[0-9]+", line):
            modes = False
            radio = {"modes": [], "channels": []}
            radios.append(radio)
        if not radios:
            continue
        if line == "Supported interface modes:":
            modes = True
        elif modes and line.startswith("* "):
            mode = line[2:].strip()
            if mode in MODES:
                radio["modes"].append(mode)
        elif line:
            modes = False
        m = re.match(r"\* (\d+) MHz \[(\d+)\](.*)", line)
        if m and int(m[1]) in freqs and int(m[2]) == FREQ[int(m[1])]:
            radio["channels"].append({"mhz": int(m[1]), "channel": int(m[2]),
                "restrictions": [s for s in ("disabled", "no ir", "radar detection",
                    "passive scanning", "no ibss", "indoor only") if s in m[3].lower()]})
    if not radios:
        raise ValueError
    return radios


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["list"], default="list")
    p.add_argument("--freqs", default="2437,5220,5745")
    p.add_argument("--iface")
    p.add_argument("--sample", type=Path)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    try:
        freqs = [int(f) for f in a.freqs.split(",")]
        if not set(freqs) <= FREQ.keys():
            raise ValueError
        cmd = ["iw", "phy"]
        if a.iface:
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", a.iface):
                raise ValueError
            if not a.dry_run and not a.sample:
                phy = Path("/sys/class/net", a.iface, "phy80211").resolve(strict=True).name
                if not re.fullmatch(r"phy[0-9]+", phy):
                    raise ValueError
                cmd.extend([phy, "info"])
        if a.dry_run:
            result = {"dry_run": True, "mode": "list", "mhz": freqs}
        else:
            raw = a.sample.read_text() if a.sample else subprocess.run(
                cmd, timeout=10, capture_output=True, text=True, check=True,
                env=dict(os.environ, LC_ALL="C")).stdout
            result = {"source": "sample" if a.sample else "iw", "radios": parse_iw(raw, freqs)}
        print(json.dumps(result))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Cannot verify local phy capabilities. Check iw, input and device.")


if __name__ == "__main__":
    main()
