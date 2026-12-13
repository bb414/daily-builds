"""Build the portfolio website from the index on main and the build and project branches.

Run from the repository root, with the branches fetched:

    git fetch --depth=1 origin '+refs/heads/build/*:refs/remotes/origin/build/*' \\
        '+refs/heads/project/*:refs/remotes/origin/project/*'
    python site/build_site.py --out _site

It reads two tables in README.md: the daily builds (branches named build/...)
and the larger projects and hackathons (branches named project/...). For each
row it takes the browser app, the screenshots and example outputs, the README
and (if there is one) FINDINGS.md from the branch. Source code is never
copied: the site shows each app and its write-up and links to the code.

Needs the `markdown` package; `Pillow` is optional and makes small thumbnails.
"""

import argparse
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys

import markdown

try:
    from PIL import Image
except ImportError:  # thumbnails fall back to the full screenshot
    Image = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# File types that are safe and useful to publish: the app and its media.
PUBLISH_EXT = {".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
               ".csv", ".json", ".txt", ".pdf"}
PUBLISH_DIRS = ("app/", "docs/", "examples/", "data/")
MAX_FILE_BYTES = 8 * 1024 * 1024
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# Screenshots are the bulk of the site. Big ones are resized and given a
# 256-colour palette, which keeps app screenshots sharp at a third of the size.
SHRINK_OVER_BYTES = 150 * 1024
MAX_IMAGE_WIDTH = 1400
# GitHub Pages sites should stay under 1 GB; warn well before that.
WARN_SITE_BYTES = 800 * 1024 * 1024
# Small, plain thumbnails for the index, made from each project's first screenshot.
THUMB_SIZE = (640, 400)
PAPER = (246, 245, 242)
# The home page index shows this many builds at a time.
INDEX_PAGE = 50

# The two kinds of work on the site. Daily builds are numbered, counted and
# shown on the calendar. Larger projects and hackathon entries have their own
# table in the README, their own branches and their own Projects page.
BUILD = {"key": "build", "prefix": "build/", "dir": "projects", "column": "theme"}
LARGER = {"key": "project", "prefix": "project/", "dir": "project", "column": "event"}


# ---------------------------------------------------------------------------
# Reading the repository
# ---------------------------------------------------------------------------

def git(*args, binary=False):
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return out.stdout if binary else out.stdout.decode("utf-8")


def branch_ref(branch):
    """Prefer the fetched remote branch, fall back to a local one."""
    for ref in ("origin/" + branch, branch):
        try:
            git("rev-parse", "--verify", "--quiet", ref + "^{commit}")
            return ref
        except subprocess.CalledProcessError:
            continue
    return None


def list_files(ref):
    return [f for f in git("ls-tree", "-r", "--name-only", ref).splitlines() if f]


def read_file(ref, path, binary=False):
    return git("show", "%s:%s" % (ref, path), binary=binary)


def blob_id(ref, path):
    return git("rev-parse", "%s:%s" % (ref, path)).strip()


def file_size(ref, path):
    return int(git("cat-file", "-s", "%s:%s" % (ref, path)).strip())


SEPARATOR_RE = re.compile(r"^\|(\s*:?-{3,}:?\s*\|)+$")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def read_tables(readme):
    """Every table in a Markdown file: the heading it sits under, its column names and its rows of cells."""
    lines = readme.splitlines()
    tables, heading, i = [], "", 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        elif line.startswith("|") and i + 1 < len(lines) and SEPARATOR_RE.match(lines[i + 1].strip()):
            columns = [c.lower() for c in split_row(line)]
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            tables.append({"heading": heading, "columns": columns, "rows": rows})
            continue
        i += 1
    return tables


def table_rows(readme, kind):
    """Rows of every table with the kind's column (Theme or Event) whose branch has the kind's prefix.

    Cells are read from both ends, so a stray | inside "What it does" cannot shift the rest."""
    column = kind["column"]
    rows = []
    for table in read_tables(readme):
        if column not in table["columns"] or "branch" not in table["columns"]:
            continue
        for cells in table["rows"]:
            if len(cells) < 6:
                continue
            m = re.search(r"\[([^\]]+)\]", cells[-1])
            branch = (m.group(1) if m else cells[-1]).strip("` ")
            if not branch.startswith(kind["prefix"]):
                continue
            rows.append({"date": cells[0], "name": cells[1], "what": " | ".join(cells[2:-3]), column: cells[-3],
                         "stack": cells[-2], "branch": branch})
    return rows


def parse_table(readme):
    """Rows of the daily builds table: date, name, what, theme, stack, branch."""
    return table_rows(readme, BUILD)


def parse_projects_table(readme):
    """Rows of the larger projects and hackathons table: date, name, what, event, stack, branch."""
    return table_rows(readme, LARGER)


