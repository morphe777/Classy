"""Renders images/icon.svg (the one source) into the other icons of images/: favicon.ico (16, 32, 48 px),
apple-touch-icon.png (180 px), icon-512.png. Chromium of Playwright, transparent corners.

    uv run python tools/icons/render.py images/icon.svg images
"""

import struct
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

svg, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
sizes = (16, 32, 48, 180, 512)
tmp = out / ".render"
tmp.mkdir(exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for n in sizes:
        pg = b.new_page(viewport={"width": n, "height": n})
        markup = svg.read_text().replace("<svg ", f'<svg width="{n}" height="{n}" style="display:block" ', 1)
        pg.set_content(f'<html><body style="margin:0;background:transparent">{markup}</body></html>')
        pg.screenshot(path=str(tmp / f"icon-{n}.png"), omit_background=True)
    b.close()
pngs = [(n, (tmp / f"icon-{n}.png").read_bytes()) for n in (16, 32, 48)]
head = struct.pack("<HHH", 0, 1, len(pngs))
offset, dirs, data = 6 + 16 * len(pngs), b"", b""
for n, blob in pngs:
    dirs += struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(blob), offset + len(data))
    data += blob
(out / "favicon.ico").write_bytes(head + dirs + data)
(tmp / "icon-180.png").replace(out / "apple-touch-icon.png")
(tmp / "icon-512.png").replace(out / "icon-512.png")
for f in tmp.iterdir():
    f.unlink()
tmp.rmdir()
