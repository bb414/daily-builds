"""Finding the places to sign on a page, exactly as the browser app does.

A page is {W, H, items, fields, lines, hasText}: text items {str, x, base,
size, w} and form fields {type, name, box, signed} in display space, and
drawn lines {x1, x2, y} (the companion has none: the app finds those in a
picture of the page). find_spots returns the same spots as findSpots in
src/model.js, given the same page; the regular expressions below are the
app's, written so Python reads them the way JavaScript does (ASCII word
boundaries, JavaScript's idea of white space, $ meaning the very end).
"""
import re

from .common import WS, clamp, collate_key, js_len, js_round, js_trim

KIND_WORDS = [
    ("initials", re.compile(r"\binitial(l?ed|s)?\b", re.I | re.A)),
    ("signature", re.compile(r"\bsign(ed|ature|atures|ing)?\b(?!" + WS + r"+up)", re.I | re.A)),
    ("date", re.compile(r"\bdated?\b", re.I | re.A)),
    ("name", re.compile(r"\b(print(ed)?" + WS + r"+name|full" + WS + r"+name|name(" + WS + r"+in" + WS
                        + r"+capitals)?)\b", re.I | re.A)),
    ("text", re.compile(r"\b(position|job" + WS + r"+title|title|role|capacity)\b", re.I | re.A)),
]

ROLE_STOP = re.compile(r"(?:print|printed|full|your|the|this|office|use|please|date|signature|signed|sign|"
                       r"name|initials|here|position|title|witness's|and|or|to|then|with|below|above)", re.I | re.A)

ROLE_AFTER = re.compile(r"\b(?:[Bb]y|[Ff]or|[Oo]f)" + WS + r"+(?:the" + WS + r"+|a" + WS + r"+)?([A-Z][A-Za-z'-]+(?:"
                        + WS + r"+(?:or" + WS + r"+)?[A-Z]?[a-z]+)?)", re.A)
ROLE_BEFORE = re.compile(r"\b([A-Z][A-Za-z-]+)(?:'s|’s)?" + WS
                         + r"+(?:initials|signature|sign|name|date|print)", re.I | re.A)
HEADING = re.compile(r"\b(signed|for)\b", re.I | re.A)
BLANK_RE = re.compile(r"_{4,}|\.{6,}|…{3,}|-{8,}")
SPACES = re.compile(WS + "+")

DEFAULT_SIZE = {
    "signature": {"w": 150, "h": 36}, "initials": {"w": 46, "h": 18}, "date": {"w": 80, "h": 14},
    "name": {"w": 140, "h": 14}, "text": {"w": 140, "h": 14}, "tick": {"w": 12, "h": 12},
}


def kind_of_label(label):
    for kind, pattern in KIND_WORDS:
        if pattern.search(label):
            return kind
    return None


def is_stop_word(word):
    return ROLE_STOP.fullmatch(word) is not None


def role_of_label(label):
    """"Signed by the Tenant" -> "Tenant"; "Landlord's initials" -> "Landlord"."""
    m = ROLE_AFTER.search(label)
    if m and not is_stop_word(SPACES.split(m.group(1))[0]):
        return tidy_role(m.group(1))
    m = ROLE_BEFORE.search(label)
    if m and not is_stop_word(m.group(1)):
        return tidy_role(m.group(1))
    return None


def tidy_role(r):
    r = re.sub(r"['’]s\Z", "", r, count=1)
    r = re.sub(WS + r"+(signature|initials|name|date)\Z", "", r, count=1, flags=re.I | re.A)
    r = js_trim(r)
    return r[:1].upper() + r[1:].lower()


def text_lines(items):
    """Group text items into lines, left to right, top to bottom."""
    ordered = sorted((it for it in items if it.get("str") and js_trim(it["str"])),
                     key=lambda it: (it["base"], it["x"]))
    lines = []
    for it in ordered:
        line = None
        i = len(lines) - 1
        while i >= 0 and i >= len(lines) - 4:
            if abs(lines[i]["base"] - it["base"]) <= max(2, 0.4 * min(lines[i]["size"], it["size"])):
                line = lines[i]
                break
            i -= 1
        if line is None:
            line = {"base": it["base"], "size": it["size"], "items": []}
            lines.append(line)
        line["items"].append(it)
        line["size"] = max(line["size"], it["size"])
    for line in lines:
        line["items"].sort(key=lambda it: it["x"])
        line["x"] = line["items"][0]["x"]
        last = line["items"][-1]
        line["x2"] = last["x"] + last["w"]
        line["text"] = " ".join(it["str"] for it in line["items"])
    lines.sort(key=lambda line: line["base"])
    return lines


def blanks_in_line(line):
    """Split a line into labelled blanks: [{label, x1, x2}] in display space."""
    out, label = [], ""
    for it in line["items"]:
        s = it["str"]
        per = it["w"] / max(1, js_len(s))
        last = 0
        for m in BLANK_RE.finditer(s):
            label += " " + s[last:m.start()]
            at = js_len(s[:m.start()])
            out.append({"label": js_trim(label), "x1": it["x"] + at * per,
                        "x2": it["x"] + (at + js_len(m.group())) * per})
            label = ""
            last = m.end()
        label += " " + s[last:]
    return {"blanks": out, "rest": js_trim(label)}


def box_on_blank(kind, x1, x2, base):
    width = x2 - x1
    d = DEFAULT_SIZE.get(kind, DEFAULT_SIZE["text"])
    if kind == "signature":
        h = clamp(width * 0.26, 22, 40)
        return {"x": x1 + 2, "w": min(width - 2, h * 4.2), "y": base - h + 5, "h": h}
    if kind == "initials":
        return {"x": x1 + 2, "w": min(width - 2, 52), "y": base - 17, "h": 19}
    return {"x": x1 + 3, "w": min(width - 3, max(d["w"], width - 6)), "y": base - 12.5, "h": 14}


