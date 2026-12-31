#!/usr/bin/env python3
"""Fenced, RAM-only write client for Panasonic DC-S5M2X (FW V2.7 / 0274) over HJ Shell.

Only CPU3 Linux DDR (CPU0 alias [0x100000000, 0x10F800000)) may be written, 8 bytes at a
time with the HJ Shell `eq <addr> <u64>` command, and every write is read back with `dq`.
Nothing outside that fence is accepted, and writes are refused unless --allow-ram-write
is passed explicitly. No NAND / EEPROM / RTOS path is reachable from this module.
"""
import argparse
import os
import select
import struct
import sys
import time

import hj

FENCE_LO = hj.CPU0_DDR_BASE
FENCE_HI = hj.CPU0_DDR_BASE + hj.LINUX_DDR_SIZE
MAX_BATCH = 8
FNV_OFFSET = 0x811C9DC5
FNV_PRIME = 0x01000193


def fnv1a32(data):
    h = FNV_OFFSET
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFF
    return h


def in_fence(addr, length=8):
    return (
        isinstance(addr, int)
        and addr % 8 == 0
        and addr >= FENCE_LO
        and length > 0
        and addr + length <= FENCE_HI
    )


def validate_ram_cmd(text):
    """Allow read-only commands plus a single fenced `eq <addr> <u64>` line."""
    low = text.strip().lower()
    if not low or low == "version" or low.startswith("dq "):
        hj.validate_readonly_cmd(text)
        return
    if low.startswith("eq "):
        parts = low.split()
        if len(parts) != 3:
            raise ValueError(f"Malformed RAM write command: {text!r}")
        addr_s, val_s = parts[1], parts[2]
        if not all(c in "0123456789abcdef" for c in addr_s + val_s) or len(val_s) > 16:
            raise ValueError(f"Malformed RAM write command: {text!r}")
        addr = int(addr_s, 16)
        if not in_fence(addr):
            raise ValueError(
                f"Blocked write outside CPU3 Linux DDR fence "
                f"[0x{FENCE_LO:x}, 0x{FENCE_HI:x}): 0x{addr:x}"
            )
        return
    hj.validate_readonly_cmd(text)


class HJRamShell(hj.HJShell):
    """HJShell with an explicit, fenced `eq` RAM write path layered on top."""

    def cmd(self, text, timeout=3.0, allow_ram_write=False):
        if allow_ram_write:
            validate_ram_cmd(text)
        else:
            hj.validate_readonly_cmd(text)
        return self._xfer(text, timeout)

    def _eq_batch(self, lines, timeout=3.0):
        self._drain(0.005)
        payload = ("\r".join(lines) + "\r").encode("ascii")
        if self._port is not None:
            self._port.write(payload)
            buf = bytearray()
            end = time.time() + timeout
            while time.time() < end:
                chunk = self._port.read()
                if chunk:
                    buf += chunk
                    if buf.count(b">") >= len(lines):
                        return True
                else:
                    time.sleep(0.01)
            return False
        os.write(self.fd, payload)
        buf = bytearray()
        end = time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(self.fd, 65536)
                except BlockingIOError:
                    chunk = b""
                if chunk:
                    buf += chunk
                    if buf.count(b">") >= len(lines):
                        return True
        return False

    def eq_u64(self, addr, value, allow_ram_write=False, verify=True):
        if not allow_ram_write:
            raise ValueError("RAM write refused: pass allow_ram_write=True / --allow-ram-write")
        if not in_fence(addr):
            raise ValueError(f"Address outside CPU3 Linux DDR fence: 0x{addr:x}")
        if not (0 <= value <= 0xFFFFFFFFFFFFFFFF):
            raise ValueError(f"Value is not a u64: 0x{value:x}")
        self.cmd(f"eq {addr:x} {value:016x}", 1.5, allow_ram_write=True)
        if verify:
            got = self.read_u64(addr)
            if got != value:
                raise RuntimeError(
                    f"Readback mismatch at 0x{addr:x}: wrote 0x{value:016x}, got 0x{got:016x}"
                )
        return value

    def write_bytes(self, addr, data, allow_ram_write=False, verify=True, progress=None):
        if not allow_ram_write:
            raise ValueError("RAM write refused: pass allow_ram_write=True / --allow-ram-write")
        if addr % 8:
            raise ValueError(f"Base address must be 8-byte aligned: 0x{addr:x}")
        padded = bytes(data) + b"\x00" * ((-len(data)) % 8)
        if len(padded) == 0:
            return b""
        if not in_fence(addr, len(padded)):
            raise ValueError(
                f"Range [0x{addr:x}, 0x{addr + len(padded):x}) escapes CPU3 Linux DDR fence"
            )
        lines = []
        for i in range(0, len(padded), 8):
            q = struct.unpack_from("<Q", padded, i)[0]
            lines.append(f"eq {addr + i:x} {q:016x}")
        idx = 0
        pipe = MAX_BATCH
        while idx < len(lines):
            chunk = lines[idx : idx + pipe]
            if len(chunk) > 1:
                if self._eq_batch(chunk, 2.0):
                    idx += len(chunk)
                else:
                    pipe = 4 if pipe > 4 else 1
                    self._xfer("", 0.2)
                    continue
            else:
                if not self._eq_batch(chunk, 1.5):
                    self._xfer("", 0.2)
                    if not self._eq_batch(chunk, 2.5):
                        raise RuntimeError(f"RAM write failed at {chunk[0]}")
                idx += 1
            if progress:
                progress(min(idx, len(lines)), len(lines))
        if verify:
            got = self.read_bytes(addr, len(padded))
            if got != padded:
                bad = next(i for i in range(len(padded)) if got[i] != padded[i])
                raise RuntimeError(
                    f"Readback mismatch after upload at 0x{addr + bad:x} "
                    f"(0x{got[bad]:02x} != 0x{padded[bad]:02x})"
                )
        return padded

    def probe_u64(self, addr, allow_ram_write=False):
        """Write a self-inverse pattern, read it back, then restore the original value."""
        if not allow_ram_write:
            raise ValueError("RAM write refused: pass allow_ram_write=True / --allow-ram-write")
        if not in_fence(addr):
            raise ValueError(f"Address outside CPU3 Linux DDR fence: 0x{addr:x}")
        original = self.read_u64(addr)
        pattern = 0x5A5A5A5AA5A5A5A5
        self.eq_u64(addr, pattern, allow_ram_write=True, verify=True)
        self.eq_u64(addr, original, allow_ram_write=True, verify=True)
        return original, pattern


