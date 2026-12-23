# Nothing underneath

**Redact bank statements, payslips, letters, spreadsheets and screenshots before you send them, so the details are really gone, and check documents other people blacked out.**

![The opening screen: a sample bank statement slipping out of an envelope, with one of its black boxes lifted and the sort code still under it in green](docs/1-opening.png)

## Who it is for and the job it does

Sooner or later most people have to send a document with something in it that the reader should not see. A letting agent asks for three months of bank statements and a payslip, but has no business knowing your account number or where you spend your money. A university wants proof of funds. A society committee shares a spreadsheet of members with a sponsor. A consultant passes a client's letter to a colleague. A student anonymises interview transcripts for a dissertation.

The usual way of doing it is to draw black boxes over the details in a PDF editor or in Word. That hides the details on screen and leaves them in the file: anyone can select the text under the box and paste it somewhere else, and some editors keep the whole earlier version inside the file as well. Word documents carry tracked deletions, comments and the author's name; spreadsheets carry hidden columns and sheets. Nothing underneath does the job properly:

1. **Black boxes.** The opening shows the problem on a real file: a sample statement someone "redacted" with boxes, with the account details still under them, read back the way anyone who receives it could read them. Press a box to lift it and see for yourself, then press "Now seal it properly": the sample is sealed on the spot, and this time there is nothing under any of them.
2. **What are you sending, and who is it for?** Put in your files and say who will read them. A letting agent needs your name, address, dates and amounts to stay readable; a stranger on a forum needs none of it. The choice decides what is looked for.
3. **What does it say?** Every page, with everything to take out highlighted: account and sort codes, card numbers (checked with the card formula), IBANs (checked with the bank formula), National Insurance and NHS numbers, phone numbers, email addresses, dates of birth, reference numbers, names after a title, addresses above a postcode, your own words (a name is also found as initial and surname, or surname first), words someone already blacked out, and on statements, what each payment was for, while the dates and amounts stay readable. Untick anything that should stay, or drag a box over anything it did not find, once or in the same place on every page.
4. **What else is in the file?** Everything the file carries besides its words: comments, tracked changes and the deleted words in them, hidden text, hidden sheets, rows and columns, the author's name, the folder it was saved in, a preview picture of an older version, attachments, scripts, hidden layers and earlier versions saved inside the PDF. Ticked items are taken out.
5. **Seal it, then hold it up to the light.** Each file is made again: PDF pages with something taken out are rebuilt as a picture with the boxes painted in, and the words you can still see are written back invisibly so the page can still be searched and copied. Pages with nothing to take out are kept exactly as they were. Word and Excel files have the details replaced inside the document. Then every sealed copy is read back and searched for every detail that went, and the result says so.
6. **Sent one by someone else?** Check a document someone else redacted: what is still under its boxes, text nobody can see, deleted words, unapplied redaction marks and earlier versions saved inside it, which you can save as their own file. "Redact it properly" puts it with your files with every leak already marked.

Everything happens on your own device. Your files are never uploaded anywhere; the page works with the internet switched off.

A box drawn here is a redaction, not a signature or certification. If someone needs to know a document is genuine, ask whether they accept a redacted copy before you send one.

## Using it on your own files

Open `app/index.html` in a browser (double-click it). It opens with the invented sample already worked through. Drop your own files on the "Redact your own document" slot (or anywhere on the opening), or on the files section, and they replace the sample.

**What goes in**

| Kind of file | What it reads | Awkward versions it copes with |
|---|---|---|
| PDF (`.pdf`) | Text with the place of every letter, annotations, form fields, attachments, bookmarks, layers, properties, earlier versions saved inside | Password-locked files (type the password; it stays on the device), scans and phone photos saved as PDF (no words to find, so draw boxes), turned pages, files cut short or with a broken table of contents (rebuilt, and every complete page rescued), long files (a 150-page statement reads in about ten seconds) |
| Word (`.docx`) | Body, headers, footers, footnotes, text boxes, comments, tracked changes, hidden text, words "blacked out" with highlighting, link addresses, picture descriptions, properties, template path, editing session codes | Words split across several runs, files cut short (read from the parts that survived) |
| Excel (`.xlsx`) | Every cell, shared strings, comments and notes, hidden sheets (including "very hidden"), hidden rows and columns, pivot table data stores, chart caches, the folder it was saved in, properties. A heading such as "Email", "Mobile", "Date of birth" or "Membership no" marks its whole column | Numbers saved without their leading 0 (the heading catches them), rich text, files cut short |
| Pictures (`.png`, `.jpg`, `.webp`, `.gif`) | The picture, turned the right way up | No words to search, so drag boxes over what should go |

Old `.doc` and `.xls` files, iPhone HEIC photos and zips get a plain message saying what to do instead.

**What you get back**

- A sealed copy of each file, named like `statement-march redacted.pdf`, singly or all in one zip.
- A record of what was taken out of each file and where (`redaction record.csv`), saying what kind of thing went (a sort code, a payment description) but never the detail itself, unless you ask for that.
- A printable record, and a short note to paste into the email the files go with, saying what was taken out and what was not.
- Your choices (who it is for, your words, words never to take out, boxes on every page, quality) as a small `.json` file, to drop on the page next month or give to the Python companion.
- From the check: the earlier version a PDF keeps inside it, as its own file.

