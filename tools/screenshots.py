"""Take the README screenshots of the app working through the sample.

    python tools/screenshots.py

Uses Playwright for Python with headless Chromium, with reduced motion emulated
so nothing is caught half-way through an animation. For the long shots of each
step the tab strip, status bar and wallpaper are let go of the screen edges, so they are not
painted over the middle of a picture taller than the window.
"""
import os
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")
UNSTICK = ".lanes, .statusbar { position: static !important; } body { position: relative; } body::before { position: absolute !important; }"


def view_shot(page, tab, name, height, before=None, width=1280):
    page.click("#tab-" + tab)
    page.wait_for_timeout(250)
    if before:
        before(page)
        page.wait_for_timeout(250)
    top = page.evaluate("document.getElementById('lanes').getBoundingClientRect().top + window.scrollY")
    page.screenshot(path=os.path.join(DOCS, name), clip={"x": 0, "y": top, "width": width, "height": height}, full_page=True)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2, reduced_motion="reduce")
        page.goto(URL)
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(DOCS, "01-first-screen.png"))
        page.add_style_tag(content=UNSTICK)
        view_shot(page, "statements", "02-statements.png", 1250)

        def larkspur(pg):
            pg.click("button.chip:has-text('Larkspur')")
        view_shot(page, "matching", "03-matching.png", 1300, larkspur)
        view_shot(page, "year", "04-tax-year.png", 1450)
        sec = page.locator(".section:has(h3:has-text(\"Against your broker\"))")
        sec.scroll_into_view_if_needed()
        sec.screenshot(path=os.path.join(DOCS, "05-broker-figures.png"))
        view_shot(page, "plan", "06-before-5-april.png", 1500)
        view_shot(page, "out", "07-take-it-with-you.png", 1000)
        page.close()

        phone = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce")
        phone.goto(URL)
        phone.wait_for_timeout(600)
        phone.screenshot(path=os.path.join(DOCS, "08-phone-first-screen.png"))
        phone.add_style_tag(content=UNSTICK)
        view_shot(phone, "year", "09-phone-tax-year.png", 1500, width=390)
        phone.close()
        browser.close()
    print("Screenshots written to docs/")


if __name__ == "__main__":
    main()
