"""Take the README's screenshots from the built app and the companion: python tools/screenshots.py

Motion is switched off first, so nothing is caught half way. Needs Playwright for Python."""
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS, SAMPLES = ROOT / 'docs', ROOT / 'samples'
EXPENSES = 'Please send last month\'s receipts as one PDF, no larger than 400 KB, with a contents page and page numbers. Label each appendix A, B, C. We need: the signed claim form, receipts, and photos of the book you are claiming for.'


def keep(page, name, **kw):
    Image.open(io.BytesIO(page.screenshot(**kw))).convert('RGB').save(DOCS / name, quality=88, subsampling=0, optimize=True)
    print(name, f'{(DOCS / name).stat().st_size:,}')


def settle(page):
    page.wait_for_timeout(500)
    page.wait_for_function("!document.body.classList.contains('working') && !document.querySelector('.file.reading')")
    page.wait_for_timeout(1200)
    page.evaluate("document.getElementById('toast').classList.remove('up')")
    page.wait_for_timeout(250)


def batch(folder):
    """A small society: one member complete, two with something missing."""
    people = {'Tereza Malinová': ['Transcript scan 2026-12-03.pdf', 'IMG_5521.JPG', 'Malinova_CV_final_v3.pdf', 'english-test-result.pdf', 'Reference - Dr Okafor.pdf', 'Reference - J Lindqvist.docx'],
              'Owen Pryce': ['Transcript scan 2026-12-03.pdf', 'Malinova_CV_final_v3.pdf', 'english-test-result.pdf'], 'Amara Nwosu': ['awkward/Everything in one file.pdf', 'awkward/Locked reference (password is sample).pdf']}
    for name, files in people.items():
        (folder / 'in' / name).mkdir(parents=True)
        for f in files:
            shutil.copy(SAMPLES / f, folder / 'in' / name / Path(f).name)
    (folder / 'people.csv').write_text('Name,First name,Application no,Email\nMalinová,Tereza,204417,tereza@example.org\nPryce,Owen,204501,owen@example.org\nNwosu,Amara,204388,amara@example.org\n', 'utf-8')
    subprocess.run([sys.executable, '-m', 'onepdf', 'batch', str(folder / 'in'), '--ask', str(SAMPLES / 'what-they-asked-for.txt'), '--people', str(folder / 'people.csv'), '-o', str(folder / 'out')], cwd=ROOT / 'companion', stdout=subprocess.DEVNULL, check=False)
    return folder / 'out' / 'summary.html'


def main():
    DOCS.mkdir(exist_ok=True)
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        browser = p.chromium.launch()

        def opened(width, height, where=(ROOT / 'app' / 'index.html').as_uri()):
            page = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2, reduced_motion='reduce').new_page()
            page.goto(where)
            return page
        page = opened(1280, 800)
        page.wait_for_selector('body.is-ready', timeout=60000)
        settle(page)
        keep(page, '1-the-ask.jpg')
        page.click('[data-go=pages]')
        settle(page)
        page.click('[data-tile="s1:1"]')
        keep(page, '2-pages.jpg')
        page.click('[data-act=none]')
        page.click('[data-go=marks]')
        settle(page)
        keep(page, '3-numbers.jpg')
        page.click('[data-go=size]')
        settle(page)
        keep(page, '4-size.jpg')
        page.click('[data-go=give]')
        settle(page)
        with page.expect_download():
            page.click('#v-give [data-do=save]')
        settle(page)
        keep(page, '5-hand-in.jpg')
        page.click('[data-go=ask]')
        page.click('#start-own')
        page.fill('#ask-text', EXPENSES)
        page.click('#ask-read')
        page.set_input_files('#picker', [str(SAMPLES / 'awkward' / n) for n in ('Receipts download cut short.pdf', 'Open book.jpg', 'Office scanner claim.tif')])
        settle(page)
        keep(page, '6-your-own-files.jpg', full_page=True)
        phone = opened(390, 844)
        phone.wait_for_selector('body.is-ready', timeout=60000)
        settle(phone)
        keep(phone, '7-phone.jpg')
        summary = opened(1100, 760, batch(Path(tmp)).as_uri())
        summary.wait_for_timeout(400)
        keep(summary, '8-companion-summary.jpg')
        browser.close()


if __name__ == '__main__':
    main()
