"""Assemble the single-file app (app/index.html) from src/ and vendor/.

    python tools/build_app.py

The app has to work offline when double-clicked, so everything it needs is
put inside the one HTML file: the stylesheet with its fonts (as base64
woff2), the two PDF libraries, the sample files and the app's own script.
Run this after changing anything in src/, vendor/ or samples/.
"""
import base64
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LATIN = ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
         "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD")
LATIN_EXT = ("U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
             "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF")

# (family, file stem, weight)
FONTS = [
    ("Familjen Grotesk", "familjen-grotesk", 600), ("Familjen Grotesk", "familjen-grotesk", 700),
    ("Golos Text", "golos-text", 400), ("Golos Text", "golos-text", 500), ("Golos Text", "golos-text", 600),
    ("Geist Mono", "geist-mono", 400),
    ("Mrs Saint Delafield", "mrs-saint-delafield", 400), ("Herr Von Muellerhoff", "herr-von-muellerhoff", 400),
    ("Caveat", "caveat", 500),
]

# Samples built into the app, so it opens already worked through.
SAMPLES = [
    "tenancy-agreement.pdf", "sponsorship-agreement.pdf", "kit-loan-form-scan.pdf",
    "returned-tenancy-agreement.pdf", "returned-kit-loan-form-scan.pdf", "offer-acceptance.pdf", "membership-form.pdf", "damaged-letter.pdf", "locked-agreement.pdf",
    "signature-photo.jpg", "sample-kit.json",
]


def read(*parts, mode="r"):
    with open(os.path.join(ROOT, *parts), mode) as f:
        return f.read()


def font_css():
    out = ["/* Fonts, embedded so the app works offline. All under the SIL Open Font License 1.1:",
           "   Familjen Grotesk (Familjen STHLM AB), Golos Text (The Golos Text Project Authors),",
           "   Geist Mono (Vercel), Mrs Saint Delafield and Herr Von Muellerhoff (Sudtipos),",
           "   Caveat (The Caveat Project Authors). Latin and Latin Extended subsets only. */"]
    for family, stem, weight in FONTS:
        for subset, rng in (("latin", LATIN), ("latin-ext", LATIN_EXT)):
            path = os.path.join(ROOT, "vendor", "fonts", "%s-%s-%d-normal.woff2" % (stem, subset, weight))
            if not os.path.exists(path):
                continue
            data = base64.b64encode(open(path, "rb").read()).decode()
            out.append("@font-face{font-family:'%s';font-style:normal;font-display:swap;font-weight:%d;"
                       "src:url(data:font/woff2;base64,%s) format('woff2');unicode-range:%s}" % (family, weight, data, rng))
    return "\n".join(out)


def script_safe(js):
    js = re.sub(r"//# sourceMappingURL=\S+", "", js)
    if re.search(r"</script|<!--", js, re.I):
        raise SystemExit("a script contains text that would end the <script> element early")
    return js


def samples_json():
    data = {}
    for name in SAMPLES:
        raw = read("samples", name, mode="rb")
        data[name] = base64.b64encode(raw).decode()
    return json.dumps(data)


def build():
    html = read("src", "index.html")
    style = "<style>\n" + font_css() + "\n" + read("src", "style.css") + "\n</style>"
    libs = ("<!-- pdf.js 3.11.174 (Mozilla Foundation, Apache License 2.0): reads and draws PDF pages. -->\n"
            "<script id=\"lib-pdfjs\">" + script_safe(read("vendor", "pdf.min.js")) + "</script>\n"
            "<!-- The pdf.js worker, started from this text so nothing is fetched. -->\n"
            "<script type=\"text/plain\" id=\"lib-pdfjs-worker\">" + script_safe(read("vendor", "pdf.worker.min.js")) + "</script>\n"
            "<!-- pdf-lib 1.17.1 (Andrew Dillon, MIT License): writes the signed PDFs. -->\n"
            "<script id=\"lib-pdf-lib\">" + script_safe(read("vendor", "pdf-lib.min.js")) + "</script>")
    samples = "<script type=\"application/json\" id=\"samples\">" + samples_json() + "</script>"
    app = "<script>\n" + script_safe(read("src", "model.js")) + "\n" + script_safe(read("src", "ui.js")) + "\n</script>"
    for marker, value in (("<!--@@STYLE@@-->", style), ("<!--@@LIBS@@-->", libs),
                          ("<!--@@SAMPLES@@-->", samples), ("<!--@@APP@@-->", app)):
        if marker not in html:
            raise SystemExit("src/index.html is missing " + marker)
        html = html.replace(marker, value)
    if chr(0x2014) in html:
        raise SystemExit("an em dash slipped into the app")
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    out = os.path.join(ROOT, "app", "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("app/index.html: %.2f MB" % (os.path.getsize(out) / 1e6))


if __name__ == "__main__":
    build()
    sys.exit(0)
