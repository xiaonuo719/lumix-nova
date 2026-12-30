"""Exercise the local Lite 1.0 client with a synthetic 24 MP image, without iOS or discovery."""
from pathlib import Path
import os
import runpy
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[2]
client = runpy.run_path(str(root / "dist/vg/client.py"))
assert client["APP_VERSION"] == "1.0-rc1"
# Skip the constructor: no UI, account state, updates or background workers.
cls = client["S9Controller"]
c = cls.__new__(cls)
c.lock, c._ka_lock, c._dl_lock, c._thumb_cache_lock = [threading.RLock() for _ in range(4)]
c._ka_conn = c._dl_conn = None
c._thumb_ev = threading.Event()
c._thumb_q, c._thumb_q_set, c._thumb_cache = [], set(), {}
c._last_entry_ids, c.auto_sync = set(), False
c.log = print
(root / ".tmp").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=root / ".tmp") as temp:
    src, dst = Path(temp)/"test.jpg", Path(temp)/"copy.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "nullsrc=s=6000x4000,geq=lum=random(1)*255:cb=128:cr=128",
                    "-frames:v", "1", "-q:v", "2", str(src)], check=True)
    cmd = ([os.environ["QEMU"], root/"dist/nova-lite-arm64"] if "QEMU" in os.environ
           else [root/"dist/nova-lite-amd64"])
    with subprocess.Popen([*cmd,"-port","0",src], stdout=subprocess.PIPE, text=True) as server:
        try:
            url = urlsplit(server.stdout.readline().strip())
            assert url.hostname == "127.0.0.1" and url.port
            c.host, c.port = url.hostname, url.port
            assert c.probe_host(c.host, c.port)["ok"]
            assert c.refresh_list() and len(c.entries) == 1
            entry = c.entries[0]
            assert entry["kind"] == "photo" and entry["size"] == src.stat().st_size
            path = entry["thumb_p"]
            status, thumb, mime = c._ka_get("/api/thumb?p="+path)
            assert status == 200 and mime == "image/jpeg" and thumb.startswith(b"\xff\xd8")
            assert c._download_to_file(path, str(dst), 0, 1) == src.stat().st_size
            assert src.read_bytes() == dst.read_bytes()
            print("LITE_CLIENT_PASS", src.stat().st_size)
        finally:
            for conn in (c._ka_conn, c._dl_conn):
                if conn:
                    conn.close()
            server.terminate()
            server.wait(timeout=5)
        assert server.returncode == 0
