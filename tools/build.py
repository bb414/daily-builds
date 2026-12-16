"""Puts the app together: everything in src/ and vendor/ goes into one file,
app/index.html, which then works offline with nothing beside it."""
import base64
import gzip
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
VENDOR = ROOT / "vendor"

# The samples the app opens with, by the id the app looks for.
SAMPLES = {"app-list": "lido-notices.csv", "app-photo": "noticeboard.jpg", "app-poster": "gala poster.pdf"}
EXPORTS = re.compile(r"^(?:async )?(?:function|class) (\w+)|^const ([A-Z][A-Z_]+) =", re.M)


def model_source():
    parts = [p.read_text(encoding="utf-8").strip() for p in sorted((SRC / "model").glob("*.js"))]
    body = "\n\n".join(parts)
    names = [a or b for a, b in EXPORTS.findall(body)]
    return (
        "/* MODEL START */\n" + body +
        "\n\nif (typeof module !== 'undefined' && module.exports) module.exports = { " + ", ".join(names) + " };\n/* MODEL END */"
    )


def b64(path):
    return base64.b64encode(path.read_bytes()).decode()


def packed(path):
    return base64.b64encode(gzip.compress(path.read_bytes(), 9, mtime=0)).decode()


def main():
    html = (SRC / "index.html").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8")
    for name in ("Jost-500.ttf", "Jost-700.ttf", "AlbertSans-400.woff2", "AlbertSans-600.woff2"):
        css = css.replace("{{" + name + "}}", b64(VENDOR / "fonts" / name))
    ui = "\n\n".join(p.read_text(encoding="utf-8").strip() for p in sorted((SRC / "ui").glob("*.js")))
    samples = ['<script type="text/plain" id="%s">%s</script>' % (name, b64(ROOT / "samples" / file)) for name, file in SAMPLES.items()]
    fill = {
        "css": css,
        "model": model_source(),
        "ui": ui,
        "pdfjs": packed(VENDOR / "pdf.min.js"),
        "pdfworker": packed(VENDOR / "pdf.worker.min.js"),
        "samples": "\n".join(samples),
    }
    for key, value in fill.items():
        html = html.replace("{{" + key + "}}", value)
    left = re.findall(r"\{\{[\w.-]+\}\}", html)
    if left:
        raise SystemExit("Nothing to fill in for " + ", ".join(left))
    out = ROOT / "app" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print("app/index.html", round(out.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    main()
