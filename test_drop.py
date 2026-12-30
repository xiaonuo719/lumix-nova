import http.client
import threading
import time
import unittest

from drop import serve_photo


class DropTest(unittest.TestCase):
    def test_access(self):
        data = b"\xff\xd8test\xff\xd9"
        srv = serve_photo(
            "127.0.0.1", 0, "test.JPG", data, "right", time.monotonic() + 30
        )
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def get(path, code=""):
            conn = http.client.HTTPConnection(*srv.server_address, timeout=2)
            conn.request("GET", path, headers={"Authorization": "Bearer " + code})
            res = conn.getresponse()
            body = res.read()
            conn.close()
            self.assertEqual(res.getheader("Cache-Control"), "no-store")
            return res.status, body

        self.assertNotIn(b"test.JPG", get("/")[1])
        self.assertEqual(get("/photo", "bad")[0], 403)
        self.assertEqual(get("/photo")[0], 403)
        self.assertEqual(get("/../etc/passwd", "right")[0], 404)
        self.assertEqual(get("/photo", "right"), (200, data))
        srv.until = 0
        self.assertEqual(get("/photo", "right")[0], 410)
