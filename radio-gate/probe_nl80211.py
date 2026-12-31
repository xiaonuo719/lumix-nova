#!/usr/bin/env python3
"""Gate 0b nl80211 probe for the S5M2X / QCA9377 research.

--mode list   : read-only capability enumeration through iw (no interface changes).
--mode action : build an Apple 00:17:f2 AWDL PSF Action frame (fc=0x00d0) and
                transmit it with NL80211_CMD_FRAME.
--mode data   : build an unassociated 0x0088 QoS Data frame and transmit it
                with NL80211_CMD_FRAME.

Transmission only happens with an explicit --tx-confirm and never with
--dry-run. Output contains only counters and error codes (no MAC addresses).
Channel allowlist is fixed to 2437, 5220 and 5745 MHz.

Frame layout and the nl80211 transmit flow follow
Th0rgal/qualcomm-airdrop scripts/gate0/nl80211_safe_probe.py
(MIT License, Copyright (c) 2026 Thomas Marchand), adapted here with a
stricter channel allowlist, a mandatory --tx-confirm gate and redacted output.
"""
import argparse
import errno
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

FREQ = {2437: 6, 5220: 44, 5745: 149}
MODES = {"managed", "monitor", "AP", "AP/VLAN", "IBSS", "mesh point",
         "P2P-client", "P2P-GO", "P2P-device", "OCB", "NAN"}

AWDL_BSSID = bytes([0x00, 0x25, 0x00, 0xFF, 0x94, 0x73])
BCAST_MAC = bytes([0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])
ZERO_MAC = bytes(6)

NETLINK_GENERIC = 16
NLM_F_REQUEST = 0x01
NLM_F_ACK = 0x04
NLM_F_DUMP = 0x300
NLMSG_ERROR = 2
NLMSG_DONE = 3
GENL_ID_CTRL = 0x10
CTRL_CMD_GETFAMILY = 3
CTRL_ATTR_FAMILY_ID = 1
CTRL_ATTR_FAMILY_NAME = 2
NL80211_CMD_FRAME = 59
NL80211_ATTR_IFINDEX = 3
NL80211_ATTR_WIPHY_FREQ = 38
NL80211_ATTR_FRAME = 51
NL80211_ATTR_DURATION = 87
NL80211_ATTR_OFFCHANNEL_TX_OK = 108
NL80211_ATTR_DONT_WAIT_FOR_ACK = 142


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


# ---------- Apple AWDL frame construction (see module docstring) ----------

def build_action_psf(src_mac, seq_num=1, ts=None):
    """Apple 00:17:f2 Periodic Sync Frame (Action, fc=0x00d0)."""
    if len(src_mac) != 6:
        raise ValueError("bad source MAC length")
    seq_ctrl = (seq_num & 0x0FFF) << 4
    hdr = struct.pack("<HH6s6s6sH", 0x00D0, 0, BCAST_MAC, src_mac, AWDL_BSSID, seq_ctrl)
    if ts is None:
        ts = int(time.monotonic() * 1e6) & 0xFFFFFFFF

    def tlv(t, body):
        return bytes([t]) + struct.pack("<H", len(body)) + body

    chflags = {6: 0x2B, 44: 0x1D, 149: 0x1D, 0: 0x00}
    slots = [44, 44, 149, 0, 0, 0, 0, 44, 6, 44, 149, 44, 0, 0, 0, 44]
    chanseq = bytes([15, 1, 0, 3]) + struct.pack("<H", 0xFFFF) + b"".join(
        bytes([chflags[c], c]) for c in slots)
    sync_params = (
        struct.pack("<BHBBHHH", 6, 0, 6, 0, 16, 110, 0x1000)
        + struct.pack("<HHH", 16, 16, 0)
        + bytes([3, 3, 3, 3])
        + src_mac
        + bytes([4, 0])
        + struct.pack("<HH", 0, 0)
        + chanseq
        + b"\x00\x00"
    )
    election_v1 = struct.pack("<BHBB", 0, 0, 0, 0) + src_mac + struct.pack("<II", 510, 510) + b"\x00\x00"
    service = bytes.fromhex("0000008800b02008000120020441")
    election_v2 = src_mac + src_mac + struct.pack("<IIIIIII", 10, 0, 510, 510, 0, 0, 10)
    dp_head = bytes.fromhex("239f43410007000000000000000000")
    dp_tail = bytes.fromhex("0400000000007d190000320e00000000000048720000f6240000")
    datapath = dp_head + src_mac + dp_tail
    htcap = bytes.fromhex("00006f881bffff00000000000000009600010000")
    vhtcap = bytes.fromhex("bf0c76f0b113faff0000faff0020")
    version = bytes([0x10, 0x08])
    tlv33 = bytes.fromhex("0100000005860100000000000000")
    awdl_body = (
        struct.pack("<BBBBII", 8, 0x10, 0, 0, ts, ts)
        + tlv(4, sync_params)
        + tlv(18, chanseq + b"\x00\x00\x00")
        + tlv(5, election_v1)
        + tlv(6, service)
        + tlv(24, election_v2)
        + tlv(12, datapath)
        + tlv(7, htcap)
        + tlv(17, vhtcap)
        + tlv(21, version)
        + tlv(33, tlv33)
    )
    return hdr + bytes([127, 0x00, 0x17, 0xF2]) + awdl_body


