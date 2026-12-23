# What moved

**Get your weekly pipeline review ready from this week's and last week's CRM exports: what moved, which deals need a word, the forecast against target, and a pack to send.**

Every Monday, someone running a sales team (or a founder, or a society's sponsorship lead) sits down before the pipeline meeting and tries to answer four questions from a CRM that has changed since last week. What moved? Which deals slipped, and which were quietly pushed for the third time? Which records are out of date? Will we hit the number? It is usually done by eye, from two spreadsheets side by side, and the same deals slip through every week.

What moved does that job from the files you already have. Drop in last week's export and this week's, and it:

- builds the **bridge** for the quarter (or any window): start, new, pulled in, back in, value up and down, pushed out, won, lost and gone, adding up to this week's figure to the penny, with every deal behind every bar;
- runs **deal checks** on this week's export (close dates that have passed, deals pushed again and again, stuck in a stage, gone quiet, no next step, possible duplicates, commit deals at risk, value swings, deals that went backwards or vanished), each with the question to ask its owner;
- rolls up the **forecast** by person against target (won, commit, best case, pipeline, weighted, gap and coverage), what changed since last week, and each person's record of closing deals on the dates they gave;
- checks whether what the **last review agreed** (a new close date, a next step) actually reached the CRM;
- hands back a **review pack**: a printable pack, a summary to paste into Slack or Teams, a note and an email draft for each person, CSVs of the working, a calendar of dates to watch, a CRM update file with the changes agreed in the meeting, and a review file to reopen next week.

There are two versions, built on the same model and tested against each other:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Your exports are read on the page and never uploaded.
- **The Python companion** (`companion/whatmoved`): the same comparison from the command line, plus jobs the browser cannot do as well: a season of weekly exports in one go with each stage's real win rate and a back-test of your forecast, rebuilding weekly snapshots from a CRM's field-history report, merging exports from several CRMs, and a Monday command for a scheduled job. Standard library only.

![The first screen, laid out like a spreadsheet: £192,500 pushed into next year fills one large yellow cell, the formula bar shows how it adds up, and the start, end, gap to target and coverage sit beside it](docs/01-first-screen.png)

### How it looks

The app is laid out like a generic spreadsheet application. A light grey toolbar holds **Compare your own exports**, Open and Save. Under it, the formula bar shows the "formula" behind whichever figure is selected: click or tab to any total, bridge bar or forecast figure and it shows how the number was worked out (`=411750+20750+750-4750-192500-67000-12000` for the end of the bridge, `=157000/129500` for coverage) with a plain note beside it. Column letters stay frozen at the top, row numbers run down the side, and each part of the review is a range of merged cells on the grid. Deals that moved are coloured with conditional formatting (yellow for pushed out, green for won, red for lost, blue for what came in, grey for gone or cut), and the five steps are sheet tabs along the bottom, with a status bar showing the selected figure. The first sheet opens on one very large merged cell: the biggest change of the week, what happened to it and how many deals it covers. On a phone the column letters and row numbers go, the five sheets stay in reach along the bottom, wide tables become a labelled block per person, and the formula slides up when you tap a figure.

Cells are set in [Inter](https://github.com/rsms/inter) and formulas in [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), both under the SIL Open Font License 1.1 (licence texts in [`src/fonts`](src/fonts)), embedded in the page so it works offline.

## Who it's for

- **Sales managers and team leads** who run a weekly pipeline or forecast call and want it prepared in ten minutes instead of an hour.
- **Founders and small business owners** with a few people selling, whose CRM is HubSpot's free tier, Pipedrive, Zoho or a Google Sheet.
- **Sales operations and consultants** asked to review someone else's pipeline and produce something defensible.
- **Student society committees** with a sponsorship tracker: the same questions (who said yes, who went quiet, what is still likely this term) on a shared spreadsheet.

## Using it on your own data

### What you put in

| What | Typical source | Layouts it reads |
|------|----------------|------------------|
| **Deal exports, one per week** | HubSpot deals export, a Salesforce opportunity report, Pipedrive, Zoho or Dynamics exports, monday.com boards, a Google Sheets or Excel tracker | CSV (comma, semicolon or tab separated, with or without a byte order mark), TSV, pasted tables and Excel `.xlsx` (each sheet with anything in it is read). Column names do not have to match: Deal Name, Opportunity Name, Title, Deal - Title or Company all work, and you can pick the column yourself under Columns. |
| **Targets** (optional) | Your own sheet | Two columns, Owner and Target (or Quota, Goal, Budget), in any order, even under a title row. Or type them in the app. |
| **Last week's review** (optional) | Saved from the app | The review file holds the exports, settings, ticks and what was agreed. |
| **Stage win rates** (optional) | The Python companion's `history` command | `stage-rates.json`: drop it on the app and each stage's chance of winning becomes the rate your own history shows. |

Real exports are messy, and the app copes with that itself and says what it decided:

- **Report clutter:** title rows, "As of" lines, subtotal rows per owner, grand totals and "Confidential" footers in grouped reports are skipped, and owners are carried down a grouped report. Every skipped row is listed with its row number and the reason.
- **Dates** in UK, ISO, US, dotted (07.12.2026), written (7 Dec 2026, Dec 7, 2026) or Excel serial form, with day-first or month-first worked out from the values and changeable per file. The date each export was taken comes from the file name (`deals-2026-12-07.csv`), a report heading, or when the file was saved, and you can set it.
- **Amounts** with £, €, $, S$, US$, GBP or USD prefixes and suffixes, thousands separators, decimal commas (12.500,00), brackets for negatives, and k or m suffixes. Deals in another currency stay out of the totals until you give a rate.
- **Stages** in any wording: won and lost stages are recognised from their names or from a won/lost status column, open stages are put in order and given a chance of winning from your CRM's own probability column, the usual figure for standard HubSpot and Salesforce stage names, or the wording. You can reorder them and change any chance.
- **Matching** deals from week to week by ID, then by name and company, then by a very similar name at the same company (shown as "matched by similar name").
- **People:** "P Natarajan", "Priya N" or "priya.natarajan@..." are read as Priya Natarajan when only one person fits; you can keep any name separate or join others by hand.
- **Pipelines:** if the export holds several (new business and renewals, say), you choose which to include.

Templates for both files are on the Exports step ("Download a template") and in [`data/templates/`](data/templates).

### What you get back

- **What moved:** the bridge, every deal behind each bar with what happened to it, the other changes that did not move the window (later deals, stage moves, owner changes) and a week-by-week view across every export you loaded.
- **Deal checks:** each deal's findings in one place with the question to ask, grouped by person or by kind of check, which you tick off as discussed, fixed in the CRM or not an issue. "Agree a change" records a new close date, stage, amount, next step or note for any deal.
- **Forecast:** the figures, a chart and table by person against target, the change since last week and the close dates kept.
- **Review pack:** the pack to print or save as PDF, the summary to paste, a note per person to copy or save as an `.eml` draft (Outlook and Apple Mail open it ready to send), CSVs of movements, checks, the forecast and this week's cleaned deals, a calendar (`.ics`) of commit and best-case close dates, the **CRM update file** (your export's own column names and IDs, so it can be imported straight back) and the review file.

## Worked example: the sample

The app opens on an invented company, Northlight Training, which sells AI fluency workshops to other businesses: four salespeople, six weekly HubSpot-style exports from 2 November to 7 December 2026, a Q4 target of £260,000, and what the 30 November review agreed. Comparing 30 November with 7 December, for Q4 2026:

| | |
|---|---:|
| Start, 30 Nov | £411,750 |
| New (2 deals) | +£20,750 |
| Increased (1) | +£750 |
| Decreased (2) | −£4,750 |
| Pushed out (9) | −£192,500 |
| Won (1) | −£67,000 |
| Lost (2) | −£12,000 |
| **End, 7 Dec** | **£157,000** |

- **The headline:** £192,500 of Q4 pipeline was pushed into next year in one week, almost half of it, and the deals still open (£157,000) cover the £129,500 left to target only 1.2 times.
- **Forecast:** £130,500 won, £201,750 with commit, £231,750 with best case (still £28,250 short of target), £220,175 weighted. Since last week, commit fell by £153,000.
- **Deal checks:** 27 checks on 21 deals. The one urgent item is Millbrook Brewing's £54,000 coaching retainer: in commit for Q4 but pushed twice, and the 30 November review agreed to move it to 29 January with a call to their finance director, which never reached the CRM. That review agreed changes to four deals: one has since closed, and of the other three, two are now in the CRM.
- **Close dates kept:** over five weeks, 19 deals were due to close before the next export; 4 did, 7 were pushed and 8 were left with a date in the past. Priya Natarajan closed none of her 4, which is worth knowing before accepting her commit.
- **Week by week:** Q4 pipeline went from £805,750 on 9 November to £157,000 on 7 December, most of it pushed out in the last three weeks.

The same week laid out as a grouped Salesforce-style report (title rows, subtotals, "GBP 12,500.00" amounts, UK dates) or as a European Pipedrive-style export (semicolons, decimal commas, dotted dates) gives exactly the same bridge; the tests check this.

The **companion's history** of all 28 weekly exports (1 June to 7 December) shows why the weighted forecast runs high: deals that reached each stage went on to win far less often than the stage table assumes.

| Stage | Win rate in the history | Stage table says |
|---|---:|---:|
| Appointment scheduled | 14% (5 won, 32 lost) | 20% |
| Qualified to buy | 27% (13 won, 36 lost) | 40% |
| Presentation scheduled | 36% (16 won, 28 lost) | 60% |
| Decision maker bought-in | 60% (26 won, 17 lost) | 80% |
| Contract sent | 81% (34 won, 8 lost) | 90% |

Its back-test of Q3 2026 (13 exports during the quarter, £283,500 actually won) found that **won plus commit** was the closest forecast line, off by £70,423 on average (25%), while won plus weighted with the stage table was off by £232,825. Win rates learned only from earlier exports cut that weighted error to £145,288. All of this is invented data, so it shows what the tool does, not a finding about real sales teams.

## Why it matters

The question behind these projects is why AI so often stalls at the pilot stage. Executive interviews keep returning to unclear ROI and benefits that are hard to measure, and in sales the measurement problem starts with the pipeline itself: a forecast built on close dates that slip every week and stages that overstate the odds will make any AI forecasting or "deal scoring" pilot look worse, or better, than it is. Before a team can judge a model, it needs an honest record of what its pipeline does week to week, and the habit of checking that agreed changes reach the system of record.

What moved is that groundwork for **sales operations and CRM analytics**: it turns the weekly export everyone already has into the record (what moved, what was agreed, whose dates hold, what each stage really converts at) that a later forecasting or AI pilot would be measured against. It is the same discipline as a CRM pipeline report in a sales function, made portable and private: the data never leaves the laptop.

## Opening the app and running the companion

**The app:** download the branch from GitHub (Code, then Download ZIP), unzip it and double-click `app/index.html`. It opens in your browser with the sample loaded. Choose **Compare your own exports** and pick this week's and last week's files, or drop them on the page. Nothing is installed and nothing is sent anywhere. Save the review from the toolbar; next week, open it and add the new export.

**The companion** needs Python 3.10 or later and nothing else. From the folder you unzipped:

```bash
# compare two exports (or a folder of them) and write the working, notes and pack
PYTHONPATH=companion python -m whatmoved compare data/sample/weekly/deals-2026-11-30.csv data/sample/weekly/deals-2026-12-07.csv \
    --targets data/sample/targets-2026-q4.csv --agreed data/sample/agreed-2026-11-30.json --out out/compare

# a season of weekly exports: weeks, close dates kept, stage win rates, a forecast back-test and an HTML report
PYTHONPATH=companion python -m whatmoved history data/sample/weekly --targets data/sample/targets-2026-q4.csv --out out/history

# no weekly exports saved? rebuild them from a field-history report
PYTHONPATH=companion python -m whatmoved rebuild data/sample/history/opportunity-history.csv --out out/rebuilt

# exports from two CRMs or teams taken the same day, as one file
PYTHONPATH=companion python -m whatmoved merge teamA.csv teamB.xlsx --rate USD=0.79 --out merged.csv

# the Monday routine for a scheduled job: newest two exports in a folder; exits with 2 if anything is urgent
PYTHONPATH=companion python -m whatmoved weekly exports/ --out out/weekly
```

With only the two files in that first command there is no history, so `compare` reports fewer checks than the app, which loads six weeks: deals pushed again and again, and time in a stage, need earlier exports. Give it the whole folder (`compare data/sample/weekly`) to compare the newest two with every earlier week as history. If a file name does not carry the date the export was taken, add `--date FILE=YYYY-MM-DD`.

`compare` writes `movements.csv`, `checks.csv`, `forecast.csv`, `deals.csv`, `summary.md`, `follow-ups.ics`, `promises.csv` (when anything was agreed) and a note and `.eml` draft per person. `history` writes `weeks.csv`, `close-dates.csv`, `stage-rates.csv`, `stage-rates.json` (drop it on the app), `backtest.csv` and `report.html`.

**Tests:** `python -m unittest discover -s tests -p "test_*.py"` runs everything. The agreement tests need Node.js and the browser tests need Playwright for Python with Chromium; each is skipped if missing. After editing anything in `src/`, run `python tools/build_app.py` to rebuild `app/index.html`; `python data/generate_sample.py` regenerates the sample and `python tools/screenshots.py` the screenshots.

## Screenshots

![What moved: the bridge from £411,750 to £157,000 as a chart on the sheet, with the formula bar showing how the end figure adds up, and the deals behind each bar](docs/02-what-moved.png)

![Deal checks: each deal's findings together with the question to ask and buttons to mark it discussed, fixed or not an issue](docs/03-deal-checks.png)

![Forecast: won, commit, best case and weighted against the £260,000 target, by person, with the change since last week](docs/04-forecast.png)

![Close dates kept: 19 deals due across five weeks, 4 closed, 7 pushed and 8 left overdue, by person](docs/05-close-dates-kept.png)

![Review pack: print, summary, CSVs, CRM update file, calendar and saved review, then a note for each person](docs/06-review-pack.png)

![Agreed at the last review: two of three changes agreed on 30 November are in the CRM; Millbrook Brewing's new close date is not](docs/07-agreed-last-time.png)

![A messy grouped Salesforce-style report read correctly, with the columns it chose and the subtotal, total and footer rows it skipped](docs/08-exports-messy-report.png)

![The app at phone width: the toolbar, the formula bar and the sample figures in cells, with the sheet tabs along the bottom](docs/09-phone.png)

![The companion's history report: pipeline and won to date over 28 weeks, and what came in and left each week](docs/10-companion-history-report.png)

## Which language does what

| Part | Language | Roughly | What it does |
|------|----------|--------:|--------------|
| Browser app (`src/`, built into `app/index.html`) | HTML, CSS, JavaScript | 3,850 lines | Reading exports, the model (`src/model.js`: matching, bridge, checks, forecast, history, exports) and the spreadsheet-style interface with its five sheet tabs |
| Python companion (`companion/whatmoved`) | Python, standard library | 4,550 lines | The same model, line for line, plus history, stage win rates, the back-test, the HTML report, rebuild, merge and the weekly command |
| Tests (`tests/`) | Python and a little JavaScript | 2,700 lines | Agreement between the two models on 32 cases, the companion's own tests and the browser driven end to end |
| Sample and tools (`data/`, `tools/`) | Python | 680 lines | The seeded sample generator, the app build and the screenshots |

The app's model sits between `/* MODEL START */` and `/* MODEL END */` in `app/index.html`. The agreement test runs exactly that text in Node.js and checks that the Python companion produces the same bridge, checks, forecast, notes and CSV files, character for character.

## How it works

1. **Reading.** Each file is parsed (CSV with quotes and line breaks inside fields, or the `.xlsx` zip and its XML read directly), the header row is found by scoring every row in the first 30 against the column names each field goes by, and clutter rows are set aside. Dates, amounts and probabilities are read column by column, so one export is read one way.
2. **Resolving.** Stages are collected across all files and given a kind, an order and a chance of winning; owners are joined into one name per person; amounts become whole pence in one currency, so every sum is exact.
3. **Matching.** Last week's deals are paired with this week's by ID (when both files use the same IDs), then name and company, then a close name at the same company, always in the same order so the result never changes between runs.
4. **The bridge.** A deal is in the window if it is open with a close date inside it. Each pair is classed by whether it was in the window before and after, and why (new, pulled in, back in, increased, decreased, pushed out, won, lost, gone); the classes add up exactly to the change in the window's total.
5. **History.** Deals are threaded through every export loaded, to count how often each close date was pushed, how long a deal has sat in its stage and, week by week, how each person's due dates ended.
6. **Checks and forecast.** Each check is a plain rule with its threshold in the settings. The forecast puts each open deal in commit, best case or pipeline from the CRM's forecast category or its stage's chance, and the gap and coverage come from the targets.
7. **Exports.** Every file is generated on the page: CSVs with a byte order mark so Excel reads the £ sign, an RFC 5545 calendar, a MIME email draft, and the CRM update file using the export's own column names.

The companion's `history` command uses the same threading over a whole season to learn each stage's win rate, and back-tests the forecast at every past export against what was actually won, learning rates only from earlier exports.

## Limitations

- It is only as good as the exports. A deal deleted from the CRM shows as "gone", and a filtered export (only my deals, only this quarter) makes deals outside the filter look like they vanished. Export the same view each week.
- Matching without IDs relies on deal names; two deals at one company with near-identical names can be paired wrongly, and are flagged as possible duplicates.
- Exchange rates are not looked up: you type the rate your finance team uses.
- The CRM update file uses your export's column names, but each CRM's import screen still asks you to confirm the mapping and the ID column.
- The week-by-week view and close-date record need several weekly exports; with two files you get the comparison and checks only.
- Stage win rates in the companion need enough closed deals per stage (at least 5) to mean much, and the history of a small team is short.

## What could come next

- Read a CRM's own "deal stage history" export directly in the app, so a first-time user gets the history without saving weekly files.
- A per-person forecast that discounts each commit by that person's own close-date record and the learned stage rates, with the reasoning shown deal by deal.
