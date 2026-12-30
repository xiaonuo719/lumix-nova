"""Temporary single-photo delivery on a trusted local IPv4 network."""

import argparse
import ipaddress
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def serve_photo(host, port, name, data, pin, until):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.jpe?g", name, re.IGNORECASE):
        raise ValueError("仅接受相机 JPEG 文件名")
    page = Path(__file__).with_name("receive.html").read_bytes()
    net = ipaddress.ip_network(host + "/24", strict=False)
    lock = threading.Lock()
    attempts = {}

    class Receive(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body=b"", mime="text/plain"):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", mime)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src blob:; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            if mime == "image/jpeg":
                self.send_header("X-File-Name", name)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            ip = self.client_address[0]
            now = time.monotonic()
            if now >= self.server.until:
                return self.reply(410)
            if self.path == "/":
                return self.reply(200, page, "text/html; charset=utf-8")
            if self.path != "/photo":
                return self.reply(404)
            with lock:
                failures = [t for t in attempts.get(ip, []) if t > now - 60]
                if len(failures) >= 8:
                    status = 429
                elif not secrets.compare_digest(
                    self.headers.get("Authorization", "").encode(),
                    ("Bearer " + pin).encode(),
                ):
                    attempts[ip] = failures + [now]
                    status = 403
                else:
                    status = 200
            if status != 200:
                return self.reply(status)
            self.reply(200, data, "image/jpeg")

    class Local(ThreadingHTTPServer):
        def verify_request(self, request, client_address):
            request.settimeout(30)
            return ipaddress.ip_address(client_address[0]) in net

    srv = Local((host, port), Receive)
    srv.until = until
    return srv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    host = ipaddress.IPv4Address(args.host)
    if not host.is_private or host.is_unspecified:
        parser.error("请用内网网卡地址")
    with args.file.open("rb") as f:
        data = f.read(40 * 1024 * 1024 + 1)
    if not (
        data.startswith(b"\xff\xd8\xff")
        and len(data) <= 40 * 1024 * 1024
        and b"\xff\xd9" in data[-65536:]  # Panasonic JPEG can contain padding after EOI.
    ):
        parser.error("需要完整 JPEG，大小不超过 40 MiB")
    pin = f"{secrets.randbelow(10**12):012d}"
    with serve_photo(
        args.host, args.port, args.file.name, data, pin, time.monotonic() + 1800
    ) as srv:
        print(pin, flush=True)
        srv.timeout = 1
        while time.monotonic() < srv.until:
            srv.handle_request()


if __name__ == "__main__":
    main()
