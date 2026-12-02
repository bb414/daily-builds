"""Checks the files the browser app hands back, using independent parsers.

The exports are produced by the app's own model (run in Node.js) on the sample,
then read back here with Python's csv, email and json modules and a strict
calendar (RFC 5545) structure check.

    python3 -m unittest tests/test_exports.py
"""
import csv
import email
import io
import json
import os
import re
import shutil
import subprocess
import unittest
from email import policy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = r"""
const FC = require('./src/model.js');
const { sampleInputs } = require('./tests/sample_inputs.js');
const { project } = FC.buildProject(sampleInputs());
const a = FC.analyse(project);
const letters = FC.refereeLetters(a, project.profile).filter((l) => l.subject);
const out = {
  ics: FC.toICS(project, a),
  tracker: FC.trackerCSV(project, a),
  tasks: FC.tasksCSV(project, a),
  documents: FC.documentsCSV(project, a),
  eml: letters.map((l) => { const r = project.referees.find((x) => x.id === l.refereeId); return FC.toEML({ name: r.name, email: r.email }, l.subject, l.body); }),
  plan: FC.serialise(project),
  markdown: FC.packMarkdown(project, a),
  programmes: a.items.length,
  tasksCount: a.tasks.length,
};
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipIf(shutil.which("node") is None, "Node.js is not installed")
class ExportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run(["node", "-e", SCRIPT], cwd=ROOT, capture_output=True, text=True, check=True)
        cls.out = json.loads(res.stdout)

    def test_calendar_is_well_formed(self):
        ics = self.out["ics"]["text"]
        self.assertNotIn("\n", ics.replace("\r\n", ""), "every line ends with CRLF")
        raw = ics.split("\r\n")
        for line in raw:
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)
        lines = []
        for line in raw:  # unfold
            if line.startswith(" ") and lines:
                lines[-1] += line[1:]
            elif line:
                lines.append(line)
        self.assertEqual(lines[0], "BEGIN:VCALENDAR")
        self.assertEqual(lines[-1], "END:VCALENDAR")
        stack, events, uids = [], [], set()
        for line in lines:
            if line.startswith("BEGIN:"):
                stack.append(line[6:])
                if line == "BEGIN:VEVENT":
                    events.append({})
            elif line.startswith("END:"):
                self.assertEqual(stack.pop(), line[4:], "BEGIN and END pair up")
            elif stack and stack[-1] == "VEVENT":
                name = re.split("[;:]", line, maxsplit=1)[0]
                events[-1][name] = line
        self.assertEqual(stack, [])
        self.assertEqual(len(events), self.out["ics"]["events"])
        for ev in events:
            for key in ("UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"):
                self.assertIn(key, ev)
            self.assertRegex(ev["DTSTART"], r"^DTSTART(:\d{8}T\d{6}Z|;VALUE=DATE:\d{8})$")
            uid = ev["UID"]
            self.assertNotIn(uid, uids, "UIDs are unique")
            uids.add(uid)
        deadline = [e for e in events if "CLOSES" in e["SUMMARY"] and "Harbourline" in e["SUMMARY"]][0]
        self.assertEqual(deadline["DTEND"], "DTEND:20261209T090000Z")

    def test_email_drafts_parse_and_decode(self):
        self.assertEqual(len(self.out["eml"]), 3)
        for text in self.out["eml"]:
            msg = email.message_from_string(text, policy=policy.default)
            self.assertEqual(msg["X-Unsent"], "1")
            self.assertTrue(msg["Subject"].startswith("Reference request: "))
            self.assertIn("@example", str(msg["To"]))
            self.assertIn("Thank you again for agreeing", msg.get_content())
        hana = [t for t in self.out["eml"] if "hana" in t.lower()][0]
        self.assertEqual(email.message_from_string(hana, policy=policy.default)["To"].addresses[0].display_name, "Hana Nováková")

    def check_csv(self, text, first, rows):
        self.assertTrue(text.startswith("﻿"), "a byte order mark so Excel reads UTF-8")
        table = list(csv.reader(io.StringIO(text[1:])))
        self.assertEqual(table[0][0], first)
        self.assertEqual(len(table), rows)
        self.assertEqual({len(r) for r in table}, {len(table[0])}, "every row has the same number of columns")
        return table

    def test_csv_files_are_rectangular(self):
        self.check_csv(self.out["tracker"], "Institution", self.out["programmes"] + 1)
        self.check_csv(self.out["tasks"], "Date", self.out["tasksCount"] + 1)
        docs = list(csv.reader(io.StringIO(self.out["documents"][1:])))
        self.check_csv(self.out["documents"], "Document", len(docs))
        self.assertEqual(len(docs[0]), self.out["programmes"] + 1, "one column per programme")

    def test_plan_file_round_trips(self):
        plan = json.loads(self.out["plan"])
        self.assertEqual(plan["app"], "final-call")
        self.assertEqual(len(plan["project"]["programmes"]), 7)

    def test_markdown_checklist(self):
        md = self.out["markdown"]
        self.assertTrue(md.startswith("# Applications at Wednesday 2 December 2026"))
        self.assertEqual(md.count("- [ ] ") + md.count("- [x] "), self.out["tasksCount"])


if __name__ == "__main__":
    unittest.main()
