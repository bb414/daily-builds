# Proof of value

**Turn your staff's AI ideas into a short list of pilots, agree the baseline and the stop-or-scale rule before each one starts, then judge it against them.**

Proof of value is a working tool for the person who has to decide which AI ideas get piloted and whether a pilot earned the right to grow: an AI or innovation lead in a small or mid-sized firm, a consultant running an AI opportunity workshop, a student consulting team assessing a local business, or the owner of a ten-shop chain. It takes the ideas staff submit through a survey, scores them in the open, picks the pilots that fit the people and money you have, writes a one-page charter for each that fixes what will be measured and what counts as success, and then reads the pilot's own time logs and usage export to say scale, extend or stop, with an honest interval and the reasons.

It runs entirely in the browser (one HTML file, offline) and has a Python companion for folders of exports, quarterly reports and the "what would change this decision" questions.

![The first screen: a potting bench by a window, with a seed tray holding a named cell for each of 29 ideas; three have sprouted under yellow labels, one is under a glass cloche and one is in flower](docs/01-first-screen.png)

## Who it is for and the job

AI strategy is often written after the pilots, and pilots stall because nobody agreed up front what a good result would look like: the benefit is "hard to measure", the return is unclear, and the pilot drifts on. This tool makes the team agree three things before anything starts (the baseline to measure, the success criteria, and the rule for stopping, extending or scaling) and then holds the pilot to them.

The first screen is a seed tray with a named cell for every idea, best first. Yellow labels mark the ideas that get planted this round; press any cell to see why it was or was not. The job then comes in four stages, one view each:

1. **Ideas.** Read the survey export, match its columns, tidy every answer, flag near-duplicates and ideas missing what scoring needs.
2. **Scores.** Value from low, likely and high estimates; ease; time to first value; governance flags; a value against effort matrix and a ranked register with a reason for every rank.
3. **Pilots.** An exact search for the best set of pilots within the round's people-weeks, budget and number of pilots, a reason for every idea left out, and a printable charter per pilot with review dates for your calendar.
4. **Evidence.** The time log, mistakes and usage export judged against the agreed rule, the value at scale from what was measured, and a decision log.

## Using it on your own ideas

Open `app/index.html` in any modern browser (double-click it; nothing is installed and nothing is uploaded). It opens on an invented sample; press **Use your own ideas** for an empty project and type your organisation's name in the toolbar (it goes on the charters and the file names).

**What goes in**

- **Your survey export**: the CSV (or TSV) a forms tool or spreadsheet exports. Long question text as headers, ticked answers joined by semicolons, free text with commas, quotes and line breaks, timestamps, a byte order mark, blank rows, extra or reordered questions are all fine, and so are files saved by older spreadsheets (Windows-1252), "Unicode text" (UTF-16) and decimal commas ("12,5"). A project holds up to 5,000 ideas; a bigger file is read up to that point and says how many were left out. Columns are matched by what the header means and what the answers look like, and you can change any match by hand. When no column answers a question that scoring or the governance flags need (the team, how often, how long, whether customers or clients see it, personal data, decisions about people), or a column is empty in every row, the import says so plainly and opens the column chooser; so does a question-like column left unused.
- **A table pasted from a spreadsheet**, with its header row, or **ideas typed in** one at a time during a workshop.
- **Several people's estimates**: download the estimates sheet for your ideas, hand it round, and read the filled-in sheets back. Each range becomes the lowest low to the highest high, the likely figure is the middle one, ease scores are the middle score, and any estimate where people differ by three times or more is listed to talk through.
- **Pilot evidence**: a time log (a date or a phase column such as before, during, pilot or a yes/no "With AI?", and minutes, a duration such as 4:35 or start and finish times, optionally a mistake column), the AI tool's usage export (a date and a user per row, with a count if it has one), and optionally a separate mistakes log. For an idea whose value is extra sales, a daily sales log instead (a date, a site and the sales in pounds, with a pilot or comparison column if other sites are included).

Team names are kept as people typed them. Each team's time is valued at its own hourly rate if you set one, otherwise at the rate for its kind of team ("Bookkeeping" uses the Finance rate), otherwise at the default; the checks list the teams on the default, and any single idea can have its own rate. Near-duplicates are listed to merge, and any two ideas can be merged by hand.

