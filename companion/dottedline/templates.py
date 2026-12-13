"""Forms you sign again and again: recognising a saved form and putting the
marks where you put them last time. A port of the matching part of the
browser app's model (formFingerprint, matchTemplate, bestTemplate,
applyTemplate, validMarks and validTemplates), so a kit saved from the app
signs the same forms in the same places here.

This is what lets the companion sign a folder of scans, such as a weekly
timesheet scanned on a phone: the companion cannot find lines on a scan,
but it can recognise the form from its page size and file name pattern.
"""
import re

from .common import clamp, js_round
from .marks import new_mark
from .spots import text_lines

MARK_KINDS = ("signature", "initials", "date", "name", "text", "tick")


def name_stem(name):
    """A file name with its numbers taken out: "timesheet-week-49.pdf" gives "timesheet week #"."""
    s = re.sub(r"\.pdf$", "", str(name or "").lower())
    s = re.sub(r"\d+", "#", s)
    s = re.sub(r"[^a-z#]+", " ", s)
    s = re.sub(r"(# ?)+", "# ", s)
    return s.strip()


def form_fingerprint(pages, name):
    """What a form looks like: page sizes, its first words, its drawn lines and its file name pattern."""
    words = []
    for p in pages[:2]:
        for line in text_lines(p.get("items") or []):
            for w in re.split(r"[^a-zÀ-ɏ]+", line["text"].lower()):
                if len(w) > 2 and len(words) < 160 and w not in words:
                    words.append(w)
    return {
        "pages": len(pages),
        "sizes": [[js_round(p["W"]), js_round(p["H"])] for p in pages],
        "words": words,
        "lines": [[js_round(ln["y"]) for ln in (p.get("lines") or [])] for p in pages[:3]],
        "stem": name_stem(name),
    }


def _share_matched(a, b, tol):
    if not a or not b:
        return 0
    used, hits = set(), 0
    for v in a:
        for i, w in enumerate(b):
            if i not in used and abs(w - v) <= tol:
                used.add(i)
                hits += 1
                break
    return hits / max(len(a), len(b))


def match_template(fp, tpl):
    """{score (0 to 1), why} for how well a document matches a saved form."""
    t = tpl["fp"]
    need = max([m["page"] for m in tpl["marks"]] or [0])
    if fp["pages"] <= need:
        return {"score": 0, "why": "it has fewer pages"}
    for i in range(need + 1):
        a = fp["sizes"][i] if i < len(fp["sizes"]) else None
        b = t["sizes"][i] if i < len(t["sizes"]) else None
        if not a or not b or abs(a[0] - b[0]) > 3 or abs(a[1] - b[1]) > 3:
            return {"score": 0, "why": "its pages are a different size"}
    why, score = [], 0
    if len(fp["words"]) >= 8 and len(t["words"]) >= 8:
        common = len([w for w in fp["words"] if w in t["words"]])
        score = common / (len(fp["words"]) + len(t["words"]) - common)
        why.append("%d%% of its words match" % js_round(score * 100))
    elif len(fp["lines"][0] if fp["lines"] else []) >= 2 and len(t["lines"][0] if t["lines"] else []) >= 2:
        shares = [_share_matched(t["lines"][k], fp["lines"][k] or [], 4)
                  for k in range(min(len(fp["lines"]), len(t["lines"]))) if t["lines"][k]]
        score = sum(shares) / max(1, len(shares))
        why.append("%d%% of its drawn lines are in the same places" % js_round(score * 100))
    if fp["stem"] and fp["stem"] == t["stem"]:
        score = max(score, 0.45) + 0.2
        why.append("the file name follows the same pattern")
    if fp["pages"] == t["pages"]:
        score += 0.05
    return {"score": js_round(clamp(score, 0, 1), 3), "why": " and ".join(why) or "nothing in common"}


def best_template(fp, templates):
    """The saved form that matches best, if any scores 0.6 or more: {template, score, why} or None."""
    best = None
    for tpl in templates or []:
        m = match_template(fp, tpl)
        if m["score"] >= 0.6 and (best is None or m["score"] > best["score"]):
            best = {"template": tpl, "score": m["score"], "why": m["why"]}
    return best


def apply_template(tpl, pages):
    """Marks from a saved form, kept inside each page."""
    out = []
    for m in tpl["marks"]:
        if m["page"] >= len(pages):
            continue
        p = pages[m["page"]]
        w, h = min(m["w"], p["W"]), min(m["h"], p["H"])
        extra = {"template": tpl["id"]}
        if m.get("text"):
            extra["text"] = m["text"]
        out.append(new_mark(m["kind"], m["page"], {"x": clamp(m["x"], 0, p["W"] - w), "y": clamp(m["y"], 0, p["H"] - h),
                                                     "w": w, "h": h}, extra))
    return out


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def valid_marks(items):
    """Marks read from a file, keeping only well-formed ones."""
    out = []
    for m in items if isinstance(items, list) else []:
        if not isinstance(m, dict) or m.get("kind") not in MARK_KINDS:
            continue
        page = m.get("page")
        if not _number(page) or page != int(page) or page < 0:
            continue
        if not all(_number(m.get(k)) for k in ("x", "y", "w", "h")) or m["w"] <= 0 or m["h"] <= 0:
            continue
        mark = {"kind": m["kind"], "page": int(page), "x": m["x"], "y": m["y"], "w": m["w"], "h": m["h"]}
        if isinstance(m.get("text"), str) and m["text"]:
            mark["text"] = m["text"][:120]
        out.append(mark)
    return out


def valid_templates(items, problems):
    """Saved forms read from a kit; anything unreadable is left out with a note."""
    out = []
    for t in (items if isinstance(items, list) else [])[:50]:
        fp = t.get("fp") if isinstance(t, dict) else None
        ok = isinstance(fp, dict) and _number(fp.get("pages")) and all(isinstance(fp.get(k), list) for k in ("sizes", "words", "lines"))
        marks = valid_marks(t.get("marks")) if ok else []
        if not ok or not marks:
            problems.append("A saved form in the kit could not be read and was left out.")
            continue
        out.append({
            "id": str(t.get("id") or "t%d" % len(out)), "label": str(t.get("label") or "Saved form")[:80],
            "role": str(t["role"]) if t.get("role") else None,
            "created": str(t["created"])[:10] if t.get("created") else None,
            "fp": {"pages": fp["pages"],
                   "sizes": [[s[0] if _number(s[0]) else 0, s[1] if _number(s[1]) else 0] for s in fp["sizes"]],
                   "words": [str(w) for w in fp["words"]][:160],
                   "lines": [[v for v in ln if _number(v)] if isinstance(ln, list) else [] for ln in fp["lines"]],
                   "stem": str(fp.get("stem") or "")},
            "marks": marks,
        })
    return out
