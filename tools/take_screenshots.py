"""Takes the README screenshots of the browser app with headless Chromium (Playwright for Python).

    python tools/take_screenshots.py

Motion is switched off (reduced motion) so nothing is caught mid-animation. The pictures go in docs/.
"""

import os
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = "file://" + os.path.join(ROOT, "app", "index.html")
DOCS = os.path.join(ROOT, "docs")


def at_view(page, name, offset=0):
    page.evaluate("SelectionNightApp.show('%s')" % name)
    page.wait_for_timeout(200)
    page.evaluate("(o) => { const v = document.getElementById('v-%s'); window.scrollTo(0, v.getBoundingClientRect().top + window.scrollY - 92 + o); }" % name, offset)
    page.wait_for_timeout(200)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=1, reduced_motion="reduce")
        page.goto(APP)
        page.wait_for_timeout(500)
        shot = lambda name: page.screenshot(path=os.path.join(DOCS, name))
        shot("01-first-screen.png")
        at_view(page, "replies"); shot("02-replies.png")
        at_view(page, "pick", 0); page.click("#sh-0-pos-10"); page.wait_for_timeout(200); shot("03-pick.png"); page.click("[data-action=swap-close]")
        at_view(page, "sheet"); shot("04-team-sheet.png")
        # After the teams have gone out: Tom Hadley drops out ill.
        page.evaluate("SelectionNightApp.show('sheet')")
        page.click("button[data-action=mark-sent]")
        page.wait_for_timeout(200)
        page.evaluate("SelectionNightApp.show('pick')")
        page.select_option("#wd-who", "tom-hadley")
        page.select_option("#wd-why", "ill")
        page.click("button[data-action=withdraw]")
        page.wait_for_timeout(300)
        page.evaluate("document.getElementById('toast').hidden = true")
        page.evaluate("() => { const c = document.getElementById('changes'); window.scrollTo(0, c.getBoundingClientRect().top + window.scrollY - 92); }")
        page.wait_for_timeout(200)
        shot("05-changes-after-sending.png")
        # Changing the sample saves it on this device; clear that to return to the sample.
        page.evaluate("localStorage.clear()")
        page.reload()
        page.wait_for_timeout(400)
        at_view(page, "ahead"); shot("06-weeks-ahead.png")
        at_view(page, "season"); shot("07-season.png")
        page.close()
        phone = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce")
        phone.goto(APP)
        phone.wait_for_timeout(500)
        at_view(phone, "pick", 210)
        phone.screenshot(path=os.path.join(DOCS, "08-phone-pick.png"))
        browser.close()
    print("Screenshots written to docs/")


if __name__ == "__main__":
    main()
