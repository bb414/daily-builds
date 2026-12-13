"""Signing PDFs: find the places, make the marks, draw them, keep a record.

The steps follow the browser app's: read the pages, find the places to
sign, choose the role (guessed from the signer's name, as the app does),
make the marks, draw them, and embed the same /DottedLineRecord. The signed
copy is an incremental update: the original bytes stay at the front of
the new file, byte for byte, and only new or changed objects follow. pypdf
(in incremental mode) keeps track of which objects changed; the update
itself is written here, so its cross-reference section is of the same kind
as the original's (a table or a stream), as the app writes it.

Files that cannot be updated that way (damaged ones, and ones locked with
an owner password) are written out in full instead, and the record says
saveMode "rewrite".
"""
import csv
import io
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, ByteStringObject, DictionaryObject, NameObject, TextStringObject

from .common import JS_SPACE_CHARS, WS, pad, plain
from .extract import inherited, read_page, resolve, terminal_field
from .marks import initials_every_page, marks_for_people, person_of, mark_text, progress
from .overlay import OverlayDocument, draw_mark, draw_record_page
from .rawpdf import inspect_pdf_bytes, repair_pdf, sha256_hex, signed_field_names
from .record import (build_record, describe_marks, range_text, read_record, record_hex_bytes, record_page_lines,
                     signers_of)
from .spots import find_spots, guess_role, roles_in, text_lines, writing_zone
from .templates import apply_template, best_template, form_fingerprint

SCAN_NOTE = ("It is a scan with no text layer, and the companion cannot read scans. Open it in the browser "
             "app, which finds the drawn lines on scanned pages.")
LOG_COLUMNS = ["file", "signed_file", "pages", "role", "places_found", "places_filled", "places_left", "marks",
               "save_mode", "original_sha256", "signed_sha256", "notes"]
TEXT_KINDS = ("date", "name", "text")


class SignProblem(Exception):
    """A file that cannot be signed, with the reason in plain words."""


class AlreadySigned(SignProblem):
    """A file the kit's signer has already signed with Dotted line."""


@dataclass
class Options:
    role: str = None
    out_dir: str = None
    initial_every_page: bool = False
    record_page: bool = False
    when: datetime = None
    dry_run: bool = False
    force: bool = False
    also: dict = None          # role -> name of another person in the kit who signs it too


@dataclass
class Outcome:
    """What happened to one file: the row in signing-log.csv, and more."""
    file: str
    status: str = "signed"            # signed, would sign, already signed, skipped, failed
    signed_file: str = ""
    pages: int = 0
    role: str = None
    role_reason: str = ""
    also: dict = field(default_factory=dict)
    places_found: int = 0
    places_filled: int = 0
    places_left: int = 0
    marks: list = field(default_factory=list)
    save_mode: str = ""
    original_sha256: str = ""
    signed_sha256: str = ""
    notes: list = field(default_factory=list)
    record: dict = None

    def log_row(self):
        return {"file": self.file, "signed_file": self.signed_file, "pages": self.pages or "",
                "role": self.role or "", "places_found": self.places_found, "places_filled": self.places_filled,
                "places_left": self.places_left, "marks": "; ".join(describe_marks(self.marks)),
                "save_mode": self.save_mode, "original_sha256": self.original_sha256,
                "signed_sha256": self.signed_sha256, "notes": " ".join(self.notes)}


def output_name(original, pattern=None, when=None):
    """'Lease.pdf' -> 'Lease-signed.pdf', made safe for any file system (as the app's outputName)."""
    # Signing a signed copy again (a countersignature) keeps its name rather than adding "-signed" twice.
    base = re.sub(r"[-_ ]signed\Z", "", re.sub(r"\.pdf\Z", "", str(original or "document"), flags=re.I), flags=re.I)
    date = "%04d-%02d-%02d" % (when.year, when.month, when.day) if when else ""
    name = str(pattern or "{name}-signed").replace("{name}", base).replace("{date}", date)
    name = re.sub(r"[\\/:*?\"<>|#&'\x00-\x1f]+", "-", name)
    name = re.sub(WS + "+", " ", name)
    name = re.sub("^[" + JS_SPACE_CHARS + ".-]+|[" + JS_SPACE_CHARS + ".]+\\Z", "", name)
    return (name or "signed") + ".pdf"


# ---------------------------------------------------------------------------
# Opening the original
# ---------------------------------------------------------------------------

