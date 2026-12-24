"""Assemble app/index.html from the pieces in src/.

The app ships as one self-contained file: the model, the interface, the
styles, the two typefaces (as base64 WOFF2) and the invented sample files are
all inlined, so it opens offline by double-clicking and makes no requests.

    python tools/build_app.py
"""

import base64
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")

# The sample packs the app opens with. Each pack is one person's job.
PACKS = [
    {"id": "rota", "label": "A shop rota", "files": ["rota-w-c-4-jan-2027.xlsx"], "previous": "rota-w-c-4-jan-2027-draft.xlsx"},
    {"id": "me", "label": "One person's shifts, lectures and matches", "files": ["awkward/rota-pasted-from-email.txt", "module-timetable.csv", "fixtures-2nd-xv-pasted.txt"], "me": "Priya"},
    {"id": "fixtures", "label": "Rugby fixtures", "files": ["fixtures-2nd-xv-pasted.txt"]},
    {"id": "volunteers", "label": "Volunteers in a Word table", "files": ["open-day-volunteers.docx"]},
    {"id": "term", "label": "A society term card", "files": ["consulting-society-term-card.csv"]},
    {"id": "timetable", "label": "A lecture timetable", "files": ["module-timetable.csv"]},
    {"id": "hours", "label": "Hours from a calendar", "files": ["outlook-calendar-export.ics"]},
]

FONTS = [
    ("Gabarito", 600, "gabarito-latin-600-normal.woff2"),
    ("Gabarito", 800, "gabarito-latin-800-normal.woff2"),
    ("Red Hat Text", 400, "red-hat-text-latin-400-normal.woff2"),
    ("Red Hat Text", 500, "red-hat-text-latin-500-normal.woff2"),
    ("Red Hat Text", 700, "red-hat-text-latin-700-normal.woff2"),
]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def model_js():
    parts = [read(p) for p in sorted(glob.glob(os.path.join(SRC, "model", "*.js")))]
    return ("/* MODEL START */\n(function (root) {\n'use strict';\nconst M = {};\n"
            + "\n".join(parts)
            + "\nM.version = '1.0';\n"
              "if (typeof module !== 'undefined' && module.exports) module.exports = M;\n"
              "root.PencilModel = M;\n"
              "})(typeof window !== 'undefined' ? window : globalThis);\n/* MODEL END */")


def font_css():
    out = ["/* Fonts: Gabarito (Naipe Foundry) and Red Hat Text (Red Hat), both under the SIL Open Font License 1.1.\n"
           "   Latin subsets only, embedded so the page needs no network. */"]
    for fam, weight, fn in FONTS:
        p = os.path.join(SRC, "fonts", fn)
        if not os.path.exists(p):
            continue
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        out.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;src:url(data:font/woff2;base64,%s) format('woff2')}" % (fam, weight, b64))
    return "\n".join(out)


def samples_json():
    packs = []
    for p in PACKS:
        pack = {"id": p["id"], "label": p["label"], "files": [], "me": p.get("me", "")}
        for fn in p["files"]:
            with open(os.path.join(ROOT, "samples", fn), "rb") as f:
                pack["files"].append({"name": os.path.basename(fn), "b64": base64.b64encode(f.read()).decode()})
        if p.get("previous"):
            with open(os.path.join(ROOT, "samples", p["previous"]), "rb") as f:
                pack["previous"] = {"name": p["previous"], "b64": base64.b64encode(f.read()).decode()}
        packs.append(pack)
    return json.dumps(packs).replace("</", "<\\/")


def main():
    template = read(os.path.join(SRC, "ui", "template.html"))
    css = font_css() + "\n" + read(os.path.join(SRC, "ui", "style.css"))
    ui = "\n".join(read(p) for p in sorted(glob.glob(os.path.join(SRC, "ui", "*.js"))))
    html = (template.replace("/*{{CSS}}*/", css)
            .replace("/*{{MODEL}}*/", model_js())
            .replace("/*{{UI}}*/", ui)
            .replace("{{SAMPLES}}", samples_json()))
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    with open(os.path.join(ROOT, "app", "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("app/index.html: %d KB" % (len(html.encode("utf-8")) // 1024))


if __name__ == "__main__":
    main()