## Worked example on the sample

The sample is invented: Mira Okafor is applying for a flat and the letting agent wants proof of income. Her bank, employer, landlord and every number are made up, and the phone numbers come from the ranges kept for drama.

- **The February statement** someone else "redacted" has **4 black boxes**, and the name and address, sort code, account number and IBAN are all still under them. It was also edited and saved on top of itself, and the earlier version inside still has a payment the editor retyped: "Payday advance Swiftcash Loans 250.00".
- **The March statement**, for a letting agent: 33 things to take out on 2 pages, including the sort code, account number, IBAN, card endings and 24 of the 26 payment descriptions (the salary and a refund are money in and stay readable), plus a note Mira wrote to herself as a PDF comment. Both pages are rebuilt; her name, address, dates and amounts stay, and stay searchable.
- **The March payslip**: her National Insurance number, employee number, the employer's PAYE reference and her bank details.
- **The landlord's reference letter** (Word): a tracked deletion still holding "There were two late payments in 2025", a comment saying "Mira asked me not to", a hidden deposit reference, her previous address blacked out only with highlighting, the landlord's phone and email, her date of birth, and a preview picture of the first page from before the edit.
- **Her budget spreadsheet** (Excel): a hidden "Card number" column, a hidden sheet of notes to herself, a comment, her account number in a cell, and the folder it was saved in (`C:\Users\mira.okafor\...`).
- **A banking app screenshot**, with boxes over the account details.

Sealing gives five copies and a stamp on each: "Nothing underneath", after reading each one back and searching for every detail removed (none found). The 2-page statement goes from 11 KB to about 300 KB, because rebuilt pages are pictures; the Screen setting (150 dpi, under "Sharpness and other choices") makes them smaller.

## Why it matters

People do this job with Adobe Acrobat Pro (a monthly subscription), with black highlighter in Word or Preview (which leaves every word in the file), or on free redaction websites, which means uploading the very bank statement you are trying to protect to a stranger's server, often with a watermark or a sign-up on the way out. Failed redactions turn up in court filings and leaked reports every year, nearly always for the reasons this tool checks: boxes drawn on top, tracked changes, hidden columns and earlier versions inside the file.

Doing it on your own device means the document never leaves it, there is nothing to pay for or sign up to, and you get proof, not just a picture that looks right.

## Opening the app and running the companion

**Browser app.** Download the branch (on GitHub: Code, Download ZIP), unzip it and double-click `app/index.html`. It is one self-contained file that works offline. To change it, edit the pieces in `app/src/` and run `python tools/build_app.py`.

**Python companion.** Python 3.10 or newer:

```
pip install -r requirements.txt
python -m underneath redact samples/statement-march.pdf samples/payslip-march.pdf --word "Ada Okafor"
python -m underneath redact "Statements to send" --rules "nothing underneath choices.json" --out sealed --note note.txt
python -m underneath check samples/statement-february-blacked-out.pdf --html report.html
python -m underneath find samples/reference-letter.docx --csv finds.csv
python -m underneath earlier samples/statement-february-blacked-out.pdf --out earlier
python -m underneath watch "To send" --out "Sent" --rules choices.json
```

`redact` seals whole folders of PDFs, Word documents and Excel workbooks with the same choices as the app, prints a summary and the note to send, and writes the record. It exits with 0 when everything is clean, 1 when something taken out was found again and 2 when a file could not be read, so it can sit in a script. `check` writes a self-contained HTML report with a picture of the worst page. `earlier` saves each earlier version inside one or more PDFs as its own file. `watch` seals anything put in a "to send" folder; a copy whose proof fails is put in a "needs a look" folder instead, never beside the copies that are safe to send.

**Tests.**

```
python tools/build_app.py
node --test tests/js/*.test.js
python -m unittest discover -s tests/py -t .
python -m unittest tests.ui.test_app
```

The JavaScript tests run the app's own model (cut out of `app/index.html`) in Node. The Python tests include an agreement test that runs the app's model and the Python companion on the same 700-odd inputs (texts, statements, inventories, rules, the sample Word file and workbook) and checks they give identical results, down to the bytes of every Word and Excel part. The browser tests drive the real page in headless Chromium: sealing and downloading every sample, opening a locked file, rescuing a damaged one, drawing a box on every page, working inside a frame and at phone width, with no console errors and no network requests.

`tools/make_samples.py` makes the sample files (seeded, so they are the same every time) and `tools/take_screenshots.py` takes the pictures below.

## Screenshots

![What are you sending: four purposes to choose from, beside the list of sample files with how much each has to take out](docs/2-what-you-are-sending.png)

![What does it say: the March statement with account details and payment descriptions highlighted, beside the list of finds and the statement lines choice](docs/3-what-it-says.png)

![The Word reference letter in its reading view, with the phone number, email, date of birth and the previous address that was only highlighted in black marked to take out](docs/4-word-letter.png)