def _try_read(data):
    """A PdfReader if the bytes can be read at all, else None."""
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            return reader
        return reader if len(reader.pages) else None
    except Exception:          # pypdf raises many kinds of error for broken files
        return None


def open_original(raw):
    """(reader, the bytes it reads, save mode, notes, what the raw bytes say)."""
    meta = inspect_pdf_bytes(raw)
    if not meta["isPdf"]:
        raise SignProblem("This is not a PDF.")
    notes, data, mode = [], raw, "append"
    reader = _try_read(raw)
    if reader is None:
        fixed = repair_pdf(raw)
        reader = _try_read(fixed["bytes"]) if fixed else None
        if reader is None:
            raise SignProblem("This PDF could not be read, even after trying to repair it. "
                              "Ask the sender for a fresh copy.")
        data, mode = fixed["bytes"], "rewrite"
        notes.append("It was damaged (%s), so it was rebuilt from the %d parts that survived and saved as a new "
                     "file. Check every page looks complete."
                     % ("cut off before the end" if "truncated" in meta["problems"] else "its index was broken",
                        fixed["objects"]))
    if reader.is_encrypted:
        if not reader.decrypt(""):
            raise SignProblem("It needs a password to open. The browser app can sign it: type the password there "
                              "and it rebuilds the signed copy from pictures of the pages.")
        mode = "rewrite"
        notes.append("It is locked against changes (it has an owner password), so the signed copy was written "
                     "as a new file, without that lock.")
    if mode == "append" and (meta["xrefKind"] == "unknown" or meta["problems"] or meta["startxref"] is None):
        mode = "rewrite"
        notes.append("The original file's index is damaged, so the signed copy was written as a new, repaired "
                     "file instead of being added to the end.")
    for sig in meta["signatures"]:
        who = " from " + sig["name"] if sig["name"] else ""
        day = " (%s)" % sig["date"][:10] if sig["date"] else ""
        notes.append("It already carries a certificate-based digital signature%s%s. PDF readers will show it as "
                     "changed after signing; that is expected when you add your own signature." % (who, day))
    return reader, data, mode, notes, meta


# ---------------------------------------------------------------------------
# Planning: places, role and marks
# ---------------------------------------------------------------------------

def people_for(kit, also, roles):
    """Turn {"Witness": "Sam Patel"} into {"Witness": person id}, checking both exist."""
    out = {}
    for r, name in (also or {}).items():
        match_role = [x["role"] for x in roles if x["role"].lower() == r.strip().lower()]
        if not match_role:
            raise SignProblem("Nothing here is marked for the %s, so %s has nothing to sign. The roles in this "
                              "document are: %s." % (r.strip(), name, ", ".join(x["role"] for x in roles) or "none"))
        person = [o for o in kit.get("others") or [] if o["name"].lower() == name.strip().lower()]
        if not person:
            raise SignProblem("%s is not in your kit. People in it: %s. Add them in the browser app (step 2) and "
                              "save the kit again." % (name.strip(), ", ".join(o["name"] for o in kit.get("others") or []) or "only you"))
        out[match_role[0]] = person[0]["id"]
    return out


def drawn_in(s, boxes, W, H):
    """Has something been drawn where this place's writing goes: a pasted signature or
    initials, or pen strokes? Rectangles (table cells, shading) and long rules are not writing."""
    z = writing_zone(s)
    bottom = z["y"] + z["h"] - 3          # leave out the blank line itself
    if bottom <= z["y"]:
        return False
    covered = 0.0
    for b in boxes:
        if b.get("kind") == "rect" or b["w"] > W * 0.8 or b["h"] > H * 0.5:
            continue
        if (b["h"] < 1.5 and b["w"] > 12) or (b["w"] < 1.5 and b["h"] > 12):
            continue
        x1, y1 = max(b["x"], z["x"]), max(b["y"], z["y"])
        x2, y2 = min(b["x"] + max(b["w"], 1), z["x"] + z["w"]), min(b["y"] + max(b["h"], 1), bottom)
        if x2 > x1 and y2 > y1:
            covered += (x2 - x1) * (y2 - y1)
    return covered >= 0.06 * z["w"] * (bottom - z["y"])


def mark_drawn(spots, pages):
    """Places with something already drawn in them are left alone, as the app does from the page's pixels."""
    for s in spots:
        if s.get("prefilled") or s["kind"] == "tick" or s.get("field"):
            continue
        pg = pages[s["page"]]
        if drawn_in(s, pg.get("drawn") or [], pg["W"], pg["H"]):
            s["prefilled"] = "ink"


