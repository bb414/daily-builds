# Order day

**Works out what each shop should order from each supplier this week, from your own till exports, stock count and product list, then checks the delivery when it arrives.**

Order day is for whoever does the ordering in a small business with more than one outlet: a sweet shop or café with a few branches, a students' union shop, a market stall with a lock-up. Every week (or twice a week) someone looks at what sold, looks at the shelves and writes the orders: how many cases of each thing from each supplier, delivered where, by when. It is usually done from memory and a messy spreadsheet, and it goes wrong in familiar ways: one shop runs out on Saturday while another has a box going out of date, an order falls just under the supplier's minimum, a count with a slipped finger holds back a whole line, and nobody checks the delivery note against what was ordered.

Order day does that job from the files you already have. It reads your sales and your count, learns how fast each product sells in each shop and on which days, moves stock between shops before buying anything, and gives you one purchase order per supplier in whole cases, each line with its reasons. When the delivery comes, it checks the supplier's note against the order and drafts the email asking for a credit.

There are two versions, built on the same model and checked against each other:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Your files are read on the page and never uploaded.
- **The Python companion** (`companion/`): the same plan from the command line, for a whole folder of exports at once, plus merging weekly exports into one history, replaying your own past weeks to choose how much spare stock to keep, and checking a delivery note. Standard library only.

![The first screen: the plan printed as a till receipt on the shop counter, one line per supplier order with the total, between a slip on how it works and a slip of things to check](docs/01-first-screen.png)

## How it looks

The plan is printed like a till receipt. The first screen is a receipt coming out of the till onto a dark green counter: what the app does, the sample's result in one sentence, one line per supplier order with its cases and total, and the button to plan your own order. On a wide screen two slips lie beside it, one on how it works and one listing what to check before sending. The six steps are a strip of tear-off tickets, and each step is printed on a long roll of thermal paper with torn zig-zag ends: dashed rules, totals on the right, headings in capitals, inverse black bands for suppliers and routes, and a barcode at the foot. Black ink is the plan, red ink is what runs short, a yellow highlighter marks what goes on this order, green is enough and violet is more than needed. Every control is a real button, box or menu drawn in the same ink. With motion allowed the receipt prints line by line and the slips slide in; with reduced motion everything is simply there.

## What you put in

Drop any of these on the Files page, in any order. Column names do not have to match: they are recognised from what people call them (Item, Product, Description; Qty, Units sold, Lineitem quantity; Location, Store, Outlet; and so on), and you can say which column is which if a guess is wrong.

