from pathlib import Path

root = Path(__file__).parent
html = (root / "gallery.html").read_text()
for name in ("vendor/fflate.js", "core.js", "gallery.js"):
    code = (root / name).read_text()
    assert "</script" not in code.lower()
    html = html.replace(f'<script src="{name}"></script>', f"<script>{code}</script>")
license_text = (root / "vendor/LICENSE").read_text()
(root / "Nova.html").write_text(
    html + "\n<!-- fflate 0.8.2\n" + license_text + "\n-->\n"
)