def build_qos_data(src_mac, dst_mac, seq_num=2):
    """Unassociated 0x0088 QoS Data frame carrying an AWDL LLC/SNAP payload."""
    if len(src_mac) != 6 or len(dst_mac) != 6:
        raise ValueError("bad MAC length")
    seq_ctrl = (seq_num & 0x0FFF) << 4
    hdr = struct.pack("<HH6s6s6sHH", 0x0088, 0, dst_mac, src_mac, AWDL_BSSID, seq_ctrl, 0)
    llc_snap = bytes([0xAA, 0xAA, 0x03, 0x00, 0x17, 0xF2, 0x08, 0x00])
    awdl_data = struct.pack("<BBHHBB", 0x03, 0x04, seq_num, 0x0000, 0x86, 0xDD)
    payload = b"RAZR60-GATE0-DATA"
    src_ip = bytes([0xFE, 0x80] + [0] * 13 + [1])
    dst_ip = bytes([0xFF, 0x02] + [0] * 13 + [1])
    ipv6 = struct.pack("!IHBB16s16s", 0x60000000, len(payload), 59, 64, src_ip, dst_ip)
    return hdr + llc_snap + awdl_data + ipv6 + payload


# ---------- Minimal generic netlink nl80211 client ----------

def _nla(attr_type, payload):
    length = 4 + len(payload)
    pad = (4 - length % 4) % 4
    return struct.pack("<HH", length, attr_type) + payload + b"\x00" * pad


def _nla_u32(attr_type, val):
    return _nla(attr_type, struct.pack("<I", val))


def _nla_str(attr_type, s):
    return _nla(attr_type, s.encode("ascii") + b"\x00")


def _nla_flag(attr_type):
    return _nla(attr_type, b"")


def _parse_attrs(data):
    attrs = {}
    off = 0
    while off + 4 <= len(data):
        length, attr_type = struct.unpack_from("<HH", data, off)
        if length < 4 or off + length > len(data):
            break
        attrs[attr_type & 0x3FFF] = data[off + 4:off + length]
        off += (length + 3) & ~3
    return attrs


class Nl80211:
    def __init__(self):
        self.sock = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
        self.sock.bind((0, 0))
        self.sock.settimeout(3.0)
        self.seq = 1
        self.family_id = self._resolve_family("nl80211")

    def _request(self, family, cmd, attrs=b"", dump=False):
        seq = self.seq
        self.seq += 1
        payload = struct.pack("BBH", cmd, 1, 0) + attrs
        flags = NLM_F_REQUEST | (NLM_F_DUMP if dump else NLM_F_ACK)
        self.sock.send(struct.pack("<IHHII", 16 + len(payload), family, flags, seq, 0) + payload)
        replies = []
        while True:
            buf = self.sock.recv(65536)
            off = 0
            while off + 16 <= len(buf):
                mlen, mtype, _mflags, _mseq, _mpid = struct.unpack_from("<IHHII", buf, off)
                body = buf[off + 16:off + mlen]
                off += (mlen + 3) & ~3
                if mtype == NLMSG_ERROR:
                    err = struct.unpack_from("i", body, 0)[0]
                    return (-err if err < 0 else 0), replies
                if mtype == NLMSG_DONE:
                    return 0, replies
                if len(body) >= 4:
                    rcmd, _ver = struct.unpack_from("BB", body, 0)
                    replies.append((rcmd, _parse_attrs(body[4:])))

    def _resolve_family(self, name):
        err, replies = self._request(GENL_ID_CTRL, CTRL_CMD_GETFAMILY,
                                     _nla_str(CTRL_ATTR_FAMILY_NAME, name))
        if err != 0 or not replies:
            raise RuntimeError("failed to resolve nl80211 family: %s" % errno.errorcode.get(err, err))
        return struct.unpack("H", replies[0][1][CTRL_ATTR_FAMILY_ID])[0]

    def send_frame(self, ifindex, freq, frame, wait_ms=0, offchan=True, no_ack=True):
        attrs = _nla_u32(NL80211_ATTR_IFINDEX, ifindex)
        attrs += _nla_u32(NL80211_ATTR_WIPHY_FREQ, freq)
        attrs += _nla(NL80211_ATTR_FRAME, frame)
        if wait_ms > 0:
            attrs += _nla_u32(NL80211_ATTR_DURATION, wait_ms)
        if offchan:
            attrs += _nla_flag(NL80211_ATTR_OFFCHANNEL_TX_OK)
        if no_ack:
            attrs += _nla_flag(NL80211_ATTR_DONT_WAIT_FOR_ACK)
        return self._request(self.family_id, NL80211_CMD_FRAME, attrs)[0]


