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

from .common import JS_SPACE_CHARS, WS, clamp, collate_key, js_len, js_round, js_slice, js_trim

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
BLANK_RE = re.compile(r"_{2,}" + WS + r"*/" + WS + r"*_{2,}(?:" + WS + r"*/" + WS + r"*_{2,})?|_{4,}|\.{6,}|…{3,}|-{8,}")
TICK_RE = re.compile(r"\[" + WS + r"{0,2}\]|[\u2610\u25a1\u25a2]")
PRESENCE = re.compile(r"\bin" + WS + r"+the" + WS + r"+presence" + WS + r"+of\b", re.I | re.A)
SPACES = re.compile(WS + "+")

DEFAULT_SIZE = {
    "signature": {"w": 150, "h": 36}, "initials": {"w": 46, "h": 18}, "date": {"w": 80, "h": 14},
    "name": {"w": 140, "h": 14}, "text": {"w": 140, "h": 14}, "tick": {"w": 12, "h": 12},
}


# Dates and names that are not yours to fill in when signing.
NOT_SIGNING_DATE = re.compile(r"\bdate" + WS + r"+of" + WS + r"+(?!sign)|\b(birth|born|start|starting|end|ending|expiry|"
                              r"expires|expiration|issue|issued|arrival|departure|joining|joined|leaving|move|moving|"
                              r"delivery|due|event|appointment)\b", re.I | re.A)
NOT_YOUR_NAME = re.compile(r"\b(company|club|bank|account|contact|emergency|kin|business|property|street|road|town|city|"
                           r"file|user|pet|doctor|gp|school|college|university|course|team|event|venue|insurer|policy|"
                           r"product|item|trading|maiden|previous|former)" + WS + r"+name\b|\bname" + WS + r"+of" + WS
                           + r"+(?!signatory|signer|person" + WS + r"+signing)", re.I | re.A)
LONE_X = re.compile(WS + r"*[xX]" + WS + r"*\Z")


def kind_of_label(label):
    """What goes in a place, from its label: the earliest keyword wins ("Date signed" is a date)."""
    label = str(label or "")
    if LONE_X.match(label):
        return "signature"
    best, at = None, float("inf")
    for kind, pattern in KIND_WORDS:
        if kind == "date" and NOT_SIGNING_DATE.search(label):
            continue
        if kind == "name" and NOT_YOUR_NAME.search(label):
            continue
        m = pattern.search(label)
        if m and js_len(label[:m.start()]) < at:
            best, at = kind, js_len(label[:m.start()])
    return best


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


def char_x(it, i):
    """Where character i of a text item starts, measured with Helvetica's widths (not an even share per letter)."""
    from .marks import helvetica_width   # marks imports this module, so look it up when needed
    s = it["str"]
    total = helvetica_width(s, 1)
    return it["x"] + (it["w"] * helvetica_width(s[:i], 1) / total if total > 0 else 0)


def blanks_in_line(line):
    """Split a line into labelled blanks: [{label, x1, x2, parts?}] in display space."""
    out, label = [], ""
    for it in line["items"]:
        s = it["str"]
        last = 0
        for m in BLANK_RE.finditer(s):
            label += " " + s[last:m.start()]
            b = {"label": js_trim(label), "x1": char_x(it, m.start()), "x2": char_x(it, m.end())}
            if "/" in m.group():
                # A date written __/__/____: remember each part so the date goes between the slashes.
                b["parts"] = [[char_x(it, m.start() + q.start()), char_x(it, m.start() + q.end())]
                              for q in re.finditer(r"_+", m.group())]
            out.append(b)
            label = ""
            last = m.end()
        label += " " + s[last:]
    return {"blanks": out, "rest": js_trim(label)}


def box_on_blank(kind, x1, x2, base, room=None):
    width = x2 - x1
    d = DEFAULT_SIZE.get(kind, DEFAULT_SIZE["text"])
    if kind == "signature":
        # A signature may reach up past the line, but stops just under the line of text above.
        h = clamp(min(width * 0.26, (room or 1e9) + 1), 16, 40)
        return {"x": x1 + 2, "w": min(width - 2, h * 4.2), "y": base - h + 5, "h": h}
    if kind == "initials":
        return {"x": x1 + 2, "w": min(width - 2, 52), "y": base - 17, "h": 19}
    return {"x": x1 + 3, "w": min(width - 3, max(d["w"], width - 6)), "y": base - 12.5, "h": 14}


