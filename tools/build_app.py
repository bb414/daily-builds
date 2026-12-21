"""Builds app/index.html, the one self-contained file people open.

    python3 tools/build_app.py

Joins app/src/template.html with the style sheet, the fonts (as base64 woff2),
the model (app/src/model/*.js, kept between MODEL START and MODEL END so the
tests can run it in Node.js), the interface (app/src/ui/*.js) and the sample
statements (base64), so the app opens with the samples already read and works
offline when double-clicked. Standard library only.
"""

import base64
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "app", "src")

FONTS = [
    ("Chivo", 400, "chivo-latin-400-normal.woff2"),
    ("Chivo", 700, "chivo-latin-700-normal.woff2"),
    ("Chivo", 900, "chivo-latin-900-normal.woff2"),
    ("Chivo Mono", 400, "chivo-mono-latin-400-normal.woff2"),
    ("Chivo Mono", 600, "chivo-mono-latin-600-normal.woff2"),
]

MAIN_SAMPLES = ["kestrel-vale-2026-09.pdf", "kestrel-vale-2026-10.pdf", "kestrel-vale-2026-11.pdf", "larkspur-card-2026-11.pdf"]


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        return fh.read()


def fonts_css():
    out = ["/* Chivo and Chivo Mono by Omnibus-Type, SIL Open Font License 1.1 (see app/src/fonts/OFL-Chivo.txt).",
           "   Latin subsets only, embedded so the app works offline. */"]
    for family, weight, name in FONTS:
        data = base64.b64encode(read(os.path.join(SRC, "fonts", name), "rb")).decode("ascii")
        out.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
                   "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, weight, data))
    return "\n".join(out)


def joined(folder):
    files = sorted(f for f in os.listdir(folder) if f.endswith(".js"))
    return "\n".join(read(os.path.join(folder, f)) for f in files)


def samples():
    def pack(folder, names):
        return [{"name": n, "data": base64.b64encode(read(os.path.join(folder, n), "rb")).decode("ascii")} for n in names]
    main = pack(os.path.join(ROOT, "samples"), MAIN_SAMPLES)
    awk_dir = os.path.join(ROOT, "samples", "awkward")
    awk = sorted(f for f in os.listdir(awk_dir) if f.rsplit(".", 1)[-1] in ("pdf", "zip", "csv", "ofx", "qif"))
    return json.dumps({"main": main, "awkward": pack(awk_dir, awk)})


def build():
    html = read(os.path.join(SRC, "template.html"))
    model = "/* MODEL START */\n" + joined(os.path.join(SRC, "model")) + "\n/* MODEL END */"
    parts = {
        "{{FONTS}}": fonts_css(),
        "{{STYLE}}": read(os.path.join(SRC, "style.css")),
        "{{MODEL}}": model,
        "{{SAMPLES}}": samples(),
        "{{UI}}": joined(os.path.join(SRC, "ui")),
    }
    for k, v in parts.items():
        html = html.replace(k, v.replace("</script", "<\\/script"))
    out = os.path.join(ROOT, "app", "index.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out, len(html)


if __name__ == "__main__":
    import sys
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__.strip())
        sys.exit(0)
    path, size = build()
    print("wrote", os.path.relpath(path, ROOT), "(%d KB)" % (size // 1024))
