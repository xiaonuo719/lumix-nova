#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Squashfs rootfs helpers: unpack, inject the Lumix-Core host, repack.

The camera's rootfs0 (slram0) is a small read-only squashfs that carries
/etc/init.d; rootfs1 (slram1, mounted at /mnt/rfs2 by S02-mount) carries
/bin and /usr/pvc/bin.  On V2.7 both are squashfs 4.0 with LZO 128K blocks.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile

INIT_SCRIPT_NAME = "S99lumix-core"
INIT_SCRIPT = """#!/bin/sh
# Lumix-Core / Nova plugin host autostart (added by lumix-nova sdfw)
if [ -x /mnt/rfs2/bin/lumix-core ]; then
    (/mnt/rfs2/bin/lumix-core >/dev/null 2>&1 &)
fi
"""


class RootfsError(Exception):
    pass


def _run(cmd, **kw):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    if proc.returncode != 0:
        raise RootfsError("%s failed (%d): %s"
                          % (" ".join(cmd[:2]), proc.returncode,
                             proc.stderr.decode("utf-8", "replace")[-400:]))
    return proc


def unpack(image_path: str, tree: str) -> None:
    if os.path.exists(tree):
        shutil.rmtree(tree)
    # unsquashfs returns 2 when it cannot mknod device nodes as non-root; we run as root
    proc = subprocess.run(["unsquashfs", "-d", tree, image_path],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode not in (0, 2):
        raise RootfsError("unsquashfs failed (%d): %s" % (proc.returncode,
                          proc.stderr.decode("utf-8", "replace")[-400:]))
    if not os.path.isdir(tree):
        raise RootfsError("unsquashfs produced no tree")


def repack(tree: str, out_path: str) -> int:
    if os.path.exists(out_path):
        os.unlink(out_path)
    _run(["mksquashfs", tree, out_path, "-comp", "lzo", "-b", "131072", "-noI",
          "-all-root", "-noappend", "-no-progress", "-quiet"])
    return os.path.getsize(out_path)


def inject_host(tree: str, host_elf: str, dest_rel: str = "bin/lumix-core") -> None:
    if not os.path.isfile(host_elf):
        raise RootfsError("host binary not found: %s" % host_elf)
    dest = os.path.join(tree, dest_rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(host_elf, dest)
    os.chmod(dest, 0o755)
    with open(host_elf, "rb") as f:
        magic = f.read(4)
    if magic != b"\x7fELF":
        raise RootfsError("host is not an ELF file: %s" % host_elf)


def add_autostart(tree: str, name: str = INIT_SCRIPT_NAME, body: str = INIT_SCRIPT) -> str:
    init_dir = os.path.join(tree, "etc", "init.d")
    if not os.path.isdir(init_dir):
        raise RootfsError("no /etc/init.d in rootfs0 tree")
    rc = os.path.join(init_dir, "rc.local")
    runs_s_scripts = False
    if os.path.exists(rc) and os.path.getsize(rc) > 0:
        with open(rc, "rb") as f:
            text = f.read()
        runs_s_scripts = (b"S??" in text) or (b"S*" in text)
    if runs_s_scripts:
        dest = os.path.join(init_dir, name)
        with open(dest, "w") as f:
            f.write(body)
        os.chmod(dest, 0o755)
        return dest
    # rc.local does not iterate S??*: append the launch line directly
    with open(rc, "a") as f:
        f.write("\n# Lumix-Core / Nova autostart (lumix-nova sdfw)\n"
                "if [ -x /mnt/rfs2/bin/lumix-core ]; then\n"
                "    (/mnt/rfs2/bin/lumix-core >/dev/null 2>&1 &)\n"
                "fi\n")
    return rc


def list_devices(tree: str) -> int:
    n = 0
    for root, _dirs, files in os.walk(tree):
        for fn in files:
            p = os.path.join(root, fn)
            try:
                if stat.S_ISCHR(os.lstat(p).st_mode) or stat.S_ISBLK(os.lstat(p).st_mode):
                    n += 1
            except FileNotFoundError:
                pass
    return n
