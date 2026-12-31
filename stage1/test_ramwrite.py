#!/usr/bin/env python3
"""Offline tests for the fenced RAM write client (pseudo-terminal fake HJ Shell)."""
import os
try:
    import pty
except ImportError:  # Windows: no pty; the pty-backed camera simulator tests are skipped
    pty = None
import struct
import tempfile
import threading
import unittest

import hj
import ramwrite


class FakeCamera:
    """Minimal HJ Shell responder on a pty: supports version / dq / eq."""

    def __init__(self, slave_fd):
        self.slave_fd = slave_fd
        self.mem = {}
        self.base = ramwrite.FENCE_LO + 0x1000
        self.eq_lines = []
        self.stop = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def put(self, addr, data):
        for i, b in enumerate(data):
            self.mem[addr + i] = b

    def read(self, addr, n):
        return bytes(self.mem.get(addr + i, 0) for i in range(n))

    def _reply(self, text):
        os.write(self.slave_fd, text.encode("ascii"))

    def _serve(self, line):
        low = line.strip().lower()
        if low == "":
            self._reply(">")
        elif low == "version":
            self._reply("VERSION DC-S5M2X 0274\r\n>")
        elif low.startswith("dq "):
            parts = low.split()
            start = int(parts[1], 16)
            end = int(parts[2], 16) if len(parts) > 2 else start + 0x10
            out = []
            a = start
            while a <= end:
                q0, q1 = struct.unpack("<QQ", self.read(a, 16))
                out.append(f"{a:x}: {q0:016x} {q1:016x}\r\n")
                a += 0x10
            out.append(">")
            self._reply("".join(out))
        elif low.startswith("eq "):
            self.eq_lines.append(low)
            parts = low.split()
            addr = int(parts[1], 16)
            val = int(parts[2], 16)
            self.put(addr, struct.pack("<Q", val))
            self._reply(">")
        else:
            self._reply("ERR\r\n>")

    def _run(self):
        buf = ""
        while not self.stop:
            try:
                chunk = os.read(self.slave_fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk.decode("ascii", "replace")
            while "\r" in buf:
                line, buf = buf.split("\r", 1)
                if line:
                    self._serve(line)

    def close(self):
        self.stop = True


class TestFence(unittest.TestCase):
    def test_in_fence_bounds(self):
        lo = ramwrite.FENCE_LO
        hi = ramwrite.FENCE_HI
        self.assertTrue(ramwrite.in_fence(lo))
        self.assertTrue(ramwrite.in_fence(hi - 8))
        self.assertTrue(ramwrite.in_fence(lo, 0x1000))
        self.assertFalse(ramwrite.in_fence(lo - 8))
        self.assertFalse(ramwrite.in_fence(hi))
        self.assertFalse(ramwrite.in_fence(lo + 4))
        self.assertFalse(ramwrite.in_fence(hi - 16, 24))
        self.assertFalse(ramwrite.in_fence(0x11CA38000))  # RTOS cave

    def test_validate_ram_cmd(self):
        good = [
            "",
            "version",
            "dq 103880000 1038800f0",
            f"eq {ramwrite.FENCE_LO:x} 0000000000000001",
            f"eq {ramwrite.FENCE_HI - 8:x} ffffffffffffffff",
        ]
        for cmd in good:
            ramwrite.validate_ram_cmd(cmd)
        bad = [
            f"eq {ramwrite.FENCE_LO - 8:x} 1",
            f"eq {ramwrite.FENCE_HI:x} 1",
            f"eq {ramwrite.FENCE_LO + 4:x} 1",
            f"eq {ramwrite.FENCE_LO:x} 00000000000000001",
            "eq 100000000",
            "ew 100000000 1",
            "eh 100000000 1",
            "eq 100000000 1; eq 100000008 2",
            "eq 100000000 1\neq 100000008 2",
            "write_rom 0 1",
        ]
        for cmd in bad:
            with self.assertRaises(ValueError, msg=f"Should reject {cmd!r}"):
                ramwrite.validate_ram_cmd(cmd)

    def test_hj_readonly_still_blocks_eq(self):
        with self.assertRaises(ValueError):
            hj.validate_readonly_cmd("eq 100000000 0")

    def test_eq_u64_refuses_without_flag_before_io(self):
        with self.assertRaises(ValueError):
            ramwrite.HJRamShell.eq_u64(None, ramwrite.FENCE_LO, 1, allow_ram_write=False)

    def test_cli_requires_allow_flag(self):
        self.assertEqual(
            ramwrite.main(["write-u64", hex(ramwrite.FENCE_LO), "1"]), 2
        )
        self.assertEqual(ramwrite.main(["probe", "--addr", hex(ramwrite.FENCE_LO)]), 2)


@unittest.skipIf(pty is None, "POSIX pty required")
class TestOverPty(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.cam = FakeCamera(self.master)
        self.addCleanup(self.cam.close)
        self.tty = os.ttyname(self.slave)
        # Fingerprint the fake camera expects from verify_s5m2x_v27().
        self.cam.put(ramwrite.hj.LINUX_KERNEL_C0 + 0x38, struct.pack("<I", 0x644D5241))
        self.cam.put(ramwrite.hj.INIT_COMM_C0, b"swapper/0\x00")

    def test_verify_and_single_u64(self):
        with ramwrite.HJRamShell(self.tty) as shell:
            shell.verify_s5m2x_v27()
            addr = self.cam.base
            before = shell.read_u64(addr)
            shell.eq_u64(addr, 0x1122334455667788, allow_ram_write=True)
            self.assertEqual(shell.read_u64(addr), 0x1122334455667788)
            self.assertEqual(self.cam.eq_lines[-1], f"eq {addr:x} 1122334455667788")

    def test_out_of_fence_blocked(self):
        with ramwrite.HJRamShell(self.tty) as shell:
            shell.verify_s5m2x_v27()
            with self.assertRaises(ValueError):
                shell.eq_u64(0x11CA38000, 1, allow_ram_write=True)
            with self.assertRaises(ValueError):
                shell.write_bytes(ramwrite.FENCE_HI - 8, b"\x00" * 16, allow_ram_write=True)
            self.assertEqual(self.cam.eq_lines, [])

    def test_upload_bytes_and_readback(self):
        payload = bytes(range(1, 30))  # 29 bytes -> padded to 32
        addr = self.cam.base + 0x100
        with ramwrite.HJRamShell(self.tty) as shell:
            shell.verify_s5m2x_v27()
            padded = shell.write_bytes(addr, payload, allow_ram_write=True)
            self.assertEqual(len(padded), 32)
            self.assertEqual(self.cam.read(addr, 32), padded)
            self.assertEqual(shell.read_bytes(addr, 32), padded)
        self.assertEqual(len(self.cam.eq_lines), 4)

    def test_probe_restores_original(self):
        addr = self.cam.base + 0x200
        original = 0xDEADBEEFCAFEBABE
        self.cam.put(addr, struct.pack("<Q", original))
        with ramwrite.HJRamShell(self.tty) as shell:
            shell.verify_s5m2x_v27()
            before, pattern = shell.probe_u64(addr, allow_ram_write=True)
            self.assertEqual(before, original)
            self.assertEqual(self.cam.read(addr, 8), struct.pack("<Q", original))
            self.assertNotEqual(pattern, original)

    def test_cli_upload(self):
        payload = b"RAW-BLOB" * 3
        addr = self.cam.base + 0x300
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(payload)
            path = f.name
        self.addCleanup(os.unlink, path)
        rc = ramwrite.main(
            ["--dev", self.tty, "--allow-ram-write", "upload", hex(addr), path]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(self.cam.read(addr, 24), payload)

    def test_cli_refuses_out_of_fence_upload(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"x" * 16)
            path = f.name
        self.addCleanup(os.unlink, path)
        rc = ramwrite.main(
            ["--dev", self.tty, "--allow-ram-write", "upload", hex(0x11CA38000), path]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(self.cam.eq_lines, [])


if __name__ == "__main__":
    unittest.main()
