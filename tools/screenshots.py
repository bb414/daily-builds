"""Take the README screenshots of the browser app with headless Chromium.

    python tools/screenshots.py

Writes PNG files into docs/. Needs Playwright for Python (and its Chromium).
"""

import os

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")


def save(path):
    """Shrink the PNG to a palette image: the app is flat colour, so this keeps it sharp and small."""
    im = Image.open(path).convert("RGB")
    im = im.quantize(colors=200, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    im.save(path, optimize=True)


def element(page, selector, name, pad=12):
    el = page.locator(selector).first
    el.scroll_into_view_if_needed()
    page.wait_for_timeout(150)
    box = el.bounding_box()
    y = box["y"] + page.evaluate("window.pageYOffset")
    page.screenshot(path=os.path.join(DOCS, name), full_page=True,
                    clip={"x": max(0, box["x"] - pad), "y": max(0, y - pad), "width": box["width"] + 2 * pad, "height": box["height"] + 2 * pad})
    save(os.path.join(DOCS, name))


def region(page, first, last, name, pad=14):
    """From the top of one element to the bottom of another."""
    a = page.locator(first).first.bounding_box()
    b = page.locator(last).first.bounding_box()
    off = page.evaluate("window.pageYOffset")
    x = min(a["x"], b["x"]) - pad
    top = a["y"] + off - pad
    bottom = b["y"] + off + b["height"] + pad
    right = max(a["x"] + a["width"], b["x"] + b["width"]) + pad
    page.screenshot(path=os.path.join(DOCS, name), full_page=True,
                    clip={"x": max(0, x), "y": max(0, top), "width": right - max(0, x), "height": bottom - top})
    save(os.path.join(DOCS, name))


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
        page.goto(APP)
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(DOCS, "01-first-screen.png"))
        save(os.path.join(DOCS, "01-first-screen.png"))
        page.click("#tab-results")
        region(page, "#results-verdict", "#standings", "02-results.png")
        page.click('.standing-row[data-team="t-kestrel-partners"]')
        page.wait_for_timeout(150)
        region(page, "#team-detail", "#method-compare", "03-why-a-team-went-through.png")
        page.click("#tab-draw")
        page.wait_for_timeout(200)
        region(page, "#draw-checks", "#order-of-play", "04-the-draw.png")
        element(page, "#linkage", "05-rooms-linked.png")
        page.click("#tab-scores")
        page.wait_for_timeout(200)
        region(page, "#score-checks", "#score-board", "06-score-sheets.png")
        element(page, "#tendencies", "07-tough-and-lenient-judges.png")
        page.click("#tab-papers")
        page.wait_for_timeout(200)
        element(page, "#papers", "08-take-away.png", pad=16)
        page.click("#tab-results")
        page.wait_for_timeout(200)
        element(page, "#final-results", "09-final.png")
        # a messy export, read and explained
        page.click('[data-act="messy"]')
        page.wait_for_timeout(300)
        region(page, "#import-teams", "#import-judges", "10-messy-export.png")
        browser.close()
        phone = p.chromium.launch()
        ctx = phone.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.goto(APP)
        pg.wait_for_timeout(600)
        pg.screenshot(path=os.path.join(DOCS, "11-phone.png"))
        save(os.path.join(DOCS, "11-phone.png"))
        phone.close()
    print("Wrote screenshots to", DOCS)


if __name__ == "__main__":
    main()
