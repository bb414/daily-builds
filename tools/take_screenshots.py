"""Takes the screenshots in docs/ from the app as it opens on the sample.

Needs Playwright for Python with Chromium. Run from the branch folder:
    python3 tools/take_screenshots.py
Motion is switched off (reduced motion), so nothing is caught part way.
"""

import os
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


def to_desk(page):
    """Scrolls so the desk tabs sit at the top of the window."""
    page.evaluate("window.scrollTo(0, document.getElementById('tabs').getBoundingClientRect().top + window.pageYOffset)")
    page.wait_for_timeout(150)


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=2, reduced_motion='reduce', accept_downloads=True)
        page = ctx.new_page()
        page.goto(APP)
        page.wait_for_selector('#c-out .drums')
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(DOCS, '01-first-screen.png'))

        page.click('[data-act="call"][data-i="3"]')
        to_desk(page)
        page.screenshot(path=os.path.join(DOCS, '02-shared-number.png'))

        page.click('#tab-lines')
        page.locator('#line-f3').scroll_into_view_if_needed()
        page.evaluate("window.scrollTo(0, document.getElementById('line-f3').getBoundingClientRect().top + window.pageYOffset - 60)")
        page.wait_for_timeout(150)
        page.screenshot(path=os.path.join(DOCS, '03-lines-in.png'))

        page.click('#tab-everyone')
        page.fill('#ev-search', 'Hartley')
        page.wait_for_timeout(300)
        page.locator('#ev-list [data-act="open-person"]').first.click()
        to_desk(page)
        page.screenshot(path=os.path.join(DOCS, '04-everyone.png'))

        page.click('#tab-put')
        to_desk(page)
        page.screenshot(path=os.path.join(DOCS, '05-put-through.png'))

        with page.expect_download() as dl:
            page.click('[data-act="export"]')
        text = open(dl.value.path(), encoding='utf-8', newline='').read()
        page.evaluate("document.getElementById('through').scrollIntoView({block: 'center'})")
        page.wait_for_timeout(150)
        page.screenshot(path=os.path.join(DOCS, '06-saved-and-read-back.png'))

        cards = text.split('END:VCARD\r\n')
        kept = 'END:VCARD\r\n'.join(c for c in cards if 'FN:Jiří Novák' not in c and 'FN:Ella Brooks' not in c)
        kept = kept.replace('EMAIL;TYPE=INTERNET,HOME:noah.gray@example.net\r\n', '')
        back = os.path.join(tempfile.mkdtemp(), 'exported-from-icloud.vcf')
        with open(back, 'w', encoding='utf-8', newline='') as f:
            f.write(kept)
        page.click('#tab-check')
        page.set_input_files('#check-input', back)
        page.wait_for_selector('.verdict-line')
        to_desk(page)
        page.screenshot(path=os.path.join(DOCS, '07-check-the-move.png'))
        ctx.close()

        phone = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, reduced_motion='reduce')
        page = phone.new_page()
        page.goto(APP)
        page.wait_for_selector('#c-out .drums')
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(DOCS, '08-phone.png'))
        phone.close()
        browser.close()
    print('Wrote the screenshots to docs/')


if __name__ == '__main__':
    main()
