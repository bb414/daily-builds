"""The command line: python -m dottedline <command> ...

Commands: spots, sign, verify, register and kit-from-photo. Each prints short,
plain sentences and aligned tables. Mistakes the person can fix (a missing
file, a bad option) give a one-line message rather than a traceback.
"""
import argparse
import json
import logging
import os
import sys
from datetime import datetime

from . import VERSION
from .common import UserError, js_round, number_text, plain
from .ink import art_from_photo
from .kit import HEX_COLOUR, initials_of, load_kit
from .extract import read_page
from .rawpdf import signed_field_names
from .record import describe_marks, range_text
from .register import scan, write_csv
from .sign import Options, SignProblem, mark_drawn, open_original, sign_paths
from .spots import find_spots, roles_in
from .verify import summary_lines, verify

SAVE_WORDS = {"append": "added to the end of the original, which is kept byte for byte",
              "rewrite": "written as a new file"}
SCAN_ADVICE = ("The companion cannot read scans; open it in the browser app, which finds the drawn lines "
               "on scanned pages.")


def table(rows, indent="  "):
    """Rows of cells as aligned columns."""
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    return "\n".join(indent + "  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows)


def plural(n, word):
    return "%d %s" % (n, word if n == 1 else word + "s")


def short(v):
    return number_text(js_round(v, 1))


# ---------------------------------------------------------------------------
# spots
# ---------------------------------------------------------------------------

def cmd_spots(args):
    raw = _read(args.file)
    try:
        reader, data, _, _, meta = open_original(raw)
    except SignProblem as e:
        raise UserError("%s: %s" % (args.file, e))
    notes = ["It is damaged, so the places below come from the parts that could be rebuilt."] if data is not raw else []
    notes += ["It already carries a certificate-based digital signature%s; signing it will show as a change "
              "made after that." % (" from " + s["name"] if s["name"] else "") for s in meta["signatures"]]
    names = signed_field_names(data)
    pages = [read_page(p, names) for p in reader.pages]
    spots = [s for i, pg in enumerate(pages) for s in find_spots(pg, i)]
    mark_drawn(spots, pages)
    roles = roles_in(spots)
    role = None
    if args.role:
        wanted = args.role.strip().lower()
        role = next((r["role"] for r in roles if r["role"].lower() == wanted), args.role.strip())
        spots = [s for s in spots if not s["role"] or s["role"].lower() == wanted]
    scans = [i + 1 for i, pg in enumerate(pages) if not pg["hasText"]]
    if args.json:
        print(json.dumps(plain({"file": args.file, "pages": len(pages), "roles": roles, "scannedPages": scans,
                                "spots": spots}), indent=1, ensure_ascii=False))
        return 0
    name = os.path.basename(args.file)
    print("%s: %s, %s%s" % (name, plural(len(pages), "page"), plural(len(spots), "place"),
                            " for the %s or for anyone" % role if role else " to sign"))
    if roles:
        print("Roles named: " + ", ".join("%s (%s)" % (r["role"], plural(r["count"], "place")) for r in roles))
    for n in notes:
        print("Note: " + n)
    if spots:
        rows = [("Page", "Kind", "Role", "Label", "Confidence", "Box (x, y, width, height)")]
        rows += [(s["page"] + 1, s["kind"] + (" (filled)" if s.get("prefilled") else ""), s["role"] or "anyone", _clip(s["label"]), s["confidence"],
                  ", ".join(short(s[k]) for k in ("x", "y", "w", "h"))) for s in spots]
        print()
        print(table(rows))
    empty = [i + 1 for i in range(len(pages)) if i + 1 not in scans and not any(s["page"] == i for s in spots)]
    if empty:
        print("\nNo places found on %s." % _pages(empty, verb=False))
    if scans:
        print("\n%s no text layer: %s. %s" % (
            _pages(scans).capitalize(), "it is a scan" if len(scans) == 1 else "they are scans",
            SCAN_ADVICE.replace("open it", "open the file")) if len(scans) < len(pages) else
              "\nThis file has no text layer: it is a scan. " + SCAN_ADVICE)
    return 0


def _pages(nums, verb=True):
    return ("page " if len(nums) == 1 else "pages ") + range_text(nums) + ((" has" if len(nums) == 1 else " have") if verb else "")


def _clip(label, n=34):
    label = str(label or "")
    return label if len(label) <= n else label[:n - 3] + "..."


# ---------------------------------------------------------------------------
# sign
# ---------------------------------------------------------------------------

def cmd_sign(args):
    kit, problems = load_kit(args.kit)
    if args.date:
        try:
            day = datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            raise UserError("--date should look like 2026-12-13 (year, month, day).")
        when = datetime.combine(day.date(), datetime.now().time())
    else:
        when = datetime.now()
    art = {"drawn": "drawn", "image": "from a photo", "typed": "typed"}
    print("Kit: %s, signature %s, initials %s." % (
        kit["name"] or "(no name)", art[kit["signature"]["type"]],
        art[kit["initialsMark"]["type"]] if kit["initialsMark"] else "typed as %s" % (kit["initials"] or "?")))
    for p in problems:
        print("Kit note: " + p)
    also = {}
    for pair in args.also or []:
        role, sep, name = pair.partition("=")
        if not sep or not role.strip() or not name.strip():
            raise UserError('--also needs a role and a name, for example --also "Witness=Sam Patel".')
        also[role.strip()] = name.strip()
    options = Options(role=args.role, out_dir=args.out, initial_every_page=args.initial_every_page,
                      record_page=args.record_page, when=when, dry_run=args.dry_run, force=args.force, also=also)
    try:
        outcomes, logs = sign_paths(args.paths, kit, options, recursive=args.recursive, report=_report)
    except SignProblem as e:
        raise UserError(str(e))
    done = [o for o in outcomes if o.status in ("signed", "would sign")]
    trouble = [o for o in outcomes if o.status in ("skipped", "failed")]
    if not outcomes:
        print("\nNo PDFs to sign were found.")
        return 1
    print()
    if args.dry_run:
        print("Dry run: %s would be signed. Nothing was saved." % plural(len(done), "file"))
    else:
        print("Signed %s." % plural(len(done), "file") + (" %d could not be signed (see above)." % len(trouble)
                                                          if trouble else ""))
    for log in logs:
        print("Log: " + _shown(log))
    return 1 if trouble else 0


def _report(o):
    print()
    print(os.path.basename(o.file))
    if o.status == "already signed":
        print("  Left alone: " + (o.notes[0] if o.notes else "it is already a signed copy."))
        return
    if o.status in ("skipped", "failed"):
        for n in o.notes:
            print("  Not signed: " + n)
        return
    who = "as the %s (%s)" % (o.role, o.role_reason) if o.role else "(no roles are named, so every place is yours)"
    dry = o.status == "would sign"
    left = ", %d left" % o.places_left if o.places_left else ""
    if o.places_found:
        print("  %s %s. %s of %s %s%s." % ("Would sign" if dry else "Signed", who, o.places_filled,
                                           plural(o.places_found, "place"), "would be filled" if dry else "filled", left))
    else:
        print("  %s %s." % ("Would place" if dry else "Placed", plural(len(o.marks), "mark") + " from your saved form"))
    print("  Marks: " + "; ".join(describe_marks(o.marks)))
    for role, name in (o.also or {}).items():
        print("  %s signs as the %s: %s" % (name, role, "; ".join(describe_marks([m for m in o.marks if m.get("who")]))))
    if o.signed_file:
        print("  Saved %s, %s." % (_shown(o.signed_file), SAVE_WORDS.get(o.save_mode, o.save_mode)))
    for n in o.notes:
        print("  Note: " + n)


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------

def cmd_verify(args):
    _read(args.file)
    if args.original:
        _read(args.original)
    rep = verify(args.file, args.original)
    if args.json:
        print(json.dumps(dict(rep.data, ok=rep.ok), indent=1, ensure_ascii=False))
        return 0 if rep.ok else 1
    print(table(summary_lines(rep), indent=""))
    word = {True: "ok", False: "PROBLEM", None: "info"}
    for title, key in (("Checks", "checks"), ("Update", "update"), ("Pages", "pages"), ("Wording", "wording")):
        if key == "update":
            _print_update(rep.data["update"])
            continue
        entries = rep.data[key]
        if key == "wording":
            entries = [c for c in entries if c["ok"] is False] + [c for c in entries if c["ok"] is not False]
        if entries:
            print("\n" + title)
            print(table([(word[c["ok"]], c["text"]) for c in entries]))
    verdicts = [c["ok"] for k in ("checks", "pages", "wording") for c in rep.data[k]]
    print()
    if not rep.ok:
        print("Something is wrong: %s (marked PROBLEM above)." % plural(verdicts.count(False), "problem"))
    elif True in verdicts:
        print("Everything checks out.")
    else:
        print("The signing record reads correctly. Give the original with --original to check the rest.")
    return 0 if rep.ok else 1


def _print_update(update):
    """Which objects the update replaced, and what it added, by number."""
    if not update:
        return
    rows = [("Replaces", "object %d" % r["object"], r["what"]) for r in update["replaced"]]
    kinds = {}
    for a in update["added"]:
        kinds.setdefault(a["what"], []).append(a["object"])
    rows += [("Adds", ("object " if len(nums) == 1 else "objects ") + range_text(nums), plural(len(nums), kind))
             for kind, nums in kinds.items()]
    print("\nUpdate (what was written after the original)")
    print(table(rows))


# ---------------------------------------------------------------------------
# register
# ---------------------------------------------------------------------------

def cmd_register(args):
    if not os.path.isdir(args.folder):
        raise UserError("%s is not a folder." % args.folder)
    rows = scan(args.folder)
    out = args.csv or os.path.join(args.folder, "signing-register.csv")
    with_record = [r for r in rows if r["record"]]
    without = [r for r in rows if not r["record"]]
    print("Found %s in %s: %d with a signing record, %d without." % (plural(len(rows), "PDF"), _shown(args.folder),
                                                                     len(with_record), len(without)))
    if with_record:
        print()
        print(table([("File", "Signer", "Signed on", "Document", "Marks")] +
                    [(_clip(r["file"], 48), r["signer"], r["signed_at"][:16].replace("T", " "),
                      _clip(r["document"], 40), r["marks"]) for r in with_record]))
    if without:
        print("\nNo record:")
        for r in without:
            print("  " + r["file"])
    try:
        write_csv(rows, out)
    except OSError as e:
        raise UserError("The register could not be written to %s (%s)." % (out, e.strerror))
    print("\nRegister written to " + _shown(out))
    return 0


# ---------------------------------------------------------------------------
# kit-from-photo
# ---------------------------------------------------------------------------

def cmd_kit_from_photo(args):
    if not HEX_COLOUR.fullmatch(args.ink):
        raise UserError("--ink should be a colour like #1f2f9e.")
    if not 0 <= args.strength <= 1:
        raise UserError("--strength should be between 0 and 1.")
    if os.path.exists(args.out) and not args.force:
        raise UserError("%s already exists. Use --force to replace it." % args.out)
    kit = {"format": "dotted-line-kit", "version": 1, "name": args.name.strip(),
           "initials": (args.initials or initials_of(args.name)).strip()[:8], "position": "",
           "dateFormat": "dd/mm/yyyy", "ink": args.ink, "signature": None, "initialsMark": None}
    for key, photo, what in (("signature", args.photo, "signature"), ("initialsMark", args.initials_photo, "initials")):
        if not photo:
            continue
        art, warnings, notes = art_from_photo(photo, args.strength, args.ink)
        for n in notes:
            print(n)
        if art:
            print("Lifted the %s from %s: %d by %d pixels." % (what, os.path.basename(photo), art["w"], art["h"]))
        for w in warnings:
            print("  Warning: " + w)
        if not art:
            raise UserError("No %s was saved, because no ink was found in %s." % (what, photo))
        kit[key] = art
    try:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(json.dumps(kit, indent=1, ensure_ascii=False) + "\n")
    except OSError as e:
        raise UserError("The kit could not be saved to %s (%s)." % (args.out, e.strerror))
    print("Saved %s. Keep it somewhere private: it holds your signature. The browser app can open it too."
          % args.out)
    return 0


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

def _shown(path):
    """A path as short as it can be written from here."""
    rel = os.path.relpath(path)
    return rel if len(rel) < len(path) else path


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        raise UserError("%s does not exist." % path)
    except IsADirectoryError:
        raise UserError("%s is a folder, not a file." % path)
    except OSError as e:
        raise UserError("%s could not be read (%s)." % (path, e.strerror))


def build_parser():
    p = argparse.ArgumentParser(
        prog="python -m dottedline",
        description="Dotted line companion: find the places to sign in PDFs, sign them on this computer with "
                    "your signing kit, and check signed copies. Nothing is uploaded anywhere.")
    p.add_argument("--version", action="version", version="Dotted line companion " + VERSION,
                   help="show the version number")
    sub = p.add_subparsers(dest="command", metavar="command")
    sub.required = True

    s = sub.add_parser("spots", help="list the places to sign in a PDF",
                       description="List the places to sign in a PDF, page by page: what goes there, for whom, "
                                   "and where on the page (in points from the top left).")
    s.add_argument("file", metavar="FILE.pdf", help="the PDF to look at")
    s.add_argument("--role", help="only show places for this role (and places for anyone)")
    s.add_argument("--json", action="store_true", help="print the places as JSON")
    s.set_defaults(func=cmd_spots)

    s = sub.add_parser("sign", help="sign PDFs with your signing kit",
                       description="Sign PDFs with your signing kit. Each signed copy is saved as NAME-signed.pdf; "
                                   "the original is never changed.")
    s.add_argument("paths", nargs="+", metavar="PATH", help="PDFs, or folders of PDFs")
    s.add_argument("--kit", required=True, metavar="KIT.json", help="your signing kit, saved from the browser app "
                                                                    "or made with kit-from-photo")
    s.add_argument("--role", help="sign as this role (for example Tenant); guessed from your name if left out")
    s.add_argument("--also", action="append", metavar="ROLE=NAME",
                   help="someone else in your kit signs this role too, for example --also \"Witness=Sam Patel\" "
                        "(can be given more than once)")
    s.add_argument("--out", metavar="DIR", help="where to save signed copies (default: a 'signed' folder next to "
                                                "each PDF)")
    s.add_argument("--initial-every-page", action="store_true",
                   help="also put your initials in the bottom right corner of every page that does not "
                        "have them yet")
    s.add_argument("--record-page", action="store_true", help="add a page at the end describing the signing")
    s.add_argument("--date", metavar="YYYY-MM-DD", help="the date to write in date places (default: today)")
    s.add_argument("--dry-run", action="store_true", help="show what would be signed without saving anything")
    s.add_argument("--force", action="store_true", help="replace signed copies that already exist")
    s.add_argument("--recursive", action="store_true", help="also look in folders inside the folders given")
    s.set_defaults(func=cmd_sign)

    s = sub.add_parser("verify", help="check a signed copy",
                       description="Check a signed copy: read its signing record, prove the original is inside it "
                                   "untouched, and show exactly what the signing added.")
    s.add_argument("file", metavar="SIGNED.pdf", help="the signed copy")
    s.add_argument("--original", metavar="ORIGINAL.pdf", help="the original, to compare against")
    s.add_argument("--json", action="store_true", help="print the findings as JSON")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("register", help="list the signing records in a folder",
                       description="Make a register of signed documents: every PDF in a folder (and the folders "
                                   "inside it) with who signed it and when, saved as a CSV file.")
    s.add_argument("folder", metavar="FOLDER", help="the folder to look through")
    s.add_argument("--csv", metavar="OUT.csv", help="where to save the register (default: "
                                                    "signing-register.csv in the folder)")
    s.set_defaults(func=cmd_register)

    s = sub.add_parser("kit-from-photo", help="make a signing kit from a photo of your signature",
                       description="Make a signing kit from a phone photo of your signature on plain paper. "
                                   "The paper is removed and only the ink is kept, as the browser app does.")
    s.add_argument("photo", metavar="PHOTO", help="the photo of your signature (JPEG, PNG or WebP)")
    s.add_argument("--name", required=True, help="your name as it should appear in name places")
    s.add_argument("--initials", metavar="TEXT", help="your initials (default: taken from your name)")
    s.add_argument("--initials-photo", metavar="PHOTO2", help="a photo of your initials, if you have one")
    s.add_argument("--strength", type=float, default=0.5,
                   help="how dark something must be to count as ink, from 0 to 1 (default 0.5)")
    s.add_argument("--ink", default="#1f2f9e", help="the ink colour (default #1f2f9e, royal blue)")
    s.add_argument("--out", required=True, metavar="KIT.json", help="where to save the kit")
    s.add_argument("--force", action="store_true", help="replace the kit file if it already exists")
    s.set_defaults(func=cmd_kit_from_photo)
    return p


def main(argv=None):
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UserError as e:
        print("Error: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130
