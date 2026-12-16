"""The commands: make, sheet, check, proof, links, stamp and watch.

Every command ends with 0 if all is well, 1 if there is something to fix and 2
if it could not run."""

import argparse
import base64
import io
import json
import math
import re
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import numpy as np
import pypdfium2

from . import links, look, stamp
from .browser import counted, half_up
from .check import easy_distance, say_distance, say_mm
from .decode import grey_from_rgba, read_picture
from .draw import best_logo_share, code_svg, data_uri, draw_code, drawing_image, judge_colours
from .encode import LEVELS, TooLong
from .files import OPENABLE, CannotOpen, pictures_in
from .lists import COLUMNS, build_list, guess_columns, list_index, read_back_all, reads_back
from .payload import KINDS, build_payload, code_for, explain, looks_like_link, tidy_text
from .pdf import PdfWriter, load_fonts
from .proof import compare_proof
from .report import html_report
from .sheets import LABELS, PIECES, Piece, layout_sheets, pages_pdf, put_code
from .table import NotAList, read_table, write_csv
from .watch import Watcher
from .words import can_draw

FINE, TO_FIX, COULD_NOT = 0, 1, 2
LISTS = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm")


class Stop(Exception):
    """Ends a command, with the reason to print and the exit code."""

    def __init__(self, say, code=COULD_NOT):
        super().__init__(say)
        self.code = code


def write(path, content):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="")
    except OSError as e:
        raise Stop(f"Could not write {path}: {e.strerror or e}.") from None


# ---- things typed on the command line ----

def distance(text):
    """2m, 1.5 m, 40cm or 800mm, as millimetres."""
    m = re.fullmatch(r"\s*([0-9]+(?:[.,][0-9]+)?)\s*(mm|cm|m)\s*", text, re.I)
    if not m or float(m[1].replace(",", ".")) <= 0:
        raise argparse.ArgumentTypeError(f"“{text}” is not a distance. Write it like 2m, 1.5m, 40cm or 800mm.")
    return float(m[1].replace(",", ".")) * {"mm": 1, "cm": 10, "m": 1000}[m[2].lower()]


def size(text):
    """A size in mm, with or without saying so."""
    return distance(text if re.search("[a-z]", text, re.I) else text + "mm")


def offset(text):
    return 0.0 if re.fullmatch("0+ *(mm|cm|m)?", text) else size(text)


def colour(text):
    if not re.fullmatch("#?([0-9a-f]{3}|[0-9a-f]{6})", text, re.I):
        raise argparse.ArgumentTypeError(f"“{text}” is not a colour. Write it like #062b45.")
    return "#" + text.lstrip("#").lower()


def paper(text):
    return text if text == "none" else colour(text)


def pair(text):
    """Two numbers with an x between them, such as 63.5x38.1."""
    m = re.fullmatch(r"([0-9.]+)\s*[x×,]\s*([0-9.]+)", text)
    if not m:
        raise argparse.ArgumentTypeError(f"“{text}” should be two numbers with an x between, like 63.5x38.1.")
    return float(m[1]), float(m[2])


def page_numbers(text):
    """all, or 1, or 1,3-5. Counted from 1 here and from 0 inside."""
    if text.lower() == "all":
        return None
    out = []
    for part in text.split(","):
        m = re.fullmatch(r"\s*([1-9][0-9]*)(?:-([1-9][0-9]*))?\s*", part)
        if not m:
            raise argparse.ArgumentTypeError(f"“{text}” should be all, or page numbers such as 1 or 1,3-5.")
        out += range(int(m[1]) - 1, int(m[2] or m[1]))
    return sorted(set(out))


def whole(text):
    if not re.fullmatch("[1-9][0-9]*", text):
        raise argparse.ArgumentTypeError(f"“{text}” should be a whole number from 1 up.")
    return int(text)


# ---- what several commands share ----

def add_look(parser, mm=40, about="width of the code itself, not counting its margin"):
    g = parser.add_argument_group("how the code looks")
    g.add_argument("--mm", type=size, default=mm, help=f"{about} (normally {mm})")
    g.add_argument("--level", choices=list(LEVELS), default="M", help="least repair: L, M, Q or H (normally M, raised when it costs nothing)")
    g.add_argument("--ink", type=colour, default="#0b2e4a", help="colour of the code, such as #062b45")
    g.add_argument("--paper", type=paper, default="#ffffff", help="colour behind it, or none")
    g.add_argument("--shape", choices=("square", "soft", "dot", "tile"), default="square", help="shape of the small squares")
    g.add_argument("--corner", choices=("square", "round", "soft"), default="square", help="shape of the three corner squares")
    g.add_argument("--logo", metavar="PICTURE", help="a picture for the middle, with the repair level raised to make room")


