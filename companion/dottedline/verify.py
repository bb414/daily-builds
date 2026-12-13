"""Checking a signed copy: its record, its original, and what the update did.

A copy signed by appending keeps the original bytes at its front, so the
original can be proved untouched (its SHA-256 is in the record) and the
update after it can be taken apart: which objects it replaced or added,
whether every page still draws all of its original content streams, in
order, with only new streams after them, and whether everything the new
streams draw sits inside the places the record lists. The wording of each
page is compared too, so a changed word cannot hide in a new stream.
"""
import io
import os

from pypdf import PdfReader

from .common import plain
from .extract import field_name, page_geometry, painted_boxes, read_page, resolve
from .rawpdf import repair_pdf, sha256_hex
from .record import describe_marks, read_record, record_chain, signed_on_text
from .textdiff import difflib_ops, group_changes, in_spots, words_of

WRAPPERS = (b"q", b"Q")


def _reader(data, repair=False):
    """A PdfReader for the bytes (rebuilding a damaged file if repair is set), or None."""
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if (not reader.is_encrypted or reader.decrypt("")) and len(reader.pages):
            return reader
    except Exception:          # pypdf raises many kinds of error for broken files
        pass
    fixed = repair_pdf(data) if repair else None
    return _reader(fixed["bytes"]) if fixed else None


def _content_refs(page):
    """Object numbers of a page's content streams, in order."""
    contents = page.get("/Contents")
    if contents is None:
        return []
    items = list(resolve(contents)) if isinstance(resolve(contents), list) else [contents]
    return [getattr(c, "idnum", None) for c in items]


def _object_names(reader):
    """What the original's main objects are, for a readable list of replacements."""
    names = {}
    root, info = reader.trailer.get("/Root"), reader.trailer.get("/Info")
    if hasattr(root, "idnum"):
        names[root.idnum] = "the document catalogue"
    if hasattr(info, "idnum"):
        names[info.idnum] = "the document information (where the record is kept)"
    node = resolve(root).get("/Pages") if root is not None else None
    while hasattr(node, "idnum") and node.idnum not in names:
        names[node.idnum] = "the list of pages"
        node = resolve(node).get("/Parent")
    for i, page in enumerate(reader.pages):
        if page.indirect_reference is not None:
            names[page.indirect_reference.idnum] = "page %d" % (i + 1)
        parent = page.get("/Parent")
        if hasattr(parent, "idnum"):
            names.setdefault(parent.idnum, "the list of pages")
        for num in _content_refs(page):
            if num is not None:
                names[num] = "page %d's content" % (i + 1)
        res = page.get("/Resources")
        if hasattr(res, "idnum"):
            names.setdefault(res.idnum, "page %d's resources" % (i + 1))
        for ref in resolve(page.get("/Annots")) or []:
            if hasattr(ref, "idnum"):
                names[ref.idnum] = "form field %s" % (field_name(ref) or "(no name)")
    return names


def _added_kind(obj):
    obj = resolve(obj)
    if not hasattr(obj, "get"):
        return "other object"
    if obj.get("/Type") == "/Font":
        return "font"
    if obj.get("/Subtype") == "/Image":
        return "picture"
    if obj.get("/Subtype") == "/Form":
        return "field appearance"
    if obj.get("/Type") == "/Page":
        return "page"
    if hasattr(obj, "get_data"):
        return "content stream"
    return "other object"


def _updated(reader, original_size):
    """Object numbers whose newest definition is after the original's end."""
    nums = set()
    for table in reader.xref.values():
        nums.update(num for num, offset in table.items() if offset >= original_size)
    nums.update(num for num, (stm, _) in reader.xref_objStm.items() if stm in nums)
    return nums


def _all_objects(reader):
    nums = set(reader.xref_objStm)
    for table in reader.xref.values():
        nums.update(table)
    return nums


def _counted(kinds):
    out = {}
    for k in kinds:
        out[k] = out.get(k, 0) + 1
    return ", ".join("%d %s%s" % (n, k, "" if n == 1 else "s") for k, n in sorted(out.items()))


class Report:
    """Checks with a verdict each: True (fine), False (wrong) or None (for information)."""

    def __init__(self, path):
        self.data = {"file": path, "record": None, "checks": [], "update": None, "pages": [], "wording": []}

    def check(self, ok, text, section="checks"):
        self.data[section].append({"ok": ok, "text": text})

    @property
    def ok(self):
        sections = ("checks", "pages", "wording")
        return self.data["record"] is not None and all(c["ok"] is not False for s in sections for c in self.data[s])


