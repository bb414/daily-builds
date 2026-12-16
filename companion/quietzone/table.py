"""Reading lists: CSV and TSV however they were exported, and Excel files."""

import io
import re
import zipfile
import zlib
from dataclasses import dataclass
from typing import NamedTuple

from .browser import SPACE, number_text, trim
from .decode import decode_bytes
from .payload import looks_like_link


class NotAList(ValueError):
    """The file cannot be read as a list, with the reason in plain words."""


class Linked(NamedTuple):
    """A cell that shows one thing and opens another."""
    text: str
    link: str


class Row(NamedTuple):
    line: int
    cells: list
    links: list


@dataclass
class Table:
    headers: list
    rows: list
    notes: list
    sheet: str | None
    headed: bool


# ---- text files ----

def decode_text(raw):
    for mark, charset in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(mark):
            return raw[2:].decode(charset, "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return decode_bytes(raw, "cp1252")


def parse_delimited(text, sep):
    """Rows of cells, allowing for quotes, line breaks inside them and quotes
    that are never closed."""
    rows, row, cell = [], [], ""
    quoted = False
    i = 0
    while i < len(text):
        c = text[i]
        if quoted:
            if c != '"':
                cell += c
            elif text[i + 1:i + 2] == '"':
                cell += '"'
                i += 1
            else:
                quoted = False
        elif c == '"' and not trim(cell):
            quoted, cell = True, ""
        elif c == sep or c in "\r\n":
            row.append(cell)
            cell = ""
            if c != sep:
                i += text[i:i + 2] == "\r\n"
                rows.append(row)
                row = []
        else:
            cell += c
        i += 1
    if cell or row:
        rows.append([*row, cell])
    return rows


def guess_separator(text):
    lines = [line for line in re.split("\r?\n", text) if trim(line)][:12]
    best = None, 0
    for sep in "\t,;|":
        counts = sorted(len((parse_delimited(line, sep) or [[]])[0]) for line in lines)
        most = counts[len(counts) // 2] if counts else 1
        if most > 1:
            score = counts.count(most) / len(counts) * 10 + min(most, 8) + (sep == "\t")
            if score > best[1]:
                best = sep, score
    return best[0]


# ---- Excel ----

_NAMED = {"lt": "<", "gt": ">", "quot": '"', "apos": "'", "amp": "&"}


def _unescape(s):
    def one(m):
        if m[1]:
            return _NAMED[m[1]]
        return chr(int(m[2]) if m[2] else int(m[3], 16))
    return re.sub("&(?:(lt|gt|quot|apos|amp)|#([0-9]+)|#[xX]([0-9a-fA-F]+));", one, s)


def _attribute(text, name):
    m = re.search(rf'(?<![\w:]){name}="([^"]*)"', text)
    return _unescape(m[1]) if m else None


def _runs(xml):
    """All the text in a cell, without the pronunciation guides some carry."""
    xml = re.sub("<rPh.*?</rPh>", "", xml, flags=re.S)
    return "".join(map(_unescape, re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", xml, re.S)))


def read_workbook(raw):
    """Every sheet that can be seen and has rows, as (name, rows)."""
    try:
        book = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise NotAList("This file is cut short or is not really a zip.") from None

    def part(name):
        if name not in book.NameToInfo:
            return ""
        try:
            return book.read(name).decode("utf-8", "replace")
        except RuntimeError:
            raise NotAList("This file is protected with a password.") from None
        except (zipfile.BadZipFile, EOFError, zlib.error):
            raise NotAList("This file is damaged.") from None

    def targets(name):
        return {_attribute(r, "Id"): _attribute(r, "Target") or "" for r in re.findall(r"<Relationship\s([^>]*)/?>", part(name))}

    shared = [_runs(si) for si in re.findall(r"<si(?:\s[^>]*)?>(.*?)</si>", part("xl/sharedStrings.xml"), re.S)]
    main = part("xl/workbook.xml")
    if not main:
        raise NotAList("This is a zip file, but not an Excel workbook.")
    places = {k: v[1:] if v.startswith("/") else "xl/" + v for k, v in targets("xl/_rels/workbook.xml.rels").items()}
    sheets = []
    for about in re.findall(r"<sheet\s([^>]*)/?>", main):
        if re.search('state="(very)?hidden"', about, re.I):
            continue
        path = places.get(_attribute(about, "r:id"), "")
        xml = part(path)
        links = {}
        if "<hyperlink" in xml:
            known = targets(re.sub("([^/]+)$", r"_rels/\1.rels", path))
            for h in re.findall(r"<hyperlink\s([^>]*)/?>", xml):
                where = (_attribute(h, "ref") or "").split(":")[0]
                links[where] = known.get(_attribute(h, "r:id"))
        rows = [_sheet_row(row, shared, links) for row in re.findall(r"<row\b[^>]*(?<!/)>(.*?)</row>", xml, re.S)]
        if rows:
            sheets.append((_attribute(about, "name") or "Sheet", rows))
    if not sheets:
        raise NotAList("The workbook has no rows in it.")
    return sheets


def _sheet_row(xml, shared, links):
    row = []
    for about, _, body in re.findall(r"<c\b([^>]*?)(/>|>(.*?)</c>)", xml, re.S):
        where = _attribute(about, "r") or ""
        column = len(row)
        letters = re.match("[A-Z]+", where)
        if letters:
            column = 0
            for ch in letters[0]:
                column = column * 26 + ord(ch) - 64
            column -= 1
        kind = _attribute(about, "t")
        value = re.search("<v>(.*?)</v>", body, re.S)
        value = _unescape(value[1]) if value else ""
        if kind == "s":
            value = shared[int(value)] if value.isdigit() and int(value) < len(shared) else ""
        elif kind == "inlineStr":
            value = _runs(body)
        elif kind != "str" and re.fullmatch(r"[0-9]+\.[0-9]{9,}", value):
            value = number_text(float(f"{float(value):.12g}"))
        row += [""] * (column + 1 - len(row))
        link = links.get(where)
        row[column] = Linked(value, link) if link and not looks_like_link(trim(value)) else value
    return row


# ---- any list in, one table out ----

def read_table(source, name=None):
    """source is the bytes of a file, or text. Raises NotAList."""
    notes, sheet, rows = [], None, None
    if isinstance(source, bytes):
        if source.startswith(b"PK"):
            sheets = sorted(read_workbook(source), key=lambda s: -len(s[1]))
            sheet, rows = sheets[0]
            if len(sheets) > 1:
                notes.append(f"Read the sheet “{sheet}”, the longest of {len(sheets)}.")
        elif source.startswith(b"\xd0\xcf"):
            raise NotAList("This is an old .xls file or one with a password. Save it as .xlsx or .csv and try again.")
        elif source.startswith(b"%P"):
            raise NotAList("This is a PDF, not a list. To look at the codes on it, use the check command.")
        else:
            source = decode_text(source)
    if rows is None:
        text = source.removeprefix("﻿")
        said = re.match("sep=(.)\r?\n", text, re.I)
        sep = said[1] if said else guess_separator(text)
        rows = parse_delimited(text[said.end():] if said else text, sep) if sep else [[line] for line in re.split("\r?\n", text)]

    def flat(c):
        return trim(c.text if isinstance(c, Linked) else c)

    def width(row):
        return sum(bool(flat(c)) for c in row)

    body = [(i + 1, row) for i, row in enumerate(rows) if width(row)]
    if not body:
        raise NotAList(f"There is nothing in {f'“{name}”' if name else 'that list'} to read.")
    blank = len(rows) - len(body)
    # Titles above the real headings have fewer cells than the rows below.
    typical = sorted(width(row) for _, row in body)[len(body) // 2]
    top = 0
    while top < len(body) - 1 and top < 8 and width(body[top][1]) < min(typical, 2):
        top += 1
    if top:
        notes.append(f"Skipped {top} {'line' if top == 1 else 'lines'} above the headings.")
    body = body[top:]
    first = [flat(c) for c in body[0][1]]
    headed = (len(body) > 1 and all(not looks_like_link(c) or re.fullmatch("link|url|web|website", c, re.I) for c in first)
              and any(re.search("[a-z]", c, re.I) for c in first) and not any(re.fullmatch(rf"\+?[0-9{SPACE}().-]{{9,}}", c) for c in first))
    columns = max(len(row) for _, row in body)
    headers = []
    for i in range(columns):
        base = (first[i] if headed and i < len(first) else "") or f"Column {i + 1}"
        head, k = base, 2
        while head in headers:
            head, k = f"{base} {k}", k + 1
        headers.append(head)
    data = []
    for line, row in body[headed:]:
        row = row + [""] * (columns - len(row))
        data.append(Row(line, [flat(c) for c in row], [c.link if isinstance(c, Linked) else None for c in row]))
    # Columns nobody filled in are noise.
    keep = [i for i in range(columns) if any(r.cells[i] or r.links[i] for r in data)]
    if blank:
        notes.append(f"Passed over {blank} blank {'row' if blank == 1 else 'rows'}.")
    return Table([headers[i] for i in keep],
                 [Row(r.line, [r.cells[i] for i in keep], [r.links[i] for i in keep]) for r in data], notes, sheet, headed)


def write_csv(rows):
    """As text, with the mark at the front that Excel needs for accents."""
    def cell(value):
        s = "" if value is None else str(value)
        return '"' + s.replace('"', '""') + '"' if re.search('[",\r\n]', s) or s != trim(s) else s
    return "﻿" + "".join(",".join(map(cell, row)) + "\r\n" for row in rows)
