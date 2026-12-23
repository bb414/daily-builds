"""Take the pictures of the app in docs/ that the README uses.

    python tools/screenshots.py

Needs Pillow, and Playwright for Python with its Chromium. Motion is switched
off so nothing is caught halfway. docs/8-report.jpg comes from the companion.
"""
import io
import pathlib

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "app" / "index.html").as_uri()
DOCS = ROOT / "docs"


def save(png, name):
    im = Image.open(io.BytesIO(png)).convert("RGB")
    im.resize((2000, round(im.height * 2000 / im.width)), Image.LANCZOS).save(DOCS / name, quality=86, optimize=True)


def ready(page):
    page.goto(APP)
    page.wait_for_selector(".filebar button >> nth=1")
    page.wait_for_selector("#reach.tested")
    page.wait_for_selector("text=Every code has been read back", state="attached")
    page.wait_for_timeout(600)


def main():
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2, reduced_motion="reduce")
        ready(page)
        save(page.screenshot(), "1-make.jpg")
        # Sections are taller than the window: keep the strip at the top out of them.
        page.add_style_tag(content="#top{position:static!important}")
        for part, name in (("test", "2-walk-away.jpg"), ("print", "3-print.jpg"), ("list", "4-list.jpg"), ("read", "5-read.jpg")):
            save(page.locator("#" + part).screenshot(), name)
        page.click(".filebar button:has-text('gala poster')")
        page.wait_for_timeout(600)
        save(page.locator("#read").screenshot(), "6-poster.jpg")
        phone = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce", has_touch=True, is_mobile=True)
        ready(phone)
        shots = []
        for part in ("make", "test", "read"):
            phone.evaluate("id => document.getElementById(id).scrollIntoView()", part)
            phone.wait_for_timeout(500)
            shots.append(Image.open(io.BytesIO(phone.screenshot())).convert("RGB"))
        gap = 60
        wide = Image.new("RGB", (sum(s.width for s in shots) + gap * 4, shots[0].height + gap * 2), "#062b45")
        for i, s in enumerate(shots):
            wide.paste(s, (gap + i * (s.width + gap), gap))
        out = io.BytesIO()
        wide.save(out, "PNG")
        save(out.getvalue(), "7-phone.jpg")
        browser.close()


if __name__ == "__main__":
    main()
