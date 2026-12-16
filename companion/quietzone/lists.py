"""A whole list at once: one row, one code. Works out which column is which,
checks every row before anything is printed, and names the files so they can be
matched back to the list."""

import re
import unicodedata
from dataclasses import dataclass, field

from .browser import SPACE, SPACES, cut, percent_encoded, trim
from .decode import read_picture
from .draw import plain_print
from .encode import Code, TooLong
from .payload import EMAIL, Payload, build_payload, code_for, inspect_link, looks_like_link
from .table import LINK_HEADING, write_csv

HEADINGS = {name: re.compile(rf"({words})\b", re.I | re.A) for name, words in {
    "link": "link|links|url|urls|web ?(site|page|address|link)?|website|address|href|qr|qr ?code|code|form|page|destination|target|odkaz|sign ?up",
    "title": "title|name|label|item|product|stall|table|room|station|stop|team|event|heading|what|session|asset|full ?name",
    "line": "second ?line|line|sub ?title|subtitle|caption|detail|details|note|notes|description|price|where|location|place|time|date|role|job ?title|position",
    "copies": "copies|qty|quantity|how many|number of|count|prints?|labels",
    "phone": "phone|mobile|tel|telephone|cell|number",
    "email": "e-?mail",
    "org": "org|organi[sz]ation|company|society|club|employer",
}.items()}
COLUMNS = ("link", "title", "line", "copies", "phone", "email", "org")
PHONE = re.compile(rf"\+?[0-9{SPACE}().-]{{9,}}")
# Notes that only say what was tidied, so are no reason for a second look.
QUIET_NOTES = {"added-https", "trackers-off", "unwrapped", "as-phone", "as-email", "spaces", "number"}


@dataclass
class Columns:
    """Which column holds what, by position, with -1 for none. mode is link,
    pattern (links built from the other columns) or contact."""
    mode: str = "link"
    link: int = -1
    title: int = -1
    line: int = -1
    copies: int = -1
    phone: int = -1
    email: int = -1
    org: int = -1
    pattern: str = ""


@dataclass
class Item:
    row: int
    title: str
    line: str
    text: str
    file: str
    copies: int = 1
    notes: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    code: Code | None = None
    twin: int | None = None

    @property
    def warned(self):
        return bool(self.code) and any(n["id"] not in QUIET_NOTES for n in self.notes)


def guess_columns(table):
    """Works out the Columns from the headings, and failing that from what is
    in the cells."""
    headers, rows = table.headers, table.rows
    out = Columns()

    def free(i):
        return all(getattr(out, name) != i for name in COLUMNS)

    def share(i, test):
        return sum(bool(test(r.cells[i])) for r in rows) / len(rows) if rows else 0

    def named(kind):
        return next((i for i, h in enumerate(headers) if HEADINGS[kind].match(trim(h)) and free(i)), -1)

    def holding(test):
        return next((i for i in range(len(headers)) if free(i) and test(i)), -1)

    linkish = [sum(looks_like_link(r.cells[i]) or bool(r.links[i]) for r in rows) / max(1, len(rows)) for i in range(len(headers))]
    if linkish and max(linkish) >= 0.4:
        out.link = linkish.index(max(linkish))
    out.email = named("email")
    if out.email < 0:
        out.email = next((i for i in range(len(headers)) if share(i, re.compile(rf"[^{SPACE}@]+@[^{SPACE}@]+\.[A-Za-z0-9_]+").fullmatch) > 0.5), -1)
    out.phone = named("phone")
    if out.phone >= 0 and share(out.phone, lambda c: len(re.sub("[^0-9]", "", c)) >= 7) < 0.4:
        out.phone = -1
    out.copies = holding(lambda i: HEADINGS["copies"].match(trim(headers[i])) and share(i, re.compile(r"([0-9]+(\.0+)?)?").fullmatch) >= 0.5)
    # Contact cards have a person and an organisation. Anything else has one
    # name, which may well be a society, so words are preferred to numbers.
    people = out.link < 0 and (out.phone >= 0 or out.email >= 0)
    if people:
        out.org = named("org")
    kinds = ("title",) if people else ("title", "org")
    known = [i for i, h in enumerate(headers) if free(i) and any(HEADINGS[k].match(trim(h)) for k in kinds)]
    out.title = next((i for i in known if share(i, lambda c: any(map(str.isalpha, c))) >= 0.5), known[0] if known else -1)
    if out.title < 0:
        out.title = holding(lambda i: share(i, lambda c: re.search("[a-z]", c, re.I | re.A) and not looks_like_link(c)) > 0.6)
    if out.title < 0:
        out.title = holding(lambda i: True)
    out.line = named("line")
    if out.link < 0 and (out.phone >= 0 or out.email >= 0):
        out.mode = "contact"
    elif out.link < 0:
        # A column called Link that holds no links is a list to finish, not a
        # reason to make links up.
        out.link = next((i for i, h in enumerate(headers) if LINK_HEADING.match(trim(h)) and i != out.title), -1)
        if out.link < 0:
            out.mode = "pattern"
    return out


def fill_pattern(pattern, headers, cells):
    """Returns the text, the columns that were blank and the names unknown."""
    missing, unknown = [], []
    names = [trim(h).lower() for h in headers]

    def one(m):
        name = trim(m[1]).lower()
        if name not in names:
            unknown.append(m[1])
            return m[0]
        i = names.index(name)
        if not cells[i]:
            missing.append(headers[i])
        return percent_encoded(cells[i])

    return re.sub(r"\{([^{}]+)\}", one, pattern), missing, unknown


