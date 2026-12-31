#!/usr/bin/env python3
"""Strictly read-only HJ Shell diagnostic client for Panasonic DC-S5M2X (FW V2.7 / 0274) over /dev/ttyACM0."""
import json
import os
import re
import select
import struct
import sys
import time

try:
    import termios
except ImportError:  # Windows: no termios; HJShell falls back to serial_win.WinSerial
    termios = None

LINE_RE = re.compile(r"([0-9a-fA-F]{8,16})\s*:\s*([0-9a-fA-F]{16})\s+([0-9a-fA-F]{16})")

# Verified live on DC-S5M2X V2.7 (0274)
DDR_PA_BASE = 0x400000000
CPU0_DDR_BASE = 0x100000000
LINUX_DDR_SIZE = 0x0F800000
LINUX_LINEAR_BASE = 0xFFFFFFC000000000
LINUX_KERNEL_C0 = 0x103880000
LINUX_KERNEL_VA = 0xFFFFFF8008080000
LINUX_KERNEL_SIZE = 0x00E00000
SWAPPER_PGD_PA = 0x404653000
MODULES_HEAD_VA = 0xFFFFFF8008CF1E80
MODULES_HEAD_C0 = 0x1044F1E80
INIT_TASK_VA = 0xFFFFFF8008CDED40
INIT_TASK_C0 = 0x1044DED40
INIT_TASKS_VA = 0xFFFFFF8008CDF060
INIT_TASKS_C0 = 0x1044DF060
INIT_COMM_C0 = 0x1044DF340
INIT_MM_VA = 0xFFFFFF8008D05120
LINUX_BANNER_VA = 0xFFFFFF80087700BC
LOG_BUF_VA = 0xFFFFFF8008DBDB80
LOG_BUF_LEN_VA = 0xFFFFFF8008CEBCAC
LOG_FIRST_IDX_VA = 0xFFFFFF8008DBAE08
LOG_NEXT_IDX_VA = 0xFFFFFF8008DBAE18
WAIT_FNPTR_VA = 0x11E797A98
WAIT_STOCK_VA = 0x11D131130
RTOS_CAVE_VA = 0x11CA38000

# Linux 4.19.124 struct offsets (verified live on DC-S5M2X V2.7 / 0274)
MOD_STATE_OFF = 0x00
MOD_LIST_OFF = 0x08
MOD_NAME_OFF = 0x18
MOD_NAME_LEN = 56
MOD_CORE_BASE_OFF = 0x180
MOD_CORE_SIZE_OFF = 0x188
MOD_CORE_TEXT_OFF = 0x18C
MOD_READ_LEN = 0x190

TASK_TASKS_OFF = 0x320
TASK_MM_OFF = 0x370
TASK_PID_OFF = 0x420
TASK_TGID_OFF = 0x424
TASK_COMM_OFF = 0x600
TASK_COMM_LEN = 16
TASK_READ_LEN = TASK_COMM_OFF + TASK_COMM_LEN
MM_PGD_OFF = 0x40

MODULE_STATES = {
    0: "LIVE",
    1: "COMING",
    2: "GOING",
    3: "UNFORMED",
}

# Forbidden commands (never touch EEPROM / flash / camera RAM)
FORBIDDEN_PREFIXES = (
    "write_ow", "write_fix", "write_adj", "write_exp", "write_temp", "write_rom",
)
FORBIDDEN_WRITE_CMDS = (
    "eq", "ed", "ew", "eh", "eb", "mw", "mm", "fill", "memset",
)
FORBIDDEN_WRITE_PREFIXES = ("write", "erase", "flash", "prog")

WIRELESS_DMESG_RE = re.compile(
    r"\b("
    r"wlan\w*|wifi|qca\w*|ath\w*|wcnss\w*|cfg80211|mac80211|ieee80211|"
    r"bluetooth|hci\w*|l2cap|sco|rfkill|"
    r"sdio|sdhci\w*|mmc\w*|sdd|sd1_\w*|sd2_\w*|"
    r"ttyusi\d*|usio_uart|tun|firmware|hostapd|wpa_supplicant|wpa\w*|"
    r"WLAN\.TF\S*|bdwlan\w*|qwlan\w*|otp\w*"
    r")\b",
    re.IGNORECASE,
)


