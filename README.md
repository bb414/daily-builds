# Putting you through

**Moves your contacts between phones, Outlook, Google and spreadsheets on your own device: tidies the numbers, merges the doubles and writes the file the other end will import.**

Putting you through is for anyone moving an address book from one place to another:

- **Switching phones**, from Android to iPhone or the other way, or rescuing the contacts on an old phone.
- **A captain or a society committee** putting the squad sheet, a sign-up export or a list from the group chat into their phone, or sending a tidy list to everyone else.
- **Anyone with contacts in three places**: Outlook at work, Google, the phone. The same people turn up in each, written three different ways.
- **Anyone whose spreadsheet ate the 0** off the front of every mobile number.

The job is the same each time: read whatever the old place exported, put each number in its full form, join up the same person written twice, and write a file the new place really imports. Then check nobody went missing on the way. Everything happens in your browser: your contacts are never uploaded anywhere. An address book is mostly other people's details (their numbers, emails, birthdays and home addresses), which is a good reason to keep it on your own device.

## Use it on your own files

Open `app/index.html` (double-click it; it works offline). It opens on an invented sample, worked through. Plug in your own files with the **Plug in a file** jack on the board, or drop files (or a whole folder) anywhere on the page. Your files replace the sample. To send them somewhere else, drag the red plug to another line out, or press that line. Doubles can be settled from the keyboard: **S** for the same person, **A** to keep apart, **U** to undo and the arrows to look through them.

| What you bring | Read as |
|---|---|
| Phone and app exports | vCard `.vcf` in versions 2.1, 3.0 and 4.0: old Android and Samsung files with quoted-printable letters, iPhone and iCloud files with custom labels, photos and birthdays without a year, Google's export, Outlook's one-file-per-person cards, and iCloud contact groups (which become labels) |
| Google and Outlook | Google Contacts CSV (both the current and the older column names) and Outlook CSV (classic Outlook and Outlook.com) |
| Other address books | Thunderbird `.ldif` and LinkedIn's `Connections.csv`, note above the headings and all |
| Any spreadsheet | CSV or TSV with commas, semicolons or tabs, in UTF-8, UTF-16 or the Windows code pages Excel uses (worked out from the letters, Czech and Polish included), Excel `.xlsx` (title rows above the headings, several sheets, date cells) and LibreOffice `.ods`. Any column names: each column's meaning is guessed from its heading and contents and can be changed from a list. There is a blank list to start from: [`samples/template.csv`](samples/template.csv) |
| A pasted list | One person a line, as copied out of a group chat, an email or a notes app: `Treasurer: Callum Ward, 07700 900342` |
| Zips | Google Takeout zips, zips of `.vcf` files, and a zip inside a zip |

Numbers written without a country code are read as British by default. Each file has its own setting, and the page suggests another country when most of a file's numbers clearly belong there.

Files it cannot use are named with the reason and a way round it: an old Excel `.xls`, a password-locked workbook, an Apple Numbers file, a Word document, a PDF, a picture, a calendar, a saved web page, an empty file, or a phone database (the Python companion reads those).

What you take away, chosen by where the contacts are going:

- **iPhone or iCloud**: vCard 3.0, with photos, labels and birthdays the way iPhones write them.
- **Android or Google**: vCard 3.0, which Android phones and Google Contacts both import.
- **Outlook**: a CSV with Outlook's own column names. Classic Outlook only adds the first person from a `.vcf` that holds many, so a CSV is the right file for it.
- **Google Contacts CSV**, with your labels kept as Google labels.
- **A spreadsheet** (`.xlsx` with every cell as text, so the 0s and + signs stay put) or a plain CSV.
- **An old phone or car kit**: vCard 2.1, no photos.
- **vCard 4.0** for apps that ask for it.
- **A mailing list**: names and emails only, for a newsletter or mail-merge tool.
- **A birthday calendar** (`.ics`): every birthday as a yearly event, with a reminder if you want one.

Any of them can go to everyone, to one label (the squad, say) or to the people from one file, with **everything** or **only names, numbers and emails** for a list you are sending to other people. vCards can be split into one file a person or files of 100 or 500. There is also a **record of everything changed** (CSV), a **printable phone list** sorted by surname, and a **board file** that saves your files, settings and decisions so you can finish later.

Every file is **read back** as soon as it is saved, to prove it holds everyone. After importing, bring an export from the new place to **Check the move**: it lists who is missing, who arrived without a number, email or birthday, and saves just the missing people again.

## A worked example

The page opens on an invented address book: four files of the kind a student switching from an old Android phone to an iPhone might gather. Everything below comes from running the tool on them (`samples/`, made by `python3 tools/make_samples.py`).

