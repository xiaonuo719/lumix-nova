#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5M2X `program` partition container.

The partition starts with 16 x 32-byte descriptors:

    u64 load_pa | u64 entry_pa | u32 start_sector | u32 sector_count
    u32 alt_start | u32 alt_sectors

Sub-images live at ``start_sector * 512`` and occupy ``sector_count * 512``
bytes.  On V2.7 the seven descriptors are:

    0 rtos           load 0x40F926000  abs 0x000200   1,726,976 B
    1 linux_entry    load 0x403700000  abs 0x1A5C00           0 B
    2 uboot          load 0x400180000  abs 0x1A5C00     309,248 B
    3 kernel         load 0x400200000  abs 0x1F1400   5,625,856 B  (gzip)
    4 devicetree     load 0x401290000  abs 0x74EC00      26,624 B
    5 rootfs_slram0  load 0x4012A0000  abs 0x755400   3,497,984 B  (squashfs)
    6 rootfs_slram1  load 0x4016A0000  abs 0xAAB400  19,226,624 B  (squashfs)

Only replacing a sub-image with data of the same-or-smaller size is supported:
the descriptor table stays untouched and the new payload is zero-padded.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

NAMES = ("rtos", "linux_entry", "uboot", "kernel", "devicetree",
         "rootfs_slram0", "rootfs_slram1")
DESC_SIZE = 32
DESC_COUNT = 16
SECTOR = 512


class ProgramError(Exception):
    pass


@dataclass
class SubImage:
    index: int
    name: str | None
    load_pa: int
    entry_pa: int
    start_sector: int
    sector_count: int
    alt_start: int
    alt_sectors: int

    @property
    def offset(self) -> int:
        return self.start_sector * SECTOR

    @property
    def capacity(self) -> int:
        return self.sector_count * SECTOR

    @property
    def size(self) -> int:
        return self.sector_count * SECTOR


class Program:
    def __init__(self, raw: bytes):
        if len(raw) < DESC_COUNT * DESC_SIZE:
            raise ProgramError("program too small: %d bytes" % len(raw))
        self.raw = bytearray(raw)
        self.subs: list[SubImage] = []
        for i in range(DESC_COUNT):
            r = i * DESC_SIZE
            load_pa, entry_pa = struct.unpack_from("<QQ", raw, r)
            start, count, alt_start, alt_count = struct.unpack_from("<IIII", raw, r + 16)
            name = NAMES[i] if i < len(NAMES) and count else None
            self.subs.append(SubImage(i, name, load_pa, entry_pa, start, count,
                                      alt_start, alt_count))

    def get(self, name: str) -> SubImage:
        for s in self.subs:
            if s.name == name:
                return s
        raise KeyError(name)

    def read(self, name: str) -> bytes:
        s = self.get(name)
        return bytes(self.raw[s.offset:s.offset + s.size])

    def replace(self, name: str, data: bytes, pad: int = 0) -> None:
        s = self.get(name)
        if len(data) > s.capacity:
            raise ProgramError("%s: %d B exceeds capacity %d B" % (name, len(data), s.capacity))
        self.raw[s.offset:s.offset + s.capacity] = data + bytes([pad]) * (s.capacity - len(data))

    def _write_desc(self, s: SubImage) -> None:
        r = s.index * DESC_SIZE
        struct.pack_into("<QQIIII", self.raw, r, s.load_pa, s.entry_pa,
                         s.start_sector, s.sector_count, s.alt_start, s.alt_sectors)

    def replace_auto(self, name: str, data: bytes) -> None:
        """Replace a sub-image and, if needed, reflow the descriptors.

        Growing an image pushes the following images forward inside the
        partition (descriptor-driven loads); shrinking shrinks its sector count.
        The partition size itself never changes.
        """
        s = self.get(name)
        new_count = max(1, (len(data) + SECTOR - 1) // SECTOR)
        later = [x for x in self.subs[s.index + 1:] if x.sector_count]
        new_end = s.start_sector + new_count
        if not later:
            if new_end * SECTOR > len(self.raw):
                raise ProgramError("%s: %d B does not fit in program" % (name, len(data)))
        else:
            nxt = later[0]
            delta = 0
            if new_end > nxt.start_sector:
                delta = new_end - nxt.start_sector
            elif new_end < nxt.start_sector:
                delta = new_end - nxt.start_sector  # negative: pull later images back
            # move the payloads that follow (descriptors are only rewritten later)
            src_off = s.start_sector * SECTOR + s.sector_count * SECTOR
            dst_off = new_end * SECTOR
            old_end = (later[-1].start_sector + later[-1].sector_count) * SECTOR
            if delta:
                if (old_end + delta * SECTOR) > len(self.raw) or dst_off < DESC_COUNT * DESC_SIZE:
                    raise ProgramError("%s: reflow exceeds program size" % name)
                block = bytes(self.raw[src_off:old_end])
                self.raw[src_off:old_end] = bytes(len(block))
                self.raw[dst_off:dst_off + len(block)] = block
                for x in later:
                    x.start_sector += delta
                    if x.start_sector < 1:
                        raise ProgramError("reflow would move %s before program start" % x.name)
            if (later[-1].start_sector + later[-1].sector_count) * SECTOR > len(self.raw):
                raise ProgramError("%s: reflow exceeds program size" % name)
        s.sector_count = new_count
        self.raw[s.start_sector * SECTOR:s.start_sector * SECTOR + len(data)] = data
        pad_end = (s.start_sector + new_count) * SECTOR
        self.raw[s.start_sector * SECTOR + len(data):pad_end] = bytes(pad_end - (s.start_sector * SECTOR + len(data)))
        self._write_desc(s)
        for x in later:
            self._write_desc(x)

    def validate(self) -> list[str]:
        warnings = []
        used = []
        for s in self.subs:
            if s.sector_count == 0:
                continue
            end = s.offset + s.size
            if s.offset < DESC_COUNT * DESC_SIZE:
                raise ProgramError("subimage %d overlaps descriptor table" % s.index)
            if end > len(self.raw):
                raise ProgramError("subimage %d out of range (%#x..%#x > %#x)"
                                   % (s.index, s.offset, end, len(self.raw)))
            used.append((s.offset, end, s.index))
        used.sort()
        for (a0, a1, i), (b0, b1, j) in zip(used, used[1:]):
            if b0 < a1:
                raise ProgramError("subimages %d and %d overlap" % (i, j))
        # expected V2.7 identity check (load addresses are stable across units)
        try:
            if self.get("uboot").load_pa != 0x400180000:
                warnings.append("unexpected uboot load address")
            if self.get("kernel").load_pa != 0x400200000:
                warnings.append("unexpected kernel load address")
        except KeyError:
            pass
        return warnings

    def dumps(self) -> bytes:
        return bytes(self.raw)