def plan_marks(pages, kit, role=None, initial_every_page=False, file_name=None, also=None):
    """{spots, roles, role, reason, marks, progress, template} for pages read by extract.read_page.
    A form saved in the kit that matches the document places the marks instead. Places that
    already have writing in them (typed or drawn) are left alone."""
    spots = [s for i, pg in enumerate(pages) for s in find_spots(pg, i)]
    mark_drawn(spots, pages)
    roles = roles_in(spots)
    texts = [[line["text"] for line in text_lines(pg["items"])] for pg in pages]
    if role:
        wanted = role.strip().lower()
        match = [r["role"] for r in roles if r["role"].lower() == wanted]
        if roles and not match:
            raise SignProblem("Nothing here is marked for the %s. The roles in this document are: %s."
                              % (role.strip(), ", ".join(r["role"] for r in roles)))
        chosen, reason = (match[0] if match else role.strip()), "as you asked"
    else:
        chosen = guess_role(texts, kit.get("name"), roles)
        name = (kit.get("name") or "").strip().lower()
        named = name and chosen and any(name in t.lower() and chosen.lower() in t.lower() for p in texts for t in p)
        tied = [r["role"] for r in roles[1:] if r["count"] == roles[0]["count"]] if roles else []
        reason = ("your name is next to it" if named else
                  "a guess; use --role %s to sign as the %s instead" % (tied[0], tied[0]) if tied else
                  "it has the most places" if chosen and chosen == roles[0]["role"] else
                  "the other role is a witness, who signs for someone else" if chosen else "")
    assignments = people_for(kit, also, roles)
    marks = marks_for_people(spots, chosen, kit, assignments)
    hit = best_template(form_fingerprint(pages, file_name), kit.get("templates"))
    if hit and role and hit["template"]["role"] and hit["template"]["role"].lower() != chosen.lower():
        hit = None             # the saved form was for another role than the one asked for
    if hit:
        marks = apply_template(hit["template"], pages)
        if hit["template"]["role"] and any(r["role"] == hit["template"]["role"] for r in roles):
            chosen = hit["template"]["role"]
        reason = "from your saved form \u201c%s\u201d (%s)" % (hit["template"]["label"], hit["why"])
    if initial_every_page:
        marks += initials_every_page(pages, marks, "bottom-right")
    signing_as = [chosen] + [r for r in assignments if r != chosen]
    return {"spots": spots, "roles": roles, "role": chosen, "reason": reason, "marks": marks,
            "progress": progress(spots, marks, signing_as), "template": hit and hit["template"]["label"],
            "also": {r: person_of(kit, w)["name"] for r, w in assignments.items()}}


# ---------------------------------------------------------------------------
# Drawing onto the pages
# ---------------------------------------------------------------------------

def _colour(arr):
    """A /MK colour array as 0..1 RGB, or None."""
    vals = [float(v) for v in (resolve(arr) or [])]
    if len(vals) == 1:
        return (vals[0],) * 3
    if len(vals) == 3:
        return tuple(vals)
    if len(vals) == 4:
        c, m, y, k = vals
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


def _field_for(page, spot):
    """The text (or other non-signature) field a spot sits in, if any."""
    if not spot or spot.get("source") != "field":
        return None
    for f in page["fields"]:
        if f["name"] == spot.get("field") and f["type"] != "Sig":
            return f
    return None


def build_overlay(writer, pages, plan, kit, when, record=None):
    """Draw every mark into an overlay document. Returns (overlay, page order, field jobs, notes)."""
    doc, notes, drawings, field_jobs = OverlayDocument(), {}, {}, []
    spot_by_id = {s["id"]: s for s in plan["spots"]}
    for m in plan["marks"]:
        pg, wpage = pages[m["page"]], writer.pages[m["page"]]
        f = _field_for(pg, spot_by_id.get(m.get("spot")))
        if f:
            widget = resolve(resolve(wpage["/Annots"])[f["annot"]])
            rect = [float(v) for v in widget["/Rect"]]
            ap = doc.new_appearance(pg["g"], rect)
            bg = _colour((resolve(widget.get("/MK")) or {}).get("/BG"))
            if bg:
                ap.fill(f["box"], bg)
            for note in draw_mark(ap, m, kit, when):
                notes.setdefault(note, []).append(m["page"] + 1)
            field_jobs.append((widget, m))
            continue
        if m["page"] not in drawings:
            res = resolve(inherited(wpage, "/Resources")) or {}
            taken = set()
            for cat in ("/Font", "/XObject"):
                taken.update(str(k) for k in (resolve(res.get(cat)) or {}))
            drawings[m["page"]] = doc.new_page(pg["g"], inherited(wpage, "/MediaBox") or [0, 0, 612, 792], taken)
        for note in draw_mark(drawings[m["page"]], m, kit, when):
            notes.setdefault(note, []).append(m["page"] + 1)
    if record is not None:
        draw_record_page(doc, record_page_lines(record))
    gathered = ["%s (%s%s)." % (note, "page " if len(set(p)) == 1 else "pages ", range_text(sorted(set(p))))
                for note, p in notes.items()]
    return doc, list(drawings), field_jobs, gathered


