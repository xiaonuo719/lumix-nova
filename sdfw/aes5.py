#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Panasonic LUMIX "5-round AES-128-CBC" (see docs: 127 / 141).

    * standard AES-128 key schedule, truncated to 6 round keys  -> nr = 5
    * rounds 0..3 have MixColumns, the final round does not (same as AES)
    * CBC with the 16-byte IV from each UPD TOC record (+0x3C)

Pure Python (T-tables), no third-party dependency.  The key is always passed
in by the caller and is never stored or printed here.
"""
from __future__ import annotations

SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76"
    "ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d83115"
    "04c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f84"
    "53d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa8"
    "51a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d1973"
    "60814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479"
    "e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a"
    "703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df"
    "8ca1890dbfe6426841992d0fb054bb16"
)
RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)

_INV = bytearray(256)
for _i, _v in enumerate(SBOX):
    _INV[_v] = _i
INV_SBOX = bytes(_INV)


def _gmul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


M2 = tuple(_gmul(i, 2) for i in range(256))
M3 = tuple(_gmul(i, 3) for i in range(256))
M9 = tuple(_gmul(i, 9) for i in range(256))
M11 = tuple(_gmul(i, 11) for i in range(256))
M13 = tuple(_gmul(i, 13) for i in range(256))
M14 = tuple(_gmul(i, 14) for i in range(256))


def expand_key(key: bytes, nr: int = 5) -> list[bytes]:
    """Standard AES-128 key expansion, truncated to ``nr + 1`` round keys."""
    if len(key) != 16:
        raise ValueError("AES-128 key must be 16 bytes")
    w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    for i in range(4, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[b] for b in t]
            t[0] ^= RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [bytes(sum(w[r * 4:r * 4 + 4], [])) for r in range(nr + 1)]


def _pack_words(rk: bytes) -> tuple[int, int, int, int]:
    return (rk[0] | rk[1] << 8 | rk[2] << 16 | rk[3] << 24,
            rk[4] | rk[5] << 8 | rk[6] << 16 | rk[7] << 24,
            rk[8] | rk[9] << 8 | rk[10] << 16 | rk[11] << 24,
            rk[12] | rk[13] << 8 | rk[14] << 16 | rk[15] << 24)


# Encryption T-tables.  A column is packed row0..row3 into the low..high bytes
# of a 32-bit word, matching the AES column-major state order.
def _w(b0: int, b1: int, b2: int, b3: int) -> int:
    return b0 | b1 << 8 | b2 << 16 | b3 << 24


def _rot(v: int, n: int) -> int:
    b = (v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF)
    return _w(b[(0 - n) % 4], b[(1 - n) % 4], b[(2 - n) % 4], b[(3 - n) % 4])


_TE0 = tuple(_w(M2[SBOX[x]], SBOX[x], SBOX[x], M3[SBOX[x]]) for x in range(256))
TE0 = _TE0
TE1 = tuple(_rot(v, 1) for v in _TE0)
TE2 = tuple(_rot(v, 2) for v in _TE0)
TE3 = tuple(_rot(v, 3) for v in _TE0)

_TD0 = tuple(_w(M14[INV_SBOX[x]], M9[INV_SBOX[x]], M13[INV_SBOX[x]], M11[INV_SBOX[x]])
             for x in range(256))
TD0 = _TD0
TD1 = tuple(_rot(v, 1) for v in _TD0)
TD2 = tuple(_rot(v, 2) for v in _TD0)
TD3 = tuple(_rot(v, 3) for v in _TD0)


def _inv_mix_word(a: int) -> int:
    b0, b1, b2, b3 = a & 0xFF, (a >> 8) & 0xFF, (a >> 16) & 0xFF, (a >> 24) & 0xFF
    return _w(M14[b0] ^ M11[b1] ^ M13[b2] ^ M9[b3],
              M9[b0] ^ M14[b1] ^ M11[b2] ^ M13[b3],
              M13[b0] ^ M9[b1] ^ M14[b2] ^ M11[b3],
              M11[b0] ^ M13[b1] ^ M9[b2] ^ M14[b3])


class AES:
    """Reduced-round AES-128 block cipher (nr=5 for LUMIX, nr=10 = AES-128)."""

    def __init__(self, key: bytes, nr: int = 5):
        self.nr = nr
        rk = expand_key(key, nr)
        self.ek = tuple(_pack_words(k) for k in rk)
        # equivalent inverse cipher: middle round keys get InvMixColumns
        self.imk = tuple(
            (None,) + tuple(tuple(_inv_mix_word(w) for w in self.ek[r]) for r in range(1, nr))
        )

    def encrypt_block(self, block: bytes) -> bytes:
        ek = self.ek
        nr = self.nr
        w0, w1, w2, w3 = (int.from_bytes(block[0:4], "little"),
                          int.from_bytes(block[4:8], "little"),
                          int.from_bytes(block[8:12], "little"),
                          int.from_bytes(block[12:16], "little"))
        k0, k1, k2, k3 = ek[0]
        w0 ^= k0; w1 ^= k1; w2 ^= k2; w3 ^= k3
        for r in range(1, nr):
            k0, k1, k2, k3 = ek[r]
            s0 = TE0[w0 & 0xFF] ^ TE1[(w1 >> 8) & 0xFF] ^ TE2[(w2 >> 16) & 0xFF] ^ TE3[w3 >> 24] ^ k0
            s1 = TE0[w1 & 0xFF] ^ TE1[(w2 >> 8) & 0xFF] ^ TE2[(w3 >> 16) & 0xFF] ^ TE3[w0 >> 24] ^ k1
            s2 = TE0[w2 & 0xFF] ^ TE1[(w3 >> 8) & 0xFF] ^ TE2[(w0 >> 16) & 0xFF] ^ TE3[w1 >> 24] ^ k2
            s3 = TE0[w3 & 0xFF] ^ TE1[(w0 >> 8) & 0xFF] ^ TE2[(w1 >> 16) & 0xFF] ^ TE3[w2 >> 24] ^ k3
            w0, w1, w2, w3 = s0, s1, s2, s3
        k0, k1, k2, k3 = ek[nr]
        # final round: SubBytes + ShiftRows + AddRoundKey
        t = [SBOX[(w0 >> 0) & 0xFF], SBOX[(w1 >> 8) & 0xFF], SBOX[(w2 >> 16) & 0xFF], SBOX[w3 >> 24],
             SBOX[(w1 >> 0) & 0xFF], SBOX[(w2 >> 8) & 0xFF], SBOX[(w3 >> 16) & 0xFF], SBOX[w0 >> 24],
             SBOX[(w2 >> 0) & 0xFF], SBOX[(w3 >> 8) & 0xFF], SBOX[(w0 >> 16) & 0xFF], SBOX[w1 >> 24],
             SBOX[(w3 >> 0) & 0xFF], SBOX[(w0 >> 8) & 0xFF], SBOX[(w1 >> 16) & 0xFF], SBOX[w2 >> 24]]
        out = bytearray(16)
        ks = (k0, k1, k2, k3)
        for c in range(4):
            v = ks[c] ^ (t[4 * c] | t[4 * c + 1] << 8 | t[4 * c + 2] << 16 | t[4 * c + 3] << 24)
            out[4 * c] = v & 0xFF
            out[4 * c + 1] = (v >> 8) & 0xFF
            out[4 * c + 2] = (v >> 16) & 0xFF
            out[4 * c + 3] = (v >> 24) & 0xFF
        return bytes(out)

    def decrypt_block(self, block: bytes) -> bytes:
        ek = self.ek
        imk = self.imk
        nr = self.nr
        w0, w1, w2, w3 = (int.from_bytes(block[0:4], "little"),
                          int.from_bytes(block[4:8], "little"),
                          int.from_bytes(block[8:12], "little"),
                          int.from_bytes(block[12:16], "little"))
        k0, k1, k2, k3 = ek[nr]
        w0 ^= k0; w1 ^= k1; w2 ^= k2; w3 ^= k3
        for r in range(nr - 1, 0, -1):
            k0, k1, k2, k3 = imk[r]
            s0 = TD0[w0 & 0xFF] ^ TD1[(w3 >> 8) & 0xFF] ^ TD2[(w2 >> 16) & 0xFF] ^ TD3[w1 >> 24] ^ k0
            s1 = TD0[w1 & 0xFF] ^ TD1[(w0 >> 8) & 0xFF] ^ TD2[(w3 >> 16) & 0xFF] ^ TD3[w2 >> 24] ^ k1
            s2 = TD0[w2 & 0xFF] ^ TD1[(w1 >> 8) & 0xFF] ^ TD2[(w0 >> 16) & 0xFF] ^ TD3[w3 >> 24] ^ k2
            s3 = TD0[w3 & 0xFF] ^ TD1[(w2 >> 8) & 0xFF] ^ TD2[(w1 >> 16) & 0xFF] ^ TD3[w0 >> 24] ^ k3
            w0, w1, w2, w3 = s0, s1, s2, s3
        k0, k1, k2, k3 = ek[0]
        t = [INV_SBOX[(w0 >> 0) & 0xFF], INV_SBOX[(w3 >> 8) & 0xFF], INV_SBOX[(w2 >> 16) & 0xFF], INV_SBOX[w1 >> 24],
             INV_SBOX[(w1 >> 0) & 0xFF], INV_SBOX[(w0 >> 8) & 0xFF], INV_SBOX[(w3 >> 16) & 0xFF], INV_SBOX[w2 >> 24],
             INV_SBOX[(w2 >> 0) & 0xFF], INV_SBOX[(w1 >> 8) & 0xFF], INV_SBOX[(w0 >> 16) & 0xFF], INV_SBOX[w3 >> 24],
             INV_SBOX[(w3 >> 0) & 0xFF], INV_SBOX[(w2 >> 8) & 0xFF], INV_SBOX[(w1 >> 16) & 0xFF], INV_SBOX[w0 >> 24]]
        out = bytearray(16)
        ks = (k0, k1, k2, k3)
        for c in range(4):
            v = ks[c] ^ (t[4 * c] | t[4 * c + 1] << 8 | t[4 * c + 2] << 16 | t[4 * c + 3] << 24)
            out[4 * c] = v & 0xFF
            out[4 * c + 1] = (v >> 8) & 0xFF
            out[4 * c + 2] = (v >> 16) & 0xFF
            out[4 * c + 3] = (v >> 24) & 0xFF
        return bytes(out)


def _xor16(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def cbc_decrypt(key: bytes, iv: bytes, data: bytes, nr: int = 5) -> bytes:
    if len(data) % 16:
        raise ValueError("ciphertext length must be a multiple of 16")
    cipher = AES(key, nr)
    out = bytearray(len(data))
    prev = iv
    dec = cipher.decrypt_block
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        p = _xor16(dec(block), prev)
        out[i:i + 16] = p
        prev = block
    return bytes(out)


def cbc_encrypt(key: bytes, iv: bytes, data: bytes, nr: int = 5,
                prefix_blocks: int = 0, prefix_cipher: bytes | None = None) -> bytes:
    """CBC encrypt.  ``prefix_blocks`` lets a caller reuse an unchanged
    ciphertext prefix (CBC is causal): the first re-encrypted block is XORed
    with the last block of ``prefix_cipher`` instead of decrypting the prefix.
    """
    if len(data) % 16:
        raise ValueError("plaintext length must be a multiple of 16")
    cipher = AES(key, nr)
    out = bytearray(len(data))
    if prefix_blocks:
        if prefix_cipher is None or len(prefix_cipher) < prefix_blocks * 16:
            raise ValueError("prefix_cipher required")
        prev = prefix_cipher[prefix_blocks * 16 - 16:prefix_blocks * 16]
        n = prefix_blocks * 16
        out[:n] = prefix_cipher[:n]
        # caller guarantees the plaintext prefix is unchanged; that is the
        # contract for reusing the ciphertext prefix.
    else:
        prev = iv
        n = 0
    enc = cipher.encrypt_block
    for i in range(n, len(data), 16):
        c = enc(_xor16(data[i:i + 16], prev))
        out[i:i + 16] = c
        prev = c
    return bytes(out)


def roundtrip_ok(key: bytes, data: bytes, nr: int = 5, iv: bytes | None = None) -> bool:
    iv = iv or bytes(16)
    return cbc_decrypt(key, iv, cbc_encrypt(key, iv, data, nr), nr) == data
