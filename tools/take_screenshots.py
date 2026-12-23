"""Take the screenshots in docs/ used by the README.

    python tools/take_screenshots.py

Needs Pillow, and Playwright for Python with its Chromium. Motion is switched off (the
page is captured as someone who asked for reduced motion sees it), so nothing
is caught halfway through moving.
"""

import asyncio
import os

from PIL import Image
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


async def main():
    os.makedirs(DOCS, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={'width': 1280, 'height': 800}, device_scale_factor=2, reduced_motion='reduce')
        await page.goto(APP)
        await page.wait_for_function("document.querySelectorAll('.doc-tab').length >= 5", timeout=60000)
        await page.wait_for_timeout(800)
        await page.screenshot(path=os.path.join(DOCS, '1-opening.png'))
        # Long sections are taller than the window: keep the top strip out of them.
        await page.add_style_tag(content='.top { position: static !important; }')
        await (await page.query_selector('#sending')).screenshot(path=os.path.join(DOCS, '2-what-you-are-sending.png'))
        await (await page.query_selector('#desk')).screenshot(path=os.path.join(DOCS, '3-what-it-says.png'))
        await page.click('.doc-tab >> nth=2')
        await page.wait_for_timeout(500)
        await (await page.query_selector('#desk')).screenshot(path=os.path.join(DOCS, '4-word-letter.png'))
        await page.click('.doc-tab >> nth=0')
        await page.click('.xfile:has-text("reference-letter") > summary')
        await (await page.query_selector('#hiding')).screenshot(path=os.path.join(DOCS, '5-what-the-files-hide.png'))
        await page.click('#sealBtn')
        await page.wait_for_selector('.done-line', timeout=120000)
        await page.wait_for_timeout(600)
        await (await page.query_selector('#sealing')).screenshot(path=os.path.join(DOCS, '6-sealed-and-checked.png'))
        await (await page.query_selector('#checking')).screenshot(path=os.path.join(DOCS, '7-checking-someone-elses.png'))
        phone = await browser.new_page(viewport={'width': 390, 'height': 844}, device_scale_factor=2, reduced_motion='reduce')
        await phone.goto(APP)
        await phone.wait_for_function("document.querySelectorAll('.doc-tab').length >= 5", timeout=60000)
        await phone.wait_for_timeout(800)
        await phone.screenshot(path=os.path.join(DOCS, '8-phone.png'))
        await browser.close()
    # Fewer colours, so the pictures stay small enough for a README.
    for name in sorted(os.listdir(DOCS)):
        path = os.path.join(DOCS, name)
        with Image.open(path) as im:
            small = im.convert('RGB').quantize(200, method=Image.Quantize.MEDIANCUT)
        small.save(path, optimize=True)
    print('screenshots saved in docs/')


if __name__ == '__main__':
    asyncio.run(main())
