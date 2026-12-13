"""A register of signed documents: every PDF in a folder and its signing record.

For a society secretary or anyone keeping signed agreements together: one
CSV row per PDF found (in the folder and the folders inside it), with who
signed, when, which document and its fingerprints, so a missing or odd
signature is easy to spot.
"""
import csv
import os

from .rawpdf import sha256_hex
from .record import read_record

COLUMNS = ["file", "signer", "signed_at", "document", "original_sha256", "pages", "marks", "save_mode",
           "signed_sha256"]


def scan(folder):
    """One row per PDF under folder (sorted); files without a record say "no record"."""
    rows = []
    for here, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            if not name.lower().endswith(".pdf"):
                continue
            path = os.path.join(here, name)
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            record = read_record(data)
            row = dict.fromkeys(COLUMNS, "")
            row.update({"file": os.path.relpath(path, folder), "signed_sha256": sha256_hex(data),
                        "signer": "no record", "record": record})
            if record:
                doc = record.get("document") or {}
                row.update({"signer": record.get("signer") or "(no name given)",
                            "signed_at": record.get("signedAt") or "", "document": doc.get("name") or "",
                            "original_sha256": doc.get("sha256") or "", "pages": doc.get("pages") or "",
                            "marks": len(record.get("marks") or []), "save_mode": record.get("saveMode") or ""})
            rows.append(row)
    return rows


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
