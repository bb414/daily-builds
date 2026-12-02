"""Assemble app/index.html: one self-contained file with no outside requests.

Inlines the fonts (base64 woff2), the stylesheet, the model, the interface code and
the sample inputs (so the app opens with the sample worked through).

    python3 tools/build_app.py
"""
import base64
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
SAMPLE = os.path.join(ROOT, "data", "sample")

FONTS = [
    ("Big Shoulders Display", 800, "big-shoulders-display-latin-800-normal.woff2"),
    ("Big Shoulders Display", 900, "big-shoulders-display-latin-900-normal.woff2"),
    ("Overpass", 400, "overpass-latin-400-normal.woff2"),
    ("Overpass", 600, "overpass-latin-600-normal.woff2"),
    ("Overpass", 800, "overpass-latin-800-normal.woff2"),
    ("Overpass Mono", 500, "overpass-mono-latin-500-normal.woff2"),
]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def font_css():
    out = ["/* Big Shoulders Display, Overpass and Overpass Mono: SIL Open Font License 1.1 (src/fonts/OFL-*.txt) */"]
    for family, weight, name in FONTS:
        with open(os.path.join(SRC, "fonts", name), "rb") as fh:
            data = base64.b64encode(fh.read()).decode("ascii")
        out.append(
            "@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;"
            "src:url(data:font/woff2;base64,%s) format('woff2');}" % (family, weight, data)
        )
    return "\n".join(out)


def sample_json():
    manifest = json.loads(read(SAMPLE, "manifest.json"))
    data = {
        "asOf": manifest["asOf"],
        "pages": [{"name": n, "text": read(SAMPLE, "pages", n)} for n in manifest["pages"]],
        "tracker": read(SAMPLE, "my-tracker.csv"),
        "referees": read(SAMPLE, "referees.csv"),
        "profile": json.loads(read(SAMPLE, "profile.json")),
        "drafts": [{"name": n, "text": read(SAMPLE, "drafts", n), "programmes": keys} for n, keys in manifest["drafts"].items()],
        "done": manifest["done"],
    }
    # keep the JSON safe inside a <script> element
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def main():
    html = read(SRC, "index.html")
    html = html.replace("/*FONTS*/", font_css(), 1)
    html = html.replace("/*CSS*/", read(SRC, "style.css"), 1)
    html = html.replace("/*SAMPLE*/", sample_json(), 1)
    html = html.replace("/*MODEL*/", read(SRC, "model.js"), 1)
    html = html.replace("/*UI*/", read(SRC, "ui.js"), 1)
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    with open(os.path.join(ROOT, "app", "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    print("app/index.html: %d KB" % (len(html.encode("utf-8")) // 1024))


if __name__ == "__main__":
    main()
