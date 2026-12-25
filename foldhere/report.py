"""A self-contained HTML report for a batch run: each file, what it became, what to check,
and small pictures of the first sheets when pypdfium2 is installed."""

import base64
import datetime
import html
import io

from .units import js_num

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None

STYLE = """
:root { --cyan: #12a3dc; --magenta: #df0079; --ink: #000; --paper: #fff; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Helvetica Neue", Arial, sans-serif; color: var(--ink); background: var(--cyan); line-height: 1.45; }
header { padding: 28px 32px 20px; color: var(--paper); }
header h1 { margin: 0 0 4px; font-size: 30px; letter-spacing: -0.5px; }
header p { margin: 0; }
main { padding: 0 32px 40px; display: grid; gap: 18px; }
section { background: var(--paper); padding: 18px 22px; border-top: 4px solid var(--ink); }
section.failed { border-top-color: var(--magenta); }
h2 { margin: 0 0 2px; font-size: 19px; word-break: break-all; }
.headline { margin: 0 0 10px; font-weight: bold; }
.failed .headline { color: var(--magenta); }
ul { margin: 6px 0 10px; padding-left: 20px; }
li.fix { color: var(--magenta); font-weight: bold; }
.label { font-size: 12px; text-transform: uppercase; letter-spacing: 1px; margin-top: 10px; }
.outputs { font-family: Arial, sans-serif; font-size: 14px; }
.sheets { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; }
.sheets img { height: 150px; border: 1px solid var(--ink); background: var(--paper); }
.summary { display: inline-block; background: var(--paper); color: var(--ink); padding: 2px 10px; margin-top: 10px; font-weight: bold; }
"""


def thumbnails(pdf_path, limit=4, height=150):
    """Base64 PNG pictures of the first few sheets of a print file (none without pypdfium2)."""
    if pdfium is None:
        return []
    out = []
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
        for i in range(min(limit, len(doc))):
            page = doc[i]
            w, h = page.get_size()
            img = page.render(scale=(height * 2) / h).to_pil().convert('RGB')
            buf = io.BytesIO()
            img.save(buf, 'PNG', optimize=True)
            out.append(base64.b64encode(buf.getvalue()).decode('ascii'))
        doc.close()
    except Exception:
        return out
    return out


def _list(items, cls=lambda _x: ''):
    if not items:
        return ''
    return '<ul>' + ''.join('<li class="%s">%s</li>' % (cls(x), html.escape(text)) for x, text in items) + '</ul>'


def batch_report(results, job, folder):
    """The report page for a list of lay_out_one results."""
    done = [r for r in results if not r['error']]
    parts = ['<!DOCTYPE html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Fold here batch report</title><style>' + STYLE + '</style></head><body>',
             '<header><h1>Fold here batch report</h1><p>' + html.escape(str(folder)) + ', laid out as ' + html.escape(job) + ' on ' +
             datetime.date.today().strftime('%d %B %Y').lstrip('0') + '.</p>',
             '<p class="summary">' + js_num(len(done)) + ' of ' + js_num(len(results)) + ' files laid out</p></header><main>']
    if pdfium is None:
        parts.append('<section><p>Install pypdfium2 to see pictures of the sheets in this report.</p></section>')
    for r in results:
        failed = bool(r['error'])
        parts.append('<section class="%s"><h2>%s</h2>' % ('failed' if failed else 'made', html.escape(r.get('rel') or r['name'])))
        parts.append('<p class="headline">%s</p>' % html.escape(('Could not be laid out: ' + r['error']) if failed else r['headline']))
        if r['notes']:
            parts.append('<div class="label">Found in the file</div>' + _list([(None, n) for n in r['notes']]))
        if r['decisions']:
            parts.append('<div class="label">What was decided</div>' + _list([(None, d['text']) for d in r['decisions']]))
        if r['warnings']:
            parts.append('<div class="label">Worth checking</div>' + _list([(w['level'], w['text']) for w in r['warnings']], lambda level: level))
        if r['outputs']:
            parts.append('<div class="label">Print file</div><p class="outputs">' + '<br>'.join(html.escape(p.name) for p in r['outputs']) + '</p>')
            pictures = thumbnails(r['outputs'][0])
            if pictures:
                parts.append('<div class="sheets">' + ''.join('<img alt="sheet side %d" src="data:image/png;base64,%s">' % (i + 1, b) for i, b in enumerate(pictures)) + '</div>')
        parts.append('</section>')
    parts.append('</main></body></html>')
    return '\n'.join(parts)
