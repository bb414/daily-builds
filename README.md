# Final call

**Turns the pages of the master's programmes you are applying to into one board of the deadlines that really bind you, in your own time zone, with requirement checks, one email per referee, statement checks and a calendar.**

Applying for a master's means reading seven or eight programme pages that each say things differently. One has three rounds and a scholarship tied to the second. One closes at 17:00 Singapore time, which is 09:00 in London. One wants 4,000 characters including spaces, another 500 words, another "two pages". One needs two references with at least one academic, and your referees will get a separate portal email from every university. Students keep all this in a spreadsheet, copy the course deadline into it, and find out too late that the scholarship deadline was five weeks earlier.

Final call does that reading for you and keeps it straight until the offers come back.

![The first screen, laid out like a bullet-journal spread on white dot-grid paper: a handwritten date and title, a sentence on what the app does, the sample's first real deadline (Wednesday 9 December at 09:00 in London, Harbourline's scholarship round) highlighted in pink with the 53 days ringed in blue pen, and on the right a note card taped onto the page listing the first four real deadlines, above washi-tape tabs](docs/01-first-screen.png)

## Who it is for

- **Final-year students applying for master's programmes and scholarships**, in the UK or abroad, especially to several countries at once.
- **Anyone helping them**: a careers adviser, a personal tutor or a friend reading drafts (the Python companion writes a printable report).
- It works the same for PhD and other postgraduate applications that have deadlines, referees and statements.

## The job it does

1. **Reads each programme's page** (pasted, or saved from the browser) for its dates, times, time zones, rounds, scholarship deadlines, references, documents, statement limit and questions, entry requirements, English tests, fees and tuition, and shows where it found each one.
2. **Works out the deadline that binds you**: the scholarship round if you need funding, the round that keeps you eligible, the closing date for your fee status (home, international, or EU/EEA anywhere in the EU), a target for rolling admissions, and the right moment when a scholarship needs an offer first. A late window ("if places remain") never counts while a real deadline is still ahead, a page with two intakes takes the earliest date still open and says so, and a page that lists several programmes keeps to one and says which. Every time is converted to your time zone, including summer time on both sides.
3. **Checks you can apply**: your degree result against their minimum, your English test against overall and component scores and its age, exemptions for degrees taught in English, GRE and GMAT.
4. **Shares out your referees** to meet each programme's rules (academic or professional, how many), and writes one email per referee listing every programme, due date and portal in the referee's own time zone, with reminders.
5. **Checks your statements**: the limit in the programme's own unit (words, characters with or without spaces, pages), names of other universities left over from another version, placeholders such as [programme name], and whether each question is answered. It plans the cut from a long master to each limit, paragraph by paragraph.
6. **Keeps the documents straight**: what each programme asks for (certified copies, translations, writing samples), what you have ready, and the fees in each currency.
7. **Follows up after you apply**: when to expect each decision, offers with reply-by dates, conditions, deposits and what you would really pay after a scholarship, and a polite email when a decision is late.
8. **Hands it all back** as a calendar, spreadsheets, email drafts, a checklist and a printable pack.

## Use it on your own data

