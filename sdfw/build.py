#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5M2X V2.7 -> custom firmware (Nova / Lumix-Core host inside rootfs1).

Typical run (after the AES key has been read from the camera in service mode):

    python3 -m sdfw.build \\
        --fw  S5m2XV27.bin --key ./aes.key \\
        --host build/lumix-core.elf \\
        --out dist/S5m2X_nova_0275.bin

Steps:
  1. parse/verify the official UPD
  2. decrypt `program` (46,923,776 B) with the 5-round AES key
  3. unpack `program` descriptors; extract rootfs0 (slram0) and rootfs1 (slram1)
  4. unsquashfs both; add /bin/lumix-core to rootfs1, add
     /etc/init.d/S99lumix-core autostart to rootfs0
  5. mksquashfs both (LZO, 128K blocks, -noI); reflow descriptors if sizes change
  6. rebuild `program`; re-encrypt with the original IV; refresh SHA-256 and
     the four version fields (default 2.7.5 / 0x0275); recompute CRC32;
     keep the original ECDSA signature (valid only with eep_fix+0x1801A==1)
  7. write output + manifest and re-verify by parsing the result again

No NAND access happens here: this only builds a file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile

from . import aes5, program as progmod, rootfs as rootmod, upd as updmod

MAGIC_SQFS = b"hsqs"


def load_key(args) -> bytes:
    key = None
    if args.key_hex:
        key = bytes.fromhex(args.key_hex.strip())
    elif args.key_file:
        txt = open(args.key_file).read().strip()
        if txt.startswith("key="):
            txt = txt.split("=", 1)[1].strip()
        key = bytes.fromhex(txt)
    elif os.environ.get("LUMIX_AES_KEY"):
        key = bytes.fromhex(os.environ["LUMIX_AES_KEY"].strip())
    if key is None:
        raise SystemExit("no key: pass --key-file/--key-hex (or LUMIX_AES_KEY)")
    if len(key) != 16:
        raise SystemExit("AES key must be 16 bytes (32 hex chars)")
    return key


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def do_info(args) -> int:
    raw = open(args.fw, "rb").read()
    u = updmod.Upd(raw)
    print("model   :", u.model)
    print("version : 0x%04x (%s)" % (u.version, updmod.format_version(u.version)))
    print("records :", len(u.records))
    print("crc ok  :", u.crc_ok())
    for r in u.records:
        if r.size:
            print("  %-14s off=0x%08x size=%9d flags=%d %s"
                  % (r.name, r.file_off, r.size, r.flags, "enc" if r.encrypted else "raw"))
    return 0


def do_extract(args) -> int:
    raw = open(args.fw, "rb").read()
    key = load_key(args)
    u = updmod.Upd(raw)
    rep = u.verify(key)
    print("verify:", rep["plain_ok"], "plain,", rep["decrypt_ok"], "decrypted,", rep["fail"] and rep["fail"] or "all ok")
    data = u.get_plain(args.component, key)
    open(args.out, "wb").write(data)
    print("wrote %s (%d B) sha256=%s" % (args.out, len(data), sha256_hex(data)))
    return 0


