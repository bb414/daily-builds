# Selection night

**Turns your squad's WhatsApp replies, form answers and team-app export into legal, fair matchday squads, with the team message ready to paste.**

Every week a rugby captain or selector does the same job by hand: scroll back through the squad chat to work out who said "in", who said "out", who is "50/50", who can only do the 2nds and who has not replied at all; pick a 1st XV and a 2nd XV with enough trained front-row players to satisfy the laws; make sure the same lads are not left out every week; then type the team into the chat, print a sheet for the changing room and the referee, and do it all again on Friday night when someone drops out.

Selection night does that job in the browser, on your own files, without uploading anything. It also works for rugby sevens, football, netball and hockey squads (without the front-row rules).

![The first screen: a stadium scoreboard asking Who's in? in amber lamps, number cells for 46 in, 11 out, 1 maybe and 2 to chase, both fixtures, and the 1st XV drawn on a pitch in their positions](docs/01-first-screen.png)

## Who it is for

- Club and university team captains, coaches and selection committees who pick one or more teams every week from a squad chat.
- Anyone who keeps availability in WhatsApp, a Google or Microsoft Form, or a team app, and the squad list in a spreadsheet.

## Use it on your own data

Open `app/index.html` (double-click it; it works offline) and press **Use your own squad and replies**, or drop files anywhere on the page. You can drop several at once; the app works out what each one is and tells you what it decided.

| What | Formats it reads | Template |
|------|------------------|----------|
| Squad list | CSV, TSV or `.xlsx`, with or without a title row; columns found by name, including common variants (Name or First name + Surname, Positions or Plays, Front row trained or Scrum trained, Rating or Grade, Usual team or Normally plays for, Nickname, Mobile, Role or C / VC, Goal kicker, Status, Injured until, Notes); positions as words, codes or numbers ("Loosehead (can do TH)", "No.8", "10 / 12", "W/FB"). If positions or front-row training are missing, the app says so at the top and lets you pick the column; you can also edit players in the app. | [squad-template.csv](samples/templates/squad-template.csv) |
| This week's replies | WhatsApp chat exports from iPhone (the `.zip` it makes, or `_chat.txt`) and Android (`.txt`, 12 or 24 hour, day or month first); Google or Microsoft Forms exports (CSV or `.xlsx`, one or several match columns); team-app attendance exports (Accepted, Declined, Tentative, Unanswered); a pasted list ("In: Tom, Sam" / "Out: Ben (injured)") | [replies-template.csv](samples/templates/replies-template.csv) |
| Season record (optional) | the app's own export, or any CSV with Date, Team, Number, Player and Status | [history-template.csv](samples/templates/history-template.csv) |
| Weeks ahead (optional) | a form with one column per date, including Google Forms grid questions ("Which Saturdays can you play? [12 Dec]") | [weeks-ahead-template.csv](samples/templates/weeks-ahead-template.csv) |
| Fixture list (optional) | CSV or `.xlsx` with Date, Team, Opponent, H/A, KO and Venue | [fixtures-template.csv](samples/templates/fixtures-template.csv) |
| Training register (optional) | one row per player and one column per session (Y or a tick), or one row per mark (Date, Name, Present) | [training-template.csv](samples/templates/training-template.csv) |

What you get back:

- **The team message** for each team, ready to paste into WhatsApp (bold titles, numbered players, replacements, travelling reserve, meet time and notes).
- **The chase message** naming who has not replied, who said maybe and whose reply could go either way.
- **Printed sheets**: an A4 team sheet per team, and a referee's sheet marking every front-row trained player and the role each replacement covers.
- **Team sheets as CSV**, one row per player for a spreadsheet or the club website.
- **A calendar file (.ics)** for each team's match, starting at the meet time with the team in the notes, and a whole-season fixture calendar.
- **A change message** when someone drops out after the team has gone out, with the fewest changes that keep every team legal.
- **A shout-out** for any future week that is short of players or front-row players.
- **A project file** to reopen next week on any device, and a season record CSV.

Every reply the app reads shows the message behind it, and you can change any player's answer, or set a condition (bench only, one team only, arriving late), in one tap. Nothing you load leaves your device. The app saves your work in the browser where it can, and the project file is the reliable way to keep it.

`samples/messy/` holds the awkward versions the import is tested against: a semicolon-separated export with a title row and duplicate rows, an Android chat with US dates, a team-app export, a pasted list, a Microsoft Forms `.xlsx` and an iPhone `.zip`. `tests/data/harrowgate/` is a second invented club, written by hand to test the tool on files it had never seen.

## A worked example

The sample is an invented club, Corvid Park RFC, with 60 players, two teams and a week of replies (`samples/`; every name and number is made up).

- **Replies.** 63 replies are read: 58 from the squad chat after the captain's call on Monday 30 November at 18:02 (everything earlier is ignored) and 5 from a form. 46 players are in, 11 out, 1 maybe and 2 have not replied. Theo Barnard said "in" on Monday and pulled out on Thursday, so he is out. George Tranter's reply came from a number not saved as a contact and is matched by his mobile. "Harvey's out, calf still bad" from Rhys counts for Harvey. Max Delaney said "in" in the chat and "No" on the form a day later; the app uses the newer answer and shows the conflict.

![The Replies view: 46 in, 11 out, 1 maybe and 2 to chase, the chase message, two sources that disagree, and the drop zone for files](docs/02-replies.png)

- **Pick.** The 1st XV is a full, legal 23 with six front-row players and a replacement for the hooker, loosehead and tighthead (World Rugby Law 3.8). Only 10 front-row players are available, so the 2nd XV names 18 rather than 20; the app says why and offers the other legal option (22 and 20). Players who have been available but left out in recent weeks get a better chance of a game in their usual team, so Will Dunmore, Oscar Lund and Elliot Varley start for the 2nd XV. Six available players are not picked, each with a reason.

To change a side, press a player on the pitch and then another to swap them. The substitution board along the foot of the screen says why the player was picked, offers the best people to bring in, and has an Undo. It will not put an untrained player in the front row. If there are not enough players for every team, one press picks only the teams that can be filled, and that can be undone too.

![The Pick view: both sides on their pitches, the 1st XV fly-half pressed, and the substitution board offering players to bring in](docs/03-pick.png)

- **Team sheet.** The 1st XV message, the printed sheets and the downloads.

![The Team sheet view: the WhatsApp message for the 1st XV, the copy button, the fixture form filled from the fixture list and the downloads](docs/04-team-sheet.png)

- **After sending.** Mark the teams as sent, then take Tom Hadley out ill: Callum Strachan moves up from the bench to loosehead, Dan Whitcombe comes up from the 2nds to the 1st XV bench, Euan McAllister moves up to tighthead for the 2nds, and the 2nds' bench is cut to fit the law. The change message lists exactly that.

![The change message after Tom Hadley drops out, with the moves explained and the control for taking out another player](docs/05-changes-after-sending.png)

- **Weeks ahead.** A form about the next four Saturdays shows 19 December is short: only four front-row players are available, so the 1st XV can name 18 and the 2nd XV has no trained front row. 12 December is tight (the 2nd XV names 18 of 20) and both January dates are fine.

![Weeks ahead: four fixture panels, 19 December lit red as short with a shout-out button, and the grid of who said what](docs/06-weeks-ahead.png)

- **Season.** Seven weekends recorded; eight players have been available often but picked less than half the time.

![The Season view: appearances per player as rows of lamps and squad depth per weekend against the 43 places needed](docs/07-season.png)

It works at phone width too:

![The Pick view on a phone: the 1st XV on the pitch, 1 to 15, each a lit shirt number with the surname under it](docs/08-phone-pick.png)

## How it looks

The app is dressed as a stadium scoreboard on selection night: black LED panels in a dark housing in front of a floodlit stand, headings and numbers in amber dot-matrix lamps, everything you read in a plain sans, red for anything that needs doing (players to chase, red cards, a short weekend) and a green lamp for a team that is good to go. Every count sits in a scoreboard cell with the unlit lamps showing faintly behind it, the first screen is the board itself (the week's replies, a fixture row per team and the 1st XV on a pitch). The Pick view stands each side where they play, seen from behind and attacking up the page: 1, 2 and 3 from the left, the flankers outside the locks, the backs out to the right with 11 on the left and 15 behind, on pitch lines drawn to their true distances. Other sports get the same shirts without the pitch. Panels switch on in steps rather than fading, and all motion is off when the device asks for reduced motion.

The fonts are embedded in the page, so it needs no internet: [Doto](https://github.com/oliverlalan/Doto) for the dot-matrix headings and numbers, [DotGothic16](https://github.com/fontworks-fonts/DotGothic16) for the smaller headings and [Public Sans](https://github.com/uswds/public-sans) for everything you read. All three are under the SIL Open Font License 1.1 ([app/OFL.txt](app/OFL.txt)).

## Why it matters

This is a team and sports leadership tool first: it takes a weekly chore from an hour of scrolling and second-guessing to a few minutes, and it applies the front-row laws, which matter for player safety, every time rather than when someone remembers. It is also a small study in explainable decision-making. Every pick shows its reasons (fit to the position, rating, games missed, usual team, training, the next best player and the gap), every reading of a message shows the message behind it, and every decision the app makes on your behalf (a smaller bench, a front-row player kept back) is written out with the alternative. The point is a selection a captain can defend to the squad, not a black box.

## Open the app and run the companion

- **App:** download the branch (Code, Download ZIP on GitHub), unzip it and double-click `app/index.html`. No installation, no internet needed. It opens with the sample worked through.
- **Companion (Python 3.10 or later, standard library only):** from the folder you unzipped, run (use `python` instead of `python3` on Windows)

```bash
python3 -m selection_night pick --squad samples/squad.csv --replies samples/whatsapp-chat.txt \
  --replies samples/form-responses.csv --history samples/season-so-far.csv \
  --fixture "1st XV|2026-12-05|Haddon Moor|away|14:30|11:45|Haddon Moor RFC" --out this-week
python3 -m selection_night --help
```

If your squad list uses column names the tool does not know, tell it which is which, for example `--columns "positions=Plays,fr=Scrum trained?,team=Normally plays for"`.

The companion gives the same answers as the app (tests prove it) and adds jobs that suit a command line:

- `pick` writes every team's message, the team sheets as CSV and printable HTML, the calendar and the chase message in one go, and exits with code 2 if any team has a red card.
- `change` repairs teams already sent from the exported team-sheets CSV and new replies (or `--out-of "Tom Hadley:ill"`) and writes the change message.
- `season` merges a folder of season records, team-sheet exports and project files into one record and writes appearances, a season report page and the list of players due a game.
- `check` checks a team sheet someone picked by hand against the same rules (exit code 1 on a red card).
- `merge` combines several reply files into one availability CSV and lists conflicts; `chase` prints the chase message.
- `squad` starts or extends a squad list from the names in the replies, or proofreads one row by row.
- `ahead` reports the weeks ahead with shout-outs; `fixtures` writes a season calendar; `training` reports attendance and regulars who have stopped coming.

Run the tests with `node --test` (JavaScript model, Node 18 or later) and `python3 -m unittest discover -s tests -p "test_*.py"` (Python, including the tests that check both versions agree; these are skipped if Node is not installed, and the browser tests if Playwright is not). `python3 tools/make_samples.py` rebuilds the sample files (`--check` confirms they are current) and `python3 tools/take_screenshots.py` retakes the screenshots (needs Playwright).

## Which language does what

| Part | Language | What it does | Lines (roughly) |
|------|----------|--------------|-----------------|
| `app/index.html` | HTML, CSS, JavaScript | The whole tool in one offline file: the model (about 2,800 lines between `MODEL START` and `MODEL END`) and the interface (about 2,300 lines), plus the sample and three embedded fonts | 5,100 |
| `selection_night/` | Python | A faithful port of the model (including helpers that copy JavaScript's text and number behaviour exactly) and a command-line tool with ten commands and HTML reports | 6,500 |
| `tests/` | JavaScript and Python | 390 model tests in JavaScript; 253 Python tests, including 14 that drive the app in a browser and parity tests that run the app's own model in Node and compare the outputs byte for byte | 5,700 |
| `tools/` | Python | The seeded sample generator and the screenshot script | 800 |

## How it works

1. **Reading replies.** A WhatsApp export is split into messages (iPhone and Android layouts, dates either way round, multi-line messages, system notices, media lines). The app finds the latest availability call and reads every message after it for a yes, a no or a maybe, with second thoughts ("actually can't now") winning and replies about someone else ("Dave's out") counted for them. Conditions are picked up as they ride along: 2nds only, bench only, arriving late and when, needs a lift, can cover hooker. Questions and chatter are skipped. Forms and team-app exports are read by column, newest answer first.
2. **Matching names.** Senders are matched by full name, nickname, mobile number, first name and initial, a first name or surname only one player has, common short forms (Tom and Thomas) and close spellings. Anything uncertain is listed for you to pick from.
3. **Scoring.** Each available player gets points at each position: fit to the position (100 for a first choice, less down their list, 60 for a close cousin), rating, a fairness bonus for weekends available but left out (only in their usual team), a small pull to their usual team, and optional training points. Maybes and late arrivals lose points.
4. **Picking.** The starting places for each team are filled by the Hungarian algorithm, which finds the best arrangement across all positions at once. A higher team's bench is cut if that is what it takes for every lower team to start a full side. Benches are built to Law 3.8: front-row cover for the roles the squad size requires, then scrum-half cover, then forwards and backs in the usual split. When there are not enough front-row players for every team's full bench, the benches are planned first so every team stays legal, and front-row players are kept out of other positions if a later team needs them.
5. **Checks.** Every team gets referee's cards: red for anything that breaks the laws or the squad (no contested scrums, too few front-row players, an injured or unavailable player picked), yellow for things worth a word (out of position, maybes, late starters, no goal-kicker, someone left out again).
6. **After sending.** Players keep a bonus for the place they were sent to, and moving costs the same, so a normal pick finds the fewest changes that fill the gaps.

## Limitations

- It reads words, not minds. Sarcasm, in-jokes and replies about a different fixture can fool it, which is why every status shows the message behind it and can be changed in one tap.
- WhatsApp does not export who voted in a poll, so polls cannot be counted; typed replies can.
- The front-row checks follow World Rugby Law 3. Many competitions set their own replacement rules, so check yours; you can switch the planning off.
- Ratings are yours to give. Without them every player counts as a 3 and fit to the position decides.
- The weeks-ahead view only knows what people put in the form; the "usually about N end up available" figure is a rough guide from each player's season so far.
- A message is read as one answer: "In. Put Huw down too" counts the sender but not Huw, so set Huw by hand.
- It is built for club squads. With thousands of players and hundreds of senders it does not recognise, reading the replies takes a few seconds (one test is left open for this).

## What could come next

- Read team-app exports that list several events at once, so the weeks-ahead view needs no separate form.
- A minutes log from the referee's sheet, so fairness can count minutes played rather than selections.
