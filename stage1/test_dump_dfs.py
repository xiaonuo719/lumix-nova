#!/usr/bin/env python3
"""Offline tests for the read-only dfs ELF dumper (synthetic page tables)."""
import os
import struct
import tempfile
import unittest
from unittest import mock

import dump_dfs
import hj
from test_hj import FakeHJShell, map_4k_page


def build_elf():
    code = b"\xAA" * 16 + b"\x00" * 128 + b"\xBB" * 16
    code = code.ljust(0x200, b"\xCC")
    data = b"\x11" * 0x100
    hdr = bytearray(0x1000)
    hdr[0:4] = b"\x7fELF"
    hdr[4] = 2
    hdr[5] = 1
    struct.pack_into("<Q", hdr, 0x20, 0x40)   # e_phoff
    struct.pack_into("<H", hdr, 0x36, 56)      # e_phentsize
    struct.pack_into("<H", hdr, 0x38, 2)       # e_phnum
    # PT_LOAD #1: code, R|X
    struct.pack_into("<I", hdr, 0x40, 1)
    struct.pack_into("<IQQQQQQ", hdr, 0x44, 5, 0x1000, 0x401000, 0x401000, 0x200, 0x200, 0x1000)
    # PT_LOAD #2: data, R|W
    struct.pack_into("<I", hdr, 0x40 + 56, 1)
    struct.pack_into(
        "<IQQQQQQ", hdr, 0x44 + 56, 6, 0x2000, 0x402000, 0x402000, 0x100, 0x100, 0x1000
    )
    return bytes(hdr), code, data


class TestDumpDfs(unittest.TestCase):
    def setUp(self):
        fake = FakeHJShell()
        pgd_pa = 0x405000000
        l1_pa = 0x405001000
        l2_pa = 0x405002000
        hdr, code, data = build_elf()
        pages = {0x400000: hdr, 0x401000: code, 0x402000: data}
        for i, (va, content) in enumerate(pages.items()):
            pa = 0x406000000 + i * 0x1000
            map_4k_page(fake, pgd_pa, va, pa, l1_pa, l2_pa)
            fake.put(hj.pa_to_c0(pa), content)
        self.fake = fake
        self.pgd_pa = pgd_pa

    def test_parse_elf_segments(self):
        hdr, code, data = build_elf()
        segs = dump_dfs.parse_elf_segments(hdr)
        self.assertEqual(len(segs), 2)
        self.assertEqual((segs[0]["vaddr"], segs[0]["offset"], segs[0]["filesz"]), (0x401000, 0x1000, 0x200))
        self.assertEqual((segs[1]["vaddr"], segs[1]["offset"], segs[1]["filesz"]), (0x402000, 0x2000, 0x100))
        self.assertTrue(segs[0]["flags"] & dump_dfs.PF_X)
        self.assertFalse(segs[1]["flags"] & dump_dfs.PF_X)

    def test_read_image_and_caves(self):
        header, segs, image = dump_dfs.read_image(self.fake, self.pgd_pa)
        self.assertEqual(header[:4], b"\x7fELF")
        self.assertEqual(image[0x1000:0x1010], b"\xAA" * 16)
        self.assertEqual(image[0x2000:0x2010], b"\x11" * 16)
        caves = dump_dfs.find_zero_runs(image, segs)
        self.assertEqual(len(caves), 1)
        self.assertEqual(caves[0]["vaddr"], 0x401010)
        self.assertEqual(caves[0]["len"], 128)

    def test_main_writes_dump(self):
        fake = self.fake
        fake.verify_s5m2x_v27 = lambda: "VERIFIED"
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "dfs.bin")
            with mock.patch.object(hj, "HJShell") as cls, mock.patch.object(
                dump_dfs, "find_proc", return_value={"comm": "dfs", "pid": 114, "pgd_pa": self.pgd_pa, "task_va": 0}
            ), mock.patch("builtins.print"):
                cls.return_value.__enter__.return_value = fake
                rc = dump_dfs.main(["--out", out])
            self.assertEqual(rc, 0)
            dumped = open(out, "rb").read()
            self.assertEqual(len(dumped), 0x2100)
            self.assertEqual(dumped[0x1000:0x1010], b"\xAA" * 16)


if __name__ == "__main__":
    unittest.main()
