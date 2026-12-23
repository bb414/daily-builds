"""Put the app together: one self-contained HTML file from the parts in src/, vendor/ and samples/.

    python tools/build_app.py            # builds app/index.html
    python tools/build_app.py --bare     # skips the step that opens it once to fill in the first paint

The second half opens the finished app in headless Chrome, lets it work through the sample, and
writes what it shows on its first screen into the file. That way the result is there the moment the
page opens (and with JavaScript off), and it is a real result, not one typed in by hand.
"""
import base64
import json
import re
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOTS = ('n-ask', 'n-pages', 'n-marks', 'n-size', 'n-give', 'asked', 'brought', 'verdict', 'strip', 'string', 'files')
SAMPLE_ORDER = ('Transcript scan 2026-12-03.pdf', 'IMG_5521.JPG', 'Malinova_CV_final_v3.pdf', 'english-test-result.pdf', 'Reference - Dr Okafor.pdf', 'Reference - J Lindqvist.docx')
AWKWARD = ('Locked reference (password is sample).pdf', 'Receipts download cut short.pdf', 'Office scanner claim.tif', 'Open book.jpg')
FIELDS = {'surname': 'Malinová', 'firstname': 'Tereza', 'id': '204417'}

b64 = lambda data: base64.b64encode(data).decode('ascii')  # noqa: E731
pack = lambda data: b64(zlib.compress(data, 9))  # noqa: E731


def faces():
    """The two open-licence typefaces, embedded so the page needs nothing from the network."""
    out = ['/* Familjen Grotesk and Hanken Grotesk, both under the SIL Open Font License 1.1 */']
    ranges = {'latin': 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD',
              'latin-ext': 'U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+1E00-1E9F,U+1EF2-1EFF,U+20A0-20AB,U+20AD-20C0'}
    for family, slug, weights in (('Familjen Grotesk', 'familjen-grotesk', (500, 700)), ('Hanken Grotesk', 'hanken-grotesk', (400, 600, 700))):
        for w in weights:
            for part, span in ranges.items():
                data = (ROOT / 'vendor/fonts' / f'{slug}-{part}-{w}-normal.woff2').read_bytes()
                out.append(f"@font-face{{font-family:'{family}';font-weight:{w};font-display:block;src:url(data:font/woff2;base64,{b64(data)}) format('woff2');unicode-range:{span}}}")
    return '\n'.join(out)


def model():
    parts = [p.read_text('utf-8') for p in sorted((ROOT / 'src/model').glob('*.js'))]
    return '/* MODEL START */\n' + '\n'.join(parts) + '\n/* MODEL END */'


def sample():
    folder = ROOT / 'samples'
    one = lambda name, path: {'name': name, 'data': b64((path / name).read_bytes())}  # noqa: E731
    return json.dumps({'ask': (folder / 'what-they-asked-for.txt').read_text('utf-8').strip(), 'fields': FIELDS,
                       'files': [one(n, folder) for n in SAMPLE_ORDER], 'awkward': [one(n, folder / 'awkward') for n in AWKWARD]}, ensure_ascii=False)


def assemble(slots):
    read = lambda p: (ROOT / p).read_text('utf-8')  # noqa: E731
    text, bold = ((ROOT / 'vendor/fonts' / f'HankenGrotesk-{n}.ttf').read_bytes() for n in ('text', 'bold'))
    ui = "(() => {\n'use strict';\n" + '\n'.join(p.read_text('utf-8') for p in sorted((ROOT / 'src/ui').glob('*.js'))) + '\n})();'
    fflate = '/* fflate 0.8.2 by Arjun Barrett, MIT License */\n' + read('vendor/fflate.js')
    values = {'FONTS': faces(), 'STYLE': read('src/style.css'), 'FONTDATA': pack(struct.pack('>I', len(text)) + text + bold), 'PDFJS': pack((ROOT / 'vendor/pdf.min.js').read_bytes()),
              'PDFWORKER': pack((ROOT / 'vendor/pdf.worker.min.js').read_bytes()), 'SAMPLE': sample().replace('</', '<\\/'), 'FFLATE': fflate, 'MODEL': model(), 'UI': ui}
    for code in ('FFLATE', 'MODEL', 'UI'):
        if '</script' in values[code].lower():
            raise SystemExit(f'{code} contains a closing script tag')
    html = read('src/index.html').replace('<!doctype html>', '<!doctype html>\n<!-- One PDF, please. Built by tools/build_app.py from src/. Includes pdf.js 3.11.174 (Apache License 2.0)\n     and fflate 0.8.2 (MIT), compressed below; see vendor/ for both licences. -->', 1)
    html = re.sub(r'/\*P:([a-z-]+)\*/', lambda m: slots.get(m.group(1), ''), html)
    return re.sub(r'/\*(FONTS|STYLE|FONTDATA|PDFJS|PDFWORKER|SAMPLE|FFLATE|MODEL|UI)\*/', lambda m: values[m.group(1)], html)


def first_paint(path):
    """Open the app, wait for the sample to finish, and bring back what the first screen says."""
    from playwright.sync_api import sync_playwright
    script = '''async (slots) => {
      const out = {};
      for (const id of slots) {
        const el = document.getElementById(id).cloneNode(true);
        const live = [...document.getElementById(id).querySelectorAll('canvas')];
        [...el.querySelectorAll('canvas')].forEach((c, i) => { const img = document.createElement('img'); const s = document.createElement('canvas'), k = 0.62; s.width = live[i].width * k; s.height = live[i].height * k; s.getContext('2d').drawImage(live[i], 0, 0, s.width, s.height); img.src = s.toDataURL('image/jpeg', 0.6); img.alt = c.getAttribute('aria-label'); c.replaceWith(img); });
        out[id] = el.innerHTML;
      }
      return out;
    }'''
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport={'width': 1280, 'height': 900}, reduced_motion='reduce').new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(path.as_uri())
        page.wait_for_selector('body.is-ready', timeout=90000)
        page.evaluate("document.getElementById('strip').scrollLeft = 900")
        page.wait_for_function("document.querySelectorAll('#strip canvas').length >= document.querySelectorAll('#strip [data-final]').length")
        page.evaluate("document.getElementById('strip').scrollLeft = 0")
        page.wait_for_timeout(400)
        if errors:
            raise SystemExit('The app reported an error while building: ' + errors[0])
        slots = page.evaluate(script, list(SLOTS))
        browser.close()
    return slots


def main():
    out = ROOT / 'app' / 'index.html'
    out.parent.mkdir(exist_ok=True)
    out.write_text(assemble({}), 'utf-8')
    if '--bare' not in sys.argv:
        out.write_text(assemble(first_paint(out)), 'utf-8')
    print(f'{out.relative_to(ROOT)}: {out.stat().st_size:,} bytes')


if __name__ == '__main__':
    main()
