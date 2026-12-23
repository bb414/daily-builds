# Quiet zone

**Makes QR codes that cannot expire, shows how far away they scan, prints them on labels and signs, and checks the ones already on your posters.**

![The first screen: a large QR code laid in navy and white pool tiles with one tile fallen off, beside the box for the address, a tested reading distance of 1.3 m and a button to save the picture](docs/1-make.jpg)

## Who it is for

Anyone who puts a QR code on something real: a society committee with a sign-up link, a shop with Wi-Fi cards and shelf labels, a club that wants people to pay at the table, a student putting contact details on a card, or whoever has to check the poster before 200 copies are printed.

It does four jobs that usually mean four different websites:

1. **Make one** for a link, Wi-Fi, a contact, an event, a payment, a message, an email, a phone call or plain words.
2. **Find out whether it will scan** from where people will stand, walking past, in dim light, with a logo on it or with a corner torn off.
3. **Print it** on table cards, wall signs, business cards, stickers or standard label sheets, one code or a whole list.
4. **Read codes that already exist** on photos, screenshots, PDFs, Word files and slides, and say where they go, what is wrong with them and how big they really print.

## Why it matters

Many free QR sites do not put your link in the code. They put their own link in it and forward people to yours. When the trial ends or the company closes, the code on your printed poster stops working, and reviews of several popular sites describe exactly that happening to wedding invitations, business cards and church notices. Others ask for an account, add a watermark, or have you upload your customer list to make a batch.

A code made here holds the address itself. There is no account, no forwarding and no limit, and nothing you type or open leaves your device, so it works on a train and it is safe for a guest list or a Wi-Fi password.

## Open the app

Download this branch (the green **Code** button, then **Download ZIP**), unzip it and double-click `app/index.html`. It is one file, it needs no internet connection, and it opens already worked through on an invented lido's notices.

## Use it on your own things

| What you have | Where it goes | What you get back |
|---|---|---|
| A link, Wi-Fi details, a contact, an event, a payment and so on | Type or paste it in at the top | A tested code as PNG, PDF or SVG at the exact size you asked for, or a copy on the clipboard |
| A code and somewhere to put it | **Print it** | A print-ready PDF: folded table cards, A4 and A5 signs, business cards, stickers, eight standard label sheets, or any sheet you measure yourself |
| A spreadsheet: `.xlsx`, `.csv`, `.tsv` or rows pasted from anywhere | **Do a list**, or drop it anywhere | Label sheets as a PDF, or a zip with one file per row and an index saying which is which |
| A photo, screenshot, scan, PDF, `.docx`, `.pptx`, `.odt`, SVG or a zip of them | **Read one**, or drop it anywhere | What each code does, what is wrong with it, its true printed size (PDFs), and a clean copy |
| A printed sheet or a designer's proof | **Check a printed sheet or proof against this list** | Which rows are missing, wrong or repeated |

For a list, any column names will do; the app works out which is the link, the name, the second line and the number of copies, says what it decided, and lets you change it. There is a blank list to fill in next to the drop box. If you have no link column, it can build links from a pattern such as `https://example.org/order?table={Table}`, or make a contact card from names, numbers and emails.

**Keep it as a file** saves the code, its look, your list and your sheet in one `.quietzone.json` file. Drop it on the page to carry on, or hand it to the companion (below) to run the same sheet every week.

## A worked example

Everything here is made by `tools/make_samples.py` and is in `samples/`.

- **One code.** The sample link makes a code 29 squares across. Printed 40 mm wide, it reads easily from 41 cm, and the app's camera test still reads it from 1.3 m with a steady hand.
- **A list.** `lido-notices.csv` is the sort of export people really have: a title above the headings, blank rows, a link copied out of Outlook, tracking on the end of another. Of its 13 rows, 11 become codes, which with the copies asked for fill 17 labels on one L7160 sheet. The other two are stopped with a reason: one has no link, and one is the *editing* link for a Google Form, which nobody else could open. It also points out that Lane 3 has Lane 2's link, and that the cycle racks code depends on a short-link service.
- **A photo.** `noticeboard.jpg` has three notices at a slant. One is sound, one goes through a short link, and one has no margin because the corner is torn.
- **A spreadsheet with hidden links.** `class-registers.xlsx` shows the words "Open register" in every row; the codes use the links behind them.
- **A poster.** `gala poster.pdf` is A3. Its main code is 88 mm wide and easy to read from 80 cm, but the raffle code is 14 mm and needs a phone 14 cm away.
- **Awkward files.** `samples/awkward/` holds a window sticker photographed sideways from the wrong side of the glass, the last tiny copy of an old code, a Word file with a code in it, a poster locked with a password and a PDF that was cut short. The last two are there to show what it says when it cannot open something.

