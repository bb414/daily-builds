# Your name here

**Turns one letter, certificate, name badge or email and your own list into a personal copy for everyone, and stops the ones that would have gone out wrong.**

![The opening: the greeting "Dear First name" with the field set as a white label on a blueprint-blue drawing sheet, and one button to start with your own letter and list](docs/1-opening.jpg)

## Who it is for

Anyone who has to send the same thing to forty people with forty different names in it: a society secretary with certificates to get out, a team captain chasing subs, a small shop writing to its customers, a treasurer thanking sponsors.

You bring a template and a list. You get back one file for each person, everyone in one file for the printer, and an email draft for each person with their own certificate or letter already attached. Before any of that is made, the page tells you who signed up twice, who has no email address, whose name is too long for the line and which three people to proofread first.

Nothing you open is uploaded. The page works with the internet switched off.

## Why it matters

People do this job now in one of four ways, each with a catch:

- **Mail merge in Word** is a wizard with a data source to connect, and it cannot attach a different file to each email.
- **Design tools** often keep making certificates in bulk for their paid plans.
- **Mail merge add-ons** for webmail ask for access to your mailbox and your list, and cap how many you can send for nothing.
- **Certificate websites** want the whole list of names and addresses uploaded, and some add their own mark.

Here there is no account, no limit and no watermark, and a list of members' names and emails stays on the computer it was already on.

## Open the app

Download this branch (the green **Code** button, then **Download ZIP**), unzip it and double-click `app/index.html`. It is one file and needs no installation. It opens already worked through on an invented case competition.

## Use it on your own files

Press **Start with your own letter and list** and choose both files, or drop them anywhere on the page.

### The template

Put a field wherever a person's own details go, using the column's name: `Dear {{First name}},`

| Template | Notes |
|---|---|
| **Word** (.docx, .dotx) | Fields typed as `{{Name}}`, `«Name»`, `<<Name>>`, or `[Name]` when it matches a column. Letters already set up for Word's own mail merge work as they are: merge fields with their formats, IF, address blocks, greeting lines and label sheets with Next Record. |
| **PowerPoint** (.pptx) | Certificates and badges designed as slides. |
| **PDF** | Fillable forms are filled by the name of each field. On any other PDF, put text boxes where you want them: drag them into place, choose the font (yours if you like), size and colour. |
| **Email** | Typed in the page, or a .txt, .html or saved .eml draft. |

A field can say how it should look or what to do when it is blank:

| Write | Get |
|---|---|
| `{{Date:d MMMM yyyy}}` | 5 December 2026 |
| `{{Amount:£#,##0.00}}` | £1,250.00 |
| `{{Round reached:lower}}` | semi-final |
| `{{Nickname\|friend}}` | friend, if the nickname is blank |
| `{{Number:000}}` | 001, 002, 003 |
| `{{each}} {{Item}} {{Amount}}` | that table row or line repeated for each of the person's rows |
| `{{Total Amount}}`, `{{Count}}` | the column added up, and how many rows there are |

### The list

A CSV or text file in any layout, an Excel (.xlsx) or OpenDocument (.ods) sheet, phone contacts (.vcf), or a table copied from a spreadsheet and pasted onto the page. The column names do not have to match your fields exactly. Title rows, totals rows, blank rows, semicolons, older Windows text and dates stored as numbers are all dealt with, and the page says what it did. There is a list to copy the shape of in [`samples/winter-case-cup-signups.csv`](samples/winter-case-cup-signups.csv).

### The four sheets

![Sheet A1, the letter: a certificate with four dashed text boxes, each joined by a line to the column that fills it](docs/2-letter.jpg)

**A1, The letter.** A line runs from every gap to the column that fills it. Exact names are matched first, then other words for the same thing (Surname, Last name), then near matches; a first name is taken from a full name when there is no column for it. Change any of them from the menu, and say what to print when somebody's is blank. You can also write an email here instead of bringing one.