Answers are read the way people write them: "200-300" keeps its range, "50 a week" becomes 217 a month, "monthly" once a month, "2 hours" 120 minutes and "2 days" two working days of 7.5 hours, "rarely" about 1 in 100, "1 in 50" becomes 2 mistakes per 100, "Not sure" about personal data counts as a flag until checked. Every answer that cannot be read is listed with its row and the reason.

**Templates**: the Ideas view gives you the form questions to paste into your own form (so every export comes in clean) and an ideas template CSV; the Evidence view gives a time-log, usage and sales-log template. Copies are in `data/templates/`.

**What you get back**

- the register of ideas, the scored register and the portfolio as CSV (UTF-8 with a byte order mark, so Excel and LibreOffice show pound signs and accents correctly; any cell that a spreadsheet could run as a formula is written as text);
- printable charters (one per page) and the same charters as Markdown to paste;
- an `.ics` calendar with what is still to come: each proposed pilot's baseline start, start and review, and each running pilot's next review (an overdue one is put on today);
- the decision log as CSV;
- a project file (JSON) to reopen next quarter. Saving sets a checkpoint; read the next survey export on top and only the new responses are added, and the app says what changed since the checkpoint (new ideas and where they rank, real rank moves, the plan, decisions and reviews due).

## A worked example (the sample data)

The sample is an invented bakery and confectionery chain, Kettlewick Bakehouse, with ten shops, a bakehouse and a head office. Staff sent in 22 ideas through a survey and 8 more rows came from a messy shop workshop export (byte order mark, UK dates, other column wording and order, extra questions, blank rows, one empty response, "loads" as a number, "last Tuesday" as a date).

- **Reading:** 29 ideas read in July from 19 people in 7 teams; 3 problems in the workshop file reported row by row; 4 near-duplicates found across the two files ("Predict how much bread each shop needs" against "Tomorrow's order from today's leftovers", and three more) and merged, leaving 25.
- **Next quarter:** the project was saved on 14 August when the first charters were agreed. In November the survey's export (which, like most forms tools, holds every response so far) was read on top: its 22 July responses were recognised and skipped, and 4 new ideas added, making 29. The app opens on what changed since that save: the new ideas (the highest, "Fridge temperature log summaries", ranks 6th), the order pilot's decision, the three pilots now proposed for the spring and the email pilot's overdue review. Re-reading the July export adds nothing, including the four rows that were merged into others.
- **Scoring:** "Tomorrow's order from today's leftovers" ranks first (score 73, expected £15,620 a year; likely £14,724, range £5,616 to £29,210), mostly from about 900 staff hours a year. "Allergen questions at the counter" is second (65) but held back by data that lives mostly on paper and needs a governance review because customers would see it.
- **The plan for Spring 2027:** with 16 people-weeks, £6,000 and at most three pilots, and the till upsell prompts pinned in by the operations director, the exact search adds Staff handbook questions and Replying to online reviews (15 people-weeks, £1,300). The till prompts get a sales charter: the bar is £1.68 of extra sales a site a day against a likely £2.36. Thirteen ideas are ruled out because they could not pay back their own scale-up within 12 months even at their likely estimate, one ("Rota builder from footfall", 43 times a month) because timing the 550 tasks it needs would take 55 weeks, longer than the 12 the project allows, and each of the others left out says why (Allergen questions does not fit beside the pinned pilot; Supplier invoice matching would mean dropping two pilots for a lower total).
- **A sales log to try:** `data/example-upsell-sales-log.csv` is an invented daily add-on sales log for the till prompts, from four pilot shops and three comparison shops. Agree the charter, add the log on the Evidence view and the rule says extend: £2.81 a site a day after allowing for the comparison shops (£0.87 to £4.63), against the £1.68 minimum.
- **Before agreeing:** each draft charter is checked in plain English. "Replying to online reviews" needs 138 timings each side to tell its 60% target from its 48% minimum, but at about 90 tasks a month two weeks of baseline gives about 42, so the check says to make the baseline 7 weeks (and to book the governance review, since customers would see the replies). Under the plan, "What a little more would buy" says 4 more people-weeks would swap in Supplier invoice matching for the reviews pilot (+£6,972 a year likely), while £1,000 more budget or a fourth pilot place would change nothing.
- **Two pilots already run:** the order pilot was agreed on 14 August 2026 with a minimum worthwhile saving of 12% and a target of 60%. Its time log (54 timings before, 112 during, two outliers and two unreadable rows left out) shows a 49% saving with a 90% interval of 45% to 53%, adoption of 100% and fewer mistakes: **scale**, logged on 27 October. The customer email pilot shows 17% (3% to 29%) against a 13% minimum, with mistakes looking up: **extend**, and its review is 19 days overdue.

