"""The batch summary as one HTML page that works anywhere: no scripts, nothing fetched, prints well."""
import base64
from datetime import date
from html import escape
from pathlib import Path

from .core import list_of, page_range, plural, size as say_size
from .typeface import FOLDER

STYLE = '''
:root{--ink:#13302a;--card:#aedbbb;--line:rgba(19,48,42,.26);--wrong:#8f0f34;--tag:#0d4f37;--pen:#ffec6b}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--card);color:var(--ink);font:400 16px/1.5 'Hanken Grotesk',system-ui,sans-serif}
main{max-width:1240px;margin:0 auto;padding:36px clamp(16px,4vw,56px) 72px}
h1,h2,h3{font-family:'Familjen Grotesk',system-ui,sans-serif;line-height:1.15;margin:0;text-wrap:balance}
h1{font-size:clamp(28px,4vw,42px);letter-spacing:-.015em}h2{font-size:23px;margin:44px 0 12px}h3{font-size:19px}
p{margin:0}.lead{margin-top:10px;max-width:46em}
blockquote{margin:22px 0 0;padding:14px 18px;background:#fff;max-width:60em;box-shadow:3px 4px 0 rgba(12,36,30,.3);white-space:pre-line}
.wide{overflow-x:auto;background:#fff;box-shadow:3px 4px 0 rgba(12,36,30,.3)}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:10px 14px;border-top:1px solid var(--line)}
thead th{border:0;font-weight:600;vertical-align:bottom;min-width:7.5em}tbody th{font-weight:600;min-width:11em}
td small,th small{display:block;font-weight:400;font-size:14px}
.gap{color:var(--wrong);font-weight:600}.fine{color:var(--tag);font-weight:600;white-space:nowrap}a{color:inherit;overflow-wrap:anywhere}
.task{display:grid;grid-template-columns:minmax(200px,1fr) 2.4fr;gap:6px 32px;padding:18px 0;border-top:1px solid var(--line)}
.task:last-child{border-bottom:1px solid var(--line)}.task ul{margin:0;padding:0 0 0 1.1em}.task li+li{margin-top:4px}
summary{cursor:pointer;margin-top:10px;font-weight:600;text-decoration:underline;text-underline-offset:3px}
pre{margin:10px 0 0;padding:14px 18px;background:#fff;font:inherit;white-space:pre-wrap}
summary:focus-visible,a:focus-visible{outline:3px solid var(--ink);outline-offset:2px}
footer{margin-top:44px;font-size:14px}
@media(max-width:640px){.task{grid-template-columns:1fr}}
@media print{body{background:#fff}.wide,blockquote{box-shadow:none}details{display:none}.task,tr{break-inside:avoid}}
'''


def fonts():
    """The app's own typefaces, carried inside the page. Without them it falls back to the system's."""
    out = []
    for family, stem, weight in (('Familjen Grotesk', 'familjen-grotesk', 700), ('Hanken Grotesk', 'hanken-grotesk', 400), ('Hanken Grotesk', 'hanken-grotesk', 600)):
        for part, reach in (('latin-ext', 'U+0100-02FF,U+1E00-1EFF'), ('latin', 'U+0000-00FF,U+2000-206F')):
            path = Path(FOLDER) / f'{stem}-{part}-{weight}-normal.woff2'
            if path.exists():
                out.append(f"@font-face{{font-family:'{family}';font-weight:{weight};unicode-range:{reach};src:url(data:font/woff2;base64,{base64.b64encode(path.read_bytes()).decode()})}}")
    return '\n'.join(out)


def cell(person, i, item):
    """One square of the table: where a document is in somebody's pack, or that it is not there."""
    section = next((s for s in person.pack.job['sections'] if s['item'] == i and s['pages']), None) if person.pack else None
    if section is None:
        return '<td>none, optional</td>' if item['optional'] else '<td class="gap">missing</td>'
    check = next((c for c in person.pack.checks if c['kind'] == 'item' and c['from'] == item['from']), {'state': 'met'})
    span = person.pack.result['found'].get(section['id'])
    where = page_range(*span) if span else plural(len(section['pages']), 'page')
    if check['state'] == 'met':
        return f'<td class="fine">{where}</td>'
    return f'<td class="gap">{where}<small>{escape(check["short"])}</small></td>'


def summary(everyone, items, ask_text, headline, gaps, message, out):
    """The whole page. message(person) gives the words to send them, or ''."""
    rows, tasks = [], []
    for p in everyone:
        state, files = p.state(items), p.pack.result.get('files', []) if p.pack else []
        links = ''.join(f'<a href="{escape(s.relative_to(out).as_posix())}">{escape(s.name)}</a><small>{plural(f["pages"], "page")}, {say_size(f["bytes"])}</small>' for s, f in zip(p.saved, files))
        rows.append(f'<tr><th scope="row">{escape(p.name)}<small class="{"fine" if state == "complete" else "gap"}">{state}</small></th>{"".join(cell(p, i, it) for i, it in enumerate(items))}<td>{links or "no pack"}</td></tr>')
        points = [f'Missing: {list_of(p.short(items))}.'] * bool(p.short(items)) + p.wrong() + p.look() + [f'{r["name"]}: {r["problem"]}' for r in p.problems]
        text = message(p)
        if points:
            tasks.append(f'<section class="task"><div><h3>{escape(p.name)}</h3><p>{escape(p.email)}</p></div><div><ul>{"".join(f"<li>{escape(x)}</li>" for x in points)}</ul>'
                        + (f'<details><summary>What to send them</summary><pre>{escape(text)}</pre></details>' if text else '') + '</div></section>')
    heads = ''.join(f'<th scope="col">{escape(it["label"])}<small>{"%d wanted" % it["n"] if it["n"] > 1 else ""}</small></th>' for it in items)
    return f'''<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(headline)}</title><style>{fonts()}{STYLE}</style></head>
<body><main><h1>{escape(headline)}</h1><p class="lead">{escape(gaps)}</p>
{f"<blockquote>{escape(ask_text)}</blockquote>" if ask_text else ""}
<h2>Who has sent what</h2><div class="wide" tabindex="0" role="region" aria-label="Who has sent what"><table><thead><tr><th scope="col">Name</th>{heads}<th scope="col">Pack</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
{f'<h2>What needs doing</h2>{"".join(tasks)}' if tasks else ""}
<footer>Made on {date.today():%d %B %Y} by One PDF, please. Nothing left this computer.</footer></main></body></html>
'''
