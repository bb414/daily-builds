"""Proves the companion and the browser app give the same answers, by running
the app's own files in Node beside it. Skipped where Node is not installed."""

import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image

from quietzone.browser import cut
from quietzone.decode import read_picture
from quietzone.draw import code_image, code_svg, draw_code
from quietzone.encode import make_code
from quietzone.lists import build_list, guess_columns, list_index
from quietzone.pdf import FONT_FOLDER, load_fonts
from quietzone.payload import build_payload, explain, inspect_link
from quietzone.proof import compare_proof
from quietzone.sheets import LABELS, PIECES, Piece, layout_sheets
from quietzone.table import NotAList, read_table

from .helpers import dated_workbook, greys, photograph, poster, stall_workbook

MODEL = Path(__file__).resolve().parents[2] / "src" / "model"
NODE = shutil.which("node")


def ask_app(script, given):
    """Runs a few lines of JavaScript with the whole model in scope. They see
    `given` and `fs`, and return the answer."""
    model = "\n".join(p.read_text(encoding="utf-8") for p in sorted(MODEL.glob("*.js")))
    with tempfile.TemporaryDirectory() as folder:
        place = Path(folder)
        (place / "given.json").write_text(json.dumps(given), encoding="utf-8")
        (place / "run.js").write_text(
            "const fs = require('fs');\nconst place = " + json.dumps(folder) + ";\n" + model +
            "\n(async given => {\n" + script + "\n})(JSON.parse(fs.readFileSync(place + '/given.json', 'utf8')))"
            ".then(answer => fs.writeFileSync(place + '/answer.json', JSON.stringify(answer)));\n", encoding="utf-8")
        subprocess.run([NODE, str(place / "run.js")], check=True, timeout=600)
        return json.loads((place / "answer.json").read_text(encoding="utf-8"))


