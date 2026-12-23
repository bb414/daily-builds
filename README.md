# Section 104

**Works out the capital gains on the shares, funds and crypto you sold, matched the way HMRC matches them, straight from your own broker exports, and hands you the figures for your Self Assessment return.**

Section 104 is for anyone in the UK who sells investments held outside an ISA or pension: a student or graduate with a general investment account, an employee selling shares from a share plan (RSUs or ESPP), someone who has sold some crypto. Every year they have to work out their gains for the tax return, and it is usually done in a spreadsheet that gets the rules wrong. HMRC does not simply take what you paid for the shares you sold. Each sale is matched, in this order, with shares of the same holding bought **the same day**, then with shares bought in **the 30 days after the sale**, and only then with the **Section 104 pool**: everything bought before, at its average cost. The same holding in two accounts is one pool. Splits change the number of shares but not the cost. Income kept in accumulation funds is added to the cost. The "realised P&L" in a broker's app ignores most of this.

Section 104 does the job from the files you already have. Drop in the exports from every account (CSV, text or Excel), and it reads them, recognises each holding across brokers, counts overlapping trades once, converts dollars at the day's rate, matches every sale, explains each match in a sentence, sets its figure beside the broker's own, and gives you the tax year's figures, whether you have to report, an estimate of the tax, the deadline and a checklist of what to fix first. Then it helps you plan sales before 5 April to use the allowance, and warns you when a regular purchase or a share-plan release would catch a sale under the 30-day rule.

There are two versions, built on the same model and checked against each other:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Your files are read in the page and never uploaded. It goes online only if you press **Get the Bank of England's daily rates**, which sends a currency and the years, never a trade.
- **The Python companion** (`companion/`): the same results from the command line, plus whole folders of exports at once, a report on every tax year as one printable page, a pre-filing check that fails loudly, a sale planner for every holding and a merged ledger. Standard library only.

It is a working to check, not tax advice. See HMRC's helpsheet HS284 (Shares and Capital Gains Tax).

![The first screen: a teal desktop with shortcuts, a Welcome window giving the sample's result in one sentence with a calendar leaf for 31 January 2027 and buttons to work out your own gains or see the working, a window listing the three matching rules with one sale's matches as a block meter, and the main window with its menu bar, toolbar and tabs](docs/01-first-screen.png)

## How it looks

Section 104 looks like desktop software from the late 1990s. It opens on a teal desktop, dithered into shadow the way a 256-colour screen would do it, with shortcuts down the side. A Welcome window says what you owe and by when: the estimated tax on a green digital readout beside a desk-calendar leaf for the deadline, with buttons to start on your own files or see the working. Beside it, a smaller window lists the three matching rules and shows one sale's matches as a block meter. The button on each title bar rolls the window up and opens it again. The main window below has a blue title bar, a menu bar (File, View, Help), a toolbar and property-sheet tabs for the five steps. Every section sits in an etched group box. Lists and tables are sunken white list views, the headline figure of each step is a green digital readout, and a status bar along the bottom says which project is open. The colours of the matching rules are the same everywhere: blue for the same day, yellow for the next 30 days, teal for the pool and red for shares not matched. The tax year opens on a dialog that says the same for whichever year you choose. On a phone the windows stack full width, all five tabs stay in view and long lists are folded behind one line each. Windows open in a few steps unless your device asks for less motion.