def verify(signed_path, original_path=None):
    """Check a signed copy. Returns a Report (report.ok, report.data)."""
    with open(signed_path, "rb") as f:
        raw = f.read()
    rep = Report(signed_path)
    record = read_record(raw)
    rep.data["record"] = plain(record)
    if record is None:
        rep.check(False, "There is no Dotted line signing record in this file.")
    doc = (record or {}).get("document") or {}
    chain = record_chain(record) if record is not None else []
    upto = 1                   # how many signings, newest first, the update being checked holds
    original = None
    if original_path:
        with open(original_path, "rb") as f:
            original = f.read()
        if record is not None:
            # Signed more than once: the original may be the file before an earlier signing.
            digest = sha256_hex(original)
            match = [i for i, r in enumerate(chain) if ((r.get("document") or {}).get("sha256")) == digest]
            if match:
                upto = match[0] + 1
                doc = chain[match[0]].get("document") or {}
            rep.check(bool(match),
                      ("The original you gave matches the fingerprint in the record." if upto == 1 else
                       "The original you gave matches the fingerprint of the first of %d signings in the record." % upto)
                      if match else
                      "The original you gave does not match the fingerprint in the record: it is a different file "
                      "or a different version.")
    elif record is not None and record.get("saveMode") == "append" and isinstance(doc.get("bytes"), int):
        original = raw[:doc["bytes"]]
        same = sha256_hex(original) == doc.get("sha256")
        rep.check(same, ("The first %s bytes of this file are the original, exactly as fingerprinted in the record."
                         % format(doc["bytes"], ",")) if same else
                  "The start of this file does not match the fingerprint in the record, so the original part "
                  "has been changed since signing.")
    elif record is not None:
        rep.check(None, "This copy was written as a new file, so the original is not inside it. Give the original "
                        "with --original to compare the wording.")
    appended = record is not None and record.get("saveMode") == "append"
    if original is not None and appended:
        inside = raw.startswith(original) and len(raw) > len(original)
        rep.check(inside, "The original is inside the signed copy byte for byte, with the signing added after it."
                  if inside else "The original is not a byte-for-byte prefix of the signed copy.")
    if original is None:
        return rep
    orig_reader, signed_reader = _reader(original, repair=True), _reader(raw)
    if orig_reader is None or signed_reader is None:
        rep.check(None, "The %s could not be read page by page, so only its bytes were checked."
                  % ("original" if orig_reader is None else "signed copy"))
        return rep
    orig_pages = [read_page(p) for p in orig_reader.pages]
    allowed = _allowed_boxes(chain[:upto], orig_pages)
    if appended and raw.startswith(original):
        _check_update(rep, orig_reader, signed_reader, len(original), allowed)
    _check_wording(rep, orig_pages, signed_reader, allowed)
    return rep


def _allowed_boxes(records, orig_pages):
    """Per page (from 0): the boxes where the signings may draw: the marks the
    records list, and the original's form fields (which the app flattens)."""
    allowed = {}
    for record in records:
        for m in record.get("marks") or []:
            x, y, w, h = m["box"]
            allowed.setdefault(m["page"] - 1, []).append({"x": x, "y": y, "w": w, "h": h})
    for i, page in enumerate(orig_pages):
        allowed.setdefault(i, []).extend(f["box"] for f in page["fields"])
    return allowed


def _check_update(rep, orig_reader, signed_reader, size, allowed):
    updated, before = _updated(signed_reader, size), _all_objects(orig_reader)
    names = _object_names(orig_reader)
    replaced, added = sorted(updated & before), sorted(updated - before)
    rep.data["update"] = {"replaced": [{"object": n, "what": names.get(n, "object %d" % n)} for n in replaced],
                          "added": [{"object": n, "what": _added_kind(signed_reader.get_object(n))} for n in added]}
    rep.check(None, "The update replaces %d object%s and adds %d (%s)."
              % (len(replaced), "" if len(replaced) == 1 else "s", len(added),
                 _counted(a["what"] for a in rep.data["update"]["added"]) or "nothing new"))
    n_orig, n_signed = len(orig_reader.pages), len(signed_reader.pages)
    for i in range(min(n_orig, n_signed)):
        rep.check(*_page_verdict(i, orig_reader.pages[i], signed_reader.pages[i], updated, before, signed_reader,
                                 allowed.get(i, [])), section="pages")
    if n_signed < n_orig:
        rep.check(False, "The signed copy has %d pages; the original has %d." % (n_signed, n_orig), "pages")
    for i in range(n_orig, n_signed):
        text = signed_reader.pages[i].extract_text() or ""
        is_record = text.lstrip().startswith("Signing record")
        rep.check(None if is_record else False, "Page %d: %s" % (
            i + 1, "the signing record page." if is_record else "a page that was not in the original."), "pages")


