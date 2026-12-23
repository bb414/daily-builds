# Carried forward

**Turns the PDF statements your bank or card provider gives you into checked spreadsheet rows, or a file Xero, QuickBooks, FreeAgent or a money app will import, without your statements ever leaving your device.**

## Who it's for and the job it does

Anyone whose bank hands them PDFs when what they need is rows: a sole trader or small shop doing the books before the 31 January Self Assessment deadline, a society treasurer whose account only offers PDF statements, a student building a budget from last term's spending, or someone whose accountant, mortgage broker or budgeting app has asked for "a CSV of your transactions". Online banking usually gives CSV downloads for the last few months only; older statements, closed accounts, credit cards and building societies are often PDF only.

The usual ways round this are all poor. Copying from a PDF into a spreadsheet scrambles the columns. Retyping takes hours and invites mistakes. Converter websites charge by the page and, worst of all, ask you to upload your bank statements to a stranger's server. Desktop PDF software that exports to Excel is expensive and still hands you a mess to tidy.

Carried forward reads the statement the way a person would, line by line, and then does what a careful bookkeeper does: it checks every payment against the running balance the bank printed beside it, and every statement against its own summary box, so you know the rows are right before you use them. Everything happens in your browser, on your device. Nothing is uploaded, there is nothing to sign up for, and it works with the network switched off.

## Using it on your own statements

Open `app/index.html` (double-click it; it opens in any modern browser and works offline). It opens with four invented sample statements already read, so you can see the result straight away. Then press **Feed in your statements**, or drop files anywhere on the page. Your files replace the samples.

**What it reads**

