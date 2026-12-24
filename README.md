# Pencilled in

**Turns the staff rota, fixture list, term card or timetable you were sent into a calendar file for everyone on it, checks it first, sends updates without duplicates and counts the hours back out, on your own device.**

![Pencilled in's first screen: a sweet shop's staff rota read from a spreadsheet, Priya Shah's row marked in yellow highlighter with a biro ring round her Friday late and Saturday early shifts, and her week underneath as dashed calendar blocks lined up with the rota's day columns](docs/1-the-rota-read.png)

## Who it is for, and the job it does

Somebody keeps the schedule and everybody else types their own bit of it into their phone, one entry at a time, and gets it wrong:

- **A shop owner** makes the weekly rota in a spreadsheet (people down the side, days across, codes like E and L) and posts a photo of it in the staff group chat. Each person squints at their row.
- **A team captain** pastes the season's fixtures from the league website into the squad chat. Kick-off times change, a cup tie has no time yet, and one line says "Sat 14 Feb" when the 14th is a Sunday.
- **A society committee** keeps the term card in a spreadsheet and wants every member to have it in their calendar, with the weekly sessions as one repeating entry.
- **A student** has a module timetable that gives teaching weeks ("1-5, 7-11") instead of dates, plus a shop rota and a fixture list, and needs to know where they clash.
- **A freelancer or consultant** wants to know how many hours went to each client last month, from the Outlook or Google calendar they already keep.

Pencilled in reads the schedule in whatever shape it arrives, shows exactly how it read it, checks it for the mistakes people miss, and hands back a calendar file for each person (or one for everyone), a message to paste with it, a corrected rota, and, when the schedule changes, an update that moves the entries people already have instead of adding second copies.

Everything happens in your browser on your own device: nothing you open is uploaded anywhere. That is the main difference from the "CSV to calendar" websites, which want your staff list on their server, and from typing it all in by hand.

## Using it on your own files

Open `app/index.html` in any modern browser (double-click it; it works offline). It opens on an invented example, already worked through. Press **Open a schedule**, drop a file anywhere on the page, or press **Paste one** and paste a table or a list of dates copied from an email, a web page or a PDF.

**What it reads**

| What you have | Examples | Notes |
|---|---|---|
| A rota grid | `.xlsx`, `.ods`, CSV, a Word table, pasted cells | People down the side and days across, or the other way round. Dates, "Mon 4", or just "Mon" with a "w/c 4 January" line. Shift codes with a key under the grid, written as "E = Early, 07:00-15:00" or across cells ("E | Early | 07:00 | 15:00"), which always beats the built-in guesses (so "O = Open 06:30-14:30" is a shift, not a day off), or plain times ("7-3", "9-5", "10 till 6", "22:00-06:00", "7-11, 4-8"). OFF, holiday and sick words understood; merged title cells, totals rows and the key itself skipped. |
| A list, one entry per row | CSV in any delimiter, `.xlsx`, `.ods`, Word tables, saved web pages (`.html`) | Columns found by their headings or their contents: date, day, start, end, a "times" column, opponent and home or away, venue, who, team, notes, weeks, length. UK or US dates worked out from the values, years filled in when left off, a date written once for several rows carried down. |
| A fixture list as lines | pasted text, `.txt`, a Word document | "Sat 9 Jan v Hollingbury Hawks II (H) KO 2.30pm", "meet 12.45 @ Longhill Fields", "KO TBC", month headings, "No fixture" lines skipped, the title line used as the calendar's name. |
| A timetable | a weekday and weeks column with "Week 1 begins ..." , or a grid of times by weekdays | Teaching weeks expanded from the Monday of week 1; a class in two rows (or merged over two) becomes one longer class; the room in brackets becomes the place. |
| A calendar file | `.ics` from Google, Outlook or Apple; `.vcs` from old phones | Repeats (RRULE), skipped and moved occurrences, cancellations, Outlook's Windows time-zone names and zones defined inside the file, all-day events, quoted-printable text. |
| A zip of any of these, or a project file saved here | `.zip`, `.pencilled.json` | |

