#!/usr/bin/env python3
"""Offline tests for the Windows COM backend wiring (no camera / no COM port opened)."""
import sys
import unittest
from unittest import mock

import hj
import ramwrite

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import serial_win


class FakePort:
    """Scripted stand-in for serial_win.WinSerial: replies only after a write."""

    def __init__(self, fail_write=False):
        self.written = bytearray()
        self.pending = []
        self.replies = []
        self.closed = False
        self.fail_write = fail_write

    def reply_after_write(self, *chunks):
        self.replies.append(list(chunks))

    def write(self, data):
        if self.fail_write:
            raise OSError("WinSerial: WriteFile failed: simulated")
        self.written += data
        if self.replies:
            self.pending.extend(self.replies.pop(0))

    def read(self, max_bytes=4096):
        return self.pending.pop(0) if self.pending else b""

    def close(self):
        self.closed = True


def _shell(cls, port):
    shell = cls.__new__(cls)
    shell.fd = None
    shell._original = None
    shell._port = port
    return shell


class FakePortFramingTest(unittest.TestCase):
    def test_xfer_sends_line_and_collects_until_prompt(self):
        port = FakePort()
        port.reply_after_write(b"DC-S5M2X 0274\r\n> ")
        shell = _shell(hj.HJShell, port)
        self.assertEqual(shell._xfer("version", 1.0), "DC-S5M2X 0274\r\n> ")
        self.assertEqual(bytes(port.written), b"version\r")

    def test_xfer_waits_for_prompt_across_chunks(self):
        port = FakePort()
        port.reply_after_write(b"1a4f1e80: 1122334455667788 99aabbccddeeff00\r\n", b"1a4f1e90: 0 0\r\n>")
        shell = _shell(hj.HJShell, port)
        reply = shell._xfer("dq 1044f1e80 1044f1e90", 1.0)
        self.assertTrue(reply.endswith(">"))
        self.assertEqual(reply.count("\n"), 2)

    def test_xfer_timeout_returns_partial_reply(self):
        port = FakePort()
        port.reply_after_write(b"partial")
        shell = _shell(hj.HJShell, port)
        self.assertEqual(shell._xfer("version", 0.05), "partial")

    def test_drain_consumes_pending_greeting(self):
        port = FakePort()
        port.pending.extend([b"boot banner\r\n", b"> "])
        _shell(hj.HJShell, port)._drain(0.01)
        self.assertEqual(port.pending, [])

    def test_readonly_guard_still_blocks_writes_before_io(self):
        port = FakePort()
        shell = _shell(hj.HJShell, port)
        for bad in ("eq 100000008 1", "ew 100000008 1", "write_rom 0 1", "dq 1;eq 1"):
            with self.assertRaises(ValueError):
                shell.cmd(bad, 0.1)
        self.assertEqual(bytes(port.written), b"")

    def test_close_closes_port_once(self):
        port = FakePort()
        shell = _shell(hj.HJShell, port)
        with shell:
            pass
        self.assertTrue(port.closed)
        self.assertIsNone(shell._port)
        shell.close()  # idempotent

    def test_ramwrite_eq_batch_counts_prompts(self):
        port = FakePort()
        port.reply_after_write(b">", b">")
        shell = _shell(ramwrite.HJRamShell, port)
        self.assertTrue(shell._eq_batch(["eq 100000008 1", "eq 100000010 2"], 1.0))
        self.assertEqual(bytes(port.written), b"eq 100000008 1\req 100000010 2\r")

    def test_ramwrite_eq_batch_reports_missing_prompt(self):
        port = FakePort()
        port.reply_after_write(b">")
        shell = _shell(ramwrite.HJRamShell, port)
        self.assertFalse(shell._eq_batch(["eq 100000008 1", "eq 100000010 2"], 0.05))


@unittest.skipUnless(WINDOWS, "Win32 serial backend only")
class WinSerialResolveTest(unittest.TestCase):
    def test_single_usb_cdc_port_is_auto_selected(self):
        ports = [("COM3", r"\Device\USBSER000"), ("COM6", r"\Device\BthModem0")]
        with mock.patch.object(serial_win, "list_com_ports", return_value=ports):
            self.assertEqual(serial_win.resolve_port("/dev/ttyACM0"), "COM3")
            self.assertEqual(serial_win.resolve_port(None), "COM3")

    def test_zero_or_ambiguous_usb_ports_require_explicit_dev(self):
        for ports in ([("COM6", r"\Device\BthModem0")], [],
                      [("COM3", r"\Device\USBSER000"), ("COM4", r"\Device\USBSER001")]):
            with mock.patch.object(serial_win, "list_com_ports", return_value=ports):
                with self.assertRaises(RuntimeError) as ctx:
                    serial_win.resolve_port("/dev/ttyACM0")
                self.assertIn("--dev COMx", str(ctx.exception))

    def test_explicit_com_name_passes_through(self):
        self.assertEqual(serial_win.resolve_port("com5"), "com5")

    def test_port_path_normalization(self):
        self.assertEqual(serial_win.port_path("COM5"), r"\\.\COM5")
        self.assertEqual(serial_win.port_path("com12"), r"\\.\COM12")
        self.assertEqual(serial_win.port_path(r"\\.\COM7"), r"\\.\COM7")
        for bad in ("/dev/ttyACM0", "COM", "COMx", "LPT1", ""):
            with self.assertRaises(ValueError):
                serial_win.port_path(bad)

    def test_dcb_layout_matches_win32(self):
        self.assertEqual(serial_win.ctypes.sizeof(serial_win.DCB), 28)
        self.assertEqual(serial_win.ctypes.sizeof(serial_win.COMMTIMEOUTS), 20)

    def test_hjshell_init_uses_win_serial_when_termios_missing(self):
        port = FakePort()
        port.reply_after_write(b">")
        with mock.patch.object(hj, "termios", None), \
                mock.patch.object(serial_win, "resolve_port", return_value="COM5"), \
                mock.patch.object(serial_win, "WinSerial", return_value=port) as win_cls:
            shell = hj.HJShell()
        self.assertIs(shell._port, port)
        win_cls.assert_called_once_with("COM5")
        self.assertEqual(bytes(port.written), b"\r")
        shell.close()
        self.assertTrue(port.closed)

    def test_hjshell_init_closes_port_on_handshake_failure(self):
        port = FakePort(fail_write=True)
        with mock.patch.object(hj, "termios", None), \
                mock.patch.object(serial_win, "resolve_port", return_value="COM5"), \
                mock.patch.object(serial_win, "WinSerial", return_value=port):
            with self.assertRaises(OSError):
                hj.HJShell()
        self.assertTrue(port.closed)


if __name__ == "__main__":
    unittest.main()
