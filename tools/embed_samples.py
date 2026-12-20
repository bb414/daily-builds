"""Copy the sample files into app/index.html, so the page opens with them loaded.

The page is one self-contained file, so the samples travel inside it as base64
between the <!-- SAMPLES START --> and <!-- SAMPLES END --> markers.
Run after tools/make_samples.py:  python3 tools/embed_samples.py
"""

import base64
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
SAMPLES = ["old-android-contacts.vcf", "outlook-contacts.csv", "rugby-squad-2026.xlsx", "google-contacts.csv"]


def main():
    files = []
    for name in SAMPLES:
        with open(os.path.join(ROOT, "samples", name), "rb") as f:
            files.append({"name": name, "b64": base64.b64encode(f.read()).decode("ascii")})
    block = ('<!-- SAMPLES START -->\n<script type="application/json" id="sample-files">'
             + json.dumps(files, separators=(",", ":")) + "</script>\n<!-- SAMPLES END -->")
    with open(APP, encoding="utf-8") as f:
        html = f.read()
    start, end = html.index("<!-- SAMPLES START -->"), html.index("<!-- SAMPLES END -->") + len("<!-- SAMPLES END -->")
    with open(APP, "w", encoding="utf-8") as f:
        f.write(html[:start] + block + html[end:])
    print("Embedded %d sample files in app/index.html" % len(files))


if __name__ == "__main__":
    main()