It reads text in UTF-8, UTF-16 and older Windows code pages. Things it explains rather than reads: PDFs (copy the table and paste it), old `.xls` files (save as `.xlsx` or CSV first), files with no dates in them, and cells it cannot read, each named with its row and column.

**The five parts of the job**

1. **Sheet**: the file as it was read, with one person's row highlighted and their week (or months, for a fixture list) lifted out underneath. **How it was read, and how to change it** lets you pick the layout, the columns, the week the rota starts, the codes' times, day-first or month-first dates, home ground and calendar name. Click any entry to change it, add one the file missed, or leave one out; your changes are kept and marked.
2. **Check**: what a careful person would look at before sending it round, each with what was decided for now and a fix where there is an obvious one: codes with no times, a day that disagrees with its date, the week a weekday-only rota is for, too little rest between shifts (11 hours, or 12 for under-18s), two things at once, the same entry twice, the night the clocks change, bank holidays (England and Wales, Scotland or Northern Ireland), dates a year out, times to be confirmed, and, if you tick **This is me**, clashes between your own rota, lectures and matches.
3. **Send**: one calendar file per person (a zip with `messages.txt` saying what to send whom), or one for everyone, set up for iPhone, Android or Google, Outlook or a spreadsheet, with reminders, a title prefix and weekly repeats joined if you like. Also Google Calendar and Outlook CSV, the events as an `.xlsx` with an hours sheet, a printed sheet each, the corrected rota as `.xlsx` or a printable wall sheet, and every message ready to copy.
4. **Changes**: open the new version of a schedule and the old one steps back to be compared with, rather than both being sent (or open the version people already have, the earlier spreadsheet or a calendar file made here, under Changes). It lists what moved for whom and saves an update file per person, which moves, adds and cancels entries rather than doubling them. After you save calendars, a note of what was sent is kept on this device so next time it can compare by itself.
5. **Hours**: hours by person, title, category or place, per week, month or in all, with your own grouping rules ("anything that mentions Coombe counts as Coombe Cycles"), saved as CSV or an `.xlsx` timesheet. Counted in real elapsed time, so a night shift across the clock change counts its true length.

**What you get back**

- `.ics` calendar files that open in Apple Calendar, Google Calendar and Outlook: the time zone written out in full (Outlook needs it), reminders if you want them, and an ID for every entry that stays the same in every file made from the same schedule, so an update replaces rather than duplicates.
- Google Calendar CSV (US dates and 12-hour times, as Google asks) and Outlook CSV (UK dates).
- `.xlsx` workbooks with real dates and times: the events with their hours, a timesheet, or the corrected rota in its own grid with the key underneath.
- A message for each person, and for each change, ready to paste into WhatsApp, a text or an email.
- Printable sheets: one per person, or the rota for the wall (A4 landscape).
- A project file (`.pencilled.json`) with your files, settings, fixes and hand changes, to carry on next week.

## A worked example

The app opens on an invented sweet shop's rota for the week of Monday 4 January 2027, an `.xlsx` with merged title cells, dates in the header, a key under the grid and a "Staff on" totals row.

- It reads **44 entries in 9 calendars**: 39 shifts from codes and times ("E", "L*", "M ", "10-4", "7-11, 4-8") and Aisha's 5 days of holiday as all-day entries. The totals row and the key are left out.
- **Check** raises two things. The code **ST** is used for Ellie and Ruth on Thursday but the key never says when it runs, so those two shifts are held back until you give it times or call it a day off. And **Priya Shah has 9 hours between shifts**, from Friday's late (22:00) to Saturday's early (07:00), where 11 is the usual minimum. That is the pair ringed in biro on the first screen.
- **Send** saves `bramblewick-sweets-staff-rota-calendars.zip`: nine `.ics` files and `messages.txt`, with a message for each person such as "Hi Priya, here are your shifts for Mon 4 Jan to Sat 9 Jan".
- **Changes** compares it with the draft sent on Sunday: **7 changes for 6 people** (Tom's Wednesday is now a middle shift, Callum's Saturday is now a split shift, Sam picked up Friday evening, and so on), each with an update file and a message. Priya, Aisha and Ruth are not bothered.
- **Hours** adds it up: 295 hours across the week, Tom and Jakub on 46 each.