def add_message(parser):
    g = parser.add_argument_group("what goes in it")
    g.add_argument("main", nargs="?", metavar="WORDS", help="the link, or the main part of the kind you chose")
    g.add_argument("--kind", choices=KINDS, help="normally a link if it looks like one, otherwise plain text")
    for flag, about in (
            ("url", "link or contact: the web address"), ("text", "text: the words to show"),
            ("ssid", "wifi: network name"), ("password", "wifi: password"),
            ("name", "contact or pay: the name"), ("org", "contact: organisation"), ("title", "contact: role. event: its name"),
            ("phone", "contact: mobile number"), ("work-phone", "contact: work number"), ("email", "contact: email address"),
            ("address", "contact: postal address"), ("note", "contact: a note"),
            ("date", "event: the day, as 2026-07-04"), ("start", "event: start time, as 09:30"), ("end", "event: end time"),
            ("end-date", "event: last day, if it is another"), ("place", "event: where"), ("notes", "event: more about it"),
            ("number", "message or phone: the number"), ("body", "message or email: the words"), ("to", "email: the address"),
            ("subject", "email: the subject"), ("account", "pay: IBAN, Czech account number, UEN or mobile number"),
            ("amount", "pay: how much"), ("reference", "pay: the message to go with it"), ("bic", "pay: bank code, if needed"),
            ("symbol", "pay: variable symbol (Czech payments)"), ("expiry", "pay: last day it can be paid (PayNow)")):
        g.add_argument("--" + flag, help=about)
    g.add_argument("--security", choices=("WPA", "WEP", "nopass"), default="WPA", help="wifi: kind of password (nopass for none)")
    g.add_argument("--hidden", action="store_true", help="wifi: the network does not show itself")
    g.add_argument("--app", choices=("whatsapp", "sms"), default="whatsapp", help="message: which app to open")
    g.add_argument("--scheme", choices=("sepa", "cz", "paynow"), default="sepa", help="pay: euros, Czech koruna or Singapore dollars")
    g.add_argument("--country", default="44", help="dialling code for numbers written without one (normally 44)")
    g.add_argument("--keep-tracking", action="store_true", help="link: leave utm and similar tracking in")


def add_columns(parser):
    g = parser.add_argument_group("the list", "Columns are guessed from their headings. Name one here to choose it yourself.")
    for name, about in (("link", "the links"), ("title", "the main words"), ("line", "the second line of words"), ("copies", "how many of each"),
                        ("phone", "phone numbers, for contact codes"), ("email", "email addresses, for contact codes"),
                        ("org", "organisations, for contact codes")):
        g.add_argument("--" + name, metavar="COLUMN", help=f"the column with {about}")
    g.add_argument("--pattern", metavar="ADDRESS", help="build each link from other columns, such as 'https://example.org/order?table={Table}'")
    g.add_argument("--country", default="44", help="dialling code for numbers written without one (normally 44)")
    g.add_argument("--keep-tracking", action="store_true", help="leave utm and similar tracking in the links")


MAIN_PART = {"link": "url", "wifi": "ssid", "contact": "name", "event": "title", "pay": "account", "message": "number",
             "email": "to", "phone": "number", "text": "text"}
BROWSER_NAMES = {"work_phone": "workPhone", "end_date": "endDate"}


def message_from(args):
    """The Payload asked for, stopping if there is anything wrong with it."""
    kind = args.kind or ("link" if args.url or looks_like_link(tidy_text(args.main)) else "text")
    fields = {BROWSER_NAMES.get(k, k): v for k, v in vars(args).items()}
    if args.main is not None:
        fields[MAIN_PART[kind]] = args.main
    fields["clean"] = not args.keep_tracking
    for name in ("start", "end"):
        if kind == "event" and fields[name] and not re.fullmatch("([01]?[0-9]|2[0-3]):[0-5][0-9]", fields[name]):
            raise Stop(f"“{fields[name]}” is not a time. Write it like 09:30.")
    payload = build_payload(kind, fields)
    for n in payload.problems:
        say = n["say"].replace("Choose “show some words” above", "Use --kind text").replace("choose “No password”", "use --security nopass")
        print("To fix:", say)
    if payload.problems:
        raise Stop("Nothing was made.", TO_FIX)
    return payload


def style_from(args):
    style = {k: getattr(args, k) for k in ("ink", "paper", "shape", "corner")}
    if getattr(args, "logo", None):
        raw = base64.b64decode(args.logo.partition(",")[2]) if args.logo.startswith("data:") else read_file(args.logo)
        try:
            picture = next(pictures_in(raw, "The logo")).image
        except CannotOpen as e:
            raise Stop(f"The logo would not open. {e}") from None
        kind = "png" if raw.startswith(b"\x89PNG") else "jpeg" if raw.startswith(b"\xff\xd8") else None
        if not kind:
            raise Stop("A logo needs to be a PNG or a JPEG.")
        style.update(logo=data_uri(raw, kind), logo_ratio=picture.width / picture.height)
    _, grade, say = judge_colours(args.ink, args.paper)
    if grade == "stop":
        raise Stop(say, TO_FIX)
    if say:
        print("Worth knowing:", say)
    return style


