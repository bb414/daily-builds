# Section 104 companion (Python)

The Section 104 model in Python, with a command line for the jobs that are
easier outside the browser: a full report for every tax year, a pre-filing
check, how much to sell to use the allowance, merging overlapping exports and
comparing broker statements with your files.

`section104/model.py` is a function-by-function port of `src/model/*.js` and
gives identical results: the tests run both on the same files and compare them.
Standard library only; Python 3.8 or later.

## Running it

From the `companion` folder:

    cd companion
    python -m section104 report ../data/sample --out ~/cgt-report

From the repository root (or anywhere), put the package on the path:

    PYTHONPATH=companion python -m section104 check data/sample

`PATH` can be a folder of exports, a project file saved from the app (JSON with
`"kind": "section-104-project"`), a `manifest.json`, or a single CSV or Excel
file.

## Commands

| Command | What it does |
| --- | --- |
| `report PATH [--year 2025-26] [--income N] [--band-extension N] [--losses-before N] [--as-of YYYY-MM-DD] [--out DIR]` | Writes `computation-<year>.csv` and `summary-<year>.txt` for every tax year, `pool-ledger.csv`, `ledger.csv`, `reminders.ics` (deadlines from the as-of date on) and `report.html`, a printable page covering every year (with accumulation fund income and share exchanges), each sale and its matches, every Section 104 pool event by event, holdings, statements and problems. Prints a summary, with each year's sales that carry the broker's own result (Trading 212 Result, IBKR Realized P/L, a Realised P/L column) set against the figure worked out here; `--year` picks the year it shows. The page explains, sale by sale, why a broker's figure differs, and shows each year's checklist and what each account's exports cover. |
| `check PATH [...]` | A gate to run before filing. For every tax year with sales, and the current one, prints the app's checklist (each item marked ok, warn or block), then lists files that could not be read, skipped rows, trades with no exchange rate, sales of more than you held and statements that disagree. Where the checklist asks for your income, it reminds you that this command takes `--income`. Exits 1 if any item blocks filing or a statement disagrees. Warns, without failing, when the brokers' own figures for a year differ by more than £1. |
| `harvest PATH [--prices prices.csv] [--target N] [--fee N] [--pct N] [--sell-date YYYY-MM-DD] [--out FILE]` | For every holding, the shares to sell for a gain equal to the allowance left this tax year (or `--target`), the regular purchases that would catch the sale under the 30-day rule, the gain if they go ahead, and the date from which it is safe to buy again. The prices file needs Ticker, ISIN or Name and a Price column in pounds (`610p` and a `Price (p)` column are read as pence). Without `--prices`, the prices come from a price list among the files (or beside a `manifest.json` that does not list it), and the command says which file; `--prices` always wins. `data/sample/prices-2026-12-04.csv` has the sample holdings' prices. |
| `merge PATH [--out ledger.csv]` | One clean ledger in the template layout from many overlapping exports, listing each trade dropped as a duplicate. |
| `reconcile PATH` | Compares every holdings statement with what your files add up to in that account. Exits 1 if any disagree. |

Exit status: 0 all well; 1 a check failed or a statement disagrees; 2 bad
input (a missing folder, an empty folder, a file that cannot be opened, a bad
option).

## What a folder may hold

* Exports: every `.csv`, `.txt` and Excel (`.xlsx`) file, in subfolders too.
  Each worksheet of a workbook is read as a file of its own, named as the app
  names it (`book (Sheet).csv`); hidden and empty sheets are left out. As in the
  app, any file that is really a zip is read as a workbook whatever its name,
  and one that cannot be read is listed as a problem. Hidden files and Excel's
  `~$` lock files are skipped, and so is any folder this tool wrote a report into
  (it leaves a `.section104-output` file there).
* `manifest.json`, as in `data/sample`: when present, only the files it lists
  are read, and its `manual`, `person`, `plan` and `asOf` are used (`harvest`
  also looks beside it for a price list).
* A price list (Ticker, ISIN or Name and a Price column, with no dates or
  quantities): read as the app reads it, for planning sales only. It plays no
  part in the gains and does not count as a file that could not be read.
* A project file saved from the app: its corrections and settings are used, and
  its files are added unless a file of the same name is in the folder.
* A corrections file: any other `.json` with a `manual` object (`openings`,
  `splits`, `merges`, `separate`, `ignore`, `fx`, `names`) or those keys at the
  top level, and optionally `person`, `plan`, `accounts` and `settings`.

Files that are not valid UTF-8 are read as Windows-1252, the encoding Excel
usually saves in, and a note says so.

## Tests

From the repository root:

    python -m unittest discover -s companion/tests

`test_agreement.py` runs the JavaScript model in Node on the sample project, on
each file in `data/messy` and on the invented projects in `edge_projects.py`,
and compares digests, exported files (byte for byte) and the whole run result
with Python's; it also converts `data/messy/broker-download.xlsx` and the
workbooks in `workbooks.py` with both. It is skipped when Node is not installed.
`test_rules.py` checks the matching and tax rules against figures worked out by
hand; `test_fixes.py` and `test_xlsx.py` check hand-worked results for the later
changes and for reading workbooks; `test_cli.py` runs each command.

## Keeping the port in step

Each JavaScript function has a Python function of the same name in snake_case,
in the same order and under the same section headings, and objects keep the
JavaScript key names. After changing the JavaScript, make the same change in
`model.py` and run the agreement tests. Where the two languages behave
differently (`toFixed`, `Math.round`, truthiness of `NaN` and empty objects,
reading past the end of an array, `\s` and `.` in regexes, `Object.keys` order),
the code uses the helpers in `jscompat.py`.
