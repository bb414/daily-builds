"""Assemble app/index.html from src/: one self-contained file, no outside requests.

    python tools/build_app.py

Inlines the two typefaces (as base64 woff2), the stylesheet, the model (between
the MODEL START and MODEL END markers, so tests can run it in Node.js), the
interface script and the everyday sample files.
"""

import base64
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")

FONTS = [
    ("Bricolage Grotesque", 400, "bricolage-grotesque-{s}-400-normal.woff2"),
    ("Bricolage Grotesque", 600, "bricolage-grotesque-{s}-600-normal.woff2"),
    ("Bricolage Grotesque", 800, "bricolage-grotesque-{s}-800-normal.woff2"),
    ("Spline Sans Mono", 400, "spline-sans-mono-{s}-400-normal.woff2"),
    ("Spline Sans Mono", 600, "spline-sans-mono-{s}-600-normal.woff2"),
]
RANGES = {
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
    "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
}

# The everyday samples the app opens with (the awkward ones are bundled too, behind a button).
SAMPLES = [
    "winmail.dat", "Sponsorship terms 2027.msg", "FW Invoice HR-2026-114.msg", "Potvrzeni objednavky 2611.msg",
    "deposit-reminder.eml", "society-inbox.mbox",
]
AWKWARD = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "samples", "awkward", "*")))


def font_css():
    rules = ["/* Typefaces: Bricolage Grotesque (The Bricolage Grotesque Project Authors) and Spline Sans Mono\n"
             "   (The Spline Sans Mono Project Authors), both under the SIL Open Font License 1.1; licences in src/fonts. */"]
    for family, weight, pattern in FONTS:
        for subset, rng in RANGES.items():
            path = os.path.join(SRC, "fonts", pattern.format(s=subset))
            with open(path, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("ascii")
            rules.append("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
                         "src:url(data:font/woff2;base64,%s) format('woff2');unicode-range:%s}" % (family, weight, b64, rng))
    return "\n".join(rules)


def model_js():
    parts = []
    for path in sorted(glob.glob(os.path.join(SRC, "model", "*.js"))):
        with open(path, encoding="utf-8") as fh:
            parts.append("// " + os.path.basename(path) + "\n" + fh.read())
    return ("/* MODEL START */\nconst CC = (function () {\n'use strict';\n" + "\n".join(parts) +
            "\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = CC;\n/* MODEL END */")


def samples_json():
    out = []
    for name in SAMPLES:
        with open(os.path.join(ROOT, "samples", name), "rb") as fh:
            out.append({"name": name, "awkward": False, "data": base64.b64encode(fh.read()).decode("ascii")})
    for name in AWKWARD:
        with open(os.path.join(ROOT, "samples", "awkward", name), "rb") as fh:
            out.append({"name": name, "awkward": True, "data": base64.b64encode(fh.read()).decode("ascii")})
    return json.dumps(out).replace("</", "<\\/")


def read(name):
    with open(os.path.join(SRC, name), encoding="utf-8") as fh:
        return fh.read()


def main():
    shell = read("shell.html")
    ui = "\n".join(read(os.path.join("ui", os.path.basename(p))) for p in sorted(glob.glob(os.path.join(SRC, "ui", "*.js"))))
    html = (shell.replace("/*FONTS*/", font_css())
            .replace("/*STYLE*/", read("style.css"))
            .replace("/*SAMPLES*/", samples_json())
            .replace("/*MODEL*/", model_js())
            .replace("/*UI*/", ui))
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    with open(os.path.join(ROOT, "app", "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    print("app/index.html: %d KB" % (len(html.encode("utf-8")) // 1024))


if __name__ == "__main__":
    main()