@unittest.skipUnless(NODE and MODEL.is_dir(), "needs Node and the app's own files")
class Agree(unittest.TestCase):
    maxDiff = 2000

    def same(self, mine, theirs, about):
        for label, a, b in zip(about, mine, theirs, strict=True):
            with self.subTest(str(label)[:90]):
                self.assertEqual(json.loads(json.dumps(a)), b)

    def test_codes(self):
        texts = ["1", "0123456789012345", "HELLO WORLD $%*+-./:", "hello", "https://example.org/", "ABC123abc456789012345678ABCDEF", "Příliš žluťoučký kůň",
                 "漢字とかな", "😀🎉 party", "A" * 120, "7" * 500, "mixed 0123456789 MIXED ABCDEFGHIJ", "line\nline", "é" * 90,
                 "https://example.org/" + "x9" * 400, "Z" * 1800]
        given = [(t, level, least, -1, True) for t in texts for level, least in (("L", 1), ("M", 1), ("H", 6), ("Q", 11))]
        given += [(f"mask {m} {'9' * m * 7}", "Q", v, m, False) for m in range(8) for v in (1, 7, 27)]
        given += [("x" * 3000, "L", 1, -1, True), ("version 40", "M", 40, -1, True)]
        theirs = ask_app("""return given.map(([text, level, minVersion, mask, boost], i) => { try {
            const c = makeCode(text, { level, minVersion, mask, boost });
            const style = { shape: ['square', 'soft', 'dot', 'tile'][i % 4], corner: ['square', 'round', 'soft'][i % 3] };
            return [c.version, c.level, c.mask, c.bitsUsed, c.grid.map(r => r.join('')), c.version > 12 ? '' : codeSvg(drawCode(c, style), { mm: 33, title: 'a < b' })];
            } catch (e) { return e.message; } });""", given)
        mine = []
        for i, (text, level, least, mask, boost) in enumerate(given):
            try:
                c = make_code(text, level, least, boost, mask)
            except ValueError as e:
                mine.append(str(e))
                continue
            style = {"shape": ("square", "soft", "dot", "tile")[i % 4], "corner": ("square", "round", "soft")[i % 3]}
            svg = "" if c.version > 12 else code_svg(draw_code(c, style), 33, "a < b")
            mine.append([c.version, c.level, c.mask, c.bits_used, ["".join(map(str, row)) for row in c.grid.tolist()], svg])
        self.assertGreaterEqual(len(given), 60)
        self.same(mine, theirs, given)

    def test_messages(self):
        given = [("link", {"url": u, "clean": clean}) for clean in (True, False) for u in LINKS]
        given += [("wifi", {"ssid": s, "password": p, "security": k, "hidden": h}) for s in ("Hall Guest", "", 'My;Net,work:"x"', " lead", "Zoë ☕" * 6)
                  for p, k, h in (("longenough1", "WPA", False), ("short", "WPA", True), ("p;a,s:s", "WEP", False), ("", "nopass", False), ("", None, None))]
        given += [("contact", f) for f in (
            {}, {"name": "Ana Maria Example", "org": "Invented, Ltd; Co", "title": "Chair", "phone": "01632 960001", "workPhone": "+44 (0)1632 960002",
                 "email": "ana@example.org", "url": "www.example.org/?utm_x=1", "address": "1 High St\nTown", "note": "a\r\nb"},
            {"org": "Only a club"}, {"name": "Bo", "phone": "12", "email": "nope"}, {"name": "Cy", "phone": "601123456", "country": "420"})]
        given += [("event", {"title": "Fair; day", "date": "2026-12-31", **f}) for f in (
            {}, {"start": "9:30", "end": "17:00", "place": "Hall, A", "notes": "x"}, {"start": "22:00", "end": "01:00"}, {"title": " ", "date": ""},
            {"start": "22:00", "end": "01:00", "endDate": "2026-12-30"}, {"endDate": "2027-01-02"})]
        given += [("message", {"app": a, "number": n, "body": "Hi & bye? 50% 😀"}) for a in ("sms", "whatsapp") for n in ("07700 900123", "", "+420 601 123 456", "12")]
        given += [("email", f) for f in ({}, {"to": "a@b", "subject": "x"}, {"to": "a@example.org", "subject": "Hi there", "body": "one\ntwo"})]
        given += [("phone", {"number": n}) for n in ("01632960001", "", "999", "12", "0049301234567", "447700900123", "(555) 123-4567", "+1 555 123 4567")]
        given += [("text", {"text": t}) for t in ("", " hi\r\nyou ", "x" * 301)]
        for scheme, accounts in (("sepa", ("DE89 3704 0044 0532 0130 00", "DE89370400440532013001", "", "GB82WEST12345698765432")),
                                 ("cz", ("19-2000145399/0800", "19-2000145398/0800", "CZ6508000000192000145399", "")),
                                 ("paynow", ("201812345K", "+65 9123 4567", "12", "T08GB0001A"))):
            for account in accounts:
                for amount in ("", "1.234,56", "0", "9999999999", "-5", "0.125", "100,-", "abc", "1,234,567", "12.3456"):
                    given.append(("pay", {"scheme": scheme, "account": account, "amount": amount, "name": "Žofie *Příkladová*", "reference": "Účet  č. 5 for " + "May " * 14,
                                          "bic": "cobadeffxxx", "symbol": "123 456", "expiry": "2026-12-31"}))
        given.append(("pay", {"account": "DE89370400440532013000", "reference": "r" * 141}))
        theirs = ask_app("return given.map(([kind, f]) => { const p = buildPayload(kind, f); return [p.text, p.notes, p.problems]; });", given)
        made = [build_payload(kind, fields) for kind, fields in given]
        self.same([[p.text, p.notes, p.problems] for p in made], theirs, given)

        texts = [p.text for p in made] + OTHER_CODES
        theirs = ask_app("return given.map(t => { const x = explain(t); return [x.kind, x.does, x.lines, x.notes, x.fields || null]; });", texts)
        meanings = [explain(t) for t in texts]
        self.same([[x.kind, x.does, x.lines, x.notes, x.fields] for x in meanings], theirs, texts)

    def test_inspecting_links(self):
        theirs = ask_app("return given.map(t => { const x = inspectLink(t, true); return [x.text, x.notes, x.problems]; });", LINKS)
        mine = [inspect_link(u) for u in LINKS]
        self.same([[x.text, x.notes, x.problems] for x in mine], theirs, LINKS)

    def test_lists_and_proofs(self):
        sources = [s.encode("utf-8") for s in LISTS] + ["Name,Link\né,https://example.org".encode(c) for c in ("cp1252", "utf-16")] + [
            stall_workbook(), dated_workbook(), b"", b"PK\x03\x04junk", b"\xd0\xcf\x11\xe0" * 9]
        theirs = ask_app("""const out = [];
            for (const raw of given) { try {
              const t = await readTable(new Uint8Array(Buffer.from(raw, 'base64')), 'it');
              const g = guessColumns(t);
              const l = buildList(t, g, {});
              // A proof with some rows right, some twice, some wrong and some gone.
              const codes = l.items.filter(i => i.code).flatMap((i, k) => [[], [i.text + 'x'], [i.text, i.text], [i.text.replace('https:', 'http:'), i.text]][k % 4]).map((text, k) => ({ text, where: 'spot ' + k }));
              const c = compareProof(l.items, codes);
              const cell = x => (x && typeof x === 'object' ? [x.text, x.link] : x);
              out.push([t.headers, t.rows.map(r => [r.line, r.cells.map(cell), r.links]), t.notes, t.sheet, t.headed, g,
                l.items.map(i => [i.row, i.title, i.line, i.copies, i.text, i.notes, i.problems, i.file, i.code ? [i.code.version, i.code.level, i.code.mask] : null]),
                listIndex(l.items, 'svg'), codes.map(x => [x.text, x.where]),
                c.rows.map(r => [r.row, r.state, r.got, r.where]), c.extras.map(e => [e.text, e.where, e.like ? e.like.row : null, e.how]), c.ok]);
            } catch (e) { out.push('stopped: ' + e.message); } }
            return out;""", [base64.b64encode(s).decode() for s in sources])
        mine = []
        for source, answer in zip(sources, theirs):
            try:
                t = read_table(source, "it")
            except NotAList as e:
                mine.append(f"stopped: {e}")
                continue
            g = guess_columns(t)
            items = build_list(t, g)
            c = compare_proof(items, answer[8])
            mine.append([t.headers, t.rows, t.notes, t.sheet, t.headed, asdict(g),
                         [[i.row, i.title, i.line, i.copies, i.text, i.notes, i.problems, i.file, [i.code.version, i.code.level, i.code.mask] if i.code else None] for i in items],
                         list_index(items, "svg"), answer[8],
                         [[r.row, r.state, r.got, r.where] for r in c.rows], [[e.text, e.where, e.like.row if e.like else None, e.how] for e in c.extras], c.ok])
        self.same(mine, theirs, sources)

    def test_sheets(self):
        pieces = [("https://example.org/0", "Stall 4", "Home-made cakes and other things to eat", "#ffffff", 1), ("1", "", "Only a line", "#ffeeaa", 2),
                  ("2", "Only a title that is really quite long and has to wrap over several lines, then be cut short", "", "none", 1),
                  ("3", "", "", "#fff", 1), ("4", "Příliš žluťoučký kůň", "Supercalifragilisticexpialidocious", "#FFFFFF", 9)]
        own = {"w": 50, "h": 20, "cols": 2, "rows": 3, "x": 5, "y": 6, "dx": 55, "dy": 22.5}
        given = {"pieces": pieces, "fonts": str(FONT_FOLDER), "own": own,
                 "jobs": [(name, start, start == 5) for name in (*LABELS, *PIECES, "custom") for start in (1, 5, 99)]}
        theirs = ask_app("""const fonts = {};
            for (const w of [500, 700]) fonts[w] = readFont(new Uint8Array(fs.readFileSync(given.fonts + '/Jost-' + w + '.ttf')));
            const items = given.pieces.map(([text, title, line, paper, copies]) => ({ drawing: drawCode(makeCode(text)), title, line, paper, copies, ink: '#062b45' }));
            return given.jobs.map(([sheet, start, outlines]) => {
              const r = layoutSheets(items, { sheet, start, outlines, custom: given.own }, fonts);
              return [r.perPage, r.codeMm, r.pieces, r.pages.map(p => [p.w, p.h, p.used, p.cells.map(c => [c.x, c.y, c.w, c.h]), p.marks.map(m => Object.assign({}, m, { drawing: null }))])]; });""", given)
        items = [Piece(draw_code(make_code(text)), title, line, "#062b45", paper, copies) for text, title, line, paper, copies in pieces]
        for (name, start, outlines), answer in zip(given["jobs"], theirs):
            made = layout_sheets(items, name, load_fonts(), start, own, outlines)
            mine = [made.per_page, made.code_mm, made.pieces,
                    [[p.w, p.h, p.used, p.cells, [{**m, "drawing": None} for m in p.marks]] for p in made.pages]]
            with self.subTest(sheet=name, start=start):
                self.near(json.loads(json.dumps(mine)), answer)

    def near(self, mine, theirs):
        """The same, give or take a millionth of a millimetre."""
        if isinstance(mine, float | int) and isinstance(theirs, float | int):
            self.assertAlmostEqual(mine, theirs, 6)
        elif isinstance(mine, dict):
            self.assertEqual(mine.keys(), theirs.keys())
            for key in mine:
                self.near(mine[key], theirs[key])
        elif isinstance(mine, list):
            self.assertEqual(len(mine), len(theirs))
            for a, b in zip(mine, theirs):
                self.near(a, b)
        else:
            self.assertEqual(mine, theirs)

    def test_reading(self):
        pictures = []
        for i, (version, level, angle, lean, blur, noise) in enumerate((
                (1, "M", 0, 0, 0.3, 0), (2, "L", 0.3, 0.1, 0.8, 6), (3, "Q", 1.4, 0.15, 1.2, 10), (4, "H", 2.9, 0.05, 1.8, 4), (7, "M", 0.1, 0.12, 0.9, 8),
                (10, "Q", 3.6, 0.08, 0.7, 5), (14, "L", 5.1, 0.04, 0.6, 3), (5, "M", 0.7, 0.2, 2.4, 18), (6, "L", 4.2, 0.18, 1.0, 12), (2, "H", 0.0, 0.3, 1.0, 25))):
            text = cut(f"https://example.org/{i}/" + "abc123" * i, 70)
            pictures.append(photograph(make_code(text, level, version), (640, 560), i, angle, lean, blur, noise))
        pictures.append(255 - pictures[1])
        pictures.append(pictures[2][:, ::-1].copy())
        torn = pictures[3].copy()
        torn[230:330, 250:330] = 255
        pictures += [torn, np.full((1, 1), 9, np.uint8), np.random.default_rng(5).integers(0, 255, (300, 400), np.uint8)]
        pictures.append(greys(poster(("First of two", 6, 100, 100), ("https://example.org/second", 5, 500, 700), size=(900, 1700))))
        curved = np.asarray(code_image(make_code("On a bottle " * 12, "Q"), 8).convert("L"))
        rows = np.arange(len(curved))[:, None] + (np.sin(np.linspace(0, np.pi, curved.shape[1])) * 9).astype(int)
        pictures.append(curved[np.clip(rows, 0, len(curved) - 1), np.arange(curved.shape[1])])
        given = [{"w": p.shape[1], "h": p.shape[0], "px": base64.b64encode(p.tobytes()).decode(), "quick": i % 5 == 4} for i, p in enumerate(pictures)]
        theirs = ask_app("""return given.map(p => readPicture({ w: p.w, h: p.h, px: new Uint8Array(Buffer.from(p.px, 'base64')) }, { quick: p.quick }).codes
            .map(c => [c.text, c.version, c.level, c.mask, c.damage, !!c.flipped, !!c.mirrored]));""", given)
        mine = [[[c.text, c.version, c.level, c.mask, c.damage, c.flipped, c.mirrored] for c in read_picture(p, quick=g["quick"]).codes] for p, g in zip(pictures, given)]
        self.assertGreaterEqual(sum(map(bool, mine)), 12)
        self.same(mine, theirs, [f"picture {i} {Image.fromarray(p).size}" for i, p in enumerate(pictures)])


