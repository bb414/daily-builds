"""Assemble app/index.html from src/: one self-contained file that works offline.

    python tools/build_app.py          # write app/index.html
    python tools/build_app.py --check  # fail if app/index.html is out of date

The page is built from src/shell.html, with src/style.css, the fonts in src/fonts
(embedded as base64 woff2), src/model.js, src/ui.js and the sample project in
data/sample-project.json put in place of the {{...}} markers.
"""

import base64
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")

FONTS = [
    # family, weight, style, file
    ("Syne", 700, "normal", "syne-latin-700-normal.woff2"),
    ("Syne", 800, "normal", "syne-latin-800-normal.woff2"),
    ("Atkinson Hyperlegible", 400, "normal", "atkinson-hyperlegible-latin-400-normal.woff2"),
    ("Atkinson Hyperlegible", 400, "italic", "atkinson-hyperlegible-latin-400-italic.woff2"),
    ("Atkinson Hyperlegible", 700, "normal", "atkinson-hyperlegible-latin-700-normal.woff2"),
    ("Fragment Mono", 400, "normal", "fragment-mono-latin-400-normal.woff2"),
]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def font_css():
    out = ["/* Fonts: Syne (display), Atkinson Hyperlegible (text) and Fragment Mono (labels and figures),",
           "   Latin subsets, all under the SIL Open Font License 1.1, embedded so the page works offline.",
           "   Licence text and copyright notices: src/fonts/OFL.txt */"]
    for family, weight, style, name in FONTS:
        with open(os.path.join(SRC, "fonts", name), "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        out.append("@font-face{font-family:'%s';font-style:%s;font-weight:%d;font-display:swap;"
                   "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, style, weight, data))
    return "\n".join(out)


def series_samples():
    folder = os.path.join(ROOT, "data", "series")
    if not os.path.isdir(folder):
        return []
    return [{"name": name, "text": read(folder, name)} for name in sorted(os.listdir(folder)) if name.endswith(".json")]


def build():
    shell = read(SRC, "shell.html")
    sample = read(ROOT, "data", "sample-project.json").strip()
    # Keep the JSON safe inside a script element.
    sample = sample.replace("</", "<\\/")
    parts = {
        "{{FONTS}}": font_css(),
        "{{STYLE}}": read(SRC, "style.css"),
        "{{MODEL}}": read(SRC, "model.js"),
        "{{UI}}": read(SRC, "ui.js"),
        "{{SAMPLE}}": sample,
        "{{SERIES}}": json.dumps(series_samples()).replace("</", "<\\/"),
        "{{MESSY}}": json.dumps({
            "teams": read(ROOT, "data", "messy-teams-export.csv"),
            "scores": read(ROOT, "data", "messy-scores.csv"),
        }).replace("</", "<\\/"),
    }
    for marker, text in parts.items():
        if marker not in shell:
            raise SystemExit("src/shell.html has no " + marker)
        shell = shell.replace(marker, text)
    return shell


def main():
    html = build()
    target = os.path.join(ROOT, "app", "index.html")
    if "--check" in sys.argv:
        current = read(target) if os.path.exists(target) else ""
        if current != html:
            print("app/index.html is out of date: run python tools/build_app.py")
            sys.exit(1)
        print("app/index.html is up to date")
        return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("Wrote app/index.html (%d KB)" % (len(html.encode("utf-8")) // 1024))


if __name__ == "__main__":
    main()
