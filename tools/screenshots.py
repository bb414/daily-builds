"""Take the README screenshots of the app on the bundled sample.

Run from the repository root after `node tools/build.js`:
    python tools/screenshots.py
Needs Playwright for Python and its Chromium. Motion is switched off
(reduced motion is emulated) so nothing is caught mid-animation.
"""
import os

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


def view_shot(page, view, name, height=1500, before=None):
    page.click('.step[data-go="%s"]' % view)
    page.wait_for_timeout(200)
    if before:
        before(page)
        page.wait_for_timeout(200)
    top = page.evaluate("v => document.getElementById(v).getBoundingClientRect().top + window.pageYOffset", view)
    full = page.evaluate("v => document.getElementById(v).offsetHeight", view)
    page.screenshot(path=os.path.join(DOCS, name), full_page=True,
                    clip={'x': 0, 'y': max(0, top - 100), 'width': 1280, 'height': min(full + 120, height)})


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 800}, device_scale_factor=2, reduced_motion='reduce')
        page.goto(APP)
        page.wait_for_selector('#steps .step')
        page.screenshot(path=os.path.join(DOCS, '01-first-screen.png'))
        view_shot(page, 'payslips', '02-payslips.png', 1450)
        view_shot(page, 'check', '03-check.png', 1150,
                  before=lambda pg: (pg.select_option('#slip-pick', pg.evaluate(
                      "Array.from(document.querySelectorAll('#slip-pick option')).find(o => o.textContent.startsWith('24 Jul')).value")),
                      pg.wait_for_timeout(150), pg.click('.line-btn:has-text("Income tax")')))
        view_shot(page, 'hours', '04-hours.png', 2050,
                  before=lambda pg: pg.evaluate("document.querySelectorAll('.hours-job')[0].remove()"))
        view_shot(page, 'year', '05-tax-year.png', 1400)
        view_shot(page, 'takeaway', '06-take-away.png', 1250,
                  before=lambda pg: pg.click('summary:has-text("Read the short version")'))
        phone = browser.new_page(viewport={'width': 390, 'height': 844}, device_scale_factor=2, reduced_motion='reduce')
        phone.goto(APP)
        phone.wait_for_selector('#steps .step')
        phone.screenshot(path=os.path.join(DOCS, '07-phone-first-screen.png'))
        phone.click('.step[data-go="year"]')
        phone.wait_for_timeout(200)
        phone.evaluate("window.scrollTo(0, document.getElementById('year').getBoundingClientRect().top + window.pageYOffset - 90)")
        phone.screenshot(path=os.path.join(DOCS, '08-phone-tax-year.png'))
        browser.close()


if __name__ == '__main__':
    main()