def safe_name(s, fallback):
    s = "".join(ch if ch in " ._'\u2019&+()-" or unicodedata.category(ch)[0] in "LN" else " " for ch in unicodedata.normalize("NFC", s))
    s = trim(SPACES.sub(" ", s)).strip(".")
    return trim(s[:60]) or fallback


def _row_payload(row, columns, headers, cell, clean, country):
    if columns.mode == "contact":
        p = build_payload("contact", {"name": cell["title"], "phone": cell["phone"], "email": cell["email"], "org": cell["org"],
                                      "title": cell["line"], "country": country})
        if not cell["phone"] and not cell["email"]:
            p.problem("empty", "No phone number or email address in this row.")
        return p
    if columns.mode == "pattern" and not trim(columns.pattern):
        name = headers[max(0, columns.title)] if headers else "Name"
        return Payload("", problems=[{"id": "no-pattern", "say": f"There is no link yet. Write one that uses a column name in curly brackets, like {{{name}}}."}])
    if columns.mode == "pattern":
        text, missing, unknown = fill_pattern(columns.pattern, headers, row.cells)
        p = inspect_link(text, clean)
        if unknown:
            p.problems = [{"id": "unknown", "say": f"There is no column called {' or '.join(f'“{n}”' for n in unknown)}."}]
        elif missing:
            p.problem("missing", f"The {' and '.join(missing)} cell is blank.")
        return p
    raw = columns.link >= 0 and row.links[columns.link] or cell["link"]
    if not raw:
        return Payload("", problems=[{"id": "empty", "say": "No link in this row."}])
    if looks_like_link(raw) or re.match("https?:", raw, re.I):
        return inspect_link(raw, clean)
    if re.match("WIFI:|BEGIN:", raw, re.I):
        return Payload(raw)
    if PHONE.fullmatch(raw):
        p = build_payload("phone", {"number": raw, "country": country})
        p.note("as-phone", "This is a phone number, so the code offers to call it.")
    elif EMAIL.fullmatch(raw):
        p = build_payload("email", {"to": raw})
        p.note("as-email", "This is an email address, so the code starts an email.")
    else:
        p = Payload(raw)
        p.note("as-text", "This is not a link, so phones will just show it as text.")
    return p


def build_list(table, columns, level="M", clean=True, country="44", even=True):
    """One item for every row, each with its code or the reason it has none."""
    items = []
    digits = max(2, len(str(len(table.rows))))
    for k, row in enumerate(table.rows):
        cell = {name: row.cells[getattr(columns, name)] if getattr(columns, name) >= 0 else "" for name in COLUMNS}
        p = _row_payload(row, columns, table.headers, cell, clean, country)
        item = Item(row.line, cell["title"], cell["line"], p.text, f"{k + 1:0{digits}d} {safe_name(cell['title'], 'code')}",
                    notes=p.notes, problems=p.problems)
        copies = cell["copies"]
        if re.fullmatch(r"[0-9]+(\.0+)?", copies):
            item.copies = min(500, int(copies.partition(".")[0]))
            if int(copies.partition(".")[0]) > 500:
                item.notes.insert(0, {"id": "copies", "say": f"This prints 500 copies at most, not {copies}."})
        elif copies:
            item.notes.insert(0, {"id": "copies", "say": f"“{cut(copies, 20)}” is not a number of copies, so there will be one."})
        if not item.problems:
            try:
                item.code = code_for(Payload(item.text), level)
            except TooLong as e:
                item.problems.append({"id": "too-long", "say": str(e)})
        items.append(item)
    good = [i for i in items if i.code]
    _spot_twins(good)
    # Give every code the same number of squares, so a sheet looks even.
    top = max((i.code.version for i in good), default=1)
    for item in good if even else []:
        if item.code.version < top:
            item.code = code_for(Payload(item.text), level, min_version=top)
    return items


def _spot_twins(items):
    """The same link twice is usually a copy and paste slip."""
    seen, names = {}, {}
    for item in items:
        first = seen.setdefault(item.text, item)
        if first is not item:
            called = f" ({first.title})" if first.title and first.title != item.title else ""
            item.notes.insert(0, {"id": "duplicate", "say": f"Same destination as row {first.row}{called}."})
            item.twin = first.row
        key = item.title.lower()
        if key and key in names and names[key].text != item.text:
            item.notes.insert(0, {"id": "same-name", "say": f"Row {names[key].row} has the same name but a different destination."})
        elif key:
            names[key] = item


def reads_back(code, text):
    """Reads a code from a fresh drawing, as a last check."""
    codes = read_picture(plain_print(code, 4, 4), quick=True, invert=False).codes
    return bool(codes) and codes[0].text == text


def read_back_all(items):
    return [bool(i.code) and reads_back(i.code, i.text) for i in items]


def list_index(items, ext):
    rows = [["Row", "Title", "Second line", "Opens", "File", "Notes"]]
    for i in items:
        rows.append([i.row, i.title, i.line, i.text, f"{i.file}.{ext}" if i.code else "", " ".join(n["say"] for n in i.problems + i.notes)])
    return write_csv(rows)
