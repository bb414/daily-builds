"""Take the README screenshots from the built app (headless Chromium via Playwright).

Motion is switched off (reduced motion) so nothing is caught mid-animation.

    python3 tools/screenshots.py
"""
import os
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")


def clip(page, selector, name, height=None):
    el = page.query_selector(selector)
    top, h = el.evaluate("(e) => { const r = e.getBoundingClientRect(); return [r.top + window.scrollY, r.height]; }")
    h = min(h, height or h)
    page.screenshot(path=os.path.join(DOCS, name), clip={"x": 0, "y": max(0, top - 24), "width": 1280, "height": h + 48}, full_page=True)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, reduced_motion="reduce", accept_downloads=True)
        page = ctx.new_page()
        page.goto(URL)
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(DOCS, "01-first-screen.png"))
        page.add_style_tag(content=".platforms{position:static !important}")
        clip(page, "#view-departures", "02-departures-board.png", 1150)
        page.click("#board .board-table tbody tr >> nth=0")
        page.wait_for_timeout(300)
        clip(page, ".detail", "03-programme-checks-and-dates.png", 1100)
        page.click("#tab-referees")
        clip(page, "#view-referees", "04-referees-one-email-each.png", 1450)
        page.click("#tab-statements")
        page.click("#view-statements .result:has(h4:text-is('Harbourline')) .cutplan summary")
        page.wait_for_timeout(200)
        clip(page, "#view-statements .draft:has(.result h4:text-is('Harbourline'))", "05-statement-cut-plan.png", 1250)
        page.click("#tab-arrivals")
        clip(page, "#view-arrivals", "06-arrivals-offers.png", 1000)
        page.click("#tab-pack")
        with page.expect_download():
            page.click("text=Download the calendar")
        page.wait_for_timeout(500)
        clip(page, "#view-pack", "07-take-it-with-you.png", 900)
        ctx.close()
        phone = browser.new_context(**p.devices["iPhone 13"], reduced_motion="reduce")
        page = phone.new_page()
        page.goto(URL)
        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(DOCS, "08-phone-first-screen.png"))
        page.evaluate("window.scrollTo(0, document.querySelector('#views').getBoundingClientRect().top + window.scrollY - 90)")
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(DOCS, "09-phone-board.png"))
        phone.close()
        browser.close()
    print("Screenshots written to docs/")


if __name__ == "__main__":
    main()