WORD_RUN = re.compile("[^" + JS_SPACE_CHARS + "_.\u2026\\-/|:]+")


def writing_zone(s):
    """The strip just above a place's line, where a name, date or signature would be written."""
    h = min(s["h"], 16)
    return {"x": s["x"] + 1, "y": s["y"] + s["h"] - h, "w": max(1, s["w"] - 2), "h": h}


def written_in(s, items):
    """Is there already text in a place? Only real words count, not the blank itself or its label."""
    z = writing_zone(s)
    for it in items:
        for m in WORD_RUN.finditer(it.get("str") or ""):
            x1, x2 = char_x(it, m.start()), char_x(it, m.end())
            box = {"x": x1, "y": it["base"] - it["size"] * 0.75, "w": x2 - x1, "h": it["size"] * 0.8}
            w = min(box["x"] + box["w"], z["x"] + z["w"]) - max(box["x"], z["x"])
            h = min(box["y"] + box["h"], z["y"] + z["h"]) - max(box["y"], z["y"])
            if w > 2 and h > 1 and w > min(box["w"], z["w"]) * 0.5:
                return True
    return False


def table_spots(lines, page_w=None):
    """Signing blocks laid out as a table: a header row naming the columns (Name, Signature,
    Date) and a row under it for each person, labelled in the first column."""
    out, used, areas, right = [], {}, [], (page_w or 595) - 24
    for li, line in enumerate(lines):
        if used.get(li) or blanks_in_line(line)["blanks"]:
            continue
        cols = []
        for it in line["items"]:
            t = js_trim(it["str"])
            if js_len(t) > 22 or re.search(r"_{3,}|:", t):
                continue
            k = kind_of_label(t)
            is_role = re.fullmatch(r"role", t, re.I) is not None
            if (k and k != "initials") or is_role:
                cols.append({"kind": None if is_role else k, "x": it["x"], "w": it["w"], "label": t})
        cols.sort(key=lambda c: c["x"])
        # A first column headed "Position" or "Title" names whose row it is, like "Role".
        if cols and cols[0]["kind"] == "text":
            cols[0]["kind"] = None
        kinds = [c for c in cols if c["kind"]]
        if len(kinds) < 2 or not any(c["kind"] in ("signature", "name") for c in kinds):
            continue
        first, rows, k, last_base = kinds[0]["x"], 0, li + 1, line["base"]
        while k < len(lines) and rows < 8:
            row = lines[k]
            above = line["base"] if k == li + 1 else lines[k - 1]["base"]
            if row["base"] - above > 60:
                break
            left = [it for it in row["items"] if it["x"] + it["w"] <= first - 2]
            if not left:
                break
            label = js_trim(" ".join(it["str"] for it in left))
            if js_len(label) > 40:
                break
            role = tidy_role(" ".join(SPACES.split(label)[:3]))
            for ci, c in enumerate(cols):
                if not c["kind"]:
                    continue
                x1 = c["x"] - 2
                x2 = min(cols[ci + 1]["x"] - 6 if ci + 1 < len(cols) else c["x"] + max(110, c["w"] * 1.6), right)
                t = {"kind": c["kind"], "role": role, "label": label + ": " + c["label"], "base": row["base"] + 1,
                     "x1": x1, "x2": x2, "room": row["base"] - above,
                     "why": "the \u201c%s\u201d column of a table, in the row for \u201c%s\u201d" % (c["label"], label)}
                # A blank printed in the cell (a date written __/__/____) is where the mark goes.
                in_cell = [it for it in row["items"] if it["x"] < x2 and it["x"] + it["w"] > x1 + 2]
                blanks = blanks_in_line({"items": in_cell})["blanks"] if in_cell else []
                if blanks:
                    t["x1"], t["x2"] = blanks[0]["x1"], blanks[0]["x2"]
                    if blanks[0].get("parts"):
                        t["parts"] = blanks[0]["parts"]
                out.append(t)
            used[k] = True
            rows += 1
            last_base = row["base"]
            k += 1
        if rows:
            used[li] = True
            areas.append({"y1": line["base"] - line["size"] - 10, "y2": last_base + 12, "x1": cols[0]["x"] - 12, "x2": right + 24})
    return {"spots": out, "used": used, "areas": areas}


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

    def label_below(li, x1, x2):
        """Words printed just under a blank, as in "______ / Signature"."""
        line = lines[li]
        k = li + 1
        while k < len(lines) and lines[k]["base"] - line["base"] <= 24:
            if lines[k]["base"] - line["base"] >= 3:
                words = js_trim(" ".join(it["str"] for it in lines[k]["items"] if it["x"] < x2 and it["x"] + it["w"] > x1))
                if words:
                    return words if js_len(words) <= 40 and not re.search(r"_{4,}", words) else None
            k += 1
        return None

    table = table_spots(lines, W)
    for t in table["spots"]:
        box = box_on_blank(t["kind"], t["x1"], t["x2"], t["base"], t["room"])
        spot = {"kind": t["kind"], "role": t["role"], "label": t["label"], "source": "table", "confidence": "likely",
                "why": t["why"], "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "base": js_round(t["base"], 2)}
        if t.get("parts") and t["kind"] == "date":
            span = t["x2"] - t["x1"]
            spot["x"], spot["w"] = t["x1"], span
            spot["parts"] = [[js_round((q[0] - t["x1"]) / span, 4), js_round((q[1] - t["x1"]) / span, 4)] for q in t["parts"]]
        push(spot)

    for li, line in enumerate(lines):
        if table["used"].get(li):
            continue
        whole = line["text"]
        parts = blanks_in_line(line)
        room = line["base"] - lines[li - 1]["base"] if li > 0 else 1e9
        line_role = role_of_label(whole)
        if PRESENCE.search(whole):
            line_role = "Witness"
        is_heading = not parts["blanks"] and js_len(whole) < 90 and (HEADING.search(whole) or line_role)
        if is_heading and line_role:
            heading = {"role": line_role, "base": line["base"]}
        if heading and line["base"] - heading["base"] > 160:
            heading = None
        for b in parts["blanks"]:
            label = b["label"]
            kind = kind_of_label(label)
            why = "the words \u201c%s\u201d next to a blank line" % label if kind else None
            if LONE_X.match(label):
                # "X ______" means sign here; the words underneath may say whose.
                under = label_below(li, b["x1"], b["x2"])
                if under and kind_of_label(under):
                    label, kind = under, kind_of_label(under)
                why = "an \u201cX\u201d before a blank line" + (
                    " and the words \u201c%s\u201d under it" % under if under and label == under else "")
            if not kind:
                below = label_below(li, b["x1"], b["x2"])
                if below and kind_of_label(below):
                    label, kind = below, kind_of_label(below)
                    why = "the words \u201c%s\u201d under a blank line" % below
            if not kind:
                kind = kind_of_label(whole)
                if not kind:
                    continue
                why = "a blank line on the line \u201c%s\u201d" % js_slice(whole, 50)
            role = role_of_label(label) or (None if kind == "initials" else heading and heading["role"]) or None
            box = box_on_blank(kind, b["x1"], b["x2"], line["base"], room)
            spot = {"kind": kind, "role": role, "label": label or whole, "source": "text", "confidence": "likely",
                    "why": why, "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "base": js_round(line["base"], 2)}
            if b.get("parts") and kind == "date":
                span = b["x2"] - b["x1"]
                spot["x"], spot["w"] = b["x1"], span
                spot["parts"] = [[js_round((q[0] - b["x1"]) / span, 4), js_round((q[1] - b["x1"]) / span, 4)] for q in b["parts"]]
            push(spot)
        # Tick boxes typed as [ ] or a box character: never ticked for you.
        for it in line["items"]:
            s = it["str"]
            for m in TICK_RE.finditer(s):
                rest = s[m.end():] + " " + whole[whole.find(s) + len(s):]
                after = js_slice(js_trim(TICK_RE.sub("", rest)), 60)
                bw = max(char_x(it, m.end()) - char_x(it, m.start()), line["size"] * 0.7)
                push({"kind": "tick", "role": None, "label": after or "a tick box", "source": "text",
                      "confidence": "possible", "why": "a tick box" + (": \u201c%s\u201d" % after if after else ""),
                      "x": char_x(it, m.start()), "y": line["base"] - line["size"] * 0.82,
                      "w": bw, "h": line["size"] * 0.95, "base": js_round(line["base"], 2)})

    # Drawn lines (from a picture of the page) with a label just to their left, or just under them.
    for ln in page.get("lines") or []:
        if any(abs(s["base"] - ln["y"]) < 6 and s["x"] < ln["x2"] and s["x"] + s["w"] > ln["x1"] for s in spots):
            continue
        # The ruled lines of a signing table are its grid, not blanks of their own.
        if any(a["y1"] <= ln["y"] <= a["y2"] and ln["x1"] < a["x2"] and ln["x2"] > a["x1"] for a in table["areas"]):
            continue
        label, best, under = None, 1e9, False
        for line in lines:
            if abs(line["base"] - ln["y"]) > 9:
                continue
            for it in line["items"]:
                gap = ln["x1"] - (it["x"] + it["w"])
                if -4 < gap < 90 and gap < best:
                    best, label = gap, it["str"]
        if not label or not kind_of_label(label):
            for line in lines:
                dy = line["base"] - ln["y"]
                if dy < 4 or dy > 22:
                    continue
                words = js_trim(" ".join(it["str"] for it in line["items"] if it["x"] < ln["x2"] and it["x"] + it["w"] > ln["x1"]))
                if words and js_len(words) <= 40 and kind_of_label(words):
                    label, under = words, True
                break
        kind = kind_of_label(label) if label else None
        if label and not kind:
            continue          # a line next to other words: a table rule, not a blank
        if not label and page.get("hasText"):
            continue          # on a page with real text, an unlabelled line is a rule
        if not kind and ln["x2"] - ln["x1"] < 40:
            continue
        guess = kind or "signature"
        above = [l2 for l2 in lines if l2["base"] < ln["y"] - 3]
        box = box_on_blank(guess, ln["x1"], ln["x2"], ln["y"], ln["y"] - above[-1]["base"] if above else 1e9)
        push({"kind": kind or "unknown", "guess": guess, "role": role_of_label(label) if label else None,
              "label": label or "a drawn line", "source": "line+text" if label else "line",
              "why": ("the words \u201c%s\u201d %s a line drawn on the page" % (label, "under" if under else "next to")
                      if label else "a line drawn on a scanned page"),
              "confidence": "likely" if label else "possible",
              "x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "base": js_round(ln["y"], 2)})

    # Form fields are the surest sign of all.
    for f in page.get("fields") or []:
        name_words = re.sub(r"([a-z])([A-Z])", r"\1 \2", re.sub(r"[_.\-]+", " ", str(f.get("name") or "")))
        if f["type"] == "Btn" and f.get("checkBox"):
            cb = f["box"]
            push({"kind": "tick", "role": None, "label": f.get("name"), "source": "field", "confidence": "possible",
                  "field": f.get("name"), "why": "a tick box in the form called \u201c%s\u201d" % f.get("name"),
                  "x": cb["x"], "y": cb["y"], "w": cb["w"], "h": cb["h"], "base": js_round(cb["y"] + cb["h"], 2)})
            continue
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
        spots[:] = [s for s in spots if s["kind"] == "tick" or overlap(s, spot) <= 0.25]
        spot.update({"kind": kind, "role": role, "label": f.get("name"), "source": "field", "confidence": "sure",
                     "field": f.get("name"), "base": js_round(b["y"] + b["h"], 2),
                     "why": "a %s called \u201c%s\u201d" % ("signature field" if f["type"] == "Sig" else "form field",
                                                                f.get("name"))})
        if f.get("filled"):
            spot["prefilled"] = "text"     # someone has typed into this box already
        push(spot)

    for s in spots:
        if s["kind"] != "tick" and written_in(s, page.get("items") or []):
            s["prefilled"] = "text"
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
    # A witness or the office is never the main signer unless chosen.
    main = [r for r in roles if not re.fullmatch(r"witness|office", r["role"], re.I)]
    return (main[0] if main else roles[0])["role"]
