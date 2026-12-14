"""Assemble the single-file browser app, app/index.html, from the sources in src/.

The app must stay one self-contained file that works offline, so this script inlines
everything: the fonts (as base64 woff2), the stylesheet, the model, the interface code
and the two sample files the browser cannot paint for itself (a HEIC photo and an
animated GIF, made by tools/make_samples.py).

Run from the repository root:  python tools/build_app.py
Use --check to fail (exit 1) if app/index.html is out of date with src/.
"""

import argparse
import base64
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

FONTS = [
    ("Barlow", 400, "barlow-latin-400-normal.woff2"),
    ("Barlow", 500, "barlow-latin-500-normal.woff2"),
    ("Barlow", 600, "barlow-latin-600-normal.woff2"),
    ("Barlow Condensed", 500, "barlow-condensed-latin-500-normal.woff2"),
    ("Barlow Condensed", 600, "barlow-condensed-latin-600-normal.woff2"),
    ("Barlow Condensed", 700, "barlow-condensed-latin-700-normal.woff2"),
]

EMBEDDED = {"heic": "IMG_4188.HEIC", "gif": "celebration.gif"}


def font_css():
    rules = [
        "/* Barlow and Barlow Condensed by The Barlow Project Authors, SIL Open Font License 1.1",
        "   (src/fonts/OFL.txt). Latin subsets only, embedded so the page needs no network. */",
    ]
    for family, weight, file in FONTS:
        data = base64.b64encode((SRC / "fonts" / file).read_bytes()).decode("ascii")
        rules.append(
            "@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
            "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, weight, data)
        )
    return "\n".join(rules)


def model_js():
    parts = sorted((SRC / "model").glob("*.js"))
    body = "\n".join(p.read_text(encoding="utf-8") for p in parts)
    return (
        "/* MODEL START */\n(function (root) {\n'use strict';\n"
        + body
        + "\n})(typeof window !== 'undefined' ? window : globalThis);\n/* MODEL END */"
    )


def ui_js():
    parts = sorted((SRC / "ui").glob("*.js"))
    return "\n".join(p.read_text(encoding="utf-8") for p in parts)


def embedded_json():
    out = {}
    for key, name in EMBEDDED.items():
        path = ROOT / "samples" / name
        out[key] = base64.b64encode(path.read_bytes()).decode("ascii") if path.exists() else ""
    return json.dumps(out)


def build():
    template = (SRC / "index.template.html").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8")
    html = (
        template.replace("/*{{FONTS}}*/", font_css())
        .replace("/*{{STYLE}}*/", css)
        .replace("/*{{MODEL}}*/", model_js())
        .replace("/*{{UI}}*/", ui_js())
        .replace("{{EMBEDDED}}", embedded_json())
    )
    return html


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if app/index.html is stale")
    args = ap.parse_args()
    html = build()
    target = ROOT / "app" / "index.html"
    if args.check:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != html:
            print("app/index.html is out of date: run python tools/build_app.py")
            return 1
        print("app/index.html is up to date")
        return 0
    target.parent.mkdir(exist_ok=True)
    target.write_text(html, encoding="utf-8")
    print("wrote %s (%d KB)" % (target.relative_to(ROOT), len(html.encode("utf-8")) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