The other examples, under **Try another example**:

- **One person's shifts, lectures and matches**: Priya's rota for the next week (pasted from an email with days down the side and "7am-3pm" times), her module timetable and her team's fixtures. With **This is me** ticked it finds three clashes: Monday's lecture and Tuesday's lecture during early shifts, and Saturday's away game at Saltdean during another. **Save it all as one calendar** gives her 69 entries from the three files in one file.
- **Rugby fixtures** pasted from a league site: 12 fixtures, the cup tie with no kick-off time as a tentative all-day entry, "No fixture (half term)" skipped, and "Sat 14 Feb" flagged because 14 February 2027 is a Sunday, with one-click fixes to move it to Saturday 13th.
- **Volunteers in a Word table**, with the date cells merged down over each day's slots and "Hana, Olu" or "Marcus & Freya" in one cell: 10 entries, two for each of five people.
- **A society term card** (CSV with a byte order mark, quoted commas and a blank row): the weekly case practice joined into one repeating entry with the reading week skipped, a "Thu" that is really a Wednesday, a time to be confirmed, and the overnight charity marathon flagged because the clocks go forward during it, so it is 15 hours, not 16.
- **A lecture timetable** giving weeks ("1-5 7-11", "2, 4, 8, 10") and "Week 1 begins Monday 11 January 2027": 52 classes, with one falling on Good Friday.
- **Hours from a calendar**: an Outlook export with Windows time-zone names, a weekly call with one week skipped and one moved, a cancelled meeting and an all-day "out of office". **27¼ hours**: 11 for Fernside Café, 8¾ internal, 7½ for Coombe Cycles.

## Why it matters

The usual ways of doing this are typing it in (slow, and the one person who gets a shift wrong is the one who misses it), Google Calendar's CSV import (it wants its own column names and US dates, has no reminders, and a second import doubles everything), a paid rota app everybody has to sign up to, or a "convert to calendar" website that asks you to upload a staff list with names on it. Pencilled in works on the file you already have, in the shape it is already in, explains what it decided, and never sends the file anywhere. The checks catch the mistakes that cause real trouble: a code nobody defined, a fixture on the wrong day, a closing-then-opening shift, a shift on a bank holiday, a class on Good Friday. And because each entry keeps its ID, the next version goes out as a change, not a second copy.

## Opening the app and running the companion

**The app.** Download the branch from GitHub (Code, then Download ZIP), unzip it, and double-click `app/index.html`. It needs no internet connection and no installation, and works inside a frame and on a phone.

**The Python companion** (`pencilled`, standard library only, Python 3.9 or later) does the same reading and checking, gives identical results, and adds jobs a web page cannot do well:

```bash
python -m pencilled read samples/rota-w-c-4-jan-2027.xlsx
python -m pencilled split samples/rota-w-c-4-jan-2027.xlsx --out calendars/ --alarm 60
python -m pencilled check rota.xlsx timetable.csv fixtures.txt --me Priya    # exit status 0, 1 or 2 for scripts
python -m pencilled batch rotas-this-term/ --out term/                      # a folder of weekly rotas, merged per person, with report.html
python -m pencilled publish rota.xlsx --feed shared-drive/rota-feed/        # a living calendar per person that people subscribe to once
python -m pencilled hours outlook.ics --by category --period month --rule "Coombe=Coombe Cycles" --csv hours.csv --html hours.html
python -m pencilled watch downloads/rotas/ --out calendars/                 # split each schedule as it arrives
python -m pencilled rota rota.xlsx --out rota-checked.xlsx                  # the corrected rota back out
```

