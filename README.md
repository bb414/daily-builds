# One PDF, please

**Paste what you were asked for, drop in your files, and get the one PDF they will accept: right order, right size, numbered, named and checked line by line, all on your own device.**

Someone sends you an email or an upload page: *"a single PDF, no larger than 1 MB, in this order: transcript, certificate, CV (two pages at most), two references. Number the pages. Name it Surname_Firstname_ApplicationNumber.pdf."* What you have is a 1.6 MB scan with a blank back page and one sheet lying on its side, a phone photo called IMG_5521, a CV that grew a third, empty page, and a referee who sent a Word file.

This tool reads the request itself, sorts the files into it, and shows its answer under their own words. Your files are opened and combined in the page on your computer or phone and never uploaded, which is the main difference from the merge-and-compress websites.

![The first screen, in three numbered parts: 1, what they asked for, the request on a sheet of white paper with each requirement highlighted and answered underneath (8 pages, 949 KB, pages 1 and 2, all A4, no password); 2, your files, each with the document it became; 3, the one PDF, with the verdict "Ready. Everything highlighted is met". Coloured index dividers run down the right-hand side](docs/1-the-ask.jpg)

## Who it is for and the job it does

- **Applicants** for jobs, courses, visas and flats, who upload the same handful of documents to a different set of rules every time.
- **Students** handing in coursework with a candidate number on every page and their name on none, or appendices labelled A, B, C.
- **Society treasurers, team captains and small businesses** sending a month of receipts, a claim, or a bundle of forms.
- **Whoever has to collect the packs**: the companion command line tool does a whole folder of people at once and writes the chasing messages.

The job has five parts, one behind each coloured divider in the app:

1. **Start.** Two things go in and one comes out: what they asked for, your files, and the one PDF. Paste the email or the upload page's instructions, word for word. It finds the rules in them (one file or several, size limit, page limit, paper size, page numbers and where, contents page, bookmarks, labels, candidate number, anonymity, colour, resolution, file name) and the list of documents with their order, and highlights each one. Under each phrase is what your pack does about it: a tick, a cross, or a question mark for the things only you can check, such as "signed" or a deadline. A file whose name says nothing, such as scan0043.pdf, waits in the list of files with a menu beside it to say what it is.
2. **Pages.** Every page laid out under the document it belongs to. Files are matched by name and by what is written on them; a file that holds several documents is divided; blank sheets are left out; sideways pages are turned. Everything it decided is listed and can be undone. Drag pages, or pick them and turn, move, leave out, repeat, cut in half (a book laid open on the scanner), trim, or fix a scan that did all the fronts and then all the backs.
3. **Numbers.** Page numbers in any of six positions, a line on every page, labels such as Appendix A or Exhibit 1 (with the letters they gave, if they wrote "Appendix B: transcript"), a contents page with working links, title sheets, and fitting odd paper sizes to A4. The page shown is the finished one, not a mock-up. Pages are only shrunk when something is already printed where the number has to go.
4. **Size.** What each document weighs before and after, the limit drawn to scale, and a sliding comparison of any scan as given and as finished. It squeezes only as far as the limit needs and spends every spare byte putting sharpness back where the most paper will show it. You can keep chosen documents sharp, remove colour, or turn plain text scans into crisp black and white.
5. **Hand in.** Your details fill in the file name they asked for. Save one PDF, one for each document, or parts that each fit the limit. The finished file is opened again and its words compared with your originals. There is a covering note ready to paste, an email draft with the PDF already attached, and the pages as pictures or text.

![The Pages view: documents numbered in the order asked for, each with its pages, one page picked and a bar of things to do with it](docs/2-pages.jpg)

## Use it on your own files

Open [`app/index.html`](app/index.html) in a browser (Chrome, Edge, Firefox or Safari). It works offline. Press **Start with yours**, paste the request (or pick a common one), press **Read it**, and drop your files anywhere on the page, or choose them.

**What it reads**

| You have | What happens |
|---|---|
| PDFs | Typed, scanned, turned, oddly sized, with forms, bookmarks, links, comments or hidden layers. Links and bookmarks inside them keep working after pages move. Filled-in form answers are drawn on the page so they cannot be changed or lost. |
| Locked PDFs | It asks for the password (older RC4 and newer AES locks). The finished pack has none. |
| Damaged PDFs | Rebuilt from whatever survived, with a note to check nothing is missing. |
| Photos: JPEG, PNG, WebP, GIF, BMP, AVIF | Turned the way the phone was held. Location and camera details are not carried into the PDF. |
| iPhone HEIC photos | Only in browsers that can open them (Safari). Elsewhere it says how to send them as JPEG. |
| TIFF from office scanners | Every page, including fax-coded ones. |
| Word documents (.docx) | Laid out again on A4: words, headings, lists, tables and pictures are kept, but line and page breaks may differ. If the exact look matters, save a PDF from Word and use that. |
| Text files, and zips of any of the above | A zip opens up into its contents. A text file that reads like a request is used as the request. |