The menus, toolbar, titles and figures are set in [DotGothic16](https://github.com/fontworks-fonts/DotGothic16), a bitmap-style face drawn on a 16-pixel grid, and the running text in [Arimo](https://github.com/googlefonts/arimo). Both are under the SIL Open Font License 1.1 and are inlined in the page; the licence texts are in `src/fonts`. The pixel icons are drawn as rows of characters in `src/pixels.txt` and built into the page as SVG.

## What you put in

Drop any of these into the **Statements** step, in any order and as many as you like. Columns are recognised by what people call them, and anything it cannot read is listed with its line number and the reason.

| What | Layouts it reads | Notes |
|------|------------------|-------|
| Broker trade history | Trading 212 (including stock split lines, pence prices and its own Result), Freetrade, Interactive Brokers activity statements (the sectioned CSV, with splits from Corporate Actions, ISINs from Financial Instrument Information and its Realized P/L), Hargreaves Lansdown-style statements (the trade in the description, prices in pence) | ISAs, LISAs and pensions are recognised from the file name or the account column and left out, as HMRC leaves them out |
| Excel workbooks | Any of these saved as `.xlsx`: every visible sheet is read as a file of its own, and cells formatted as dates become dates | Read in the page with no add-ons; hidden sheets are left out |
| Share plan history | RSU releases (at market value), shares sold to cover tax, ESPP purchases (at market value, with the price you paid noted) and sales | Usually in US dollars |
| Crypto history | Coinbase-style exports, including lines above the header, conversions between coins (a disposal and an acquisition), staking rewards and sends to your own wallet | Each coin is its own pool |
| Anything else | Any layout with a date, a buy or sell (or a signed quantity), a ticker or name and a quantity, plus a price or a total | Semicolons and decimal commas, a currency in the next unnamed column or in the heading (`Price (USD)`, `Charges (£)`), UK, US or ISO dates. If it guesses a column wrong, choose the columns yourself from the headings in the file |
| Exchange rates | A Bank of England database download (`DATE`, `XUDLUSS` and so on), HMRC monthly rates, or `Date, Currency, Rate` | Needed for trades priced in another currency with no pound value in the file. The app can also get the Bank of England's daily rates for you at the press of a button. At a pinch you can type one rate |
| Fund distributions | A fund's distribution history: ex-dividend date and pence per unit | For accumulation units the income is added to the cost of the units you held on each ex-dividend date |
| Holdings statement | Any positions file with a ticker, ISIN or name and a quantity | Checked against what your files add up to on that date, to catch a missing export |
| Price list | A ticker, ISIN or name and a price in pounds (or pence) | Used for today's prices when planning sales; not part of the gains |

The simplest layout is the template, `data/templates/template-trades.csv` (or **Download the template** in the app):

```csv
Date,Type,Ticker,ISIN,Name,Quantity,Price,Currency,Fees,Ratio,Account
14/05/2025,Buy,ABCD,GB00B0000001,Example Holdings plc,100,4.125,GBP,7.06,,General account
02/09/2025,Buy,WXYZ,,Example Corp,10,182.40,USD,1.50,,General account
11/03/2026,Sell,ABCD,GB00B0000001,Example Holdings plc,40,5.02,GBP,5.95,,General account
20/03/2026,Split,WXYZ,,Example Corp,,,,,4:1,General account
```

For what no file can tell it, **Corrections** takes opening positions (shares bought before your first export, at their total cost), splits your broker did not list, accumulation fund income typed in by hand, and takeovers or new tickers where shares were swapped for shares (the pool carries over with no sale).

## What you get back

- **Every sale matched**, with a coloured bar showing how much came from the same day, the next 30 days and the pool, one sentence per match, what a broker's average-cost figure would have said where the 30-day rule moved the gain, and the broker's own figure with the reasons it differs.
- **The tax year**: the numbers for the capital gains pages of the return (number of disposals, proceeds, allowable costs, gains and losses, separately for listed shares and for cryptoassets, in whole pounds with a copy button each), the taxable gain after the annual exempt amount and losses brought forward, losses to carry forward, an estimate of the tax at 18% and 24% (with the 2024-25 change on 30 October handled the cheapest way), the reasons you do or do not have to report, the deadline, and a checklist before you copy anything: files unread, rows skipped, rates missing, sales with no purchases behind them, exports that stop inside the 30 days after a sale, gaps between exports, statements that disagree, accumulation funds with no income added, transfers with no cost, and no income given.
- **Before 5 April**: the allowance left this tax year, how many shares of each holding would use it, and a plan of sales matched with the real rules. Regular purchases (a monthly investment) and share-plan releases are spotted from your history and put where they would fall, so a planned sale they would catch shows its real result.
- **Files to take away**: the computation for a year or every year (CSV), a printed computation, a summary to paste to an accountant, each pool line by line (CSV), one clean merged ledger in the template layout, calendar reminders (.ics) for the deadline, a loss claim and your planned sales, and a project file that reopens everything next year.

## Worked example: the sample investor

The app opens on an invented investor's eleven files as at 4 December 2026: two overlapping Trading 212-style exports, an Interactive Brokers statement in dollars, a share plan history, a crypto exchange history, a hand-kept crypto log, an older broker's statement, an ISA, an index fund's distribution history, a Bank of England rates download and a holdings statement. One opening position is entered under Corrections.

- It reads 110 trades in 8 holdings, counts 7 repeated trades once (six from the overlapping exports, one the hand-kept log repeats), leaves out 3 ISA trades, and cannot read 2 rows of the hand-kept log (one has "sometime in March" for a date, the other is a total line).
- **2025-26: 12 sales come to a taxable gain of £1,577.46 and about £283.94 of tax, due by 31 January 2027.** Gains of £5,391.03 less losses of £813.57 leave £4,577.46, over the £3,000 allowance, so the investor has to report. For the return: listed shares, 10 disposals, proceeds £23,655, allowable costs £22,099, gains £1,664, losses £108; cryptoassets, 2 disposals, proceeds £7,988, costs £4,969, gains £3,726, losses £707.
- The 30-day rule bites on the sale of 120 Larkspur Systems shares on 20 August 2025: 25 are matched with the ESPP purchase nine days later and 33 with the release on 15 September, before 62 come from the pool. The gain is £330.05; matched with the pool alone it would have been £637.73.
- The monthly fund purchase on 15 January 2026 catches the fund sale a week earlier. The Harbour Rail shares sold on 10 February 2026 and bought back the same day in the ISA are not caught, because ISA holdings are kept apart.
- The fund's distribution history adds income to the cost of its units on seven ex-dividend dates, £128.27 of it in 2025-26.
- Four 2025-26 sales carry the broker's own result. Together the brokers say £668.01; the rules give £628.21, so copying the brokers' figures would overstate the gains by £39.80. Back in September 2024 Trading 212 reported £143.17 on a Harbour Rail sale whose gain is £63.89, because a purchase 14 days later is matched first.
- The holdings statement for 30 November 2026 agrees with the files on all three holdings, and 10 of the 11 checks are clear (the two unreadable rows are the one to look at).
- **Before 5 April 2027**, £2,582.96 of the allowance is left. The investor's planned sale of 30 Larkspur Systems shares on 8 December 2026 was meant to realise a loss of £141.20, but the next quarterly release, due around 15 December, falls within 30 days, so the sale would be matched with the new shares and the loss would vanish. The app says so, and since a release cannot be moved, suggests selling after it, from 16 December (a sale on the release day itself is caught by the same-day rule).

## Why it matters

This is a digital financial literacy tool, the brief's third research theme. Capital gains is where people who have just started investing most often rely on a number they do not understand: the realised P&L in the broker's app. That figure is worked out per account at average cost, and the tax rules are different, so the number on the return is often wrong without anyone noticing. Section 104 does the job properly on your own files, shows its working, and puts the broker's figure next to it with the reasons they differ, so you can see why each figure is what it is instead of trusting it. It also matters for people with share plans, where releases every quarter and shares sold to cover tax make the 30-day rule bite all the time.

## How to use it

1. Download the branch from GitHub (**Code**, **Download ZIP**) and unzip it, or clone it.
2. Double-click `app/index.html`. It opens in your browser with the sample worked through. No internet connection, installation or account is needed.
3. Press **Work out your own gains**, then **Choose files** or drop your exports on the page. **Add exports** on the toolbar and the **File** menu do the same.
4. Check the **Statements** step: each file's layout and account, the rows it could not read, the decisions it made for you and what your exports cover. Add an opening position if a sale sold more than your files hold.
5. Read the **Tax year**: work through the checklist, type your income for a tax estimate, and copy the figures into your return. Use **Before 5 April** to plan sales, and **Take it with you** for the files.
6. Save the project to carry on next year.

### The Python companion

From the repository root (Python 3.8 or later, standard library only):

```bash
PYTHONPATH=companion python -m section104 report data/sample --out out          # every year: CSVs, summaries, calendar, report.html
PYTHONPATH=companion python -m section104 check data/sample                     # exits 1 if anything blocks the figures
PYTHONPATH=companion python -m section104 harvest data/sample --prices data/sample/prices-2026-12-04.csv --out out/harvest.csv
PYTHONPATH=companion python -m section104 merge data/sample --out out/ledger.csv
PYTHONPATH=companion python -m section104 reconcile data/sample
```

`report` reads a whole folder of exports (subfolders and Excel workbooks included), or a project file saved from the app. See `companion/README.md` for every option.

### Tests

```bash
node tools/build.js                                     # builds app/index.html from src/
node --test tests/*.test.js                             # the model, run from inside the built app
python -m unittest discover -s companion/tests          # the Python version, including agreement with the app
python tests/test_ui.py                                 # the app in a real browser (needs Playwright)
```

`data/sample/prices-2026-12-04.csv` holds the sample holdings' prices for `harvest`. `python tools/make_samples.py` makes the sample files again (seeded, so they come out the same) and `python tools/screenshots.py` retakes the screenshots.

## Screenshots

![Statements: eleven files with their layouts and accounts, what was read, and the decisions taken for you](docs/02-statements.png)

![Matching: the Larkspur Systems pool over time and each sale with its same-day, 30-day and pool matches and the broker's own figure](docs/03-matching.png)

![The tax year: report and pay by 31 January 2027, the taxable gain, the checklist and the figures for the return with copy buttons](docs/04-tax-year.png)

![Against your broker's own figures: four sales where the broker's realised result differs, and why](docs/05-broker-figures.png)

![Before 5 April: the allowance left, what selling each holding would do, and a planned sale caught by the next share-plan release](docs/06-before-5-april.png)

![Take it with you: the computation to download, print or copy, then the files for your records and for later](docs/07-take-it-with-you.png)

![The first screen on a phone](docs/08-phone-first-screen.png)

![The tax year on a phone](docs/09-phone-tax-year.png)

## Which language does what

| Part | Language | Lines (about) |
|------|----------|--------------:|
| The model: reading every layout and workbooks, the ledger, matching, tax years, checks, planning, exports (`src/model/`, the `MODEL START` block in the app) | JavaScript | 2,350 |
| The interface (`src/ui.js`, `src/styles.css`, `src/shell.html`, `src/pixels.txt`) | JavaScript, CSS, HTML, pixel drawings | 2,300 |
| The same model, ported to give identical results (`companion/section104/model.py`, `jscompat.py`) | Python | 4,250 |
| The command line, folder loading and the HTML report (`companion/section104/`, the rest) | Python | 1,450 |
| Tests (`tests/`, `companion/tests/`) | JavaScript and Python | 3,150 |
| Building the app and its icons, the sample data, screenshots (`tools/`) | JavaScript and Python | 775 |

The Python model is longer than the JavaScript because it carries small helpers (`jscompat.py`) that reproduce JavaScript's own behaviour exactly (rounding, number formatting, regular expressions, sort order), which is what lets the two be compared figure for figure.

## How it works

1. **Reading** (`02-read.js`, `08-xlsx.js`). A workbook is unzipped in the page and each sheet turned into CSV text. Each file's header row is found (skipping title lines), its layout recognised from its column names, and every row turned into one shape: date, buy or sell, holding identifiers, quantity, price, currency, pounds, fees and the broker's own result. Dates are read UK or US style from the whole column at once. Rows it cannot read are kept with their line number and reason.
2. **The ledger** (`03-ledger.js`). Tax-free accounts are set aside. Holdings are recognised across files by ISIN, then ticker, then name. Repeated trades in overlapping exports of one account (or a hand-kept log) are counted once; identical trades in two different accounts are kept. Foreign amounts are converted at the day's rate (or the last rate within a week). Splits that two brokers date a few days apart are counted once, and share exchanges join the old holding to the new.
3. **Matching** (`04-match.js`). For each holding, trades on one day are combined, then sales are matched with same-day purchases, then with purchases in the next 30 days (earliest first, earlier sales first), then from the pool at average cost, walking through time. Fund income is added to the pool's cost on each ex-dividend date, for the units held. Quantities are worked in units after any later split. The same sales are also matched with the pool alone, which is what separates the effect of the matching rules from everything else when the broker's figure differs.
4. **Tax years** (`05-tax.js`). Gains and losses per year, losses set against gains in the year, the annual exempt amount, losses brought forward used only down to the allowance, losses carried forward, the basic rate band from your income (with the personal allowance taper and any band extension), and the rates for that year.
5. **Planning and checks** (`06-plan.js`). Holdings now, shares to sell for a target gain, regular purchases found from the dates of past ones, planned sales matched with the real rules (with expected purchases added), the comparison with holdings statements, what each account's exports cover, and the checklist.
6. **Outputs** (`07-export.js`). CSVs with a guard against spreadsheet formulas, a plain-text summary, calendar files and the project file.

## Limitations

- Shares, funds, ETFs and cryptoassets only. Options, futures, bonds and gilts, residential property and unlisted shares are not handled.
- Takeovers paid partly in cash, demergers, rights issues, scrip dividends, equalisation and offshore non-reporting funds are not handled. Share-for-share exchanges, splits and consolidations are.
- Net-settled share plan releases (where shares are withheld rather than sold) are read as the quantity the file shows released.
- It works out the tax on gains only, using UK rates for the year. It does not do income tax on dividends, fund income, staking rewards or share-plan income, and it treats everyone as UK resident for the whole year.
- The app can fetch the Bank of England's daily rates when you press the button (through [Frankfurter](https://frankfurter.dev), free and keyless), and keeps them as an ordinary rates file in your project. They are middle rates, for the currencies the Bank publishes. The Python version stays offline: give it that file or the saved project. How far an export runs is judged from the dates in it (or an Interactive Brokers statement's period), since most exports do not say.
- Rates and allowances are built in up to 2026-27; later years reuse 2026-27's and say so.

## What could come next

- Takeovers paid in cash and shares, which split the pool's cost between the two by market value on the day.
- Reading PDF contract notes and annual statements, for brokers that offer nothing else.
