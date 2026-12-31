import contextlib
import io
import os
import select
import threading
import time
import unittest

try:
    import pty
    import termios
    from passive_serial import listen
except ImportError:  # Windows: passive_serial needs termios
    pty = termios = listen = None


@unittest.skipIf(pty is None, "POSIX pty/termios required")
class PassiveSerialTest(unittest.TestCase):
    def test_split_and_silent(self):
        for active in (True, False):
            with self.subTest(active=active):
                master, slave = pty.openpty()
                try:
                    old = termios.tcgetattr(slave)
                    stream = io.StringIO()
                    def send():
                        time.sleep(0.03)
                        os.write(master, b'private-id WLA')
                        time.sleep(0.03)
                        os.write(master, b'N HOSTAPD\n')
                    writer = threading.Thread(target=send)
                    with contextlib.redirect_stdout(stream):
                        if active:
                            writer.start()
                        listen(slave, 0.2)
                    if active:
                        writer.join()
                        self.assertIn("b'wlan'", stream.getvalue())
                        self.assertIn("b'hostapd'", stream.getvalue())
                        self.assertNotIn("private-id", stream.getvalue())
                    else:
                        self.assertIn("bytes=0 keywords=[]", stream.getvalue())
                    self.assertEqual(old, termios.tcgetattr(slave))
                    self.assertFalse(select.select([master], [], [], 0)[0])
                finally:
                    os.close(slave)
                    os.close(master)
