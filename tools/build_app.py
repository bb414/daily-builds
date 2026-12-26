#!/usr/bin/env python3
"""Build app/index.html, the one-file app, from src/ (standard library only).

The page is written in parts so it is easier to work on:
  src/page.html        the markup, with {{...}} slots
  src/style.css        the styles ({{FONTFACES}} is filled with the embedded fonts)
  src/model/*.js       the model: reading, mending and writing e-books (no browser needed)
  src/ui.js            the page itself
  vendor/fonts/        Atkinson Hyperlegible Next and Mono, SIL Open Font License
  vendor/pdfjs/        pdf.js and its worker, Apache License 2.0, gzipped
  samples/             the invented sample files, embedded so the page opens worked through

Run:  python tools/build_app.py
"""

import base64
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_ORDER = [
    "kindle-said-no.epub", "old-favourite.mobi", "lecture-notes.docx", "saved-article.html",
    "two-column-article.pdf", "tour-handbook.odt", "fudge-recipes.rtf", "povidka-cp1250.txt", "ridge-notes.fb2", "seminar-questions.md",
    "cut-short.epub", "scanned-letter.pdf", "shop-locked.epub",
]
FONTS = [
    # family, file, weight, style, unicode-range
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-400-normal.woff2", 400, "normal", "latin"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-ext-400-normal.woff2", 400, "normal", "ext"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-400-italic.woff2", 400, "italic", "latin"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-ext-400-italic.woff2", 400, "italic", "ext"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-700-normal.woff2", 700, "normal", "latin"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-ext-700-normal.woff2", 700, "normal", "ext"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-800-normal.woff2", 800, "normal", "latin"),
    ("Atkinson Hyperlegible Next", "atkinson-hyperlegible-next-latin-ext-800-normal.woff2", 800, "normal", "ext"),
    ("Atkinson Hyperlegible Mono", "atkinson-hyperlegible-mono-latin-400-normal.woff2", 400, "normal", "latin"),
]
RANGES = {
    "latin": "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    "ext": "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF",
}


def read(path, mode="r"):
    with open(os.path.join(ROOT, path), mode + ("" if mode == "rb" else ""), **({} if mode == "rb" else {"encoding": "utf-8"})) as f:
        return f.read()


def b64(path):
    return base64.b64encode(read(path, "rb")).decode("ascii")


def main():
    faces = []
    for family, name, weight, style, rng in FONTS:
        faces.append("@font-face { font-family: '%s'; font-style: %s; font-weight: %d; font-display: swap; "
                     "src: url(data:font/woff2;base64,%s) format('woff2'); unicode-range: %s; }"
                     % (family, style, weight, b64("vendor/fonts/" + name), RANGES[rng]))
    style = read("src/style.css").replace("{{FONTFACES}}", "\n".join(faces))
    parts = [read(p) for p in sorted(glob.glob(os.path.join(ROOT, "src/model/*.js")))]
    model = ("/* MODEL START */\n// Reading, mending and writing e-books. No browser needed: tests run this block in Node.js.\n"
             "const PocketModel = (function () {\n'use strict';\n" + "\n".join(parts)
             + "\nreturn API;\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = PocketModel;\n/* MODEL END */")
    samples = []
    for name in SAMPLE_ORDER:
        path = os.path.join("samples", name)
        if os.path.exists(os.path.join(ROOT, path)):
            samples.append('{ name: "%s", b64: "%s" }' % (name, b64(path)))
    sample_js = "// the invented sample files from samples/, made by tools/make_samples.py\nconst SAMPLE_FILES = [\n" + ",\n".join(samples) + "\n];"
    libs = []
    for name, file, note in [("lib-pdfjs", "vendor/pdfjs/pdf.min.js.gz", "pdf.js"), ("lib-pdfworker", "vendor/pdfjs/pdf.worker.min.js.gz", "pdf.js worker")]:
        if os.path.exists(os.path.join(ROOT, file)):
            libs.append('<script type="application/x-gzip-base64" id="%s">%s</script>' % (name, b64(file)))
    if libs:
        libs.insert(0, "<!-- pdf.js 3.11.174 (legacy build) and its worker, Mozilla Foundation, Apache License 2.0 (vendor/pdfjs/LICENSE); gzip then base64, unpacked only when a PDF is opened -->")
    page = read("src/page.html")
    for key, val in [("{{STYLE}}", style), ("{{LIBS}}", "\n".join(libs)), ("{{SAMPLES}}", sample_js), ("{{UI}}", read("src/ui.js"))]:
        page = page.replace(key, val)
    page = page.replace("{{MODEL}}", model)
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    with open(os.path.join(ROOT, "app/index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("app/index.html: %d KB" % (len(page.encode("utf-8")) // 1024))


if __name__ == "__main__":
    sys.exit(main())