def build(args) -> int:
    key = load_key(args)
    raw = open(args.fw, "rb").read()
    u = updmod.Upd(raw)
    if u.model != "MC8223X":
        raise SystemExit("unexpected model %r (expected MC8223X)" % u.model)
    if not u.crc_ok():
        raise SystemExit("input firmware CRC32 is wrong")
    print("[1/7] input: %s v%s (%s)" % (u.model, updmod.format_version(u.version), sha256_hex(raw)[:16]))

    prog_plain = u.get_plain("program", key)          # verifies SHA-256
    print("[2/7] program decrypted: %d B sha256=%s" % (len(prog_plain), sha256_hex(prog_plain)[:16]))
    prog = progmod.Program(prog_plain)
    warns = prog.validate()
    for w in warns:
        print("      warn:", w)
    for s in prog.subs:
        if s.sector_count:
            print("      %-14s off=0x%06x size=%9d load=0x%x" % (s.name, s.offset, s.size, s.load_pa))

    r0 = prog.read("rootfs_slram0")
    r1 = prog.read("rootfs_slram1")
    if r0[:4] != MAGIC_SQFS or r1[:4] != MAGIC_SQFS:
        raise SystemExit("rootfs images are not squashfs (magic %r/%r)" % (r0[:4], r1[:4]))

    tmp = tempfile.mkdtemp(prefix="nova-fw-")
    try:
        t0 = os.path.join(tmp, "rfs0")
        t1 = os.path.join(tmp, "rfs1")
        img0, img1 = os.path.join(tmp, "rfs0.sqfs"), os.path.join(tmp, "rfs1.sqfs")
        open(img0, "wb").write(r0)
        open(img1, "wb").write(r1)
        print("[3/7] unsquashfs rootfs0/rootfs1 ...")
        rootmod.unpack(img0, t0)
        rootmod.unpack(img1, t1)
        devs = rootmod.list_devices(t0) + rootmod.list_devices(t1)
        print("      device nodes preserved: %d" % devs)

        if not args.no_host:
            print("[4/7] inject %s -> /bin/lumix-core" % os.path.basename(args.host))
            rootmod.inject_host(t1, args.host)
            rootmod.add_autostart(t0, body=args.autostart or rootmod.INIT_SCRIPT)
        else:
            print("[4/7] --no-host: rootfs untouched")

        print("[5/7] mksquashfs ...")
        n0 = rootmod.repack(t0, img0)
        n1 = rootmod.repack(t1, img1)
        print("      rootfs0 %d -> %d B; rootfs1 %d -> %d B" % (len(r0), n0, len(r1), n1))
        new0 = open(img0, "rb").read()
        new1 = open(img1, "rb").read()
        if new0[:4] != MAGIC_SQFS or new1[:4] != MAGIC_SQFS:
            raise SystemExit("repacked rootfs is not squashfs")
    finally:
        if args.keep_tmp:
            print("      tmp kept at", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    print("[6/7] rebuild program ...")
    prog.replace_auto("rootfs_slram0", new0)
    prog.replace_auto("rootfs_slram1", new1)
    prog.validate()
    new_prog = prog.dumps()
    if len(new_prog) != len(prog_plain):
        raise SystemExit("program size changed (%d != %d)" % (len(new_prog), len(prog_plain)))

    u.set_plain("program", new_prog, key)
    target = updmod.parse_version(args.version)
    if target <= u.version:
        raise SystemExit("target version 0x%04x must be above current 0x%04x (downgrade blocked)"
                         % (target, u.version))
    u.set_version(target)
    out_bytes = u.finalize()

    print("[7/7] write + re-verify ...")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "wb").write(out_bytes)
    chk = updmod.Upd(out_bytes)
    if not chk.crc_ok():
        raise SystemExit("output CRC32 wrong")
    if chk.version != target:
        raise SystemExit("version fields not consistent")
    pt = chk.get_plain("program", key)
    if pt != new_prog:
        raise SystemExit("program round-trip mismatch")
    rep = chk.verify(key)
    if rep["fail"]:
        raise SystemExit("component verification failed: %r" % (rep["fail"],))
    manifest = {
        "input": os.path.basename(args.fw),
        "input_sha256": sha256_hex(raw),
        "output": os.path.basename(args.out),
        "output_sha256": sha256_hex(out_bytes),
        "model": chk.model,
        "version": "0x%04x (%s)" % (chk.version, updmod.format_version(chk.version)),
        "host_elf": os.path.abspath(args.host) if not args.no_host else None,
        "host_sha256": sha256_hex(open(args.host, "rb").read()) if not args.no_host else None,
        "rootfs0_bytes": n0,
        "rootfs1_bytes": n1,
        "program_sha256": sha256_hex(new_prog),
        "components_verified": rep["plain_ok"] + rep["decrypt_ok"],
    }
    mpath = os.path.splitext(args.out)[0] + ".manifest.json"
    open(mpath, "w").write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    print("OK ->", args.out)
    return 0