![Sheet A2, the people: the list with a test entry struck out and ringed in red, and notes on what was tidied](docs/3-people.jpg)

**A2, The people.** Names typed in capitals are put right, test entries and double sign-ups are held back (the later answer is kept), and each decision is listed with its row. Two people who share an address are kept apart and pointed out. Click any value to change it, or untick anyone. You can also put a person's rows together in one letter, pick one group, or leave out everyone a previous merge log already covers.

![Sheet A3, the proofs: the three people most likely to go wrong, with the certificate, letter and email made for the longest name](docs/4-proofs.jpg)

**A3, The proofs.** The longest name, the person with something missing and the one with accents come first, because those are the ones that go wrong. Every document each of them will get is there to read, with anything missing listed first.

![Sheet A4, take them away: the choices of what to make, and the finished run stamped Made with a list of what is in the zip](docs/5-take-away.jpg)

**A4, Take them away.** One zip with a file for each person, everyone in one file for printing, the email drafts, and a log of who got what and who was left out. If a gap has nothing to fill it, the page asks you to fill it before making anything. A project file brings the whole run back next time, with today's date.

Files you already have can go out with the emails too. Add a folder's worth of invoices or photos and each is matched to its person by full name, email or reference number, and the page lists who gets which. A file that fits nobody in the list, or more than one person, is sent to no one. It cannot know about a namesake who is not in the list, so read that list through.

![A subs reminder with one repeated table row and a total, from a list with several rows for each player](docs/6-subs-reminder.jpg)

![A name badge made as a slide, with its three fields joined to the list](docs/7-name-badges.jpg)

![The proofs on a phone](docs/8-phone.jpg)

## Worked example

The sample is a sign-up form export with 42 rows, a certificate, a results letter and an email. The page:

- made **40 certificates, 40 letters and 39 email drafts**, about 1.7 MB in one zip;
- held back **2 rows**: someone testing the form (row 2), and Oliver Grant's first answer (row 12), because row 43 is his later one with the team name put right;
- noticed that Amara Okafor (row 13) has no email address, so she gets her files but no draft;
- wrote MARCUS ADEYEMI, callum mcallister and lucy fenwick properly;
- used Christopher Lam on the certificate for Kit Lam, who asked for it on the form, and the full name for everyone who left that box blank;
- set Anastasia Konstantinopoulou-Whitfield's name at 26.5 pt instead of 32 pt so that it fits the line;
- congratulated only the four winners, using the letter's own IF field.

[`samples/more`](samples/more) has a subs reminder (one letter for several rows) and a name badge. [`samples/awkward`](samples/awkward) has the difficult ones: a letter from Word's own wizard still pointing at somebody's hard drive, a sheet of 14 labels, a semicolon list in an older Windows alphabet, an Excel export with title rows, a PDF form and a Word file cut short part way through a download.

## The Python companion

The same decisions from the command line, plus the jobs a web page cannot do. Python 3.10 or later; `pip install -r companion/requirements.txt` is needed only for PDF templates.

```
cd companion
python3 -m yournamehere check ../samples/winter-case-cup-run.json
python3 -m yournamehere make  ../samples/winter-case-cup-run.json --out ../out --pdf
```

| Command | What it does |
|---|---|
| `check` | Says who is in, what fills each field and what would go wrong. The exit code makes it usable in a script. |
| `make` | Writes the same files as the app. `--pdf` also turns Word and PowerPoint results into PDFs through LibreOffice. `--attach-from FOLDER` matches existing files; `--new-since "Merge log.csv"` covers only people who have joined since. |
| `send` | Sends the emails through your mail server, slowly, keeping a log so that a run that stops half way never writes to anyone twice. |
| `drafts` | Puts the emails into the Drafts folder of Gmail or any other IMAP account, ready to look over and send by hand. |
| `season` | Runs every list in a folder through one set of templates and writes a summary page. |