Excel, PowerPoint, Pages and older Office files cannot be opened in a browser; it names the program and the menu to use. (The companion converts them, if LibreOffice is installed.)

There is no template to fill in. The request can be as messy as the real thing. If it misreads something, every setting can be changed by hand in the other views, and changing the wording later leaves the pages as you arranged them.

Your name, number and last five requests are remembered in that browser, so a form that comes round every month is one click away ("Used before"). **Forget them**, next to the list, clears it. Files are never kept.

**What you get back**

- The finished PDF (or a zip of several), with bookmarks, a title, no password, and nothing private left over from the originals' editing history.
- An email draft (`.eml`) with the note written and the PDF attached, for Outlook, Apple Mail or Thunderbird.
- A list of what is on which page (CSV), the pages as JPEGs, or the words as text.
- The whole pack as a zip, to finish later: drop it back on the page and everything is where you left it. It holds your files and any passwords you typed, so treat it as private.

![Your own files: a messier request for receipts, a claim form and photos, with what was decided about each file listed underneath](docs/6-your-own-files.jpg)

## A worked example

The app opens on an invented applicant's pack, already worked through. `samples/` holds the same files.

| File in | What it noticed |
|---|---|
| `Transcript scan 2026-12-03.pdf` (1.64 MB, 3 pages) | Page 2 is the blank back of page 1, so it is left out. Page 3 was scanned on its side, so it is turned. |
| `IMG_5521.JPG` (733 KB) | Its name says nothing, but it was the only file left and the degree certificate was the only gap. |
| `Malinova_CV_final_v3.pdf` | US Letter paper, fitted to A4. The third page is empty, so the CV is two pages, as they asked. |
| `english-test-result.pdf` | Landscape, and stays landscape. |
| `Reference - Dr Okafor.pdf` and `Reference - J Lindqvist.docx` | Two references, as they asked. The Word one is laid out as a PDF. |

Six files at 2.38 MB became **`Malinova_Tereza_204417.pdf`: 8 pages and 949 KB, under the 1 MB limit, with all 12 things they asked for met.** Untouched, the same pack would be 2.3 MB. To fit, the first transcript page kept its full 208 dots per inch and the other two pictures came down to 180, which still prints clearly. The transcript's third page has no colour in it beyond a pale tint behind the table heading, so it is stored in greys, which is most of its saving (ask for colour and it stays in colour).

![The Size view: two bars to scale showing 2.3 MB becoming 949 KB with the 1 MB limit marked, and a sliding before-and-after comparison of a scanned page](docs/4-size.jpg)

`samples/awkward/` has the difficult ones: a locked reference (the password is `sample`), a download that stopped early, a two-page TIFF from an office scanner, a book laid open on the glass, and one long file that holds a CV, a certificate and a reference. The first four are one click away in the app, under "What went in".

![The Numbers view: two finished pages side by side, with a small page to pick where the number goes](docs/3-numbers.jpg)

![The Hand in view after saving: what was saved, that it was opened again and compared, and the list of what they asked against what they get](docs/5-hand-in.jpg)

<img src="docs/7-phone.jpg" alt="The first screen on a phone, with the five dividers along the bottom" width="300">

## Why it matters

People do this job with a chain of free websites (one to merge, one to rotate, one to compress, one to add numbers), each of which takes a copy of their passport, transcript or bank statement, shows adverts, and wants an account or a subscription for the second file. The compressors work blind: they ask for "low, medium or high", not for "under 1 MB", and they blur the page that mattered to save bytes on the one that did not. None of them knows what was asked for, so the last check is done by eye, at five to midnight.

Doing it on your own device means nothing to upload, no watermark and no account. Starting from the request means the tool can check its own work against it.

## The companion: folders of people, every time

`companion/` is a command line tool in Python for the jobs a page in a browser is wrong for. It makes the same decisions as the app (the tests prove it) and adds:

- **`batch`**: a folder for each person in, a finished pack for each person out (a spreadsheet of names is matched to the folders, middle names and underscores and all), with a summary page of who is complete and who is missing what, a CSV, and a ready-to-send message for everyone who still owes something.
- **`check`**: judge a PDF somebody else made against the request, with an exit code a script can use.
- **`watch`**: rebuild the pack whenever the scanner drops another file in the folder.
- **Word, PowerPoint, Excel, OpenDocument and RTF files**, converted by LibreOffice when it is installed, with their exact layout.

```bash
pip install -r companion/requirements.txt      # pypdf, Pillow, cryptography
cd companion
python -m onepdf make ../samples --set surname=Malinová --set firstname=Tereza --set id=204417 -o ~/Desktop
python -m onepdf check ~/Desktop/Malinova_Tereza_204417.pdf --ask ../samples/what-they-asked-for.txt
python -m onepdf batch committee/ --ask request.txt --people members.csv -o packs/
python -m onepdf watch ~/Scans --ask request.txt -o pack.pdf
python -m onepdf ask request.txt               # just say what was understood
```

