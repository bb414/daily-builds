"""Assembles app/index.html, the single self-contained file people double-click.

The app is edited as separate files in src/ (page template, styles, model,
interface) and joined here with the fonts embedded as base64 and the sample
exports embedded as text, so the finished page makes no outside requests.

Run from the repository root:  python tools/build_app.py
"""

import base64
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
SAMPLE = os.path.join(ROOT, "data", "sample")

FONTS = [
    # family, weight, file
    ("Saira Condensed", 600, "saira-condensed-latin-600-normal.woff2"),
    ("Saira Condensed", 700, "saira-condensed-latin-700-normal.woff2"),
    ("Saira Condensed", 800, "saira-condensed-latin-800-normal.woff2"),
    ("Albert Sans", 400, "albert-sans-latin-400-normal.woff2"),
    ("Albert Sans", 600, "albert-sans-latin-600-normal.woff2"),
    ("Albert Sans", 700, "albert-sans-latin-700-normal.woff2"),
    ("Azeret Mono", 500, "azeret-mono-latin-500-normal.woff2"),
]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def font_css():
    rules = ["/* Fonts: Saira Condensed, Albert Sans and Azeret Mono, Latin subsets only, each under the\n"
             "   SIL Open Font License 1.1 (licence texts in src/fonts). Embedded so the app works offline. */"]
    for family, weight, name in FONTS:
        with open(os.path.join(SRC, "fonts", name), "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        rules.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
                     "src:url(data:font/woff2;base64,%s) format('woff2')}" % (family, weight, data))
    return "\n".join(rules)


def sample_js():
    weekly = os.path.join(SAMPLE, "weekly")
    names = sorted(n for n in os.listdir(weekly) if n.endswith(".csv"))[-6:]
    files = []
    for n in names:
        with open(os.path.join(weekly, n), encoding="utf-8") as f:
            files.append({"name": n, "text": f.read()})
    with open(os.path.join(SAMPLE, "targets-2026-q4.csv"), encoding="utf-8") as f:
        files.append({"name": "targets-2026-q4.csv", "text": f.read()})
    with open(os.path.join(SAMPLE, "agreed-2026-11-30.json"), encoding="utf-8") as f:
        agreed = json.load(f)["agreed"]
    payload = json.dumps({"files": files, "agreed": agreed}, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
    return "/* SAMPLE START */\nconst SAMPLE = %s;\n/* SAMPLE END */" % payload


def build():
    html = read(SRC, "template.html")
    parts = {
        "/*@FONTS*/": font_css(),
        "/*@STYLE*/": read(SRC, "style.css"),
        "/*@MODEL*/": read(SRC, "model.js"),
        "/*@SAMPLE*/": sample_js(),
        "/*@APP*/": read(SRC, "app.js"),
    }
    for key, value in parts.items():
        if html.count(key) != 1:
            raise SystemExit("src/template.html must contain %s exactly once" % key)
        html = html.replace(key, value)
    if re.search(r"https?://(?!www\.w3\.org/2000/svg)", re.sub(r"<!--.*?-->", "", html, flags=re.S)):
        found = re.findall(r"https?://[^\s\"')]+", html)
        bad = [u for u in found if not u.startswith("http://www.w3.org/2000/svg")]
        if bad:
            raise SystemExit("the app must not reference outside addresses: %s" % bad[:5])
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    out = os.path.join(ROOT, "app", "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out, len(html)


if __name__ == "__main__":
    path, size = build()
    print("wrote %s (%d KB)" % (os.path.relpath(path, ROOT), size // 1024))