`send` and `drafts` only show what they would do until you add `--really-send` or `--really-save`. Try `send --test-to you@example.org --really-send` first: it sends you the first three proofs. The password is asked for, or read from `YNH_PASSWORD`, and never written down. Many providers need an app password for this, and some work and university accounts do not allow it.

It takes a project file saved by the app, a small run file like [`samples/winter-case-cup-run.json`](samples/winter-case-cup-run.json), or `--list` and `--template`.

## Which language does what

| Part | Language | Lines, roughly |
|---|---|---|
| The model: reading lists and templates, matching, tidying, filling, emails, checks (`src/model`) | JavaScript | 3,750 |
| The page (`src/ui`, `src/page.html`, `src/style.css`) | JavaScript, HTML, CSS | 2,450 |
| The companion (`companion/yournamehere`) | Python | 6,500 |
| Tests | JavaScript and Python | 1,950 |
| Sample files and build (`tools`) | Python and JavaScript | 850 |

## How it works

1. **Read.** Word, Excel and PowerPoint files are zips of XML. The page has its own small zip and XML readers, which carry on past damage and keep everything they do not understand.
2. **Match.** Each field is scored against each column: same name, same meaning, similar words. The best score wins and the reason is shown.
3. **Plan.** Every field is worked out for every person before anything is made. That plan is what the sheets show, so what you check is what you get.
4. **Fill.** Word often splits `{{First name}}` across several pieces of text. The letters are joined up, the field found, and its value put where it began, in the same style. Lines left empty by blank fields are closed up.
5. **Measure.** For PDFs, letter widths are read from the font itself, so a long name shrinks by just enough, and a font without ř says so.
6. **Pack.** Files and emails are written and zipped in the browser.

The model is one block in `app/index.html`, between `MODEL START` and `MODEL END`. The tests take it out of the finished page, run it in Node.js, and check that the Python gives the same answers on the same files.

To rebuild and test:

```
python3 tools/make_samples.py     # the sample files, the same every time
node tools/build.js               # app/index.html from src/
node --test tests/model.test.js
python3 -m pytest tests -q        # companion, agreement between the two, and the app in a browser
```

The last line needs `pytest`, `pypdf` and `playwright`. `tools/shots.py` retakes the pictures above.

## Limitations

- The preview of a Word letter or slide is good enough to proofread, not exact. Open one of the finished files to check the layout.
- The app gives Word and PowerPoint results in those formats. For PDFs, save the combined file as PDF from Word, or use the companion's `--pdf`.
- Email drafts are files. Classic Outlook on Windows opens them ready to send; Apple Mail and Thunderbird need one more step; webmail cannot open them, which is what `drafts` is for.
- It does not read .doc or .xls files, or files with a password, and says how to save a usable copy.
- Tracked changes in a letter are accepted and comments removed, so neither goes out with it.
- An IF field in Word that runs over more than one paragraph is not followed; the page says so.
- Word fields that ask questions while merging (ASK, FILLIN) or skip records (SKIPIF, NEXTIF) are not followed.
- Your own font for a PDF should be an ordinary .ttf or .otf. Variable fonts print at their default weight, and the page warns about them.
- Forms are filled in Archivo, which covers European languages written in Latin letters. For other scripts, use a text box with your own font.
- Text placed on a PDF is ordinary text. It is not a certificate-based digital signature.

## What could come next

- Pictures as fields, for photos on badges.
- A choice of label sizes without needing a Word label template.

## Credits

Type: [Archivo](https://github.com/Omnibus-Type/Archivo) by Omnibus-Type, SIL Open Font License 1.1 ([`fonts/OFL.txt`](fonts/OFL.txt)). PDFs are read with pdf.js 3.11.174 (Mozilla, [Apache License 2.0](vendor/pdfjs-LICENSE.txt)) and written with pdf-lib 1.17.1 ([MIT](vendor/pdf-lib-LICENSE.md)) and @pdf-lib/fontkit 1.1.1 ([MIT](vendor/fontkit-LICENSE.txt)). All of it is inside `app/index.html`; nothing is fetched. Every person, club and company in the samples is invented.
