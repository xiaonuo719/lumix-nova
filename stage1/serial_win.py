#!/usr/bin/env python3
"""Win32 COM-port backend for the stage1 serial tools (stdlib only, ctypes).

The camera exposes its HJ Shell as a USB CDC-ACM device (04DA:FFFE), which Windows
binds to a `COMx` port. This module gives HJShell the same non-blocking byte-stream
surface on Windows that termios/select provides on POSIX:

    port = WinSerial("COM5")        # 115200 8N1, raw, DTR/RTS enabled
    port.write(b"version\\r")
    chunk = port.read()             # b"" when nothing is pending
    port.close()

Nothing here opens a network path, touches flash or alters the port's framing after
open. Only the registry key HKLM\\HARDWARE\\DEVICEMAP\\SERIALCOMM is read, to locate a
USB-serial port when --dev is left at its POSIX default.
"""
import ctypes
from ctypes import wintypes

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
PURGE_TXCLEAR = 0x0004
PURGE_RXCLEAR = 0x0008
MAXDWORD = 0xFFFFFFFF
DTR_CONTROL_ENABLE = 1
RTS_CONTROL_ENABLE = 1
NOPARITY = 0
ONESTOPBIT = 0

DEFAULT_BAUD = 115200
WRITE_TIMEOUT_MS = 2000


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("fBinary", ctypes.c_uint32, 1),
        ("fParity", ctypes.c_uint32, 1),
        ("fOutxCtsFlow", ctypes.c_uint32, 1),
        ("fOutxDsrFlow", ctypes.c_uint32, 1),
        ("fDtrControl", ctypes.c_uint32, 2),
        ("fDsrSensitivity", ctypes.c_uint32, 1),
        ("fTXContinueOnXoff", ctypes.c_uint32, 1),
        ("fOutX", ctypes.c_uint32, 1),
        ("fInX", ctypes.c_uint32, 1),
        ("fErrorChar", ctypes.c_uint32, 1),
        ("fNull", ctypes.c_uint32, 1),
        ("fRtsControl", ctypes.c_uint32, 2),
        ("fAbortOnError", ctypes.c_uint32, 1),
        ("fDummy2", ctypes.c_uint32, 17),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