LINKS = """https://example.org/wiki/Bath_(city) | (https://example.org/a) | "<https://example.org/b_(c)>" | https://example.org/a(b))
example.org | www.example.org/a b | <https://example.org/x?utm_source=a&b=2#frag> | http://example.org | HTTPS://Example.ORG/Path | https://bit.ly/abc
https://docs.google.com/forms/d/abc/edit#q | https://docs.google.com/document/d/1/edit?usp=sharing | https://forms.office.com/Pages/DesignPageV2.aspx?x=1
https://www.canva.com/design/DAF/xyz/edit | http://192.168.1.5/x | http://localhost:3000 | printer.local/x | https://chat.whatsapp.com/abc
https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.org%2Fa%3Futm_id%3D1&data=x | https://www.google.com/url?q=https://example.org/&sa=D
https://www.youtube.com/redirect?q=https%3A%2F%2Fexample.org | hello world | https:// | https:///example.org/x | http:example.org | example.org:8080/x
mailto:a@example.org | tel:+441632960001 | https://exa mple.org/x | https://münchen.example/ä | 例え.テスト | https://example.org/?fbclid=abc | https://example.org/?a=1&&si=3
1.2.3.4 | http://1.2.3 | http://256.1.1.1 | https://[::1]/ | https://example.org:99999/ | https://a_b.example.org/ | javascript:alert(1) | localhost:3000/x | foo | a.bc
(example.org) | https://EXAMPLE.org\\a\\b | https://example.org/%zz?utm_%zz=1 | https://172.16.0.1/ | https://172.32.0.1/ | whatsapp://send?text=hi | https://?x""".replace("\n", " | ").split(" | ") + ["", " \n ", "https://example.org/a\n  /b"]