def attach_overlay(writer, overlay_bytes, page_order, field_jobs, kit, when, record_page):
    """Lay the overlay pages over the real ones, keeping every original content
    stream as it is: /Contents becomes [q, ...original..., Q, overlay]."""
    ov = PdfReader(io.BytesIO(overlay_bytes))
    root = ov.trailer["/Root"]
    q_ref, end_ref = (resolve(x).clone(writer).indirect_reference for x in root["/DottedLineWrap"])
    for k, index in enumerate(page_order):
        ovp, wpage = ov.pages[k], writer.pages[index]
        content_ref = resolve(ovp["/Contents"]).clone(writer).indirect_reference
        res = DictionaryObject(resolve(inherited(wpage, "/Resources")) or {})
        for cat, entries in resolve(ovp["/Resources"]).items():
            merged = DictionaryObject(resolve(res.get(cat)) or {})
            for name, ref in resolve(entries).items():
                merged[NameObject(name)] = resolve(ref).clone(writer).indirect_reference
            res[NameObject(cat)] = merged
        wpage[NameObject("/Resources")] = res
        contents = wpage.get("/Contents")
        if contents is None:
            refs = []
        elif isinstance(resolve(contents), ArrayObject):
            refs = list(resolve(contents))
        else:
            refs = [contents]
        wpage[NameObject("/Contents")] = ArrayObject([q_ref] + refs + [end_ref, content_ref])
    for (widget, mark), form in zip(field_jobs, root["/DottedLineFields"]):
        widget[NameObject("/AP")] = DictionaryObject({NameObject("/N"): resolve(form).clone(writer).indirect_reference})
        if mark["kind"] in TEXT_KINDS:
            terminal_field(widget)[NameObject("/V")] = TextStringObject(mark_text(mark, kit, when))
    if record_page:
        writer.add_page(ov.pages[len(page_order)])