`make` uses a `.txt` in the folder as the request if it reads like one. `members.csv` can have any sensible column names (name, first name, number, email). Exit codes are 0 when everything is met, 1 when something is not, and 2 for a mistake in the command. `python -m onepdf make --help` lists every option.

![The companion's summary page for three people: one pack complete, two missing something, with the gaps named in a table](docs/8-companion-summary.jpg)

## Which language does what

| Part | Language | Lines, roughly |
|---|---|---|
| The browser app: `src/model/` (reading the request, planning, reading and writing PDFs, pictures, Word files) | JavaScript | 4,000 |
| The browser app: `src/ui/`, `src/style.css`, `src/index.html` | JavaScript, CSS, HTML | 1,800 |
| The companion: `companion/onepdf/` | Python | 4,400 |
| Tests: `tests/` and `companion/tests/` | Python, JavaScript | 2,350 |
| Building the app, the samples and the screenshots: `tools/` | Python | 680 |

The app is one file with nothing to install. The companion is there for folders, schedules and LibreOffice.

## How it works

- **The request** (`src/model/07-ask.js`) is read with patterns for the ways people really write rules, each one remembering where in the text it was found, which is how the answers end up under the right words. "Over 5 MB will be rejected" and "no larger than 5 MB" come to the same thing; "each" and "in total" do not. Limits are read strictly: 1 MB is 1,000,000 bytes, so the file passes whichever way the other side counts.
- **Matching** scores every file against every document asked for, by name, by the heading on its first page and by what it looks like (a CV has its sections; a photo is a photo).
- **Scans** are judged by arithmetic on a small grey copy: how much ink there is (blank or not), and whether the rows or the columns jump up and down more (upright or sideways). The straight left edge of the writing says which way to turn.
- **PDFs** are read and written by the app's own code. Pages are placed, not redrawn, so typed pages stay sharp text and scans keep their original bytes unless the limit forces otherwise. Anything that appears twice (a font, a letterhead) is stored once.
- **Squeezing** tries each picture at seven strengths, finds the gentlest common one that fits, then spends what is left on the pages where it shows most. Scans with no more than a faint tint are stored in greys, and the Size view says which.
- All of that runs in a background worker, so the page does not freeze. pdf.js draws the pages. The companion's `ask.py`, `plan.py` and `shrink.py` follow the JavaScript function by function.

`app/index.html` is built from `src/`, `vendor/` and `samples/` by `python tools/build_app.py`, which also opens the app once to fill in the first screen, so the result is there before any script runs.

### Tests

```bash
node --test tests/test_model.js                        # the app's model: locks, damage, pictures, pages, Word, limits
python -m unittest discover -s tests                   # the app in a real browser, and app against companion
python -m unittest discover -s companion/tests         # the companion
```

They need Node.js, and for the browser part Playwright for Python with Chromium, which takes about two minutes. The finished PDFs are opened with other people's software (pypdf in strict mode, and qpdf and poppler when installed), never only with the app's own reader. The agreement test runs the built app's model in Node.js on 80 or so request wordings, 400 invented jobs and the real sample files, and checks that the companion makes the same decisions.

## Limitations

- It reads the request with patterns, not understanding. Unusual wording can be missed, so read the highlights before trusting the ticks. Requests in other languages are not read.
- It cannot tell whether a certificate is genuine, a signature is real or a translation is certified. It says so next to those words.
- Scans have no words to search, so a name inside a scan is not found by the anonymity check. It says how many pages that applies to.
- Trimming or cutting a page hides the rest; it does not remove it from the file. This is not a redaction tool.
- A certificate-based digital signature cannot survive being combined with other pages. It warns you; keep the original too.
- It does not make PDF/A files, and tagged (accessible) structure is not carried over.
- Forty or more large scans can take up to a minute to squeeze. The page stays usable and says how far it has got.
- CMYK, JPEG 2000 and JBIG2 pictures go in as they are and are not squeezed in the app.
- The companion's JPEGs come from a different encoder, so its files are a little different in size (823 KB for the sample).

## What could come next

- Straightening phone photos of paper taken at an angle, before they go in.
- Reading the words in scans on the device, so scanned files can be matched and searched like typed ones.

## Licences

The app includes [pdf.js](https://mozilla.github.io/pdf.js/) 3.11.174 (Apache License 2.0) to draw pages and [fflate](https://github.com/101arrowz/fflate) 0.8.2 (MIT) to unpack them, both embedded in the file; their licences are in `vendor/`. The typefaces are Familjen Grotesk and Hanken Grotesk, under the SIL Open Font License (`vendor/fonts/OFL.txt`). The sample people, university, bakery and test centre are invented, and the sample files are made by `tools/make_samples.py` with a fixed seed.
