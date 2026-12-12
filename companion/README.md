# Paid right companion

The Paid right browser app checks payslips one session at a time. The companion
is the same checker for the command line, so you can:

- check a whole folder of payslips, timesheets and calendars in one go, and get
  a result you can act on (or script) from the exit code;
- read **PDF payslips** directly, instead of copying their text out by hand;
- run a **weekly or monthly payday routine** from cron or Task Scheduler that
  adds the new payslip to your saved check and tells you if anything is wrong;
- print **HMRC's tax tables** for any code, to check a payslip with a calculator;
- **merge** two saved checks (say, one kept on your phone and one on a laptop);
- write a **whole-history report** covering every tax year in your files, with
  the deadline for claiming back overpaid tax in each.
- **forecast the next payslip** from each job, from the shifts not paid yet;
- write **every message as a file**: an email draft and a short chat version for
  each payroll team, and the text for HMRC.

It gives the same answers as the browser app, figure for figure and word for
word: it is a line-by-line port of the app's model (`src/model.js`), and
`tests/test_parity.py` checks the two against each other. Checks saved by the
browser app open in the companion, and checks saved by the companion open in
the browser app.

It needs only **Python 3.11 or later**. There is nothing to install and it never
uses the network: your payslips stay on your computer.

## Commands

Run every command from the repository root. The examples use the invented
sample in `samples/` (Jordan, a student with two jobs).

### check: read everything and check it

```
python companion/paid_right.py check samples/payslips samples/shifts --setup samples/jordan-setup.json
```

```
Paid right: check as of 12 Dec 2026
Jordan Ellery: 2 jobs, 22 payslips, 73 shifts.

Files read
  fernside-2026-04.txt                 payslip text   1 payslip added
  ...
  northgate-timesheet.csv              timesheet      50 shifts added
      row 50: Shift marked "Declined": skipped.
...
Hours worked but not paid
  Northgate Tap Room, 9 Nov to 15 Nov 2026 (paid 20 Nov 2026): worked 16.5 h, paid for 13 h, 3.5 h short, about £40.25.
  Total: 3.5 h, about £40.25.

Tax year 2026 to 2027 (as of 12 Dec 2026)
  So far: taxable pay £9,746.80, tax taken £645.20; tax due on that pay £0.00.
  ! At this rate about £692.93 too much tax will be taken by 5 April. Ask HMRC to split your allowance: ...
  Suggested codes: Fernside Leisure Centre 931L, Northgate Tap Room 326L.

To do
  1. Ask HMRC to correct your tax code (about £692.93)
  2. Ask Northgate Tap Room payroll (about £40.25)
  ...
Result: something needs raising (see To do).
```

Give it files or folders (folders are read through, subfolders included, in
name order). It reads payslip text (`.txt`), PDF payslips (`.pdf`), payslip and
timesheet tables (`.csv`, `.tsv`), calendars (`.ics`) and saved checks
(`.json`). Other files in a folder are listed and left alone.