_k32.GetCommState.restype = wintypes.BOOL
_k32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
_k32.SetCommState.restype = wintypes.BOOL
_k32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
_k32.SetCommTimeouts.restype = wintypes.BOOL
_k32.PurgeComm.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.PurgeComm.restype = wintypes.BOOL
_k32.ReadFile.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
_k32.ReadFile.restype = wintypes.BOOL
_k32.WriteFile.argtypes = [
    wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
_k32.WriteFile.restype = wintypes.BOOL


def _valid_handle(handle):
    return handle not in (None, 0, wintypes.HANDLE(-1).value)


def _win_error(what):
    err = ctypes.get_last_error()
    return OSError(f"WinSerial: {what} failed: {ctypes.FormatError(err).strip()} (winerror {err})")


def port_path(dev):
    """Normalize 'COM5' / 'com5' / '\\\\.\\COM5' to the Win32 device path."""
    name = str(dev).strip()
    if name.startswith("\\\\.\\"):
        return name
    if name.lower().startswith("com") and name[3:].isdigit():
        return "\\\\.\\" + name.upper()
    raise ValueError(f"Not a Windows COM port name: {dev!r}")


def list_com_ports():
    """Return [(port, device_path)] from HKLM\\HARDWARE\\DEVICEMAP\\SERIALCOMM."""
    import winreg

    ports = []
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return ports
    with key:
        index = 0
        while True:
            try:
                dev, port, _ = winreg.EnumValue(key, index)
            except OSError:
                break
            ports.append((str(port), str(dev)))
            index += 1
    return ports


def find_usb_cdc_port():
    """Return the single USB CDC-ACM port, or None when zero or several exist."""
    usb = [port for port, dev in list_com_ports() if "usbser" in dev.lower()]
    return usb[0] if len(usb) == 1 else None


def resolve_port(dev=None):
    """Use an explicit COM name, or auto-pick the only USB CDC-ACM port."""
    if dev in (None, "", "/dev/ttyACM0"):
        port = find_usb_cdc_port()
        if port:
            return port
        seen = [p for p, _ in list_com_ports()]
        detail = ", ".join(seen) if seen else "none"
        raise RuntimeError(
            "No unique USB CDC-ACM serial port found "
            f"(serial ports present: {detail}); pass --dev COMx"
        )
    return dev


class WinSerial:
    """Non-blocking 115200 8N1 byte stream over a Win32 COM handle."""

    def __init__(self, name, baud=DEFAULT_BAUD):
        self._path = port_path(name)
        self._handle = None
        handle = _k32.CreateFileW(
            self._path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None
        )
        if not _valid_handle(handle):
            raise OSError(
                f"WinSerial: cannot open {self._path}: "
                f"{ctypes.FormatError(ctypes.get_last_error()).strip()}"
            )
        self._handle = handle
        try:
            self._configure(baud)
        except BaseException:
            self.close()
            raise

    def _configure(self, baud):
        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        if not _k32.GetCommState(self._handle, ctypes.byref(dcb)):
            raise _win_error("GetCommState")
        dcb.BaudRate = baud
        dcb.fBinary = 1
        dcb.fParity = 0
        dcb.fOutxCtsFlow = 0
        dcb.fOutxDsrFlow = 0
        dcb.fDtrControl = DTR_CONTROL_ENABLE
        dcb.fDsrSensitivity = 0
        dcb.fTXContinueOnXoff = 1
        dcb.fOutX = 0
        dcb.fInX = 0
        dcb.fErrorChar = 0
        dcb.fNull = 0
        dcb.fRtsControl = RTS_CONTROL_ENABLE
        dcb.fAbortOnError = 0
        dcb.ByteSize = 8
        dcb.Parity = NOPARITY
        dcb.StopBits = ONESTOPBIT
        if not _k32.SetCommState(self._handle, ctypes.byref(dcb)):
            raise _win_error("SetCommState")
        # MAXDWORD/0/0 makes ReadFile return immediately with whatever is buffered.
        timeouts = COMMTIMEOUTS(MAXDWORD, 0, 0, 0, WRITE_TIMEOUT_MS)
        if not _k32.SetCommTimeouts(self._handle, ctypes.byref(timeouts)):
            raise _win_error("SetCommTimeouts")
        self.purge()

    def purge(self):
        if _valid_handle(self._handle):
            _k32.PurgeComm(self._handle, PURGE_RXCLEAR | PURGE_TXCLEAR)

    def write(self, data):
        if not _valid_handle(self._handle):
            raise OSError("WinSerial: port is closed")
        buf = bytes(data)
        written = 0
        done = wintypes.DWORD(0)
        while written < len(buf):
            chunk = buf[written:]
            if not _k32.WriteFile(self._handle, chunk, len(chunk), ctypes.byref(done), None):
                raise _win_error("WriteFile")
            if done.value == 0:
                raise OSError("WinSerial: WriteFile wrote 0 bytes")
            written += done.value

    def read(self, max_bytes=4096):
        """Return buffered bytes without blocking; b"" when nothing is pending."""
        if not _valid_handle(self._handle):
            raise OSError("WinSerial: port is closed")
        buf = ctypes.create_string_buffer(max_bytes)
        got = wintypes.DWORD(0)
        if not _k32.ReadFile(self._handle, buf, max_bytes, ctypes.byref(got), None):
            raise _win_error("ReadFile")
        return buf.raw[: got.value]

    def close(self):
        handle, self._handle = self._handle, None
        if _valid_handle(handle):
            _k32.CloseHandle(handle)
