"""Reading a PDF's raw bytes before any library touches it.

Ports of inspectPdfBytes, signedFieldNames and repairPdf from src/model.js:
they look for encryption, existing digital signatures, damage and the kind
of cross-reference index a file ends with, and can rebuild a file whose
end has been cut off. They work on the bytes as Latin-1 text, as the app
does, so they agree with it byte for byte.
"""
import hashlib
import re

from .common import WS, js_trim, pad

_DOT = r"[^\n\r\u2028\u2029]"   # what . matches in a JavaScript regular expression


def latin1(data):
    return data.decode("latin-1")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def pdf_date_to_iso(s):
    m = re.search(r"D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?", s or "", re.A)
    if not m:
        return None
    out = "%s-%s-%s" % (m.group(1), m.group(2) or "01", m.group(3) or "01")
    if m.group(4):
        out += "T%s:%s" % (m.group(4), m.group(5) or "00")
    return out


def unescape_pdf_string(s):
    names = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}

    def one(m):
        e = m.group(1)
        if re.fullmatch(r"[0-7]+", e):
            return chr(int(e, 8))
        return names.get(e, e)
    return re.sub(r"\\([nrtbf()\\]|[0-7]{1,3})", one, s)


def inspect_pdf_bytes(data):
    """What the raw bytes say: version, damage, encryption, signatures, index kind."""
    info = {"isPdf": False, "version": None, "hasEOF": False, "encrypted": False, "signatures": [],
            "startxref": None, "xrefKind": "unknown", "revisions": 0, "size": len(data), "problems": []}
    s = latin1(data)
    hp = s.find("%PDF-")
    if hp < 0:
        info["problems"].append("not-pdf")
        return info
    info["isPdf"] = True
    v = re.search(r"%PDF-(\d\.\d)", s[hp:hp + 12], re.A)
    info["version"] = v.group(1) if v else None
    if hp > 0:
        info["problems"].append("junk-before-header")
    tail = s[-2048:]
    info["hasEOF"] = "%%EOF" in tail
    info["revisions"] = s.count("%%EOF")
    sx = re.search(r"startxref" + WS + r"+(\d+)" + WS + r"+%%EOF" + WS + r"*\Z", s[-512:], re.A)
    if sx:
        info["startxref"] = int(sx.group(1))
        at = info["startxref"]
        if re.match(WS + r"*xref", s[at:at + 40]):
            info["xrefKind"] = "table"
        elif re.match(WS + r"*\d+" + WS + r"+\d+" + WS + r"+obj[\s\S]*/XRef", s[at:at + 600], re.A):
            info["xrefKind"] = "stream"
        else:
            info["problems"].append("bad-startxref")
    else:
        info["problems"].append("bad-startxref" if info["hasEOF"] else "truncated")
    if re.search(r"/Encrypt" + WS + r"*(\d+" + WS + r"+\d+" + WS + r"+R|<<)", s, re.A):
        info["encrypted"] = True
    for m in re.finditer(r"/ByteRange" + WS + r"*\[([\d" + WS[1:-1] + r"]+)\]", s, re.A):
        around = s[max(0, m.start() - 3000):min(len(s), m.start() + 4000)]
        start, end = s.rfind("obj", 0, m.start() + 3), s.find("endobj", m.start())
        body = s[start:end] if start >= 0 and end > 0 else around
        body = re.sub(r"/Contents" + WS + r"*<[0-9a-fA-F" + WS[1:-1] + r"]*>", "/Contents <>", body, count=1)
        name = re.search(r"/Name" + WS + r"*\(((?:\\" + _DOT + r"|[^\\)])*)\)", body)
        when = re.search(r"/M" + WS + r"*\((D:[^)]*)\)", body)
        reason = re.search(r"/Reason" + WS + r"*\(((?:\\" + _DOT + r"|[^\\)])*)\)", body)
        sub = re.search(r"/SubFilter" + WS + r"*/([\w.]+)", body, re.A)
        rng = [int(n) for n in re.split(WS + "+", js_trim(m.group(1))) if n]
        info["signatures"].append({
            "name": unescape_pdf_string(name.group(1)) if name else None,
            "date": pdf_date_to_iso(when.group(1)) if when else None,
            "reason": unescape_pdf_string(reason.group(1)) if reason else None,
            "subFilter": sub.group(1) if sub else None,
            "coversWholeFile": len(rng) == 4 and rng[2] + rng[3] == len(data),
            "certifies": re.search(r"/Reference" + WS + r"*\[[\s\S]*?/DocMDP", body) is not None,
        })
    return info


