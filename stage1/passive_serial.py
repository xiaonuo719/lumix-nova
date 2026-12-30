"""Count spontaneous camera serial output. No protocol commands or raw log storage."""
import os
import re
import select
import sys
import termios
import time

def listen(fd, duration):
    saved = termios.tcgetattr(fd)
    attrs = termios.tcgetattr(fd)
    attrs[0] = attrs[1] = attrs[3] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[4] = attrs[5] = termios.B115200
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    total = 0
    hits = set()
    tail = b''
    start = time.monotonic()
    print("Listening, read-only", flush=True)
    try:
        while True:
            remaining = duration - (time.monotonic() - start)
            if remaining <= 0:
                break
            if select.select([fd], [], [], min(remaining, 2))[0]:
                data = os.read(fd, 4096)
                if not data:
                    raise EOFError("serial disconnected")
                total += len(data)
                window = tail + data.lower()
                hits.update(re.findall(rb'wlan|wifi|wi-fi|sdhci_milbeaut|hostapd|wpa_supplicant|qca9377|sdio', window))
                tail = window[-32:]
    finally:
        print("seconds=%.1f bytes=%d keywords=%s" % (time.monotonic()-start,total,sorted(hits)), flush=True)
        termios.tcsetattr(fd, termios.TCSANOW, saved)

if __name__ == '__main__':
    duration = int(sys.argv[1])
    if not 1 <= duration <= 180:
        raise ValueError('duration must be 1..180 seconds')
    fd = os.open('/dev/ttyACM0', os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        listen(fd, duration)
    finally:
        os.close(fd)
