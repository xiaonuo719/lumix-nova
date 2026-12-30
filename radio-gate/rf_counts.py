"""Count only labelled lab observations from radiotap classic pcap streams."""
import argparse
import json
import os
import re
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path
from probe_nl80211 import FREQ

BSSID = bytes.fromhex("002500ff9473")
MAGIC = {bytes.fromhex(h): (order, scale) for h, order, scale in (
    ("d4c3b2a1", "<", 1000), ("a1b2c3d4", ">", 1000),
    ("4d3cb2a1", "<", 1), ("a1b23c4d", ">", 1))}


def packets(stream):
    header = stream.read(24)
    if len(header) != 24 or header[:4] not in MAGIC:
        raise ValueError
    order, scale = MAGIC[header[:4]]
    major, minor, _, _, snap, link = struct.unpack(order+"HHIIII", header[4:])
    if (major, minor, link) != (2, 4, 127):
        raise ValueError
    while True:
        rec = stream.read(16)
        if not rec:
            return
        sec, frac, size, orig = struct.unpack(order+"IIII", rec)
        if size > min(snap, orig, 262144) or frac*scale >= 10**9:
            raise ValueError
        packet = stream.read(size)
        if len(packet) != size:
            raise ValueError
        yield sec*10**9 + frac*scale, packet


def radiotap(b):
    if len(b) < 8 or b[0]:
        return None, b""
    length, present = struct.unpack_from("<HI", b, 2)
    if length > len(b) or not present & 8:
        return None, b""
    pos, word = 8, present
    while word & (1 << 31):
        if pos+4 > length:
            return None, b""
        word, = struct.unpack_from("<I", b, pos)
        pos += 4
    if present & 1:
        pos = (pos+7)//8*8 + 8
    if present & 2:
        if pos >= length or b[pos] & 0x40:
            return None, b""
        pos += 1
    if present & 4:
        pos += 1
    pos += pos % 2
    if pos+4 > length:
        return None, b""
    return FREQ.get(struct.unpack_from("<H", b, pos)[0]), b[length:]


def counts(stream, camera, peer, source):
    result, candidates = Counter(), Counter()
    pending = None
    for stamp, packet in packets(stream):
        ch, frame = radiotap(packet)
        previous, pending = pending, None
        if not ch or len(frame) < 10:
            continue
        dst = frame[4:10]
        if frame[0] == 0xd4 and dst == peer and previous and previous[0] == ch:
            if 0 < stamp - previous[1] <= 2_000_000:
                candidates[ch] += 1
            continue
        if len(frame) < 24 or frame[1] & 0x43:
            continue
        src = frame[10:16]
        if frame[0] == 0xd0 and len(frame) >= 40 and frame[24:30] == bytes.fromhex("7f0017f20810"):
            if source == "camera" and src == peer and frame[30] in (0, 3):
                result[ch, "monitor_rx"] += 1
            elif source == "observer" and src == camera and frame[30] == 0:
                result[ch, "action_tx"] += 1
        if source == "observer" and frame[0] == 0x88 and len(frame) > 26 and frame[16:22] == BSSID:
            if src == camera and dst == peer:
                result[ch, "data_tx"] += 1
            elif src == peer and dst == camera:
                pending = ch, stamp
    return result, candidates


def address(name):
    value = os.environ.get(name, "")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value):
        raise ValueError
    mac = bytes.fromhex(value.replace(":", ""))
    if mac[0] & 1 or not any(mac):
        raise ValueError
    return mac


def main():
    p = argparse.ArgumentParser(description=__doc__)
    inp = p.add_mutually_exclusive_group()
    inp.add_argument("--pcap", type=Path)
    inp.add_argument("--iface")
    p.add_argument("--source", choices=("observer", "camera"), default="observer")
    p.add_argument("--seconds", type=int, default=15)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if not 1 <= a.seconds <= 180:
        p.error("duration must be 1..180")
    if a.dry_run:
        print("dry-run: passive radiotap counts only", file=sys.stderr)
        return
    try:
        cam, peer = address("NOVA_CAMERA"), address("NOVA_PEER")
        if cam == peer:
            raise ValueError
        if a.pcap:
            with a.pcap.open("rb") as f:
                values, ack = counts(f, cam, peer, a.source)
        else:
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", a.iface or ""):
                raise ValueError
            if Path("/sys/class/net", a.iface, "type").read_text().strip() != "803":
                raise ValueError
            # Preconfigured monitor interface only. No mode or channel changes.
            cmd = ["timeout", "-s", "INT", "-k", "3", str(a.seconds), "tcpdump",
                   "-p", "-n", "-U", "-s", "256", "-i", a.iface, "-w", "-",
                   "type mgt subtype action or type data subtype qos-data or type ctl subtype ack"]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
                values, ack = counts(child.stdout, cam, peer, a.source)
                if child.wait() not in (0, 124):
                    raise ValueError
    except (OSError, ValueError, struct.error):
        sys.exit("Check lab identifiers, monitor interface or radiotap pcap input.")
    for ch in FREQ.values():
        for kind in (["monitor_rx"] if a.source == "camera" else ["action_tx", "data_tx"]):
            print(json.dumps(dict(channel=ch, source=a.source, kind=kind, count=values[ch, kind])))
        if ack[ch]:
            print(f"channel {ch}: {ack[ch]} ACK candidates require review", file=sys.stderr)


if __name__ == "__main__":
    main()