OTHER_CODES = [
    "MECARD:N:Example,Ana;TEL:01632960001;EMAIL:a@example.org;FOO:bar;;",
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Long \r\n name\r\nORG:A;B;;\r\nTEL;TYPE=WORK,VOICE:123\r\nADR;TYPE=HOME:;;1 St;Town;;AB1;UK\r\nEND:VCARD",
    "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:X\r\nDTSTART:20260704T093000Z\r\nDTEND;VALUE=DATE:20261305\r\nEND:VEVENT\r\nEND:VCALENDAR",
    "sms:+441632960001?body=hi%20there", "SMSTO:123", "smsto:", "geo:51.5,-0.1", "BCD\n001\n1\nSCT\n\nA\nDE00\nEUR5\n\nRF18", "bcd\n001",
    "SPD*1.0*ACC:CZ6508000000192000145399+GIBACZPX*AM:5*DT:20260101*MSG:a%20b*", "00020101021153037026304ABCD", "WIFI:S:Net;;", "wifi:t:wep;s:x;",
    "mailto:a@example.org?subject=x&cc=b@example.org&body=1%", "hello", "www.example.org", "y" * 61, "", "https://wa.me/44", "http://exa mple"]

LISTS = [
    "Stall no.,Society,Sign-up link,Fee\n1,Film Club,https://example.org/film,2\n2,Women’s Rugby,https://example.org/rugby,3\nTotal,,,5\n",
    "Person,Club,Mobile\nBo,Rowing,07700 900123",
    "名称,链接\n泳道,https://example.org/1", '"a, b"\n"https://example.org/q"', "Name,Link,Second line,Copies\nA,,x,two\nB,,y,900\nC,,z,2.0",
    "Name,Link\nOne,https://example.org/1\nTwo,example.org/2\n\nThree,\n",
    'My list\n\nStall;Web address;Qty;Price\n"Cakes; pies";www.example.org/cakes;2;£3\nJam;www.example.org/jam;;"4"\nJam;www.example.org/jam2;0;x\nTea;www.example.org/cakes;abc;x',
    "sep=|\na|b\nhttps://example.org|x", "https://example.org/a\nhttps://example.org/b", "Table\n1\n2\n3\n", "Item,Item,Item\na,b,c\n", "hello",
    "Name\tPhone\tE-mail\tClub\tRole\nAna Example\t01632 960001\tana@example.org\tInvented Club\tChair\nBo\t\t\t\t\nCy\t123\tcy@x\t\t",
    '"a ""q"" b",https://example.org/1\r\n"line\nbreak",https://example.org/2\r\n',
    "Title,URL\nx,https://example.org/?utm_source=q\ny,01632 960 002\nz,a@example.org\nw,just words\nv,WIFI:S:a;;\nu,http://localhost/x\nt,https://example.org/" + "q" * 3000,
    "\ufeffa,b\nc,https://example.org/1", "   \n \n", "Asset,Website,Notes,\nSk/ip: 1?,https://example.org/é ü,n,\n..dots..,https://example.org/x,m,\n",
    'a,b\n"never closed,https://example.org\nx', "Přístroj,Odkaz\nA,https://example.org/1\nA,https://example.org/2\nA,https://example.org/1/\n"]
