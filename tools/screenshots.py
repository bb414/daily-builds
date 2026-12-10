"""Takes the README screenshots of the app and the companion's report.

Needs Playwright for Python with Chromium. Motion is switched off (reduced
motion) so nothing is caught half way through an animation.

Run from the repository root:  python tools/screenshots.py
"""

import os
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
APP = "file://" + os.path.join(ROOT, "app", "index.html")


def hide_toast(page):
    page.evaluate("document.getElementById('toast').classList.remove('show')")


def view_shot(page, view, name, height=None):
    page.click("#tab-" + view)
    hide_toast(page)
    page.wait_for_timeout(250)
    top = page.evaluate("document.getElementById('steps').getBoundingClientRect().top + window.pageYOffset")
    page.evaluate("window.scrollTo(0, %d)" % top)
    page.wait_for_timeout(150)
    clip = {"x": 0, "y": top, "width": page.viewport_size["width"], "height": height or page.viewport_size["height"]}
    page.screenshot(path=os.path.join(DOCS, name), clip=clip, full_page=True)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2, reduced_motion="reduce")
        page.goto(APP)
        page.wait_for_selector("#view-moved h2")
        page.screenshot(path=os.path.join(DOCS, "01-first-screen.png"))
        view_shot(page, "moved", "02-what-moved.png", 1000)
        view_shot(page, "checks", "03-deal-checks.png", 1000)
        view_shot(page, "forecast", "04-forecast.png", 1000)
        page.click("#tab-forecast")
        section = page.locator("#view-forecast section:has(h3:text('Close dates kept'))")
        section.screenshot(path=os.path.join(DOCS, "05-close-dates-kept.png"))
        view_shot(page, "pack", "06-review-pack.png", 1000)
        page.click("#tab-pack")
        page.locator("#view-pack section:has(h3:text('Agreed at the last review'))").screenshot(path=os.path.join(DOCS, "07-agreed-last-time.png"))
        page.click("#tab-exports")
        page.set_input_files("#filePick", [os.path.join(ROOT, "data", "sample", "messy", "report-2026-11-30.csv"),
                                           os.path.join(ROOT, "data", "sample", "messy", "report-2026-12-07.csv")])
        page.wait_for_selector("#view-moved:not([hidden]) .lede")
        page.click("#tab-exports")
        page.locator('[data-act="map-toggle"]').last.click()
        view_shot(page, "exports", "08-exports-messy-report.png", 1100)
        phone = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce")
        phone.goto(APP)
        phone.wait_for_selector("#view-moved h2")
        phone.screenshot(path=os.path.join(DOCS, "09-phone.png"))
        with tempfile.TemporaryDirectory() as out:
            env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "companion"))
            subprocess.run([sys.executable, "-m", "whatmoved", "history", os.path.join(ROOT, "data", "sample", "weekly"),
                            "--targets", os.path.join(ROOT, "data", "sample", "targets-2026-q4.csv"), "--out", out],
                           check=True, env=env, stdout=subprocess.DEVNULL)
            report = browser.new_page(viewport={"width": 1100, "height": 1100}, device_scale_factor=2)
            report.goto("file://" + os.path.join(out, "report.html"))
            report.wait_for_timeout(300)
            report.screenshot(path=os.path.join(DOCS, "10-companion-history-report.png"))
        browser.close()
    print("wrote screenshots to docs/")


if __name__ == "__main__":
    main()
