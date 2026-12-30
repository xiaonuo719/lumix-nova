#!/usr/bin/env python3
"""Read-only dump of a running userland process (default: dfs) from DC-S5M2X 0274 RAM.

Uses only HJ Shell `version` / `dq` reads (hj.py read-only guards unchanged). The ELF is
rebuilt in host memory from the process page tables, then scanned for zero-filled runs
inside executable segments as candidate code caves for a VividGate-style RAM injection.
Nothing is written to the camera.
"""
import argparse
import struct
import sys

import hj

ELF_MAGIC = b"\x7fELF"
PT_LOAD = 1
PF_X = 1
MIN_CAVE = 64


def find_proc(hj_shell, name, include_kthreads=False):
    procs, _total = hj.list_procs(hj_shell, include_kthreads=include_kthreads)
    for p in procs:
        if p["comm"] == name:
            return p
    raise RuntimeError(f"process {name!r} not found")


def parse_elf_segments(header):
    if len(header) < 64 or header[:4] != ELF_MAGIC:
        raise ValueError("not an ELF64 image")
    if header[4] != 2 or header[5] != 1:
        raise ValueError("only little-endian ELF64 is supported")
    (e_phoff,) = struct.unpack_from("<Q", header, 0x20)
    (e_phentsize,) = struct.unpack_from("<H", header, 0x36)
    (e_phnum,) = struct.unpack_from("<H", header, 0x38)
    segs = []
    off = e_phoff
    for _ in range(e_phnum):
        if off + e_phentsize > len(header):
            break
        (p_type,) = struct.unpack_from("<I", header, off)
        if p_type == PT_LOAD:
            p_flags, p_offset, p_vaddr, _p_paddr, p_filesz, p_memsz, _p_align = struct.unpack_from(
                "<IIQQQQQ", header, off + 4
            )
            segs.append(
                {
                    "flags": p_flags,
                    "offset": p_offset,
                    "vaddr": p_vaddr,
                    "filesz": p_filesz,
                    "memsz": p_memsz,
                }
            )
        off += e_phentsize
    return segs


def read_image(hj_shell, pgd_pa, header_va=0x400000, header_len=0x1000):
    header = hj.read_kva_bytes(hj_shell, pgd_pa, header_va, header_len)
    if header is None:
        raise RuntimeError(f"page at 0x{header_va:x} is not mapped in this process")
    segs = parse_elf_segments(header)
    size = max(s["offset"] + s["filesz"] for s in segs)
    image = bytearray(size)
    for s in segs:
        if s["filesz"] == 0:
            continue
        chunk = hj.read_kva_bytes(hj_shell, pgd_pa, s["vaddr"], s["filesz"])
        if chunk is None:
            raise RuntimeError(f"segment at 0x{s['vaddr']:x} is not fully mapped")
        image[s["offset"] : s["offset"] + s["filesz"]] = chunk
    return header, segs, bytes(image)


def find_zero_runs(image, segs, min_len=MIN_CAVE):
    caves = []
    for s in segs:
        if not (s["flags"] & PF_X):
            continue
        start = s["offset"]
        end = s["offset"] + s["filesz"]
        i = start
        while i < end:
            if image[i] == 0:
                j = i
                while j < end and image[j] == 0:
                    j += 1
                if j - i >= min_len:
                    caves.append({"vaddr": s["vaddr"] + (i - start), "len": j - i})
                i = j
            else:
                i += 1
    caves.sort(key=lambda c: -c["len"])
    return caves


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dev", default="/dev/ttyACM0")
    ap.add_argument("--name", default="dfs", help="process comm to dump")
    ap.add_argument("--base", type=lambda s: int(s, 0), default=0x400000)
    ap.add_argument("--out", default="dfs-s5m2x.bin")
    ap.add_argument("--caves", type=int, default=10)
    args = ap.parse_args(argv)

    try:
        with hj.HJShell(args.dev) as shell:
            shell.verify_s5m2x_v27()
            proc = find_proc(shell, args.name)
            print(
                f"proc {proc['comm']} pid={proc['pid']} pgd_pa=0x{proc['pgd_pa']:x} "
                f"task_va=0x{proc['task_va']:x}"
            )
            if proc["pgd_pa"] is None:
                raise RuntimeError("process has no page table")
            header, segs, image = read_image(shell, proc["pgd_pa"], args.base)
            with open(args.out, "wb") as f:
                f.write(image)
            print(f"wrote {len(image)} bytes to {args.out}")
            for s in segs:
                print(
                    f"  SEG vaddr=0x{s['vaddr']:x} off=0x{s['offset']:x} "
                    f"filesz=0x{s['filesz']:x} memsz=0x{s['memsz']:x} flags={s['flags']}"
                )
            caves = find_zero_runs(image, segs)
            print(f"zero runs >= {MIN_CAVE} B in executable segments: {len(caves)}")
            for c in caves[: args.caves]:
                print(f"  CAVE va=0x{c['vaddr']:x} len={c['len']}")
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