- **The files:** `old-android-contacts.vcf` (vCard 2.1, 100 cards, Czech names in quoted-printable), `outlook-contacts.csv` (80 people, saved again by Excel in Windows-1252), `rugby-squad-2026.xlsx` (28 players, with a club title row above the headings, surnames first in capitals and mobile numbers stored as numbers) and `google-contacts.csv` (80 rows).
- **288 cards become 168 people.** 87 people were on more than one card with the same name and the same number or email, so they were put together without asking (each can be undone). 120 cards were folded in altogether.
- **7 doubles wait for a decision**, shown as 7 lit lamps. "Dad" on the old phone, Robert Hartley in Outlook and Rob Hartley in Google share a mobile and an email: the recommendation is one contact, with "Dad" kept as a nickname so the phone still knows who you mean. Dad and Mum share the home landline and nothing else, so they are kept apart. Three people called Sam Patel with no number or email in common are kept apart too.
- **63 numbers repaired:** 42 had lost the 0 at the start in a spreadsheet (7700900548 becomes +44 7700 900548) and 21 were written with 00 instead of +. All 277 numbers that were not already in full are written with their country code.
- **1 number is beyond repair.** Excel turned Daniel Ashworth's mobile into 7.7009E+09, which has lost its last digits. It is flagged, left out of every file rather than written as nonsense, and named in **Before you save**.
- **10 names tidied:** "SAM PATEL" becomes Sam Patel and "MITCHELL, Jack" becomes Jack Mitchell; "OSCAR MACLEOD" becomes Oscar MacLeod.
- **Also caught:** one email typed as `orla.palmer@exmaple.com` (one click corrects it), Wei Ling Tan written family name first in one export and last in the other, Jiří Novák written without accents in another, and three numbers saved with no name.
- **Every destination reads back complete:** all 168 people with every number and email, from the iPhone file to the spreadsheet. The mailing list holds 129 people (39 have no email) and the birthday calendar 42 birthdays.

## Why it matters

People do this job today in one of four ways, each with a catch:

- **Converter websites** ask you to upload the whole address book, which is mostly other people's personal details, to a site you know nothing about. Many add adverts, sign-ups or limits.
- **Phone-switching apps** often want an account or a subscription, and move whatever they are given, doubles and broken numbers included.
- **Doing it by hand in Excel** is where the 0s and + signs go missing and where Outlook's columns and Google's columns never quite line up.
- **The phone's own import** takes a file, but says nothing about the people it quietly skipped.

Putting you through does the job on your own device with no account, no upload, no advert and no limit. It explains every decision (why two cards are the same person, why a number was changed, why a file was refused), recommends a choice for each double and lets you overrule it, and proves the result by reading it back and checking the new place afterwards.

## Open it and run the companion

- **The app:** download the branch (Code, then Download ZIP on GitHub), unzip it, and double-click `app/index.html`. Nothing else is needed.
- **The Python companion** needs Python 3.10 or later and nothing beyond the standard library. It gives the same results as the app (the tests prove it) and adds what a browser cannot do well: whole folders at once, contacts read straight out of phone backups, a check you can script, a review page for a big move and a watched folder. From the branch folder:

```
python3 -m putting_you_through info samples/rugby-squad-2026.xlsx
python3 -m putting_you_through convert samples/old-android-contacts.vcf samples/outlook-contacts.csv samples/rugby-squad-2026.xlsx samples/google-contacts.csv --to iphone --out my-try.vcf
python3 -m putting_you_through check samples/old-android-contacts.vcf samples/outlook-contacts.csv samples/rugby-squad-2026.xlsx samples/google-contacts.csv --after my-try.vcf
python3 -m putting_you_through report samples --out report.html
python3 -m putting_you_through convert samples/google-contacts.csv --to birthdays --reminder day --out birthdays.ics
```

`convert` reads files and whole folders (zips included), says what it decided and what to look at before importing, writes the file for the destination you name (`iphone`, `android`, `outlook`, `google`, `sheet`, `oldphone`, `csv`, `vcard4`, `mailing` or `birthdays`), and reads it back. It never overwrites a file: it adds `-2`, `-3` to the name unless you add `--force`. `check` exits with status 1 when anyone is missing, so it can end a script. These are patterns for your own files:

```
python3 -m putting_you_through backup "$HOME/Library/Application Support/MobileSync/Backup/<your device>" --to outlook
python3 -m putting_you_through backup contacts2.db --to iphone
python3 -m putting_you_through board contacts-board.json
python3 -m putting_you_through watch ~/Downloads --to iphone
```

`backup` reads the contacts straight out of an unencrypted iPhone or iPad backup made by Finder or iTunes, or out of an Android `contacts2.db`, without touching the original (it works on a copy); an encrypted backup gets a message saying how to make one that is not. `board` writes exactly what the app would for a board you saved there. `watch` turns every contact export that lands in a folder into the file you want, in a `put-through` folder beside it. `python3 -m putting_you_through COMMAND --help` lists every option.