`publish` is the one most worth knowing about: put the feed folder somewhere people can reach (a shared drive or a web folder), have each person subscribe to their file once, and run it each week; changed shifts update in place and removed ones are cancelled, with a `changes.txt` of messages. Every command takes `--today` and `--tz`.

## Screenshots

![The same rota scrolled down: Priya's week as an hour grid under the rota, each day's shift in the column of the day it came from, the Friday and Saturday shifts outlined in pink, and a note that there are 9 hours between them](docs/2-her-week-lifted-out.png)

![The Check view: "2 things to look at before you send it", the undefined code ST with boxes for its start and finish, and Priya's 9 hours' rest, beside the rules it checks against](docs/3-check-before-sending.png)

![The Send view after saving: nine people ticked and marked saved, the choice of iPhone, Android or Google, Outlook or a spreadsheet, and a note saying what was saved and how people add it](docs/4-send-everyone-theirs.png)

![The Changes view: "7 changes for 6 people" compared with the draft, with a card for each person listing what moved and buttons to save their update and copy their message](docs/5-only-what-changed.png)

![One person's schedules together: Priya's rota row ringed, and her week with her shifts beside dotted lecture and match entries from the other two files, and the first of three clashes noted](docs/6-one-person-every-schedule.png)

![A fixture list read line by line, with each line's reading beside it, and the season laid out as month calendars with the wrong-day fixture and the time-to-be-confirmed cup tie outlined](docs/7-fixtures-by-month.png)

![The Hours view on an Outlook calendar: hours by category for January, February and March, 27 hours 15 minutes in all, with bars for each client](docs/8-hours-from-a-calendar.png)

![The first screen on a phone: the rota squeezed to fit with Priya's row highlighted and ringed, and the tabs above](docs/9-on-a-phone.png)

## Which language does what

| Part | Language | About |
|---|---|---|
| `app/index.html`, built from `src/` | HTML, CSS, JavaScript | The whole tool in one file: the model (reading, checking, writing files; 4,000 lines in `src/model/`) and the page (2,300 lines in `src/ui/`). |
| `pencilled/` | Python, standard library | The same model, line for line, plus the command line: folders, living feeds, a watched folder, hours reports, the rota out (8,100 lines, of which about 850 make JavaScript's rules about rounding, regular expressions and time zones exact in Python). |
| `tests/js/`, `tests/py/` | JavaScript (Node's test runner), Python (unittest) | About 630 JavaScript tests, 200 Python tests and 16 browser tests (8,500 lines), including a parity test that runs both models on every sample and dozens of made-up awkward cases and compares every event, finding and byte of every file. |
| `samples/make_samples.py`, `tools/` | Python, JavaScript | The seeded generator for the invented samples, the build step that inlines everything into one page, and the screenshot script. |

## How it works

`tools/build_app.py` joins `src/model/*.js` into one block between `/* MODEL START */` and `/* MODEL END */`, adds the page code, the styles, the two typefaces and the samples, and writes `app/index.html`. The model has no idea it is in a page: the tests load the same block in Node.

1. **Files to grids.** Bytes are decoded (byte order marks, UTF-16, Windows code pages). Zips are opened with a small inflate written for this; `.xlsx`, `.ods` and `.docx` are read from their XML, with Excel's date serials and number formats, merged cells, and Word's merged cells. CSV delimiters are sniffed, and pasted text is told apart: tab-separated, comma-separated, columns lined up with spaces, or plain lines.
2. **What kind of schedule.** Each table is scored as a rota grid (a row of dates or weekdays with short codes or times under it), the same turned round, a list (headings or the contents of each column), a class timetable (weekdays across, times down) or lines, and the best reading wins. You can overrule it.
3. **Dates and times as people write them.** "7-3" is 07:00 to 15:00, "2-10" is 14:00 to 22:00, "22:00-06:00" ends the next day, "11am-1" ends at 13:00. A missing year is the one that keeps the dates in order from about now; the day of the week only decides between years that both fit, so a typo in the day cannot move a date by a year. Shift codes come from the key; unknown ones are reported, never guessed.
4. **Events and keys.** Each entry remembers the cell it came from and gets a key (person and date for a shift, team and opponent for a fixture, calendar, title and week for a class). The key becomes the calendar ID, which is why updates land on the right entry.
5. **Checks** run over the events; your fixes and hand changes are kept as small overrides on top of the reading, so opening the file again keeps them.
6. **Files out.** iCalendar written to RFC 5545 (CRLF lines folded at 75 bytes without splitting a character, escaped text, the time zone's own rules written as VTIMEZONE, weekly runs joined as RRULE with EXDATE for gaps), CSV, and `.xlsx` written as XML into a zip.
7. **Time zones.** Wall-clock times are turned into real moments with the browser's own time-zone data (`Intl`), so the clock change is handled; the Python side uses `zoneinfo`.

Nothing in the page is fetched from anywhere: no libraries, fonts or scripts from a CDN. The typefaces are Gabarito (Naipe Foundry) and Red Hat Text (Red Hat), both under the SIL Open Font License 1.1, embedded as base64 WOFF2; their licence texts are in `src/fonts/`. Everything else is written for this project.

## Tests

```bash
python3 tools/build_app.py                     # rebuild app/index.html from src/
node --test tests/js/                          # the JavaScript model, on the built app
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/py -t .   # the companion, the command line and parity
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests/ui/test_ui.py         # the page itself, driven in Chromium (needs Playwright)
```

The browser test does the job for real: it opens files, fixes what Check raises, saves calendars and opens them again, edits an entry by hand, and checks the page at phone width, inside a frame, with motion on, with no console errors and no network requests.

The calendar files are also read back with the Python `icalendar` and `recurring-ical-events` packages, and the workbooks with `openpyxl`, when those are installed (they are optional and for the tests only; see `requirements.txt`). To remake the samples: `python3 samples/make_samples.py`. To remake the screenshots: `node tools/screenshots.js` (needs Playwright).

## Limitations

- A calendar file is a copy, not a link: people import it once. For calendars that update themselves, use the companion's `publish` command and a shared folder people can subscribe to.
- Cancellations go out as entries marked cancelled with a higher sequence number. Apple Calendar and Outlook usually remove or strike them through; Google Calendar's import may ignore them, so the change message also says what was cancelled. If you joined weekly repeats into one entry, send the whole calendar again after a change rather than the change file.
- Renaming a list or fixture file changes its calendar name and so its IDs (rotas are keyed by person, so they are not affected). Keep the name, or set the calendar name under "How it was read".
- PDFs are not read directly: copy the table out and paste it. Old `.xls` files need saving as `.xlsx` or CSV first. Photos of rotas are not read.
- The rest, hours and bank holiday checks are reminders based on the usual rules (11 hours' daily rest, 12 for under-18s, the 48-hour week averaged over 17 weeks, bank holidays by their regular rules plus the one-off ones of 2020 to 2023). They are not legal advice, and new one-off bank holidays need adding.
- Very irregular layouts (several rotas side by side on one sheet, or a timetable with rooms in separate rows) may need the layout and columns set by hand. A rota needs at least two day columns.
- Joining weekly repeats into one entry is for schedules read here; events read from a calendar file keep their own IDs and stay as they came.

## What could come next

- Reading rota photos and PDF timetables directly, with the text found on the page itself.
- Swap requests: someone asks to swap a shift, and the tool checks the rest rules and sends both people their updates.
- A per-person "subscribe" page from the companion's feed folder, with a QR code each.
