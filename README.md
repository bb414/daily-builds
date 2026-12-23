# Dotted line

**Sign, initial and date your PDFs on your own device, then check the copy that comes back: no Adobe, no uploads, no account.**

Dotted line is for anyone who gets sent a PDF with "sign here" on it: a tenancy agreement, a society sponsorship deal, a club consent form, a job offer or a master's offer acceptance. It finds every place you need to sign, initial, date or print your name, puts your signature there, and saves a signed copy that keeps the original file intact inside it. When the countersigned copy comes back, it compares the two and tells you whether anything other than the signatures changed.

Everything happens in the page on your computer or phone. Your documents and your signature are never uploaded anywhere, which is the main difference from the free signing websites.

![The first screen: "Drop your PDF. Sign it. Save it." beside a line drawing of a sheet of paper that is the drop target, with a Choose a PDF button and a signature in blue ink on its dotted line; the five steps run along the bottom](docs/1-first-screen.png)

## Who it is for and the job it does

- **Students and renters** signing tenancy agreements, guarantor forms and offer letters, who currently print, sign, scan and email, or hand their documents to an upload-and-sign website.
- **Society committees and team captains** signing sponsorship agreements, venue bookings, equipment loans and consent forms, often several at once.
- **Anyone who receives a countersigned copy back** and wants to know it is the same agreement they signed.

The job has five steps, one per tab in the app, and a button at the foot of the screen always names the next one:

