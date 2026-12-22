# Paid right

**Checks every line of a student's or young worker's payslips against HMRC's own rules, sets their shifts against the hours they were paid, and works out whether their tax code will take too much by April, then writes the messages to send.**

Most people never check a payslip. Students and young workers with part-time jobs are the ones who most need to: they often have two jobs, irregular hours, weekly pay, a new employer every few months and a tax code they did not choose. The mistakes are familiar. A second job taxes every pound at 20% (code BR) while the tax-free allowance sits unused in the first. An emergency code runs on a month 1 basis for months. A shift is missing from the hours paid. Nobody mentions holiday pay. A deduction appears with no explanation.

Paid right does the checking from the files you already have. It reads your payslips (text copied out of a PDF, a payroll portal's export, or the spreadsheet you keep), works out what each line should be the way payroll software does, sets your shifts (a rota app's timesheet, your phone calendar, or rota lines you paste) against the hours on each payslip, and carries the tax year forward to 5 April across every job. Then it writes the messages: to payroll, to HMRC and, if a student loan was taken while you are still studying, to the Student Loans Company.

There are two versions, built on the same rules and tested against each other:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Everything you load is read on the page and never leaves your device.
- **The Python companion** (`companion/`): the same checks from the command line, plus whole folders of payslips including PDFs, a payday routine for a saved check, HMRC-style tax tables for any code, merging checks from two devices, a forecast of the next payslip, a folder of ready-to-send message files and a whole-history HTML report. Standard library only.

![The first screen: green-bar listing paper with tractor-feed holes coming out of a dark printer. It asks "Is your pay right?" and answers "No:" with £692.93 in very large red figures, too much tax by 5 April, and why. Beside it is the run summary with its totals ruled off and a red ACTION NEEDED stamp](docs/01-first-screen.png)

## Who it is for

Anyone paid through PAYE who wants to know their pay is right, and in particular:

- students and young workers with one or two part-time jobs, paid weekly or monthly, often by the hour;
- anyone starting a new job, on an emergency code, or with a code that looks odd;
- people on irregular hours who want to know what holiday they have built up;
- anyone helping someone else check theirs (a parent, a mentor, a society running a money skills session).

The job comes round every payday: load the new payslip, see whether every line adds up, and act on anything that does not. Save the check and open it again next payday.

## Use it on your own payslips

Open `app/index.html` and press **Check your own payslips**. Drop files on the slot, or paste or type. Your own files replace the sample.

| What | Where it usually comes from | What it reads |
|------|------------------------------|---------------|
| **Payslip text** | Open the payslip PDF, select all, copy, paste (or save it as a `.txt` file) | Labels in any order and layout: "Tax code", "NI letter", "Pay date", "Tax period: Month 8", "Basic hours 52.00 11.40 592.80", "PAYE tax", "Student loan", "Taxable pay to date", year-to-date columns, header rows with values on the line below (even with extra columns such as a payroll number), period dates such as "16 Oct 2026 to 15 Nov 2026", refunds shown as minus figures. The tax week or month is worked out from the pay date, with a note when the payslip prints a different one. A National Insurance number is noticed and ignored; it is never kept. |
| **Payslip tables** | A payroll portal's export, or your own spreadsheet saved as CSV or TSV | One row per payslip, or one row per payslip line (description and amount). Column names do not have to match; title rows, blank rows, totals rows, `£` signs, commas inside quotes, a byte order mark, UK, ISO and US dates and Excel date numbers are handled. Unreadable rows are listed with the reason, columns it does not use are named, duplicates are skipped, and if the columns cannot be guessed you pick what each one holds. |
| **Shifts** | A rota or clocking app's timesheet export (CSV), your phone calendar (`.ics`), or rota lines you paste such as `Fri 20 Nov 18:00-00:30 (30 min break)` | Dates, start and end times (including overnight shifts and times like `6pm` or `9-5pm`), breaks in minutes or hours ("30 min break", "(1 hr break)", "break 45"), total hours, and the employer or place so shifts land in the right job. Declined or cancelled shifts and personal calendar entries are left out. |
| **Earlier jobs** | A P45 from a job you left this tax year | "Total pay to date" and "Total tax to date", typed on the Tax year step. |
| **Saved checks** | A `.json` file saved from Paid right | Everything you loaded and changed, to carry on next payday. |

