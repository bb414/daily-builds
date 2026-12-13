"""The signing record: what was signed, by whom, when, and how it was saved.

The app keeps the record as JSON in the PDF's document information under
/DottedLineRecord, written as a hex string in UTF-16 with a byte order mark,
and can also add it as a page at the end. Both sides write and read it the
same way, so either can check a file the other signed.
"""
import json
import re
from datetime import datetime

from .common import js_round, plain, unique
from .marks import local_iso, person_of

SIMPLE_NOTE = ("Simple electronic signature placed with Dotted line. "
               "This is not a certificate-based digital signature.")
KIND_WORDS = {"signature": "Signature", "initials": "Initials", "date": "Date", "name": "Name", "text": "Text",
              "tick": "Tick"}
RECORD_HEX = re.compile(rb"/DottedLineRecord\s*<([0-9A-Fa-f\s]+)>")
SAVE_MODE_WORDS = {
    "append": "Added to the end of the original file, which is kept byte for byte.",
    "picture": "Rebuilt from pictures of each page, because the original could not be edited.",
    "rewrite": "Rewritten as a new file.",
}


def build_record(doc, marks, kit, when, save_mode, previous=None):
    """doc = {name, sha256, pageCount, size}; when is a datetime; previous is the record
    already in the file (someone signed it here before), kept inside this one."""
    others = []
    for m in marks:
        name = person_of(kit, m["who"]).get("name") if m.get("who") else None
        if name and name not in others:
            others.append(name)
    record = {
        "format": "dotted-line-record", "version": 1,
        "signer": kit.get("name") or None,
        "signedAt": local_iso(when),
        "document": {"name": doc["name"], "sha256": doc["sha256"], "pages": doc["pageCount"], "bytes": doc["size"]},
        "saveMode": save_mode,
        "marks": [_record_mark(m, kit) for m in marks],
        "note": SIMPLE_NOTE,
    }
    if others:
        record["alsoSignedBy"] = others
    if isinstance(previous, dict) and previous.get("format") == "dotted-line-record":
        record["previous"] = trim_chain(previous, 6)
    return record


def trim_chain(rec, depth):
    """A copy of a record with at most depth signings in its chain."""
    copy = json.loads(json.dumps(rec))
    r = copy
    for _ in range(1, depth):
        if not isinstance(r, dict):
            break
        r = r.get("previous")
    if isinstance(r, dict):
        r.pop("previous", None)
    return copy


def record_chain(rec):
    """Every signing in a record, newest first."""
    out, r = [], rec
    while isinstance(r, dict) and len(out) < 20:
        out.append(r)
        r = r.get("previous")
    return out


def signers_of(rec):
    """Everyone who has signed, oldest first, from a record and the ones before it."""
    names = []
    for r in reversed(record_chain(rec)):
        for n in [r.get("signer")] + list(r.get("alsoSignedBy") or []):
            if n and n not in names:
                names.append(n)
    return names


def _record_mark(m, kit):
    out = {"page": m["page"] + 1, "kind": m["kind"],
           "box": [js_round(m["x"], 1), js_round(m["y"], 1), js_round(m["w"], 1), js_round(m["h"], 1)]}
    if m.get("who"):
        out["by"] = person_of(kit, m["who"]).get("name")
    return out


def record_json(record):
    """The record as the app writes it (JSON.stringify: no spaces)."""
    return json.dumps(plain(record), separators=(",", ":"), ensure_ascii=False)


def record_hex_bytes(record):
    """The bytes of the hex string stored in the PDF: a BOM, then UTF-16BE."""
    return b"\xfe\xff" + record_json(record).encode("utf-16-be")


def read_record(data):
    """Read back the last record in a PDF's raw bytes, or None."""
    found = RECORD_HEX.findall(data)
    if not found:
        return None
    digits = re.sub(rb"\s+", b"", found[-1])
    raw = bytes.fromhex(digits[: len(digits) // 2 * 2].decode("ascii"))
    if raw[:2] == b"\xfe\xff":
        body = raw[2:]
        text = body[: len(body) // 2 * 2].decode("utf-16-be", "surrogatepass")
    else:
        text = raw.decode("latin-1")
    try:
        return json.loads(text)
    except ValueError:
        return None


def range_text(nums):
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j > i + 1:
            out.append("%s to %s" % (nums[i], nums[j]))
        elif j == i + 1:
            out.append("%s, %s" % (nums[i], nums[j]))
        else:
            out.append(str(nums[i]))
        i = j + 1
    return ", ".join(out)


def describe_marks(marks):
    """["Initials on pages 1 to 7", "Signature on page 7", ...] (pages counted from 0 in marks)."""
    by_kind = {}
    for m in marks:
        by_kind.setdefault(m["kind"], []).append(m["page"] + 1)
    out = []
    for kind, pages in by_kind.items():
        pages = sorted(unique(pages))
        out.append("%s on %s%s" % (KIND_WORDS.get(kind, "undefined"), "page " if len(pages) == 1 else "pages ",
                                   range_text(pages)))
    return out


def signed_on_text(signed_at):
    """"2026-12-13T10:04:00+00:00" -> "2026-12-13 at 10:04:00 (UTC+00:00)"."""
    try:
        datetime.fromisoformat(signed_at)
    except (TypeError, ValueError):
        return signed_at
    return re.sub(r"([+-]\d\d:\d\d)\Z", r" (UTC\1)", signed_at.replace("T", " at "), count=1)


def record_page_lines(record):
    """Lines for the record page at the end of a signed copy."""
    doc = record["document"]
    lines = [
        {"text": "Signing record", "size": 18, "bold": True},
        {"text": record["note"], "size": 9.5},
        {"gap": 10},
        {"text": "Document", "size": 10, "bold": True}, {"text": doc["name"], "size": 10},
        {"text": "%s pages, %s bytes before signing" % (doc["pages"], doc["bytes"]), "size": 10},
        {"gap": 6},
        {"text": "Fingerprint of the document before signing (SHA-256)", "size": 10, "bold": True},
        {"text": doc["sha256"][:32], "size": 10, "mono": True},
        {"text": doc["sha256"][32:], "size": 10, "mono": True},
        {"gap": 6},
        {"text": "Signed by", "size": 10, "bold": True},
        {"text": ", ".join([record.get("signer") or "(no name given)"] + list(record.get("alsoSignedBy") or [])),
         "size": 10, "name": True},
        {"text": "Signed on", "size": 10, "bold": True},
        {"text": signed_on_text(record["signedAt"]), "size": 10},
        {"gap": 6},
        {"text": "What was added", "size": 10, "bold": True},
    ]
    for t in describe_marks([{"kind": m["kind"], "page": m["page"] - 1} for m in record["marks"]]):
        lines.append({"text": t, "size": 10})
    lines += [{"gap": 6}, {"text": "How it was saved", "size": 10, "bold": True},
              {"text": SAVE_MODE_WORDS.get(record.get("saveMode"), SAVE_MODE_WORDS["rewrite"]), "size": 10}]
    return lines