| What | Typical source | Layouts it reads |
|------|----------------|------------------|
| **Sales** | Your till's item sales export, an online shop's order export, a hand-kept sheet | One row per item sold (with refunds as negative lines or as "Refund" rows, voids skipped, order-level fields carried down to later lines of the same order); one row per product per day; or one row per product with a column per day |
| **Stock count** | The till's inventory export, a count sheet, notes typed on a phone | Long (shop, product, on hand, best before, on order, counted on), wide (a column per shop), or a pasted list such as `salted caramel fudge - 7` |
| **Product list** | Your own list or the till's product export | SKU, name, category, supplier, case size ("12", "12 x 1", "pack of 12"), cost, shelf life, minimum on the shelf, status (active, end of season, discontinued) |
| **Supplier list** | Your own list | Order days ("Mon, Thu", "Mon-Sat", "Weekdays"), lead time ("2", "next day", "48 hours", "3 working days"), the days it delivers on if only some, minimum order, email, delivers to each shop or to the stockroom (by that word or by your stockroom's own name) |
| **Calendar changes** | Typed in the app or a small CSV | A date range, a shop or all, a category or product or all, and a change such as `+30%`, `-20%`, `x2` or `closed` |
| **Delivery note** | The supplier's note or invoice, on the Delivery page | Quantities in cases or units, prices per case or per unit, a shop column if it lists one |

Files can be CSV (comma, semicolon or tab separated, with or without a byte order mark), plain text, or Excel `.xlsx` workbooks (read on the page; each sheet with anything in it becomes a file). Dates are read in UK, ISO, US and written-out forms and as Excel serial numbers; amounts with currency symbols, thousands separators, decimal commas and brackets for negatives. Every row that cannot be used is listed with the reason. Templates for each kind of file are on the Files page and in `data/templates/`.

A few things it sorts out by itself and tells you about: product names that differ between files ("Choc Orange Fudge" is "Chocolate orange fudge 150g", "Vanila fudge" is "Vanilla fudge"), shop names that differ ("Station Rd" is "Station"), weekly exports that overlap (each shop-day is counted once, from the newer export), a second product list (it fills gaps without overwriting), days with no sales that look like the shelf was empty (left out of the average), unusually big days such as a party order (counted at a normal busy level), and a count taken a few days ago (sales since are taken off). When a guess is wrong you can say so on the Files page: join two shop names that are the same place, tick which place is the stockroom, or match a product name by hand.

## What you get back

- **Orders**, one docket per supplier: the order day and delivery day from the supplier's own calendar, every line in whole cases with "why" in plain English, the minimum order checked (and topped up with the lines that would run out soonest, never past their best-before date), an optional budget that trims spare stock first, and quantities you can type or step up and down, with any other product from that supplier ready to add. Take each one away as an **email draft** (`.eml`: Outlook opens it as a draft ready to send; other email apps open it as a message to send again or copy from), **text to copy**, a **CSV** for a supplier's portal, a **printed page** and a **delivery checklist**.
- **Moves**: stock to move between shops today (from a shop that would not sell it before its date, or has more than it needs until the delivery after next, to one that would run short), and the **van sheet** from the stockroom, as a pick list to paste into the team chat, a CSV or a printout.
- **Check before you send**: quantities that are many weeks of sales, counts that look like typos, products that sell in a shop but are missing from its count, old counts, sudden jumps in sales, and suppliers with no email address.
- **An order workbook** (`.xlsx`) with live formulas: change a number of cases in Excel and the units, costs, supplier totals and minimum-order checks follow.
- **Each shop's week**: what arrives when, what moves today and what to watch, ready to paste into each shop's chat.
- **A calendar** (`.ics`) of order days and deliveries, **the full working** as a CSV (every product in every shop, with the rate, the stock, the dates and the reasons), and an **out-of-date watch** list.
- **The delivery check**: lines short, over or missing, swaps sent instead, prices above your list, the credit to ask for and the email asking for it, and a goods-in record.
- **A plan file** (`.json`) that reopens everything, including your changes and the delivery check, next time.

## Worked example

The sample is an invented sweet shop with three shops (High Street, Station and a Market Hall stall that shuts on Sundays) and a stockroom, four suppliers and 32 products, with nine weeks of sales exported three different ways: an item-level till export, a daily summary from a different till that calls the shop "Station Rd", and a hand-kept sheet with a column per day and its own spellings. It is planned on Thursday 3 December 2026.

On the first screen: **two orders to send today worth £728.40, two more due by Wednesday and 14 units to move between shops first.**

| Supplier | Order day | Delivered | Cases | Total |
|----------|-----------|-----------|------:|------:|
| Tollgate Fudge Kitchen (to each shop) | Thu 3 Dec | Sat 5 Dec | 21 | £558.00 |
| Larkspur Bakehouse (fresh, to each shop) | Thu 3 Dec | Fri 4 Dec | 12 | £170.40 |
| Fernhill Wholesale (to the stockroom) | Fri 4 Dec | Mon 7 Dec | 15 | £400.08 |
| Quarry Lane Sweets (to the stockroom) | Wed 9 Dec | Sun 13 Dec | 63 | £942.60 |

A few of the things behind those numbers:

- High Street has 7 salted caramel fudge and sells about 7.2 a day, most on Saturdays, so it would run out on Friday before Saturday's delivery. It needs 28.9 to last until the delivery after (Wednesday) plus 16.9 spare: 4 cases of 12.
- Station sold no salted caramel fudge for four days in November. That run is too long to be chance, so it is treated as a stock-out and left out of the average rather than dragging it down.
- 11 rum and raisin fudge go from Market Hall to High Street in one move: 5 because High Street would run out before Saturday's delivery and Market Hall has more than it needs until Wednesday's, and 6 more that Market Hall can spare, so High Street buys no case.
- Quarry Lane delivers to the stockroom on Sunday 13 December, but stock only reaches the shops on Monday's van, so the order is measured from the van, not the delivery, and the Christmas rush from 12 December is allowed for.
- The checks catch the two deliberate mistakes in the sample count: Station's dark chocolate counted as 240 (over 20 weeks of sales, a slip for 24), which is held back from the moves until it is checked, and peanut brittle missing from the Market Hall count.

On the Delivery page, the sample's note from Tollgate is a case short of salted caramel fudge at High Street and charges £2.25 a bar instead of £2.10, sends no clotted cream fudge to Station and a case of vanilla instead: **2 lines short (24 units), 1 price above your list and 1 item not on the order: ask for a credit of £58.80.**

The companion's backtest replays the last eight weeks of the sample's own sales at four spare-stock levels. At 95% the shops would have met 95.1% of demand and thrown away 257 fresh items; at 98%, 96.0% but 377 thrown away. It recommends 95% for fudge (98.2% met, nothing thrown away) and for fresh bakes (97.2% met; 98% would meet 98.8% but throw away 377 instead of 257), and points out that for chocolate more spare stock made little difference, so the gaps are down to how often it is ordered and sent out on the van.

All of these figures come from running the tool on the sample; the tests check the headline ones.

## Screenshots

![Shelves: every product in every shop, coloured by whether it runs short, is on this order, has enough or more than it needs, with one picked to show its weeks of sales, the forecast and the reasons](docs/02-shelves.png)

![Moves: what to move between shops today and why, and the van sheet from the stockroom](docs/03-moves.png)

![Orders: the total, the checks to look at before sending, and one docket per supplier](docs/04-orders-and-checks.png)

![An order docket with the minimum order bar, quantities you can change and the reasons for one line opened](docs/05-order-docket.png)

![Send: today's list in order, everything to take away, and each shop's week ready to paste](docs/06-send.png)

![Delivery: the supplier's note checked against the order, with the credit to ask for](docs/07-delivery-check.png)

![Files: what each file was read as, rows left out and why, names matched by spelling, and the shops found](docs/08-files.png)

![The first screen on a phone](docs/09-phone-first-screen.png)

![The orders on a phone](docs/10-phone-orders.png)

## Using it on your own files

1. Download this branch (on GitHub, **Code**, then **Download ZIP**) and unzip it, or clone it.
2. Double-click `app/index.html`. It opens with the sample worked through.
3. Press **Plan your own order** and drop in your files: at least your sales and a stock count; a product list with suppliers and case sizes turns the plan into orders. The sample is put away as soon as your first file arrives.
4. Look at the Files page: check anything listed as left out, the names matched by spelling and the shops found, and join or match anything it got wrong. Open **Settings** if your order date is not the day after your last sale, or to change how rarely you are willing to run out.
5. Work through Shelves, Moves and Orders, change any quantity you disagree with (or add a product the plan left out), then use Send to take everything away. Save the plan file to reopen it next time, or when the delivery arrives.

Nothing you load leaves your device: there are no network requests at all, which the tests check.

## The companion

Python 3.9 or later, standard library only. From the `companion` folder:

```bash
cd companion
python -m order_day plan ../data/sample                  # plan a folder: orders, email drafts, workbook, report.html
python -m order_day check ../data/messy                  # only say what each file was read as
python -m order_day merge exports/ --out history.csv     # join weekly exports into one history, counting each day once
python -m order_day weekly this-week/ --history history.csv   # merge then plan: the one command for every order day
python -m order_day backtest ../data/sample --save-settings levels.json   # replay past weeks to choose spare stock
python -m order_day goods-in --plan order-day-2026-12-03/plan.json --supplier tollgate --delivery ../data/deliveries/delivery-note-tollgate.csv
```

`plan` writes a dated folder: a folder per supplier with its order CSV, email draft and delivery checklist; all orders, the working, moves, the pick list and the out-of-date watch as CSV and text; the calendar; the order workbook; each shop's week; `plan.json` (which the app opens); and `report.html`, one printable page with everything. Each command has `--help` with an example. Exit codes: 0 when it worked, 1 for a problem with the command or a file, 2 when there were no usable sales or stock files.

What it adds to the app: whole folders of exports in one go; `merge` and `weekly` for the habit of exporting the last week or two every week (overlapping days are taken once, from the newest export, and merging again changes nothing); `backtest`, which replays your own last weeks day by day with the plan's own rules at several spare-stock levels and recommends a level per category, written as a settings file the plan reads; and `goods-in` for checking a delivery from the command line.

## Which language does what

| Part | Language | Lines (about) |
|------|----------|--------------:|
| The model: reading files, demand, moves, orders, checks, deliveries and every export (`src/model/`, the `MODEL START` block in the app) | JavaScript | 3,660 |
| The interface (`src/ui.js`, `src/styles.css`, `src/shell.html`) | JavaScript, CSS, HTML | 2,490 |
| The same model, ported to give identical results (`companion/order_day/model.py`) | Python | 5,220 |
| The command line, folders, merging, the backtest, the report (`companion/order_day/`, the rest) | Python | 2,690 |
| Tests (`tests/`, `companion/tests/`) | JavaScript and Python | 2,950 |
| Building the app, the sample data, screenshots (`tools/`) | JavaScript and Python | 960 |

The Python model is longer than the JavaScript because it carries small helpers that reproduce JavaScript's own behaviour exactly (rounding, number formatting, regular expressions, sort order), which is what lets the two be compared figure for figure.

## How it works

**Reading.** Each file is parsed as CSV (the separator is found from the lines), then its header row is found and each column given a role by matching its heading against the names people use. The kind of file is the one whose distinctive columns match best. Readers for each kind turn rows into records and keep every row they cannot use with its reason. Workbooks are unzipped on the page and their sheets turned into CSV first.

**Putting it together.** Shop names are joined up when their words match once "road", "street" and the like are set aside. Products are matched by code, then by name: the words are compared after expanding abbreviations ("choc"), allowing a one-letter typo, ignoring pack words ("bar", "tin") and treating different sizes as different products. Overlapping sales exports are resolved shop by shop and day by day.

**Demand.** For each product in each shop: the shop's weekday pattern comes from all its sales (closing days are spotted from days with no sales at all), runs of zero sales too long to be chance (less than one in a thousand) are left out, unusually big days are counted at a busy-day level, and the daily rate is a weighted average that leans a little towards recent weeks. Calendar changes multiply future days. How much daily sales swing is measured too and sets the spare stock.

**Stock over time.** Stock is followed day by day under the expected sales: oldest best-before dates sell first, anything past its date is thrown away, and deliveries arrive on their day. This one simulation answers when a line runs out, what it would waste, and what is left when the next delivery comes.

**Moves.** Before buying: stock that would go out of date where it is goes to a shop that would sell it in time; shops that would run short before their delivery are topped up from shops with more than they need until the delivery after; and spare stock is used instead of buying. A product never moves both ways, moves of one product between the same two shops are made as one, and a count that looks like a typo gives nothing away until it is checked.

**Orders.** From each supplier's order days, its lead time (in calendar or working days) and the days it delivers on come the next order day, its delivery and the delivery after. The order covers expected sales between the two deliveries plus spare stock (the swing in sales over the whole period, at the chosen service level), less what will be left when it arrives. Lines that keep a week or less aim a little lower (90% at most, unless their category has its own level), since their spare stock goes in the bin. It is rounded to cases, cut back to what will sell before its best-before date, topped up to the supplier's minimum and trimmed to any budget. Suppliers that deliver to the stockroom are ordered for all shops together, measured from the van that takes stock to the shops, and the van sheet sends each shop enough until the van after.

**Checking a delivery.** Note lines are matched to order lines by code, then by name, and by shop when the note says which. Quantities in cases become units, prices per case become prices per unit (or whichever reading is nearer your list cost when the note does not say), and each line is compared.

**Two languages, one answer.** The app's model is one marked block in `app/index.html`. The tests run that block in Node.js on the same inputs as the Python port (the sample, every messy file, many settings, saved choices, workbooks and delivery notes) and require every number, sentence and exported file to be identical.

## Tests

```bash
node tools/build_app.js                                # build the app from src/
node --test tests/*.test.js                            # the model, run from the built app
python3 -m unittest discover -s companion/tests        # the companion, and agreement with the app
python3 -m unittest tests/test_ui.py                   # the app in headless Chromium (needs Playwright)
```

The model tests cover dates, numbers, names, CSV, every reader and layout, the sample's stock-outs and party order, moves, orders, settings, overrides, budgets, checks, deliveries, the workbook and every export. The companion tests run every command on the sample and on messy folders, the merge rule, the backtest (including a small history where the right answer is obvious) and the agreement with the app. The browser tests drive every view, upload files including an Excel workbook, download and open the exports, save and reopen a plan, run inside a frame like the portfolio site's, check phone width, reduced motion and a till export of nearly 50,000 rows, and fail on any network request or console error.

## Why it matters

- **Retail operations and forecasting.** Ordering is where forecasting meets money: too little and the shelf is empty on Saturday, too much and it goes in the bin. This is the weekly job behind running a growing chain of confectionery shops, done from that business's own exports rather than from a model of an invented one.
- **Why AI and analytics stall at the pilot stage.** Forecasting pilots often show a better accuracy number and then change nothing, because the forecast never reaches the order. Here the forecast is only a means: what comes out is the order, in cases, with each line explained, a person able to change any of it, and checks on the inputs that would quietly spoil it.
- **Decisions that explain themselves.** Every line says why it is there, what was left out of the average and what would have happened without the move, so the person signing the order can disagree with something specific.

## Limitations

- It forecasts from your recent sales and the calendar changes you give it. It does not know about promotions, the weather or a new competitor unless you add them as calendar changes.
- Recorded sales stand in for demand: on a day a shelf was empty, what customers would have bought is unknown. Long runs of no sales are left out, but short ones are not.
- The stockroom is treated as able to send any shop what it needs on a van day; van capacity and routing are not modelled.
- Moves happen on the order day and are assumed to arrive the same day.
- One stockroom is supported; several are treated as one.
- `.xls` (the old Excel format), Numbers and OpenDocument files need saving as `.xlsx` or CSV first.
- Prices are compared in your list's currency; there is no VAT handling.
- The sample shops, suppliers, products and sales are invented, and the supplier email addresses use the reserved `.example` domain.

## What could come next

- A **look back**: open last week's plan file with this week's sales to see, line by line, what was forecast against what sold and where the shelf ran empty, and let that tune the spare stock automatically.
- **Supplier price lists**: read a supplier's price list to keep costs current and spot price rises before the invoice does.

## Files

- `app/index.html`: the app, built by `node tools/build_app.js` from `src/` (fonts, model, interface and the compressed sample are all inside it).
- `src/`: the app's source: `model/` (six parts, joined into one block), `ui.js`, `styles.css`, `shell.html` and the font.
- `companion/`: the Python companion and its tests.
- `data/sample/`: the worked example; `data/messy/`: awkward files that prove the import copes (semicolons and totals, a pasted count, a wide count, an online shop's order export, another product list layout, a workbook and a file that is not a spreadsheet); `data/deliveries/`: the sample delivery note; `data/templates/`: empty templates. All made by `python3 tools/make_sample.py`, which is seeded, so running it again gives the same files.
- `tests/`: the model tests (Node.js) and the browser tests (Playwright).
- `tools/`: building the app, the shared loader for tests, the cross-language dump, the sample generator and the screenshots.
- `docs/`: the screenshots above.

The font is JetBrains Mono (regular, bold and extra bold, Latin subset from the Fontsource package), under the SIL Open Font License 1.1 (licence in `src/fonts/OFL-jetbrains-mono.txt`).
