"""Assemble app/index.html, the single self-contained file people open.

The app is written in parts under app/src/ so each piece stays readable:
  shell.html   page structure with placeholders
  style.css    the look (a plain hand-coded page: system fonts on grey, bordered tables, bevelled controls)
  model.js     parsing, checks, marking, scheduling, analysis, exports (between MODEL START and MODEL END)
  ui.js        the interface

No fonts are bundled: the page uses the fonts already on the device (Verdana or a close
system sans), all of which carry the Czech, Slovak and pinyin tone letters.

It also embeds the worked sample deck and the sample input files from samples/,
so the page opens already worked through and works offline when double-clicked.

    python tools/build_app.py          # writes app/index.html
    python tools/build_app.py --check  # exits 1 if app/index.html is out of date
"""
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "app" / "src"
OUT = ROOT / "app" / "index.html"

SAMPLE_FILES = ["quizlet-czech-lessons.txt", "pleco-hsk1.txt", "google-translate-saved.csv", "slovicka-excel.csv",
                "notebook-paste.txt", "anki-notes-export.txt", "messy-vocab-tracker.csv"]


def build():
    shell = (SRC / "shell.html").read_text(encoding="utf-8")
    deck = json.loads((ROOT / "samples" / "sample-deck.hacek.json").read_text(encoding="utf-8"))
    files = {name: base64.b64encode((ROOT / "samples" / name).read_bytes()).decode("ascii") for name in SAMPLE_FILES}
    sample = json.dumps({"deck": deck, "files": files}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    parts = {
        "/*{{STYLE}}*/": (SRC / "style.css").read_text(encoding="utf-8"),
        "/*{{MODEL}}*/": (SRC / "model.js").read_text(encoding="utf-8"),
        "/*{{UI}}*/": (SRC / "ui.js").read_text(encoding="utf-8"),
        "{{SAMPLE}}": sample,
    }
    html = shell
    for key, value in parts.items():
        if key not in html:
            raise SystemExit(f"placeholder {key} missing from shell.html")
        html = html.replace(key, value, 1)
    return html


def main():
    html = build()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != html:
            print("app/index.html is out of date: run python tools/build_app.py")
            sys.exit(1)
        print("app/index.html is up to date")
        return
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(html.encode('utf-8')) // 1024} KB)")


if __name__ == "__main__":
    main()
