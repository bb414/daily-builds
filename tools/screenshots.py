"""Take the README screenshots of the app on the bundled sample.

    python tools/build_app.py && python tools/screenshots.py

Needs Playwright for Python and its Chromium.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / 'app' / 'index.html').as_uri()
DOCS = ROOT / 'docs'
TEXT = ('Babička nám v sobotu upekla buchty a večer jsme šli do divadla. '
        'V neděli jedeme vlakem na výlet k rybníku, kde rostou staré duby.')


def view(page, name, tab, height):
    """One view from its contents bar down, at most `height` pixels."""
    page.click('#tab-' + tab)
    shot(page, name, height)


def shot(page, name, height, start='.route'):
    top = page.evaluate("s => document.querySelector(s).getBoundingClientRect().top + window.scrollY", start)
    full = page.evaluate('document.documentElement.scrollHeight')
    page.screenshot(path=str(DOCS / name), full_page=True,
                    clip={'x': 0, 'y': max(0, top), 'width': page.viewport_size['width'], 'height': min(height, full - top)})


def drill_to(page, want):
    """Move the wanted card to the front of a new drill (nothing is answered)."""
    page.click('#tab-drill')
    page.evaluate("""(want) => {
        const p = HacekApp.project, card = p.cards.find(c => c.term === want);
        document.querySelector('#view-drill [data-act=start]').click();
        const q = HacekApp.session.queue;
        q.splice(HacekApp.session.pos + 1, 0, { id: card.id, dir: 'produce', kind: 'review' });
    }""", want)
    page.fill('#answer', '')
    page.press('#answer', 'Enter')
    page.keyboard.press('Enter')


def main():
    DOCS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()

        def fresh(width=1280, height=800):
            ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2, reduced_motion='reduce', accept_downloads=True)
            page = ctx.new_page()
            page.goto(APP)
            page.wait_for_selector('#view-drill [data-act=start]')
            return page

        page = fresh()
        page.screenshot(path=str(DOCS / '01-hero.png'))
        view(page, '02-words-in.png', 'in', 1000)
        view(page, '03-check.png', 'check', 1000)
        view(page, '05-patterns.png', 'patterns', 1100)
        page.click('#tab-in')
        page.fill('#reading-text', TEXT)
        page.click('[data-act=reading-find]')
        shot(page, '07-new-words-from-a-text.png', 1000, '#reading')
        page.click('#tab-out')
        with page.expect_download():
            page.click('[data-act=out-anki]')
        shot(page, '08-take-away.png', 1000)
        page.click('#tab-drill')
        page.select_option('#plan select[name=lang]', 'cs')
        page.click('#plan button[type=submit]')
        shot(page, '06-ready-by-a-date.png', 760, '#plan')

        page = fresh()
        drill_to(page, 'večeře')
        page.fill('#answer', 'vecere')
        page.press('#answer', 'Enter')
        page.evaluate('window.scrollTo(0, 0)')
        page.screenshot(path=str(DOCS / '04-drill-accent-slip.png'))

        phone = fresh(390, 844)
        phone.screenshot(path=str(DOCS / '09-phone-hero.png'))
        drill_to(phone, '哪儿')
        phone.fill('#answer', 'nar2')
        phone.press('#answer', 'Enter')
        phone.evaluate('window.scrollTo(0, 0)')
        phone.screenshot(path=str(DOCS / '10-phone-tone-slip.png'))
        browser.close()
    print('Screenshots written to docs/')


if __name__ == '__main__':
    main()
