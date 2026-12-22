"""Take the README screenshots of the browser app with headless Chromium.

    python tools/screenshots.py

Writes PNG files into docs/. Needs Playwright for Python (and its Chromium) and Pillow.
"""

import os

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")
NO_TOASTS = "#toast { display: none !important; } .tabs { position: static !important; }"


def save(path):
    """Shrink the PNG to a palette image: the app is flat colour, so this keeps it sharp and small."""
    im = Image.open(path).convert("RGB")
    im = im.quantize(colors=200, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    im.save(path, optimize=True)


def shot(page, first, last, name, pad=14):
    """From the top of one element to the bottom of another (or just one element)."""
    page.locator(first).first.scroll_into_view_if_needed()
    page.wait_for_timeout(150)
    a = page.locator(first).first.bounding_box()
    b = page.locator(last).first.bounding_box()
    off = page.evaluate("window.pageYOffset")
    x = max(0, min(a["x"], b["x"]) - pad)
    top = max(0, a["y"] + off - pad)
    bottom = b["y"] + off + b["height"] + pad
    right = max(a["x"] + a["width"], b["x"] + b["width"]) + pad
    path = os.path.join(DOCS, name)
    page.screenshot(path=path, full_page=True, clip={"x": x, "y": top, "width": right - x, "height": bottom - top})
    save(path)


def main():
    os.makedirs(DOCS, exist_ok=True)
    for old in os.listdir(DOCS):
        if old.endswith(".png"):
            os.remove(os.path.join(DOCS, old))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
        page.goto(APP)
        page.add_style_tag(content=NO_TOASTS)
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(DOCS, "01-first-screen.png"))
        save(os.path.join(DOCS, "01-first-screen.png"))
        page.click("#tab-results")
        shot(page, "#results-verdict", "#standings", "02-results.png")
        if not page.locator("#team-detail").count():  # its reasons are already open on the sample
            page.click('.standing-row[data-team="t-kestrel-partners"]')
            page.wait_for_timeout(150)
        shot(page, '.standing-row[data-team="t-kestrel-partners"]', "#team-detail", "03-why-a-team-went-through.png")
        page.click("#tab-draw")
        page.wait_for_timeout(200)
        shot(page, "#draw-checks", "#order-of-play", "04-the-draw.png")
        page.select_option("#day-team-sel", "t-tidewater")
        page.click("#day-team button[type=submit]")
        page.wait_for_timeout(150)
        page.select_option("#day-judge-sel", "j-priya-natarajan")
        page.select_option("#day-judge-what", "absent")
        page.click("#day-judge button[type=submit]")
        page.wait_for_timeout(250)
        shot(page, "#day-of", "#day-of", "05-on-the-day.png")
        page.click("#day-undo")
        page.wait_for_timeout(150)
        page.click("#day-of [data-restore]")
        page.wait_for_timeout(150)
        page.click("#tab-scores")
        page.wait_for_timeout(200)
        shot(page, "#score-checks", "#score-board", "06-score-sheets.png")
        shot(page, "#tendencies", "#tendencies", "07-tough-and-lenient-judges.png")
        page.click("#tab-results")
        page.wait_for_timeout(200)
        page.click("#series-sample")
        page.wait_for_timeout(300)
        shot(page, "#series-card", "#series-card", "08-across-rounds.png")
        shot(page, "#final-results", "#final-results", "09-final.png")
        page.click("#tab-papers")
        page.wait_for_timeout(200)
        shot(page, "#papers", "#papers", "10-take-away.png", pad=16)
        # a ticketing site's export, read and explained
        page.once("dialog", lambda d: d.accept())
        page.click("#new-project")
        page.wait_for_timeout(200)
        page.set_input_files("#file-teams", os.path.join(ROOT, "data", "ticketing-attendees-export.csv"))
        page.wait_for_timeout(300)
        page.click('[data-more="teams"]')
        page.click('details[data-cols="teams"] summary')
        page.wait_for_timeout(200)
        shot(page, "#import-teams", "#import-teams", "11-messy-export.png")
        browser.close()
        phone = p.chromium.launch()
        ctx = phone.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.goto(APP)
        pg.add_style_tag(content=NO_TOASTS)
        pg.wait_for_timeout(600)
        pg.screenshot(path=os.path.join(DOCS, "12-phone.png"))
        save(os.path.join(DOCS, "12-phone.png"))
        pg.click("#tab-results")
        pg.wait_for_timeout(300)
        pg.locator("#standings").scroll_into_view_if_needed()
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(DOCS, "13-phone-standings.png"))
        save(os.path.join(DOCS, "13-phone-standings.png"))
        phone.close()
    print("Wrote screenshots to", DOCS)


if __name__ == "__main__":
    main()
