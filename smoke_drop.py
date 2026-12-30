import subprocess
import threading
import time

from playwright.sync_api import sync_playwright

from drop import serve_photo

data = subprocess.check_output(
    [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=480x320",
        "-frames:v",
        "1",
        "-c:v",
        "mjpeg",
        "-f",
        "image2pipe",
        "-",
    ]
)
data += b"\x00" * 387
pin = "123456789012"
with (
    serve_photo("127.0.0.1", 0, "sample.JPG", data, pin, time.monotonic() + 60) as srv,
    sync_playwright() as p,
):
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    browser = p.chromium.launch()
    page = browser.new_page(
        viewport={"width": 375, "height": 740}, is_mobile=True, has_touch=True
    )
    page.set_default_timeout(5000)
    base = "http://127.0.0.1:" + str(srv.server_port) + "/"
    for url in [base, base + "#" + pin]:
        page.goto("about:blank")
        page.goto(url)
        if url == base:
            page.fill("input", pin)
            page.tap("button")
        page.locator("img").wait_for(state="visible")
        assert (
            page.locator("img").evaluate(
                "async img=>{await img.decode();return img.naturalWidth}"
            )
            == 480
        )
        assert page.url == base
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        with page.expect_download() as f:
            page.tap("a")
        assert f.value.path().read_bytes() == data
    browser.close()
    srv.shutdown()
print("Mobile Chromium: PIN and fragment, image preview, download bytes passed")