Templates are on the Payslips step and in `samples/templates/`. Tell it a little about yourself (date of birth for the minimum wage band, where you live for Scottish rates, whether you are studying, your loan plan) and about each job (pay frequency, code, NI letter, hourly rate, pension, how pay periods line up with paydays, and when your holiday year starts). Every setting starts at a sensible default; without a date of birth, the minimum wage check uses the lowest rate and says when your age would make a difference.

### What you get back

- **Check, line by line:** each payslip line (pay, income tax, National Insurance, student and postgraduate loan, pension, other deductions, take-home pay) against what it should be, with the working, and when something differs, the likely reason (for example "matches your code on a month 1 basis" or "matches code BR").
- **Hours:** hours worked against hours paid for each pay period, pay per hour against the minimum wage for your age, money owed for missing hours, your holiday built up, taken and left with the days left to take it, and what your next payslip from each job should say.
- **Tax year:** tax so far and by 5 April in every job against the tax you actually owe, how much of your allowance each code uses, the codes to ask HMRC for, and what you would be owed if you stopped working now.
- **Take away:** a message for each payroll team (with the shifts and working behind each point, plus a short version for WhatsApp, Teams or a staff app), the text for HMRC, a Student Loans Company refund request, `.eml` email drafts, a printable message pack, the payslip record and every check as CSV, payday and deadline reminders as an `.ics` calendar, and the saved check.

## Worked example

