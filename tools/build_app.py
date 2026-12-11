"""Assemble app/index.html, the single self-contained file people open.

The app is written in parts under app/src/ so each piece stays readable:
  shell.html   page structure with placeholders
  style.css    the look (dining car at night)
  scene.svg    the hero illustration
  model.js     parsing, checks, marking, scheduling, analysis, exports (between MODEL START and MODEL END)
  ui.js        the interface
  fonts/       Epilogue and Onest, Latin and Latin Extended subsets (SIL Open Font License 1.1)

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

LATIN = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
LATIN_EXT = "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"
FONTS = [("Epilogue", "epilogue", 800), ("Onest", "onest", 400), ("Onest", "onest", 500), ("Onest", "onest", 700)]
SAMPLE_FILES = ["quizlet-czech-lessons.txt", "pleco-hsk1.txt", "google-translate-saved.csv", "slovicka-excel.csv",
                "notebook-paste.txt", "anki-notes-export.txt", "messy-vocab-tracker.csv"]


def font_faces():
    out = ["/* Fonts: Epilogue (Etcetera Type Co) and Onest (The Onest Project Authors), both under the SIL Open Font License 1.1.",
           "   Latin and Latin Extended subsets only: together they carry every Czech, Slovak and pinyin tone letter. */"]
    for family, stem, weight in FONTS:
        for sub, rng in (("latin", LATIN), ("latin-ext", LATIN_EXT)):
            data = (SRC / "fonts" / f"{stem}-{sub}-{weight}-normal.woff2").read_bytes()
            b64 = base64.b64encode(data).decode("ascii")
            out.append(f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};font-display:swap;"
                       f"src:url(data:font/woff2;base64,{b64}) format('woff2');unicode-range:{rng};}}")
    return "\n".join(out)


def build():
    shell = (SRC / "shell.html").read_text(encoding="utf-8")
    deck = json.loads((ROOT / "samples" / "sample-deck.hacek.json").read_text(encoding="utf-8"))
    files = {name: base64.b64encode((ROOT / "samples" / name).read_bytes()).decode("ascii") for name in SAMPLE_FILES}
    sample = json.dumps({"deck": deck, "files": files}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    parts = {
        "/*{{FONTS}}*/": font_faces(),
        "/*{{STYLE}}*/": (SRC / "style.css").read_text(encoding="utf-8"),
        "<!--{{SCENE}}-->": (SRC / "scene.svg").read_text(encoding="utf-8"),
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