def valid_date(text):
    if not DATE_RE.fullmatch(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------------------
# Categories, summaries and slugs
# ---------------------------------------------------------------------------

def load_config():
    with open(os.path.join(HERE, "site.json"), encoding="utf-8") as f:
        return json.load(f)


def categorise(theme, branch, config):
    """The first category whose keywords appear in the theme, unless overridden."""
    override = config.get("categoryOverrides", {}).get(branch)
    if override:
        return override
    low = theme.lower()
    for cat in config["categories"]:
        if any(k in low for k in cat["keywords"]):
            return cat["id"]
    return "other"


def slugify(branch):
    return re.sub(r"[^a-z0-9-]+", "-", branch.split("/", 1)[-1].lower()).strip("-")


def strip_md(text):
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return text.strip()


def shorten(text, limit=190):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:(")
    return cut + "…"


DISCLAIMER_RE = re.compile(r"illustrative|not legal advice|not financial advice|disclaimer", re.I)


def opening_paragraphs(readme_text, limit=4):
    """The first few plain paragraphs after the title, stopping at the first heading."""
    paras, cur, seen_h1 = [], [], False
    for line in readme_text.splitlines():
        if line.startswith("# ") and not seen_h1:
            seen_h1 = True
            continue
        if not seen_h1:
            continue
        if line.startswith("#"):
            break
        if not line.strip() or line.startswith(("!", "|", "-", "<", "```", "*   ")):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            if len(paras) >= limit:
                break
            continue
        cur.append(line.strip())
    if cur and len(paras) < limit:
        paras.append(" ".join(cur))
    return paras


def tagline(readme_text, what, override=None):
    """A one-line hook for cards: the README's bold opening question if it has one,
    else the first sentence of its opening, skipping disclaimers; else the index summary."""
    if override:
        return override
    paras = opening_paragraphs(readme_text)
    for para in paras:
        whole = re.fullmatch(r"\*\*(.+?)\*\*", para)
        if whole and not DISCLAIMER_RE.search(whole.group(1)):
            return shorten(whole.group(1))
    for para in paras:
        lead = re.match(r"\*\*(.+?)\*\*\s*(.*)", para)
        if lead and DISCLAIMER_RE.search(lead.group(1)):
            continue  # a disclaimer paragraph: look further
        if lead and len(lead.group(1)) >= 25:
            return shorten(strip_md(lead.group(1)))
        sentence = re.split(r"(?<=[.?!])\s", strip_md(para), maxsplit=1)[0]
        if len(sentence) > 30 and not DISCLAIMER_RE.search(sentence):
            return shorten(sentence)
    return shorten(strip_md(what))


def first_image(readme_text, published):
    """The first screenshot the README shows that we publish, else the first in docs/."""
    for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)\)|<img[^>]+src=\"([^\"]+)\"", readme_text):
        path = (m.group(1) or m.group(2)).lstrip("./")
        if path in published and path.lower().endswith(IMAGE_EXT):
            return path
    for path in sorted(published):
        if path.startswith("docs/") and path.lower().endswith(IMAGE_EXT):
            return path
    return None


# ---------------------------------------------------------------------------
# Markdown to HTML, keeping only links that work on the public site
# ---------------------------------------------------------------------------

LINK_RE = re.compile(r"<a\s+([^>]*?)href=\"([^\"]*)\"([^>]*)>(.*?)</a>", re.S)
IMG_RE = re.compile(r"<img\s+[^>]*?src=\"([^\"]*)\"[^>]*>", re.S)


def render_markdown(text, published, page_map, drop_lead=None, source=None):
    """Render and rewrite links so every link works on the site.

    Published files and pages stay. When the repository is public, `source`
    ({"url", "branch", "files"}) sends links to code and other files to GitHub;
    otherwise they become plain text. The title is dropped (the page shows its
    own), and so is a bold opening line that repeats the tagline shown above it."""
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"], output_format="html")
    body = re.sub(r"<h1>.*?</h1>\s*", "", body, count=1, flags=re.S)
    if drop_lead:
        lead = re.match(r"\s*<p><strong>(.*?)</strong></p>\s*", body, re.S)
        if lead and html.unescape(re.sub(r"<[^>]+>", "", lead.group(1))).strip() == drop_lead.rstrip("\u2026").strip():
            body = body[lead.end():]

    def fix_href(target):
        if target.startswith("#") or target.startswith("mailto:"):
            return target
        if re.match(r"https?://", target):
            if "github.com/bb414/daily-builds" in target and not source:
                return None  # the repository is private
            return target
        path, _, frag = target.partition("#")
        path = path.lstrip("./")
        if path in page_map:
            return page_map[path] + ("#" + frag if frag else "")
        if path in published:
            return path + ("#" + frag if frag else "")
        if source:
            clean = path.rstrip("/")
            if clean in source["files"]:
                return "%s/blob/%s/%s" % (source["url"], source["branch"], clean) + ("#" + frag if frag else "")
            if any(f.startswith(clean + "/") for f in source["files"]):
                return "%s/tree/%s/%s" % (source["url"], source["branch"], clean)
        return None

    def link(m):
        new = fix_href(html.unescape(m.group(2)))
        if new is None:
            return '<span class="was-link">%s</span>' % m.group(4)
        ext = ' target="_blank" rel="noopener"' if re.match(r"https?://", new) else ""
        return '<a %shref="%s"%s%s>%s</a>' % (m.group(1), html.escape(new, quote=True), m.group(3), ext, m.group(4))

    def img(m):
        src = html.unescape(m.group(1)).lstrip("./")
        if src in published:
            tag = m.group(0)
            return tag if "loading=" in tag else tag.replace("<img ", '<img loading="lazy" ', 1)
        return ""

    body = LINK_RE.sub(link, body)
    body = IMG_RE.sub(img, body)
    body = body.replace("<table>", '<div class="table-scroll"><table>').replace("</table>", "</table></div>")
    return body


# ---------------------------------------------------------------------------
# Reading a branch
# ---------------------------------------------------------------------------

