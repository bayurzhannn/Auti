"""Optional asset build. Render hand-authored UI symbols with Chrome, without network access."""

from pathlib import Path
import sys
from base64 import b64decode
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
out = root / "illustrations" / "symbols"
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.add_script_tag(content=Path(__file__).with_name("symbols.js").read_text("utf8"))
    for name, svg in page.evaluate("routineSymbols()").items():
        if sys.argv[1:] and not name.startswith(tuple(sys.argv[1:])):
            continue
        data = page.evaluate(
            """async svg=>{
            const image=new Image()
            image.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg)
            await image.decode()
            const canvas=document.createElement('canvas')
            canvas.width=canvas.height=1024
            canvas.getContext('2d').drawImage(image,0,0,1024,1024)
            return canvas.toDataURL('image/jpeg',.96).split(',')[1]
        }""",
            svg,
        )
        (out / (name + ".jpg")).write_bytes(b64decode(data))
    browser.close()
print("Review all exported symbols before updating the approved hashes.")