def read_file(path):
    try:
        return Path(path).read_bytes()
    except IsADirectoryError:
        raise Stop(f"{path} is a folder, not a file.") from None
    except OSError as e:
        raise Stop(f"Could not read {path}: {e.strerror or e}.") from None


def load_list(path, args, level="M"):
    """Reads the list, settles the columns and returns the items."""
    try:
        table = read_table(read_file(path), Path(path).name)
    except NotAList as e:
        raise Stop(str(e)) from None
    columns = guess_columns(table)
    for name in COLUMNS:
        asked = getattr(args, name)
        if asked:
            setattr(columns, name, find_column(table.headers, asked))
    if args.link:
        columns.mode = "link"
    elif args.pattern:
        columns.mode, columns.pattern = "pattern", args.pattern
    elif args.phone or args.email:
        columns.mode = "contact"
    elif columns.mode == "pattern":
        raise Stop("No column of links was found. The columns are " + ", ".join(table.headers) +
                   ".\nName one with --link, or build the links with --pattern 'https://example.org/{" + table.headers[0] + "}'.")
    for note in table.notes:
        print(note)
    shown = {"title": "words", "line": "second line", "copies": "copies"}
    if columns.mode == "link":
        shown = {"link": "links", **shown}
    elif columns.mode == "contact":
        shown.update(phone="phone", email="email", org="organisation")
    print("Columns: " + ", ".join(f"{label} from “{table.headers[getattr(columns, name)]}”"
                                  for name, label in shown.items() if getattr(columns, name) >= 0) + ".")
    return build_list(table, columns, level, not args.keep_tracking, args.country)


def find_column(headers, asked):
    names = [h.strip().lower() for h in headers]
    if asked.strip().lower() in names:
        return names.index(asked.strip().lower())
    raise Stop(f"There is no column called “{asked}”. The columns are {', '.join(headers)}.")


def row_name(item):
    return f"Row {item.row} ({item.title})" if item.title else f"Row {item.row}"


def draw_with(code, style):
    """The drawing, with any logo kept small enough to leave repairs to spare."""
    if not style.get("logo"):
        return draw_code(code, style)
    room = best_logo_share(code)
    if not room:
        raise Stop("There is no room for a logo in this code. Leave the logo out, or put less in the code.", TO_FIX)
    return draw_code(code, {**style, "logo_size": min(0.22, room)})


# ---- make ----

def cmd_make(args):
    payload = message_from(args)
    style = style_from(args)
    try:
        code = code_for(payload, "H" if args.logo else args.level)
    except TooLong as e:
        raise Stop(str(e), TO_FIX) from None
    drawing = draw_with(code, style)
    print(explain(payload.text).does)
    print("It says: " + payload.text.replace("\n", "\n         "))
    for n in payload.notes:
        print("Worth knowing:", n["say"])
    if args.terminal:
        print("\n" + in_terminal(code, sys.stdout.isatty()) + "\n")
    good = reads_back(code, payload.text)
    for out in map(Path, args.out or ([] if args.terminal else ["code.svg"])):
        content = finished_code(out.suffix.lower(), code, drawing, args.mm)
        good = good and any(c.text == code.text for picture in pictures_in(content, out.name) for c in picture.read().codes)
        if good:
            write(out, content)
            print(f"Wrote {out}, {say_mm(args.mm)} wide without its margin, and read it back.")
    if not good:
        raise Stop("The finished code could not be read back, so it was not kept. Use darker ink, a plainer shape or a smaller logo.", TO_FIX)
    print(f"Easy to read from up to {say_distance(easy_distance(args.mm, code.size))} away.")
    return FINE