- **Tests:** `node --test tests/*.test.js` (the browser app's model, including broken and enormous files) and `python3 -m unittest discover -s tests` (the Python companion and its commands; that the two versions give identical results on every sample; and the page itself in headless Chromium if Playwright for Python is installed).

## Screenshots

![The switchboard: four sample files plugged in as lines, 288 cards in and 168 people out on the counters, seven lit lamps for doubles waiting, and the desk asking whether Dad, Robert Hartley and Rob Hartley are the same person](docs/01-first-screen.png)

![A double kept apart: Dad and Mum share only a home landline, so they go through as Robert Hartley and Helen Hartley, two separate contacts](docs/02-shared-number.png)

![Lines in: the rugby squad workbook, with the headings found on row 3 under the club's title and each column's meaning chosen from a list](docs/03-lines-in.png)

![Everyone: Helen Hartley opened, showing her numbers in full, where each card came from, the name to use and every change made](docs/04-everyone.png)

![Put through: iPhone chosen, with the Before you save checks (doubles waiting, a number Excel ruined, a mistyped email) above the button and the start of the file beside it](docs/05-put-through.png)

![Saved: the iPhone file with the steps to import it, and the read-back proving all 168 people are in it with every number and email](docs/06-saved-and-read-back.png)

![Check the move: an export from the new place is missing two people, who can be saved again on their own, and one person arrived without an email](docs/07-check-the-move.png)

![The same board at phone width, with the counters, the lamps and the cords above the desk, and the two answers along the bottom](docs/08-phone.png)

## Which language does what

| Part | Language | Lines | What it does |
|---|---|---|---|
| `app/index.html` | HTML, CSS, JavaScript | about 4,150 (2,500 of model, 1,120 of interface script, 470 of CSS), plus the embedded fonts and sample files | The whole job in the browser: reading, tidying, finding doubles, the switchboard, checks, writing, reading back and checking a move |
| `putting_you_through/` | Python (standard library) | about 5,500 | The same model, line for line, plus folders, phone backups (`sqlite3`), boards, scriptable checks, the review page and the watched folder |
| `tests/` | JavaScript and Python | about 2,450 | The model in Node, broken and huge files, the Python model and every command, the two versions agreeing byte for byte, and the page in Chromium |
| `tools/` | Python | about 850 | The seeded sample generator, the script that embeds the samples in the page, and the screenshot script |

## How it works

- **Reading.** Each file is identified from its bytes, not its name: zips are opened (an Excel or LibreOffice workbook is a zip too), text is decoded after working out its encoding, and vCards, LDIF, tables and pasted lists each have their own reader. vCard lines are unfolded, quoted-printable is decoded with its character set, Apple's item labels are joined to their numbers, and group cards become labels. A table's heading row is found below any title rows; Google and Outlook exports are recognised by their columns; any other sheet's columns are guessed from their headings and contents.
- **Tidying.** Every number is parsed against a small numbering plan for 37 countries: the country code is split off, the 0 dialled at home is dropped, a 0 a spreadsheet removed is put back only when the result is a real number, and Excel's powers of ten are recovered when no digits were lost. Names are split and re-cased (with care for Mac, Mc, O' and van der), emails are checked for common typing slips and Outlook's internal addresses, and dates are read in British order.
- **Finding doubles.** Cards are indexed by number, email and name, so only cards that share something are compared. Each pair is judged on how its names relate (the same, a nickname such as Jonno for Jon, a shortened name such as Han for Hannah, a family word such as Dad, or different, as Mary Ann and Mary Jane Smith are) and what it shares (a mobile or email is strong; a landline alone is not, because households share them). Certain pairs are joined, likely ones are joined but put in front of you, and look-alikes are kept apart unless you say otherwise.
- **Merging.** The fullest name wins (and can be changed), every distinct number, email, address and label is kept, a family word or short name becomes a nickname, and clashing birthdays are flagged rather than guessed.
- **Writing and proving.** Each destination has its own writer: vCards folded at 75 bytes with the right escaping for their version, Google and Outlook CSVs with the columns those apps map automatically, a workbook with every cell as text. The saved bytes are then read back with the same readers and compared person by person, and the same comparison checks an export from the new place.

## Limitations

- It does not talk to iCloud, Google or Outlook directly: you export and import the files yourself, which is also what keeps your contacts on your device.
- The phone number rules cover the UK, Ireland, most of Europe, the US and Canada, Singapore, Hong Kong, China, India, Australia and about 20 others; numbers from elsewhere are kept and written with their country code but not checked for length.
- Old binary `.xls` workbooks and Apple Numbers files are not read (save them as `.xlsx` or CSV first), and neither are password-locked workbooks.
- Name matching knows common English, Czech and Slovak nicknames; others (Sasha for Alexander, say) are matched only when the number or email agrees.
- Import steps for each destination are written for how those apps work at the end of 2026, and their menus move from time to time.

## What could come next

- A **CardDAV export**, so an address book could be sent straight to a server such as Nextcloud from the Python companion.
- **Photos resized** for old phones and car kits instead of being left out.
- **More name knowledge**: transliterated names (Wei Ling and 伟玲) and nicknames in more languages.

The fonts are Sofia Sans and Sofia Sans Condensed, by the Sofia Sans Project Authors, under the SIL Open Font License, embedded in the page. No other code or library is included: the zip, DEFLATE, Excel and vCard handling are written for this tool.
