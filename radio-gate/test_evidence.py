import io
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from probe_nl80211 import (parse_iw, FREQ, build_action_psf, build_qos_data,
                           AWDL_BSSID, BCAST_MAC)
from rf_counts import counts, BSSID
from evidence import summarize


class EvidenceTests(unittest.TestCase):
    def test_requires_both_sources_on_same_channel(self):
        rows = [dict(channel=6, source="observer", kind=k, count=1)
                for k in ("action_tx", "data_tx", "hw_ack")]
        rows.append(dict(channel=44, source="camera", kind="monitor_rx", count=1))
        self.assertEqual(summarize(rows)["status"], "incomplete")
        rows[-1]["channel"] = 6
        self.assertEqual(summarize(rows)["channels_for_review"], [6])
        rows[0]["source"] = "camera"
        with self.assertRaises(ValueError):
            summarize(rows)

    def test_no_inference_from_empty_or_unknown_fields(self):
        self.assertEqual(summarize([])["status"], "incomplete")
        with self.assertRaises(ValueError):
            summarize([{"address": "redacted"}])


HERE = Path(__file__).parent.resolve()
CAM = bytes.fromhex("020000000001")
PEER = bytes.fromhex("020000000002")


def run(*args, **kwargs):
    return subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                          timeout=10, **kwargs)


def sample(records):
    # Only synthetic headers for the receive-side classifier, no application payload.
    result = bytearray(struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 512, 127))
    for us, freq, b in records:
        hdr = struct.pack("<BBHIHH", 0, 0, 12, 8, freq, 0)
        size = len(hdr) + len(b)
        result.extend(struct.pack("<IIII", 1, us, size, size) + hdr + b)
    return result


