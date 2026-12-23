"""Take the README screenshots into docs/ (needs Playwright and Chromium)."""
import pathlib

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
MORE = ROOT / "samples" / "more"


def shot(browser, name, sheet=None, files=(), before=None, width=1280, height=860):
    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2, reduced_motion="reduce")
    page.goto((ROOT / "app" / "index.html").as_uri())
    page.wait_for_function("document.body.dataset.ready === 'true'")
    if files:
        page.set_input_files("#pick-any", [str(f) for f in files])
        page.wait_for_timeout(1200)
    if before:
        before(page)
    page.wait_for_timeout(900)
    page.evaluate("(id) => (id ? document.getElementById(id).scrollIntoView({ behavior: 'instant' }) : scrollTo(0, 0))", sheet)
    page.wait_for_timeout(500)
    page.screenshot(path=str(ROOT / "docs" / name), type="jpeg", quality=82)
    page.close()


def made(page):
    page.click("#make-btn")
    page.wait_for_selector(".done")


with sync_playwright() as p:
    b = p.chromium.launch()
    shot(b, "1-opening.jpg")
    shot(b, "2-letter.jpg", "a1", height=960)
    shot(b, "3-people.jpg", "a2")
    shot(b, "4-proofs.jpg", "a3", height=1040)
    shot(b, "5-take-away.jpg", "a4", before=made, height=960)
    shot(b, "6-subs-reminder.jpg", "a1", [MORE / "rugby-subs-owed.csv", MORE / "subs-reminder.docx"], height=960)
    shot(b, "7-name-badges.jpg", "a1", [MORE / "name-badge.pptx"], height=820)
    shot(b, "8-phone.jpg", "a3", width=390, height=844)
    b.close()