def validate_readonly_cmd(text):
    """Reject any non-read-only, multiline, or forbidden HJ Shell command."""
    if "\r" in text or "\n" in text or "\x00" in text or ";" in text:
        raise ValueError(f"Blocked unsafe control/chained command: {text!r}")
    low = text.strip().lower()
    for bad in FORBIDDEN_PREFIXES:
        if low.startswith(bad):
            raise ValueError(f"Blocked forbidden command: {text}")
    tok = low.split()[0] if low else ""
    if tok in FORBIDDEN_WRITE_CMDS:
        raise ValueError(f"Blocked forbidden write command: {text}")
    for bad_pfx in FORBIDDEN_WRITE_PREFIXES:
        if tok.startswith(bad_pfx):
            raise ValueError(f"Blocked forbidden write command: {text}")


class HJShell:
    def __init__(self, dev="/dev/ttyACM0"):
        self.fd = None
        self._port = None
        self._original = None
        if termios is None:
            # Windows: Win32 COM backend (serial_win), same read-only framing as POSIX.
            from serial_win import WinSerial, resolve_port

            self._port = WinSerial(resolve_port(dev))
            try:
                self._drain()
                self.cmd("")
            except BaseException:
                self.close()
                raise
            return
        self.fd = os.open(dev, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            self._original = termios.tcgetattr(self.fd)
            self._configure()
        except BaseException:
            self.close()
            raise

    def _configure(self):
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0
        attrs[4] = termios.B115200
        attrs[5] = termios.B115200
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        self._drain()
        self.cmd("")

    def close(self):
        port, self._port = self._port, None
        if port is not None:
            port.close()
            return
        if self.fd is not None:
            fd, self.fd = self.fd, None
            try:
                if self._original is not None and termios is not None:
                    termios.tcsetattr(fd, termios.TCSANOW, self._original)
            finally:
                os.close(fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _drain(self, wait=0.02):
        if self._port is not None:
            end = time.time() + wait
            while time.time() < end:
                if self._port.read():
                    end = time.time() + wait
                else:
                    time.sleep(min(0.005, wait))
            return
        while select.select([self.fd], [], [], wait)[0]:
            try:
                if not os.read(self.fd, 65536):
                    break
            except BlockingIOError:
                break

    def _xfer(self, text, timeout=3.0):
        """Send one line and collect reply up to the '>' prompt. No validation here."""
        if self._port is not None:
            self._drain(0.005)
            self._port.write((text + "\r").encode("ascii"))
            buf = bytearray()
            end = time.time() + timeout
            while time.time() < end:
                chunk = self._port.read()
                if chunk:
                    buf += chunk
                    if buf.endswith(b">"):
                        break
                else:
                    time.sleep(0.01)
            return buf.decode("utf-8", "replace")
        self._drain(0.005)
        os.write(self.fd, (text + "\r").encode("ascii"))
        buf = bytearray()
        end = time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(self.fd, 65536)
                    if chunk:
                        buf += chunk
                        if buf.endswith(b">"):
                            break
                except BlockingIOError:
                    pass
        return buf.decode("utf-8", "replace")

    def cmd(self, text, timeout=3.0):
        validate_readonly_cmd(text)
        return self._xfer(text, timeout)

    def verify_s5m2x_v27(self):
        ver = self.cmd("version", 2.0)
        if "DC-S5M2X" not in ver or "0274" not in ver:
            raise RuntimeError(f"Unexpected camera version:\n{ver}")
        magic = self.read_u32(LINUX_KERNEL_C0 + 0x38)
        if magic != 0x644D5241:
            raise RuntimeError(f"Linux magic mismatch: 0x{magic:08x}")
        comm = self.read_bytes(INIT_COMM_C0, 10)
        if comm != b"swapper/0\x00":
            raise RuntimeError(f"init_task.comm mismatch: {comm!r}")
        return ver.strip()

    def read_bytes(self, addr, length):
        """Read arbitrary aligned or unaligned RAM bytes via bulk dq (read-only)."""
        if length <= 0:
            return b""
        start = addr & ~0xF
        end = (addr + length + 0xF) & ~0xF
        out = bytearray()
        chunk_sz = 0x2000  # 8 KB per dq call (~0.15s)
        cur = start
        while cur < end:
            nxt = min(cur + chunk_sz, end)
            # dq inclusive end aligned to 16B
            last = nxt - 0x10
            text = self.cmd(f"dq {cur:x} {last:x}", timeout=5.0)
            parsed = {}
            for m in LINE_RE.finditer(text):
                a = int(m.group(1), 16)
                parsed[a] = (int(m.group(2), 16), int(m.group(3), 16))
            for a in range(cur, nxt, 0x10):
                if a not in parsed:
                    # retry single line
                    t2 = self.cmd(f"dq {a:x}", timeout=2.0)
                    m2 = LINE_RE.search(t2)
                    if not m2:
                        raise RuntimeError(f"dq missing address 0x{a:x}")
                    parsed[a] = (int(m2.group(2), 16), int(m2.group(3), 16))
                q0, q1 = parsed[a]
                out += struct.pack("<QQ", q0, q1)
            cur = nxt
        off = addr - start
        return bytes(out[off : off + length])

    def read_u64(self, addr):
        return struct.unpack("<Q", self.read_bytes(addr, 8))[0]

    def read_u32(self, addr):
        return struct.unpack("<I", self.read_bytes(addr, 4))[0]


def pa_to_c0(pa):
    if DDR_PA_BASE <= pa < DDR_PA_BASE + LINUX_DDR_SIZE:
        return CPU0_DDR_BASE + (pa - DDR_PA_BASE)
    return None


def lin_to_c0(kva):
    if LINUX_LINEAR_BASE <= kva < LINUX_LINEAR_BASE + LINUX_DDR_SIZE:
        return CPU0_DDR_BASE + (kva - LINUX_LINEAR_BASE)
    return None


def lin_to_pa(kva):
    if LINUX_LINEAR_BASE <= kva < LINUX_LINEAR_BASE + LINUX_DDR_SIZE:
        return DDR_PA_BASE + (kva - LINUX_LINEAR_BASE)
    return None


def kva_to_c0(kva):
    """Map kernel image VA (0xffffff8008080000+) or linear VA (0xffffffc0...) to CPU0 VA."""
    if LINUX_KERNEL_VA <= kva < LINUX_KERNEL_VA + LINUX_KERNEL_SIZE:
        return LINUX_KERNEL_C0 + (kva - LINUX_KERNEL_VA)
    return lin_to_c0(kva)


def walk_pt(hj, pgd_pa, va):
    oa = 0x0000FFFFFFFFF000
    tbl = pgd_pa
    for shift in (30, 21, 12):
        ent = pa_to_c0(tbl + ((va >> shift) & 0x1FF) * 8)
        if not ent:
            return None
        desc = hj.read_u64(ent)
        kind = desc & 3
        if shift == 12:
            return pa_to_c0((desc & oa) | (va & 0xFFF)) if kind == 3 else None
        if kind == 1:
            bm = (1 << shift) - 1
            return pa_to_c0((desc & oa & ~bm) | (va & bm))
        if kind != 3:
            return None
        tbl = desc & oa
    return None


def read_kva_bytes(hj, pgd_pa, va, length):
    """Read bytes from any kernel VA (image, linear, or vmalloc/module), page-safe."""
    if length <= 0:
        return b""
    # Fast contiguous path when the full span lies inside kernel image or linear map
    if LINUX_KERNEL_VA <= va and va + length <= LINUX_KERNEL_VA + LINUX_KERNEL_SIZE:
        return hj.read_bytes(LINUX_KERNEL_C0 + (va - LINUX_KERNEL_VA), length)
    if LINUX_LINEAR_BASE <= va and va + length <= LINUX_LINEAR_BASE + LINUX_DDR_SIZE:
        return hj.read_bytes(CPU0_DDR_BASE + (va - LINUX_LINEAR_BASE), length)
    # Page-by-page translation for vmalloc/module virtual mappings
    out = bytearray()
    rem = length
    cur = va
    while rem > 0:
        page_off = cur & 0xFFF
        step = min(rem, 0x1000 - page_off)
        c0 = walk_pt(hj, pgd_pa, cur)
        if c0 is None:
            return None
        out += hj.read_bytes(c0, step)
        cur += step
        rem -= step
    return bytes(out)


def load_kallsyms(path):
    syms = {}
    with open(path) as f:
        for line in f:
            parts = line.strip().split(" ", 2)
            if len(parts) == 3:
                a, t, n = parts
                syms[n] = (int(a, 16), t)
    return syms


def default_dmesg_syms():
    return {
        "linux_banner": (LINUX_BANNER_VA, "R"),
        "__log_buf": (LOG_BUF_VA, "b"),
        "log_buf_len": (LOG_BUF_LEN_VA, "d"),
        "log_first_idx": (LOG_FIRST_IDX_VA, "b"),
        "log_next_idx": (LOG_NEXT_IDX_VA, "b"),
    }


def resolve_syms(symfile=None):
    if symfile:
        return load_kallsyms(symfile)
    return default_dmesg_syms()


def dump_kallsyms(hj, out_path):
    """Parse Linux 4.19.124 kallsyms directly from live RAM (read-only)."""
    # Offsets from kernel base 0x103880000 (verified live & doc 136):
    # offsets @ 0x829C00 (72706 * 4 = 0x46FF8), names @ 0x870F00, token_table @ 0x947100
    t0 = time.time()
    off_base = LINUX_KERNEL_C0 + 0x829C00
    # Locate kallsyms_relative_base (0xffffff8008080000) and kallsyms_num_syms (around 72706)
    meta = hj.read_bytes(LINUX_KERNEL_C0 + 0x870B00, 0x400)
    rel_pos = meta.find(struct.pack("<Q", LINUX_KERNEL_VA))
    if rel_pos < 0:
        raise RuntimeError("Could not find kallsyms_relative_base near 0x870B00")
    rel_va = LINUX_KERNEL_C0 + 0x870B00 + rel_pos
    num_syms = 0
    for off in range(rel_pos + 8, len(meta) - 4, 8):
        v = struct.unpack_from("<I", meta, off)[0]
        if 50000 < v < 120000:
            num_syms = v
            print(f"kallsyms_num_syms @ 0x{LINUX_KERNEL_C0 + 0x870B00 + off:x} = {num_syms}")
            break
    if not num_syms:
        raise RuntimeError(f"Could not find kallsyms_num_syms; dump={meta[rel_pos:rel_pos+0x120].hex()}")
    print(f"kallsyms_relative_base @ 0x{rel_va:x}, num_syms={num_syms}")

    offsets_raw = hj.read_bytes(off_base, num_syms * 4)
    offsets = struct.unpack(f"<{num_syms}i", offsets_raw)

    # Read names (0x870F00 .. 0x947100) + token_table & token_index (0x947100 .. 0x948000)
    names_raw = hj.read_bytes(LINUX_KERNEL_C0 + 0x870F00, 0x947100 - 0x870F00)
    tok_raw = hj.read_bytes(LINUX_KERNEL_C0 + 0x947100, 0x1000)

    # Parse 256 null-terminated token strings
    tokens = []
    pos = 0
    for _ in range(256):
        end = tok_raw.index(0, pos)
        tokens.append(tok_raw[pos:end].decode("ascii", "replace"))
        pos = end + 1

    # Decode symbols
    syms = []
    pos = 0
    for i in range(num_syms):
        if pos >= len(names_raw):
            break
        nlen = names_raw[pos]
        pos += 1
        s = "".join(tokens[b] for b in names_raw[pos : pos + nlen])
        pos += nlen
        stype = s[0] if s else "?"
        sname = s[1:] if len(s) > 1 else ""
        off = offsets[i]
        addr = (LINUX_KERNEL_VA + off) if off >= 0 else (LINUX_KERNEL_VA - 1 - off)
        syms.append((addr, stype, sname))

    with open(out_path, "w") as f:
        for addr, stype, sname in syms:
            f.write(f"{addr:016x} {stype} {sname}\n")
    print(f"Dumped {len(syms)} symbols to {out_path} in {time.time() - t0:.2f}s")
    return {sname: (addr, stype) for addr, stype, sname in syms}


def read_kernel_banner(hj, syms=None):
    banner_va = syms["linux_banner"][0] if (syms and "linux_banner" in syms) else LINUX_BANNER_VA
    c0 = kva_to_c0(banner_va)
    if c0 is None:
        return ""
    raw = hj.read_bytes(c0, 256)
    return raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()


def read_dmesg(hj, syms=None, quiet=False):
    if syms is None:
        syms = default_dmesg_syms()
    log_buf_va = syms["__log_buf"][0]
    log_next_idx_va = syms["log_next_idx"][0]
    log_first_idx_va = syms["log_first_idx"][0]
    first_idx = hj.read_u32(kva_to_c0(log_first_idx_va))
    next_idx = hj.read_u32(kva_to_c0(log_next_idx_va))
    ring_len = 0x20000
    if "log_buf_len" in syms:
        c0_len = kva_to_c0(syms["log_buf_len"][0])
        if c0_len is not None:
            v = hj.read_u32(c0_len)
            if 0x1000 <= v <= 0x80000:
                ring_len = v
    if not quiet:
        print(
            f"dmesg: __log_buf=0x{log_buf_va:x} len=0x{ring_len:x} "
            f"first={first_idx} next={next_idx}"
        )
    if first_idx == 0 and 0 < next_idx <= ring_len:
        buf_len = next_idx
    else:
        buf_len = ring_len
    raw = hj.read_bytes(kva_to_c0(log_buf_va), buf_len)
    # Linux 4.19 printk_log struct:
    # u64 ts_nsec; u16 len; u16 text_len; u16 dict_len; u8 facility; u8 flags_level;
    idx = first_idx
    lines = []
    seen = 0
    wrapped = False
    while idx != next_idx and seen < 4000 and idx + 16 <= len(raw):
        ts_nsec, rec_len, text_len, _dict_len, _fac, _flvl = struct.unpack_from("<QHHHBB", raw, idx)
        if rec_len == 0:
            if wrapped:
                break
            wrapped = True
            idx = 0
            continue
        if rec_len < 16 or idx + 16 + text_len > len(raw):
            break
        txt = raw[idx + 16 : idx + 16 + text_len].decode("utf-8", "replace")
        lines.append(f"[{ts_nsec / 1e9:9.4f}] {txt}")
        idx += rec_len
        seen += 1
    return lines


def filter_wireless_dmesg(lines):
    return [line for line in lines if WIRELESS_DMESG_RE.search(line)]


def list_modules(hj, max_mods=128):
    """Enumerate loaded Linux modules from MODULES_HEAD_C0 via SWAPPER_PGD_PA (read-only)."""
    cur = hj.read_u64(MODULES_HEAD_C0)
    mods = []
    visited = {MODULES_HEAD_VA}
    while cur and cur not in visited and len(mods) < max_mods:
        visited.add(cur)
        mod_va = cur - MOD_LIST_OFF
        mod_c0 = walk_pt(hj, SWAPPER_PGD_PA, mod_va)
        raw = read_kva_bytes(hj, SWAPPER_PGD_PA, mod_va, MOD_READ_LEN)
        if raw is None or len(raw) < MOD_READ_LEN:
            break
        state = struct.unpack_from("<I", raw, MOD_STATE_OFF)[0]
        nxt = struct.unpack_from("<Q", raw, MOD_LIST_OFF)[0]
        name = raw[MOD_NAME_OFF : MOD_NAME_OFF + MOD_NAME_LEN].split(b"\x00", 1)[0].decode(
            "utf-8", "replace"
        )
        core_base = struct.unpack_from("<Q", raw, MOD_CORE_BASE_OFF)[0]
        core_size = struct.unpack_from("<I", raw, MOD_CORE_SIZE_OFF)[0]
        text_size = struct.unpack_from("<I", raw, MOD_CORE_TEXT_OFF)[0]
        mods.append(
            {
                "name": name,
                "state": state,
                "state_name": MODULE_STATES.get(state, f"UNKNOWN({state})"),
                "mod_va": mod_va,
                "mod_c0": mod_c0,
                "core_base": core_base,
                "core_size": core_size,
                "text_size": text_size,
            }
        )
        cur = nxt
    return mods


def list_procs(hj, include_kthreads=False, max_tasks=512):
    """Enumerate running Linux processes from INIT_TASKS_C0 (read-only)."""
    cur_tasks_va = hj.read_u64(INIT_TASKS_C0)
    procs = []
    total_tasks = 0
    visited = {INIT_TASKS_VA}
    while cur_tasks_va and cur_tasks_va not in visited and total_tasks < max_tasks:
        visited.add(cur_tasks_va)
        task_va = cur_tasks_va - TASK_TASKS_OFF
        raw = read_kva_bytes(hj, SWAPPER_PGD_PA, task_va, TASK_READ_LEN)
        if raw is None or len(raw) < TASK_READ_LEN:
            break
        total_tasks += 1
        nxt_tasks_va = struct.unpack_from("<Q", raw, TASK_TASKS_OFF)[0]
        mm_va = struct.unpack_from("<Q", raw, TASK_MM_OFF)[0]
        pid = struct.unpack_from("<i", raw, TASK_PID_OFF)[0]
        tgid = struct.unpack_from("<i", raw, TASK_TGID_OFF)[0]
        comm = raw[TASK_COMM_OFF : TASK_COMM_OFF + TASK_COMM_LEN].split(b"\x00", 1)[0].decode(
            "utf-8", "replace"
        )
        if mm_va != 0 or include_kthreads:
            pgd_va = 0
            pgd_pa = None
            if mm_va != 0:
                pgd_raw = read_kva_bytes(hj, SWAPPER_PGD_PA, mm_va + MM_PGD_OFF, 8)
                if pgd_raw and len(pgd_raw) == 8:
                    pgd_va = struct.unpack("<Q", pgd_raw)[0]
                    pgd_pa = lin_to_pa(pgd_va)
            procs.append(
                {
                    "pid": pid,
                    "tgid": tgid,
                    "comm": comm,
                    "task_va": task_va,
                    "mm_va": mm_va,
                    "pgd_va": pgd_va,
                    "pgd_pa": pgd_pa,
                }
            )
        cur_tasks_va = nxt_tasks_va
    return procs, total_tasks


def check_rtos_hooks(hj, cave_len=64):
    """Read-only check of WAIT_FNPTR_VA and RTOS_CAVE_VA."""
    wait_val = hj.read_u64(WAIT_FNPTR_VA)
    cave_bytes = hj.read_bytes(RTOS_CAVE_VA, cave_len)
    cave_clean = all(b == 0 for b in cave_bytes)
    return {
        "wait_fnptr_va": WAIT_FNPTR_VA,
        "wait_fnptr_val": wait_val,
        "wait_stock_va": WAIT_STOCK_VA,
        "wait_is_stock": wait_val == WAIT_STOCK_VA,
        "rtos_cave_va": RTOS_CAVE_VA,
        "rtos_cave_len": cave_len,
        "rtos_cave_clean": cave_clean,
        "rtos_cave_head_hex": cave_bytes[:32].hex(),
    }


def collect_status(hj, ver, syms=None):
    banner = read_kernel_banner(hj, syms)
    hooks = check_rtos_hooks(hj)
    dmesg_all = read_dmesg(hj, syms, quiet=True)
    dmesg_wl = filter_wireless_dmesg(dmesg_all)
    mods = list_modules(hj)
    procs, total_tasks = list_procs(hj, include_kthreads=False)
    mod_names = {m["name"] for m in mods}
    proc_names = {p["comm"] for p in procs}
    wireless_summary = {
        "modules_present": sorted(
            mod_names & {"cfg80211", "mac80211", "wlan", "sdhci_milbeaut", "sdd", "btqca", "hci_uart"}
        ),
        "wlan_loaded": "wlan" in mod_names,
        "sdhci_milbeaut_loaded": "sdhci_milbeaut" in mod_names,
        "bt_daemons_running": sorted(
            proc_names & {"bt", "btproperty", "wcnssfilter", "bluetoothd"}
        ),
        "wifi_net_daemons_running": sorted(
            proc_names & {"nwa", "net", "link", "wpa_supplicant", "hostapd", "udhcpd"}
        ),
    }
    return {
        "camera_version": ver.replace("\r\n", " | "),
        "kernel_banner": banner,
        "rtos_hooks": hooks,
        "dmesg_total": len(dmesg_all),
        "dmesg_wireless": dmesg_wl,
        "dmesg_tail": dmesg_all[-80:],
        "modules": mods,
        "procs": procs,
        "total_tasks": total_tasks,
        "wireless_summary": wireless_summary,
    }


def print_modules(mods):
    print(f"Loaded Linux modules ({len(mods)}):")
    print(f"  {'#':>2s}  {'NAME':<18s} {'STATE':<8s} {'MOD_VA':<18s} {'CORE_BASE':<18s} {'SIZE':>8s} {'TEXT':>8s}")
    for i, m in enumerate(mods):
        print(
            f"  {i:2d}  {m['name']:<18s} {m['state_name']:<8s} "
            f"0x{m['mod_va']:016x} 0x{m['core_base']:016x} "
            f"0x{m['core_size']:06x} 0x{m['text_size']:06x}"
        )


def print_procs(procs, total_tasks, include_kthreads=False):
    label = "Linux tasks (all)" if include_kthreads else "Linux user processes"
    print(f"{label} ({len(procs)} shown / {total_tasks} total tasks):")
    print(f"  {'PID':>5s} {'TGID':>5s} {'COMM':<16s} {'TASK_VA':<18s} {'MM_VA':<18s} {'PGD_VA':<18s} {'PGD_PA'}")
    for p in procs:
        pgd_pa_str = f"0x{p['pgd_pa']:x}" if p["pgd_pa"] is not None else "-"
        print(
            f"  {p['pid']:5d} {p['tgid']:5d} {p['comm']:<16s} "
            f"0x{p['task_va']:016x} 0x{p['mm_va']:016x} "
            f"0x{p['pgd_va']:016x} {pgd_pa_str}"
        )


def print_status(snap):
    print("=== CAMERA & KERNEL ===")
    print(f"  Camera : {snap['camera_version']}")
    print(f"  Kernel : {snap['kernel_banner']}")
    print()

    h = snap["rtos_hooks"]
    wait_tag = "STOCK" if h["wait_is_stock"] else "MODIFIED"
    cave_tag = "CLEAN (all-zero)" if h["rtos_cave_clean"] else "NON-ZERO"
    print("=== RTOS HOOK / CAVE CHECK (READ-ONLY) ===")
    print(
        f"  WAIT_FNPTR_VA (0x{h['wait_fnptr_va']:x}) = 0x{h['wait_fnptr_val']:016x} "
        f"(stock=0x{h['wait_stock_va']:016x}) [{wait_tag}]"
    )
    print(
        f"  RTOS_CAVE_VA  (0x{h['rtos_cave_va']:x}, {h['rtos_cave_len']}B) = [{cave_tag}] "
        f"head32={h['rtos_cave_head_hex']}"
    )
    print()

    ws = snap["wireless_summary"]
    print("=== WIRELESS / BT / SDIO SUMMARY ===")
    print(f"  Key modules loaded : {', '.join(ws['modules_present']) or '(none)'}")
    print(f"  wlan.ko loaded     : {ws['wlan_loaded']}")
    print(f"  sdhci_milbeaut     : {ws['sdhci_milbeaut_loaded']}")
    print(f"  BT daemons         : {', '.join(ws['bt_daemons_running']) or '(none)'}")
    print(f"  Net/Wi-Fi daemons  : {', '.join(ws['wifi_net_daemons_running']) or '(none)'}")
    print()

    wl_lines = snap["dmesg_wireless"]
    print(f"=== DMESG WIRELESS / BT / SDIO / UART ({len(wl_lines)} / {snap['dmesg_total']} lines) ===")
    for line in wl_lines:
        print(f"  {line}")
    print()

    print("=== LOADED MODULES ===")
    print_modules(snap["modules"])
    print()

    print("=== USER PROCESSES ===")
    print_procs(snap["procs"], snap["total_tasks"], include_kthreads=False)


def usage():
    print(
        "Usage: hj.py <command> [args]\n"
        "Strictly read-only diagnostic commands:\n"
        "  identity                 Check model and firmware using version only (redacted)\n"
        "  info                     Verify camera identity and print HJ Shell version\n"
        "  modules                  Enumerate loaded Linux modules via MODULES_HEAD_C0 / SWAPPER_PGD_PA\n"
        "  procs [--all]            Enumerate running Linux user processes via INIT_TASKS_C0\n"
        "  status [--json] [syms]   Combined read-only snapshot (kernel, dmesg, modules, procs, RTOS hooks)\n"
        "  dmesg [syms]             Read Linux dmesg ring buffer (last 120 lines)\n"
        "  kallsyms <out_path>      Dump live Linux 4.19.124 kallsyms to file\n"
        "Options:\n"
        "  --dev <path|COMx>        Serial device (default /dev/ttyACM0; on Windows the only USB CDC port)",
        file=sys.stderr,
    )


def _extract_dev(args):
    """Pop --dev <path|COMx> / --dev=<...> from args; returns (dev, remaining args)."""
    dev = "/dev/ttyACM0"
    rest = []
    i = 0
    while i < len(args):
        if args[i] == "--dev" and i + 1 < len(args):
            dev = args[i + 1]
            i += 2
            continue
        if args[i].startswith("--dev="):
            dev = args[i].split("=", 1)[1]
            i += 1
            continue
        rest.append(args[i])
        i += 1
    return dev, rest


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    action = argv[0] if argv else "info"
    args = argv[1:]
    if action in ("-h", "--help", "help"):
        usage()
        return 0
    if action not in ("identity", "info", "modules", "procs", "status", "dmesg", "kallsyms"):
        print(f"Unknown command: {action}", file=sys.stderr)
        usage()
        return 2

    dev, args = _extract_dev(args)
    try:
        shell = HJShell(dev)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    with shell as hj:
        if action == "identity":
            reply = hj.cmd("version", 2.0)
            if not (re.search(r"\bDC-S5M2X\b", reply) and re.search(r"(?<!\d)0274(?!\d)", reply)):
                print("Identity unconfirmed")
                return 1
            print("DC-S5M2X 0274 confirmed")
            return 0
        ver = hj.verify_s5m2x_v27()
        if action == "info":
            print("VERIFIED:", ver.replace("\r\n", " | "))
        elif action == "modules":
            print("VERIFIED:", ver.replace("\r\n", " | "))
            print_modules(list_modules(hj))
        elif action == "procs":
            print("VERIFIED:", ver.replace("\r\n", " | "))
            include_all = "--all" in args
            procs, total = list_procs(hj, include_kthreads=include_all)
            print_procs(procs, total, include_kthreads=include_all)
        elif action == "status":
            as_json = "--json" in args
            pos = [a for a in args if a != "--json"]
            symfile = pos[0] if pos else None
            syms = resolve_syms(symfile)
            snap = collect_status(hj, ver, syms)
            if as_json:
                print(json.dumps(snap, indent=2))
            else:
                print_status(snap)
        elif action == "kallsyms":
            if not args:
                print("kallsyms requires <out_path>", file=sys.stderr)
                return 2
            print("VERIFIED:", ver.replace("\r\n", " | "))
            syms = dump_kallsyms(hj, args[0])
            for k in (
                "linux_banner", "__log_buf", "log_next_idx", "log_first_idx",
                "call_usermodehelper", "call_usermodehelper_exec", "modprobe_path",
                "init_task", "modules", "swapper_pg_dir", "sys_call_table",
            ):
                if k in syms:
                    print(f"  SYM {k:28s} = 0x{syms[k][0]:016x} ({syms[k][1]})")
        elif action == "dmesg":
            print("VERIFIED:", ver.replace("\r\n", " | "))
            symfile = args[0] if args else None
            syms = resolve_syms(symfile)
            lines = read_dmesg(hj, syms)
            print(f"Total dmesg lines: {len(lines)}")
            for l in lines[-120:]:
                print(l)
    return 0


if __name__ == "__main__":
    sys.exit(main())
