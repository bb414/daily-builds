# Fold here

**Lays out your own PDF or photos for the printer you already have: folded and stapled booklets, handouts with note lines, posters across several sheets, and cards or numbered tickets to cut out.**

![The first screen: the sample programme's first printed sheet lying on a cyan press bed with a magenta fold line across it, the result "14 pages fold into 4 sheets." beside it and a button to choose a PDF or photos](docs/1-first-screen.jpg)

## Who it is for and the job it does

Anyone who has a PDF and a home or office printer, and needs the PDF on paper in a shape it was not made in:

- **A society committee or a rugby club** printing a matchday programme or an event booklet: A4 pages become an A5 booklet that is folded once and stapled, with the pages in the right order on every sheet.
- **Students** printing a lecture's slides as handouts, three to a side with lines to write on, or six to a side for revision.
- **A small shop** printing a window poster bigger than A4 from ordinary A4 sheets, with overlaps to glue and a key that shows where each sheet goes.
- **Anyone running an event** printing business or membership cards, flyers, postcards or numbered raffle tickets with stubs, ten or more to a sheet with crop marks.

The hard part of this job is not the layout itself. It is that a booklet's page order on each sheet is counter-intuitive (sheet 1 of a 16-page booklet carries pages 16 and 1 on one side and 2 and 15 on the other), that print dialogs quietly shrink the pages, and that every printer flips paper differently. Fold here does the layout, then tells you exactly what to choose in the print dialog and what to do with the paper afterwards, and gives you a two-sheet test to settle which way your printer flips.

It all happens inside one web page on your own device: nothing you open is uploaded anywhere, and the page works offline.

## How to use it on your own files

Open `app/index.html` (double-click it). It opens on an invented sample, already laid out. **Choose a PDF or photos** (or drop them on the sheet) and pick what you are making: Booklet, Handouts, Poster or Cards. You can switch between them at any time and your pages are laid out again.

| What you can bring | What it does with it |
|---|---|
| PDFs from Word, Google Docs, PowerPoint, Keynote, Canva or InDesign, in any page size, mixed sizes or orientations | Fits each page to its place, turns landscape pages a quarter turn where that makes them bigger, and says what it decided |
| PDFs saved as spreads (two pages side by side) | Spots the single cover and the double-width pages and cuts each spread back into its two pages |
| PDFs exported with bleed and crop marks | Prints at the trimmed size the designer marked |
| PDFs locked against changes (open without a password but forbid editing) | Unlocks a copy on your device (RC4 and AES-128 and AES-256 locks) so the text stays sharp; a file whose maker turned printing off is refused; a file that needs a password asks for it |
| Scans stored sideways, and phone photos (JPEG with the camera's turning note, PNG, GIF, WebP) | Turns them the right way up and warns when a photo is too small for the size asked for |
| Downloads that stopped part way, web pages saved as `.pdf`, Word or PowerPoint files | Rescues what it can from a cut-short download; explains the rest in plain words (for Office files: save as PDF first, or use the companion with LibreOffice) |
| A saved job (`.foldhere.json`) | Reopens the settings and page order |

The page numbers you see everywhere are your own (a booklet's added blank pages are simply marked "blank"). In **The pages** you can drag pages into a different order, turn a page, leave one out or add a blank page; several files can be laid out together as one job, or each on its own with a print file each. **The sheets** shows every printed side, front and back, exactly as it will come out, with settings beside it (the few most people need, and **More settings** folded away) and **recipes** for jobs that come round again. **To the printer** gives you:

- **the print file** (a PDF, checked by opening it again), or for a printer that cannot print both sides, a fronts file and a backs file in a zip;
- **the print dialog settings** to choose (actual size, the paper, the edge to flip on), with where to find them in Chrome, Edge, Adobe Reader and Preview on a Mac;
- **the steps afterwards**, with small drawings: fold, nest, staple, trim, tape;
- **a two-sided test sheet** that shows which edge your printer flips on;
- **the job file**, to do it again next week or hand to the companion.

## A worked example on the samples

The samples in `samples/` are invented and made by `tools/make_samples.py`.

- **A 14-page matchday programme** (`brackenford-programme.pdf`, A4, with a landscape fixtures table on page 9) becomes **4 sheets of A4**: each page printed at 68% to fill half a sheet (A5), two blank pages placed before the back cover so the back stays the back, and page 9 turned a quarter turn. It warns that the 10.5 pt main text prints at about 7.1 pt, readable but small, and that A3 paper would keep the text at full size.
- **20 lecture slides** (`operations-lecture-slides.pdf`, one of them blank by mistake) become **4 sheets** with three slides to a side and ruled lines beside each, instead of 20 sheets. The 22 pt slide text prints at about 8.6 pt, and it points out that slide 12 looks blank.
- **An A4 shop poster** (`window-poster.pdf`) becomes **an A2 poster, 420 x 594 mm, on 8 sheets of landscape A4** with 10 mm overlaps, dashed lines to trim, labels A1 to D2 hidden in the overlaps and a key sheet. It also notices that the last row of sheets would carry only a 14 mm strip, and that a poster 3% smaller would need 6 sheets instead of 8.
- **A society card with a front and a back** (`case-club-card.pdf`, 85 x 55 mm) becomes **10 cards to a sheet** with crop marks, the backs placed in mirrored columns so they line up when the sheet is turned over. With the raffle recipe the same card becomes **200 numbered tickets on 25 sheets**: each ticket is numbered at both ends, in the space beside the design, with a dashed line to tear off the stub, and they are in cut-and-stack order, so one cut through the pile leaves every pile in number order.
- **The awkward files** in `samples/awkward/` (a programme saved as spreads, a locked handbook, a flyer with bleed, a sideways scan, a sideways phone photo, a cut-short download and a web page saved as `.pdf`) are each in the **Try an awkward file** menu on the first screen.

![The pages: the programme's file, what was decided and the pages in reading order, each with buttons to move, turn or leave it out](docs/2-pages.jpg)

![The sheets: settings on the left and every printed side on the right with page numbers in magenta, the blank pages marked, and a diagram of how the folded sheets nest](docs/3-sheets.jpg)

![To the printer: the yellow job ticket stamped "Ready to print" after saving the file, the print dialog settings and the illustrated steps for folding and stapling](docs/4-printer.jpg)

![The poster job: the finished A2 poster with the joins between the eight sheets marked in magenta](docs/5-poster.jpg)

![Numbered raffle tickets from the recipe: the first sheets, front and back, with each ticket's number shown in the proofs to check the cut-and-stack piles](docs/6-tickets.jpg)

![Handouts: three lecture slides to a side with ruled lines for notes](docs/7-handouts.jpg)

![A locked handbook opened on the device, with a plain note that it stays sharp and searchable](docs/8-locked-file.jpg)

![The first screen on a phone: the sheet, the result and the button to choose a PDF](docs/9-phone.jpg)

## Why it matters

People do this job with whatever is to hand, and most of it is worse than it needs to be:

- **Adobe Acrobat Reader** keeps its booklet and poster options in its print dialog, on a desktop computer only, and says little about which way to flip the paper. **Browsers** can put several pages on a sheet but cannot make a booklet, a poster or cards, and **Preview on a Mac** has no booklet option unless the printer's own software adds one.
- **Online imposition and "PDF to booklet" sites** upload your programme, handout or membership list to someone else's server, and often add watermarks or a subscription.
- **Word's "book fold"** only works for Word documents, and **copy shops** charge for something a home printer can do.

Fold here does it on the device you are using, free, with no sign-up and no watermark, and it explains its decisions so you can trust the result before using a ream of paper.

## The two versions

### The browser app (`app/index.html`)

One self-contained file. It works offline when double-clicked and inside a frame, and makes no outside requests. Everything is in this one file, including two open-licence libraries inlined in compressed form: **pdf.js** 3.11.174 (Mozilla Foundation, Apache License 2.0) to draw page previews and read text sizes, and **pdf-lib** 1.17.1 (Andrew Dillon, MIT License) to write the print file. The fonts are **Schibsted Grotesk** and **Azeret Mono** (SIL Open Font License 1.1). Their licences are in `vendor/licences/`.

The app is written in pieces under `app/src/` and joined by:

```
python tools/build_app.py
```

### The Python companion (`foldhere/`)

For folders, schedules and printers. It needs Python 3.10 or later with `pypdf` and `Pillow`; `pypdfium2` is optional (blank-page checks, thumbnails in reports, rescuing damaged files). Run `python -m foldhere` from this repository's folder, or install it with `pip install .` to get a `foldhere` command that works from any folder (for example the one your PDFs are in).

```
pip install -r requirements.txt
python -m foldhere make programme.pdf --job booklet -o programme-booklet.pdf
python -m foldhere make slides.pdf --recipe lecture-notes
python -m foldhere make week-*.pdf --job handout --per-sheet 6 --each -o handouts.zip
python -m foldhere make card.pdf --recipe raffle --number-count 300 -o raffle.pdf
python -m foldhere check poster.pdf --job poster --size A1
python -m foldhere batch flyers/ --job-file flyers.foldhere.json -o print/ --report report.html
python -m foldhere watch hot-folder/
python -m foldhere print programme-booklet.pdf --printer Office --flip short
python -m foldhere test-sheet --flip short -o test.pdf
python -m foldhere recipes
```

| Command | What it adds |
|---|---|
| `make` | The same layouts as the app from the command line; `--each` lays out every file on its own; Word, PowerPoint and OpenDocument files are turned into PDFs first with LibreOffice when it is installed |
| `batch` | A whole folder tree laid out the same way, with an HTML report of every file, its warnings and pictures of its first sheets |
| `watch` | A hot folder: drop a file into `booklet/`, `handouts/`, `poster/` or `cards/` and its print file appears in `done/` (a `job.json` in a subfolder sets its settings) |
| `print` | Sends the print file to a printer with `lp` at actual size and with the right two-sided setting, so the print dialog cannot get it wrong |
| `check` | Says what it found and exits 1 when something needs fixing, for scripts |
| `plan --json` | The layout as JSON (a booklet unless `--job` says otherwise) |
| `recipes` | Lists the recipes, the starting points for jobs that come round again |

Both versions plan every sheet identically: the tests run the browser's own code in Node and the companion on 51 shared cases and compare every number and sentence.

## Which language does what

| Part | Language | Lines (about) | What it does |
|---|---|---|---|
| `app/src/model/` | JavaScript | 2,100 | The layouts (booklet order, sections, creep, handout grids, poster tiles, card grids, numbering), checks, job files, recipes, reading file bytes, unlocking PDFs, the zip and the PDF writer |
| `app/src/ui/`, `style.css`, `template.html` | JavaScript, CSS, HTML | 2,500 | The page: reading files with pdf.js and pdf-lib, previews drawn from the same plan as the print file, the three views, saving |
| `foldhere/` | Python | 3,750 | The same model line for line, a pypdf writer, reading and measuring PDFs, the commands and the batch report |
| `tests/js/` | JavaScript (node:test) | 1,750 (90 tests) | The model, a folding simulation that checks every booklet reads 1, 2, 3... once folded, unlocking, and the writer checked with qpdf and pixels |
| `tests/py/` | Python (pytest) | 1,050 (223 tests) | The companion, its commands, and agreement with the browser's code |
| `tools/` | Python | 800 | Building the app, making the samples and locked test files, taking the screenshots |

## How it works

1. **Reading.** Each file is identified from its bytes, not its name. PDFs are opened with pdf-lib (page boxes, rotation) and pdf.js (previews and text positions); locked files are decrypted on the device first; photos are read for their size, resolution and turning note.
2. **Measuring.** Each page is drawn small to find blank pages and how close anything comes to the edge, and its text positions give the main and smallest text sizes, so the app can say how big the text will print.
3. **Planning.** A pure model works out every printed side: which page goes where, at what scale and turn, as a matrix from the page's own box to the sheet, plus cut, fold and crop marks, labels and numbers. For a booklet, sheet *s* of an *N*-page section carries pages *N - 2s* and *2s + 1* on the front and *2s + 2* and *N - 2s - 1* on the back.
4. **Previewing and writing.** The preview and the print file are drawn from the same plan. In the print file each page is copied as it is (a form XObject clipped to its box), so text stays sharp and searchable; nothing is turned into a picture unless the file is damaged beyond copying.
5. **Checking.** The print file is opened again to prove it reads and has every side, before it is saved.

## What is where

- `app/index.html` is the app; `app/src/` is its source, joined by `tools/build_app.py`. `vendor/` holds pdf.js, pdf-lib and the fonts exactly as published, with their licences.
- `foldhere/` is the Python companion; `pyproject.toml` lets `pip install .` make the `foldhere` command.
- `samples/` holds the invented sample files (made by `tools/make_samples.py`), with the awkward ones in `samples/awkward/`.
- `tests/fixtures/cases.json` holds 51 shared cases (made by `node tests/js/make-fixtures.js` from the samples) that both versions must plan identically; `tests/fixtures/locked/` holds the card locked seven different ways (made by `tools/make_locked_fixtures.py`).
- `docs/` holds the screenshots, taken by `tools/take_screenshots.py`.

## Running the tests

```
node --test tests/js/
python -m pytest tests/py
```

The Node tests set `FOLD_HERE_TEST_OUT` to choose where they write their sample print files (a temporary folder otherwise). Some tests use `qpdf`, `pdftoppm` and `node` when they are installed and skip themselves when not.

## Limitations

- The **print dialog has the last word.** Fold here cannot set your printer; the settings card says what to choose, and the test sheet shows whether the flip edge is right.
- **Creep** (inner pages sticking out of a thick booklet) is allowed for by moving inner pages towards the fold by one paper thickness per sheet; this suits trimmed booklets and is approximate.
- **Text sizes** come from the PDF's text; a scan without a text layer has none, so no text-size warning is given for it.
- **Office files** are not read in the browser; save them as PDF first (the companion converts them with LibreOffice when it is installed).
- **iPhone HEIC photos** cannot be opened by browsers yet; the app says how to share them as JPEG.
- Very large posters (A0 on A4 is about 25 sheets) are possible but fiddly to put together; the app suggests A3 paper.

## What could come next

- **Imposition for a print shop:** booklets with bleed and printer's marks, laid out on SRA3 for trimming.
- **A tiny zine fold:** eight pages from one sheet with a single cut, for flyers and guides.
- **A proof check:** photograph a printed sheet and check the page numbers are where the plan said.