def pdf_date(when):
    d = when.astimezone()
    off = round(d.utcoffset().total_seconds() / 60)
    return "D:%s%s%02d'%02d'" % (d.strftime("%Y%m%d%H%M%S"), "+" if off >= 0 else "-", abs(off) // 60, abs(off) % 60)


def info_dict(writer):
    """The document information dictionary, created if missing. (pypdf's
    add_metadata only stores text, and the record must be a hex string.)"""
    writer.add_metadata({})
    return writer._info


def embed_record(writer, record, when):
    info = info_dict(writer)
    info[NameObject("/ModDate")] = TextStringObject(pdf_date(when))
    info[NameObject("/DottedLineRecord")] = ByteStringObject(record_hex_bytes(record))


# ---------------------------------------------------------------------------
# Writing the incremental update
# ---------------------------------------------------------------------------

def trailer_size(original):
    found = re.findall(rb"/Size\s+(\d+)", original[-4096:])
    return int(found[-1]) if found else 0


def _runs(entries):
    runs = []
    for e in sorted(entries):
        if runs and e[0] == runs[-1][0] + len(runs[-1][1]):
            runs[-1][1].append(e)
        else:
            runs.append((e[0], [e]))
    return runs


def _id_hex(value):
    raw = getattr(value, "original_bytes", None)
    return (bytes(raw) if raw is not None else bytes(value)).hex()


def write_increment(original, writer, reader, meta):
    """The original bytes followed by every new or changed object and a new
    cross-reference section pointing back to the old one (/Prev)."""
    gens = {num: gen for gen, table in reader.xref.items() for num in table}
    parts, offset = [original], len(original)
    if not original.endswith(b"\n"):
        parts.append(b"\n")
        offset += 1
    entries = []
    for ref in sorted(writer.list_objects_in_increment(), key=lambda r: r.idnum):
        buf = io.BytesIO()
        ref.get_object().write_to_stream(buf)
        gen = gens.get(ref.idnum, 0)
        head = b"%d %d obj\n" % (ref.idnum, gen)
        entries.append((ref.idnum, gen, offset))
        parts += [head, buf.getvalue(), b"\nendobj\n"]
        offset += len(head) + len(buf.getvalue()) + 8
    size = max(max(e[0] for e in entries) + 1, trailer_size(original))
    root = writer.root_object.indirect_reference
    info = info_dict(writer).indirect_reference
    old_id = reader.trailer.get("/ID")
    new_id = sha256_hex(b"%d %f" % (len(original), time.time()))[:32]
    ids = "[<%s> <%s>]" % (_id_hex(old_id[0]) if old_id else new_id, new_id)
    refs = "/Root %d %d R /Info %d %d R /ID %s /Prev %d" % (
        root.idnum, gens.get(root.idnum, 0), info.idnum, gens.get(info.idnum, 0), ids, meta["startxref"])
    xref_at = offset
    if meta["xrefKind"] == "stream":
        entries.append((size, 0, xref_at))
        runs = _runs(entries)
        rows = b"".join(b"\x01" + e[2].to_bytes(4, "big") + e[1].to_bytes(2, "big") for _, items in runs for e in items)
        index = " ".join("%d %d" % (start, len(items)) for start, items in runs)
        parts += [b"%d 0 obj\n<< /Type /XRef /Size %d /W [1 4 2] /Index [%s] %s /Length %d >>\nstream\n"
                  % (size, size + 1, index.encode(), refs.encode(), len(rows)), rows,
                  b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % xref_at]
    else:
        lines = ["xref"]
        for start, items in _runs(entries):
            lines.append("%d %d" % (start, len(items)))
            lines += ["%s %s n\r" % (pad(e[2], 10), pad(e[1], 5)) for e in items]
        parts.append(("\n".join(lines) + "\ntrailer\n<< /Size %d %s >>\nstartxref\n%d\n%%%%EOF\n"
                      % (size, refs, xref_at)).encode("latin-1"))
    return b"".join(parts)


# ---------------------------------------------------------------------------
# One file, and many
# ---------------------------------------------------------------------------

def sign_bytes(raw, name, kit, options):
    """Sign one PDF held in memory. Returns (signed bytes or None for a dry run, Outcome)."""
    out = Outcome(file=name, original_sha256=sha256_hex(raw))
    reader, data, mode, notes, meta = open_original(raw)
    out.notes += notes
    previous = read_record(raw)
    if previous:
        names = signers_of(previous)
        mine = (kit.get("name") or "").strip().lower()
        if mine and mine in [n.strip().lower() for n in names] and not options.force:
            raise AlreadySigned("%s already signed it with Dotted line%s. Use --force to sign it again."
                                % (kit.get("name").strip(), " on " + previous["signedAt"][:10] if previous.get("signedAt") else ""))
        out.notes.append("It was already signed with Dotted line by %s; that record is kept inside the new one."
                         % (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0] if names else "someone unnamed"))
    writer = PdfWriter(io.BytesIO(data), incremental=True) if mode == "append" else PdfWriter(clone_from=reader)
    signed_names = signed_field_names(data)
    pages = [read_page(p, signed_names) for p in writer.pages]
    out.pages = len(pages)
    scans = [i + 1 for i, pg in enumerate(pages) if not pg["hasText"]]
    from_form = best_template(form_fingerprint(pages, name), kit.get("templates"))
    if scans and len(scans) == len(pages) and not from_form:
        out.notes.append(SCAN_NOTE)
    elif scans and not from_form:
        out.notes.append("%s %s no text layer (scanned), so the companion could not look for places there. "
                         "The browser app finds the drawn lines on scanned pages."
                         % (("Pages " if len(scans) > 1 else "Page ") + range_text(scans),
                            "have" if len(scans) > 1 else "has"))
    plan = plan_marks(pages, kit, options.role, options.initial_every_page, name, options.also)
    prog = plan["progress"]
    out.role, out.role_reason = plan["role"], plan["reason"]
    out.also = plan["also"]
    out.places_found, out.places_filled, out.places_left = prog["needed"], prog["done"], prog["left"]
    before = len([s for s in plan["spots"] if s.get("prefilled")])
    if before:
        out.notes.append("%d place%s already had writing in %s, so %s left alone."
                         % (before, "" if before == 1 else "s", "it" if before == 1 else "them", "it was" if before == 1 else "they were"))
    out.marks, out.save_mode = plan["marks"], mode
    if plan["template"]:
        out.notes.append("Marks placed from your saved form \u201c%s\u201d." % plan["template"])
    if not plan["marks"]:
        if scans and len(scans) == len(pages):
            raise SignProblem(SCAN_NOTE)
        if before and not prog["needed"]:
            raise AlreadySigned("every place%s is already filled in, so there is nothing to sign."
                                % (" for the " + plan["role"] if plan["role"] else ""))
        raise SignProblem("No places to sign were found%s. Open it in the browser app to place your marks by hand."
                          % (" for the " + plan["role"] if plan["role"] else ""))
    when = options.when or datetime.now()
    record = build_record({"name": name, "sha256": out.original_sha256, "pageCount": len(pages), "size": len(raw)},
                          plan["marks"], kit, when, mode, previous)
    out.record = plain(record)
    if options.dry_run:
        out.status = "would sign"
        return None, out
    doc, order, field_jobs, draw_notes = build_overlay(writer, pages, plan, kit, when,
                                                       record if options.record_page else None)
    out.notes += draw_notes
    attach_overlay(writer, doc.to_bytes(), order, field_jobs, kit, when, options.record_page)
    embed_record(writer, record, when)
    if mode == "append":
        signed = write_increment(data, writer, reader, meta)
    else:
        buf = io.BytesIO()
        writer.write(buf)
        signed = buf.getvalue()
    check = _try_read(signed)
    expected = len(pages) + (1 if options.record_page else 0)
    if check is None or len(check.pages) != expected:
        raise SignProblem("The signed copy could not be read back correctly, so it was not saved.")
    out.signed_sha256 = sha256_hex(signed)
    return signed, out


