import csv
import unittest
from pathlib import Path
from airdrop_flow import replay


class FlowTests(unittest.TestCase):
    def test_no_false_success(self):
        for seq in [
            "DONE",
            "SELECT,FOUND,SEND,DONE",
            "SELECT,FOUND,SEND,REJECT,DONE",
            "SELECT,CANCEL,FOUND",
            "SELECT,FOUND,SEND,ACCEPT,FAIL,DONE",
        ]:
            with self.subTest(seq=seq), self.assertRaises(ValueError):
                replay(seq.split(","))

    def test_vectors(self):
        expected = {
            "成功": "COMPLETE",
            "拒绝": "DECLINED",
            "发现超时": "TIMED_OUT",
            "等待超时": "TIMED_OUT",
            "发送中取消": "CANCELLED",
            "发送中失败": "FAILED",
        }
        with (
            Path(__file__)
            .with_name("airdrop-cases.tsv")
            .open(encoding="utf-8-sig") as f
        ):
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["name"]: r["expected"] for r in rows}, expected)
        for row in rows:
            with self.subTest(name=row["name"]):
                events = row["events"].split(",")
                self.assertEqual(replay(events), row["expected"])
                before = {
                    "发现超时": "BROWSING",
                    "等待超时": "WAITING",
                    "发送中取消": "SENDING",
                    "发送中失败": "SENDING",
                }
                if row["name"] in before:
                    self.assertEqual(replay(events[:-1]), before[row["name"]])
