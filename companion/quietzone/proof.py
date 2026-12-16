"""Checking a printed sheet or a designer's proof against the list it was made
from: every row there, the right number of times, nothing extra."""

import re
from collections import Counter
from dataclasses import dataclass, field

from .payload import without_trackers


@dataclass
class ProofRow:
    row: int
    title: str
    text: str
    want: int
    got: int = 0
    where: list = field(default_factory=list)

    @property
    def state(self):
        return "missing" if not self.got else "short" if self.got < self.want else "over" if self.got > self.want else "there"


@dataclass
class Extra:
    """A code that no row asks for, the row it is most like and how it differs."""
    text: str
    where: str
    like: ProofRow | None = None
    how: str = ""


@dataclass
class Comparison:
    rows: list
    extras: list

    def count(self, state):
        return Counter(r.state for r in self.rows)[state]

    @property
    def ok(self):
        return not self.extras and all(r.state == "there" for r in self.rows)


def _bare(s):
    s = re.sub("^https?://", "", without_trackers(s), flags=re.I)
    s = re.sub(r"^www\.", "", s, flags=re.I)
    return re.sub(r"%20|\+", " ", re.sub(r"/(?=\Z|[?#])", "", s, count=1))


def near_miss(a, b):
    """How two destinations differ, in words, when they are nearly the same."""
    if a == b:
        return ""
    if re.sub("^http:", "https:", a, flags=re.I) == re.sub("^http:", "https:", b, flags=re.I):
        return "http in one and https in the other"
    if a.removesuffix("/") == b.removesuffix("/"):
        return "a slash at the end"
    if without_trackers(a) == without_trackers(b):
        return "tracking added to the link"
    if _bare(a) == _bare(b):
        return "the same address written differently"
    if _bare(a).lower() == _bare(b).lower():
        return "capital letters"
    return None


def edit_distance(a, b, limit):
    """How many characters to change, or limit + 1 if it is more than that."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before = list(range(len(b) + 1))
    for i, ch in enumerate(a, 1):
        row = [i]
        for j, other in enumerate(b, 1):
            row.append(min(before[j] + 1, row[-1] + 1, before[j - 1] + (ch != other)))
        if min(row) > limit:
            return limit + 1
        before = row
    return before[-1]


def compare_proof(items, codes):
    """items come from build_list; codes are (text, where) read off the proof."""
    rows = [ProofRow(i.row, i.title, i.text, i.copies or 1) for i in items if i.code]
    groups = {}
    for r in rows:
        groups.setdefault(r.text, []).append(r)
    unknown = []
    for text, where in codes:
        if text not in groups:
            unknown.append((text, where))
            continue
        r = next((r for r in groups[text] if r.got < r.want), groups[text][-1])
        r.got += 1
        r.where.append(where)
    return Comparison(rows, [_likeliest(Extra(text, where), rows) for text, where in unknown])


def _likeliest(extra, rows):
    for r in rows:
        how = near_miss(extra.text, r.text)
        if how:
            extra.like, extra.how = r, how
            return extra
    best = 1 + max(2, int(len(extra.text) * 0.12))
    for r in rows:
        if r.got >= r.want:
            continue
        d = edit_distance(extra.text, r.text, best - 1)
        if d < best:
            best, extra.like = d, r
            extra.how = "one character different" if d == 1 else f"{d} characters different"
    return extra