1. **Documents.** Bring in one or more PDFs. Each one is read and checked: how many pages, whether it is a scan, whether pages are stored turned on their side, whether it is locked with a password, damaged, or already carries someone's certificate-based digital signature. It then finds the places to sign and whose they are (the tenant's or the landlord's, the society's or the sponsor's), whether the label sits beside the line or under it, after an "X", or in a form field. Dates written as `__/__/____` count as one place, and the date goes between the slashes. Signing blocks laid out as a table (a row each for "Society president" and "Welfare officer" under Name, Signature and Date columns, or a first column headed "Position") are found too. Places someone has already filled in (typed, in ink, or in a form box) are left alone, the role you sign as is never one whose places are all done, and a copy that was signed with Dotted line before says who signed it and when. Tick boxes are offered but never ticked for you, a witness's places are left for the witness, and boxes such as "Date of birth" or "Emergency contact name" are never filled with your date or name. Hover over a marked place to see why it was found.
2. **Signature.** Make your signature and initials by drawing them, typing them in one of three handwriting styles, or lifting them from a phone photo of your signature on paper. Add your name, an optional position and how you write dates, and choose an ink. If other people sign on the same device (joint tenants, a member and the witness, a society's chair and treasurer), add them too, each with their own marks.
3. **Place.** Every place found is already filled for the role you sign as, and any other role can be given to someone in your kit (their own signature and name go in their places). Numbered dashed boxes show anything left, with the same numbers in the list beside the page. You can add, move, resize or remove marks with a mouse, a finger or the keyboard, and a place that is not yours (a parent's line on a form you sign as an adult, say) can be left empty. When a page has a set of lines each for two people in the same role (Tenant 1 and Tenant 2), it asks which set is yours and empties the others. For a form you sign every week or month, **Remember this form** saves where your marks go; the next copy is recognised (by its wording, its drawn lines or its file name pattern) and your marks go straight onto it, even when it is a scan.
4. **Save.** Each signed copy is made, opened again to prove it reads, and shown before and after with its size and fingerprint. Download them one by one or as a zip. Step 5 then offers each signed copy for checking against its original before you send it.
5. **Check a copy.** Put what you signed next to what came back. It lists every change to the wording, marks anything drawn outside the signing places, and says whether your original is still inside the returned file byte for byte. Pages are paired by their wording first, so a page slipped into the middle (or taken out) is named and the rest still line up. When the copy comes back as a scan (printed, signed and scanned), it is turned level, sized and lined up with your original, then compared ink for ink: handwriting in the signing places counts as filled in, and anything added or missing elsewhere is marked for you to read.

## Use it on your own files

Open `app/index.html` in a browser (Chrome, Edge, Firefox or Safari). It works offline. Press **Choose a PDF** or drop files anywhere on the page.

**What it reads**

- PDFs of any kind: typed documents with blanks (`______`) or dotted lines, PDF forms with fields (including empty signature fields), scans with no text at all (it finds the drawn lines instead), pages stored rotated or with an offset crop box, files that need a password (it asks), files locked against changes, damaged files that end early (it rebuilds them from what survived), and files already digitally signed by someone else (it warns you before adding anything).
- Your signature: drawn with a mouse, finger or stylus (pen pressure is used when there is one), typed, or a photo (JPEG, PNG or WebP, including phone photos stored on their side). iPhone HEIC photos cannot be read by browsers, and the app says how to share them as JPEG instead.
- A signing kit file (`.json`) saved from the app, so you only make your signature once.

**What you get back**

- A signed PDF per document, named `<name>-signed.pdf` by default (two other naming patterns are in the settings), or all of them in one `.zip`.
- By default the signed copy is the original file with your additions **appended** as a standard PDF update, so the original stays inside it byte for byte. You can choose a tidy rewrite instead. Locked files are rebuilt from pictures of their pages, and the app says so.
- A small signing record inside the file: who signed, when, where each mark is, and the SHA-256 fingerprint of the document before signing. When the other side signs the same copy with Dotted line, their record keeps yours inside it, so the file lists everyone who signed. You can add the record as a visible last page too.
- From the copy check, a plain-text report you can copy into an email or download.
- Your signing kit as a `.json` file to keep (it holds your signature and your saved forms, so keep it private), or remembered in that browser if you tick the box.
- A saved session (`signing-session-<date>.json`) holding the documents, every mark and your kit, to finish later or on another device. Drop it back on the page to carry on.

**About the signature itself.** Marks placed with Dotted line are a **simple electronic signature**: a picture of your signature on the page, which is what most letters, forms and tenancy agreements ask for. It is not a certificate-based digital signature, which needs a certificate from an issuing authority.

## Worked example

The app opens with invented samples already worked through:

- **A 7-page tenancy agreement** (`samples/tenancy-agreement.pdf`) with initials boxes for the tenant and the landlord on every page, a landscape inventory page stored as a rotated portrait page, a sentence on page 6 about signing (which it correctly ignores), and signature blocks on page 7. It finds **20 places**: 10 for the tenant and 10 for the landlord. It works out that the signer, Alex Morgan, is the tenant because page 1 names him as such, and fills his 10: initials on all 7 pages, then the signature, date and printed name. The signed copy is 33 KB, of which 7.5 KB is the untouched original.
- **A second person in the kit.** Sam Patel, the club's welfare officer, sometimes witnesses forms on Alex's laptop. On the membership form (one of the awkward samples below), giving the Witness role to Sam fills Sam's signature and name as well: 5 of 5 places, and the record names both signers.
- **A sponsorship agreement** (`samples/sponsorship-agreement.pdf`) with real form fields for the society and the sponsor. The society's four places, including the "Position" box, are filled, and those fields are flattened so they cannot be edited afterwards. The sponsor's four boxes are left empty and working, so the sponsor can fill them in, and opening the signed copy again finds exactly those four.
- **A phone scan of a club kit form** (`samples/kit-loan-form-scan.pdf`) with no text at all and a slight skew. Six drawn lines are found. The sample kit already has this form saved from a previous season, so it is recognised (all its drawn lines are in the same places and the file name follows the same pattern) and the name, signature and date go where they went last time. The parent or guardian lines and the squad number stay marked for you to choose.
- **The landlord's returned copy** (`samples/returned-tenancy-agreement.pdf`). The check finds 24 changes inside the signing places (both sides' initials, signatures, dates and names), and **two changes outside them: page 1 now says £775 where the original said £725**, once in the key terms and once in clause 2. Opened as a document to sign instead, it shows all 20 places as already filled (the names and dates from the text, the drawn signatures and initials from the ink) and places nothing over them.

The copy check also has a second sample pair: the kit form scan and the copy that came back from the club, filled in by hand and scanned again, turned the other way and 3% smaller. The check lines the two up (turned 1.5 degrees, 97% of the size), counts the handwritten name, signature and date as filled in, and marks the one other change: the club's newer form says lost kit is charged at "full price" rather than "cost".

Four awkward samples are one click away: a form that already carries the university's digital signature; a club membership form laid out the usual way (labels under the lines, "X" to sign by, a date written `__/__/____`, two tick boxes, a witness block, and a date of birth and emergency contact that must be left alone), where it fills exactly the member's name, signature and date and flags the two tick boxes; a download cut off part-way; and a locked agreement (its password is `sample`).

## Why it matters

Signing a PDF should not need a subscription. Today people print, sign and scan; pay for Adobe Acrobat; or use free signing websites that upload the whole contract (often with bank details, addresses and passport numbers in it) to someone else's server, limit you to a few documents a day, ask you to sign up, or stamp their name on the result. Dotted line does the same job without any of that: nothing leaves your device, there is no account, no limit and no watermark.

It also does two things most signing tools do not:

- **It keeps the original inside the signed copy.** Because your marks are appended as a PDF update, anyone can extract the exact file you were sent and see that nothing else was changed.
- **It checks what comes back.** A countersigned copy is easy to sign without rereading. The check compares every word and every page picture, and points straight at anything that changed outside the places to sign.

## Opening the app and running the companion

**The app.** Download the branch from GitHub (Code, Download ZIP), unzip it and double-click `app/index.html`. No installation or internet connection is needed.

**The Python companion** (`companion/`) does the jobs that suit a command line: signing a whole folder at once, checking a signed file's structure, and keeping a register of what has been signed. It needs Python 3.9 or later and two packages:

```bash
cd companion
python3 -m pip install -r requirements.txt
python3 -m dottedline spots ../samples/tenancy-agreement.pdf
python3 -m dottedline sign ../samples/ --kit ../samples/sample-kit.json --role Tenant --out signed
python3 -m dottedline verify signed/tenancy-agreement-signed.pdf --original ../samples/tenancy-agreement.pdf
python3 -m dottedline register signed --csv register.csv
python3 -m dottedline kit-from-photo ../samples/signature-photo.jpg --name "Alex Morgan" --out my-kit.json
```

- `sign` signs every PDF in a folder with your kit (saved from the app), with `--also "Witness=Sam Patel"` for anyone else in the kit who signs a role. It leaves alone copies you have already signed (named `-signed.pdf`, or carrying a Dotted line record with your name) and places someone has already filled in, never overwrites without `--force`, and writes `signing-log.csv` with what was found, filled and left for each file. It exits with 1 if any file could not be signed. Forms saved in the kit are used here too, so a folder of the same scanned form (a weekly timesheet, a monthly claim) is signed in your usual places even though the companion cannot read scans: it finds places from text and form fields only, not from lines drawn on a picture of the page.
- `verify` reads the signing record, confirms the original's fingerprint, and checks the appended update page by page: that every original content stream is still there unchanged and only new drawing was added. For a copy signed by both sides, `--original` can be the file before either signing. It exits with 1 when something is wrong, so it can sit in a script.
- `register` walks a folder of signed PDFs and writes one CSV row per document: who signed, when, the original's fingerprint and how it was saved. Useful for a society secretary keeping records of signed agreements.
- `kit-from-photo` lifts your signature from a photo exactly as the app does and writes a kit the app can open.

## How it looks

The app is drawn like a printed instruction manual: white paper, black line drawings, shadows hatched from one light and greys for anything secondary. The first screen is one thing, a sheet of paper to drop your PDF on, and it steps aside as soon as you start work. The worked sample sits under it, with a drawing that numbers what is found (under "What it finds, reads and writes"). Places to sign are dashed frames with small numbered labels, black for yours, grey for someone else's, outlined when it is your choice, and the same numbers run down the list beside the page. Changes in a returned copy are boxed and hatched in black, with a small marker at the corner. The one colour anywhere is the ink of a signature. Archivo is used for reading and DM Mono for the small numbers and fingerprints. On a phone the page you are signing can be zoomed to twice its size, and what you can do with a mark opens as a sheet of large buttons at the foot of the screen. With reduced motion asked for, nothing moves; otherwise the signature writes itself once and the sheets drift apart a little as you scroll.

## Screenshots

![The documents step with the awkward samples: a digitally signed offer form with its warning, a damaged download rebuilt from 5 surviving parts, and a locked file that will be rebuilt from page pictures](docs/2-documents-awkward-files.png)

![The marks step: details on the left, and a phone photo of a signature with its shadow and grey paper next to the ink lifted cleanly onto white](docs/3-your-marks-photo.png)

![The place step on page 7 of the tenancy: the tenant's signature, date and name placed, the landlord's places shown as grey dashed boxes with numbered labels that match the list beside the page, and all 10 of the tenant's places filled](docs/4-place-marks.png)

![The save step after downloading: two signed copies, each with before and after pictures, its size, checks that it opens and keeps the original byte for byte, and both fingerprints](docs/5-save-signed-copies.png)

![The copy check: the verdict "Page 1 says £775 where your original said £725" with the two changed lines listed in context](docs/6-check-returned-copy.png)

![The copy check side by side: page 1 of the original and the returned copy, with both changed rents boxed and hatched in black, each with a small marker at its corner](docs/7-check-side-by-side.png)

![The first screen on a phone, 390 pixels wide](docs/8-phone-first-screen.png)

![The place step on a phone, with the page fitted to the screen](docs/9-phone-place.png)

## Which language does what

| Part | Language | Lines | What it does |
|---|---|---|---|
| `src/model.js` | JavaScript | about 2,500 | The core: reading PDF structure, finding places to sign, geometry for rotated pages, pen strokes, lifting ink from photos, kits with saved forms and other people, records, writing signed PDFs as appended updates, saved sessions, and the copy check (including lining up scans). Runs in the browser and in Node. |
| `src/ui.js`, `src/style.css`, `src/index.html` | JavaScript, CSS, HTML | about 3,000 | The five steps, the signature pad, placing marks, previews and downloads. |
| `app/index.html` | (built) | | One self-contained file made by `tools/build_app.py` from `src/`, the two PDF libraries and the fonts. |
| `companion/dottedline/` | Python | about 4,150 | Folder signing (with saved forms and other people), structural verification, the register and kits from photos, with its own small PDF writer for the marks. |
| `tests/`, `companion/tests/` | JavaScript, Python | about 3,950 | Model and signing tests in Node, browser tests with Playwright, and Python tests including a check that both languages give identical answers from the same text, fields and lines. |
| `tools/` | Python | about 1,000 | The seeded sample generator, the app builder and the screenshot script. |

## How it works

- **Finding places.** pdf.js gives each piece of text with its position. Text is grouped into lines; runs of underscores or dots become blanks, labelled by the words before them ("Signature", "Date", "Print name", "Initials") and given a role from phrases such as "Signed by the Tenant" or "Landlord's initials", or from the nearest heading above. A header row naming Name, Signature and Date columns, with a person's role at the start of each row below it, becomes one place per column per row. Form fields are used directly, and a signature field that already holds a signature is left alone. A place counts as already filled when real words sit on its line (not the label or the blank itself), when its form box holds text, or when the strip above its line has ink in it once the line and any printed words are left out (judged on the pages drawn to look for lines). On scans, the page is drawn at twice its size and scanned for thin horizontal lines with clear space above them.
- **Coordinates.** Everything is placed in the page as you see it. Pages stored with `/Rotate` and an offset crop box are converted back to PDF space only when writing, so a mark on a landscape page lands exactly where it was shown.
- **Your signature.** Drawn strokes are smoothed with a spline and given a pen width that thins when the pen moves fast or presses lightly, then written as compact vector paths (a few kilobytes, sharp at any zoom). A photo is lifted by comparing each pixel with the brightness of the paper around it, which removes shadows and uneven light; specks are dropped and the ink is cropped tight.
- **Saving.** pdf-lib draws the marks. Dotted line then compares every object before and after and writes only the changed and new ones after the original bytes, with a matching cross-reference section (a table or a stream, as the original used). Fonts and pictures are embedded once per document. Text that the built-in Helvetica cannot show (such as Czech names) is drawn as a picture.
- **The check.** Pages are first paired by how many words they share (a sequence alignment, so added or removed pages are found). Typed pages are drawn at the same scale and compared pixel by pixel, and their words are compared in order, with changes grouped and a few words either side for context. A scanned page is turned level by finding the angle at which its rows of ink line up best, then sized and shifted by matching its rows and columns of ink against the original's, which a signature added at the edge does not throw off; after that, ink in one copy with no ink near it in the other is grouped into boxes. Anything inside the places that were blank in your original counts as filled in; anything else is flagged.

Two open-source libraries are built into the app file: **pdf.js** 3.11.174 (Mozilla Foundation, Apache License 2.0) for reading and drawing pages, and **pdf-lib** 1.17.1 (Andrew Dillon, MIT License) for writing. Their licences are in `vendor/`. The fonts are Archivo (The Archivo Project Authors) for the interface and DM Mono (The DM Mono Project Authors) for numbers, captions and labels, and Mrs Saint Delafield, Herr Von Muellerhoff (both Sudtipos) and Caveat (The Caveat Project Authors) for typed signatures. All five are under the SIL Open Font License 1.1, whose text is in `vendor/fonts/OFL.txt`.

## Running the tests

```bash
node --test tests/test_model.js tests/test_sign.js     # model and signing (Node 18 or later)
python3 -m unittest tests/test_ui.py                     # the app in headless Chromium (needs Playwright)
cd companion && python3 -m unittest discover -s tests   # the companion, including agreement with the app
```

`tools/make_samples.py` makes the sample files again (seeded, so they come out the same), `tools/build_app.py` rebuilds `app/index.html` after any change in `src/`, and `tools/screenshots.py` retakes the screenshots.

## Limitations

- It does not make certificate-based digital signatures, and it cannot add one. When a file already has one, adding marks shows in PDF readers as a change made after signing (the appended update keeps their signed bytes intact, so their signature still validates for the version they signed).
- Places on scans are found from drawn lines only, so it cannot tell a signature line from a name line; you choose. It does not read handwriting or do OCR.
- Deciding a place is already filled is a judgement from words and ink. A stray mark can make a place look filled, and very faint writing can be missed, so look over the marked places; tapping a place fills it anyway.
- Locked files are signed from pictures of their pages, so the text in that copy is not selectable. The password protection is not added back.
- On a scanned copy the check sees ink, not words: it marks where something was added or is missing, and you read what it says. A word replaced by one of a similar shape in exactly the same place can slip through, so read the marked areas and the signing pages yourself. Pages of two scans are paired by position.
- Text marks use Helvetica; names with letters outside Western European character sets are drawn as pictures.

## What could come next

- Send a copy for the other side to sign in their own browser, with their places already marked.
