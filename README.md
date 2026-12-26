# Pocket edition

**Makes and mends e-books from your own files: EPUBs that Send to Kindle or Apple Books turned away, old Kindle .mobi files, Word and OpenDocument files, saved web pages, text files and two-column PDFs, ready for a Kindle, Kobo, Apple Books or phone.**

Pocket edition is for anyone with an e-reader or a reading app and a pile of things to read on it: students with a week's articles and lecture notes, people whose EPUB was refused by Send to Kindle with an unhelpful error, readers with old .mobi files their new Kobo will not open, and anyone who has tried to read a two-column PDF on a six-inch screen. You put your files on the pile; it reads each one, lists everything that was wrong with it and what it did about it, lets you check the title, author, cover and chapters, and gives you back clean EPUBs (or Kobo's .kepub.epub) with the Send to Kindle limits worked out for you.

Everything happens inside the page on your own device. Your files are never uploaded anywhere, which is the point: the websites that do this job ask you to upload your documents to a stranger's server, show adverts and cap how many files you can convert, and the desktop programs that do it well are large and hard to learn.

## Using it on your own files

Open `app/index.html` in any current browser (double-click it; it works offline). The page opens with a pile of invented sample files already worked through. Put your own files on the pile with the dashed box or by dropping them anywhere on the page: the samples come off the pile when you do.

**What it reads**

| Kind of file | What it copes with |
|---|---|
| EPUB (.epub) | The faults that get books refused: the mimetype file missing, compressed or not first, web-page codes such as `&nbsp;` in strict XHTML, tags left open, files named with backslashes or the wrong capital letters, pages listed but missing, pictures labelled as the wrong kind, no language, no identifier, a cover that is not declared, no contents, chapters too long for older readers, pictures too big for any screen, scripts, and stylesheets that force fonts, sizes, colours and margins on you. Downloads that stopped part way are rescued from the front of the file. Books locked with DRM are explained, not opened. |
| Old Kindle books (.mobi, .prc), Palm e-texts (.pdb) | PalmDOC compression, the details Amazon stores (title, author, language, cover), links between pages, page breaks as chapters. Newer AZW3-only books and DRM-locked books are explained. |
| Word (.docx), OpenDocument (.odt), Rich Text (.rtf) | Headings (including Czech, German and French style names) become chapters, with lists, tables, pictures, footnotes linked both ways, tracked changes accepted and comments left out. |
| PDF | Text PDFs are read with pdf.js and put back together as flowing paragraphs: columns read in order, running heads and page numbers taken out, words split by line-end hyphens joined, paragraphs that run across columns and pages joined, headings found by size, footnotes linked, bookmarks used as chapters, password-locked PDFs opened with the password you type. Scans with no text are explained. |
| Saved web pages (.html, .mhtml) | Just the article: menus, cookie banners, share buttons, adverts, newsletter boxes, related links and comments are left out; pictures saved in the page are kept and nothing is ever fetched from the internet. |
| Text (.txt) and Markdown (.md) | Any encoding (UTF-8, UTF-16, Windows-1250, Windows-1252, Windows-1251 and more, guessed from the letters), lines broken every few words joined into paragraphs, chapter headings found in several languages, Project Gutenberg headers set aside, straight quotes turned into the quotes the language uses. |
| FictionBook (.fb2) | Series and number, cover, epigraphs, poems and notes. |
| Zips of any of these | Each file inside goes on the pile. |

**What you get back**

- An EPUB 3 per book (with the older EPUB 2 contents as well, so every reader finds it), or a `.kepub.epub` for Kobo. Every file is read back after it is made to prove it opens cleanly, and the samples' outputs pass the official EPUB checker (epubcheck 5.4) with no errors or warnings.
- For Kindle: a plan that fits the books into emails of 25 files and 50 MB, and an email draft (.eml) with them attached, ready to send from your own mail program to your Send to Kindle address.
- The plain text of a book, a record of what was found and mended (.txt), a list of the pile for a spreadsheet (.csv), and the whole pile saved as one file to open again later with every change kept.