class GateTools(unittest.TestCase):
    def test_list(self):
        text = """Wiphy phy0
            Supported interface modes:
                * managed
                * monitor
                * AP
            Frequencies:
                * 2437 MHz [6] (20.0 dBm)
                * 5220 MHz [44] (no IR, radar detection)
                * 5745 MHz [149] (disabled)
                * 2412 MHz [1] (20.0 dBm)
            Wiphy phy1
            Supported interface modes:
                * IBSS
        """
        a, b = parse_iw(text, FREQ)
        self.assertEqual(a["modes"], ["managed", "monitor", "AP"])
        self.assertEqual(b["modes"], ["IBSS"])
        self.assertEqual([c["restrictions"] for c in a["channels"]],
                         [[], ["no ir", "radar detection"], ["disabled"]])
        with self.assertRaises(ValueError):
            parse_iw("", FREQ)

    def test_dry_run(self):
        for tool in ("probe_nl80211.py", "rf_oracle_capture.sh", "run_gate1.sh"):
            proc = run("./"+tool, "--dry-run")
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(run("./probe_nl80211.py", "--mode", "action", "--dry-run").returncode, 0)

    def test_awdl_frames(self):
        action = build_action_psf(CAM, seq_num=0x123, ts=0x11223344)
        self.assertEqual(action[:2], b"\xd0\x00")
        self.assertEqual(action[4:10], BCAST_MAC)
        self.assertEqual(action[10:16], CAM)
        self.assertEqual(action[16:22], AWDL_BSSID)
        self.assertEqual(action[22:24], struct.pack("<H", (0x0123 & 0xFFF) << 4))
        self.assertEqual(action[24:28], bytes.fromhex("7f0017f2"))
        self.assertEqual(action[32:36], struct.pack("<I", 0x11223344))
        self.assertEqual(action, build_action_psf(CAM, seq_num=0x123, ts=0x11223344))
        data = build_qos_data(CAM, PEER, seq_num=5)
        self.assertEqual(data[:2], b"\x88\x00")
        self.assertEqual(data[4:10], PEER)
        self.assertEqual(data[10:16], CAM)
        self.assertEqual(data[16:22], AWDL_BSSID)
        self.assertEqual(data[24:26], b"\x00\x00")
        self.assertEqual(data[26:34], bytes.fromhex("aaaa030017f20800"))
        self.assertGreater(len(data), 64)

    def test_tx_confirmation_gate(self):
        refused = run("./probe_nl80211.py", "--mode", "action", "--dry-run", "--tx-confirm", "--freqs", "2412")
        self.assertNotEqual(refused.returncode, 0)
        bad_count = run("./probe_nl80211.py", "--mode", "data", "--dry-run", "--tx-confirm", "--count", "0")
        self.assertNotEqual(bad_count.returncode, 0)
        bad_mac = run("./probe_nl80211.py", "--mode", "data", "--dry-run", "--tx-confirm", "--dst", "zz")
        self.assertNotEqual(bad_mac.returncode, 0)
        for mode in ("action", "data"):
            ok = run("./probe_nl80211.py", "--mode", mode, "--dry-run", "--tx-confirm")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            plan = json.loads(ok.stdout)
            self.assertTrue(plan["dry_run"])
            self.assertEqual(plan["mode"], mode)
            self.assertTrue(plan["frame_lengths"])
            self.assertNotIn(CAM.hex(":"), ok.stdout)

    def test_rollback(self):
        for raw in (0, 1):
            proc = run("sh", "run_gate1.sh", "--dry-run", "--rawmode", str(raw))
            self.assertEqual(proc.returncode, 0)
            self.assertIn("frame_mode="+str(1-raw), proc.stderr)
            self.assertEqual(summarize(map(json.loads, proc.stdout.splitlines()))["status"], "incomplete")
            ops = [line.split()[1] for line in proc.stderr.splitlines()
                   if line.startswith(("rmmod ", "insmod "))]
            self.assertEqual(ops[-9:], ["ath10k_sdio", "ath10k_core", "ath", "mac80211",
                             "cfg80211", "compat", "stock/cfg80211.ko",
                             "stock/mac80211.ko", "stock/wlan.ko"])
        failed = run("sh", "run_gate1.sh", "--dry-run", "--simulate-failure", "ath")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("rmmod ath", failed.stderr)
        self.assertIn("insmod stock/wlan.ko", failed.stderr)
        self.assertFalse(failed.stdout)

    def test_pcap(self):
        action = bytes.fromhex("d0000000")+PEER+CAM+bytes(8)+bytes.fromhex("7f0017f2081000")+bytes(9)
        data = bytes.fromhex("88000000")+PEER+CAM+BSSID+bytes(5)
        reverse = data[:4]+CAM+PEER+data[16:]
        ack = bytes.fromhex("d4000000")+PEER
        stream = sample([(0, 2437, action), (100, 2412, action), (200, 5220, data),
                         (250, 5220, data[:16]+bytes(11)), (300, 5745, reverse),
                         (400, 5745, ack), (500, 5745, ack), (600, 5745, b"")])
        values, candidates = counts(io.BytesIO(stream), CAM, PEER, "observer")
        self.assertEqual(values, {(6, "action_tx"): 1, (44, "data_tx"): 1})
        self.assertEqual(candidates, {149: 1})
        rx, _ = counts(io.BytesIO(stream), PEER, CAM, "camera")
        self.assertEqual(rx, {(6, "monitor_rx"): 1})
        with self.assertRaises(ValueError):
            counts(io.BytesIO(stream[:-1]), CAM, PEER, "observer")
        with tempfile.NamedTemporaryFile() as f:
            f.write(stream)
            f.flush()
            env = dict(os.environ, NOVA_CAMERA=CAM.hex(":"), NOVA_PEER=PEER.hex(":"))
            got = run("sh", "rf_oracle_capture.sh", "--pcap", f.name, env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            for addr in (CAM, PEER):
                self.assertNotIn(addr.hex(":"), got.stdout+got.stderr)
            result = summarize(map(json.loads, got.stdout.splitlines()))
            self.assertEqual(result["counts"][149]["hw_ack"], 0)
            self.assertEqual(result["counts"][44]["data_tx"], 1)