# ---------- CLI ----------

def read_mac(iface):
    raw = Path("/sys/class/net", iface, "address").read_text().strip()
    parts = raw.split(":")
    if len(parts) != 6 or not all(re.fullmatch(r"[0-9a-fA-F]{2}", p) for p in parts):
        raise ValueError("bad interface address")
    return bytes(int(p, 16) for p in parts)


def parse_mac(text):
    parts = text.split(":")
    if len(parts) != 6 or not all(re.fullmatch(r"[0-9a-fA-F]{2}", p) for p in parts):
        raise ValueError("bad MAC argument")
    return bytes(int(p, 16) for p in parts)


def run_list(a, freqs):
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
        return {"dry_run": True, "mode": "list", "mhz": freqs}
    raw = a.sample.read_text() if a.sample else subprocess.run(
        cmd, timeout=10, capture_output=True, text=True, check=True,
        env=dict(os.environ, LC_ALL="C")).stdout
    return {"source": "sample" if a.sample else "iw", "radios": parse_iw(raw, freqs)}


def run_tx(a, freqs, dst):
    if not a.tx_confirm:
        raise ValueError("refusing to transmit without --tx-confirm")
    if not 1 <= a.count <= 100:
        raise ValueError
    if a.dry_run:
        # Plan only: never touches hardware, prints lengths instead of MACs.
        lengths = sorted({len(build_action_psf(ZERO_MAC, seq_num=1, ts=0))
                          if a.mode == "action" else
                          len(build_qos_data(ZERO_MAC, dst, seq_num=2))})
        return {"dry_run": True, "mode": a.mode, "mhz": freqs, "count": a.count,
                "frame_lengths": lengths, "tx_confirmed": True}
    if not a.iface or not re.fullmatch(r"[a-zA-Z0-9_-]{1,15}", a.iface):
        raise ValueError
    src = read_mac(a.iface)
    ifindex = socket.if_nametoindex(a.iface)
    nl = Nl80211()
    results = []
    for freq in freqs:
        ok = 0
        last_err = 0
        for n in range(a.count):
            seq = (100 if a.mode == "action" else 200) + n
            if a.mode == "action":
                frame = build_action_psf(src, seq_num=seq)
            else:
                frame = build_qos_data(src, dst, seq_num=seq)
            err = nl.send_frame(ifindex, freq, frame)
            last_err = err
            if err == 0:
                ok += 1
            time.sleep(0.04)
        results.append({"mhz": freq, "sent": ok, "failed": a.count - ok,
                        "last_error": None if last_err == 0 else
                        errno.errorcode.get(last_err, str(last_err))})
    return {"mode": a.mode, "mhz": freqs, "count": a.count, "results": results}


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["list", "action", "data"], default="list")
    p.add_argument("--freqs", default="2437,5220,5745")
    p.add_argument("--iface")
    p.add_argument("--sample", type=Path)
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--dst", default="ff:ff:ff:ff:ff:ff")
    p.add_argument("--tx-confirm", action="store_true",
                   help="required before any frame is transmitted")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    try:
        freqs = [int(f) for f in a.freqs.split(",") if f.strip()]
        if not freqs or not set(freqs) <= FREQ.keys():
            raise ValueError
        if a.mode == "list":
            result = run_list(a, freqs)
        else:
            result = run_tx(a, freqs, parse_mac(a.dst))
        print(json.dumps(result))
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as e:
        sys.exit("Cannot verify local phy capabilities. Check iw, input and device. (%s)" % e)


if __name__ == "__main__":
    main()