![Six views of the same code as a phone camera would see it, from 25 cm to 2 m, and below them a code with a patch missing that still reads](docs/2-walk-away.jpg)
![Printing folded table cards, with the code's printed size and whether it suits someone sitting at the table](docs/3-print.jpg)
![A messy list read row by row, showing the four rows worth a look, beside a sheet of labels ready to print](docs/4-list.jpg)
![A photo of a noticeboard with three codes outlined and numbered, and what is wrong with each](docs/5-read.jpg)
![An A3 poster PDF with one good code and one that is only 14 mm wide](docs/6-poster.jpg)
![The app on a phone: making a code on one screen, the distances it reads from, and reading a photo of a noticeboard](docs/7-phone.jpg)
![The companion's report on a folder of posters and photos](docs/8-report.jpg)

## The companion: `quietzone` in Python

For jobs that come round every week, or a whole folder at once. It needs Python 3.10 or later.

```bash
cd companion
pip install -r requirements.txt
python -m quietzone --help
```

| Command | What it does that the app does not |
|---|---|
| `check posters/ --distance 2m --html report.html` | Checks every photo and PDF in a folder, however deep, and writes a report you can send round |
| `sheet list.xlsx --job lido.quietzone.json` | Runs this week's list with the look and label sheet you set up in the app, in one command |
| `stamp poster.pdf https://example.org/join --at bottom-right --mm 45` | Puts a code on a PDF or picture that already exists, warns if it would cover something, and reads it back from the finished file |
| `links list.csv` | Goes online, visits each address and says which ones fail, forward elsewhere or ask people to sign in. This is the only command that uses the network, and it says so first |
| `proof list.csv proof.pdf` | Compares a proof with the list, for use in a script: it ends with 0 if all is well and 1 if not |
| `watch posters/` | Checks each new file as it lands in a folder and writes what it found beside it |
| `make --kind wifi "Guest" --password ... -o wifi.png` | Makes one code without opening a browser, or prints it in the terminal |

Try it on the samples: `python -m quietzone check ../samples --distance 2m`. It reads eight codes, finds four to fix, and says why two of the files will not open.

## Which language does what

| Part | Language | Lines, roughly | What it covers |
|---|---|---|---|
| `src/model/` | JavaScript | 3,100 | Writing and reading QR codes, what goes in them, the camera test, label layouts, the PDF, zip and Excel handling |
| `src/ui/`, `src/style.css`, `src/index.html` | JavaScript, CSS, HTML | 2,100 | The page |
| `companion/quietzone/` | Python | 5,500 | The same rules, plus the seven commands |
| `tests/`, `companion/tests/` | JavaScript and Python | 2,000 | See below |
| `tools/` | Python | 420 | Puts the app together, makes the samples and takes the pictures |

`python tools/build.py` joins `src/` and `vendor/` into `app/index.html`. `python tools/screenshots.py` retakes the pictures of the app above.

## How it works

- **Writing.** The text is split into runs of numbers, capitals and everything else, whichever mix gives the smallest code, then protected with Reed-Solomon repair data and masked by the rules in the QR standard.
- **Reading.** The picture is turned to dark and light in several ways, searched for the three corner squares, and flattened with a perspective map. Each square is judged against its neighbours, not a fixed level, so shadows and faded ink matter less. Bigger codes are straightened using all of their small alignment squares, which copes with creased paper.
- **Distance.** A phone's live picture is taken to be 1,920 pixels across a 65 degree view. "Easy" means five of those pixels for every square, which works out close to the usual advice that a code should be a tenth as wide as the distance. The furthest distance comes from shrinking, blurring, slanting and adding grain to your actual design, logo and all, and trying to read it.
- **Damage.** The app knows which squares belong to which part of the repair data, so it can say how much of the allowance a logo or a tear uses up.
- **Before you print.** Every code in a list is read back and compared with its row.

## Tests

```bash
node --test tests/*.test.mjs                                   # the app's rules
python -m unittest tests/test_app.py                           # the app in a real browser (needs Playwright)
cd companion && python -m unittest discover -s tests -t .      # the companion, and that both versions agree
```

The last set runs the app's own code in Node.js beside the Python and checks they give the same grids, payloads, lists, layouts and readings.

## Limits

- The distances are estimates for a typical phone. Phones differ, so print one and try it before ordering two hundred.
- It reads QR codes only, not barcodes, Data Matrix, Micro QR or Aztec codes.
- iPhone HEIC photos open only in browsers that support them (Safari does). Elsewhere, share the photo as a JPEG.
- Payment codes cover euro transfers (the European EPC format), Czech QR platba and Singapore's PayNow. UK banks have no shared format, so use a payment link there. Always test one with your own banking app first.
- Label positions follow the sizes in LibreOffice's label list. Printers vary by a millimetre or so, so use **Print the outlines first** and hold the page up to the labels.
- A code cannot be changed after it is printed. To keep the freedom to move a page, point the code at an address you control.

## What could come next

- Reading codes live from the camera, for checking a wall of notices on foot.
- Adding a code to an existing PDF in the app itself, as the companion's `stamp` does.

## Credits

Typefaces: [Jost](https://github.com/indestructible-type/Jost) and [Albert Sans](https://github.com/usted/Albert-Sans), SIL Open Font License 1.1 (`vendor/fonts/OFL.txt`). PDF pages are read with [pdf.js](https://mozilla.github.io/pdf.js/) 3.11.174, Apache License 2.0 (`vendor/pdfjs-LICENSE.txt`), embedded in the file. Label sizes come from LibreOffice's `labels.xml`. The lido and its notices are invented, and every sample address is on example.org or is marked as a sample. "QR Code" is a registered trademark of Denso Wave.
