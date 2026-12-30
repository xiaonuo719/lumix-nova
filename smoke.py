from pathlib import Path
from playwright.sync_api import sync_playwright
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json

with TemporaryDirectory() as tmp, sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1100, "height": 780})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(Path("Nova.html").resolve().as_uri())
    page.locator("#grid button").first.click(timeout=4000)
    for _ in range(6):
        page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert page.locator("#page").inner_text() == "2 / 2"
    assert page.locator("#status").inner_text() == "已选 2"

    def download():
        page.click("#send")
        with page.expect_download(timeout=4500) as download:
            page.click("#save")
        return ZipFile(download.value.path())

    with download() as out:
        assert len(out.namelist()) == 2
        jpg = out.read(out.namelist()[0])
    folder = Path(tmp) / "素材"
    for card in ["CARD1", "CARD2"]:
        target = folder / card
        target.mkdir(parents=True)
        (target / "同名.JPG").write_bytes(jpg + card.encode())
        (target / "同名.RW2").write_bytes(b"dummy")
        (target / "a.JPG.part").touch()
    page.locator("#folder").set_input_files(folder)
    page.locator("#source").get_by_text("本机目录").wait_for(timeout=4000)
    assert page.locator("#grid button").count() == 4
    for btn in page.locator("#grid button").all():
        btn.click()
    page.select_option("#type", label="RW2")
    assert "隐藏 2" in page.inner_text("#status")
    with page.expect_download() as manifest:
        page.click("#manifest")
    case = json.loads(manifest.value.path().read_text())["cases"][0]
    assert len(case["selected"]) == 4 and len(case["expected"]) == 2
    with download() as out:
        assert len(out.namelist()) == 2
        for name in out.namelist():
            assert (
                name.endswith(".JPG")
                and out.read(name) == (Path(tmp) / name).read_bytes()
            )
    page.set_viewport_size({"width": 375, "height": 700})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print(
        "Passed: keyboard, paging, selection, folder, filter, ZIP, byte comparison, mobile width"
    )
    b.close()