def signed_field_names(data):
    """Names of form signature fields that already hold a signature value (/V)."""
    names = []
    for m in re.finditer(r"\bobj\b([\s\S]*?)\bendobj\b", latin1(data), re.A):
        body = m.group(1)
        if not re.search(r"/FT" + WS + r"*/Sig\b", body, re.A):
            continue
        if not re.search(r"/V" + WS + r"+\d+" + WS + r"+\d+" + WS + r"+R|/V" + WS + r"*<<", body, re.A):
            continue
        t = re.search(r"/T" + WS + r"*\(((?:\\" + _DOT + r"|[^\\)])*)\)", body)
        if t:
            names.append(unescape_pdf_string(t.group(1)))
    return names


def repair_pdf(data):
    """Rebuild a PDF whose end is missing or whose index is broken: gather every
    complete object, find the catalogue and write a fresh index and trailer.
    Returns {bytes, objects, dropped}, or None when nothing can be saved."""
    s = latin1(data)
    heads = [{"num": int(m.group(1)), "gen": int(m.group(2)), "at": m.start(), "body": m.end()}
             for m in re.finditer(r"(\d+)" + WS + r"+(\d+)" + WS + r"+obj\b", s, re.A)]
    if not heads:
        return None
    objs, dropped = {}, 0
    for i, h in enumerate(heads):
        limit = heads[i + 1]["at"] if i + 1 < len(heads) else len(s)
        end = s.find("endobj", h["body"])
        if end < 0 or end > limit:
            dropped += 1
            continue
        objs[h["num"]] = {"gen": h["gen"], "text": s[h["body"]:end]}
    nums = sorted(objs)
    root = info = None
    for n in nums:
        text = objs[n]["text"]
        if re.search(r"/Type" + WS + r"*/Catalog\b", text, re.A):
            root = n
        elif re.search(r"/Producer|/CreationDate|/Title", text) and not re.search(r"/Type" + WS + r"*/", text):
            info = n
    if root is None:
        pages = [n for n in nums if re.search(r"/Type" + WS + r"*/Pages\b", objs[n]["text"], re.A)
                 and not re.search(r"/Parent" + WS + r"+\d", objs[n]["text"], re.A)]
        if not pages:
            return None
        root = nums[-1] + 1 if nums else 1
        objs[root] = {"gen": 0, "text": "\n<< /Type /Catalog /Pages %d 0 R >>\n" % pages[0]}
        nums.append(root)
    out = ["%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"]
    length, offsets = len(out[0]), {}
    for n in nums:
        offsets[n] = length
        piece = "%d %d obj%sendobj\n" % (n, objs[n]["gen"], objs[n]["text"])
        out.append(piece)
        length += len(piece)
    size = nums[-1] + 1
    lines = ["xref", "0 %d" % size, "0000000000 65535 f\r"]
    for n in range(1, size):
        lines.append("%s %s n\r" % (pad(offsets[n], 10), pad(objs[n]["gen"], 5)) if n in offsets
                     else "0000000000 65535 f\r")
    out.append("\n".join(lines) + "\ntrailer\n<< /Size %d /Root %d 0 R%s >>\nstartxref\n%d\n%%%%EOF\n"
               % (size, root, " /Info %d 0 R" % info if info is not None else "", length))
    return {"bytes": "".join(out).encode("latin-1"), "objects": len(nums), "dropped": dropped}
