"""Looking at a file and saying what is on it: every code read, every code seen
but not read, and what to do about each."""

import math
from dataclasses import dataclass, field

from PIL import Image

from .browser import counted, to_fixed
from .check import area_of, easy_distance, judge_code, measure_code, say_distance, say_mm
from .files import CannotOpen, open_pictures
from .payload import explain
from .table import write_csv

# A code too worn to read still has most of its dotted lines. Below this share
# of them, gravel or a hedge passes for a code too often to mention.
LIKELY = 0.82
UNREAD = "There is a code here, but it could not be read. Take a closer, sharper picture, square on, or print it again."
# Things about the message itself that need putting right, not just knowing.
WRONG = {"edit-link", "private", "iban", "crc", "bare-link"}


@dataclass
class Sighting:
    """state is read, unread (a code was seen but not read), none (no code on
    the file) or unopened. findings are {"level", "id", "say"}."""
    file: str
    state: str
    where: str = ""
    text: str = ""
    does: str = ""
    mm: float | None = None
    easy: float | None = None
    findings: list = field(default_factory=list)
    picture: Image.Image | None = field(default=None, repr=False)

    def say(self, level):
        return [f["say"] for f in self.findings if f["level"] == level]

    @property
    def wrong(self):
        return self.state != "read" or bool(self.say("fix"))

    @property
    def place(self):
        return f"{self.file}, {self.where}" if self.where else self.file


def spot_words(points, shape):
    """Where on a page something is, such as top left."""
    x = sum(p[0] for p in points) / len(points) / shape[1]
    y = sum(p[1] for p in points) / len(points) / shape[0]
    up = "top" if y < 1 / 3 else "bottom" if y > 2 / 3 else "middle"
    across = "left" if x < 1 / 3 else "right" if x > 2 / 3 else "centre"
    return "middle" if (up, across) == ("middle", "centre") else f"{up} {across}"


def _thumbnail(picture, points):
    """A small picture of the code and a little of what is round it."""
    xs, ys = zip(*points)
    spare = max(max(xs) - min(xs), max(ys) - min(ys)) * 0.15
    box = (max(0, int(min(xs) - spare)), max(0, int(min(ys) - spare)),
           min(picture.image.width, math.ceil(max(xs) + spare)), min(picture.image.height, math.ceil(max(ys) + spare)))
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    grey = Image.fromarray(picture.grey) if picture.image.mode.startswith(("I", "F")) else picture.image
    small = grey.crop(box).convert("RGBA")
    small.thumbnail((220, 220))
    out = Image.new("RGB", small.size, "white")
    out.paste(small, mask=small)
    return out


def look_at(path, name=None, distance=None):
    """Every Sighting in a file, in reading order. Always at least one."""
    name = name or str(path)
    out, texts = [], set()
    try:
        for picture in open_pictures(path):
            reading = picture.read()
            nearly = [] if picture.moving else [n for n in reading.nearly if n.timing >= LIKELY]
            crowd = len(reading.codes) + len(nearly) > 1
            for code in reading.codes:
                if picture.moving and code.text in texts:
                    continue
                texts.add(code.text)
                meaning = explain(code.text)
                s = Sighting(name, "read", _where(picture, code.outline, crowd), code.text, meaning.does)
                if picture.mm_per_pixel:
                    s.mm = math.sqrt(area_of(code.outline)) * picture.mm_per_pixel
                    s.easy = easy_distance(s.mm, code.size)
                s.findings = judge_code(code, measure_code(picture.grey, code), s.mm, distance)
                if code.series:
                    s.findings.append({"level": "note", "id": "series", "say": "This is part {part} of {of}. The message is split over several codes.".format(**code.series)})
                s.findings += [{"level": "fix" if n["id"] in WRONG else "note", "id": n["id"], "say": n["say"]} for n in meaning.notes]
                s.picture = _thumbnail(picture, code.outline)
                out.append(s)
            for near in nearly:
                s = Sighting(name, "unread", _where(picture, near.corners, crowd), picture=_thumbnail(picture, near.corners))
                s.findings.append({"level": "fix", "id": "unread", "say": UNREAD})
                out.append(s)
    except CannotOpen as e:
        out.append(Sighting(name, "unopened", findings=[{"level": "fix", "id": "unopened", "say": str(e)}]))
    return out or [Sighting(name, "none", findings=[{"level": "note", "id": "none", "say": "No QR code was found on this."}])]


def _where(picture, points, crowd):
    return ", ".join(p for p in (picture.where, spot_words(points, picture.grey.shape) if crowd else "") if p)


def in_words(s):
    """A Sighting as lines of plain text."""
    lines = [s.place]
    if s.state == "read":
        lines.append(s.does)
        if s.text not in s.does:
            lines.append("Says: " + s.text.replace("\n", "\n        "))
    if s.mm:
        lines.append(f"{say_mm(s.mm)} wide, reads easily from {say_distance(s.easy)}.")
    if s.state in ("none", "unopened"):
        lines += [f["say"] for f in s.findings]
    else:
        lines += ["To fix: " + say for say in s.say("fix")] + ["Worth knowing: " + say for say in s.say("note")]
        if not s.findings:
            lines.append("Nothing wrong with it.")
    return "\n  ".join(lines)


STATES = {"read": "Read", "unread": "Seen but not read", "none": "No code", "unopened": "Could not be opened"}


def as_csv(sightings):
    rows = [["File", "Where", "Result", "What it does", "Says", "Width in mm", "Reads easily from, in metres", "To fix", "Worth knowing"]]
    for s in sightings:
        rows.append([s.file, s.where, STATES[s.state], s.does, s.text, to_fixed(s.mm, 1) if s.mm else "",
                     to_fixed(s.easy / 1000, 2) if s.easy else "", " ".join(s.say("fix")), " ".join(s.say("note"))])
    return write_csv(rows)


def summary(sightings):
    """One sentence for the end of a run."""
    found = [s for s in sightings if s.state in ("read", "unread")]
    wrong = sum(s.wrong for s in found)
    files, held = len({s.file for s in sightings}), len({s.file for s in found})
    out = [f"{counted(len(found), 'code', 'codes')} in {held if 0 < held < files else ''}{' of ' if 0 < held < files else ''}{counted(files, 'file', 'files')}."]
    if found:
        out.append(f"{counted(wrong, 'needs', 'need')} fixing." if wrong else "Nothing needs fixing.")
    for state, one, many in (("none", "file has no code on it", "files have no code on them"),
                             ("unopened", "file could not be opened", "files could not be opened")):
        n = sum(s.state == state for s in sightings)
        if n:
            out.append(f"{counted(n, one, many)}.")
    return " ".join(out)