def pdf_paths(paths, recursive=False):
    """The PDFs named, or found in the folders named. Raises SignProblem for a missing path."""
    found = []
    for p in paths:
        if os.path.isdir(p):
            if recursive:
                for folder, dirs, files in os.walk(p):
                    dirs.sort()
                    found += [os.path.join(folder, f) for f in sorted(files) if f.lower().endswith(".pdf")]
            else:
                found += [os.path.join(p, f) for f in sorted(os.listdir(p))
                          if f.lower().endswith(".pdf") and os.path.isfile(os.path.join(p, f))]
        elif os.path.isfile(p):
            found.append(p)
        else:
            raise SignProblem("%s does not exist." % p)
    return found


def append_log(folder, outcomes):
    """Add rows to signing-log.csv in folder (writing the header for a new log)."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "signing-log.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        if new:
            w.writeheader()
        for o in outcomes:
            w.writerow(o.log_row())
    return path


def sign_paths(paths, kit, options, recursive=False, report=None):
    """Sign every PDF named (or inside the folders named). report(outcome) is
    called for each file as it is done. Returns (outcomes, log paths)."""
    outcomes, by_folder = [], {}
    for path in pdf_paths(paths, recursive):
        base = os.path.basename(path)
        if base.lower().endswith("-signed.pdf"):
            if report:
                report(Outcome(file=path, status="already signed", notes=["its name ends in -signed.pdf, so it is already a signed copy."]))
            continue
        folder = options.out_dir or os.path.join(os.path.dirname(os.path.abspath(path)), "signed")
        target = os.path.join(folder, output_name(base))
        try:
            if os.path.exists(target) and not options.force and not options.dry_run:
                raise SignProblem("%s already exists. Use --force to replace it." % target)
            with open(path, "rb") as f:
                raw = f.read()
            signed, out = sign_bytes(raw, base, kit, options)
            out.file = path
            if signed is not None:
                os.makedirs(folder, exist_ok=True)
                with open(target, "wb") as f:
                    f.write(signed)
                out.signed_file = target
        except AlreadySigned as e:
            out = Outcome(file=path, status="already signed", notes=[str(e)])
        except SignProblem as e:
            out = Outcome(file=path, status="skipped", notes=[str(e)])
        except OSError as e:
            out = Outcome(file=path, status="failed", notes=["It could not be read or saved (%s)." % e.strerror])
        outcomes.append(out)
        by_folder.setdefault(folder, []).append(out)
        if report:
            report(out)
    logs = []
    for folder, outs in by_folder.items() if not options.dry_run else ():
        try:
            logs.append(append_log(folder, outs))
        except OSError as e:
            raise SignProblem("The signing log could not be written in %s (%s)." % (folder, e.strerror))
    return outcomes, logs