Open `app/index.html` (see [Open the app](#open-the-app)) and choose **Bring in your own programmes**. Your first file starts your own plan; the sample stays one click away under *Take it with you*.

### What it reads

| Input | How to get it | What it is used for |
|---|---|---|
| **Programme pages** | Copy the page text from your browser and paste it, or save the page (File, Save page as) as `.html`, as Chrome's single file `.mhtml`, or as `.txt`/`.md`. Several at once is fine. | Dates and times, rounds, scholarships, references, documents, statement limits and questions, requirements, fees, start date |
| **Your own tracker** | Export your spreadsheet as CSV (Google Sheets, Excel with commas or semicolons, Numbers). Any column names: University, Uni, Course, Programme, Deadline, Closing date, Status, Fee, Link, Notes... | Status of each application, dates sent (`Submitted 28/11`), offers (`Offer (conditional 2:1)`, `reply by 15/01/2027`), and programmes you have no page for |
| **Referees** | Type them in, paste one per line (`Dr A. Example, dissertation supervisor, a.example@example.ac.uk`) or a CSV | Who writes for what and the emails |
| **Statement drafts** | Paste, or add `.txt`, `.md` or Word `.docx` files | Limit, leftover-name, placeholder and question checks; cut plans |
| **Exam timetable** | The `.ics` calendar file your student portal gives you | Busy weeks, so crunch weeks show on the chart |
| **Your details** | A short form: time zone, where you pay home fees, funding, degree result, English test | The binding deadline and the requirement checks |

Templates: [`data/template-tracker.csv`](data/template-tracker.csv) and [`data/template-referees.csv`](data/template-referees.csv) (also downloadable from the app).

```
University,Programme,Deadline,Time,Time zone,Status,Application fee,Link,Notes
Example University,MSc Example,15/01/2027,12:00,UK time,Not started,£0,https://www.example.ac.uk/apply,
```

It copes with messy versions: navigation and cookie-banner text in pasted pages, text copied out of a PDF prospectus with its hard line breaks and hyphens, tables pasted with tabs, Markdown tables, definition lists, FAQ pages, tables of several programmes or of dates by fee status, dates written as `15 January 2027`, `January 5, 2027`, `15.01.2027`, `2027-01-15`, `1-15 December`, `the first Friday in February` or without a year, times such as `12 noon`, `5.00 pm`, `11:59 p.m. Eastern`, `12:00 midnight CET` and `23:59 AoE`, `IST` on an Irish page, German labels such as `Bewerbungsschluss (EU/EWR)`, time zones in a tracker column (`Europe/Amsterdam`, `US Central`, `NZ time`), abbreviations in trackers (`MSc Applied AI` matches `MSc Applied Artificial Intelligence`), title rows above a spreadsheet's header, and blank rows. Anything it is unsure about (a date that reads either way round, an assumed year, a page with no time zone) is marked for checking, and every unreadable row or file is listed with the reason. Nothing you load leaves your device.

### What you get back

| From *Take it with you* | What it is |
|---|---|
| Calendar (`.ics`) | Every binding deadline at the exact time in your time zone, with alerts a week and a day before, plus every task on its day (register referees, chase, order transcripts, book a test, finish a statement, reply to an offer, pay a deposit) |
| Tracker (`.csv`) | One row per programme: closing time in your time and theirs, why that date, other dates, fee, references, referees, statement limit, checks and next step |
| To-do list, documents (`.csv`) | Tasks with a Done column; what each programme asks for |
| Referee emails | One `.eml` draft per referee (opens ready to send in Outlook or Apple Mail), all emails and reminders as one `.txt`, or copy to the clipboard |
| Checklist and this week | Markdown tick boxes for Notion or Obsidian, and the next seven days as text to paste |
| The pack, printed | Board, to-do list, programmes, referees and documents on paper or as a PDF |
| Plan file (`.json`) | Everything, including ticks and drafts, to reopen here or in the companion |

## Worked example: the sample

The sample is an invented applicant, Jordan Pell, a predicted 2:1 student at a UK university who pays international fees everywhere, needs funding and took IELTS in May 2024. They are applying to seven invented programmes (in the UK, Germany, Switzerland, Singapore and the United States), seen on Wednesday 2 December 2026 at 09:00 in London. The inputs are in [`data/sample/`](data/sample/).

- **The first real deadline is Wednesday 9 December at 09:00 in London**: Harbourline's scholarship round (17:00 Singapore time), 53 days before the 31 January date on its course page and in the applicant's own tracker. Rhinemark's merit scholarship (15 December, 23:59 CET) and Halvorsen's priority deadline for fellowships (5 January 23:59 ET, which is 04:59 on 6 January in London) also bind earlier than the dates in the tracker. Final call flags all three as "Update your tracker".
- **Strathlinn's scholarship needs an offer first** and offers take up to four weeks, so the binding date is 8 January, four weeks before the 5 February scholarship deadline. (In the sample the applicant applied early and already holds a conditional offer, so Strathlinn sits on the Arrivals board instead: reply by 15 January, conditions on track, £27,450 international tuition.)
- **Requirement checks**: the IELTS from May 2024 is more than two years old by the Harbourline deadline, so a new test is needed now; Lowmont asks for a first and the predicted result is a 2:1; two English exemptions are for completed degrees, so they are marked to check.
- **Referees**: 11 references between three referees, sent as 3 emails rather than a drip of portal requests. Because of the Harbourline and Rhinemark scholarship dates, 6 of those requests already have less notice than the referees asked for, so the to-do list says to register them today.
- **Statements**: the Harbourline statement of purpose is 59 words over its 500-word limit, still names Aldermoor and still contains `[programme name]`. The cut plan says to cut paragraph 6 (the one that names Aldermoor) to reach 486 words. The Rhinemark motivation letter is 43 characters over 4,000 including spaces.
- **Weeks ahead**: 24 tasks still open, 8 due this week (3 overdue), and one crunch week (from 14 December) with two deadlines. Application fees are €80, CHF 150, S$50 and $90, kept in their own currencies.

## Why it matters

This is a **Study and careers** tool, built for the application season final-year students are in right now. It also touches the brief's interest in **AI adoption and over-reliance**: it reads pages with transparent, checkable rules rather than a black box, shows the sentence each date came from, and marks what it is unsure about, so the applicant stays the one who decides. A missed scholarship round or a statement sent with another university's name in it costs far more than the minutes it takes to check.

## Open the app

1. Download the branch from GitHub (**Code**, then **Download ZIP**) and unzip it, or clone it.
2. Double-click `app/index.html`. It opens in any modern browser, works offline and makes no network requests. The sample is already loaded and worked through.
3. Choose **Bring in your own programmes** and drop or paste your pages.

Your plan is kept in the browser between visits. Use **Save plan** to keep a file you can open on another computer.

To rebuild the app after changing anything in `src/`: `python3 tools/build_app.py`. To regenerate the sample files: `python3 tools/make_sample.py` (seeded, so the files come out the same).

## Run the companion (Python)

Python 3.9 or newer, standard library only. From the `companion` folder:

```bash
cd companion
# read a whole folder of saved pages (plus your tracker, referees, details, drafts and exam calendar) into a plan file
python3 -m final_call extract ../data/sample/pages --tracker ../data/sample/my-tracker.csv \
  --referees ../data/sample/referees.csv --profile ../data/sample/profile.json \
  --drafts ../data/sample/drafts --exams ../data/sample/exam-timetable.ics \
  --as-of 2026-12-02T09:00 -o plan.json
python3 -m final_call board plan.json            # the departures board in the terminal
python3 -m final_call arrivals plan.json         # decisions, offers side by side, late-decision emails
python3 -m final_call digest plan.json --days 7  # what is due this week, for a weekly email or cron job
python3 -m final_call export plan.json --out exports       # calendar, CSVs, checklist, one .eml per referee and reminder
python3 -m final_call check-drafts plan.json ../data/sample/drafts --cut-to shortened   # a folder of .txt, .md or Word .docx drafts
python3 -m final_call recheck plan.json ../data/messy --apply   # pages saved again later: what changed since you read them
python3 -m final_call report plan.json -o report.html      # a printable report for an adviser
```

The plan file is the same format as the app's, so you can move between them.

## Tests

```bash
node --test tests/*.test.js                          # the model: 121 tests
python3 -m unittest tests/test_ui.py tests/test_exports.py   # 24 tests: the app in headless Chromium (Playwright) and the exported files
cd companion && python3 -m unittest discover -s tests        # 159 tests: the companion, including agreement with the browser model
```

The agreement test runs the browser app's model in Node.js on the sample, the messy files and every fixture set below, and checks that the Python companion produces exactly the same programmes, deadlines, checks, tasks, letters, calendar, CSVs and cut plans.

### How it was checked

Besides the sample, the model was handed to four rounds of review by someone who had not seen it being built, each writing invented programme pages in layouts the tests did not cover yet and working out the right answer by hand. Every page that came back wrong is now a fixture with its hand-worked answers, in [`tests/fixtures/`](tests/fixtures/):

| Fixture set | What it covers |
|---|---|
| `second-applicant` | A UK applicant: a rounds table in Melbourne time with a scholarship on the priority round, a Canadian table by applicant type in Pacific time, a Markdown page with an offer-first scholarship |
| `third-applicant` | A Dutch definition list, a New Zealand page with two trimesters, an Irish FAQ in "IST", a UK page saved with all its menus, a US page in lower-case "Central time" |
| `fourth-applicant` | An applicant in India (and one in Germany): PDF prospectus text, a German page with an AoE scholarship, a Singapore round for citizens only, "the first Friday in February", a table of three programmes |
| `over-eager` | Pages built to trip the newer rules: lists that are not PDF text, interview windows, fee-status and module tables, "every second Tuesday", "late applications will not be considered" |
| `plain-pages` | Five ordinary pages, checked last |

## Screenshots

![The departures board: seven programmes in order of the deadline that binds, each with the time in London and at the university, time left, why that date and the next step, above a list of what is due in the next 14 days and a chart of tasks and deadlines per week](docs/02-departures-board.png)

![One programme opened: the binding date in a box drawn in blue pen, requirement checks ticked, crossed or marked with an exclamation (Meets, Not yet, Check) with the sentence each came from, and the dates found on the page with the binding one highlighted in pink](docs/03-programme-checks-and-dates.png)

![Referees: who writes for what, shared out to meet each programme's rules, and one email per referee listing every programme and due date in their own time zone](docs/04-referees-one-email-each.png)

![A statement checked against Harbourline: 59 words over 500, still naming Aldermoor and holding a placeholder, with a paragraph-by-paragraph cut plan](docs/05-statement-cut-plan.png)

![Arrivals: an offer with its reply-by date and conditions, an application waiting to hear, and the offer's real cost after any scholarship](docs/06-arrivals-offers.png)

![Take it with you: the calendar download confirmed with its number of events and how to import it, and the other files to download, copy or print](docs/07-take-it-with-you.png)

![The first screen on a phone](docs/08-phone-first-screen.png)

![The departures board on a phone, under the washi-tape tabs, with each programme as a stacked row and the closest deadline ringed in red](docs/09-phone-board.png)

## How it looks

The app is kept like a bullet journal. The page is bright white dot-grid paper; headings, dates and margin notes are handwritten, and everything you read closely (programme names, times, the text of emails) is in a plain sans. The views are washi-tape tabs along the top. Lists use journal bullets: an empty box for something to do, a tick for done, a cross for closed, an exclamation for something to check. A ballpoint-blue pen draws the underlines, boxes and arrows, the closest deadlines are ringed in red, and one pink highlighter marks whatever binds you. The first screen is a two-page spread: on the left, what the app does and your first real deadline; on the right, a note card taped in with the next four deadlines and a key to the bullets. Motion is small (the pen strokes draw themselves once, the note card settles onto the page) and is switched off when your system asks for reduced motion.

Fonts, embedded in the page so it works offline:

- **Caveat** (headings and handwriting), by the Caveat Project Authors, SIL Open Font License 1.1: [`src/fonts/OFL-caveat.txt`](src/fonts/OFL-caveat.txt)
- **Nunito Sans** (body text and data), by the Nunito Sans Project Authors, SIL Open Font License 1.1: [`src/fonts/OFL-nunito-sans.txt`](src/fonts/OFL-nunito-sans.txt)

## Which language does what

| Part | Language | Roughly | What it does |
|---|---|---|---|
| `app/index.html` (built from `src/`) | HTML, CSS, JavaScript | 5,000 lines: model 2,900, interface 1,300, styles 700, page 90 | The whole job in the browser: reading, checks, referees, statements, arrivals, exports |
| `companion/final_call` | Python (standard library) | 5,900 lines | The same model, plus a whole folder of pages at once, Word drafts, re-checking saved pages, a weekly digest, all exports in one go and an HTML report |
| `tests/`, `companion/tests/` | JavaScript and Python | 4,900 lines | Model, five fixture sets, edge cases, browser, exported files, command line and the agreement between the two |
| `tools/` | Python | 650 lines | Builds the single-file app, writes the seeded sample, takes the screenshots |

## How it works

- **Reading a page**: the text is cleaned (HTML, MHTML and Markdown unwrapped, definition lists turned into "Label: value", navigation junk dropped, and hard-wrapped PDF lines joined back only when most long lines plainly run on) and split into sentences, list items and table rows. Each remembers the heading above it, and each table row remembers its column headers, so a date under "Offers released" is a decision and one under "non-EU/EEA" is for international applicants. Dates are found in every common written form; each is classified by the words just before it, then after it, then the whole sentence ("Decisions are released by" makes a decision date, "deposit of $500 by" a deposit). Times and time zones are taken from the same sentence, or from a sentence such as "All deadlines are at 12:00 noon UK time", or from the country. Reference, document, limit, prompt, requirement and fee rules work the same way, and everything keeps the sentence it came from.
- **The binding deadline**: dates are filtered to your fee status, turned into exact instants with a built-in time-zone table (EU, US, Australian and New Zealand summer-time rules, fixed offsets and Anywhere on Earth), and the date that keeps your options open is chosen: funding first if you need it, then rounds, then the final date; rolling admissions get a target; a scholarship that needs an offer first is pulled forward by the decision time.
- **Referees** are shared out greedily, earliest deadline first, meeting academic and professional minimums and balancing the load. **Statements** are scored for the questions they answer with keyword groups; the cut plan keeps the opening, the closing and the first paragraph answering each question, and cuts the rest longest first until the draft fits, then puts back any cut it no longer needs.
- The browser app keeps all of this in one block between `/* MODEL START */` and `/* MODEL END */`, which Node.js runs for the tests. The companion is a line-by-line port.

## Limitations

- It reads pages with rules, not understanding. Unusual phrasing can be missed or misread, which is why every date shows its source sentence and anything uncertain is marked. Always check the binding date against the page itself.
- A page that lists several programmes is read for the first one (or the one named in its title), with the others' dates switched off and a note saying how to switch. A page with two intakes uses the earliest deadline still open until you untick the other intake's dates.
- A scanned PDF cannot be read: open it and paste the text. Old Word `.doc` files are not supported; save them as `.docx` or `.txt`.
- Degree equivalences (a UK 2:1 is "about" a 3.3 GPA) are rough guides; universities convert differently.
- The time-zone table covers the zones applicants usually meet and today's summer-time rules, not historical changes.
- Costs are not converted between currencies, because exchange rates move.
- Statement topic checks look for words and phrases; they cannot judge whether an answer is good.

## What could come next

- Read PDFs of programme brochures directly, using the browser's own PDF text layer.
- A shared view for a referee: one link listing everything they have agreed to write, which they can tick off.
- Watch a programme page for changes and re-check it automatically each week (the companion's `recheck` is the start of this).