The setup file names you and your jobs (see `samples/jordan-setup.json`). It is
optional: without one, jobs are made from the employer names in the files, and
a setup file found among the inputs is used. With `--as-of` you choose the date
the check is made as of (the default is the setup's date, or today). The browser
app opens a setup file too, as a check with no payslips yet.

If a payslip table's columns cannot be guessed, name them in the setup file
under `columns`, by file name, one entry per column in order (`null` for a
column to leave out):

```json
"columns": { "my-payslips.csv": ["payDate", null, "gross", "tax", "ni", "net"] }
```

The keys are the ones the app's column picker offers: `payDate`, `employer`,
`period`, `periodEnd`, `code`, `niLetter`, `hours`, `rate`, `basic`, `gross`,
`tax`, `ni`, `sl`, `pension`, `otherDed`, `net`, `ytdTaxable`, `ytdTax` and
more (see `COLS` in `paidright/payslips.py`).

To keep the results, add any of:

| Option | Writes |
| --- | --- |
| `--html report.html` | the whole-history report (see `report` below) |
| `--csv checks.csv` | every check with its working, one row per line of each payslip |
| `--ledger ledger.csv` | the payslip record, one row per payslip |
| `--ics reminders.ics` | calendar reminders: paydays, minimum wage rises, the end of the tax year |
| `--save check.json` | the whole check, which the browser app opens too |

### payday: add this week's or month's files to a saved check

Say you saved a check in October, before November's leisure centre payslip
arrived:

```
python companion/paid_right.py check samples/payslips/fernside-2026-0*.txt samples/payslips/fernside-2026-10.txt --setup samples/jordan-setup.json --save check.json
```

When the November payslip comes, add it:

```
python companion/paid_right.py payday check.json samples/payslips/fernside-2026-11.txt --save check.json
```

```
Paid right: payday check as of 12 Dec 2026

Files read
  fernside-2026-11.txt                 payslip text   1 payslip added

Fernside Leisure Centre, paid 25 Nov 2026 (M8): Matches
  Pay lines: payslip £570.00, expected £570.00. Matches
      Each pay line adds up (hours × rate where both are shown).
  Income tax: payslip £0.00, expected £0.00. Matches
      Taxable pay since 6 April: £5,950.80 before this payday + £570.00 now = £6,520.80.
      Tax-free pay to date: 8 × £1,048.26 = £8,386.08 (code 1257, worked out as HMRC's tables do).
  ...
Tax year 2026 to 2027 (as of 12 Dec 2026)
  So far: taxable pay £6,520.80, tax taken £0.00; tax due on that pay £0.00.
  ...
Result: nothing needs raising.
```

Only the payslips that are new to the check are shown, line by line with the
working, followed by the updated position for the tax year. Anything already in
the check is skipped, so you can point it at the same download folder every
week. `--save` writes the check back (it can be the same file).

### tables: HMRC's tax tables for a code

```
python companion/paid_right.py tables 1257L --pay 3000
```

```
Tax code 1257L, monthly pay, 2026 to 2027, cumulative
1257L: about £12,570 a year tax-free in this job (the standard personal allowance).
Tax-free pay for one month: £1,048.26 (code 257 in Tables A: £214.92, plus 2 × £416.67 for each 500 of the code).

Period  Month     Free pay to date    Pay to date   Tax to date  Tax this period
     1      1            £1,048.26      £3,000.00       £390.20          £390.20
     2      2            £2,096.52      £6,000.00       £780.60          £390.40
...
Total tax for the year on £3,000.00 a month: £4,684.00 on £36,000.00.
```

Without `--pay` it prints the tax-free pay (or, for a K code, the extra taxable
pay) for each period, as HMRC's Tables A do. Use `--freq weekly`,
`fortnightly`, `fourweekly` or `monthly`, and `--year 2024-25`, `2025-26` or
`2026-27`. Codes can be written as they appear on a payslip: `S1257L`, `K475`,
`BR`, `D0`, `NT`, `"1257L M1"`.

### next: what the next payslip should say

```
python companion/paid_right.py next samples/payslips samples/shifts --setup samples/jordan-setup.json
```

```
Next payslips
  Fernside Leisure Centre, paid about Thu 24 Dec 2026 for 16 Nov to 15 Dec: about £342.00 take-home
    gross £342.00, tax £0.00 (1257L), NI £0.00.
    30 h from 5 shifts at £11.40 an hour. Premiums, tips and holiday pay are not included.
    The pay period runs to 15 Dec 2026, so shifts still to come will add to this.
  Northgate Tap Room, paid about Fri 18 Dec 2026 for 7 Dec to 13 Dec: about £105.85 take-home
    gross £132.25, tax £26.40 (BR), NI £0.00.
    11.5 h from 2 shifts at £11.50 an hour. Premiums, tips and holiday pay are not included.
    The pay period runs to 13 Dec 2026, so shifts still to come will add to this.
```

The forecast uses the shifts in the next pay period, the job's hourly rate and
the current tax code carried on from the year so far. With no shifts loaded it
uses your recent average pay.

### letters: every message as a file

```
python companion/paid_right.py letters samples/payslips samples/shifts --setup samples/jordan-setup.json -o messages
```

```
Wrote 3 files to messages:
  hmrc.txt
  payroll-northgate-tap-room.eml
  payroll-northgate-tap-room-short.txt
Open the .eml files in your mail app to send them; paste the -short.txt ones into WhatsApp, Teams or your staff app; use hmrc.txt in the HMRC app or when you call.
```

Each payroll message comes as an `.eml` draft (open it in your mail app, add the
address and send) with the shifts and working behind each point, and a
`-short.txt` version to paste into WhatsApp, Teams or a staff app.

### merge: combine two saved checks

```
python companion/paid_right.py merge phone.json laptop.json -o check.json
```

```
Keeping the settings of laptop.json (as of 12 Dec 2026), the newer check, and adding what phone.json has that it does not.
  Payslips added: 7 (Fernside Leisure Centre 7); 15 already there.
  Shifts added: 23; 50 already there.
Saved 22 payslips, 73 shifts and 2 jobs to check.json.
```

Jobs are matched by name, payslips and shifts are de-duplicated the way the
browser app does it, and the settings come from the newer check.

### report: the whole history as one page

```
python companion/paid_right.py report samples/payslips samples/shifts --setup samples/jordan-setup.json -o history.html
```

```
Wrote history.html: 22 payslips in 1 tax year (2026 to 2027).
```

The report covers every tax year in the files (2024 to 2025, 2025 to 2026 and
2026 to 2027 are supported): for each year, the jobs, every payslip with its
result and working, hours worked against hours paid, the year position, and the
last date for claiming back overpaid tax (HMRC accepts claims for four years
after the year ends, so for 2024 to 2025 the deadline is 5 April 2029). It ends
with the messages to send to payroll, HMRC or the Student Loans Company. The
page is self-contained: it loads nothing from the internet, so it can be kept,
printed or emailed as it is.

### pdf: the text inside a PDF payslip

```
python companion/paid_right.py pdf samples/pdf/fernside-2026-11.pdf
```

```
FERNSIDE LEISURE CENTRE
Payslip
...
Tax Code        NI Letter           Pay Date         Tax Period
1257L       A     25/11/2026          Month 8
```

Use this to see what the companion reads from a PDF, or to paste the text into
the browser app. The reader handles the text-based PDFs payroll software
produces. It cannot read scanned payslips (pictures of text) or password-protected
files, and says so; for those, copy the figures into
`samples/templates/payslips-template.csv`.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Everything was read and nothing needs raising. |
| 1 | Something differs, is missing or needs asking (see the To do list). |
| 2 | A usage error, or a file could not be read (missing, the wrong kind, a scanned PDF). |

`tables`, `merge`, `report` and `pdf` return 0 when they succeed and 2 when they
cannot.

## Running it every payday

Keep your saved check and a folder for new payslips and timesheets, for
example `~/payslips/check.json` and `~/payslips/inbox`. Each run adds anything
new from the folder and skips what it has seen before.

On Linux or macOS, add a line like this with `crontab -e` (every Friday at
6.40pm):

```
40 18 * * 5 cd ~/paid-right && python3 companion/paid_right.py payday ~/payslips/check.json ~/payslips/inbox --save ~/payslips/check.json > ~/payslips/payday.txt 2>&1 || mail -s "Paid right: check your payslip" you@example.com < ~/payslips/payday.txt
```

The `||` part only runs when the exit code is not 0, so you hear from it only
when something needs raising or a file could not be read.

On Windows, create a weekly task in Task Scheduler from a command prompt:

```
schtasks /create /tn "Paid right payday" /sc weekly /d FRI /st 18:40 /tr "py C:\paid-right\companion\paid_right.py payday C:\Payslips\check.json C:\Payslips\inbox --save C:\Payslips\check.json"
```

For a monthly payslip, use `/sc monthly /d 28` (or `0 18 28 * *` in cron) a
few days after payday.

## Tests

```
python -m unittest discover -s tests -p "test_*.py"
```

`tests/test_companion.py` tests the port, the PDF reader and every command.
`tests/test_parity.py` runs the browser app's model with Node.js
(`tests/parity_dump.js`) on the sample and on a set of awkward inputs, and checks
that the companion gives identical results; it is skipped when Node.js is not
installed. `samples/make_pdf_sample.py` makes the sample PDF.
