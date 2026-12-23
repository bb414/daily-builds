"""Take the README screenshots of the app with Playwright (reduced motion, so
nothing is caught mid-animation). Run from the repository root:

    python tools/screenshots.py
"""

import os
import re
import tempfile
import zipfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


def page_for(browser, width, height):
    ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2, reduced_motion='reduce',
                              timezone_id='Europe/London', accept_downloads=True)
    page = ctx.new_page()
    page.goto(APP)
    page.wait_for_selector('#sheet .memo')
    page.wait_for_timeout(500)
    return page


def main():
    os.makedirs(DOCS, exist_ok=True)
    shot = lambda page, name, **kw: page.screenshot(path=os.path.join(DOCS, name), **kw)  # noqa: E731
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = page_for(b, 1280, 800)
        shot(page, '01-winmail-opened.png')
        page.click('#tab-read')  # brings the view up under the tabs
        page.fill('#q', 'agenda')
        page.wait_for_timeout(300)
        page.locator('#mlist .mrow').nth(2).click()
        page.get_by_role('button', name='Read the whole conversation').click()
        page.wait_for_timeout(400)
        shot(page, '02-conversation.png')
        page.fill('#q', '')
        page.click('#tab-encl')
        page.wait_for_timeout(300)
        shot(page, '03-enclosures.png')
        page.click('#tab-keep')
        page.wait_for_timeout(300)
        shot(page, '04-keep.png')
        with page.expect_download() as dl:
            page.get_by_role('button', name=re.compile('Make the zip')).click()
        page.wait_for_timeout(500)
        page.locator('#done-box .done').screenshot(path=os.path.join(DOCS, '05-kept.png'))
        folder = tempfile.mkdtemp()
        with zipfile.ZipFile(dl.value.path()) as z:
            z.extractall(folder)
        root = os.path.join(folder, os.listdir(folder)[0])
        archive = b.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=2).new_page()
        archive.goto('file://' + os.path.join(root, 'Mail archive.html'))
        archive.fill('#q', 'deposit')
        archive.wait_for_timeout(300)
        archive.locator('#list button').first.click()
        archive.wait_for_timeout(300)
        shot(archive, '06-archive.png')
        page.click('#tab-in')
        page.get_by_role('button', name='Add the awkward samples').click()
        page.wait_for_selector('.why-not.bad')
        page.evaluate('window.scrollTo(0, 0)')  # so the tabs that stay in reach sit in their own place
        page.wait_for_timeout(5000)  # and the last toast has gone
        shot(page, '07-awkward-files.png', full_page=True)
        phone = page_for(b, 390, 844)
        shot(phone, '08-phone.png')
        b.close()


if __name__ == '__main__':
    main()
