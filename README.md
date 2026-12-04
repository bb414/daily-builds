# Section 104

**Works out the capital gains on the shares, funds and crypto you sold, matched the way HMRC matches them, straight from your own broker exports, and hands you the figures for your Self Assessment return.**

Section 104 is for anyone in the UK who sells investments held outside an ISA or pension: a student or graduate with a general investment account, an employee selling shares from a share plan (RSUs or ESPP), someone who has sold some crypto. Every year they have to work out their gains for the tax return, and it is usually done in a spreadsheet that gets the rules wrong. HMRC does not simply take what you paid for the shares you sold. Each sale is matched, in this order, with shares of the same holding bought **the same day**, then with shares bought in **the 30 days after the sale**, and only then with the **Section 104 pool**: everything bought before, at its average cost. The same holding in two accounts is one pool. Splits change the number of shares but not the cost. Brokers' own "realised gain" figures ignore most of this.

Section 104 does that job from the files you already have. Drop in the exports from every account, and it reads them, recognises each holding across brokers, counts overlapping trades once, converts dollars at the day's rate, matches every sale, explains each match in a sentence, and gives you the tax year's figures, whether you have to report, an estimate of the tax and the deadline. Then it helps you plan sales before 5 April to use the allowance, and warns you when a regular purchase or a share-plan release would catch a sale under the 30-day rule.

There are two versions, built on the same model and checked against each other:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Your files are read in the page and never uploaded.
- **The Python companion** (`companion/`): the same results from the command line, plus whole folders of exports at once, a multi-year HTML report, a pre-filing check that fails loudly, a sale planner for every holding and a merged ledger. Standard library only.

It is a working to check, not tax advice. See HMRC's helpsheet HS284 (Shares and Capital Gains Tax).

