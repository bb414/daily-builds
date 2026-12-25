"""Take the README screenshots of the app in docs/, with motion turned off so nothing is
caught half way, and print the figures the README quotes so they can be checked.

    python tools/take_screenshots.py

Needs Playwright for Python with Chromium.
"""

import asyncio
import os

from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


async def section(page, selector, name):
    el = await page.query_selector(selector)
    await el.scroll_into_view_if_needed()
    await page.wait_for_timeout(900)
    await el.screenshot(path=os.path.join(DOCS, name), type='jpeg', quality=82)


async def main():
    os.makedirs(DOCS, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={'width': 1280, 'height': 820}, reduced_motion='reduce', device_scale_factor=2, accept_downloads=True)
        await page.goto(APP)
        await page.wait_for_timeout(3500)
        print('booklet:', await page.inner_text('#result'), '|', await page.inner_text('#resultLine'))
        print(await page.inner_text('#found'))
        await page.screenshot(path=os.path.join(DOCS, '1-first-screen.jpg'), type='jpeg', quality=82)
        await section(page, '#pages', '2-pages.jpg')
        await section(page, '#sheets', '3-sheets.jpg')
        async with page.expect_download() as d:
            await page.click('#make')
        await d.value
        await page.wait_for_timeout(600)
        print('made:', await page.inner_text('#made'))
        await section(page, '#printer', '4-printer.jpg')

        await page.evaluate('window.scrollTo(0, 0)')
        await page.click('#jobs input[value=poster]', force=True)
        await page.wait_for_timeout(2500)
        print('poster:', await page.inner_text('#result'), '|', await page.inner_text('#resultLine'))
        await page.screenshot(path=os.path.join(DOCS, '5-poster.jpg'), type='jpeg', quality=82)

        await page.click('#jobs input[value=cards]', force=True)
        await page.wait_for_timeout(1500)
        await page.select_option('#set-recipe', 'r:raffle')
        await page.wait_for_timeout(2500)
        print('tickets:', await page.inner_text('#result'), '|', await page.inner_text('#resultLine'))
        # the first sheets as a person sees them, with the settings column where it sits
        await page.evaluate("window.scrollTo(0, document.querySelector('#sheets').getBoundingClientRect().top + window.scrollY - 10)")
        await page.wait_for_timeout(1500)
        box = await (await page.query_selector('#sheets')).bounding_box()
        await page.screenshot(path=os.path.join(DOCS, '6-tickets.jpg'), type='jpeg', quality=82,
                              clip={'x': box['x'], 'y': 0, 'width': box['width'], 'height': 820})

        await page.evaluate('window.scrollTo(0, 0)')
        await page.click('#jobs input[value=handout]', force=True)
        await page.wait_for_timeout(3000)
        print('handouts:', await page.inner_text('#result'), '|', await page.inner_text('#resultLine'))
        print(await page.inner_text('#found'))
        await page.screenshot(path=os.path.join(DOCS, '7-handouts.jpg'), type='jpeg', quality=82)

        await page.evaluate('window.scrollTo(0, 0)')
        await page.click('#jobs input[value=booklet]', force=True)
        await page.wait_for_timeout(1500)
        await page.select_option('#awkward', 'handbook-locked.pdf')
        await page.wait_for_timeout(3000)
        print('locked:', await page.inner_text('#result'), '|', await page.inner_text('#files'))
        await section(page, '#pages', '8-locked-file.jpg')

        phone = await browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce', device_scale_factor=2)
        await phone.goto(APP)
        await phone.wait_for_timeout(3500)
        await phone.screenshot(path=os.path.join(DOCS, '9-phone.jpg'), type='jpeg', quality=82)
        await browser.close()
    for name in sorted(os.listdir(DOCS)):
        print('docs/' + name, os.path.getsize(os.path.join(DOCS, name)) // 1024, 'KB')


if __name__ == '__main__':
    import sys
    if any(a in ('-h', '--help') for a in sys.argv[1:]):
        print(__doc__)
    else:
        asyncio.run(main())