**The student workshop sample.** An invented student consulting team ran a workshop for Marrowby Garden Centre: nine ideas typed into a spreadsheet and pasted in, then four students each filled in the estimates sheet (`data/marrowby-estimates/`). Combining them reads 23 estimates (two entries are reported as unreadable and one row names an idea that is not in the list), and flags one disagreement to talk through: minutes per plant-care question, from 2 (Tom) to 10 (Kacper); the combined range is 2 to 10 with 4 likely. With 8 people-weeks and £2,500 the plan is one pilot, "Plant care answers".

## Screens

| | |
|---|---|
| ![Scores: the value against effort matrix beside the score settings, and the ranked ideas with their likely value and score](docs/02-score-and-rank.png) | ![Pilots: the round's capacity, the people-weeks, budget and pilot meters, the three proposed pilots in blue pots and what a little more would buy](docs/03-pilot-plan.png) |
| **Score and rank.** Every idea on the value and effort matrix, then ranked with its range; the workings open to show ease and the reason. | **The plan.** The exact search's choice within the round, and why each other idea was left out. |
| ![A printable pilot charter: owner and dates, the baseline to measure, the scale, extend and stop rule, and the cost, value and payback](docs/04-pilot-charter.png) | ![Evidence: the agreed rule, the verdict stamp reading Extend, the time saving with its 90% interval against the minimum and target, and every timing before and during](docs/05-evidence-and-verdict.png) |
| **A charter.** Agreed before the pilot starts; printed one to a page. | **The verdict.** The evidence judged against the agreed rule, with an honest interval. |
| ![The import report for the messy workshop export: rows read, problems listed row by row, and the column chooser](docs/06-messy-export-read.png) | ![The first screen on a phone: the title, the buttons and the seed tray](docs/07-phone.png) |
| **A messy export read.** What could not be read, row by row, and every column match open to change. | **On a phone.** Every view works at 390 pixels wide. |

## Why it matters

This build sits on the first of the priority research themes in the brief: **AI adoption and scaling beyond the pilot**. Interviews with senior executives found that strategy often follows the pilots and that unclear ROI, hard-to-measure benefits and long timescales stop pilots scaling. Earlier builds simulated that problem (Pilot purgatory, Missing minutes); this one is the tool a team would actually use to avoid it: the business case is built from the team's own numbers, the bar is set before the result is known, and the evidence is read honestly, including when it is not enough to decide.

## Opening the app and running the companion

- **App:** open `app/index.html`. It works offline, inside a frame and on a phone.
- **Companion:** Python 3.9 or later, standard library only. From the `companion` folder:

```
python -m proofofvalue merge ../data/exports --org "Kettlewick Bakehouse" --merge -o merged
python -m proofofvalue --today 2026-11-28 due ../data/sample-project.json --days 30
python -m proofofvalue --today 2026-11-28 changes ../data/sample-project.json --read ../data/kettlewick-ideas-november.csv
python -m proofofvalue plan ../data/sample-project.json -o plan
python -m proofofvalue judge ../data/sample-project.json --pilot I19
python -m proofofvalue --today 2026-11-28 report ../data/sample-project.json -o report.html
python -m proofofvalue sensitivity ../data/sample-project.json -o sensitivity.csv
python -m proofofvalue logs ../data/timelogs --project ../data/sample-project.json -o logs.csv
python -m proofofvalue workshop ../data/marrowby-estimates --project ../data/marrowby-project.json -o workshop
```

`due` exits with code 3 when a review is overdue, so it can run as a weekly job. No command changes the project file you give it unless you ask: `changes --save` and `judge --save` write it back, `-o FILE` writes a copy, and `judge --decide extend --by NAME` logs a decision into it (going against the agreed rule needs `--note`).

## Tests

```
node --test tests/*.test.js                 # the browser model, loaded from app/index.html
python -m unittest discover -s tests        # Python model, companion, agreement with the browser, the app in Chromium, repository checks
```

The agreement tests run the browser model in Node and the Python package on the same inputs (the sample, an invented housing co-operative's forms export with month-first dates, its timesheet and its usage export, 60 seeded random projects with messy exports, pilots and evidence, awkward answers and dates, damaged project files, empty, malformed and oddly formatted files, a full tray of 5,000 ideas and an idea sent in by thousands of people) and require identical results and byte-identical files. Both versions were also checked by hand on 50,000-row idea exports, time logs, usage exports and sales logs. The browser tests need Playwright for Python and skip cleanly without it; the agreement tests skip without Node.

## Which language does what

| Part | Language | Lines (roughly) |
|---|---|---|
| Model: reading, checks, scoring, portfolio search, charters, evidence, files (`src/model.js`) | JavaScript | 2,880 |
| Interface: views, the hand-drawn bench, charts, uploads and downloads (`src/ui.js`, `src/style.css`, `src/shell.html`) | JavaScript, CSS, HTML | 2,290 |
| The same model, mirrored (`companion/proofofvalue/model.py`) | Python | 3,980 |
| Companion jobs: folder merge, reviews due, report, sensitivity, time-log folders, workshop sheets, command line | Python | 900 |
| Tests | JavaScript, Python | 2,410 |
| Sample generator and app builder (`tools/`) | Python | 580 |

`tools/build_app.py` assembles `app/index.html` from `src/` (fonts embedded as base64, the sample data included); `--check` fails if the built file is out of date.

## How it works

- **Columns** are matched by scoring each header against phrases for each question ("how many times", "minutes", "go wrong", "who owns") and by the shape of the answers (emails, dates). Answers are normalised into three-point estimates held in whole units: tasks a month, tenths of a minute, percentages, mistakes per thousand and pence.
- **Value** for the low, likely and high cases is time saved times the team's loaded hourly cost, plus mistakes avoided times their cost, plus any extra sales at the profit margin; the expected value is (low + 4 x likely + high) / 6. **Ease** is four 1 to 5 scores (data, systems, skills, change) worked out from the answers and editable. **Speed** counts set-up, the pilot and any governance review. The score weights the three (50/30/20 by default).
- **The plan** is an exact branch-and-bound search over every combination that fits. Pilots already agreed for the round (starting on or after its start date) use up its people-weeks, budget and places first. An idea is only eligible if its likely saving clears its own minimum worthwhile result and the timings it needs can be gathered within the longest baseline the project allows (12 weeks by default).
- **The minimum worthwhile result** is the time saving at which scaling up pays back its own cost and running costs within the payback limit. The number of timings asked for is enough to show the saving clears it if it is near the target.
- **The verdict** compares a 90% interval for the saving (a bootstrap with a seeded random number generator, mirrored exactly in Python) with the minimum: scale if the whole interval clears it and adoption and mistakes are within the agreed limits, stop if it is all below, otherwise extend once.
- **Sales pilots** are set and judged in extra sales a site a day. The minimum is the gain at which, at the project's margin (50% by default), scaling up pays back; with comparison sites in the log the gain is a difference in differences (the pilot sites' change less the others'), bootstrapped the same way.

## Limitations

- The estimates are only as good as the people giving them. The tool makes them visible, comparable and checkable later; it does not make them right.
- A before-and-after pilot cannot rule out other changes in the same weeks (the season, a new menu, a keen manager). The charter asks for timings across people, sites and days to limit this.
- A sales pilot without comparison sites credits the season to the tool; the verdict says so. Extra sales count at one margin set for the whole project.
- Governance flags (personal data, customers see it, decisions about people) are prompts to check, not a classification under any law and not legal advice.
- A project holds up to 5,000 ideas so the page stays quick; the portfolio search looks at the 60 best-scoring eligible ideas. Evidence files of 50,000 rows are fine.
- Volumes are whole tasks a month, so a task done less than once a month ("4 a year") is reported rather than valued; a date such as 3/4/2027 is read day first unless other dates in the same column show the file is month first.
- A duration such as "0:45" is read as minutes and seconds unless the column header says hours; a log that mixes "1:05:00" and "0:45" in one column should say which it means.
- The payback shown on a charter counts the pilot as well as the scale-up, so it is longer than the payback limit used for the minimum worthwhile result, which counts only the cost still to come when the pilot ends.

## What could come next

- Read an Excel workbook (.xlsx) directly instead of asking for a CSV export, and merge all copies of a popular idea in one step.
- Track the value actually delivered after scaling, so next year's estimates can be checked against this year's results.