![The first screen: the headline Section 104 as a painted pool depth marker, the sample's result in one sentence, and the pool hall after closing](docs/01-first-screen.png)

## What you put in

Drop any of these into the **Statements** step, in any order and as many as you like. Columns are recognised by what people call them, and anything it cannot read is listed with its line number and the reason.

| What | Layouts it reads | Notes |
|------|------------------|-------|
| Broker trade history | Trading 212 (including stock split lines and pence prices), Freetrade, Interactive Brokers activity statements (the sectioned CSV, with splits from Corporate Actions and ISINs from Financial Instrument Information), Hargreaves Lansdown-style statements (the trade in the description, prices in pence) | ISAs, LISAs and pensions are recognised from the file name or the account column and left out, as HMRC leaves them out |
| Share plan history | RSU releases (at market value), shares sold to cover tax, ESPP purchases (at market value, with the price you paid noted) and sales | Usually in US dollars |
| Crypto history | Coinbase-style exports, including lines above the header, conversions between coins (a disposal and an acquisition), staking rewards and sends to your own wallet | Each coin is its own pool |
| Anything else | Any layout with a date, a buy or sell (or a signed quantity), a ticker or name and a quantity, plus a price or a total | Semicolons and decimal commas, a currency in the next unnamed column or in the heading (`Price (USD)`), UK, US or ISO dates. If it guesses a column wrong, choose the columns yourself from the headings in the file |
| Exchange rates | A Bank of England database download (`DATE`, `XUDLUSS` and so on), HMRC monthly rates, or `Date, Currency, Rate` | Needed for trades priced in another currency with no pound value in the file. At a pinch you can type one rate |
| Holdings statement | Any positions file with a ticker or ISIN and a quantity | Checked against what your files add up to on that date, to catch a missing export |

The simplest layout is the template, `data/templates/template-trades.csv` (or **Download the template** in the app):

```csv
Date,Type,Ticker,ISIN,Name,Quantity,Price,Currency,Fees,Ratio,Account
14/05/2025,Buy,ABCD,GB00B0000001,Example Holdings plc,100,4.125,GBP,7.06,,General account
11/03/2026,Sell,ABCD,GB00B0000001,Example Holdings plc,40,5.02,GBP,5.95,,General account
20/03/2026,Split,WXYZ,,Example Corp,,,,,4:1,General account
```

For what no file can tell it, the **Corrections** panel takes opening positions (shares bought before your first export, at their total cost) and splits your broker did not list.

## What you get back

- **Every sale matched**, with a coloured bar showing how much came from the same day, the next 30 days and the pool, one sentence per match, and, where the 30-day rule moved the gain, what a broker's average-cost figure would have said instead.
- **The tax year**: the numbers for the capital gains pages of the return (number of disposals, proceeds, allowable costs, gains and losses, separately for listed shares and for cryptoassets, in whole pounds with a copy button each), the taxable gain after the annual exempt amount and losses brought forward, losses to carry forward, an estimate of the tax at 18% and 24% (with the 2024-25 change on 30 October handled the cheapest way), the reasons you do or do not have to report, and the deadline.
- **Before 5 April**: the allowance left this tax year, how many shares of each holding would use it, and a plan of sales matched with the real rules. Regular purchases (a monthly investment) and share-plan releases are spotted from your history and put where they would fall, so a planned sale they would catch shows its real result.
- **Files to take away**: the computation for a year or every year (CSV), a printed computation, a summary to paste to an accountant, each pool line by line (CSV), one clean merged ledger in the template layout, calendar reminders (.ics) for the deadline, a loss claim and your planned sales, and a project file that reopens everything next year.

## Worked example: the sample investor

The app opens on an invented investor's ten files as at 4 December 2026: two overlapping Trading 212-style exports, an Interactive Brokers statement in dollars, a share plan history, a crypto exchange history, a hand-kept crypto log, an older broker's statement, an ISA, a Bank of England rates download and a holdings statement. One opening position is entered under Corrections.

- It reads 110 trades in 8 holdings, counts 7 repeated trades once (six from the overlapping exports, one the hand-kept log repeats), leaves out 3 ISA trades, and cannot read 2 rows of the hand-kept log (one has "sometime in March" for a date, the other is a total line).
- **2025-26: 12 sales, a taxable gain of £1,600.17 and about £288.03 of tax, due by 31 January 2027.** Gains of £5,391.02 less losses of £790.85 leave £4,600.17, over the £3,000 allowance, so the investor has to report. For the return: listed shares, 10 disposals, proceeds £23,655, allowable costs £22,076, gains £1,664, losses £85; cryptoassets, 2 disposals, proceeds £7,988, costs £4,969, gains £3,726, losses £707.
- The 30-day rule bites on the sale of 120 Larkspur Systems shares on 20 August 2025: 25 are matched with the ESPP purchase nine days later and 33 with the release on 15 September, before 62 come from the pool. The gain is £330.04; matched with the pool alone it would have been £637.73.
- The monthly fund purchase on 15 January 2026 catches the fund sale a week earlier. The Harbour Rail shares sold on 10 February 2026 and bought back the same day in the ISA are not caught, because ISA holdings are kept apart.
- The holdings statement for 30 November 2026 agrees with the files on all three holdings.
- **Before 5 April 2027**, £2,582.96 of the allowance is left. The investor's planned sale of 30 Larkspur Systems shares on 8 December 2026 was meant to realise a loss of £141.20, but the next quarterly release, due around 15 December, falls within 30 days, so the sale would be matched with the new shares and the loss would vanish. The app says so and suggests waiting until 8 January 2027 or buying in an ISA.

## Why it matters

This is a digital financial literacy tool, the brief's third research theme. Capital gains is where people who have just started investing most often rely on a number they do not understand: the "realised P&L" on the broker's app. That figure is worked out per account at average cost, and the tax rules are different, so the number on the return is often wrong without anyone noticing. Section 104 does the job properly on your own files and shows its working, so you can see why each figure is what it is instead of trusting it. It also matters for people with share plans, where releases every quarter and shares sold to cover tax make the 30-day rule bite all the time.

## How to use it

1. Download the branch from GitHub (**Code**, **Download ZIP**) and unzip it, or clone it.
2. Double-click `app/index.html`. It opens in your browser with the sample worked through. No internet connection, installation or account is needed.
3. Press **Work out your own gains**, then **Choose files** or drop your exports on the page.
4. Check the **Statements** step: each file's layout and account, the rows it could not read, and the decisions it made for you. Add an opening position if a sale sold more than your files hold.
5. Read the **Tax year**, type your income for a tax estimate, and copy the figures into your return. Use **Before 5 April** to plan sales, and **Take it with you** for the files.
6. Save the project to carry on next year.

### The Python companion

From the repository root (Python 3.9 or later, standard library only):

```bash
PYTHONPATH=companion python -m section104 report data/sample --out out          # every year: CSVs, summaries, calendar, report.html
PYTHONPATH=companion python -m section104 check data/sample                     # exits 1 if anything blocks the figures
PYTHONPATH=companion python -m section104 harvest data/sample --prices prices.csv
PYTHONPATH=companion python -m section104 merge path/to/exports --out ledger.csv
PYTHONPATH=companion python -m section104 reconcile data/sample
```

`report` reads a whole folder of exports (and subfolders), or a project file saved from the app. See `companion/README.md` for every option.

### Tests

```bash
node tools/build.js                                     # builds app/index.html from src/
node --test tests/*.test.js                             # the model, run from inside the built app
python -m unittest discover -s companion/tests          # the Python version, including agreement with the app
python tests/test_ui.py                                 # the app in a real browser (needs Playwright)
```

## Screenshots

![Statements: ten files with their layouts and accounts, the decisions taken for you, and the rows that could not be read](docs/02-statements.png)

![Matching: the Larkspur Systems pool over time and each sale with its same-day, 30-day and pool matches](docs/03-matching.png)

![The tax year: report and pay by 31 January 2027, the taxable gain, and the figures for the return with copy buttons](docs/04-tax-year.png)

![Before 5 April: the allowance left, what selling each holding would do, and a planned sale caught by the next share-plan release](docs/05-before-5-april.png)

![Take it with you: the computation, print, summary, pools, ledger, reminders and project file](docs/06-take-it-with-you.png)

![The first screen on a phone](docs/07-phone-first-screen.png)

![The tax year on a phone](docs/08-phone-tax-year.png)

## Which language does what

| Part | Language | Lines (about) |
|------|----------|--------------:|
| The model: reading every layout, the ledger, matching, tax years, planning, exports (`src/model/`, the `MODEL START` block in the app) | JavaScript | 1,700 |
| The interface (`src/ui.js`, `src/styles.css`, `src/shell.html`, `src/hero.svg`) | JavaScript, CSS, HTML, SVG | 1,550 |
| The same model, ported to give identical results (`companion/section104/model.py`, `jscompat.py`) | Python | 3,350 |
| The command line, folder loading and the HTML report (`companion/section104/`, the rest) | Python | 1,200 |
| Tests (`tests/`, `companion/tests/`) | JavaScript and Python | 2,000 |
| Building the app, the sample data, screenshots (`tools/`) | JavaScript and Python | 550 |

The Python model is longer than the JavaScript because it carries small helpers (`jscompat.py`) that reproduce JavaScript's own behaviour exactly (rounding, number formatting, regular expressions, sort order), which is what lets the two be compared figure for figure.

## How it works

1. **Reading** (`02-read.js`). Each file's header row is found (skipping title lines), its layout recognised from its column names, and every row turned into one shape: date, buy or sell, holding identifiers, quantity, price, currency, pounds and fees. Dates are read UK or US style from the whole column at once. Rows it cannot read are kept with their line number and reason.
2. **The ledger** (`03-ledger.js`). Tax-free accounts are set aside. Holdings are recognised across files by ISIN, then ticker, then name. Repeated trades in overlapping exports of one account (or a hand-kept log) are counted once; identical trades in two different accounts are kept. Foreign amounts are converted at the day's rate (or the last rate within a week), and splits that two brokers date a few days apart are counted once.
3. **Matching** (`04-match.js`). For each holding, trades on one day are combined, then sales are matched with same-day purchases, then with purchases in the next 30 days (earliest first, earlier sales first), then from the pool at average cost, walking through time. Quantities are worked in units after any later split. The same sales are also matched with the pool alone, to show what the rules changed.
4. **Tax years** (`05-tax.js`). Gains and losses per year, losses set against gains in the year, the annual exempt amount, losses brought forward used only down to the allowance, losses carried forward, the basic rate band from your income (with the personal allowance taper and any band extension), and the rates for that year.
5. **Planning and checks** (`06-plan.js`). Holdings now, shares to sell for a target gain, regular purchases found from the dates of past ones, planned sales matched with the real rules (with expected purchases added), and the comparison with holdings statements.
6. **Outputs** (`07-export.js`). CSVs with a guard against spreadsheet formulas, a plain-text summary, calendar files and the project file.

## Limitations

- Shares, funds, ETFs and cryptoassets only. Options, futures, bonds and gilts, residential property and unlisted shares are not handled.
- It does not do takeovers, mergers or other reorganisations other than splits and consolidations, rights issues, scrip dividends, accumulation fund income added to cost, equalisation, or offshore non-reporting funds.
- Net-settled share plan releases (where shares are withheld rather than sold) are read as the quantity the file shows released.
- It works out the tax on gains only, using UK rates for the year. It does not do income tax on dividends, staking rewards or share-plan income, and it treats everyone as UK resident for the whole year.
- Exchange rates come from the files you give it; it cannot fetch them.
- Rates and allowances are built in up to 2026-27; later years reuse 2026-27's and say so.

## What could come next

- Corporate actions beyond splits: takeovers for shares, and accumulation fund income added to the pool's cost.
- A side-by-side check of the broker's own realised gains report against these figures, sale by sale.