- **PDF statements** from banks, building societies, credit unions and card providers, including:
  - the common layouts: separate *Paid out* and *Paid in* columns, a single signed *Amount* column, amounts marked CR, DR, D or OD, balances printed only at the end of each day, dates printed once a day, details running onto two or three lines (with the figures on the first or the last line), *Balance brought forward* and *carried forward* lines at page breaks, card statements with a transaction date and a posting date;
  - dates printed without a year (taken from the statement period, including periods that cross from December into January), UK, ISO and month-first dates;
  - statements in Czech, Slovak or German, with amounts written 1 234,56 or 1.234,56;
  - statements whose headings it does not know: columns are worked out from how the figures line up, and money in and money out are tried both ways round to see which the balances agree with;
  - files locked against changes (they open as normal), files locked with a password (it asks; the AES-256, AES-128 and RC4 kinds are all handled), landscape pages, fonts that do not say which letter each shape is (the letters are read from the font itself), downloads cut short (everything before the break is rescued, and the statement's own totals say how much is missing), damaged files, and scans that a scanning app has given a text layer;
  - a zip of statements, as an online bank's "download all" button gives them.
- **Bank downloads** for recent months as **CSV** (any column names, commas or semicolons, any common code page, newest first or oldest first), **OFX/QFX** or **QIF**. They are joined on to the PDF statements of the same account (by sort code and account number, card ending, payments that appear in both, or a balance that carries straight on from the statement or download before it; or you choose the account on sheet 2), and payments that appear on both are kept once.
- A **work file** you saved here earlier.

It cannot read pictures of words: a scan with no text layer, or a photo of a statement. It says so plainly and suggests downloading the PDF from online banking instead.

**What you get back**

- A **spreadsheet CSV** (date, type, details, money out, money in, balance, and which statement and page each row came from), or a single signed amount column if you prefer.
- An **Excel workbook** with real dates and numbers, a frozen heading row and filters, and a second sheet listing each statement and what was checked.
- Files ready to import into **Xero**, **QuickBooks Online**, **FreeAgent** and **YNAB**, and **OFX** and **QIF** for money apps. Each OFX payment carries an ID made from the payment itself, so importing the same statement twice, even a fresh download of it, does not double it.
- Any of these for one account or several (the accounts-app layouts, OFX and QIF come one file per account, as those apps import one account at a time), for everything or just a UK **tax year**, a calendar year or dates you choose.
- A printable **check report**, and a **work file** that reopens everything with your corrections.

There is no input template to fill in: the input is whatever your bank gives you.

**The four sheets after the opening**

The paper stays in the printer: the keys along the top (along the bottom on a phone) wind it on to Statements, Rows, Page map or Take it away, one sheet at a time, and the browser's Back button winds it back.

1. **What went in**: each statement, the period it covers, its opening and closing balance, and whether its figures add up. Where one statement ends and the next begins, it checks that the balance carried forward is the balance brought forward, and shows any month with no statement as a gap.
2. **Line by line**: every payment with a tick when the bank's own balance agrees with it. A long account is shown a month to a page, with the balance brought forward at the head and carried forward at the foot, or all at once. Select a row to change it or leave it out; under a row whose balance disagrees, add the payment the page lost above it. Every check is run again as you go.
3. **How the page was read**: the words on each page where the bank printed them, and the columns they were sorted into. Drag a divider or change what a column holds and the statement is read again. Once the columns you set make the statement agree, they are remembered for that bank, so next month's statement is read the same way.
4. **Take it away**: see the first lines of the file and save it, choosing the accounts, the dates and the layout below.

## A worked example on the samples

The samples are invented: an imaginary fudge stall's business current account at an imaginary bank, *Kestrel & Vale*, for September to November 2026, and its *Larkspur* credit card statement.

- The three bank statements give **82 payments**. Every one agrees with the balance printed beside it, and each statement's own totals agree (September: paid in 4,184.80, paid out 3,278.89, closing balance 3,520.64). The balance carried forward from each month is the balance brought forward on the next: 3,520.64 and then 1,011.93.
- October dips into the overdraft; the bank prints those balances with a D (for example 961.46 D), and they are read as negative.
- The card statement gives **19 payments**. Card statements print no running balance, so it checks the summary instead: payments and credits 437.59 and new spending 800.66 both match the rows, and 412.60 owed at the start becomes 775.67 owed at the end.
- In all, **101 payments**, and every one agrees with the bank's own figures. Saved for Xero, the first line reads `01/09/2026,566.06,TILLPOINT PAYOUT,BATCH 10693,FPI`.

Press **Feed them in as well** to add the fifteen awkward files in `samples/awkward/`:

| File | What it tests | What happens |
|------|---------------|--------------|
| `kestrel-vale-2026-06 (scanned picture only).pdf` | a scan with no words | explained, not read |
| `kestrel-vale-2026-07 (scanned with text layer).pdf` | a scanning app's text layer | read; 30 payments agree |
| `kestrel-vale-2026-08 (download cut short).pdf` | a download that stopped part way | page 1 rescued (19 payments agree); the statement's totals show 515.72 paid in and 276.60 paid out are missing |
| `kestrel-vale-2025 (a whole year, 12 pages).pdf` | a year in one file | 332 payments agree; the missing months to July 2026 are flagged as a gap, and the balance that does not carry across them as a break |
| `kestrel-vale-export-2026-11-16-to-12-18.csv` | the bank's CSV download, newest first | turned round, joined to the account, the 16 payments it shares with the November PDF kept once, and both show 1,311.65 at 30 November |
| `larkspur-card-recent.ofx` | the card's OFX download | joined by its card ending; its opening, worked back from its closing balance, is the statement's 775.67 owed |
| `northgate-saver-2026 (password is fudge).pdf` | AES-256 password, landscape page | asks for the password, then 16 payments agree |
| `pennyroyal-2025-12-to-2026-01.pdf` | a composite (Identity-H) font, packed object streams | 14 payments agree |
| `pennyroyal-2026-02-to-03 (font without a letter map).pdf` | a font that does not say which letter is which | letters read from the font; 17 payments agree |
| `thistle-mutual-2026-10.pdf` | figures on the last line of each payment, CR and DR balances | 8 payments agree |
| `banka-lipova-2026-09.pdf` | a Czech statement, 1 234,56 amounts | 7 payments agree, in CZK |
| `quayside-2026-10` and `-11 (headings nobody else uses).pdf` | unknown headings, money in printed before money out | columns worked out and confirmed by the balances; 11 and 9 payments agree |
| `council-letter (not a statement).pdf` | not a statement | explained, not read |
| `statements-download.zip` | a zip of two statements | unpacked; both are copies of samples already in, so they are skipped |

## Why it matters

Bank statements are among the most private documents people have: names, addresses, account numbers, and a record of everything they spend. Yet the quickest way most people find to get a PDF statement into a spreadsheet is a converter website that wants the file uploaded. Doing the job on your own device removes that risk entirely, and costs nothing.

The checking matters as much as the privacy. A converted statement with one payment in the wrong column or one line lost at a page break looks fine and quietly corrupts a tax return or a set of accounts. Because every row here is checked against the bank's own running balance and totals, a statement that "agrees" really does, and one that does not says exactly where and by how much.

## Opening the app and running the companion

**The browser app.** Download this branch from GitHub (the green *Code* button, then *Download ZIP*), unzip it, and double-click `app/index.html`. It needs no installation and no internet connection.

**The Python companion** (Python 3.10 or later, standard library only; nothing to install). From the folder you unzipped:

```
python3 -m carried_forward check statements/
python3 -m carried_forward convert statements/ -o 2026.xlsx
python3 -m carried_forward convert statements/ --format xero --tax-year 2026 -o for-xero/
python3 -m carried_forward ledger statements/ --into ledger.csv
python3 -m carried_forward watch ~/Downloads/statements --into ledger.csv
python3 -m carried_forward split statements/ --by tax-year -o by-year/
python3 -m carried_forward report statements/ -o check-report.html
python3 -m carried_forward layouts my-work.json
python3 -m carried_forward dump statements/ > what-was-read.json
```

`python3 -m carried_forward --help` lists every command and option. What the companion adds to the app:

- **Whole folders at once**, searched all the way down, with zips and bank downloads mixed in, read in parallel with `--jobs`.
- **A running ledger**: `ledger` appends only the payments not already in a ledger CSV, so you can feed it each month's statement (or a folder that grows) and it never doubles a row; `watch` does that automatically whenever a new statement lands in a folder.
- **One file per tax year, month or calendar year** with `split`.
- **Everything it read, as JSON**, with `dump`, for checking or for other tools.
- **A scriptable check**: `check` exits 0 when every statement agrees and 1 when any disagrees, is incomplete or cannot be read, so it can sit in a script or a scheduled job.
- **A self-contained HTML check report** of every account, statement, join and row.
- **The app's work file**: set a bank's columns once on the page map, save your work, then run the companion on that bank's statements every month with `--work my-work.json`; it uses the same columns and your corrections.

**Tests.** `node --test tests/js/*.test.js` runs the browser model's tests (Node.js 18 or later) against the model inside the built `app/index.html`. `python3 -m unittest discover -s tests/py -t .` runs the companion's tests, including an agreement test that reads every sample in both languages and checks they give identical rows, checks and exports. The same command drives the app's sheets in headless Chromium; those tests need Playwright for Python and are skipped without it.

**Rebuilding.** The app is built from `app/src/` with `python3 tools/build_app.py`. The samples are made by `python3 tools/make_samples.py` (seeded, so the same transactions every time; it needs reportlab, Pillow and fonttools, listed in `tools/requirements.txt`, plus qpdf).

## Screenshots

![The opening sheet: green-barred listing paper coming out of a printer, with the headline "The bank gave you PDFs. Here are the rows.", the button to feed in your own, and a real page of a sample statement with each payment highlighted and wired to the ticked row it became](docs/1-opening.jpg)

![What went in: each statement with its opening and closing balances, its totals ticked off, and the balance carried forward from one statement joining the balance brought forward on the next, including where the bank's CSV download overlaps the November PDF](docs/2-what-went-in.jpg)

![Line by line, with one payment left out on purpose: the next row is marked with a red cross and the note that the balance is 514.21 higher than the rows explain, and its editor is open to add the missing payment](docs/3-line-by-line.jpg)

![How the page was read: a statement with headings the tool did not know, its words shown where the bank printed them, with the columns it worked out shaded and named (Date, Details, Paid in, Paid out, Balance) and dividers to drag](docs/4-page-map.jpg)

![Take it away: the first lines of the file in the Xero layout, the save button and the receipt saying what was saved and how to import it into Xero](docs/5-take-it-away.jpg)

![The opening sheet on a phone: the button, then the statement page with its payments highlighted and the first rows read from it](docs/6-phone.jpg)

## Which language does what

| Part | Language | Roughly |
|------|----------|---------|
| The browser app's model: PDF reading, passwords, fonts, the table reader, checks, downloads, joining and every export | JavaScript (`app/src/model/`) | 4,300 lines |
| The browser app's interface | JavaScript, HTML and CSS (`app/src/ui/`, `template.html`, `style.css`) | 2,200 lines |
| The companion: the same model, line for line, plus the folder, ledger, watch, split, report, layouts and parallel reading commands | Python, standard library only (`carried_forward/`) | 8,600 lines |
| Tests | JavaScript (`tests/js/`) and Python (`tests/py/`) | 650 and 3,700 lines |
| Sample maker and app builder | Python (`tools/`) | 1,100 lines |

The browser app is the version anyone can use: open it and go. The companion is for the jobs that come round every month or involve a whole folder, and for scripts.

## How it works

1. **Opening the PDF.** A small PDF reader written for this tool finds every object through the file's index (classic tables, compressed index streams and packed object streams), or by walking the whole file when the index is broken or the download was cut short. It unpacks the usual compression, and for locked files it runs the standard password check (MD5 and RC4, AES-128, and AES-256 with the SHA-256/384/512 rounds the newest files use).
2. **Placing the letters.** Each page's drawing instructions are run the way a viewer runs them, so every letter lands where it is printed, at its real size, after any page turn. Fonts are decoded through their ToUnicode maps, encodings and Differences, composite Identity-H fonts, and, when a file leaves the map out, the character map inside the embedded font. Letters are gathered into words and words into lines.
3. **Finding the table.** It looks for a heading line (on one line or two) naming a date and some money, in English, Czech, Slovak or German. Money columns are pinned down by how the figures line up on their right edges, and every line below is sorted into date, type, details, paid out, paid in, amount and balance. Dates printed once a day are carried down; details over several lines are joined; brought-forward and carried-forward lines are kept apart from payments.
4. **Checking.** Every amount is held in whole pence. Walking down the rows, each printed balance must equal the last one plus the payments since. If a balance is out by exactly twice one row's amount, that row was read the wrong way round, and it is turned back with a note. The statement's summary box (opening, paid in, paid out, closing) is checked against the rows, and each statement's closing balance against the next one's opening.
5. **Taking it away.** The rows are written in the chosen layout, with text that could start a spreadsheet formula written as text.

Everything above lives in one block of the app (between `MODEL START` and `MODEL END`), which the tests run in Node.js, and the Python companion repeats it line for line; the agreement test proves the two give the same answers.

## Limitations

- It reads text, not pictures: a scan without a text layer or a photo of a statement cannot be read here.
- Statements with two tables side by side on one page, or with payments laid out in boxes rather than rows, may need their columns set by hand on the page map, and some may not read at all.
- A payment the bank printed in a way that leaves the balance unchanged (rare) cannot be caught by the balance check.
- The CSV, OFX and QIF readers find columns by their headings; a download with no heading row is not read.
- The page map shows the words on a page, not the page as a picture.
- The work file holds copies of your statements, so keep it as privately as the statements themselves.

## What could come next

- Reading scanned statements with an on-device text recogniser.
- Sorting payments into the categories an accountant or the Self Assessment return asks for, from rules you keep.
- Reading Excel workbooks downloaded from banks directly, rather than via CSV.

## Licences and credits

Typeset in Chivo and Chivo Mono by Omnibus-Type, under the SIL Open Font License 1.1 (see `app/src/fonts/OFL-Chivo.txt`), embedded in the app so it works offline. The widths of the standard PDF fonts come from Adobe's Core 14 font metrics files, which Adobe allows to be copied freely. Everything else, including the PDF reader, the ciphers and the zip and workbook writers, is written for this project; the app loads nothing from the internet. The sample statements were typeset with the Liberation Sans fonts (SIL Open Font License), which are not shipped here.