def _precheck(addr, length, data=None):
    if addr % 8:
        raise ValueError(f"Address not 8-byte aligned: 0x{addr:x}")
    if not in_fence(addr, length):
        raise ValueError(
            f"Range [0x{addr:x}, 0x{addr + length:x}) outside CPU3 Linux DDR fence "
            f"[0x{FENCE_LO:x}, 0x{FENCE_HI:x})"
        )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dev", default="/dev/ttyACM0")
    ap.add_argument(
        "--allow-ram-write",
        action="store_true",
        help="Required. Confirms the operation only writes volatile CPU3 Linux DDR.",
    )
    sub = ap.add_subparsers(dest="action", required=True)

    p_probe = sub.add_parser("probe", help="write/read/restore one u64 inside the fence")
    p_probe.add_argument("--addr", type=lambda s: int(s, 0), required=True)

    p_u64 = sub.add_parser("write-u64", help="write one u64 inside the fence")
    p_u64.add_argument("addr", type=lambda s: int(s, 0))
    p_u64.add_argument("value", type=lambda s: int(s, 0))

    p_up = sub.add_parser("upload", help="upload a raw blob into fenced RAM and verify it")
    p_up.add_argument("addr", type=lambda s: int(s, 0))
    p_up.add_argument("file")

    args = ap.parse_args(argv)
    if not args.allow_ram_write:
        print("Refused: --allow-ram-write is required for any RAM write.", file=sys.stderr)
        return 2

    if args.action == "probe":
        _precheck(args.addr, 8)
    elif args.action == "write-u64":
        _precheck(args.addr, 8)
        if not (0 <= args.value <= 0xFFFFFFFFFFFFFFFF):
            print("Refused: value is not a u64.", file=sys.stderr)
            return 2
    elif args.action == "upload":
        try:
            with open(args.file, "rb") as f:
                data = f.read()
        except OSError as exc:
            print(f"Refused: cannot read {args.file}: {exc}", file=sys.stderr)
            return 2
        padded_len = len(data) + ((-len(data)) % 8)
        try:
            _precheck(args.addr, padded_len)
        except ValueError as exc:
            print(f"Refused: {exc}", file=sys.stderr)
            return 2
        if data:
            padded_preview = data + b"\x00" * ((-len(data)) % 8)
            print(f"blob: {len(data)} bytes, fnv1a32=0x{fnv1a32(data):08x}, fnv1a32(padded)=0x{fnv1a32(padded_preview):08x}")

    try:
        with HJRamShell(args.dev) as shell:
            shell.verify_s5m2x_v27()
            if args.action == "probe":
                before, pattern = shell.probe_u64(args.addr, allow_ram_write=True)
                print(
                    f"probe ok @ 0x{args.addr:x}: original=0x{before:016x}, "
                    f"pattern=0x{pattern:016x} restored"
                )
            elif args.action == "write-u64":
                shell.eq_u64(args.addr, args.value, allow_ram_write=True, verify=True)
                print(f"wrote 0x{args.value:016x} @ 0x{args.addr:x} (readback ok)")
            elif args.action == "upload":
                def show(done, total):
                    if done == total or done % 256 == 0:
                        print(f"  {done}/{total} qwords", file=sys.stderr)
                padded = shell.write_bytes(
                    args.addr, data, allow_ram_write=True, verify=True, progress=show
                )
                print(
                    f"uploaded {len(data)} bytes ({len(padded)} padded) @ 0x{args.addr:x}; "
                    f"readback FNV-1a 0x{fnv1a32(padded):08x}"
                )
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
