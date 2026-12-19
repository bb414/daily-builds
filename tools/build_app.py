"""Put the browser app together into one file: app/index.html.

The app is written in pieces under app/src/ so it is easy to read and edit.
This script joins them, embeds the fonts and the two open-licence libraries
(pdf.js and pdf-lib, compressed) and the sample documents, so the result works
offline when double-clicked and makes no outside requests.

    python tools/build_app.py

Run it after changing anything in app/src/, vendor/ or samples/.

vendor/ holds the libraries exactly as published, except that one character
in pdf-lib's code (a dash in its table of Windows characters) is written as
the JavaScript escape \\u2014 instead, which means the same thing.
"""

import base64
import gzip
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "app", "src")
VENDOR = os.path.join(ROOT, "vendor")

MODEL_PARTS = ["model-text.js", "model-page.js", "model-files.js", "model-docx.js", "model-xlsx.js", "model-exports.js"]
UI_PARTS = ["ui-core.js", "ui-pdf.js", "ui-views.js", "ui-seal.js", "ui-check.js", "ui-start.js"]
SAMPLES = ["statement-march.pdf", "payslip-march.pdf", "reference-letter.docx", "affordability-budget.xlsx", "banking-app-screenshot.png"]
CHECK_SAMPLE = "statement-february-blacked-out.pdf"
AWKWARD = ["payslip-february-locked.pdf", "council-tax-letter-scan.pdf", "statement-cut-short.pdf", "not-really-a.pdf"]

FONTS = [
    ("Anybody", "anybody-latin-wdth-normal.woff2", "100 900", "normal", "50% 150%"),
    ("Public Sans", "public-sans-latin-400-normal.woff2", "400", "normal", None),
    ("Public Sans", "public-sans-latin-400-italic.woff2", "400", "italic", None),
    ("Public Sans", "public-sans-latin-600-normal.woff2", "600", "normal", None),
    ("Public Sans", "public-sans-latin-700-normal.woff2", "700 900", "normal", None),
]


def read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def b64(data):
    return base64.b64encode(data).decode("ascii")


def font_css():
    out = ["/* Fonts: Anybody (Etcetera Type Co) and Public Sans (the Public Sans Project Authors), SIL Open Font License 1.1, Latin subsets. */"]
    for family, file, weight, style, stretch in FONTS:
        data = read(os.path.join(VENDOR, "fonts", file), "rb")
        out.append("@font-face{font-family:'%s';font-style:%s;font-weight:%s;%sfont-display:swap;src:url(data:font/woff2;base64,%s) format('woff2');}"
                   % (family, style, weight, ("font-stretch:%s;" % stretch) if stretch else "", b64(data)))
    return "\n".join(out)


def packed(id_, path, note):
    data = gzip.compress(read(path, "rb"), compresslevel=9, mtime=0)
    return '<script type="application/x-gzip-base64" id="%s">/* %s */%s</script>' % (id_, note, b64(data))


def samples_json():
    folder = os.path.join(ROOT, "samples")
    obj = {
        "start": [{"name": n, "data": b64(read(os.path.join(folder, n), "rb"))} for n in SAMPLES],
        "check": [{"name": CHECK_SAMPLE, "data": b64(read(os.path.join(folder, CHECK_SAMPLE), "rb"))}],
        "awkward": [{"name": n, "data": b64(read(os.path.join(folder, "awkward", n), "rb"))} for n in AWKWARD],
    }
    return '<script type="application/json" id="samples">%s</script>' % json.dumps(obj, separators=(",", ":"))


def main():
    html = read(os.path.join(SRC, "template.html"))
    css = read(os.path.join(SRC, "style.css"))
    model = "\n".join(read(os.path.join(SRC, p)) for p in MODEL_PARTS)
    ui = "\n".join(read(os.path.join(SRC, p)) for p in UI_PARTS)
    libs = "\n".join([
        packed("lib-pdfjs", os.path.join(VENDOR, "pdf.min.js"), "pdf.js 3.11.174 legacy build, Mozilla Foundation, Apache License 2.0, gzip then base64"),
        packed("lib-pdfworker", os.path.join(VENDOR, "pdf.worker.min.js"), "pdf.js 3.11.174 worker, Mozilla Foundation, Apache License 2.0, gzip then base64"),
        packed("lib-pdflib", os.path.join(VENDOR, "pdf-lib.min.js"), "pdf-lib 1.17.1, Andrew Dillon, MIT License, gzip then base64"),
    ])
    model_block = ("<script>\n/* MODEL START */\nconst NU = (() => {\n'use strict';\n" + model +
                   "\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = NU;\n/* MODEL END */\n</script>")
    out = (html.replace("<!--STYLE-->", "<style>\n" + font_css() + "\n" + css + "\n</style>")
           .replace("<!--LIBS-->", libs)
           .replace("<!--SAMPLES-->", samples_json())
           .replace("<!--MODEL-->", model_block)
           .replace("<!--UI-->", "<script>\n'use strict';\n" + ui + "\n</script>"))
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    with open(os.path.join(ROOT, "app", "index.html"), "w", encoding="utf-8") as f:
        f.write(out)
    print("app/index.html", len(out.encode("utf-8")) // 1024, "KB")


if __name__ == "__main__":
    main()