def read_branch(row, kind, out, config, cache=None):
    """Publish one branch's app, screenshots and examples, and return what its pages need.

    Returns None when the branch has not been fetched."""
    ref = branch_ref(row["branch"])
    if not ref:
        return None
    slug = slugify(row["branch"])
    dest = os.path.join(out, kind["dir"], slug)
    os.makedirs(dest)
    files = list_files(ref)
    published = set()
    for path in files:
        ext = os.path.splitext(path)[1].lower()
        if not path.startswith(PUBLISH_DIRS) or ext not in PUBLISH_EXT:
            continue
        if file_size(ref, path) > MAX_FILE_BYTES:
            continue
        target = os.path.join(dest, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        cached = os.path.join(cache, blob_id(ref, path) + ext) if cache and ext in (".png", ".jpg", ".jpeg") else None
        if cached and os.path.exists(cached):
            shutil.copyfile(cached, target)
        else:
            with open(target, "wb") as f:
                f.write(read_file(ref, path, binary=True))
            if ext in (".png", ".jpg", ".jpeg"):
                shrink_image(target)
                if cached:
                    shutil.copyfile(target, cached)
        published.add(path)
    app = "app/index.html" if "app/index.html" in published else next(
        (p for p in sorted(published) if p.startswith("app/") and p.endswith(".html")), None)
    readme_text = read_file(ref, "README.md") if "README.md" in files else ""
    findings_text = read_file(ref, "FINDINGS.md") if "FINDINGS.md" in files else ""
    page_map = {"README.md": "index.html"}
    if findings_text:
        page_map["FINDINGS.md"] = "findings.html"
    repo = config.get("repo", {})
    source = ({"url": repo["url"].rstrip("/"), "branch": row["branch"], "files": set(files)}
              if repo.get("public") and repo.get("url") else None)

    shot = first_image(readme_text, published)
    thumb = None
    if shot:
        target = os.path.join(dest, "thumb.jpg")
        thumb_cache = os.path.join(cache, "thumb-v1-%s.jpg" % blob_id(ref, shot)) if cache else None
        if thumb_cache and os.path.exists(thumb_cache):
            shutil.copyfile(thumb_cache, target)
            made = True
        else:
            made = make_thumb(os.path.join(dest, shot), target)
            if made and thumb_cache:
                shutil.copyfile(target, thumb_cache)
        thumb = "%s/%s/%s" % (kind["dir"], slug, "thumb.jpg" if made else shot)

    line = tagline(readme_text, row["what"], config.get("taglines", {}).get(row["branch"]))
    caps = image_captions(readme_text)
    shown = [m.group(1) or m.group(2) for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)\)|<img[^>]+src=\"([^\"]+)\"", readme_text)]
    order = [x.lstrip("./") for x in shown if x.lstrip("./") in published and x.lower().endswith(IMAGE_EXT)]
    order += sorted(x for x in published if x.startswith("docs/") and x.lower().endswith(IMAGE_EXT) and x not in order)
    shots = []
    for x in order:
        if x not in [pair[0] for pair in shots]:
            shots.append((x, caption_for(x, caps)))
    return {
        "kind": kind["key"], "slug": slug, "branch": row["branch"], "date": row["date"], "name": strip_md(row["name"]),
        "what": strip_md(row["what"]), "stack": strip_md(row["stack"]), "tagline": line,
        "url": "%s/%s/index.html" % (kind["dir"], slug), "app": app, "shot": shot, "thumb": thumb,
        "findings": bool(findings_text), "shots": shots,
        "code": "%s/tree/%s" % (source["url"], row["branch"]) if source else None,
        "_readme": render_markdown(readme_text, published, page_map, line, source) if readme_text else "",
        "_findings": render_markdown(findings_text, published, page_map, None, source) if findings_text else "",
    }


