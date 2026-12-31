#!/usr/bin/env python3
"""Offline unit tests for strictly read-only stage1/hj.py diagnostics (no camera required)."""
import os
try:
    import pty
    import termios
except ImportError:  # Windows: no pty/termios; pty-backed restore test is skipped
    pty = termios = None
from unittest import mock
import struct
import unittest

import hj


class SerialRestoreTest(unittest.TestCase):
    def test_identity_version_only(self):
        for reply, expected in [("DC-S5M2X 0274", 0), ("DC-S9 0210", 1),
                                ("DC-S5M2X 02740", 1), ("", 1)]:
            with mock.patch.object(hj, "HJShell") as cls, mock.patch("builtins.print") as output:
                camera = cls.return_value.__enter__.return_value
                camera.cmd.return_value = reply + " private-id"
                self.assertEqual(hj.main(["identity"]), expected)
                self.assertEqual(camera.method_calls, [mock.call.cmd("version", 2.0)])
                self.assertNotIn("private-id", str(output.call_args_list))

    @unittest.skipIf(pty is None, "POSIX pty/termios required")
    def test_restore_on_close_and_errors(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        original = termios.tcgetattr(slave)
        for failure in ("none", "init", "session"):
            with self.subTest(failure=failure):
                error = RuntimeError("handshake") if failure == "init" else None
                with mock.patch.object(hj.HJShell, "cmd", side_effect=error):
                    try:
                        with hj.HJShell(os.ttyname(slave)) as shell:
                            self.assertNotEqual(original, termios.tcgetattr(slave))
                            if failure == "session":
                                raise RuntimeError("session")
                    except RuntimeError as exc:
                        self.assertEqual(str(exc), {"init": "handshake", "session": "session"}[failure])
                    else:
                        self.assertEqual(failure, "none")
                        shell.close()
                self.assertEqual(original, termios.tcgetattr(slave))


class FakeHJShell:
    """In-memory mock matching HJShell's read-only interface."""

    def __init__(self):
        self.mem = {}

    def put(self, c0_addr, data):
        for i, b in enumerate(data):
            self.mem[c0_addr + i] = b

    def put_u32(self, c0_addr, val):
        self.put(c0_addr, struct.pack("<I", val))

    def put_u64(self, c0_addr, val):
        self.put(c0_addr, struct.pack("<Q", val))

    def read_bytes(self, addr, length):
        return bytes(self.mem.get(addr + i, 0) for i in range(length))

    def read_u64(self, addr):
        return struct.unpack("<Q", self.read_bytes(addr, 8))[0]

    def read_u32(self, addr):
        return struct.unpack("<I", self.read_bytes(addr, 4))[0]


def map_4k_page(fake, pgd_pa, va, target_pa, l1_pa, l2_pa):
    """Install a 3-level 4 KiB page table mapping va -> target_pa."""
    i0 = (va >> 30) & 0x1FF
    i1 = (va >> 21) & 0x1FF
    i2 = (va >> 12) & 0x1FF
    fake.put_u64(hj.pa_to_c0(pgd_pa + i0 * 8), l1_pa | 3)
    fake.put_u64(hj.pa_to_c0(l1_pa + i1 * 8), l2_pa | 3)
    fake.put_u64(hj.pa_to_c0(l2_pa + i2 * 8), target_pa | 3)


class TestReadOnlyGuards(unittest.TestCase):
    def test_forbidden_prefixes_blocked(self):
        for cmd in (
            "write_ow 0 1",
            "write_fix 0 1",
            "write_adj 0 1",
            "write_exp 0 1",
            "write_temp 0 1",
            "write_rom 0 1",
            "WRITE_OW 0 1",
            "  write_rom foo",
        ):
            with self.assertRaises(ValueError, msg=f"Should block {cmd!r}"):
                hj.validate_readonly_cmd(cmd)

    def test_ram_write_and_chaining_blocked(self):
        for cmd in (
            "eq 11ca38000 0",
            "EQ 11ca38000 1234",
            "ew 11ca38000 0",
            "eh 11ca38000 0",
            "eb 11ca38000 0",
            "ed 11ca38000 0",
            "mw 1000 0",
            "write_custom 1",
            "erase_flash 0",
            "version\neq 1000 0",
            "version\req 1000 0",
            "version; eq 1000 0",
        ):
            with self.assertRaises(ValueError, msg=f"Should block {cmd!r}"):
                hj.validate_readonly_cmd(cmd)

    def test_readonly_commands_allowed(self):
        for cmd in ("", "version", "dq 103880000 1038800f0", "dq 11e797a98"):
            hj.validate_readonly_cmd(cmd)

    def test_hjshell_has_no_write_methods(self):
        write_attrs = [a for a in dir(hj.HJShell) if a.startswith("write")]
        self.assertEqual(write_attrs, [])


class TestDiagnostics(unittest.TestCase):
    def test_list_modules_cross_page_and_cycle_guard(self):
        fake = FakeHJShell()
        # Module 0 straddles a 4 KiB page boundary in vmalloc/module VA space!
        mod0_va = 0xFFFFFF8000C00F80
        mod1_va = 0xFFFFFF8000C10100
        l1_pa = 0x405000000
        l2_pa = 0x405001000
        page0a_pa = 0x405010000  # non-contiguous with page0b_pa!
        page0b_pa = 0x405025000
        page1_pa = 0x405030000

        map_4k_page(fake, hj.SWAPPER_PGD_PA, mod0_va, page0a_pa, l1_pa, l2_pa)
        map_4k_page(fake, hj.SWAPPER_PGD_PA, mod0_va + 0x1000, page0b_pa, l1_pa, l2_pa)
        map_4k_page(fake, hj.SWAPPER_PGD_PA, mod1_va, page1_pa, l1_pa, l2_pa)

        # Link MODULES_HEAD -> mod0.list -> mod1.list -> MODULES_HEAD_VA
        fake.put_u64(hj.MODULES_HEAD_C0, mod0_va + hj.MOD_LIST_OFF)

        # mod0: state/list/name on page0a, core_layout (+0x180 -> +0x100 into page0b) on page0b
        c0_0a = hj.pa_to_c0(page0a_pa) + 0xF80
        fake.put_u32(c0_0a + hj.MOD_STATE_OFF, 0)
        fake.put_u64(c0_0a + hj.MOD_LIST_OFF, mod1_va + hj.MOD_LIST_OFF)
        fake.put(c0_0a + hj.MOD_NAME_OFF, b"cfg80211\x00")
        c0_0b = hj.pa_to_c0(page0b_pa)
        off_in_0b = (0xF80 + hj.MOD_CORE_BASE_OFF) - 0x1000  # 0x100
        fake.put_u64(c0_0b + off_in_0b, 0xFFFFFF8000792000)
        fake.put_u32(c0_0b + off_in_0b + 8, 0x7C000)
        fake.put_u32(c0_0b + off_in_0b + 12, 0x4F000)

        # mod1 on page1
        c0_1 = hj.pa_to_c0(page1_pa) + 0x100
        fake.put_u32(c0_1 + hj.MOD_STATE_OFF, 0)
        fake.put_u64(c0_1 + hj.MOD_LIST_OFF, hj.MODULES_HEAD_VA)
        fake.put(c0_1 + hj.MOD_NAME_OFF, b"mac80211\x00")
        fake.put_u64(c0_1 + hj.MOD_CORE_BASE_OFF, 0xFFFFFF8000826000)
        fake.put_u32(c0_1 + hj.MOD_CORE_SIZE_OFF, 0x7C000)
        fake.put_u32(c0_1 + hj.MOD_CORE_TEXT_OFF, 0x54000)

        mods = hj.list_modules(fake)
        self.assertEqual([m["name"] for m in mods], ["cfg80211", "mac80211"])
        self.assertEqual(mods[0]["core_base"], 0xFFFFFF8000792000)
        self.assertEqual(mods[0]["core_size"], 0x7C000)
        self.assertEqual(mods[0]["text_size"], 0x4F000)
        self.assertEqual(mods[1]["state_name"], "LIVE")

    def test_list_procs_filters_kthreads_and_resolves_pgd(self):
        fake = FakeHJShell()
        t_init_va = 0xFFFFFFC0037AED00
        t_kthr_va = 0xFFFFFFC0037AE040
        t_bt_va = 0xFFFFFFC0092E7140
        mm_init_va = 0xFFFFFFC0099C5AC0
        mm_bt_va = 0xFFFFFFC0091BC000
        pgd_init_va = 0xFFFFFFC0099C6000
        pgd_bt_va = 0xFFFFFFC006811000

        fake.put_u64(hj.INIT_TASKS_C0, t_init_va + hj.TASK_TASKS_OFF)

        # User task: init (pid 1)
        c0 = hj.lin_to_c0(t_init_va)
        fake.put_u64(c0 + hj.TASK_TASKS_OFF, t_kthr_va + hj.TASK_TASKS_OFF)
        fake.put_u64(c0 + hj.TASK_MM_OFF, mm_init_va)
        fake.put_u32(c0 + hj.TASK_PID_OFF, 1)
        fake.put_u32(c0 + hj.TASK_TGID_OFF, 1)
        fake.put(c0 + hj.TASK_COMM_OFF, b"init\x00")
        fake.put_u64(hj.lin_to_c0(mm_init_va) + hj.MM_PGD_OFF, pgd_init_va)

        # Kernel thread: kthreadd (pid 2, mm == 0)
        c0 = hj.lin_to_c0(t_kthr_va)
        fake.put_u64(c0 + hj.TASK_TASKS_OFF, t_bt_va + hj.TASK_TASKS_OFF)
        fake.put_u64(c0 + hj.TASK_MM_OFF, 0)
        fake.put_u32(c0 + hj.TASK_PID_OFF, 2)
        fake.put_u32(c0 + hj.TASK_TGID_OFF, 2)
        fake.put(c0 + hj.TASK_COMM_OFF, b"kthreadd\x00")

        # User task: bt (pid 9812)
        c0 = hj.lin_to_c0(t_bt_va)
        fake.put_u64(c0 + hj.TASK_TASKS_OFF, hj.INIT_TASKS_VA)
        fake.put_u64(c0 + hj.TASK_MM_OFF, mm_bt_va)
        fake.put_u32(c0 + hj.TASK_PID_OFF, 9812)
        fake.put_u32(c0 + hj.TASK_TGID_OFF, 9812)
        fake.put(c0 + hj.TASK_COMM_OFF, b"bt\x00")
        fake.put_u64(hj.lin_to_c0(mm_bt_va) + hj.MM_PGD_OFF, pgd_bt_va)

        user_procs, total = hj.list_procs(fake, include_kthreads=False)
        self.assertEqual(total, 3)
        self.assertEqual([p["comm"] for p in user_procs], ["init", "bt"])
        self.assertEqual(user_procs[0]["pgd_pa"], 0x4099C6000)
        self.assertEqual(user_procs[1]["pgd_pa"], 0x406811000)

        all_tasks, total2 = hj.list_procs(fake, include_kthreads=True)
        self.assertEqual(total2, 3)
        self.assertEqual([p["comm"] for p in all_tasks], ["init", "kthreadd", "bt"])

    def test_dmesg_and_wireless_filter_with_wrap(self):
        fake = FakeHJShell()
        syms = hj.default_dmesg_syms()
        buf_c0 = hj.kva_to_c0(syms["__log_buf"][0])
        ring_len = 0x1000
        fake.put_u32(hj.kva_to_c0(syms["log_buf_len"][0]), ring_len)

        def pack_rec(ts_ns, msg):
            b = msg.encode("utf-8")
            rec_len = (16 + len(b) + 7) & ~7
            hdr = struct.pack("<QHHHBB", ts_ns, rec_len, len(b), 0, 0, 0)
            return hdr + b + b"\x00" * (rec_len - 16 - len(b))

        r1 = pack_rec(27_500_000, "Bluetooth: Core ver 2.22")
        r2 = pack_rec(97_000_000, "Bluetooth: HCI UART driver ver 2.3")
        r3 = pack_rec(100_000_000, "android_work: sent uevent USB_STATE=CONNECTED")
        r4 = pack_rec(3_117_700_000, "v11 sdd attach finish")

        # Simulate wrap: first_idx near end of ring, then zero sentinel, then records at offset 0
        start_off = 0xF80
        fake.put(buf_c0 + start_off, r1)
        fake.put(buf_c0 + start_off + len(r1), b"\x00" * 16)  # wrap marker (rec_len == 0)
        fake.put(buf_c0 + 0, r2 + r3 + r4)
        fake.put_u32(hj.kva_to_c0(syms["log_first_idx"][0]), start_off)
        fake.put_u32(hj.kva_to_c0(syms["log_next_idx"][0]), len(r2) + len(r3) + len(r4))

        lines = hj.read_dmesg(fake, syms, quiet=True)
        self.assertEqual(len(lines), 4)
        wl = hj.filter_wireless_dmesg(lines)
        self.assertEqual(len(wl), 3)
        self.assertTrue(any("Bluetooth: Core" in x for x in wl))
        self.assertTrue(any("HCI UART" in x for x in wl))
        self.assertTrue(any("sdd attach" in x for x in wl))

    def test_rtos_hooks_check(self):
        fake = FakeHJShell()
        fake.put_u64(hj.WAIT_FNPTR_VA, hj.WAIT_STOCK_VA)
        res = hj.check_rtos_hooks(fake)
        self.assertTrue(res["wait_is_stock"])
        self.assertTrue(res["rtos_cave_clean"])

        fake.put_u64(hj.WAIT_FNPTR_VA, hj.RTOS_CAVE_VA)
        fake.put_u32(hj.RTOS_CAVE_VA, 0xD503201F)
        res2 = hj.check_rtos_hooks(fake)
        self.assertFalse(res2["wait_is_stock"])
        self.assertFalse(res2["rtos_cave_clean"])


if __name__ == "__main__":
    unittest.main()
