"""Assemble app/index.html, the single self-contained page, from src/.

    python3 tools/build_app.py

It inlines src/style.css (with the fonts in src/fonts as base64 WOFF2),
src/model.js, src/board.js, src/ui.js and the sample inputs from samples/,
and writes the first screen's sentence and slides from the sample's real
result so the page reads correctly even before its script runs. Both come
from the same model and lightbox code, run through Node.js (needed only
to rebuild, not to use the app).
Run it after any change in src/ or samples/; tests/test_build.py checks
that app/index.html is up to date.
"""

import base64
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "src")
SAMPLES = os.path.join(ROOT, "samples")

FONTS = [
    ("Rubik", 400, "rubik-latin-400-normal.woff2"),
    ("Rubik", 500, "rubik-latin-500-normal.woff2"),
    ("Rubik", 700, "rubik-latin-700-normal.woff2"),
    ("Rubik", 900, "rubik-latin-900-normal.woff2"),
]


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def b64(path):
    return base64.b64encode(read(path, "rb")).decode("ascii")


def font_faces():
    out = []
    for family, weight, name in FONTS:
        out.append("@font-face { font-family: '%s'; font-style: normal; font-weight: %d; font-display: swap; "
                   "src: url(data:font/woff2;base64,%s) format('woff2'); }" % (family, weight, b64(os.path.join(SRC, "fonts", name))))
    return "\n".join(out)


def hero():
    """The first screen's sentence and slides for the sample, as the page draws them."""
    script = (
        "const M = require(process.argv[1]); const B = require(process.argv[2]); const fs = require('fs');"
        "const d = M.readPptx(new Uint8Array(fs.readFileSync(process.argv[3])), 'case-deck-v1.pptx');"
        "const brief = fs.readFileSync(process.argv[4], 'utf8');"
        "const a = M.analyse(d, { brief: brief });"
        "process.stdout.write(JSON.stringify({ detail: M.headline(a, true), mounts: B.mounts(M, a, {}), parked: B.parked(M, a, {}) }));"
    )
    res = subprocess.run(["node", "-e", script, os.path.join(SRC, "model.js"), os.path.join(SRC, "board.js"),
                          os.path.join(SAMPLES, "case-deck-v1.pptx"), os.path.join(SAMPLES, "case-brief.txt")],
                         capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def build():
    shell = read(os.path.join(SRC, "shell.html"))
    css = read(os.path.join(SRC, "style.css")).replace("/*__FONTS__*/", font_faces())
    model = read(os.path.join(SRC, "model.js"))
    board = read(os.path.join(SRC, "board.js"))
    ui = read(os.path.join(SRC, "ui.js"))
    samples = {
        "v1": b64(os.path.join(SAMPLES, "case-deck-v1.pptx")),
        "v2": b64(os.path.join(SAMPLES, "case-deck-v2.pptx")),
        "outline": read(os.path.join(SAMPLES, "messy-outline.md")),
        "csv": b64(os.path.join(SAMPLES, "messy-ghost-deck.csv")),
        "brief": read(os.path.join(SAMPLES, "case-brief.txt")),
    }
    sample_js = "window.GD_SAMPLES = " + json.dumps(samples, ensure_ascii=True).replace("</", "<\\/") + ";"
    first = hero()
    page = (shell.replace("/*__STYLE__*/", css)
                 .replace("/*__SAMPLES__*/", sample_js)
                 .replace("/*__MODEL__*/", model.replace("</script", "<\\/script"))
                 .replace("/*__BOARD__*/", board.replace("</script", "<\\/script"))
                 .replace("/*__UI__*/", ui.replace("</script", "<\\/script"))
                 .replace("__HERO_DETAIL__", first["detail"])
                 .replace("__HERO_MOUNTS__", first["mounts"])
                 .replace("__HERO_BIG__", first["parked"]["big"])
                 .replace("__HERO_SMALL__", first["parked"]["small"]))
    return page


def main():
    page = build()
    out = os.path.join(ROOT, "app", "index.html")
    if "--check" in sys.argv:
        current = read(out) if os.path.exists(out) else ""
        if current != page:
            print("app/index.html is out of date: run python3 tools/build_app.py")
            return 1
        print("app/index.html is up to date")
        return 0
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("Wrote %s (%d KB)" % (os.path.relpath(out, ROOT), len(page.encode("utf-8")) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