def bump(args) -> int:
    """Version-only (and optionally plain-component) rebuild; no key required."""
    raw = open(args.fw, "rb").read()
    u = updmod.Upd(raw)
    if u.model != "MC8223X":
        raise SystemExit("unexpected model %r" % u.model)
    if not u.crc_ok():
        raise SystemExit("input firmware CRC32 is wrong")
    target = updmod.parse_version(args.version)
    if target <= u.version:
        raise SystemExit("target version 0x%04x must be above current 0x%04x"
                         % (target, u.version))
    changed = []
    if args.mark:
        name, off_s, text = args.mark.split(":", 2)
        rec = u.find(name)
        if rec.flags != 2 or not u.stored_is_plain(rec):
            raise SystemExit("%s must be a stored-plain component" % name)
        pt = bytearray(u.get_plain(name))
        off = int(off_s, 0)
        data = text.encode()
        if off + len(data) > len(pt):
            raise SystemExit("marker out of range")
        pt[off:off + len(data)] = data
        u.set_plain(name, bytes(pt))
        changed.append(name)
    u.set_version(target)
    out = u.finalize()
    chk = updmod.Upd(out)
    if not chk.crc_ok() or chk.version != target:
        raise SystemExit("output check failed")
    for a, b in zip(u.records, chk.records):
        if a.name not in changed:
            if a.sha256 != b.sha256 or u.blob(a) != chk.blob(b):
                raise SystemExit("unexpected change in %s" % a.name)
    if len(out) != len(raw):
        raise SystemExit("size changed")
    diff = sum(1 for x, y in zip(raw, out) if x != y)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "wb").write(out)
    manifest = {"input": os.path.basename(args.fw), "input_sha256": sha256_hex(raw),
                "output": os.path.basename(args.out), "output_sha256": sha256_hex(out),
                "version": "0x%04x (%s)" % (target, updmod.format_version(target)),
                "changed_components": changed,
                "changed_bytes": diff,
                "note": "ECDSA signature unchanged; requires eep_fix+0x1801A policy=1"}
    mpath = os.path.splitext(args.out)[0] + ".manifest.json"
    open(mpath, "w").write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sdfw.build", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--fw", required=True)
        p.add_argument("--key-file")
        p.add_argument("--key-hex")
        p.add_argument("-v", "--verbose", action="store_true")

    p_info = sub.add_parser("info", help="list UPD records")
    common(p_info)
    p_ex = sub.add_parser("extract", help="decrypt one component")
    common(p_ex)
    p_ex.add_argument("--component", required=True)
    p_ex.add_argument("--out", required=True)
    p_b = sub.add_parser("build", help="build the custom firmware")
    common(p_b)
    p_b.add_argument("--host", help="aarch64 lumix-core ELF to install as /bin/lumix-core")
    p_b.add_argument("--out", required=True)
    p_b.add_argument("--version", default="2.7.5")
    p_b.add_argument("--no-host", action="store_true", help="skip rootfs injection (dry pipeline)")
    p_b.add_argument("--autostart", help="override /etc/init.d/S99lumix-core body")
    p_b.add_argument("--keep-tmp", action="store_true")
    p_bp = sub.add_parser("bump", help="version-only/plain-component repack (no key)")
    common(p_bp)
    p_bp.add_argument("--out", required=True)
    p_bp.add_argument("--version", default="2.7.5")
    p_bp.add_argument("--mark", help="name:offset:text patch a stored-plain component")

    args = ap.parse_args(argv)
    if args.cmd == "info":
        return do_info(args)
    if args.cmd == "extract":
        return do_extract(args)
    if args.cmd == "build":
        if not args.no_host and not args.host:
            ap.error("--host is required unless --no-host")
        return build(args)
    if args.cmd == "bump":
        return bump(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
