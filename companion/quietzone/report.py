"""The check report as one web page with everything inside it, for reading on a
phone or passing on."""

import io
from datetime import date

from .browser import number_text
from .check import say_distance, say_mm
from .draw import data_uri, escape_xml
from .look import STATES, summary
from .payload import MONTHS

_STYLE = """
:root { --navy: #062b45; --aqua: #8fd8d8; --red: #d7261e; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: var(--navy); font: 17px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
header { background: var(--navy); color: #fff; padding: 28px 20px; }
header > * { max-width: 820px; margin: 0 auto; }
h1 { font-size: 1.7rem; line-height: 1.2; margin: 0 auto 8px; }
h2 { font-size: 1.05rem; margin: 0 0 4px; overflow-wrap: anywhere; }
main { max-width: 860px; margin: 0 auto; padding: 8px 20px 40px; }
article { display: flex; gap: 20px; padding: 22px 0; border-bottom: 2px solid var(--aqua); }
article img { width: 132px; height: auto; align-self: flex-start; border: 1px solid var(--aqua); }
article > div { flex: 1; min-width: 0; }
p { margin: 4px 0; overflow-wrap: anywhere; }
header p { margin: 4px auto; }
.says { white-space: pre-wrap; }
.mark { display: inline-block; padding: 1px 10px; border-radius: 99px; font-size: 0.85rem; font-weight: 600; background: var(--aqua); }
.wrong .mark { background: var(--red); color: #fff; }
ul { margin: 8px 0 0; padding-left: 20px; }
.fix { color: var(--red); font-weight: 600; }
@media (max-width: 520px) { article { flex-direction: column; gap: 12px; } }
@media print { article { break-inside: avoid; } header { color: var(--navy); background: none; } }
"""


def _article(s):
    out = [f'<article class="{"wrong" if s.state == "unread" or s.say("fix") else ""}">']
    if s.picture:
        held = io.BytesIO()
        s.picture.save(held, "PNG", optimize=True)
        out.append(f'<img alt="The code" src="{data_uri(held.getvalue(), "png")}">')
    mark = "To fix" if s.state == "read" and s.wrong else "Fine" if s.state == "read" else STATES[s.state]
    out.append(f'<div><span class="mark">{mark}</span><h2>{escape_xml(s.place)}</h2>')
    if s.does:
        out.append(f"<p>{escape_xml(s.does)}</p>")
    if s.text and s.text not in s.does:
        out.append(f'<p class="says">{escape_xml(s.text)}</p>')
    if s.mm:
        out.append(f"<p>{say_mm(s.mm)} wide, reads easily from {say_distance(s.easy)}.</p>")
    if s.findings:
        items = "".join(f'<li class="{f["level"]}">{escape_xml(f["say"])}</li>' for f in sorted(s.findings, key=lambda f: f["level"] != "fix"))
        out.append(f"<ul>{items}</ul>")
    out.append("</div></article>")
    return "".join(out)


def html_report(sightings, distance=None, today=None):
    today = today or date.today()
    day = f"{number_text(today.day)} {MONTHS[today.month - 1]} {today.year}"
    asked = f" Judged for people {say_distance(distance)} away." if distance else ""
    # What needs doing comes first.
    ordered = sorted(sightings, key=lambda s: (not s.wrong, s.state == "none"))
    return (f'<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>QR code check</title><style>{_STYLE}</style></head><body><header><h1>QR code check</h1><p>{day}. {summary(sightings)}{asked}</p></header>"
            f"<main>{''.join(map(_article, ordered))}</main></body></html>\n")
