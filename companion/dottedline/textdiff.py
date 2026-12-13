"""Word-level comparison of two versions of a page.

words_of, diff_words, group_changes and in_spots are ports of wordsOf,
diffWords, groupChanges and inSpots in src/model.js. `verify` finds the
edits with difflib and then groups them with group_changes, so a change is
described the way the app describes it ("£725" became "£775", with a few
words either side for context) and has a box on the page.
"""
import difflib
import math
import re

from .common import JS_SPACE_CHARS, js_len
from .spots import text_lines

WORD = re.compile("[^" + JS_SPACE_CHARS + "]+")


def words_of(items):
    """Words with positions, from text items {str, x, base, size, w}."""
    words = []
    for line in text_lines(items):
        for it in line["items"]:
            s = it["str"]
            per = it["w"] / max(1, js_len(s))
            for m in WORD.finditer(s):
                words.append({"t": m.group(), "x": it["x"] + js_len(s[:m.start()]) * per,
                              "y": line["base"] - line["size"] * 0.8, "w": js_len(m.group()) * per,
                              "h": line["size"]})
    return words


def diff_words(a, b):
    """Edits between two word lists by longest common subsequence:
    [{type: 'same'|'removed'|'added', a?, b?}]."""
    n, m = len(a), len(b)
    s = 0
    while s < n and s < m and a[s]["t"] == b[s]["t"]:
        s += 1
    e = 0
    while e < n - s and e < m - s and a[n - 1 - e]["t"] == b[m - 1 - e]["t"]:
        e += 1
    A, B = a[s:n - e], b[s:m - e]
    ops = [{"type": "same", "a": a[i], "b": b[i]} for i in range(s)]
    if len(A) * len(B) > 4e6:
        ops += [{"type": "removed", "a": w} for w in A] + [{"type": "added", "b": w} for w in B]
    else:
        L = [[0] * (len(B) + 1) for _ in range(len(A) + 1)]
        for i in range(len(A) - 1, -1, -1):
            row, below = L[i], L[i + 1]
            for j in range(len(B) - 1, -1, -1):
                row[j] = below[j + 1] + 1 if A[i]["t"] == B[j]["t"] else max(below[j], row[j + 1])
        i = j = 0
        while i < len(A) or j < len(B):
            if i < len(A) and j < len(B) and A[i]["t"] == B[j]["t"]:
                ops.append({"type": "same", "a": A[i], "b": B[j]})
                i, j = i + 1, j + 1
            elif j < len(B) and (i == len(A) or L[i][j + 1] >= L[i + 1][j]):
                ops.append({"type": "added", "b": B[j]})
                j += 1
            else:
                ops.append({"type": "removed", "a": A[i]})
                i += 1
    ops += [{"type": "same", "a": a[i], "b": b[i - n + m]} for i in range(n - e, n)]
    return ops


def difflib_ops(a, b):
    """The same kind of edit list as diff_words, found by difflib."""
    matcher = difflib.SequenceMatcher(None, [w["t"] for w in a], [w["t"] for w in b], autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            ops += [{"type": "same", "a": a[i1 + k], "b": b[j1 + k]} for k in range(i2 - i1)]
            continue
        ops += [{"type": "removed", "a": w} for w in a[i1:i2]]
        ops += [{"type": "added", "b": w} for w in b[j1:j2]]
    return ops


def group_changes(ops):
    """Join neighbouring edits into readable changes, each with up to four
    unchanged words either side for context and a box on the page."""
    groups, cur = [], None
    for i, op in enumerate(ops):
        if op["type"] == "same":
            if cur:
                cur["end"] = i
                groups.append(cur)
                cur = None
            continue
        if not cur:
            cur = {"removed": [], "added": [], "start": i}
        if op["type"] == "removed":
            cur["removed"].append(op["a"])
        else:
            cur["added"].append(op["b"])
    if cur:
        cur["end"] = len(ops)
        groups.append(cur)

    def context(start, stop):
        return [ops[k]["b"]["t"] for k in range(max(0, start), min(len(ops), stop)) if ops[k]["type"] == "same"]

    out = []
    for c in groups:
        words = c["added"] or c["removed"]
        x1 = min([math.inf] + [w["x"] for w in words])
        y1 = min([math.inf] + [w["y"] for w in words])
        x2 = max([-math.inf] + [w["x"] + w["w"] for w in words])
        y2 = max([-math.inf] + [w["y"] + w["h"] for w in words])
        out.append({
            "type": "changed" if c["removed"] and c["added"] else "added" if c["added"] else "removed",
            "before": " ".join(w["t"] for w in c["removed"]),
            "after": " ".join(w["t"] for w in c["added"]),
            "lead": " ".join(context(c["start"] - 4, c["start"])[-4:]),
            "tail": " ".join(context(c["end"], c["end"] + 4)[:4]),
            "box": {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1},
        })
    return out


def in_spots(box, spots, slack=6):
    """Is most of a box inside one of the signing places (each grown a little)?
    A big change that merely covers a place does not count."""
    area = max(1e-6, box["w"] * box["h"])
    for s in spots:
        gx, gy, gw, gh = s["x"] - slack, s["y"] - slack * 2, s["w"] + slack * 2, s["h"] + slack * 3
        w = min(box["x"] + box["w"], gx + gw) - max(box["x"], gx)
        h = min(box["y"] + box["h"], gy + gh) - max(box["y"], gy)
        if w > 0 and h > 0 and w * h / area > 0.5:
            return True
    return False
