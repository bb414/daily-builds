"""Take the README screenshots in docs/ with headless Chromium (Playwright for Python).

Run:  python tools/screenshots.py
"""

import os
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


def section(page, selector, path, pad=12):
    box = page.locator(selector).first.bounding_box()
    box['y'] += page.evaluate('window.scrollY')
    page.screenshot(path=path, full_page=True, clip={'x': max(0, box['x'] - pad), 'y': max(0, box['y'] - pad), 'width': box['width'] + 2 * pad,
                                                     'height': min(box['height'] + 2 * pad, 1500)})


def main():
    os.makedirs(DOCS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 900})
        page.goto(URL)
        page.wait_for_selector('#review-sheet')
        page.wait_for_timeout(1600)  # let the title's pink plate settle into register
        page.screenshot(path=os.path.join(DOCS, '01-first-screen.png'))
        section(page, '#review-sheet', os.path.join(DOCS, '02-weekly-review.png'))
        page.select_option('#rv-week', 'all')
        page.wait_for_timeout(200)
        box = page.locator('section.sheet', has=page.locator('h2', has_text='Where the money came from')).bounding_box()
        box['y'] += page.evaluate('window.scrollY')
        column = page.locator('#view-review').bounding_box()
        page.screenshot(path=os.path.join(DOCS, '03-equity-and-breakdowns.png'), full_page=True,
                        clip={'x': max(0, column['x'] - 12), 'y': box['y'] - 4, 'width': column['width'] + 24, 'height': 1250})
        page.click('#tab-trades')
        page.check('#tr-needs')
        page.click('.trade-row >> nth=1')
        page.wait_for_timeout(200)
        section(page, '.split', os.path.join(DOCS, '04-trade-journal.png'))
        page.click('#tab-days')
        page.click('[data-day="20745"]')
        page.wait_for_timeout(300)
        section(page, '#view-days', os.path.join(DOCS, '05-days-calendar.png'))
        page.click('#tab-fills')
        page.click('details.skipped >> nth=1')
        section(page, '.sources', os.path.join(DOCS, '06-fills-import.png'))
        page.click('#tab-rules')
        section(page, '#view-rules .grid-2', os.path.join(DOCS, '07-rules-and-sizing.png'))
        phone = browser.new_page(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
        phone.goto(URL)
        phone.wait_for_selector('#review-sheet')
        phone.wait_for_timeout(1600)
        phone.screenshot(path=os.path.join(DOCS, '08-phone.png'))
        # The companion's team review, from the sample team folder.
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, os.path.join(ROOT, 'companion', 'round_trips.py'), 'team', os.path.join(ROOT, 'data', 'team'), '--out', tmp],
                           check=True, capture_output=True)
            team = browser.new_page(viewport={'width': 1200, 'height': 900})
            team.goto('file://' + os.path.join(tmp, 'team-review.html'))
            team.screenshot(path=os.path.join(DOCS, '09-team-review.png'))
        browser.close()
    shrink()
    print('Wrote the screenshots to docs/')


def shrink():
    """Store the screenshots as 256-colour PNGs when Pillow is installed: a fraction of the size, no visible change."""
    try:
        from PIL import Image
    except ImportError:
        return
    for name in sorted(os.listdir(DOCS)):
        if name.endswith('.png'):
            path = os.path.join(DOCS, name)
            Image.open(path).convert('RGB').quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG).save(path, optimize=True)


if __name__ == '__main__':
    main()