def build(out, config, cache=None):
    """Write the whole site into `out`. Returns the daily builds, the branches skipped and the larger projects."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    cats = {c["id"]: c for c in config["categories"]}
    cats["other"] = {"id": "other", "name": "Other", "keywords": [], "blurb": "Projects outside the usual themes."}

    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, BUILD["dir"]))
    shutil.copytree(os.path.join(HERE, "static"), os.path.join(out, "static"))

    projects, larger, skipped = [], [], []
    for kind, rows, found in ((BUILD, parse_table(readme), projects), (LARGER, parse_projects_table(readme), larger)):
        for row in rows:
            if not valid_date(row["date"]):
                skipped.append((row["branch"], "its date is not written as YYYY-MM-DD"))
                continue
            entry = read_branch(row, kind, out, config, cache)
            if entry is None:
                skipped.append((row["branch"], "the branch was not found (fetch the branches first)"))
                continue
            if kind is BUILD:
                entry["theme"] = strip_md(row["theme"])
                entry["category"] = categorise(row["theme"], row["branch"], config)
            else:
                event = strip_md(row["event"])
                entry["event"] = "" if event in ("-", "") else event
                entry["winner"] = "winner" in event.lower()
            found.append(entry)

    # Newest first; ties keep the order of the index (newest first within a day).
    # Daily builds are numbered from the very first one; larger projects are not numbered.
    projects.sort(key=lambda p: p["date"], reverse=True)
    larger.sort(key=lambda p: p["date"], reverse=True)
    for i, p in enumerate(projects):
        p["number"] = len(projects) - i
    for group in (projects, larger):
        for i, p in enumerate(group):
            newer = group[i - 1] if i > 0 else None
            older = group[i + 1] if i + 1 < len(group) else None
            write_entry(out, p, newer, older, cats, config)

    write_index(out, projects, larger, cats, config)
    write_projects(out, larger, config)
    write_archive(out, projects, cats, config)
    write_about(out, projects, cats, config)
    public = lambda group: [{k: v for k, v in p.items() if not k.startswith("_")} for p in group]
    with open(os.path.join(out, "projects.json"), "w", encoding="utf-8") as f:
        json.dump({"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "projects": public(projects), "larger": public(larger)}, f, indent=1)
    return projects, skipped, larger


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

def shrink_image(path):
    """Resize and compress a large screenshot in place, keeping its file name."""
    if Image is None or os.path.getsize(path) <= SHRINK_OVER_BYTES:
        return
    try:
        with Image.open(path) as im:
            fmt = im.format
            im = im.convert("RGB")
            if im.width > MAX_IMAGE_WIDTH:
                im = im.resize((MAX_IMAGE_WIDTH, round(im.height * MAX_IMAGE_WIDTH / im.width)), Image.LANCZOS)
            if fmt == "PNG":
                im = im.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
                im.save(path, "PNG", optimize=True)
            else:
                im.save(path, "JPEG", quality=82, optimize=True, progressive=True)
    except (OSError, ValueError):
        pass  # leave the original if it cannot be processed


def make_thumb(src, dest, size=THUMB_SIZE):
    """A plain thumbnail: the top-left corner of a desktop screenshot at a legible size,
    or the top of a phone screenshot on a pale ground."""
    if Image is None:
        return False
    try:
        W, H = size
        thumb = Image.new("RGB", size, PAPER)
        with Image.open(src) as im:
            im = im.convert("RGB")
            if im.height > im.width * 1.3:      # a phone screenshot
                w = round(W * 0.42)
                shot = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
                top = round(H * 0.08)
                thumb.paste(shot.crop((0, 0, w, min(shot.height, H - top))), ((W - w) // 2, top))
            else:                               # a desktop screenshot
                cw = min(im.width, 1200)
                ch = min(im.height, round(cw * H / W))
                crop = im.crop((0, 0, cw, ch)).resize((W, max(1, round(ch * W / cw))), Image.LANCZOS)
                thumb.paste(crop, (0, 0))
        thumb.save(dest, "JPEG", quality=80, optimize=True, progressive=True)
        return True
    except (OSError, ValueError):
        return False


def site_size(out):
    total = 0
    for folder, _dirs, files in os.walk(out):
        for name in files:
            total += os.path.getsize(os.path.join(folder, name))
    return total


def image_captions(readme_text):
    """Alt text the README gives each screenshot, used as captions in the tour."""
    caps = {}
    for m in re.finditer(r"!\[([^\]]*)\]\(([^)\s]+)\)", readme_text):
        caps.setdefault(m.group(2).lstrip("./"), m.group(1))
    for m in re.finditer(r"<img[^>]*>", readme_text):
        src = re.search(r'src="([^"]+)"', m.group(0))
        alt = re.search(r'alt="([^"]*)"', m.group(0))
        if src:
            caps.setdefault(src.group(1).lstrip("./"), alt.group(1) if alt else "")
    return caps


def caption_for(path, caps):
    text = caps.get(path) or ""
    if not text:
        stem = os.path.splitext(os.path.basename(path))[0]
        text = re.sub(r"[-_]+", " ", stem).strip().capitalize()
    return text


# ---------------------------------------------------------------------------
# Page templates
# ---------------------------------------------------------------------------

def esc(text):
    return html.escape(str(text), quote=True)


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


ARROW = '<svg class="ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h9M8.5 4.5 12 8l-3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'
EXTERNAL = '<svg class="ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M5 11 11 5M6 4.5h5.5V10" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'
SEARCH = '<svg class="ic" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m10.5 10.5 3 3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>'

NAV = [("builds", "index.html", "Daily builds"), ("projects", "projects.html", "Projects"),
       ("archive", "archive.html", "By month"), ("about", "about.html", "About")]


def page(title, body, depth, description, config, current=""):
    up = "../" * depth
    nav = "".join('<a href="%s%s"%s>%s</a>' % (up, href, ' aria-current="page"' if key == current else "", label)
                  for key, href, label in NAV)
    foot_links = "".join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(l["url"]), esc(l["label"]))
                         for l in config.get("links", []))
    return """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="%(desc)s">
