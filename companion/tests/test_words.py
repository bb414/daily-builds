"""What codes say, and the lists they come from: the awkward passwords, links,
numbers, dates and gaps that are easiest to get wrong."""

import unittest

from quietzone.browser import to_fixed, web_address
from quietzone.check import say_mm
from quietzone.lists import Columns, build_list, fill_pattern, guess_columns, list_index, safe_name
from quietzone.payload import build_payload, code_for, explain, inspect_link
from quietzone.proof import compare_proof, edit_distance, near_miss
from quietzone.table import Linked, NotAList, read_table, read_workbook

from .helpers import dated_workbook, stall_workbook


def ids(notes):
    return [n["id"] for n in notes]


class Messages(unittest.TestCase):
    def test_a_backslash_in_a_password_survives(self):
        made = build_payload("wifi", {"ssid": 'a\\b;"c"', "password": "one\\two:three"})
        self.assertEqual(made.text, 'WIFI:T:WPA;S:a//b/;/"c/";P:one//two/:three;;'.replace("/", "\\"))
        self.assertEqual(explain(made.text).fields, {"ssid": 'a\\b;"c"', "password": "one\\two:three", "security": "WPA", "hidden": False})

    def test_contacts_come_back_as_they_went_in(self):
        made = build_payload("contact", {"name": "Ana Example", "org": "Tea; Cake, Ltd", "note": "C:\\new\nline", "workPhone": "01632 960001"})
        self.assertIn("ORG:Tea/; Cake/, Ltd".replace("/", "\\"), made.text)
        lines = dict(explain(made.text).lines)
        self.assertEqual(lines, {"Name": "Ana Example", "Organisation": "Tea; Cake, Ltd", "Work phone": "+441632960001", "Note": "C:\\new\nline"})

    def test_event_days(self):
        night = build_payload("event", {"title": "Dance", "date": "2026-12-31", "start": "22:00", "end": "01:00"})
        self.assertIn("DTEND:20270101T010000", night.text)
        self.assertEqual(ids(night.notes), ["overnight"])
        for fields, problem in (({"endDate": "2026-12-30"}, "order"), ({"endDate": "soon"}, "end-date"), ({"date": "2026-02-30"}, "date")):
            with self.subTest(problem=problem):
                self.assertEqual(ids(build_payload("event", {"title": "Fair", "date": "2026-12-31", **fields}).problems), [problem])

    def test_singapore_numbers_with_and_without_the_code(self):
        texts = {build_payload("pay", {"scheme": "paynow", "account": a, "name": "Ana", "amount": "5"}).text for a in ("9123 4567", "6591234567", "+65 9123 4567")}
        self.assertEqual(len(texts), 1)
        self.assertEqual(dict(explain(texts.pop()).lines), {"Pay to": "Ana", "Mobile": "+6591234567", "Amount": "S$5.00"})
        self.assertIn("5902NA", build_payload("pay", {"scheme": "paynow", "account": "201812345K"}).text)

    def test_a_payment_keeps_to_its_own_rules(self):
        fields = {"account": "DE89 3704 0044 0532 0130 00", "name": "Invented Club", "amount": "12,50", "reference": "Subs"}
        made = build_payload("pay", fields)
        self.assertEqual(made.problems, [])
        self.assertEqual(code_for(made, "H").level, "M")
        with self.assertRaisesRegex(ValueError, "Shorten the message"):
            code_for(build_payload("pay", {**fields, "name": "漢" * 70, "reference": "漢" * 140}))

    def test_links_people_paste(self):
        wrapped = inspect_link("https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.org%2Fa%3Futm_id%3D1&data=x")
        self.assertEqual((wrapped.text, ids(wrapped.notes)), ("https://example.org/a", ["unwrapped", "trackers-off"]))
        self.assertEqual(inspect_link("https://www.google.com/url?q=https://").text, "https://www.google.com/url?q=https://")
        self.assertEqual(ids(inspect_link("http://192.168.1.5/menu").problems), ["private"])

    def test_addresses_taken_apart(self):
        for text, host in (("HTTPS://Example.ORG:8080/x", "example.org"), ("http:example.org", "example.org"), ("http://0x7f.1", "127.0.0.1"),
                           ("https://[::1]/", "[::1]"), ("https://münchen.example/", "xn--mnchen-3ya.example")):
            self.assertEqual(web_address(text).host, host)
        for text in ("https://", "https://a b.example", "https://example.org:99999", "http://256.1.1.1", "no scheme"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                web_address(text)

    def test_halves_round_up(self):
        self.assertEqual((to_fixed(1.125, 2), to_fixed(0.5, 0), say_mm(2.25)), ("1.13", "1", "2.3 mm"))


class Lists(unittest.TestCase):
    def test_a_workbook(self):
        table = read_table(stall_workbook())
        self.assertEqual((table.headers, table.sheet), (["Stall", "Link", "Copies"], "Stalls & more"))
        self.assertEqual([r.cells for r in table.rows], [["Bees & honey", "Sign up", "3"], ["12.3", "example.org/4", ""]])
        items = build_list(table, guess_columns(table))
        # The link behind the words wins over the words.
        self.assertEqual([i.text for i in items], ["https://example.org/bees?a=1&b=2", "https://example.org/4"])
        self.assertIn(Linked("Sign up", "https://example.org/bees?a=1&b=2"), read_workbook(stall_workbook())[0][1][2][1])

    def test_files_that_are_not_lists(self):
        for raw, say in ((b"", "nothing in “x”"), (b"PK\x03\x04junk", "cut short"), (b"\xd0\xcf\x11\xe0" * 40, "old .xls file"),
                         (b"%PDF-1.4", "This is a PDF"), (stall_workbook()[:900], "cut short"), (b"\n \n", "nothing in")):
            with self.subTest(say=say), self.assertRaisesRegex(NotAList, say):
                read_table(raw, "x")

    def test_patterns(self):
        headers = ["Table", "Room name"]
        self.assertEqual(fill_pattern("https://example.org/{table}/{ROOM NAME}", headers, ["4", "Back bar"])[0], "https://example.org/4/Back%20bar")
        table = read_table("Table,Room\n4,Bar\n,Hall\n")
        items = build_list(table, Columns(mode="pattern", title=0, pattern="https://example.org/?t={Table}"))
        self.assertEqual([ids(i.problems) for i in items], [[], ["missing"]])
        items = build_list(table, Columns(mode="pattern", pattern="https://example.org/?t={Tabel}"))
        self.assertIn("There is no column called “Tabel”.", items[0].problems[0]["say"])

    def test_excel_dates_prices_and_gaps(self):
        table = read_table(dated_workbook())
        self.assertEqual(table.rows[0].cells, ["One", "", "9 January 2027", "19:30", "£1,234.50", "7", "9 January 2027, 12:00", "99.00 Kč", "12.5%",
                                               "9 January 2027", "9 January 2027, 18:00", "50%", "06:00"])
        self.assertEqual([r.line for r in table.rows], [9, 12])
        self.assertEqual(table.notes, ["One cell holds a formula that was never worked out, so it is blank here. Open the file in Excel, save it and try again.",
                                       "Passed over 5 blank rows."])
        items = build_list(table, guess_columns(table))
        self.assertEqual([(i.row, bool(i.code)) for i in items], [(9, False), (12, True)])

    def test_copies_that_are_not_numbers(self):
        table = read_table("Name,Link,Copies\nA,https://example.org/1,two\nB,https://example.org/2,900\nC,https://example.org/3,2.0")
        items = build_list(table, guess_columns(table))
        self.assertEqual([i.copies for i in items], [1, 500, 2])
        self.assertEqual([ids(i.notes) for i in items], [["copies"], ["copies"], []])

    def test_numbers_say_where_they_go(self):
        self.assertEqual(ids(build_payload("phone", {"number": "447700900123"}).notes), ["number"])
        self.assertIn("+447700900123.", build_payload("phone", {"number": "447700900123"}).notes[0]["say"])
        self.assertEqual(ids(build_payload("phone", {"number": "(555) 123-4567"}).notes), ["country"])

    def test_twins_and_even_sizes(self):
        table = read_table("Name,Link\nA,https://example.org/1\nB,https://example.org/1\nA,https://example.org/" + "long" * 20)
        items = build_list(table, guess_columns(table))
        self.assertEqual([ids(i.notes) for i in items], [[], ["duplicate"], ["same-name"]])
        self.assertEqual(len({i.code.version for i in items}), 1)
        self.assertEqual((items[1].twin, items[1].warned, items[0].warned), (2, True, False))
        self.assertTrue(list_index(items, "svg").startswith("\ufeffRow,Title,Second line,Opens,File,Notes\r\n2,A,,https://example.org/1,01 A.svg,\r\n"))

    def test_file_names(self):
        self.assertEqual([safe_name(s, "code") for s in ("Tea / cake: 50%", "..", "Žluťoučký kůň.", "x" * 99)], ["Tea cake 50", "code", "Žluťoučký kůň", "x" * 60])


class Proofs(unittest.TestCase):
    def test_every_way_it_can_differ(self):
        table = read_table("Name,Link,Copies\n" + "".join(f"S{i},https://example.org/stall/{i},{n}\n" for i, n in enumerate((1, 2, 1, 1, 1))))
        items = build_list(table, guess_columns(table))
        base = "https://example.org/stall/"
        result = compare_proof(items, [(base + "0", "a"), (base + "1", "b"), (base + "2", "c"), (base + "2", "d"), (base + "x", "e"),
                                       ("http://example.org/stall/4", "f"), ("https://other.example/", "g")])
        self.assertEqual([r.state for r in result.rows], ["there", "short", "over", "missing", "missing"])
        self.assertEqual([(e.like.row if e.like else None, e.how) for e in result.extras],
                         [(3, "one character different"), (6, "http in one and https in the other"), (None, "")])
        self.assertFalse(result.ok)
        self.assertTrue(compare_proof(items[:1], [(base + "0", "a")]).ok)

    def test_near_misses(self):
        a = "https://www.example.org/Menu/"
        for b, how in ((a, ""), (a[:-1], "a slash at the end"), (a + "?utm_source=x", "tracking added to the link"),
                       ("https://example.org/Menu", "the same address written differently"), ("https://example.org/menu", "capital letters"),
                       ("https://example.org/food", None)):
            self.assertEqual(near_miss(a, b), how)
        self.assertEqual((edit_distance("kitten", "sitting", 5), edit_distance("kitten", "sitting", 2)), (3, 3))
