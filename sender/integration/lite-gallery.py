"""Test VividGate Lite v1.0-rc1 on two synthetic DCIM trees. No PhotoKit or USB."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[2]
source = root / "dist/vg/client.py"
assert hashlib.sha256(source.read_bytes()).hexdigest() == "be768093e6d43f059b6526bdab42816a24e05da2ae7a647e2e27e3f04c815617"
lite = runpy.run_path(str(source))
cls = lite["S9Controller"]
c = cls.__new__(cls)
c.lock, c._ka_lock, c._dl_lock, c._thumb_cache_lock = [threading.RLock() for _ in range(4)]
c._ka_conn = c._dl_conn = c._sse_sock = None
c._thumb_ev, c._stop = threading.Event(), threading.Event()
c._thumb_q, c._thumb_q_set, c._thumb_cache = [], set(), {}
c._last_entry_ids, c.auto_sync, c.sse_connected = set(), False, False
c.log = lambda *args: None
c._spawn_post_save_probe = lambda: None
shot = threading.Event()
c.trigger_shot_burst = lambda *args: shot.set()


def packets(path):
    return subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_packets", "-show_data_hash", "sha256", "-show_entries", "packet=data_hash",
        "-of", "csv=p=0", str(path)])


def slices(path):
    # MOV concatenation can repeat SPS/PPS headers. Compare the coded picture
    # slices themselves, including every byte of each IDR and non-IDR slice.
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",str(path),
        "-map","0:v:0","-c:v","copy","-bsf:v","h264_mp4toannexb","-f","h264","-"])
    return [n for n in re.split(b"\x00\x00\x00?\x01",raw) if n and (n[0]&31) in (1,5)]


class VerifyPair:
    checked = False
    centered = False

    def save_live_photo(self, jpg, mov, **kwargs):
        # Stop at the PhotoKit boundary. Check both the asset ID and encoded media.
        jpeg = Path(jpg).read_bytes()
        movie = Path(mov).read_bytes()
        uid = re.search(rb"[A-F0-9]{8}-(?:[A-F0-9]{4}-){3}[A-F0-9]{12}", jpeg).group()
        assert uid in movie and b"com.apple.quicktime.still-image-time" in movie
        if self.centered:
            original = slices(video)
            merged = slices(mov)
            after = slices(second)
            # Both encoded segments must be present, in source order.
            assert not set(original).intersection(after)
            split = next(i for i,unit in enumerate(merged) if unit in after)
            assert split > 0 and merged[:split] == original[-split:]
            assert merged[split:] == after[:len(merged)-split]
        else:
            assert packets(mov) == packets(video) != b""
        assert jpeg.split(b"\xff\xda",1)[1] == photo.read_bytes().split(b"\xff\xda",1)[1]
        self.checked = True
        return {}


def fixture(path):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=s=6000x4000", "-frames:v", "1", "-q:v", "2", str(path)], check=True)
    # Synthetic Exif IFD containing a reserved 128-byte MakerNote.
    tiff = b"II" + struct.pack("<HI", 42, 8)
    tiff += struct.pack("<HHHIII", 1, 0x8769, 4, 1, 26, 0)
    tiff += struct.pack("<HHHIII", 1, 0x927C, 7, 128, 44, 0) + bytes(128)
    app1 = b"Exif\0\0" + tiff
    jpeg = path.read_bytes()
    path.write_bytes(jpeg[:2]+b"\xff\xe1"+struct.pack(">H",len(app1)+2)+app1+jpeg[2:])


(root / ".tmp").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=root / ".tmp") as tmp:
    a, b = [Path(tmp) / slot / "DCIM" / "100TEST" for slot in ("a","b")]
    for album in (a,b):
        album.mkdir(parents=True)
    photo, video = a/"P1000001.JPG", a/"P1000001.MOV"
    fixture(photo)
    shutil.copyfile(photo, b/photo.name)
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=640x360:r=24",
                    "-t","2","-c:v","libx264","-g","24",str(video)],check=True)
    cmd = ([os.environ["QEMU"],root/"dist/nova-lite-arm64"] if "QEMU" in os.environ
           else [root/"dist/nova-lite-amd64"])
    with subprocess.Popen([*cmd,"-port","0","-dcim","-pair-stems",a.parent,b.parent],
                          stdout=subprocess.PIPE,text=True) as server:
        try:
            url=urlsplit(server.stdout.readline().strip())
            assert url.hostname=="127.0.0.1" and url.port
            c.host,c.port=url.hostname,url.port
            assert c.refresh_list() and len(c.entries)==2
            live=next(x for x in c.entries if x["kind"]=="live")
            standalone=next(x for x in c.entries if x["kind"]=="photo")
            assert live["photo"]["n"].startswith("C1_") and standalone["name"].startswith("C2_")
            assert c._ka_get("/api/thumb?p="+live["thumb_p"])[0]==200
            c.saver=VerifyPair()
            c._run_live(live,tmp)
            assert c.saver.checked
            print("DUAL_CARD_LIVE_PAIR_PASS")
            worker=threading.Thread(target=c._sse_loop, daemon=True)
            worker.start()
            for _ in range(100):
                if c.sse_connected:
                    break
                time.sleep(.05)
            assert c.sse_connected
            shutil.copyfile(photo,b/"P1000002.JPG")
            assert shot.wait(7) and c.refresh_list() and len(c.entries)==3
            assert len(c.entry_map)==3
            print("SSE_REFRESH_PASS")
        finally:
            c._stop.set()
            for conn in (c._ka_conn,c._dl_conn):
                if conn:
                    conn.close()
            server.terminate()
            server.wait(timeout=5)
        assert server.returncode==0

    # Exercise all modes with explicit synthetic shot records.
    worker.join(5)
    assert not worker.is_alive()
    c._ka_conn = c._dl_conn = None
    second = Path(tmp) / "after.MOV"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=640x360:r=24",
                    "-vf","hflip","-t","2","-c:v","libx264","-g","24",str(second)],check=True)
    records = []
    for mode, fields in (("pastOnly", ["past"]), ("futureOnly", ["future"]),
                         ("centered3", ["past", "future"])):
        still = a / (mode + ".JPG")
        shutil.copyfile(photo, still)
        rec = {"card": 1, "photo": "100TEST/"+still.name}
        for field in fields:
            movie = a / (mode + field + ".MOV")
            shutil.copyfile(second if mode=="centered3" and field=="future" else video, movie)
            rec[field] = "100TEST/"+movie.name
        records.append(rec)
    with subprocess.Popen([*cmd,"-port","0","-dcim","-ledger",a.parent,b.parent],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as server:
        try:
            json.dump(records, server.stdin)
            server.stdin.close()
            url = urlsplit(server.stdout.readline().strip())
            assert url.hostname == "127.0.0.1" and url.port
            c.port = url.port
            assert c.refresh_list()
            groups = [e for e in c.entries if e["kind"] == "live"]
            assert sorted(e["mode"] for e in groups) == ["centered3","futureOnly","pastOnly"]
            for entry in groups:
                c.saver = VerifyPair()
                c.saver.centered = entry["mode"] == "centered3"
                with tempfile.TemporaryDirectory(dir=tmp) as work:
                    c._run_live(entry, work)
                    assert c.saver.checked
                print("LITE_MUX_PASS",entry["mode"])
        finally:
            for conn in (c._ka_conn,c._dl_conn):
                if conn:
                    conn.close()
            server.terminate()
            server.wait(timeout=5)
        assert server.returncode == 0