![What else is in the file: a line for each file saying what is risky in it, with the reference letter opened to show its comments, tracked changes, hidden text and properties](docs/5-what-the-files-hide.png)

![Sealed and checked: each sealed copy with its size before and after, a Nothing underneath stamp, buttons to save, and a note to send with the files](docs/6-sealed-and-checked.png)

![Checking someone else's file: four black boxes with the words still under them, the earlier version inside and a button to redact it properly](docs/7-checking-someone-elses.png)

![The opening on a phone](docs/8-phone.png)

## Which language does what

| Part | Language | Roughly |
|---|---|---|
| Browser app: finders, page text, statements, ink checks, rescue, Word and Excel handling, rules, records (`app/src/model-*.js`) | JavaScript | 2,300 lines |
| Browser app: interface, reading PDFs with pdf.js, sealing with pdf-lib, checking (`app/src/ui-*.js`, `style.css`, `template.html`) | JavaScript, CSS, HTML | 2,550 lines |
| Python companion (`underneath/`): the same model, reading PDFs with pdfium, sealing with pypdf, folders, reports, earlier versions, watching a folder | Python | 5,300 lines |
| Tests (`tests/`) | JavaScript and Python | 3,000 lines, plus the agreement fixtures |
| Sample maker, app builder, screenshots (`tools/`) | Python | 900 lines |

The browser app is the one anyone can use. The companion is for jobs that come round every month: a folder of statements sealed in one go with saved choices, a check that fails a script when something leaks, an HTML report, every earlier version saved as its own file and a folder that seals what you drop in it.

## How it works

- **Finding.** Each page's text is rebuilt with the position of every letter (from pdf.js in the browser, pdfium in Python). The finders are regular expressions with checks where a number has one: the Luhn formula for cards, mod 97 for IBANs, mod 11 for NHS numbers, the issuing rules for National Insurance numbers. Bank details need their context (eight digits are only an account number next to "account" or a sort code). Addresses are found as the lines directly above a postcode that start at the same left edge, even when another column shares those lines.
- **Statements.** A transaction line starts with a date and ends with amounts. Whether it is money in or out is read from the column heading it sits under ("Paid in", "Paid out", "Balance"), or from how the running balance moved.
- **Seeing what a reader sees.** Each page is drawn and every letter's patch of the picture is measured. Writing always shows as a mix of light and dark; a flat patch where a letter should be means it is covered (a box) or invisible (white on white, or not drawn). That is how the check finds words under boxes, however the boxes were drawn.
- **Sealing a PDF.** Pages with anything to take out (or words nobody can see) are drawn at the chosen sharpness, the boxes are painted into the picture, and the letters still visible are written back as invisible text. Other pages are copied, stripped of comments, links to other pages, page data and thumbnails. The new file has no properties, bookmarks, attachments, scripts, forms or earlier versions.
- **Word and Excel.** The files are zips of XML. They are read as lists of tags and text, so only the words that change are touched: a detail split across several runs becomes one block, tracked changes are accepted, comments and hidden runs removed, hidden cells emptied, and shared strings nobody uses any more blanked so the originals are gone.
- **Proof.** Every sealed copy is read back and searched for every removed detail, as whole words and as whole numbers with any spacing ("40 12 77" counts as "40-12-77").
- **Rescue.** A PDF cut short gets a new table of contents built from its complete objects; a zip cut short is read part by part from the start.

The browser app inlines two open-licence libraries, compressed inside the file: [pdf.js](https://github.com/mozilla/pdf.js) 3.11.174 by Mozilla (Apache License 2.0) to read and draw PDF pages, and [pdf-lib](https://github.com/Hopding/pdf-lib) 1.17.1 by Andrew Dillon (MIT License) to write them. The fonts are Anybody and Public Sans, both under the SIL Open Font License. Copies of the licences are in `vendor/licences/`. The Python companion uses pypdf, pypdfium2 and Pillow.

## Limitations

- Words inside pictures (scans, photos, screenshots, logos) cannot be found, only covered by drawing a box. There is no text recognition.
- The finders are patterns, tuned for UK documents. They will miss a name with no title before it unless you add it, and can mark something harmless; that is why everything is shown for review before sealing.
- Rebuilt PDF pages become pictures: larger files, and text that is searchable but no longer vector-sharp. Only pages with something taken out are rebuilt unless you ask for all of them.
- The invisible text on rebuilt pages uses a standard font, so characters outside Western European alphabets are not written back (they are still covered or removed correctly).
- Word and Excel files embedded inside a Word document (often behind a chart) are listed but not cleaned; paste the chart as a picture in Word first.
- A locked PDF is unlocked in its sealed copy. Add a password again if you need one.
- It removes what it is told to and proves those details are gone. It cannot know that something you did not mark is sensitive.

## What could come next

- Text recognition for scans and screenshots, inside the page, so names in a photographed letter can be found too.
- PowerPoint (`.pptx`) and OpenDocument files, which hide the same kinds of things.
- Keeping vector text sharp on rebuilt pages by removing only the covered letters from the page's own drawing instructions.
