"""Assemble the single, self-contained app/index.html from the files in src/ and data/.

The app is one HTML file that works offline when double-clicked, so the fonts (as base64 WOFF2), the stylesheet,
the model, the interface code, the sample projects, the raw sample files and the templates are all written into it.

Run:            python tools/build_app.py
Check only:     python tools/build_app.py --check   (exit 1 if app/index.html is out of date)
"""

import base64
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
DATA = os.path.join(ROOT, 'data')
OUT = os.path.join(ROOT, 'app', 'index.html')

FONTS = [
    ('Gloock', 400, 'gloock-latin-400-normal.woff2'),
    ('Hanken Grotesk', 400, 'hanken-grotesk-latin-400-normal.woff2'),
    ('Hanken Grotesk', 500, 'hanken-grotesk-latin-500-normal.woff2'),
    ('Hanken Grotesk', 700, 'hanken-grotesk-latin-700-normal.woff2'),
    ('DM Mono', 400, 'dm-mono-latin-400-normal.woff2'),
    ('DM Mono', 500, 'dm-mono-latin-500-normal.woff2'),
]

# Files the app carries: the two sample projects, the raw exports behind them (to try the import on) and the templates.
SAMPLES = {
    'projects': {'kettlewick': 'sample-project.json', 'marrowby': 'marrowby-project.json'},
    'files': ['kettlewick-ideas-form.csv', 'kettlewick-shop-workshop.csv', 'kettlewick-ideas-november.csv', 'marrowby-workshop.tsv', 'pilot-order-timelog.csv', 'pilot-order-usage.csv',
              'pilot-replies-timelog.csv', 'pilot-replies-usage.csv',
              'marrowby-estimates/aisha.csv', 'marrowby-estimates/tom.csv', 'marrowby-estimates/mei.csv', 'marrowby-estimates/kacper.csv'],
    'templates': ['templates/ideas-template.csv', 'templates/form-questions.txt', 'templates/time-log-template.csv', 'templates/usage-template.csv',
                  'templates/sales-log-template.csv'],
}


def read(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def font_css():
    rules = ['/* Fonts: Gloock, Hanken Grotesk and DM Mono (Latin subsets), each under the SIL Open Font License 1.1.'
             ' Embedded so the page works offline. Licence text: src/fonts/OFL.txt */']
    for family, weight, name in FONTS:
        with open(os.path.join(SRC, 'fonts', name), 'rb') as f:
            data = base64.b64encode(f.read()).decode('ascii')
        rules.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
                     "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, weight, data))
    return '\n'.join(rules)


def samples_json():
    data = {
        'projects': {k: read(os.path.join(DATA, v)) for k, v in SAMPLES['projects'].items()},
        'files': {name: read(os.path.join(DATA, name)) for name in SAMPLES['files']},
        'templates': {os.path.basename(name): read(os.path.join(DATA, name)) for name in SAMPLES['templates']},
    }
    # Keep "</" out of the script block so the HTML parser cannot end it early; keep the file ASCII-safe for U+2028/9.
    text = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    return text.replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


def build():
    html = read(os.path.join(SRC, 'shell.html'))
    parts = {
        '/*FONTS*/': font_css(),
        '/*STYLE*/': read(os.path.join(SRC, 'style.css')),
        '/*SAMPLES*/': samples_json(),
        '/*MODEL*/': read(os.path.join(SRC, 'model.js')),
        '/*UI*/': read(os.path.join(SRC, 'ui.js')),
    }
    for marker, text in parts.items():
        if html.count(marker) != 1:
            raise SystemExit('The marker %s should appear exactly once in src/shell.html' % marker)
        html = html.replace(marker, text.rstrip('\n'))
    return html


def main():
    html = build()
    if '--check' in sys.argv:
        current = read(OUT) if os.path.exists(OUT) else ''
        if current != html:
            print('app/index.html is out of date: run python tools/build_app.py')
            sys.exit(1)
        print('app/index.html is up to date')
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    print('Wrote %s (%d KB)' % (os.path.relpath(OUT, ROOT), len(html.encode('utf-8')) // 1024))


if __name__ == '__main__':
    main()
