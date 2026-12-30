#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline tests for the sdfw pipeline (no camera, no real firmware needed)."""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from sdfw import aes5, build as fwbuild, program, rootfs, upd  # noqa: E402

KEY = bytes(range(16))
IV = bytes(range(16, 32))


def make_upd(model, version, comps):
    """comps: list of (name, flags, plaintext_or_stored, iv). returns bytes"""
    n = len(comps)
    rec_base = 0x2EC
    data_start = ((rec_base + n * 92 + 0x1FF) // 0x200) * 0x200
    off = data_start - 0x200
    blobs = []
    recs = b""
    for name, flags, data, iv in comps:
        if flags == 3:
            stored = aes5.cbc_encrypt(KEY, iv, data)
        else:
            stored = data
        recs += (name.encode().ljust(12, b"\x00")
                 + struct.pack("<IIII", off, len(stored), 0, flags)
                 + hashlib.sha256(data).digest() + iv + bytes(16))
        blobs.append((off, stored))
        off += len(stored)
        off = (off + 0xF) // 0x10 * 0x10
    total = 0x200 + off
    hdr = bytearray(0x200)
    hdr[0:4] = b"UPD\x00"
    struct.pack_into("<II", hdr, 4, 0x200, 0x200)
    hdr[0x0C:0x0C + len(model)] = model.encode()
    struct.pack_into("<HH", hdr, 0x1C, version, version)
    struct.pack_into("<I", hdr, 0x20, 0x00010004)
    struct.pack_into("<I", hdr, 0x2C, 3)
    struct.pack_into("<I", hdr, 0x34, 3)
    struct.pack_into("<I", hdr, 0x38, 0x200)
    struct.pack_into("<I", hdr, 0x3C, total - 0x200)
    body = bytearray(total - 0x200)
    body[0:0x20] = b"panasonic\x00".ljust(0x20, b"\x00")
    body[0xA0:0xA0 + 0x40] = hdr[0:0x40]
    struct.pack_into("<III", body, 0xE0, blobs[0][0], total - 0x200 - blobs[0][0], n)
    body[0xEC:0xEC + len(recs)] = recs
    for o, s in blobs:
        body[o:o + len(s)] = s
    struct.pack_into("<I", hdr, 0x40, zlib.crc32(bytes(body)) & 0xFFFFFFFF)
    body[0xA0:0xA0 + 0x40] = hdr[0:0x40]
    return bytes(hdr) + bytes(body)


def make_program(sizes, fill=None):
    """Build a synthetic program with sub-images 0..6 at given sizes (bytes)."""
    names = program.NAMES
    raw = bytearray(0x40000)
    sector = 1
    descs = []
    for i, name in enumerate(names):
        size = sizes.get(name, 0)
        cnt = (size + 511) // 512 if size else 0
        load = {"rtos": 0x40F926000, "uboot": 0x400180000, "kernel": 0x400200000,
                "devicetree": 0x401290000, "rootfs_slram0": 0x4012A0000,
                "rootfs_slram1": 0x4016A0000}.get(name, 0)
        descs.append((load, load, sector, cnt, 0, 0))
        if cnt:
            data = (fill or {}).get(name, bytes([0x41 + i]) * size)
            raw[sector * 512:sector * 512 + len(data)] = data
        sector += cnt
    for i in range(16):
        if i < len(descs):
            struct.pack_into("<QQIIII", raw, i * 32, *descs[i])
    return bytes(raw)


class TestAes5(unittest.TestCase):
    def test_nist_vector(self):
        c = aes5.AES(bytes(range(16)), nr=10)
        self.assertEqual(c.encrypt_block(bytes.fromhex("00112233445566778899aabbccddeeff")).hex(),
                         "69c4e0d86a7b0430d8cdb78070b4c55a")
        self.assertEqual(c.decrypt_block(bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")),
                         bytes.fromhex("00112233445566778899aabbccddeeff"))

    def test_cbc_roundtrip_and_prefix(self):
        data = os.urandom(16 * 40)
        ct = aes5.cbc_encrypt(KEY, IV, data)
        self.assertEqual(aes5.cbc_decrypt(KEY, IV, ct), data)
        # modify the tail only: reuse the ciphertext prefix
        data2 = data[:16 * 30] + os.urandom(16 * 10)
        ct2 = aes5.cbc_encrypt(KEY, IV, data2, prefix_blocks=30, prefix_cipher=ct)
        self.assertEqual(ct2[:480], ct[:480])
        self.assertEqual(aes5.cbc_decrypt(KEY, IV, ct2), data2)


class TestUpd(unittest.TestCase):
    def test_parse_verify_rebuild(self):
        p1 = bytes([1]) * 64
        p2 = os.urandom(48)
        raw = make_upd("MC8223X", 0x270, [("plain_a", 2, p1, bytes(16)),
                                           ("enc_a", 3, p2, IV)])
        u = upd.Upd(raw)
        self.assertTrue(u.crc_ok())
        self.assertEqual(u.version, 0x270)
        self.assertEqual(u.get_plain("plain_a"), p1)
        self.assertEqual(u.get_plain("enc_a", KEY), p2)
        with self.assertRaises(upd.UpdError):
            u.get_plain("enc_a")
        with self.assertRaises(upd.UpdError):
            u.get_plain("enc_a", bytes([9]) * 16)
        # rebuild untouched is byte-identical
        self.assertEqual(u.finalize(), raw)
        # modify + bump version
        u2 = upd.Upd(raw)
        np = bytes([2]) * 48
        u2.set_plain("enc_a", np, KEY)
        u2.set_version(0x275)
        out = u2.finalize()
        chk = upd.Upd(out)
        self.assertTrue(chk.crc_ok())
        self.assertEqual(chk.version, 0x275)
        self.assertEqual(chk.get_plain("enc_a", KEY), np)
        self.assertEqual(chk.get_plain("plain_a"), p1)
        rep = chk.verify(KEY)
        self.assertEqual(rep["fail"], [])
        # wrong size is refused
        with self.assertRaises(upd.UpdError):
            u2.set_plain("enc_a", b"x", KEY)

    def test_bump_plain_component(self):
        tmp = tempfile.mkdtemp()
        try:
            raw = make_upd("MC8223X", 0x274,
                           [("lens_hist", 2, bytes([0]) * 64, bytes(16)),
                            ("enc_a", 3, os.urandom(32), IV)])
            fw = os.path.join(tmp, "fw.bin")
            out = os.path.join(tmp, "out.bin")
            open(fw, "wb").write(raw)
            rc = fwbuild.main(["bump", "--fw", fw, "--out", out, "--version", "2.7.5",
                               "--mark", "lens_hist:8:TESTMARK"])
            self.assertEqual(rc, 0)
            a, b = upd.Upd(raw), upd.Upd(open(out, "rb").read())
            self.assertTrue(b.crc_ok())
            self.assertEqual(b.version, 0x275)
            self.assertEqual(b.get_plain("lens_hist")[8:16], b"TESTMARK")
            self.assertEqual(a.blob(a.find("enc_a")), b.blob(b.find("enc_a")))
            self.assertEqual(a.find("enc_a").sha256, b.find("enc_a").sha256)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_version_parse(self):
        self.assertEqual(upd.parse_version("2.7.4"), 0x0274)
        self.assertEqual(upd.parse_version("2.7.5"), 0x0275)
        self.assertEqual(upd.parse_version("0x0275"), 0x0275)
        self.assertEqual(upd.format_version(0x0274), "2.7.4")
        with self.assertRaises(ValueError):
            upd.parse_version("1.20.0")

    def test_real_firmware_if_present(self):
        fw = os.environ.get("LUMIX_FW", "/tmp/fw/S5m2XV27.bin")
        if not os.path.exists(fw):
            self.skipTest("official firmware not present")
        u = upd.Upd(open(fw, "rb").read())
        self.assertEqual(u.model, "MC8223X")
        self.assertEqual(u.version, 0x0274)
        self.assertEqual(len(u.records), 58)
        self.assertTrue(u.crc_ok())
        self.assertEqual([r.name for r in u.records if r.name == "program"], ["program"])


class TestProgram(unittest.TestCase):
    def test_parse_and_replace_reflow(self):
        raw = make_program({"rtos": 512, "uboot": 1024, "kernel": 1536,
                            "rootfs_slram0": 1024, "rootfs_slram1": 1024})
        p = program.Program(raw)
        self.assertEqual(p.validate(), [])
        self.assertEqual(p.read("kernel")[:3], bytes([0x41 + 3]) * 3)
        off_root = p.get("rootfs_slram1").offset
        # grow rootfs0 by one sector -> rootfs1 gets pushed forward
        p.replace_auto("rootfs_slram0", b"\xAA" * 1536)
        p.validate()
        self.assertEqual(p.read("rootfs_slram0"), b"\xAA" * 1536)
        self.assertEqual(p.read("rootfs_slram1"), bytes([0x41 + 6]) * 1024)
        self.assertGreater(p.get("rootfs_slram1").offset, off_root)
        # shrink it back -> rootfs1 returns to its original place
        p.replace_auto("rootfs_slram0", b"\xBB" * 1024)
        p.validate()
        self.assertEqual(p.get("rootfs_slram1").offset, off_root)
        self.assertEqual(p.read("rootfs_slram1"), bytes([0x41 + 6]) * 1024)
        # grow last image within partition
        p.replace_auto("rootfs_slram1", b"\xCC" * 2000)
        p.validate()
        self.assertEqual(p.read("rootfs_slram1"), b"\xCC" * 2000 + bytes(48))
        with self.assertRaises(program.ProgramError):
            p.replace_auto("rootfs_slram1", b"\xCC" * 0x40000)


class TestRootfs(unittest.TestCase):
    @unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"),
                         "squashfs-tools missing")
    def test_inject_and_repack(self):
        tmp = tempfile.mkdtemp()
        try:
            tree = os.path.join(tmp, "tree")
            os.makedirs(os.path.join(tree, "etc", "init.d"))
            os.makedirs(os.path.join(tree, "bin"))
            open(os.path.join(tree, "etc", "init.d", "rc.local"), "w").write(
                "#!/bin/sh\nfor f in /etc/init.d/S??*; do $f; done\n")
            open(os.path.join(tree, "etc", "init.d", "S10-ifup"), "w").write("#!/bin/sh\n")
            img = os.path.join(tmp, "a.sqfs")
            rootfs.repack(tree, img)
            self.assertEqual(open(img, "rb").read(4), b"hsqs")
            t2 = os.path.join(tmp, "t2")
            rootfs.unpack(img, t2)
            rootfs.inject_host(t2, self._fake_elf(tmp))
            rootfs.add_autostart(t2)
            s99 = os.path.join(t2, "etc", "init.d", "S99lumix-core")
            self.assertTrue(os.access(os.path.join(t2, "bin", "lumix-core"), os.X_OK))
            self.assertIn("/mnt/rfs2/bin/lumix-core", open(s99).read())
            img2 = os.path.join(tmp, "b.sqfs")
            n2 = rootfs.repack(t2, img2)
            self.assertGreater(n2, 0)
            t3 = os.path.join(tmp, "t3")
            rootfs.unpack(img2, t3)
            self.assertTrue(os.path.isfile(os.path.join(t3, "bin", "lumix-core")))
            self.assertTrue(os.path.isfile(os.path.join(t3, "etc", "init.d", "S99lumix-core")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _fake_elf(self, tmp):
        h = os.path.join(tmp, "fake.elf")
        open(h, "wb").write(b"\x7fELF" + b"\x00" * 60)
        return h


class TestPipeline(unittest.TestCase):
    @unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"),
                         "squashfs-tools missing")
    def test_end_to_end_synthetic_firmware(self):
        tmp = tempfile.mkdtemp()
        try:
            # two tiny squashfs rootfs images
            def sqfs(name, extra=None):
                tree = os.path.join(tmp, name + "tree")
                os.makedirs(os.path.join(tree, "etc", "init.d"))
                os.makedirs(os.path.join(tree, "bin"))
                open(os.path.join(tree, "etc", "init.d", "rc.local"), "w").write(
                    "#!/bin/sh\nfor f in /etc/init.d/S??*; do $f; done\n")
                if extra:
                    p = os.path.join(tree, extra)
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    open(p, "w").write("keep")
                img = os.path.join(tmp, name + ".sqfs")
                rootfs.repack(tree, img)
                return open(img, "rb").read()
            r0 = sqfs("r0")
            r1 = sqfs("r1", "usr/pvc/bin/dfs")
            prog = make_program({"rtos": 512, "uboot": 512, "kernel": 512,
                                 "rootfs_slram0": len(r0) + 4096,
                                 "rootfs_slram1": len(r1) + 8192},
                                fill={"rootfs_slram0": r0.ljust(len(r0) + 4096, b"\x00"),
                                      "rootfs_slram1": r1.ljust(len(r1) + 8192, b"\x00")})
            fw = make_upd("MC8223X", 0x0274,
                          [("program", 3, prog, IV),
                           ("plain_x", 2, b"\x55" * 32, bytes(16))])
            fw_path = os.path.join(tmp, "fw.bin")
            open(fw_path, "wb").write(fw)
            host = os.path.join(tmp, "host.elf")
            open(host, "wb").write(b"\x7fELF" + b"\x00" * 100)
            keyf = os.path.join(tmp, "k.hex")
            open(keyf, "w").write(KEY.hex())
            out = os.path.join(tmp, "out.bin")
            rc = fwbuild.main(["build", "--fw", fw_path, "--key-file", keyf,
                               "--host", host, "--out", out, "--version", "2.7.5"])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(out))
            u = upd.Upd(open(out, "rb").read())
            self.assertTrue(u.crc_ok())
            self.assertEqual(u.version, 0x0275)
            pt = u.get_plain("program", KEY)
            p = program.Program(pt)
            r1_new = p.read("rootfs_slram1")
            img = os.path.join(tmp, "check.sqfs")
            open(img, "wb").write(r1_new)
            tree = os.path.join(tmp, "checktree")
            rootfs.unpack(img, tree)
            self.assertTrue(os.path.isfile(os.path.join(tree, "bin", "lumix-core")))
            self.assertTrue(os.path.isfile(os.path.join(tree, "usr", "pvc", "bin", "dfs")))
            # downgrade is refused
            with self.assertRaises(SystemExit):
                fwbuild.main(["build", "--fw", fw_path, "--key-file", keyf,
                              "--host", host, "--out", out + "2", "--version", "2.7.4"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
