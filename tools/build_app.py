"""Put the browser app together into one file: app/index.html.

The app is written in pieces under app/src/ so it is easy to read and edit. This script
joins them, embeds the fonts, the two open-licence PDF libraries (pdf.js and pdf-lib,
compressed) and the sample files, so the result works offline when double-clicked and makes
no outside requests.

    python tools/build_app.py

Run it after changing anything in app/src/, vendor/ or samples/.

vendor/ holds the libraries exactly as published, except that one character in pdf-lib's
table of Windows characters (a long dash) is written as the JavaScript escape u2014 with a
backslash instead, which means the same thing.
"""

import base64
import gzip
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "app", "src")
VENDOR = os.path.join(ROOT, "vendor")

SAMPLES = {
    "booklet": "brackenford-programme.pdf",
    "handout": "operations-lecture-slides.pdf",
    "poster": "window-poster.pdf",
    "cards": "case-club-card.pdf",
}
AWKWARD = [
    "programme-saved-as-spreads.pdf", "handbook-locked.pdf", "quiz-flyer-with-bleed.pdf", "scanned-letter-sideways.pdf",
    "phone-photo-sideways.jpg", "programme-cut-short.pdf", "not-really-a.pdf",
]

FONTS = [
    ("Schibsted Grotesk", "schibsted-grotesk-latin-wght-normal.woff2", "400 900"),
    ("Azeret Mono", "azeret-mono-latin-400-normal.woff2", "400"),
    ("Azeret Mono", "azeret-mono-latin-600-normal.woff2", "600"),
]


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def b64(data):
    return base64.b64encode(data).decode("ascii")


def parts(folder):
    names = sorted(n for n in os.listdir(folder) if n.endswith(".js"))
    return "\n".join(read(os.path.join(folder, n)) for n in names)


def font_css():
    out = ["/* Fonts: Schibsted Grotesk (the Schibsted Grotesk Project Authors) and Azeret Mono (the Azeret Project Authors),"
           " SIL Open Font License 1.1, Latin subsets, embedded so the page works offline. */"]
    for family, file, weight in FONTS:
        data = read(os.path.join(VENDOR, "fonts", file), "rb")
        out.append("@font-face{font-family:'%s';font-style:normal;font-weight:%s;font-display:swap;src:url(data:font/woff2;base64,%s) format('woff2');}"
                   % (family, weight, b64(data)))
    return "\n".join(out)


def packed(id_, path, note):
    data = gzip.compress(read(path, "rb"), compresslevel=9, mtime=0)
    return '<script type="application/x-gzip-base64" id="%s">/* %s */%s</script>' % (id_, note, b64(data))


def samples_json():
    folder = os.path.join(ROOT, "samples")
    obj = {
        "start": {job: {"name": n, "data": b64(read(os.path.join(folder, n), "rb"))} for job, n in SAMPLES.items()},
        "awkward": [{"name": n, "data": b64(read(os.path.join(folder, "awkward", n), "rb"))} for n in AWKWARD],
    }
    return '<script type="application/json" id="samples">%s</script>' % json.dumps(obj, separators=(",", ":"))


def main():
    html = read(os.path.join(SRC, "template.html"))
    css = read(os.path.join(SRC, "style.css"))
    model = parts(os.path.join(SRC, "model"))
    ui = parts(os.path.join(SRC, "ui"))
    libs = "\n".join([
        packed("lib-pdfjs", os.path.join(VENDOR, "pdf.min.js"), "pdf.js 3.11.174 legacy build, Mozilla Foundation, Apache License 2.0, gzip then base64"),
        packed("lib-pdfworker", os.path.join(VENDOR, "pdf.worker.min.js"), "pdf.js 3.11.174 worker, Mozilla Foundation, Apache License 2.0, gzip then base64"),
        packed("lib-pdflib", os.path.join(VENDOR, "pdf-lib.min.js"), "pdf-lib 1.17.1, Andrew Dillon, MIT License, gzip then base64"),
    ])
    model_block = ("<script>\n/* MODEL START */\nconst FH = (() => {\n'use strict';\n" + model +
                   "\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = FH;\n/* MODEL END */\n</script>")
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