**The four parts of the job**, in the line under the pile:

1. **Errata**: everything that was wrong with the file you picked, grouped as *would be turned away*, *shows wrong*, *fights your reader* and *done on the way in*, each with what was done. Where there is a choice (the title, the language) you pick from what was found.
2. **Title page**: title, author (with how it is filed, such as "Berg, Anna van der"), language, series, publisher, date and description, and the cover: the book's own, a plain one made from the title and author in a cloth colour you choose, or a picture of your own.
3. **Chapters**: rename (the heading in the text changes too), reorder, join, split or leave out chapters, and bind several files into one book with one contents list (a week's reading in one file). The files you bind go inside the new book, so they are not made twice; *Take it apart again* puts them back, and *Take it off the pile* removes any file you added by mistake.
4. **Take away**: choose Kindle, Kobo, Apple Books or another reader, choose how big pictures should be (as they are, reader size, smallest, or black and white for e-ink), and make the books.

## A worked example

The sample pile has thirteen invented files, several broken on purpose (they are made by `tools/make_samples.py`):

- **kindle-said-no.epub** is the kind of EPUB Send to Kindle and Apple Books turn away. Pocket edition finds thirteen faults: seven that would get it refused (backslashes in its folder names, the mimetype file in the wrong place, files labelled as the wrong kind, `&nbsp;` and `&rsquo;` in strict XHTML, six tags not closed properly, a chapter named with the wrong capital letter, no language), five that would show wrong (a chapter listed but missing, a missing picture, a cover nobody declared, no contents, and the title "low_tide_FINAL_v3", replaced by "Low Tide at Saltmarsh" found on its title page) and one stylesheet forcing Comic Sans at 9 points in grey. The mended book reads back with no faults and passes epubcheck.
- **two-column-article.pdf** is a two-page working paper in two columns, with running heads, page numbers, a footnote and justified lines broken with hyphens ("accounta-ncy", "discipl-ine"). It comes out as 953 words of flowing text with its title and both authors found, the PDF's own title ("Microsoft Word - pilots_draft_v7.docx") ignored, four running-head and page-number lines taken out, six split words made whole, two paragraphs that ran across a column or page joined, and the footnote linked from its number.
- **povidka-cp1250.txt** is a Czech story saved in Windows-1250 with a line break every few words. It is read as Czech, its thirteen broken lines are joined, it is split into its three "Kapitola" chapters and its twelve straight quote marks become Czech „…“ quotes. Its shouted title "POSLEDNÍ VLAK DO LIPOVÉ" becomes "Poslední vlak do Lipové", keeping the capital on the place name because the story writes it that way.
- **lecture-notes.docx** comes from a Czech copy of Word (its headings are "Nadpis 1"); it becomes four chapters with its table, chart, footnote and tracked change, and the author Word recorded ("Owner") is set aside as a computer account, so the Errata asks you for the real one.
- **shop-locked.epub** is locked with Adobe DRM and **scanned-letter.pdf** is a scan with no text: both are explained rather than turned into empty books.

Across the pile: 13 files, 11 ready, 28 faults mended, 2 things that need you (the authors of the Word notes and the Markdown file) and 2 that cannot be made. Made for Kindle, all eleven books fit in one email (about 580 KB of the 50 MB allowed).

## Screenshots

![The first screen: a broken EPUB, mended, shown on a six-inch reader beside the pile of sample files](docs/1-the-mended-book.png)

![A two-column PDF working paper reflowed into flowing text on the reader](docs/2-a-pdf-reflowed.png)

![The Errata for the broken EPUB: what would have got it turned away, what would have shown wrong, and what was done about each](docs/3-errata.png)

![The Title page for the Word notes: title, author, language and series, with a plain cover made from the title](docs/4-title-page.png)

![The Chapters list with word counts and tools to reorder, join, split or leave out, and binding several files into one book](docs/5-chapters-and-binding.png)

![Take away: Kindle chosen, the books fit in one email, and eleven e-books made](docs/6-take-away.png)

![The first screen on a phone](docs/7-on-a-phone.png)

## Why it matters

Getting your own reading onto an e-reader should be the easy part of owning one, but it is where people give up. Send to Kindle answers a broken EPUB with a code such as E999 and no reason; Apple Books shows a page of XML errors; Kobo will not open .mobi at all; and a PDF set in two columns for A4 is unreadable at six inches. The usual fixes are a large desktop program with hundreds of settings, or a conversion website that wants your files uploaded, shows adverts, limits the size and the number of files, and sometimes adds a watermark. Pocket edition does the job on your own device, explains every change in plain English, and handles a whole pile at once, so it is as useful for one refused book as for a term's reading list.

## Running it

**The browser app** is the single file `app/index.html`. Download the branch from GitHub (Code, Download ZIP), unzip it and double-click `app/index.html`. It needs no installation and no internet connection.

**The Python companion** (in `companion/`) gives the same results from the command line and adds the jobs a browser page cannot do. It needs only Python 3.8 or later; Pillow (covers and pictures) and pypdf (PDFs) are optional extras listed in `companion/requirements.txt`.

```bash
cd companion
pip install -r requirements.txt          # optional: Pillow and pypdf
python -m pocket_edition check ~/Books --report report.html --csv catalogue.csv
python -m pocket_edition make ~/Downloads/reading --out ~/Books/ready --device kobo --pictures grey
python -m pocket_edition details --template details.csv ~/Books        # edit titles and series in a spreadsheet
python -m pocket_edition details --apply details.csv --out ~/Books/ready
python -m pocket_edition bind week7/*.docx week7/*.pdf --title "Week 7 reading" --out week7.epub
python -m pocket_edition kindle ~/Books/ready/*.epub --to you_123@kindle.com --eml drafts/
python -m pocket_edition watch ~/ToKindle --out ~/Books/ready
```

- `check` lists every fault in every book in a folder tree, writes an HTML report and a CSV catalogue, and exits with 1 when anything would be turned away, so it can run in a script.
- `make` mends and converts whole folders, keeping their sub-folders, skips files it has already made from the same bytes, and also opens a pile saved by the browser app with all its changes.
- `details` exports the details of every book to a spreadsheet and applies your edits back.
- `kindle` sends books to a Send to Kindle address by email (SMTP, password from the `POCKET_SMTP_PASSWORD` environment variable, never on the command line), in batches of 25 files and 50 MB, with a log so nothing is sent twice; or writes .eml drafts with `--eml`.
- `watch` makes e-books from whatever arrives in a folder.
- `pile` saves a pile file the browser app can open, `text` prints a book as plain text, and `summary` prints what was found in each file as JSON (the agreement test uses it).

**Tests**

```bash
node --test tests/test_model.js                    # the browser app's model, run straight out of app/index.html
python -m unittest discover -s tests               # the companion, and a check that both give identical results
EPUBCHECK_JAR=/path/to/epubcheck.jar python -m unittest discover -s tests   # also runs the official EPUB checker
```

The agreement test runs every sample through both versions (`node tests/summary.js FILE` against `python -m pocket_edition summary FILE`) and requires the same details, chapters, word counts, issues, plain text and the same files inside the EPUBs, byte for byte. The only things that differ by design are pictures: covers and resized pictures are drawn by the browser's canvas in the app and by Pillow in the companion, and the companion reads PDFs with pypdf rather than pdf.js.

## Which language does what

| Part | Language | Lines (roughly) | Does |
|---|---|---|---|
| `src/model/` | JavaScript | 3,900 | Reading every format, the checks and mends, the PDF reflow, writing EPUB and kepub, piles and email drafts. Runs in the page and in Node.js for tests. |
| `src/ui.js`, `src/style.css`, `src/page.html` | JavaScript, CSS, HTML | 1,450 | The page: the pile, the reader preview, the four sections, covers and pictures drawn with a canvas, PDFs read with pdf.js. |
| `companion/pocket_edition/` | Python | 8,000 | The same model, line for line, plus the command line: folders, reports, spreadsheets, sending to Kindle, watching a folder, Pillow pictures and covers, pypdf for PDFs. |
| `tests/` | JavaScript and Python | 2,100 | 46 Node tests and 78 Python tests, including the agreement and epubcheck tests. `tests/pdf_items.js` reads a PDF with the page's own pdf.js in Node and saves what it found in `tests/fixtures/`, so PDF reflow is tested in both languages on exactly the same input. |
| `tools/` | Python | 1,250 | The seeded sample-file generator and the script that builds `app/index.html` from `src/`. |

`app/index.html` is built from `src/` by `python tools/build_app.py`, which embeds the fonts, pdf.js and the sample files; the built file is committed so it can be double-clicked straight away.

## How it works

Every format is read into the same simple book: details (title, authors with their filing names, language, series), chapters as a small tree of safe HTML elements, pictures, a cover and a list of issues. A forgiving parser reads XML, XHTML and the HTML people actually save, counting every unclosed tag and unknown entity along the way; a sanitiser keeps meaning (italics, centred lines, notes, tables) and drops scripts, forms, remote pictures and anything a reader cannot use. Zips are read and written by the page's own code (with its own inflate and deflate), so a zip with its directory cut off can still be read from the front.

PDFs are the hardest case. The page reads the text pieces and their positions off each page with pdf.js; the model then finds the gutter between columns from where no text sits, builds lines from pieces sharing a baseline, removes lines that repeat at the top and foot of most pages, finds the body text size, treats smaller lines at the foot of a column as footnotes, and joins lines into paragraphs using the line spacing, first-line indents and short last lines. A hyphen at a line end is removed unless the hyphenated word appears whole elsewhere in the document.

Making a book writes a fresh EPUB every time rather than patching the old one: new file names, a new package file with both old and new cover declarations, both kinds of contents, a light stylesheet that leaves type and margins to the reader (with the book's own styles kept, minus the rules that fight your settings), links re-pointed to wherever their targets ended up, and chapters over 260 KB split for older readers. The identifier is made from the title and author, so making the same book again gives the same file.

## Limitations

- It does not remove DRM, and it never will: locked books are explained and left alone.
- PDFs: only the words come across. Pictures, charts and tables in a PDF stay in the PDF, scans need text recognition first, and unusual layouts (three columns, sidebars, text in boxes) may come out in the wrong order.
- Newer Kindle books that only exist as AZW3 (KF8) are not read; calibre converts them to EPUB.
- Old Word .doc files and Pages documents are not read: save them as .docx first.
- Reading happens on the page's main thread: very large books (hundreds of megabytes of pictures) make the page pause while they are read.
- The reader preview is a close approximation, not the exact layout of any particular device.
- Send to Kindle's limits (25 files and 50 MB per email, 200 MB on the web page) are Amazon's at the time of writing and may change.

## What could come next

- Reading AZW3 files, by parsing the skeleton and fragment tables Kindle uses.
- Carrying tables and figures across from PDFs as pictures cropped from the page.
- Text recognition for scans, kept on the device, once an open-licence engine is small enough to embed.

## Licences

pdf.js 3.11.174 (Mozilla Foundation) is embedded in the app under the Apache License 2.0 (`vendor/pdfjs/LICENSE`). The type is Atkinson Hyperlegible Next and Atkinson Hyperlegible Mono (Braille Institute of America) under the SIL Open Font License 1.1 (`vendor/fonts/OFL.txt`, `vendor/fonts/OFL-mono.txt`). Everything else is original to this project. The sample books, their authors, the society, the newspaper and the working paper are invented.
