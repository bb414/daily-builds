#!/usr/bin/env python3
"""Embed the sample study (sample/) into the browser app.

The app opens with the sample already loaded and worked through, so the
sample files are written into app/index.html between the SAMPLE START and
SAMPLE END markers. Run this after tools/make_sample.py changes the sample.
"""
import base64
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
SAMPLE = os.path.join(ROOT, "sample")


def sample_block():
    files = []
    tdir = os.path.join(SAMPLE, "transcripts")
    for name in sorted(os.listdir(tdir)):
        raw = open(os.path.join(tdir, name), "rb").read()
        if name.lower().endswith(".docx"):
            files.append({"name": name, "b64": base64.b64encode(raw).decode("ascii")})
        else:
            files.append({"name": name, "text": raw.decode("utf-8")})
    for name in ("codebook.csv", "participants.csv", "my-coding.csv", "interview-guide.txt"):
        files.append({"name": name, "text": open(os.path.join(SAMPLE, name), encoding="utf-8").read()})
    files.append({"name": "assistant-coding.csv", "text": open(os.path.join(SAMPLE, "assistant-coding.csv"), encoding="utf-8").read(),
                  "role": "second", "label": "Chat assistant"})
    data = {"name": "Sample study: why AI pilots stall (invented)", "files": files}
    js = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
    return "/* SAMPLE START */\nwindow.ITW_SAMPLE = " + js + ";\n/* SAMPLE END */"


def embed(html):
    a = html.index("/* SAMPLE START */")
    b = html.index("/* SAMPLE END */") + len("/* SAMPLE END */")
    return html[:a] + sample_block() + html[b:]


if __name__ == "__main__":
    html = open(APP, encoding="utf-8").read()
    open(APP, "w", encoding="utf-8").write(embed(html))
    print("Embedded the sample in", os.path.relpath(APP, ROOT))
