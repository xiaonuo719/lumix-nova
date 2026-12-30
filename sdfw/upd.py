#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Panasonic LUMIX UPD container (v3 layout, S5M2X / MC8223X).

Folder layout (offset from file start, verified against official V2.7):

    0x000  0x200  header (magic "UPD\\0", model, version u16 @0x1C/0x1E, CRC32 @0x40)
    0x200  "panasonic\\0" + 64-byte ECDSA P-256 signature @0x220
    0x2A0  0x40   copy of header[0x00:0x40] (inside CRC)
    0x2E0  u32 first file offset / u32 payload bytes / u32 record count
    0x2EC  92*n   records: name[12] file_off u32 size u32 logical u32 flags u32
                           sha256[32] (plaintext) iv[16]
    data          component bytes at 0x200 + file_off

Encrypted components (flags == 3) use "5-round AES-128-CBC" with the record IV
(see aes5.py).  Components with flags == 2 are stored in clear.

A rebuild with unchanged payloads is byte-identical to the input.  Editing a
component only needs: re-compute its plaintext SHA-256, re-encrypt with the
same IV (or store plain), patch the four version fields and the CRC32.  The
ECDSA signature is left untouched; the camera only ignores it when its EEPROM
policy bit (eep_fix+0x1801A) is 1.
"""
from __future__ import annotations

import copy
import hashlib
import struct
import zlib
from dataclasses import dataclass, field

from . import aes5

MAGIC = b"UPD\x00"
HEADER = 0x200
MODEL_OFF = 0x0C
VER_OFFS = (0x1C, 0x1E)
VER_MIRROR_OFFS = (0x2BC, 0x2BE)   # 0x2A0 + 0x1C / 0x2A0 + 0x1E
CRC_OFF = 0x40
SIG_OFF = 0x220
HDRCOPY_OFF = 0x2A0
FIRST_OFF = 0x2E0
COUNT_OFF = 0x2E8
REC_OFF = 0x2EC
REC = 92


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


@dataclass
class Record:
    index: int
    name: str
    file_off: int
    size: int
    logical: int
    flags: int
    sha256: bytes
    iv: bytes
    rec_off: int = field(default=0, repr=False)

    @property
    def encrypted(self) -> bool:
        return self.flags == 3


class UpdError(Exception):
    pass


class Upd:
    def __init__(self, raw: bytes):
        if raw[:4] != MAGIC:
            raise UpdError("not a UPD container (magic %r)" % raw[:4])
        self.raw = bytearray(raw)
        self.model = raw[MODEL_OFF:MODEL_OFF + 16].split(b"\x00")[0].decode("latin1")
        self.version = _u16(raw, VER_OFFS[0])
        self.stamp = _u32(raw, 0x24)
        self.count = _u32(raw, COUNT_OFF)
        self.first_off = _u32(raw, FIRST_OFF)
        self.records: list[Record] = []
        for i in range(self.count):
            r = REC_OFF + i * REC
            name = raw[r:r + 12].split(b"\x00")[0].decode("latin1")
            off, size, logical, flags = struct.unpack_from("<IIII", raw, r + 0x0C)
            self.records.append(Record(i, name, off, size, logical, flags,
                                       raw[r + 0x1C:r + 0x3C], raw[r + 0x3C:r + 0x4C], r))

    # ------------------------------------------------------------------ basics
    def blob(self, rec: Record) -> bytes:
        start = HEADER + rec.file_off
        return bytes(self.raw[start:start + rec.size])

    def find(self, name: str) -> Record:
        for r in self.records:
            if r.name == name:
                return r
        raise KeyError(name)

    def crc_ok(self) -> bool:
        return (zlib.crc32(bytes(self.raw[HEADER:])) & 0xFFFFFFFF) == _u32(self.raw, CRC_OFF)

    def stored_is_plain(self, rec: Record) -> bool:
        return hashlib.sha256(self.blob(rec)).digest() == rec.sha256

    # ------------------------------------------------------------- plain get/set
    def get_plain(self, name: str, key: bytes | None = None) -> bytes:
        rec = self.find(name)
        blob = self.blob(rec)
        if self.stored_is_plain(rec):
            return blob
        if rec.flags != 3:
            raise UpdError("%s: stored bytes do not match SHA-256 and flags=%d" % (name, rec.flags))
        if key is None:
            raise UpdError("%s is encrypted; a 16-byte key is required" % name)
        if len(blob) % 16:
            raise UpdError("%s: encrypted size %d not a multiple of 16" % (name, len(blob)))
        pt = aes5.cbc_decrypt(key, rec.iv, blob)
        if hashlib.sha256(pt).digest() != rec.sha256:
            raise UpdError("%s: decrypted SHA-256 mismatch (wrong key?)" % name)
        return pt

    def set_plain(self, name: str, plain: bytes, key: bytes | None = None) -> bytes:
        """Return the stored bytes for a replacement component and update its record."""
        rec = self.find(name)
        if len(plain) != rec.size:
            raise UpdError("%s: replacement must keep the component size (%d != %d)"
                           % (name, len(plain), rec.size))
        rec.sha256 = hashlib.sha256(plain).digest()
        self.raw[rec.rec_off + 0x1C:rec.rec_off + 0x3C] = rec.sha256
        if rec.flags == 3:
            if key is None:
                raise UpdError("%s is encrypted; a 16-byte key is required" % name)
            stored = aes5.cbc_encrypt(key, rec.iv, plain)
        else:
            stored = plain
        start = HEADER + rec.file_off
        self.raw[start:start + rec.size] = stored
        return stored

    # -------------------------------------------------------------------- pack
    def set_version(self, version: int) -> None:
        for off in VER_OFFS + VER_MIRROR_OFFS:
            struct.pack_into("<H", self.raw, off, version)
        self.version = version

    def finalize(self) -> bytes:
        """Refresh the inner header copy, CRC32 and return the file bytes."""
        self.raw[HDRCOPY_OFF:HDRCOPY_OFF + 0x40] = self.raw[0:0x40]
        crc = zlib.crc32(bytes(self.raw[HEADER:])) & 0xFFFFFFFF
        struct.pack_into("<I", self.raw, CRC_OFF, crc)
        # the mirror copy contains header[0:0x40]; CRC is outside it
        self.raw[HDRCOPY_OFF:HDRCOPY_OFF + 0x40] = self.raw[0:0x40]
        return bytes(self.raw)

    # ------------------------------------------------------------------ verify
    def verify(self, key: bytes | None = None) -> dict:
        report = {"model": self.model, "version": self.version, "count": len(self.records),
                  "crc": self.crc_ok(), "plain_ok": 0, "decrypt_ok": 0, "fail": []}
        for rec in self.records:
            if rec.size == 0:
                continue
            blob = self.blob(rec)
            if len(blob) != rec.size:
                report["fail"].append((rec.name, "truncated"))
                continue
            if self.stored_is_plain(rec):
                report["plain_ok"] += 1
                continue
            if rec.flags == 3 and key is not None and len(blob) % 16 == 0:
                try:
                    pt = aes5.cbc_decrypt(key, rec.iv, blob)
                except Exception as e:  # pragma: no cover
                    report["fail"].append((rec.name, str(e)))
                    continue
                if hashlib.sha256(pt).digest() == rec.sha256:
                    report["decrypt_ok"] += 1
                else:
                    report["fail"].append((rec.name, "sha mismatch"))
            else:
                report["fail"].append((rec.name, "encrypted (no key)"))
        return report


def parse_version(text: str) -> int:
    """'2.7.4' / '2.7.5' / '0x0275' -> 16-bit version word (major<<8 | minor<<4 | build)."""
    t = text.strip().lower()
    if t.startswith("0x"):
        return int(t, 16)
    parts = [int(x) for x in t.split(".")]
    parts += [0] * (3 - len(parts))
    major, minor, build = parts[:3]
    if not (0 <= major <= 0xFF and 0 <= minor <= 0xF and 0 <= build <= 0xF):
        raise ValueError("version out of range: %r" % text)
    return (major << 8) | (minor << 4) | build


def format_version(v: int) -> str:
    return "%d.%d.%d" % (v >> 8, (v >> 4) & 0xF, v & 0xF)
