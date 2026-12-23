# Fair hearing

**Run a case or pitch competition from the sign-up export to the results: a conflict-free draw, score sheets, fair results that allow for tough and lenient judges, and feedback for every team.**

Student societies run judged competitions all the time: consulting case competitions, enterprise pitch nights, law moots, hackathons. The organiser's job is the same every time, and it is usually done by hand in a spreadsheet the night before: turn a messy sign-up form into heats, put judges on panels without any of them judging a team they are connected to, make sure every panel has someone to chair it, cope when a team drops out or a judge cancels on the morning, collect the score sheets, spot the missing and mistyped ones, work out who goes through, and send every team its feedback.

Fair hearing does that job. It reads the files you already have, makes the draw, mends it on the day, reads the judges' sheets in whatever layout they come in, and ranks the teams fairly: different rooms hear different judges, some judges mark harder than others, and the fair score takes each judge's tendency out. It shows the plain average beside it, says in words exactly what changed and why, and tells you how sure you can be. Everything runs in your browser; nothing you load leaves your device.

![The first screen: a pine-green wall with winter daylight falling across it, the winners of the sample competition in large type, a board showing which teams go through by plain average and by fair score, and three judges' chairs on a pale floor beside the counts of teams, conflicts and score sheets](docs/01-first-screen.png)

There are two parts:

- **The browser app** (`app/index.html`): one file that works offline when you double-click it. Bring in the sign-ups and the judges, make and adjust the draw, record changes on the day, read the score sheets, see the results (for one competition or a whole series of rounds) and take away everything the day needs.
- **The Python companion** (`fair_hearing/`): the same model on the command line, tested to give identical results, plus the jobs a browser does less well: an itinerary and a calendar file for every person in a folder, merging a folder of judges' own score files, printable HTML results, feedback and series reports, a pre-flight check with an exit code, and a stress test of your draw before the day.

## Who it is for

- The competitions officer of a student society running a case competition, a pitch night, a moot or a hackathon.
- A society running a term of practice rounds to choose the team it sends to an outside competition.
- A teacher or careers adviser running a school enterprise final, or anyone running an assessment day with several panels.
- Anyone who has had to explain to a disappointed team why they did not go through.

## Using it on your own data

1. **Sign-ups.** Drop the export from your sign-up form under Teams: Google Forms, Microsoft Forms, a ticketing site's attendee list, a students' union export, or a sheet you keep. It reads one row per team (with "Member 1 name", "Member 1 email" columns, or a single "Members" column) or one row per person (with a team name column, and first and last names together or apart). Commas, semicolons or tabs, quoted fields, a byte order mark, UTF-16 "Unicode text" from Excel, blank rows, extra and reordered columns are all fine, and so are names in any script. If a team signed up twice, the latest submission is kept; if one member typed the team name differently ("Hawk", "team hawks"), the row joins its team and the app says so. Timing notes such as "not before 2pm", "must leave by 4pm (train)" or "we have a seminar until 2pm" become times the draw respects. If a heading is not recognised, choose the column yourself under "Columns read". Template: [`data/templates/teams-template.csv`](data/templates/teams-template.csv).
2. **Judges.** Drop your judges list under Judges: name, organisation, email, role ("Chair" or "Experienced" marks someone who can chair a panel), when they are free, any declared conflicts ("Kestrel Partners (mentor)", "Brackenfield University (alumna)", "Daniel Mwangi (my brother)") and the most sessions they will sit. A plain pasted list of names also works. Template: [`data/templates/judges-template.csv`](data/templates/judges-template.csv).
3. **The day.** In The draw, set the rooms, judges per panel, start time, presentation, questions and changeover minutes, breaks, and the final. The draw is made at once; swap teams with two clicks, pin teams or judges in place, or edit a panel seat, and every rule is checked again immediately.
4. **On the day.** If a team withdraws or a judge cannot come, arrives late or has to leave early, record it under "On the day". The draw is mended without moving anyone else: seats a judge can no longer fill go to free judges with no conflict, and you get a ready-to-send message for everyone affected. Every change can be undone, and undoing one keeps any score sheets added since.
5. **Score sheets.** After the heats, drop in the judges' sheets: a form's response export, one file per judge, a long list of criterion marks, a grid of totals, or type paper sheets in. Names with typos are matched ("Ironbrige" is Ironbridge, "Dr Achterberg" is Helen Achterberg), "7/10", "8,5" and "n/a" are understood, and duplicates are resolved. Download a score template for your draw from the Score sheets view.
6. **Results.** See the standings, who goes through, each team's chance of going through if the judging were re-run, and whether the last place is too close to call. Change the method, the number going through, per-room winners plus wildcards, the tie-break and how cautiously judges' tendencies are trusted.
7. **Across rounds.** Running a series of practice rounds? Add each round's project file to see one table across the series.

**What you get back:** the order of play (CSV, printable, door signs), a calendar file for the whole day and for every team and judge, team and judge itineraries ready to paste or to send by mail merge, printed score sheets with each judge's teams filled in, the conflict register, results with every method side by side, an announcement ready to paste, a feedback page for every team, the series table, and a project file to reopen later or send to a co-organiser. CSV files open cleanly in Excel, accents and all.

## A worked example: the sample competition

The app opens on an invented Winter Case Challenge (Saturday 5 December 2026): 18 teams from six made-up universities, 12 judges from made-up firms, three rooms, panels of three, a tea break at which panels change rooms, and a final for four.

- **Sign-ups.** Copperleaf signed up twice (the first time with a member missing): the later submission is kept. Tidewater asked not to present before 14:00 ("Two of us have a seminar until 2pm") and Saltmarsh must leave by 4pm; the draw respects both.
- **Conflicts.** Nine are found: Dr Ruth Calloway works at Ashcombe University (four teams, found from both her organisation and her email domain), Sunita Rao is a Brackenfield alumna (three teams), James Whitlock mentors Kestrel Partners, and Grace Mwangi's brother is in Foxglove. None of them hears a team they are connected to, and four judges change rooms at the break, linking all three rooms.
- **On the day (try it).** Withdraw Tidewater and mark Priya Natarajan as unable to come: nobody else moves, James Whitlock and Dr Ruth Calloway are given her two seats, and each gets a message saying which panel to join, when, and which teams they will hear.
- **Score sheets.** 53 of the 54 expected heat sheets arrive. Tom Okonjo's sheet for Granite is missing (Granite is scored on its other two judges), Felix Brandt resubmitted one sheet (the later one is kept), and one of Helen Achterberg's sheets is flagged: she gave Tidewater 25.5%, about 31 points below what Tidewater's other judges and her own usual marking suggest. It looks like three marks typed as 1.
- **Judges.** Helen Achterberg marks hardest (about 9.7 points below the field for the same work), James Whitlock most generously (about 4.8 above).
- **Results.** Granite, Hawthorn and Co, Juniper and Kestrel Partners go through. Kestrel Partners is through only once judges' tendencies are allowed for: its panel included the toughest judge, and on the plain average Quarry Analytics would have gone instead. Even then Kestrel Partners ties with Meridian, who heard the same three judges, and the competition's tie-break (the Handling questions mark, 7.0 against 6.3) settles it.
- **How sure.** Re-running the judging 200 times with each judge's tendency and the disagreement seen on the day, Granite goes through 94% of the time, but Kestrel Partners only 25% and Meridian 33%. The app says plainly that the last place should be treated as open.
- **The final.** The order is drawn by lot and a five-judge panel is chosen with no conflicts with any finalist. Juniper win, and would win about half the time (51%) if the final were judged again.
- **Across rounds.** "Try three sample rounds" loads an invented autumn series of three practice rounds for eight teams. Across the series Fernbrook, Gatehouse, Cobalt Strategy and Ember are selected; the third round's case was about 13 points harder than the second's. Averaging each team's plain round averages would have selected Ashdown Analysts instead of Ember, who drew the toughest judge twice and missed the easiest round.

![Results: a "tie at the cut" label with the decision and how sure it is in words, above the heats standings with each team's fair score, judging noise, plain average and chance of going through](docs/02-results.png)

## Why it matters

This build sits in **Societies and events**: it is the tool a society committee reaches for every time it runs a competition. It also touches two of the research themes behind these builds:

- **Decisions people can check.** Judging panels are a small, human version of the decisions Benjamin's research is about: a score is produced, someone acts on it, and the people affected deserve to know why. Fair hearing never hides behind the adjustment. Every fair score is shown with the plain average, the judges' tendencies that moved it and what each sheet would have been without them; four methods are compared side by side; and close calls are shown as close, with a chance of going through rather than a false certainty.
- **Governance and fairness.** Conflicts of interest are found from what judges declare and from what the files reveal (shared institutions and email domains), kept off panels, and recorded in a register with how each was handled: the same discipline an AI governance process asks of any decision system.

For a consulting interviewer, it is also a neat piece of operations design: a constrained scheduling problem (rooms, times, availability, conflicts, chairs, colleagues kept apart) solved by a seeded local search and repaired with minimal disruption on the day, and a measurement problem (rater severity) solved by a linked design plus a small regression.

## Opening the app and running the companion

**The app:** download the branch (on GitHub, choose Code, then Download ZIP), unzip it and double-click `app/index.html`. It opens in any modern browser and works offline. Choose **Use your own sign-ups** and drop your files, or open a saved project file.

**The companion** needs Python 3.10 or later and nothing else. From the folder you unzipped:

```bash
python -m fair_hearing check --teams data/winter-case-challenge-teams.csv --judges data/winter-case-challenge-judges.csv
python -m fair_hearing draw --teams data/winter-case-challenge-teams.csv --judges data/winter-case-challenge-judges.csv \
    --event "Winter Case Challenge" --date 2026-12-05 --rooms "Room A,Room B,Room C" --start 13:00 \
    --break 3:20:Tea --tries 20 --out out/my-draw
python -m fair_hearing stress --project data/sample-project.json --runs 300
python -m fair_hearing repair --project data/sample-project.json --withdraw Tidewater --absent "Priya Natarajan" --out out/mended
python -m fair_hearing collect data/score-sheets --project data/sample-project.json --out out/merged.csv --chase out/chase-list.csv
python -m fair_hearing results --project data/sample-project.json --html out/results.html
python -m fair_hearing feedback --project data/sample-project.json --out out/feedback
python -m fair_hearing series data/series/round-1.json data/series/round-2.json data/series/round-3.json --top 4 --html out/series.html
```

- `check` lists every problem in the files and exits with code 1 if anything must be fixed, so it can sit in a checklist the week before. `--team-column "team=Crew"` says which heading holds a field when it is not recognised.
- `draw` writes `project.json` (open it in the app), the order of play, a calendar for the whole day, the conflict register, a score template, mail-merge files, and a folder with an itinerary and a calendar file for every team and every judge. `--tries 20` tries twenty seeds and keeps the best draw; `--break 3:20:Tea` adds a 20-minute tea break after the third slot. Everything else (timings, the final, how many go through, the marking scheme) comes from a project file or `--format FORMAT.json`: see [`data/templates/format-example.json`](data/templates/format-example.json), where any setting can be left out and `"rubric"` can name a ready-made scheme (`case`, `pitch`, `moot` or `hackathon`). Given a project that already has a draw, `draw` keeps it, so the files match anything already sent, unless you add `--redraw` or change something the draw depends on.
- `stress` invents hundreds of competitions on your draw (team strengths, judges' tendencies and sheet noise you can set) and reports how often each method picks exactly the right teams, compared with keeping fixed panels all day.
- `repair` records changes on the day (`--withdraw`, `--absent`, `--leaves "Name=15:00"`, `--arrives "Name=14:00"`, `--restore`, `--clear`), mends the draw and writes the messages to send, the mended project and fresh itineraries for the people affected.
- `collect` merges a folder of judges' own score files, in any mix of layouts, into one file the app reads, and writes the list of sheets still to chase.
- `results` prints the standings, each team's chance of going through and the decision in words; `--html` writes a printable report with a chart of judges' tendencies. `--scores` (here and in `feedback`) reads sheets from files or folders instead of the ones saved in the project.
- `feedback` writes one printable feedback page per team plus an index and a mail-merge file.
- `series` combines several rounds into one table, allowing for each judge and for how hard each round was, and shows what plain averaging would have chosen instead.

## Screenshots

**How it looks.** The app opens on a hall made ready on a winter morning: a pine-green wall with daylight falling across it, three judges' chairs on a pale floor, and the result on the board, with the same teams by plain average and by fair score so you can see who crosses the line and why. Below that it is a calm white working tool. Pine green marks what is settled and lingonberry red only what needs a person to look at it. Headings are in Familjen Grotesk, text in Source Sans 3. The six views run along a bar that stays at the top and says where each stage stands (a scrolling row at phone width), and a team's reasons open under its own row in the standings. The lines on the board settle into place once on opening, and the daylight drifts as you scroll; both are off for anyone who prefers reduced motion.

![Why a team went through: Kestrel Partners' plain average, each judge's sheet and tendency, the sheet without it, and its marks against the median team, opened under its row in the standings](docs/03-why-a-team-went-through.png)

![The draw: checks in words, the On the day panel, then the order of play by room and time with panels above each session, institutions colour-coded, and the tea break where panels change rooms](docs/04-the-draw.png)

![On the day: Tidewater withdrawn and Priya Natarajan unable to come; her two seats go to free judges and each gets a message to send](docs/05-on-the-day.png)

![Score sheets: the checks (a sheet to check, a missing sheet with a button to type it in, a resubmission) and the board of who has scored whom, coloured by mark](docs/06-score-sheets.png)

![Tough and lenient judges: each judge's tendency in points with a 95% range, from Helen Achterberg (hardest) to James Whitlock (most generous)](docs/07-tough-and-lenient-judges.png)

![Across rounds: three practice rounds combined, with each team's score in each round, its strength across the series, the four selected, and what plain averaging would have changed](docs/08-across-rounds.png)

![The final: the winners, Juniper, the final standings, each finalist's chance of winning and the margin against the judging noise](docs/09-final.png)

![Take away: the order of play, itineraries, score sheets, conflict register, results, feedback and the project file, each ready to download, print or copy](docs/10-take-away.png)

![A ticketing site's attendee export read and explained: the columns it used, and the team names typed four different ways joined to their teams](docs/11-messy-export.png)

![The app at phone width](docs/12-phone.png)

![The standings at phone width, one team to a row with its score, noise and chance of going through](docs/13-phone-standings.png)

## Which language does what

| Part | Language | Lines (roughly) |
|---|---|---|
| Model: reading files, conflicts, the draw and its repair, score sheets, fair results, chances, series, exports (`src/model.js`) | JavaScript | 2,770 |
| Interface: six views, charts, uploads, printing and downloads (`src/ui.js`, `src/style.css`, `src/shell.html`) | JavaScript, CSS, HTML | 2,770 |
| The same model, mirrored (`fair_hearing/model.py`) | Python | 4,050 |
| Companion jobs: check, draw folders, stress, repair, collect, results, feedback and series reports, command line (`fair_hearing/`) | Python | 1,880 |
| Tests: agreement between the two models, the model, the companion and the app in a browser (`tests/`) | Python, JavaScript | 3,430 |
| Sample generator, app builder and screenshots (`tools/`) | Python | 770 |

`tools/build_app.py` assembles `app/index.html` from `src/`, with the fonts embedded as base64 and the sample projects included; `--check` fails if the built file is out of date. `tools/make_samples.py` makes every file in `data/` from fixed seeds.

## How it works

**Reading files.** Each file is split into rows (the delimiter is sniffed from the first lines), the heading row is found among the first dozen, and each heading is matched against the names people actually use ("Team name", "What is your team called?", "Which university do you attend?", "Team member 2 - full name"), with some fields matched only exactly so that a column like "Attendee Status" is never mistaken for people's names. One row per team and one row per person are told apart by whether team names repeat. A lone row whose team name is one letter away from a bigger team's joins it. Timing notes are read with a small set of patterns, and anything that cannot be read is listed with its row number.

**Conflicts.** A judge is linked to a team when they declared the team, one of its members or its institution; when their organisation is the team's institution; when they share an institutional email domain (webmail never counts); or when they are listed in the team. You can dismiss or add conflicts, and the register records each one and how it was handled.

**The draw.** Teams are dealt into rooms so each institution's teams are spread out. Then a seeded search swaps teams between slots and judges between seats, keeping any change that does not make things worse, scoring each arrangement with weighted penalties: hard rules (a conflict, a judge or team outside their times, a judge in two rooms, a judge over their limit) far outweigh the soft aims (full panels, a chair on every panel, linked rooms, colleagues from one firm split up, even rooms, gaps at the end). The random numbers come from a 32-bit generator implemented identically in JavaScript and Python, so the same seed gives the same draw in both. On the day, the repair pins every team and every judge who can still sit, and runs the same search on the empty seats alone.

**Fair scores.** Each sheet becomes a percentage (each mark divided by its maximum, weighted). The fair score fits every sheet as *team strength + judge tendency + noise*, by alternating least squares, with each judge's tendency shrunk towards zero as if they had also given a couple of average marks, so a judge with three sheets is not over-read. Because judges change rooms, the tendencies are estimated across the whole competition. A sheet is flagged for checking when it is far from what the team's other judges and that judge's usual marking predict, compared leave-one-out. The plain average, each judge's standardised marks and each judge's rankings (Borda) are computed alongside.

**How sure.** The typical noise on one sheet comes from how far sheets stray from the fit. The chance of going through re-runs the judging 200 times: every team keeps its fitted strength and every judge their tendency, each sheet gets fresh noise of that size, and the whole fit and decision are repeated. The noise comes from sums of twelve uniform random numbers, which keeps JavaScript and Python identical to the last digit.

**Across rounds.** Every heat sheet from every round is fitted as *team strength + judge tendency + round difficulty + noise*, with teams and judges matched by name across rounds. A judge who sits in several rounds is measured once, a harder case counts against nobody, and a team that missed a round is ranked on the rounds it played.

## Limitations

- The fair score needs judges who heard teams in more than one room. With fixed panels it cannot separate a tough panel from a weak room, and the app says so.
- How much the adjustment helps depends on how different the judges are compared with how much a single sheet wobbles. The companion's `stress` command shows this for your own draw: on the sample, with judges' tendencies spread by 4 points and sheets wobbling by 6, the fair score picks exactly the right four teams in 22% of invented competitions against 20% for the plain average, and keeping fixed panels all day does about as well (25%). When judges differ more, rotation and adjustment pay off more. With three judges per team, no method is certain, which is why the chance of going through is shown.
- The chance of going through assumes the fitted strengths and tendencies are right and only the sheet noise varies, so it describes how settled the decision is, not a probability that a team "deserved" to go through.
- It assumes a judge's tendency is the same for every team. A judge who is harsh only on, say, technical pitches is not modelled.
- Panels sit for a whole session, between breaks. A judge who arrives after a session starts or leaves before it ends is taken off that session's panel rather than swapped in mid-session, and the message to them says so.
- Timing notes are read with patterns, not understanding. Unusual notes are flagged and treated as free all day, so check them.
- It cannot fix a marking scheme that rewards the wrong things, and it is a tool for organisers, not a substitute for the judges' own discussion.

## What could come next

- A calibration exercise: every judge scores the same recorded presentation before the day, and those marks anchor the tendencies from the first heat.
- Carrying judges' tendencies from one competition to the next, so a judge's known habits inform the first round they sit.

## Tests

```bash
node --test tests/model.test.js                       # the JavaScript model
python -m unittest discover -s tests -p "test_*.py"   # agreement between JavaScript and Python, the companion, the app in a browser
python tools/build_app.py --check                     # the app file is up to date
```

The agreement tests run the model functions in Node and in Python on the same inputs (thousands of cases, including the whole sample competition, every export, every draw, day-of repairs, chances and the series) and require identical results. The browser tests need Playwright for Python and skip without it; the agreement tests need Node.js and skip without it.

## Data, privacy and licences

Everything you load stays in your browser: the page makes no network requests, and the project file is saved to your own device. The sample competition, the sample series, their universities, firms, people, marks and comments are all invented by `tools/make_samples.py` (seeded, so it always makes the same files), with email addresses on the reserved `.example` domain. The fonts, Familjen Grotesk (medium and bold, from `@fontsource/familjen-grotesk`) and Source Sans 3 (regular, italic and semibold, from `@fontsource/source-sans-3`), are Latin subsets embedded under the SIL Open Font License 1.1; see `src/fonts/OFL.txt`.