The sample is an invented student, Jordan, aged 20, with two jobs: lifeguarding at the Fernside Leisure Centre (monthly, code 1257L, payslips copied out of PDFs) and bar work at the Northgate Tap Room (weekly since September, code BR because the starter checklist said "I have another job", payslips from the payroll portal's CSV export). Shifts come from the bar's rota app and from Jordan's phone calendar. Everything is invented and made by `samples/make_samples.py`.

On those 22 payslips and 73 shifts, Paid right finds:

- **Every payslip adds up line by line**, including September's tax refund of £132.20: in July and August the leisure centre ran 1257L on a month 1 basis, took £59.20 and £73.00, and gave it back when the code went back to cumulative.
- **3.5 hours unpaid, £40.25:** in the week of 9 to 15 November the bar's timesheet shows 16.5 hours but the payslip paid 13. Until it is paid, pay for that week works out at £9.06 an hour, below the £10.85 minimum wage for an 18 to 20 year old.
- **£692.93 too much tax by April:** on £15,873.36 expected for the year, the tax due is £660.67, but at this rate the codes will take £1,353.60, because the bar taxes every pound at 20% while about £3,465 of allowance goes unused at the leisure centre. The codes to ask HMRC for are **931L** at the leisure centre and **326L** at the bar. If Jordan stopped working now, about £645.20 would be owed back.
- **Holiday:** about 33.5 hours (about £385) built up at the bar with none on any payslip, and only 19 days of the holiday year left; about 62.8 hours (about £715) at the leisure centre, whose holiday year runs to 31 March.
- **Questions to ask:** a £12.40 "Staff tab" deduction, how holiday is recorded, and (optionally) how to join the workplace pension.
- **Next payslips:** about £105.85 take-home from the bar on 18 December (so far) and about £342.00 from the leisure centre on 24 December (its usual payday, the 25th, is Christmas Day).

![Your payslips: the input box to drop files on, what was read from each file, the two jobs and every payslip with its result](docs/02-payslips.png)

![Line by line: the July payslip on 1257L M1, with the income tax working opened, the code explained and where each figure came from](docs/03-check.png)

![Hours worked, hours paid: £40.25 missing, worked and paid hours for each week at the bar, the short week opened with its shifts, and the holiday left](docs/04-hours.png)

![The tax year: the tax the codes will take less the tax owed, £692.93 too much by 5 April, each job's pay against the allowance its code gives, the year by job with totals and the codes to ask HMRC for](docs/05-tax-year.png)

![Take away: the message for HMRC, the questions for the bar's payroll with the short chat version, and the files to keep](docs/06-take-away.png)

![On a phone: the first screen](docs/07-phone-first-screen.png)

![On a phone: the tax year](docs/08-phone-tax-year.png)

## How it looks

The app is laid out as a continuous computer printout, on green and white listing paper that comes out of a dark printer casing, with tractor-feed holes down both edges and tear lines between sections. The first sheet asks one question, "Is your pay right?", and answers it with the amount in very large figures, then says why. The green bars are kept to that sheet and to the tables, where they follow the rows; running text sits on plain paper in ordinary upper and lower case, so the monospace stays comfortable to read. Figures sit in fixed-width columns with dot leaders, totals are ruled off with `-----` and `=====`, and anything that needs looking at is flagged with a red `**` or a red ink stamp. The main action is a solid green button, other options are printed in brackets, form fields are underlined blanks and tick boxes print as `[X]`. Nothing is hidden while it moves: the stamp comes down once, the printer's feed wheels turn as you scroll and each step feeds up a few lines, and all of it is off when reduced motion is asked for.

Everything is set in **IBM Plex Mono** by IBM Corp., licensed under the SIL Open Font License 1.1 (`src/fonts/OFL-IBM-Plex-Mono.txt`). The Latin subsets come from Fontsource and are embedded in the page as woff2, so nothing is fetched from the network.

## Why it matters

This sits in **AI in consumer fintech and digital financial literacy**. Payslips are the first financial document most young people get, and the PAYE system behind them (cumulative codes, week 1 and month 1 bases, two jobs sharing one allowance, NI worked out each payday on its own) is hard to follow from the payslip alone. A tool that shows its working, line by line, teaches as it checks: the point is that someone ends up understanding their own pay well enough to ask the right question, not that they hand the judgement to a machine. It also turns a vague worry ("I think I'm paying too much tax") into a message with figures in it, which is what gets mistakes fixed.

## Open the app and run the companion

**The app.** Download the branch (on GitHub: Code, Download ZIP), unzip it and double-click `app/index.html`. It opens in your browser with the sample loaded and works offline. Nothing is uploaded; a check can be saved as a file, and the browser also keeps your last check if it is allowed to.

**The companion.** It needs only Python 3.11 or later. From the folder you unzipped:

```bash
python companion/paid_right.py check samples/payslips samples/shifts --setup samples/jordan-setup.json
python companion/paid_right.py check my-payslips/ --html report.html --ledger payslips.csv --save check.json
python companion/paid_right.py payday check.json new-payslip.pdf --save check.json
python companion/paid_right.py next my-payslips/ my-shifts/
python companion/paid_right.py letters my-payslips/ my-shifts/ -o messages/
python companion/paid_right.py tables 1257L --freq weekly --pay 250
python companion/paid_right.py merge phone.json laptop.json -o check.json
python companion/paid_right.py report my-payslips/ -o history.html
python companion/paid_right.py pdf payslip.pdf
```

Exit codes are 0 when nothing needs raising, 1 when something does and 2 for a usage or reading error, so `payday` can run from a weekly scheduled job. `companion/README.md` has every command with example output.

## Which language does what

| Part | Language | Lines (roughly) | What it does |
|------|----------|-----------------|--------------|
| Browser app (`src/`, built into `app/index.html`) | HTML, CSS, JavaScript | 4,300: model 2,460, views 600, interface 540, styles 580, page 90 | The whole job on one page: reading files, the checks, hours, the year, messages and files to take away |
| Companion (`companion/`) | Python (standard library) | 6,300 | The same model, line for line, plus PDF payslips, folders, the payday routine, tax tables, merging, the next-payslip forecast, message files and the whole-history report |
| Tests (`tests/`) | JavaScript and Python | 2,650: 790 JavaScript, 1,860 Python | Rules, readers, the sample, both versions agreeing, the command line and the app in a real browser |
| Build and samples (`tools/`, `samples/`) | JavaScript and Python | 650 | Building the single file, the README screenshots and the seeded sample files |

## How it works

- **Rates.** The model carries the 2024 to 2025, 2025 to 2026 and 2026 to 2027 figures from GOV.UK's *Rates and thresholds for employers*: the personal allowance and bands (with the Scottish bands from gov.scot), Class 1 NI thresholds and rates for every category letter, student loan plans 1, 2, 4 and 5 and the postgraduate loan, the automatic enrolment thresholds and the minimum wage from April 2024 to April 2027.
- **Income tax** follows HMRC's *Specification for PAYE tax table routines*: the tax-free pay for a code (its value for each 500 of the code plus the remainder, rounded up to the penny, so 1257L gives £1,048.26 a month), cumulative taxable pay rounded down to the pound, band limits pro rata to the period, tax rounded down to the penny, the 50% overriding limit, week 1 and month 1 bases, week 53, and BR, D0, D1, NT, 0T, K, Scottish and Welsh codes. Each payslip is checked against its own earlier payslips or its year-to-date figures, so one mistake does not throw every later payslip.
- **NI, loans and pension** are worked out per payday as payroll does: NI per pay period with half a penny rounding down, loans at 9% or 6% above the period threshold rounded down to the pound, pension on qualifying earnings, all pay or basic pay, under net pay, relief at source or salary sacrifice.
- **Likely reasons.** When a line differs, the model tries the usual explanations (the code on a different basis, the emergency code, BR, 0T, D0, Scottish rates, the next or previous period, other NI letters, frequencies and years, other loan plans, other pension rates) and names the first one that reproduces the figure on the payslip.
- **Hours** are matched to each payslip's pay period (from the dates on it, or from the job's pay pattern), and pay for minimum wage purposes counts basic pay and overtime at the basic rate, less deductions for things needed for the job. Holiday for irregular hours builds up at 12.07% of hours worked in the holiday year.
- **Paydays** follow each employer's pattern (a day of the month, the last Friday or the last working day) and move to the working day before a weekend or a bank holiday in England and Wales (GOV.UK's published dates, built in to the end of 2029), for the next-payslip forecast, the reminders and the year.
- **The year** carries each job forward to 5 April at its recent average pay (editable) on its current code, and sets the total against the year's tax on all the income. When the allowance is in the wrong place, it suggests a split that gives each job about what it will earn.
- **Both versions agree:** `tests/test_parity.py` runs the browser app's model in Node.js and the Python port on the same files (the sample and a set of awkward cases) and requires identical results, down to the CSV, calendar and message text.

## Tests

```bash
node tools/build.js                                   # rebuild app/index.html from src/
node --test tests/test_*.js                           # rules, readers, the sample, files, the views
python -m unittest discover -s tests -p "test_*.py"   # companion, parity, and the app in Chromium
```

The browser tests (`tests/test_ui.py`) need Playwright for Python with Chromium and are skipped without it; the parity test is skipped without Node.js.

## Limitations

- It is not tax or legal advice. It checks a payslip the way payroll software works it out; HMRC, your employer and Acas have the final word.
- Rates are included for 2024 to 2025, 2025 to 2026 and 2026 to 2027 only; payslips from other years are kept but not checked.
- It does not cover company directors' annual NI, taxable benefits in kind, statutory sick, maternity or paternity pay rules, tips through a tronc scheme, or the accommodation offset, and it cannot tell whether a deduction was agreed in writing.
- The year forecast assumes your recent pay carries on; change the expected pay for each job if it will not.
- The browser app reads text, not PDF files: copy the text out of a PDF payslip, or use the companion, which reads ordinary text-based payroll PDFs (not scanned images).
- The minimum wage check is per pay period and simplified (for example, it does not handle salaried hours or time spent travelling between jobs).

## What could come next

- A P60 check at the end of the tax year, setting each employer's P60 against the payslips and the year's figures.
- Reading the HMRC app's "employment income" summary, to compare what HMRC thinks you earned with your payslips.