<meta name="theme-color" content="#ffffff">
<meta name="color-scheme" content="light">
<link rel="preload" href="%(up)sstatic/fonts/instrument-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="%(up)sstatic/style.css">
<link rel="icon" href="%(up)sstatic/icon.svg" type="image/svg+xml">
</head>
<body>
<a class="skip" href="#main">Skip to the content</a>
<header class="site-head"><div class="wrap head-row">
<a class="brand" href="%(up)sindex.html">%(name)s</a>
<nav class="site-nav" aria-label="Site">%(nav)s</nav>
</div></header>
<main id="main">
%(body)s
</main>
<footer class="site-foot"><div class="wrap foot-row">
<div><p class="foot-name">%(name)s</p><p>%(foot)s</p></div>
<nav aria-label="Footer">%(navfoot)s%(links)s</nav>
</div></footer>
</body>
</html>
""" % {"title": esc(title), "desc": esc(description), "up": up, "name": esc(config["name"]), "nav": nav,
       "navfoot": "".join('<a href="%s%s">%s</a>' % (up, href, label) for _k, href, label in NAV),
       "links": foot_links, "body": body, "foot": esc(config["footer"])}


def fmt_date(iso, short=False):
    d = datetime.date.fromisoformat(iso)
    return "%d %s %d" % (d.day, d.strftime("%b" if short else "%B"), d.year)


def topic_name(cats, cid):
    return cats.get(cid, cats["other"])["name"]


def thumb_html(p, up="", cls="thumb"):
    if p.get("thumb"):
        return '<span class="%s"><img src="%s%s" alt="" loading="lazy" width="640" height="400"></span>' % (cls, up, esc(p["thumb"]))
    return '<span class="%s blank" aria-hidden="true"></span>' % cls


def entry_html(p, cats, up=""):
    """One daily build in an index list. Mirrors entry() in static/site.js."""
    return ('<li class="entry"><a href="%(up)s%(url)s"><span class="e-num"><span class="sr-only">No. </span>%(num)03d</span>'
            '<time class="e-date" datetime="%(date)s">%(nice)s</time>%(thumb)s'
            '<span class="e-main"><span class="e-title">%(name)s</span><span class="e-tag">%(tag)s</span></span>'
            '<span class="e-topic">%(topic)s</span></a></li>') % {
        "up": up, "url": esc(p["url"]), "num": p["number"], "date": esc(p["date"]), "nice": esc(fmt_date(p["date"], True)),
        "thumb": thumb_html(p, up, "thumb e-thumb"), "name": esc(p["name"]), "tag": esc(p["tagline"]),
        "topic": esc(topic_name(cats, p["category"]))}


INDEX_HEAD = ('<div class="index-head" aria-hidden="true"><span>No.</span><span>Date</span><span></span>'
              '<span>Build</span><span>Topic</span></div>')


def feature_html(p, cats, label=""):
    """A build in the 'Start here' row."""
    return ('<li class="feature"><a href="%(url)s">%(thumb)s<span class="f-meta">%(label)s<span>No. %(num)03d</span>'
            '<time datetime="%(date)s">%(nice)s</time></span><span class="f-title">%(name)s</span>'
            '<span class="f-tag">%(tag)s</span><span class="f-topic">%(topic)s</span></a></li>') % {
        "url": esc(p["url"]), "thumb": thumb_html(p, "", "thumb f-thumb"),
        "label": '<span class="f-label">%s</span>' % esc(label) if label else "", "num": p["number"],
        "date": esc(p["date"]), "nice": esc(fmt_date(p["date"], True)), "name": esc(p["name"]),
        "tag": esc(p["tagline"]), "topic": esc(topic_name(cats, p["category"]))}


def event_html(p, cls="event"):
    """The event a larger project was made for, with a winner badge when it won."""
    if not p.get("event"):
        return ""
    text, badge = p["event"], ""
    if p.get("winner"):
        m = re.fullmatch(r"(.+?)\s*\(\s*winners?\s*\)", text, re.I)
        if m:
            text = m.group(1)
        badge = '<span class="badge">Winner</span>'
    return '<span class="%s"><span>%s</span>%s</span>' % (cls, esc(text), badge)


def work_html(p, up=""):
    """A larger project in a list."""
    return ('<li class="work"><a href="%(up)s%(url)s">%(thumb)s<span class="w-body">%(event)s'
            '<span class="w-title">%(name)s</span><span class="w-tag">%(tag)s</span>'
            '<span class="w-meta"><time datetime="%(date)s">%(nice)s</time><span>%(stack)s</span></span></span></a></li>') % {
        "up": up, "url": esc(p["url"]), "thumb": thumb_html(p, up, "thumb w-thumb"), "event": event_html(p, "event w-event"),
        "name": esc(p["name"]), "tag": esc(p["tagline"]), "date": esc(p["date"]), "nice": esc(fmt_date(p["date"])),
        "stack": esc(p["stack"])}


def write_entry(out, p, newer, older, cats, config):
    """The page for one daily build or larger project: tabs to try it, read how it works and the findings, and a tour."""
    is_build = p["kind"] == "build"
    up = "../../"
    tabs, panels = [], []

    def add(key, label, body):
        tabs.append('<button type="button" role="tab" id="tab-%s" aria-controls="panel-%s" data-tab="%s">%s</button>' % (key, key, key, esc(label)))
        panels.append('<section class="tab-panel" role="tabpanel" id="panel-%s" aria-labelledby="tab-%s" tabindex="0">%s</section>' % (key, key, body))

    if p["app"]:
        fine = ("Everything runs on your device with synthetic data. Nothing you enter is sent anywhere." if is_build
                else "The app runs in your browser, served from this site.")
        add("try", "Try it", (
            '<div class="wrap"><div class="frame"><div class="frame-bar">'
            '<span class="frame-title">%(name)s<span>, running in your browser</span></span>'
            '<a class="frame-link" href="%(app)s" target="_blank" rel="noopener">Full screen %(ext)s</a></div>'
            '<iframe src="%(app)s" title="%(name)s: the interactive app" allow="clipboard-write; fullscreen"></iframe></div>'
            '<p class="fine">%(fine)s</p></div>') % {"app": esc(p["app"]), "name": esc(p["name"]), "ext": EXTERNAL, "fine": esc(fine)})

    when = '<time datetime="%s">%s</time>' % (esc(p["date"]), esc(fmt_date(p["date"])))
    if is_build:
        topic = '<a href="%sindex.html#category=%s">%s</a>' % (up, esc(p["category"]), esc(topic_name(cats, p["category"])))
        facts = [("Daily build", "No. %03d" % p["number"]), ("Published", when), ("Topic", topic)]
    else:
        facts = [("Project", '<a href="%sprojects.html">Larger project</a>' % up)]
        if p.get("event"):
            facts.append(("Event", event_html(p)))
        facts.append(("Date", when))
    facts.append(("Built with", esc(p["stack"])))
    if p.get("code"):
        facts.append(("Source code", '<a href="%s" target="_blank" rel="noopener">On GitHub %s</a>' % (esc(p["code"]), EXTERNAL)))
    aside = ('<aside class="facts"><dl>%s</dl><details><summary>The whole project in one sentence</summary><p>%s</p></details></aside>') % (
        "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), v) for k, v in facts), esc(p["what"]))
    add("how", "How it works", '<div class="wrap read-grid"><article class="prose">%s</article>%s</div>' % (p["_readme"], aside))
    if p["findings"]:
        add("findings", "Findings", '<div class="wrap read-grid"><article class="prose">%s</article>%s</div>' % (p["_findings"], aside))
    if p["shots"]:
        steps = []
        n = len(p["shots"])
        for i, (path, cap) in enumerate(p["shots"]):
            steps.append('<figure class="tour-step"><img src="%s" alt="%s" loading="lazy"><figcaption><span class="step-no">%d / %d</span>%s</figcaption></figure>' % (
                esc(path), esc(cap), i + 1, n, esc(cap)))
        intro = ("A walk through the app, one screen at a time." if p["app"]
                 else "This project has no app to run here, so this tour shows what it does, one screen at a time.")
        add("tour", "Screenshots" if p["app"] else "Tour", (
            '<div class="wrap"><p class="tour-intro">%s</p><div class="tour">%s'
            '<div class="tour-nav" hidden><button type="button" class="btn" data-move="-1">Previous</button>'
            '<span class="tour-pos" aria-live="polite"></span><button type="button" class="btn" data-move="1">Next</button></div></div></div>') % (
                intro, "".join(steps)))

    actions = []
    if p["app"]:
        actions.append('<a class="btn primary" href="#try">Try it live %s</a>' % ARROW)
        actions.append('<a class="btn" href="%s" target="_blank" rel="noopener">Open full screen %s</a>' % (esc(p["app"]), EXTERNAL))
    elif p["shots"]:
        actions.append('<a class="btn primary" href="#tour">Take the tour %s</a>' % ARROW)
    if p["findings"]:
        actions.append('<a class="btn" href="#findings">Read the findings</a>')
    if p.get("code"):
        actions.append('<a class="btn" href="%s" target="_blank" rel="noopener">View the code %s</a>' % (esc(p["code"]), EXTERNAL))
    if is_build:
        crumbs = ('<a href="%sindex.html#archive">Daily builds</a><span aria-hidden="true">/</span>'
                  '<a href="%sindex.html#category=%s">%s</a>') % (up, up, esc(p["category"]), esc(topic_name(cats, p["category"])))
        meta = '<span class="p-kind">Daily build</span><span>No. %03d</span>%s' % (p["number"], when)
        event = ""
    else:
        crumbs = '<a href="%sprojects.html">Projects</a>' % up
        meta = '<span class="p-kind">Project</span>%s' % when
        event = event_html(p, "event p-event")
    head = ('<section class="page-head"><div class="wrap"><nav class="crumbs" aria-label="Breadcrumb">%(crumbs)s</nav>'
            '%(event)s<h1>%(name)s</h1><p class="lede">%(tag)s</p><p class="p-meta">%(meta)s</p>'
            '<div class="actions">%(actions)s</div></div></section>') % {
        "crumbs": crumbs, "event": event, "name": esc(p["name"]), "tag": esc(p["tagline"]), "meta": meta, "actions": "".join(actions)}
    word = "build" if is_build else "project"
    nav = '<nav class="prev-next" aria-label="More %ss">' % word
    nav += ('<a class="older" href="%s%s"><span>Previous %s</span>%s</a>' % (up, esc(older["url"]), word, esc(older["name"]))) if older else "<span></span>"
    nav += ('<a class="newer" href="%s%s"><span>Next %s</span>%s</a>' % (up, esc(newer["url"]), word, esc(newer["name"]))) if newer else "<span></span>"
    nav += "</nav>"
    note = config["projectNote"] if is_build else config.get("projectsNote", "")
    body = (head + '<div class="wrap tabs-row"><div class="tabs" role="tablist" aria-label="%s">%s</div></div>' % (esc(p["name"]), "".join(tabs)) +
            "".join(panels) + '<div class="wrap">%s%s</div>' % ('<p class="note">%s</p>' % esc(note) if note else "", nav) +
            '<script src="%sstatic/project.js"></script>' % up)
    current = "builds" if is_build else "projects"
    folder = os.path.join(out, os.path.dirname(p["url"]))
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(page("%s | %s" % (p["name"], config["name"]), body, 2, p["tagline"], config, current))
    if p["findings"]:
        fbody = ('<section class="page-head"><div class="wrap"><nav class="crumbs" aria-label="Breadcrumb">%(crumbs)s'
                 '<span aria-hidden="true">/</span><a href="index.html">%(name)s</a></nav>'
                 '<h1>Findings</h1><p class="lede">%(name)s</p><div class="actions">%(app)s<a class="btn" href="index.html#how">How it works</a></div></div></section>'
                 '<div class="wrap read-grid single"><article class="prose">%(body)s</article></div>') % {
            "crumbs": crumbs, "name": esc(p["name"]), "body": p["_findings"],
            "app": ('<a class="btn primary" href="index.html#try">Try it live %s</a>' % ARROW) if p["app"] else ""}
        with open(os.path.join(folder, "findings.html"), "w", encoding="utf-8") as f:
            f.write(page("Findings: %s | %s" % (p["name"], config["name"]), fbody, 2, p["tagline"], config, current))


def year_grid(projects, config, today=None):
    """One square per day of the first year, shaded by how many daily builds that day has."""
    length = int(config.get("yearLength", 365))
    if not projects:
        return "", 0
    start = datetime.date.fromisoformat(min(p["date"] for p in projects))
    today = today or datetime.date.today()
    per_day = {}
    for p in projects:
        per_day[p["date"]] = per_day.get(p["date"], 0) + 1
    year = (today - start).days // length
    first = start + datetime.timedelta(days=year * length)
    day_no = min((today - first).days + 1, length)
    cells = ['<span class="d pad"></span>' for _ in range(first.weekday())]
    for i in range(length):
        d = first + datetime.timedelta(days=i)
        n = per_day.get(d.isoformat(), 0)
        if d > today:
            cls = "d future"
        else:
            cls = "d l%d" % (0 if n == 0 else 1 if n == 1 else 2 if n <= 3 else 3 if n <= 6 else 4)
        label = "%s: %d build%s" % (fmt_date(d.isoformat()), n, "" if n == 1 else "s") if d <= today else ""
        cells.append('<span class="%s"%s></span>' % (cls, ' title="%s"' % esc(label) if label else ""))
    total = sum(per_day.values())
    days_with = sum(1 for k in per_day if first.isoformat() <= k <= today.isoformat())
    summary = "Year %d, day %d of %d: %s on %s so far." % (year + 1, day_no, length, plural(total, "build"), plural(days_with, "day"))
    html_out = ('<figure class="year"><figcaption><span>Year %d</span><span>Day %d of %d</span></figcaption>'
                '<div class="year-scroll"><div class="year-grid" role="img" aria-label="%s">%s</div></div>'
                '<div class="year-legend" aria-hidden="true"><span>None</span><i class="d l0"></i><i class="d l1"></i><i class="d l2"></i>'
                '<i class="d l3"></i><i class="d l4"></i><span>More</span></div></figure>') % (
        year + 1, day_no, length, esc(summary), "".join(cells))
    return html_out, day_no


def section_head(hid, title, aside=""):
    return '<div class="section-head"><h2 id="%s">%s</h2>%s</div>' % (hid, esc(title), aside)


def write_index(out, projects, larger, cats, config):
    counts = {}
    for p in projects:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    used = [c for c in cats.values() if counts.get(c["id"])]
    first = min((p["date"] for p in projects), default=None)
    by_branch = {p["branch"]: p for p in projects}
    latest = projects[0] if projects else None
    featured = [by_branch[b] for b in config.get("featured", []) if b in by_branch and by_branch[b] is not latest][:3]
    for p in projects[1:]:                      # top up with recent builds so the row is always full
        if len(featured) >= 3:
            break
        if p not in featured:
            featured.append(p)
    grid, day_no = year_grid(projects, config)
    data = [{"n": p["number"], "date": p["date"], "name": p["name"], "tag": p["tagline"], "what": p["what"], "theme": p["theme"],
             "cat": p["category"], "url": p["url"], "thumb": p["thumb"]} for p in projects]

    stats = [("Daily builds", str(len(projects))), ("Topics", str(len(used)))]
    if first:
        stats.append(("Started", esc(fmt_date(first, True))))
    if day_no:
        stats.append(("Day", "%d of %d" % (day_no, int(config.get("yearLength", 365)))))
    if larger:
        stats.append(("Larger projects", '<a href="projects.html">%d</a>' % len(larger)))
    if latest:
        stats.append(("Latest", '<a href="%s">%s</a>' % (esc(latest["url"]), esc(latest["name"]))))
    intro = ('<section class="intro"><div class="wrap"><h1>%s</h1><p class="lede">%s</p><dl class="stats">%s</dl></div></section>') % (
        esc(config["title"]), esc(config["tagline"]), "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), v) for k, v in stats))

    start = ""
    if latest:
        items = feature_html(latest, cats, "Newest") + "".join(feature_html(p, cats) for p in featured)
        start = ('<section class="section" aria-labelledby="h-start"><div class="wrap">%s<ol class="features">%s</ol></div></section>') % (
            section_head("h-start", "Start here", '<p class="head-note">The newest build and a few favourites.</p>'), items)
    works = ""
    if larger:
        works = ('<section class="section" aria-labelledby="h-larger"><div class="wrap">%s<ol class="works">%s</ol></div></section>') % (
            section_head("h-larger", "Larger projects", '<a class="text-link" href="projects.html">All projects %s</a>' % ARROW),
            "".join(work_html(p) for p in larger[:3]))

    options = '<option value="">All topics (%d)</option>' % len(projects)
    options += "".join('<option value="%s">%s (%d)</option>' % (esc(c["id"]), esc(c["name"]), counts[c["id"]]) for c in used)
    archive = ('<section class="section" id="archive" aria-labelledby="h-index"><div class="wrap">%(head)s'
               '<div class="filters"><label class="search">%(search)s<span class="sr-only">Search the builds</span>'
               '<input type="search" id="q" placeholder="Search, for example forecasting or AI Act" autocomplete="off"></label>'
               '<label class="select"><span class="sr-only">Topic</span><select id="topic">%(options)s</select></label>'
               '<label class="select"><span class="sr-only">Sort</span><select id="sort"><option value="new">Newest first</option>'
               '<option value="old">Oldest first</option><option value="az">A to Z</option></select></label>'
               '<div class="view" role="group" aria-label="Layout"><button type="button" id="view-list" aria-pressed="true">List</button>'
               '<button type="button" id="view-grid" aria-pressed="false">Grid</button></div></div>'
               '<p class="cat-blurb" id="cat-blurb"></p>'
               '<div class="index" id="index">%(ihead)s<ol class="entries" id="grid" data-page="%(page)d">%(rows)s</ol></div>'
               '<p class="empty" id="empty" hidden>No builds match. Try another word or topic.</p>'
               '<div class="more"><button type="button" class="btn" id="more" hidden>Show more</button></div>'
               '<noscript><p class="more"><a class="text-link" href="archive.html">See every build, month by month</a></p></noscript>'
               '</div></section>') % {
        "head": section_head("h-index", "Every daily build", '<p class="count" id="count" role="status" aria-live="polite">%s</p>' % plural(len(projects), "build")),
        "search": SEARCH, "options": options, "ihead": INDEX_HEAD, "page": INDEX_PAGE,
        "rows": "".join(entry_html(p, cats) for p in projects[:INDEX_PAGE])}
    topic_rows = "".join('<li><a href="#category=%s"><span>%s</span><span class="n">%d</span></a></li>' % (
        esc(c["id"]), esc(c["name"]), counts[c["id"]]) for c in used)
    topics = ('<section class="section" aria-labelledby="h-topics"><div class="wrap">%s<ul class="topic-index">%s</ul></div></section>') % (
        section_head("h-topics", "Topics", '<p class="head-note">Pick one to filter the list above.</p>'), topic_rows)
    challenge = ('<section class="section" aria-labelledby="h-chal"><div class="wrap">%s<div class="challenge"><div class="chal-copy"><p>%s</p>'
                 '<p><a class="text-link" href="about.html">How I make them %s</a></p></div>%s</div></div></section>') % (
        section_head("h-chal", "One a day, for a year"), esc(config["how"]), ARROW, grid)
    cat_data = {c["id"]: {"name": c["name"], "blurb": c.get("blurb", "")} for c in cats.values()}
    script = ('<script type="application/json" id="data">%s</script><script type="application/json" id="cats">%s</script>'
              '<script src="static/site.js"></script>') % (json.dumps(data).replace("</", "<\\/"), json.dumps(cat_data).replace("</", "<\\/"))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page("%s: %s" % (config["name"], config["title"]), intro + start + works + archive + topics + challenge + script,
                     0, config["tagline"], config, "builds"))


def write_projects(out, larger, config):
    """The Projects page: larger projects and hackathon entries, kept apart from the daily builds."""
    if larger:
        listing = '<ol class="works">%s</ol>' % "".join(work_html(p) for p in larger)
    else:
        listing = '<p class="empty-note">%s</p>' % esc(config.get("projectsEmpty", "Larger projects and hackathon work will appear here."))
    body = ('<section class="page-head"><div class="wrap"><h1>Projects</h1><p class="lede">%s</p></div></section>'
            '<div class="wrap"><div class="listing">%s</div></div>') % (esc(config.get("projectsIntro", "")), listing)
    with open(os.path.join(out, "projects.html"), "w", encoding="utf-8") as f:
        f.write(page("Projects | %s" % config["name"], body, 0, config.get("projectsIntro") or config["tagline"], config, "projects"))


def write_archive(out, projects, cats, config):
    months = {}
    for p in projects:
        months.setdefault(p["date"][:7], []).append(p)
    order = sorted(months, reverse=True)
    jump = "".join('<li><a href="#m-%s">%s</a> <span>%d</span></li>' % (
        esc(m), esc(datetime.date.fromisoformat(m + "-01").strftime("%B %Y")), len(months[m])) for m in order)
    parts = ['<section class="page-head"><div class="wrap"><h1>By month</h1><p class="lede">Every daily build, month by month. %d so far.</p>'
             '<ul class="jump" aria-label="Months">%s</ul></div></section><div class="wrap">' % (len(projects), jump)]
    for m in order:
        d = datetime.date.fromisoformat(m + "-01")
        n = len(months[m])
        parts.append('<section class="month section" id="m-%s" aria-labelledby="h-%s">%s<div class="index">%s<ol class="entries">%s</ol></div></section>' % (
            esc(m), esc(m), section_head("h-" + esc(m), d.strftime("%B %Y"), '<p class="count">%s</p>' % plural(n, "build")),
            INDEX_HEAD, "".join(entry_html(p, cats) for p in months[m])))
    parts.append("</div>")
    with open(os.path.join(out, "archive.html"), "w", encoding="utf-8") as f:
        f.write(page("By month | %s" % config["name"], "".join(parts), 0, config["tagline"], config, "archive"))


def write_about(out, projects, cats, config):
    paras = "".join("<p>%s</p>" % esc(t) for t in config["about"])
    counts = {}
    for p in projects:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    topics = "".join('<li><a href="index.html#category=%s">%s</a><span>%d</span></li>' % (esc(c["id"]), esc(c["name"]), counts[c["id"]])
                     for c in cats.values() if counts.get(c["id"]))
    body = ('<section class="page-head"><div class="wrap"><h1>About</h1><p class="lede">%s</p></div></section>'
            '<div class="wrap read-grid"><article class="prose">%s<h2>How I make them</h2><p>%s</p></article>'
            '<aside class="facts"><h2 class="facts-title">Topics so far</h2><ul class="topic-list">%s</ul></aside></div>') % (
        esc(config["tagline"]), paras, esc(config["how"]), topics)
    with open(os.path.join(out, "about.html"), "w", encoding="utf-8") as f:
        f.write(page("About | %s" % config["name"], body, 0, config["tagline"], config, "about"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="_site", help="folder to write the site to (default: _site)")
    ap.add_argument("--cache", help="folder that keeps shrunk screenshots between builds (optional)")
    args = ap.parse_args(argv)
    config = load_config()
    if args.cache:
        os.makedirs(args.cache, exist_ok=True)
    projects, skipped, larger = build(os.path.abspath(args.out), config, os.path.abspath(args.cache) if args.cache else None)
    size = site_size(args.out)
    print("Built %d daily build pages and %d project pages into %s (%.1f MB)" % (len(projects), len(larger), args.out, size / 1e6))
    if size > WARN_SITE_BYTES:
        print("Warning: the site is %.0f MB; GitHub Pages sites should stay under 1 GB. "
              "Lower MAX_IMAGE_WIDTH or publish fewer screenshots." % (size / 1e6), file=sys.stderr)
    for branch, why in skipped:
        print("Skipped %s: %s" % (branch, why), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