def overlap(a, b):
    """Share of the smaller box that two boxes have in common (0 to 1)."""
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    if w <= 0 or h <= 0:
        return 0
    return w * h / min(a["w"] * a["h"], b["w"] * b["h"])


def find_spots(page, page_index):
    """The places to sign on one page (see the module docstring for `page`)."""
    spots, lines = [], text_lines(page.get("items") or [])
    heading = None
    W, H = page["W"], page["H"]

    def push(spot):
        d = DEFAULT_SIZE.get(spot["kind"], DEFAULT_SIZE["text"])
        spot["page"] = page_index
        spot["w"] = js_round(clamp(spot.get("w") or d["w"], 8, W), 2)
        spot["h"] = js_round(spot.get("h") or d["h"], 2)
        spot["x"] = js_round(clamp(spot["x"], 0, W - spot["w"]), 2)
        spot["y"] = js_round(clamp(spot["y"], 0, H - spot["h"]), 2)
        spots.append(spot)

    for line in lines:
        whole = line["text"]
        parts = blanks_in_line(line)
        line_role = role_of_label(whole)
        is_heading = not parts["blanks"] and js_len(whole) < 60 and (HEADING.search(whole) or line_role)
        if is_heading and line_role:
            heading = {"role": line_role, "base": line["base"]}
        if heading and line["base"] - heading["base"] > 160:
            heading = None
        for b in parts["blanks"]:
            label = b["label"]
            kind = kind_of_label(label) or kind_of_label(whole)
            if not kind:
                continue
            role = role_of_label(label) or (None if kind == "initials" else heading and heading["role"]) or None
            box = box_on_blank(kind, b["x1"], b["x2"], line["base"])
            push({"kind": kind, "role": role, "label": label or whole, "source": "text", "confidence": "likely",
                  "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "base": js_round(line["base"], 2)})

    # Drawn lines (from a picture of the page) with a label just to their left.
    for ln in page.get("lines") or []:
        if any(abs(s["base"] - ln["y"]) < 6 and s["x"] < ln["x2"] and s["x"] + s["w"] > ln["x1"] for s in spots):
            continue
        label, best = None, 1e9
        for line in lines:
            if abs(line["base"] - ln["y"]) > 9:
                continue
            for it in line["items"]:
                gap = ln["x1"] - (it["x"] + it["w"])
                if -4 < gap < 90 and gap < best:
                    best, label = gap, it["str"]
        kind = kind_of_label(label) if label else None
        if label and not kind:
            continue          # a line next to other words: a table rule, not a blank
        if not label and page.get("hasText"):
            continue          # on a page with real text, an unlabelled line is a rule
        if not kind and ln["x2"] - ln["x1"] < 40:
            continue
        guess = kind or "signature"
        box = box_on_blank(guess, ln["x1"], ln["x2"], ln["y"])
        push({"kind": kind or "unknown", "guess": guess, "role": role_of_label(label) if label else None,
              "label": label or "a drawn line", "source": "line+text" if label else "line",
              "confidence": "likely" if label else "possible",
              "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "base": js_round(ln["y"], 2)})

    # Form fields are the surest sign of all.
    for f in page.get("fields") or []:
        name_words = re.sub(r"([a-z])([A-Z])", r"\1 \2", re.sub(r"[_.\-]+", " ", str(f.get("name") or "")))
        kind = "signature" if f["type"] == "Sig" else kind_of_label(name_words)
        if not kind or (f["type"] == "Sig" and f.get("signed")):
            continue
        words = [w for w in SPACES.split(name_words)
                 if w and not kind_of_label(w) and not is_stop_word(w) and not re.fullmatch(r"[0-9]+", w)]
        role = tidy_role(words[0]) if words else None
        b = f["box"]
        if kind == "signature":
            spot = {"x": b["x"] + 2, "y": b["y"] + 1, "w": max(20, b["w"] - 4), "h": max(14, b["h"] - 2)}
        else:
            spot = {"x": b["x"] + 2, "y": b["y"] + max(0, (b["h"] - 14) / 2), "w": max(20, b["w"] - 4),
                    "h": min(14, b["h"])}
        spots[:] = [s for s in spots if overlap(s, spot) <= 0.25]
        spot.update({"kind": kind, "role": role, "label": f.get("name"), "source": "field", "confidence": "sure",
                     "field": f.get("name"), "base": js_round(b["y"] + b["h"], 2)})
        push(spot)

    spots.sort(key=lambda s: (s["y"], s["x"]))
    for i, s in enumerate(spots):
        s["id"] = "p%ds%d" % (page_index, i)
        del s["base"]
    return spots


def roles_in(spots):
    """Every role named across a document's spots, most frequent first."""
    counts = {}
    for s in spots:
        if s.get("role"):
            counts[s["role"]] = counts.get(s["role"], 0) + 1
    return [{"role": r, "count": counts[r]} for r in sorted(counts, key=lambda r: (-counts[r], collate_key(r)))]


def guess_role(pages_text, signer_name, roles):
    """The role printed next to the signer's own name, or else the most common one."""
    if not roles:
        return None
    name = js_trim(str(signer_name or "")).lower()
    if name:
        for lines in pages_text:
            for text in lines:
                t = text.lower()
                if name not in t:
                    continue
                for r in roles:
                    if r["role"].lower() in t:
                        return r["role"]
    return roles[0]["role"]