def _page_verdict(i, orig_page, signed_page, updated, before, signed_reader, allowed):
    label = "Page %d: " % (i + 1)
    o_refs, s_refs = _content_refs(orig_page), _content_refs(signed_page)
    redefined = [n for n in o_refs if n in updated]
    if redefined:
        return False, label + "its original content (object %s) was redefined in the update." % (
            ", ".join(map(str, redefined)))
    k, extras = 0, []
    for num in s_refs:
        if k < len(o_refs) and num == o_refs[k]:
            k += 1
        else:
            extras.append(num)
    if k < len(o_refs):
        return False, label + "its content no longer includes all of its original streams, in order."
    reused = [n for n in extras if n is None or n in before]
    if reused:
        return False, label + "the update reuses other parts of the original (object %s) in its content." % (
            ", ".join(str(n) for n in reused))
    additions = [n for n in extras if resolve(signed_reader.get_object(n)).get_data().strip() not in WRAPPERS]
    resources = signed_page.get("/Resources")
    g = page_geometry(signed_page)
    outside = [b for n in additions for b in painted_boxes(signed_reader.get_object(n), resources, g)
               if not in_spots(b, allowed)]
    if outside:
        return False, label + "original content kept, but the update draws outside the places the record lists."
    return True, label + "original content kept, %s." % (
        "no additions" if not additions else "1 addition" if len(additions) == 1 else "%d additions" % len(additions))


def _check_wording(rep, orig_pages, signed_reader, allowed):
    changed = False
    for i in range(min(len(orig_pages), len(signed_reader.pages))):
        a = words_of(orig_pages[i]["items"])
        b = words_of(read_page(signed_reader.pages[i])["items"])
        for c in group_changes(difflib_ops(a, b)):
            expected = c["type"] == "added" and in_spots(c["box"], allowed.get(i, []))
            changed = changed or not expected
            entry = {"page": i + 1, "type": c["type"], "before": c["before"], "after": c["after"],
                     "lead": c["lead"], "tail": c["tail"], "ok": expected}
            if c["type"] == "added":
                where = " in a signing place." if expected else ", outside the signing places."
                entry["text"] = "Page %d: added %s%s" % (i + 1, _quote(c["after"]), where)
            elif c["type"] == "removed":
                entry["text"] = "Page %d: removed %s." % (i + 1, _quote(c["before"]))
            else:
                entry["text"] = "Page %d: %s became %s." % (i + 1, _quote(c["before"]), _quote(c["after"]))
            rep.data["wording"].append(entry)
    if not changed:
        rep.check(True, "The wording of every page matches the original; only the signing places were filled.")


def _quote(text, most=14):
    """Words in quotation marks, shortened in the middle when there are many."""
    words = text.split()
    if len(words) <= most:
        return '"%s"' % text
    return '"%s ... %s" (%d words)' % (" ".join(words[:8]), " ".join(words[-4:]), len(words))


def summary_lines(rep):
    """The facts at the top of the report, as (label, value) pairs."""
    record = rep.data["record"]
    if record is None:
        return [("Signed copy", os.path.basename(rep.data["file"]))]
    doc = record.get("document") or {}
    marks = [{"kind": m["kind"], "page": m["page"] - 1} for m in record.get("marks") or []]
    return [
        ("Signed copy", os.path.basename(rep.data["file"])),
        ("Signed by", record.get("signer") or "(no name given)"),
        ("Signed on", signed_on_text(record.get("signedAt") or "")),
    ] + [("Signed before by", "%s, %s" % (r.get("signer") or "(no name given)", signed_on_text(r.get("signedAt") or "")))
         for r in record_chain(record)[1:]] + [
        ("Document", "%s, %s pages, %s bytes before signing" % (doc.get("name"), doc.get("pages"),
                                                                format(doc.get("bytes") or 0, ","))),
        ("Saved", {"append": "added to the end of the original", "rewrite": "rewritten as a new file",
                   "picture": "rebuilt from pictures of the pages"}.get(record.get("saveMode"), "unknown")),
        ("Marks", "; ".join(describe_marks(marks)) or "none"),
    ]
