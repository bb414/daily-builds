"""Take the README screenshots of the built app with headless Chromium.

    node tools/build_app.js && python3 tools/screenshots.py

Screenshots are taken with reduced motion, so nothing is caught part-way through an
animation, and saved to docs/ in the order a visitor should see them.
"""
import os

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
DOCS = os.path.join(ROOT, 'docs')


def open_app(browser, width, height):
    ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2,
                              reduced_motion='reduce')
    page = ctx.new_page()
    page.goto(APP)
    page.wait_for_function("document.querySelector('#heroLine').textContent.indexOf('On ') === 0")
    page.wait_for_timeout(800)
    return ctx, page


def view(page, name, top='#rail'):
    page.click('#tab-' + name)
    page.wait_for_timeout(300)
    page.evaluate("document.querySelector('%s').scrollIntoView()" % top)
    page.wait_for_timeout(300)


def main():
    os.makedirs(DOCS, exist_ok=True)
    shots = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx, page = open_app(browser, 1280, 800)
        page.screenshot(path=os.path.join(DOCS, '01-first-screen.png'))
        shots.append('01-first-screen.png')

        view(page, 'shelves')
        cell = page.query_selector('#view-shelves .cell[data-key].tone-rasp')
        if cell:
            cell.click()
            page.wait_for_timeout(200)
        page.evaluate("document.querySelector('#rail').scrollIntoView()")
        page.set_viewport_size({'width': 1280, 'height': 1000})
        page.screenshot(path=os.path.join(DOCS, '02-shelves.png'))
        shots.append('02-shelves.png')

        view(page, 'moves')
        page.screenshot(path=os.path.join(DOCS, '03-moves.png'))
        shots.append('03-moves.png')

        view(page, 'orders')
        page.screenshot(path=os.path.join(DOCS, '04-orders-and-checks.png'))
        shots.append('04-orders-and-checks.png')

        page.click('#view-orders [data-act="why"] >> nth=3')
        page.wait_for_timeout(200)
        page.evaluate("document.querySelector('#docket-0 .docket-body').scrollIntoView()")
        page.evaluate('window.scrollBy(0, -120)')
        page.screenshot(path=os.path.join(DOCS, '05-order-docket.png'))
        shots.append('05-order-docket.png')

        view(page, 'send')
        page.screenshot(path=os.path.join(DOCS, '06-send.png'))
        shots.append('06-send.png')

        view(page, 'delivery')
        page.screenshot(path=os.path.join(DOCS, '07-delivery-check.png'))
        shots.append('07-delivery-check.png')

        view(page, 'files')
        page.screenshot(path=os.path.join(DOCS, '08-files.png'))
        shots.append('08-files.png')
        ctx.close()

        ctx, page = open_app(browser, 390, 844)
        page.screenshot(path=os.path.join(DOCS, '09-phone-first-screen.png'))
        shots.append('09-phone-first-screen.png')
        view(page, 'orders')
        page.screenshot(path=os.path.join(DOCS, '10-phone-orders.png'))
        shots.append('10-phone-orders.png')
        ctx.close()
        browser.close()
    for s in shots:
        print('docs/' + s)


if __name__ == '__main__':
    main()