def finished_code(kind, code, drawing, mm):
    """The contents of an .svg, .png or .pdf, at its true size."""
    if kind == ".svg":
        return code_svg(drawing, mm, explain(code.text).does).encode("utf-8")
    side = mm / drawing.modules * drawing.span
    if kind == ".pdf":
        book = PdfWriter({}, "QR code")
        put_code(book.add_page(side, side), drawing, 0, 0, side)
        return book.finish()
    if kind != ".png":
        raise Stop("The file name should end in .svg, .png or .pdf.")
    # About 600 dots to the inch, but never an enormous picture.
    scale = max(4, min(math.ceil(side / 25.4 * 600 / drawing.span), 6000 // drawing.span))
    picture = drawing_image(drawing, scale)
    dpi = picture.width / (side / 25.4)
    held = io.BytesIO()
    picture.save(held, "PNG", dpi=(dpi, dpi), optimize=True)
    return held.getvalue()


def in_terminal(code, coloured):
    """Two rows of squares to a line of text, with the margin."""
    rows = [[0] * (code.size + 8)] * 4 + [[0] * 4 + row + [0] * 4 for row in code.grid.tolist()] + [[0] * (code.size + 8)] * 5
    lines = ["".join(" ▀▄█"[a + 2 * b] for a, b in zip(*two)) for two in zip(rows[::2], rows[1::2])]
    return "\n".join(f"\x1b[38;5;16;48;5;231m{line}\x1b[0m" if coloured else line for line in lines)


# ---- sheet ----

def cmd_sheet(args):
    if not args.list:
        raise Stop("Say which list to use, such as: python -m quietzone sheet stalls.csv")
    name = Path(args.list).stem
    folder = Path(args.out or f"{name} codes")
    if args.save_job:
        save_job(args, folder)
    fonts = load_printing_fonts()
    items = load_list(args.list, args, "H" if args.logo else args.level)
    for item, reads in zip(items, read_back_all(items)):
        if item.code and not reads:
            item.code = None
            item.problems.append({"id": "unread", "say": "The finished code could not be read back."})
        for n in item.problems:
            print(f"To fix: {row_name(item)}: {n['say']}")
        if item.warned:
            print(f"Worth knowing: {row_name(item)}: {' '.join(n['say'] for n in item.notes)}")
        if item.code and not item.copies:
            print(f"{row_name(item)} asks for no copies, so it is left off the sheet.")
    good = [i for i in items if i.code]
    bad = len(items) - len(good)
    if bad and args.strict:
        raise Stop(f"Stopped because {counted(bad, 'row has', 'rows have')} something to fix. Nothing was made.", TO_FIX)
    if not any(i.copies for i in good):
        raise Stop("There is nothing to print.", TO_FIX)
    wordless = check_words(good, fonts)
    style = style_from(args)
    drawings = [draw_with(i.code, style) for i in good]
    pieces = [Piece(d, i.title, i.line, args.ink, args.paper, i.copies) for i, d in zip(good, drawings) if i.copies]
    made = layout_sheets(pieces, "custom" if args.custom else args.sheet, fonts, args.start, args.custom and custom_grid(*args.custom), args.outlines)
    if args.start > made.per_page:
        raise Stop(f"There are only {made.per_page} to a page, so it cannot start at {args.start}.")
    sheet_file = folder / f"{name}.pdf"
    raw = pages_pdf(made.pages, fonts, name)
    write(sheet_file, raw)
    unread = sheet_reads_back(raw, made.pages, [i.text for i in good for _ in range(i.copies)])
    kind = "your own labels" if args.custom else {**LABELS, **PIECES}[args.sheet]["name"]
    print(f"Wrote {sheet_file}: {counted(made.pieces, 'code', 'codes')} on {counted(len(made.pages), 'page', 'pages')} ({kind}).")
    if args.each != "none":
        for i, d in zip(good, drawings):
            write(folder / "codes" / f"{i.file}.{args.each}", finished_code(f".{args.each}", i.code, d, args.mm))
        write(folder / "index.csv", list_index(items, args.each))
        print(f"Wrote {counted(len(good), 'file', 'files')} to {folder / 'codes'}, and {folder / 'index.csv'} to say which is which.")
    print(f"The codes are {say_mm(made.code_mm)} wide, easy to read from up to {say_distance(easy_distance(made.code_mm, good[0].code.size))} away. "
          "Print at actual size, not fit to page.")
    if unread:
        raise Stop(f"{counted(unread, 'code', 'codes')} on the finished sheet could not be read back. Use a bigger label, darker ink or shorter links.", TO_FIX)
    print("Every code on the finished sheet was read back.")
    if bad:
        print(f"{counted(bad, 'row was', 'rows were')} left out. Fix and run it again.")
    return TO_FIX if bad or wordless else FINE


def save_job(args, folder):
    kept = {k: v for k, v in vars(args).items() if k not in ("run", "save_job", "job")}
    kept["list"], kept["out"] = str(Path(args.list).resolve()), str(folder.resolve())
    if args.logo and not args.logo.startswith("data:"):
        kept["logo"] = str(Path(args.logo).resolve())
    write(args.save_job, json.dumps(kept, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved these choices in {args.save_job}. Next time: python -m quietzone sheet --job {args.save_job}")


def custom_grid(label, grid, first, step):
    """Your own labels, in the same form as LABELS."""
    cols, rows = map(int, grid)
    right, foot = (a + b * (n - 1) + c for a, b, n, c in zip(first, step, (cols, rows), label))
    if min(*label, cols, rows) < 1 or right > 210.5 or foot > 297.5:
        raise Stop("Those labels do not fit on an A4 page. Check --custom: size, columns x rows, first corner, then step.")
    return {"w": label[0], "h": label[1], "cols": cols, "rows": rows, "x": first[0], "y": first[1], "dx": step[0], "dy": step[1]}


def load_printing_fonts():
    try:
        return load_fonts()
    except FileNotFoundError as e:
        raise Stop(str(e)) from None


def check_words(items, fonts):
    """Blanks words no typeface here can print, and says which rows."""
    wordless = 0
    for i in items:
        for part, weight in (("title", 700), ("line", 500)):
            text = getattr(i, part)
            if not fonts[weight].has(text) and not can_draw(text):
                print(f"To fix: {row_name(i)}: no typeface on this computer can print “{text}”, so only the code is there.")
                setattr(i, part, "")
                wordless += 1
    return wordless


def sheet_reads_back(raw, pages, wanted):
    """Cuts every code out of the finished PDF and reads it. Returns how many
    could not be read."""
    wanted = iter(wanted)
    unread = 0
    per_mm = 300 / 25.4
    with closing(pypdfium2.PdfDocument(raw)) as book:
        for page, drawn in zip(pages, book):
            grey = grey_from_rgba(np.asarray(drawn.render(scale=300 / 72).to_pil().convert("RGBA")))
            spots = [m for m in page.marks if m["type"] == "code" and not m.get("turned")]
            for m in spots:
                top, left, side = (half_up(v * per_mm) for v in (m["y"], m["x"], m["side"]))
                codes = read_picture(grey[top:top + side, left:left + side], quick=True).codes
                unread += next(wanted) not in [c.text for c in codes]
    return unread


# ---- check ----

def files_in(paths):
    """Every file worth opening, and those named outright."""
    out, named = [], set()
    for path in map(Path, paths):
        if path.is_dir():
            out += sorted(p for p in path.rglob("*") if p.suffix.lower() in OPENABLE and p.is_file() and not p.name.startswith("."))
        elif path.exists():
            out.append(path)
            named.add(str(path))
        else:
            raise Stop(f"There is nothing at {path}.")
    if not out:
        raise Stop("There are no pictures or PDFs there to check.")
    return list(dict.fromkeys(out)), named


def cmd_check(args):
    files, named = files_in(args.files)
    sightings = []
    for path in files:
        new = look.look_at(path, distance=args.distance)
        sightings += new
        if not args.quiet:
            print("\n\n".join(map(look.in_words, new)) + "\n")
    print(look.summary(sightings))
    if args.html:
        write(args.html, html_report(sightings, args.distance))
        print(f"Wrote {args.html}.")
    if args.csv:
        write(args.csv, look.as_csv(sightings))
        print(f"Wrote {args.csv}.")
    states = {s.state for s in sightings}
    if states == {"unopened"}:
        return COULD_NOT
    # In a folder, a picture without a code is nothing strange.
    wrong = any(s.wrong and (s.state != "none" or s.file in named) for s in sightings)
    return TO_FIX if wrong or not states & {"read", "unread"} else FINE


# ---- proof ----

def cmd_proof(args):
    items = load_list(args.list, args)
    files, _ = files_in(args.files)
    sightings = [s for path in files for s in look.look_at(path)]
    shut = [s for s in sightings if s.state == "unopened"]
    if len(shut) == len(sightings):
        raise Stop("\n".join(map(look.in_words, shut)))
    codes = [(s.text, s.place) for s in sightings if s.state == "read"]
    items = [i for i in items if i.copies]
    if args.ignore_copies:
        for i in items:
            i.copies = max(1, Counter(text for text, _ in codes)[i.text])
    result = compare_proof(items, codes)
    rows = [["Result", "Row", "Title", "Should open", "Wanted", "Found", "Where", "What is wrong"]]

    def tell(say, *cells):
        print(say)
        rows.append(cells)

    for r in result.rows:
        where, times = "; ".join(r.where), counted(r.got, "time", "times")
        cells = r.state, r.row, r.title, r.text, r.want, r.got, where, ""
        if r.state == "there":
            rows.append(cells)
        elif r.state == "missing":
            tell(f"Missing: {row_name(r)} is not there. It should open {r.text}", *cells)
        elif r.state == "short":
            tell(f"Too few: {row_name(r)} is there {times}, not {r.want}.", *cells)
        else:
            tell(f"Too many: {row_name(r)} is there {times}, not {r.want}: {where}.", *cells)
    for e in result.extras:
        if e.like:
            tell(f"Wrong: {e.where} opens {e.text}\n  It looks meant for {row_name(e.like)}, which should open {e.like.text} ({e.how}).",
                 "wrong", e.like.row, e.like.title, e.like.text, "", "", e.where, f"Opens {e.text}: {e.how}")
        else:
            tell(f"Extra: {e.where} opens {e.text}, which is not on the list.", "extra", "", "", "", "", "", e.where, f"Opens {e.text}")
    for s in sightings:
        if s.state in ("unread", "unopened"):
            tell(look.in_words(s), "unread", "", "", "", "", "", s.place, " ".join(s.say("fix")))
    left_out = [i for i in items if not i.code]
    for i in left_out:
        tell(f"To fix in the list: {row_name(i)}: {' '.join(n['say'] for n in i.problems)}", "bad row", i.row, i.title, i.text, "", "", "", "")
    print(f"{result.count('there')} of {counted(len(result.rows), 'row is', 'rows are')} right. "
          f"{counted(len(codes), 'code was', 'codes were')} read from {counted(len(files), 'file', 'files')}.")
    if args.csv:
        write(args.csv, write_csv(rows))
        print(f"Wrote {args.csv}.")
    return FINE if len(rows) == 1 + result.count("there") else TO_FIX


# ---- links ----

def cmd_links(args):
    places, wrong, rows = {}, 0, 0
    for path in args.sources:
        if Path(path).suffix.lower() in LISTS:
            for i in load_list(path, args):
                if re.match("https?://", i.text, re.I):
                    places.setdefault(i.text, []).append(row_name(i))
                elif i.problems:
                    print(f"To fix: {row_name(i)}: {i.problems[0]['say']}")
                    rows += 1
        else:
            for s in (s for file in files_in([path])[0] for s in look.look_at(file)):
                if re.match("https?://", s.text, re.I):
                    places.setdefault(s.text, []).append(s.place)
    if not places:
        raise Stop("There are no web addresses there to visit.")
    print(f"This goes online. It is about to visit {counted(len(places), 'address', 'addresses')} from this computer, and those sites will see the visit.")
    visits = []
    for v in links.visit_all(list(places), args.timeout, args.at_once):
        visits.append(v)
        print(f"\n{v.link}\n  From {'; '.join(places[v.link])}")
        if v.status and v.status < 400:
            print("  It answers" + (f" after {counted(len(v.hops), 'forward', 'forwards')}, at {v.final}." if v.hops else " straight away."))
        for f in v.findings:
            print(("  To fix: " if f["level"] == "fix" else "  Worth knowing: ") + f["say"])
        wrong += v.wrong
    print(f"\n{counted(len(visits), 'address', 'addresses')} checked. " + (f"{counted(wrong, 'needs', 'need')} fixing." if wrong else "Nothing needs fixing.")
          + (f" {counted(rows, 'row on the list has', 'rows on the list have')} no address to visit." if rows else ""))
    if args.csv:
        write(args.csv, links.as_csv(visits, places))
        print(f"Wrote {args.csv}.")
    return TO_FIX if wrong or rows else FINE


# ---- stamp ----

def cmd_stamp(args):
    if (args.x is None) != (args.y is None):
        raise Stop("Give both --x and --y, or use --at for a corner.")
    if args.paper == "none":
        raise Stop("On a poster the code needs its own paper behind it. Leave out --paper for white.")
    source = Path(args.file)
    out = Path(args.out) if args.out else source.with_name(f"{source.stem} with code{source.suffix}")
    if out.resolve() == source.resolve():
        raise Stop("That would write over the original. Choose another name with --out.")
    raw = read_file(source)
    payload = message_from(args)
    style = style_from(args)
    try:
        code = code_for(payload, "H" if args.logo else args.level)
    except TooLong as e:
        raise Stop(str(e), TO_FIX) from None
    drawing = draw_with(code, style)
    where = {"at": args.at, "x": args.x, "y": args.y, "edge": args.edge}
    try:
        if b"%PDF" in raw[:1024]:
            made, warnings, unread = stamp.stamp_pdf(raw, drawing, code.text, args.mm, args.pages, **where)
        else:
            made, warnings, unread, dpi = stamp.stamp_picture(raw, drawing, code.text, args.mm, out.suffix, args.dpi, **where)
            print(f"Taking the picture as {dpi:.0f} dots to the inch when printed. Say otherwise with --dpi.")
    except (CannotOpen, stamp.CannotStamp) as e:
        raise Stop(f"{source}: {e}") from None
    print(explain(payload.text).does)
    for say in [n["say"] for n in payload.notes] + warnings:
        print("Worth knowing:", say)
    if unread:
        raise Stop("The finished code could not be read back, so nothing was kept. Make it bigger or use darker ink.", TO_FIX)
    write(out, made)
    print(f"Wrote {out} and read the code back. It is {say_mm(args.mm)} wide, easy to read from up to {say_distance(easy_distance(args.mm, code.size))} away.")
    return TO_FIX if warnings else FINE


# ---- watch ----

def cmd_watch(args):
    folder = Path(args.folder)
    if not folder.is_dir():
        raise Stop(f"There is no folder at {folder}.")
    watcher = Watcher(folder, args.distance)
    if not args.once:
        print(f"Watching {folder}. Each new picture or PDF is checked as it lands. Press Ctrl and C to stop.", flush=True)
    seen = []
    try:
        for path, sightings in watcher.once(settled=True) if args.once else watcher.forever(args.every):
            seen += sightings
            print(f"{path.name}: {look.summary(sightings)}", flush=True)
    except KeyboardInterrupt:
        print("\nStopped.")
    except OSError as e:
        raise Stop(f"Could not go on watching {folder}: {e.strerror or e}.") from None
    if args.once and not seen:
        print("Nothing new to check.")
    return TO_FIX if any(s.wrong and s.state != "none" for s in seen) else FINE


# ---- the parser ----

EXAMPLES = {
    "make": """examples:
  python -m quietzone make https://example.org/menu --mm 40 -o menu.svg -o menu.png
  python -m quietzone make --kind wifi --ssid "Hall Guest" --password "longenough1" --terminal
  python -m quietzone make --kind event --title "Summer fair" --date 2027-07-03 --start 10:00 --end 16:00 -o fair.pdf""",
    "sheet": """examples:
  python -m quietzone sheet stalls.csv --sheet L7160 --start 5
  python -m quietzone sheet tables.xlsx --pattern 'https://example.org/order?table={Table}' --sheet tent
  python -m quietzone sheet stalls.csv --title Stall --strict --save-job stalls.json
  python -m quietzone sheet --job stalls.json""",
    "check": """examples:
  python -m quietzone check poster.pdf --distance 2m
  python -m quietzone check photos/ --html report.html --csv report.csv""",
    "proof": """examples:
  python -m quietzone proof stalls.csv proof.pdf
  python -m quietzone proof stalls.csv photo1.jpg photo2.jpg --ignore-copies --csv proof.csv""",
    "links": """examples:
  python -m quietzone links stalls.csv
  python -m quietzone links poster.pdf flyer.png --csv links.csv""",
    "stamp": """examples:
  python -m quietzone stamp poster.pdf https://example.org/fair --at bottom-right --mm 30
  python -m quietzone stamp flyer.png https://example.org/fair --x 150 --y 230 --mm 35 --dpi 300""",
    "watch": """examples:
  python -m quietzone watch artwork/ --distance 1.5m
  python -m quietzone watch artwork/ --once""",
}


def build_parser():
    """Returns the parser and, so that saved choices can be put back, the part
    of it for the sheet command."""
    plain = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(
        prog="quietzone", formatter_class=plain, description="QR codes made, printed, checked and compared on your own computer.",
        epilog="Every command ends with 0 if all is well, 1 if there is something to fix and 2 if it could not run.\n"
               "For more on one of them: python -m quietzone make --help")
    commands = parser.add_subparsers(title="commands", metavar="COMMAND", required=True)

    def command(name, run, about):
        p = commands.add_parser(name, help=about, description=about[0].upper() + about[1:] + ".", epilog=EXAMPLES[name], formatter_class=plain)
        p.set_defaults(run=run)
        return p

    def say_so(p, what):
        p.add_argument("--csv", metavar="FILE", help=f"also write {what} as a spreadsheet file")

    p = command("make", cmd_make, "make one code as an SVG, PNG or PDF, or in the terminal")
    add_message(p)
    add_look(p)
    p.add_argument("-o", "--out", action="append", metavar="FILE", help="where to write it: .svg, .png or .pdf (may be given more than once)")
    p.add_argument("--terminal", action="store_true", help="show the code here")

    p = sheet = command("sheet", cmd_sheet, "turn a list into a print-ready PDF and a folder of codes")
    p.add_argument("list", nargs="?", help="a .csv, .tsv, .txt or .xlsx file with a row for each code")
    add_columns(p)
    add_look(p, about="width of the code in each separate file; on the sheet it fills the label")
    g = p.add_argument_group("the print")
    g.add_argument("--sheet", choices=[*LABELS, *PIECES], default="L7160", metavar="NAME",
                   help="label sheet or piece: " + "; ".join(f"{k} ({v['name']})" for k, v in {**LABELS, **PIECES}.items()))
    g.add_argument("--custom", nargs=4, type=pair, metavar=("SIZE", "GRID", "FIRST", "STEP"),
                   help="your own labels: size, columns x rows, corner of the first, and distance from one to the next, such as 50x20 4x12 5x10 52x22")
    g.add_argument("--start", type=whole, default=1, help="first label to use, if some have gone already")
    g.add_argument("--outlines", action="store_true", help="print the edge of every label, for a test on plain paper")
    g.add_argument("--each", choices=("svg", "png", "none"), default="svg", help="what to write for each row as well (normally svg)")
    p.add_argument("-o", "--out", metavar="FOLDER", help="where to put everything (normally the name of the list, then codes)")
    p.add_argument("--strict", action="store_true", help="stop, and make nothing, if any row has something to fix")
    p.add_argument("--save-job", metavar="FILE", help="save all these choices for next time")
    p.add_argument("--job", metavar="FILE", help="use choices saved before, here or by the browser app")

    p = command("check", cmd_check, "check the codes on photos, scans, posters and PDFs")
    p.add_argument("files", nargs="+", help="files or whole folders")
    p.add_argument("--distance", type=distance, help="how far away people will stand, such as 2m or 40cm")
    p.add_argument("--html", metavar="FILE", help="also write a report to open in a browser")
    say_so(p, "the results")
    p.add_argument("--quiet", action="store_true", help="print only the summary")

    p = command("proof", cmd_proof, "compare a printed sheet or a designer’s proof with the list it came from")
    p.add_argument("list", help="the list: .csv, .tsv, .txt or .xlsx")
    p.add_argument("files", nargs="+", help="the proof: a PDF, or photos of it")
    add_columns(p)
    p.add_argument("--ignore-copies", action="store_true", help="only check that each row is there, not how many times")
    say_so(p, "the comparison")

    p = command("links", cmd_links, "go online and visit every web address on a list or a poster")
    p.add_argument("sources", nargs="+", help="lists (.csv, .tsv, .txt, .xlsx), pictures, PDFs or folders")
    add_columns(p)
    p.add_argument("--timeout", type=whole, default=10, help="seconds to wait for each (normally 10)")
    p.add_argument("--at-once", type=whole, default=4, help="how many to visit at the same time (normally 4)")
    say_so(p, "the results")

    p = command("stamp", cmd_stamp, "put a code on a PDF or picture that already exists")
    p.add_argument("file", help="the PDF or picture, which is never changed")
    add_message(p)
    add_look(p, 30)
    g = p.add_argument_group("where it goes")
    g.add_argument("--at", choices=stamp.CORNERS, default="bottom-right", help="which corner (normally bottom-right)")
    g.add_argument("--edge", type=offset, default=5, help="gap in mm from the corner to the white margin (normally 5)")
    g.add_argument("--x", type=offset, help="mm from the left of the page to the code itself")
    g.add_argument("--y", type=offset, help="mm from the top of the page to the code itself")
    g.add_argument("--pages", type=page_numbers, default="1", help="all, or numbers such as 1 or 1,3-5 (normally 1)")
    g.add_argument("--dpi", type=whole, help="for pictures: dots to the inch when printed")
    p.add_argument("-o", "--out", metavar="FILE", help="name for the copy (normally the same with “with code” added)")

    p = command("watch", cmd_watch, "check each file as it lands in a folder")
    p.add_argument("folder", help="the folder to watch")
    p.add_argument("--once", action="store_true", help="check what is there now, then stop")
    p.add_argument("--every", type=whole, default=2, help="seconds between looks (normally 2)")
    p.add_argument("--distance", type=distance, help="how far away people will stand, such as 2m or 40cm")
    return parser, sheet


def choices_from_app(kept):
    """The look, sheet and columns from a file the browser app kept, so a sheet
    designed there can be run from here every week."""
    style, chosen = kept.get("style") or {}, kept.get("list") or {}
    out = {k: style[k] for k in ("ink", "paper", "shape", "corner", "logo") if style.get(k)}
    out.update(mm=kept.get("mm", 40), level=kept.get("level", "M"), keep_tracking=kept.get("clean") is False)
    sheet, grid = chosen.get("sheet"), kept.get("custom")
    if sheet == "custom" and grid:
        out["custom"] = [[grid[a], grid[b]] for a, b in (("w", "h"), ("cols", "rows"), ("x", "y"), ("dx", "dy"))]
    elif sheet:
        out["sheet"] = sheet
    headers, columns = (chosen.get("table") or {}).get("headers") or [], chosen.get("map") or {}
    wanted = {"link": ("link", "title", "line", "copies"), "pattern": ("title", "line", "copies")}.get(
        columns.get("mode"), ("title", "line", "copies", "phone", "email", "org"))
    out.update({k: headers[columns[k]] for k in wanted if 0 <= columns.get(k, -1) < len(headers)})
    if columns.get("mode") == "pattern":
        out["pattern"] = columns.get("pattern")
    return out


def read_job(path, known):
    try:
        saved = json.loads(read_file(path))
    except ValueError:
        saved = None
    if not isinstance(saved, dict):
        raise Stop(f"{path} does not hold saved choices.")
    if saved.get("quietZone") == 1:
        saved = choices_from_app(saved)
    strange = set(saved) - known
    if strange:
        raise Stop(f"{path} has choices this does not know: {', '.join(sorted(strange))}.")
    return saved


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser, sheet = build_parser()
    args = parser.parse_args(argv)
    try:
        if getattr(args, "job", None):
            # Saved choices stand in for the usual ones, so anything typed wins.
            sheet.set_defaults(**read_job(args.job, set(vars(args)) - {"run", "job", "save_job"}))
            args = parser.parse_args(argv)
        return args.run(args)
    except Stop as e:
        print(e, file=sys.stderr)
        return e.code
