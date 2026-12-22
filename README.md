# Ghost deck

**Reviews a slide deck before it goes out: whether the story holds in the titles alone, whether every slide backs its title, whether the numbers agree, whether it answers the brief and whether it fits the time slot, then hands the fixes back as comments inside the deck.**

Consultants call it the ghost deck: the titles alone, read in order. A partner reads a deck that way first, and so does a judge with twelve team decks to get through. If the titles read as "Market overview. Competition. Key risks.", the deck has not made its case, however good the charts are.

Ghost deck reads your `.pptx` (or `.odp`, an outline or a spreadsheet of titles), reads it the way that partner would, and gives you a fix list you can act on tonight.

![The first screen: the sample deck laid out as 21 mounted slides on a lightbox in a dark room, each showing only its title. The five titles that make no point are ringed in red pencil, slides with another problem have a red cross, and a loupe at the side holds the count.](docs/01-first-screen.png)

## Who it is for

- **Case competition teams** (a consulting society's members, or any student team) checking a deck the night before it is submitted, and the society checking every team's deck against the brief.
- **Students presenting group work**, and anyone rehearsing a timed talk with several speakers.
- **Junior consultants and analysts** doing the "title read" on their own deck before a manager does.
- **Committees and small businesses** sending a board or sponsor update that will be read rather than presented.

The job it does is the review a good manager does by hand: read the titles alone, check each slide proves its title, check the numbers agree from slide to slide, check every question in the brief has an answer, time the talk, and write the comments on the slides.

## Use it on your own deck

Open `app/index.html` (it works offline; double-click it) and drop your file on the first step, or choose **Review your own deck**. Nothing is uploaded: the file is read inside the page.

**What it reads**

| You have | Load it as |
|---|---|
| PowerPoint | the `.pptx` |
| Google Slides | File, Download, Microsoft PowerPoint (`.pptx`) |
| Keynote | File, Export To, PowerPoint (`.pptx`) |
| Canva | Share, Download, PPTX (titles in plain text boxes are found from the biggest text near the top) |
| LibreOffice Impress | the `.odp`, or save as `.pptx` |
| A storyline you have not built yet | paste a Markdown outline (`#` section, `##` slide, bullets, `Notes:` lines), a numbered list, or one title per line |
| A ghost deck kept in a spreadsheet | a CSV with any of these columns, in any order: Slide, Section, Title, Body (points split by semicolons or line breaks), Notes, Source, Speaker. [`samples/ghost-deck-template.csv`](samples/ghost-deck-template.csv) is the template, and the app can download it too |

It copes with the mess real files have: titles typed into text boxes instead of title placeholders, SmartArt, grouped shapes, hidden slides, appendices, section markers, charts (it reads their numbers), tables, speaker notes, CSVs saved by Excel in Windows-1252 with a different column order, semicolons, quoted commas and blank rows. Anything it cannot read is listed with the reason, and the first step shows what it decided for every slide (where the title came from and what role the slide plays).

Paste the **case brief** or the client's questions on the Storyline step to check each question is answered.

**What you get back**

- **The deck with the review as comments** (`.pptx`): every open issue as a comment on its slide, from an author called "Ghost deck review", plus any titles you rewrote. Open it in PowerPoint or LibreOffice and work through the comments with the team.
- **A clean deck with your new titles** (`.pptx`): only the title text changes; every other part of the file is copied byte for byte.
- **The fix list** (`.csv`) for a shared sheet or tracker, with priority, the fix, status and your notes.
- **The storyline** (Markdown) and **a draft executive summary** built from the titles that make a point, ready to paste.
- **A run sheet** (`.csv`) with start times and speakers, **cue cards** to print, and the **times from your rehearsal runs** (`.csv`).
- **A printable review pack** (or PDF) and a **review file** (`.json`) to reopen later with your marks, notes, new titles and rehearsal runs.

## The six steps

1. **Deck.** Bring it in and check what was read: titles, roles (title slide, agenda, dividers, content, summary, recommendation, next steps, close, appendix), words, charts and notes per slide. Set whether it is presented live or sent round to read, the time slot, the speakers and where the appendix starts.
2. **Storyline.** The titles read as one paragraph, with the labels underlined in red. Rewrite a title in place: the editor offers the slide's own lines that already make a point and the figures on it, and tells you as you type whether the new title makes a point. Beside it: **against the brief** (each question answered in a title, buried in a body, or missing) and the structure checks.
3. **Slides.** Each slide in the viewer, with its chart redrawn from the deck's own data, and its problems listed underneath.
4. **Numbers.** Every figure grouped by what it measures, so the market quoted as £420m on one slide and £450m on another stands out; titles checked against their charts; acronyms, spellings and units.
5. **Rehearse.** Time per slide from the speaker notes (or an estimate), the talk against the slot, what to move to the appendix, a fair split between speakers, and a clock for timed runs: press Space, the right arrow or a clicker to move on, and each run is compared with the plan.
6. **Fix list.** Every issue with its fix, marked Open, Fixed or Fine as it is, with notes; then take the results away.

![The first step: the drop zone drawn as an empty slide mount, with the slide counts, how the deck will be used and the time slot beside it.](docs/02-bring-in-the-deck.png)

![The storyline step: "5 of 10" ringed in the heading, the deck read title by title as one paragraph on a dark screen with the labels underlined in red, then the list of titles by section and the brief's questions.](docs/03-storyline.png)

![Rewriting a title: the editor offers three lines from the slide and its two figures, and confirms the new title makes a point.](docs/04-rewrite-a-title.png)

![The slides step: slide 5 redrawn in a dark viewer with every bar of its chart labelled, and underneath it the problem: the title says 25% while the chart rises 40%.](docs/05-slides.png)

![The numbers step: the market figure quoted as £420m and £450m, both ringed as a clash, with titles checked against their evidence beside the list of figures.](docs/06-numbers.png)

![The rehearse step: 11 min 20 s for a 10 minute slot, the talk drawn as a strip of film with a frame per slide, a red line at the 10 minute mark, and slides 4 and 11 hatched as suggested for the appendix.](docs/07-rehearse.png)

![A timed rehearsal run in progress: slide 4 of 18 with its own clock against the plan, the whole talk against the slot, and Back, Pause, Next slide and Stop buttons.](docs/08-rehearsal-clock.png)

![The fix list after one title is rewritten: each issue with its fix and buttons to mark it fixed or fine as it is, and the take-away list led by the deck with the review as comments.](docs/09-fix-list.png)

![The first screen on a phone: what Ghost deck does, the button to review your own deck, and the sample deck as a tray of slides to swipe through.](docs/10-phone.png)

## A worked example

The sample is an invented case competition deck: team 4's answer to whether "Wrenbury Wheels", an invented e-bike hire firm, should launch a student subscription. [`samples/case-deck-v1.pptx`](samples/case-deck-v1.pptx) is the first draft and [`samples/case-brief.txt`](samples/case-brief.txt) is the brief. The app opens with both loaded.

On the first draft (21 slides, 18 presented, 3 in the appendix, one of them hidden), Ghost deck finds 32 issues: 5 to fix first, 11 to fix and 16 to consider.

- **5 of the 10 content titles are labels** ("Market overview", "Customer Segments and Their Spend", "Competition", "Key risks", "Likely challenges and our answers"), so the titles alone do not make the case.
- **The answer comes late**: the recommendation first appears on slide 14, after 7 content slides.
- **The market is £420m on slide 4 but £450m on slide 13.**
- **Slide 5's title says the market grew 25% a year, but its own chart rises 40% from 2023 to 2026**, about 12% a year.
- **The pie chart on slide 7 adds up to 93%**, and slide 16 still says "XX%".
- **Against the brief, 3 of the 6 questions are answered in a title.** The market size and the price are only in slide bodies (slides 4 and 14), and "What should the board decide now?" has no answer at all.
- **The talk runs 11 min 20 s for a 10 minute slot.** Moving slides 11 and 4 (both label titles) to the appendix brings it to about 8 min 55 s.
- Smaller things: titles mixing Title Case and sentence case, "e-bike" and "ebike", "utilisation" and "utilization", "m" and "mn", a dollar figure among pounds, "CAC" never spelt out, a payback of "14 months" in a title that no slide shows working for, and a slide of 113 words in small type with bullets three levels deep.

With the brief loaded, the deck with the review as comments carries 44 comments on 12 slides (issues that involve several slides are noted on each).

The team's second draft, [`samples/case-deck-v2.pptx`](samples/case-deck-v2.pptx), has an executive summary up front and all 9 content titles make a point. It is down to 5 issues and 7 min 40 s, but the brief check still catches one gap that is easy to miss: **no slide answers "What price should it charge per month?"** The £22 price appears only in the executive summary, and the one slide that mentions "price" is about theft cover. It also notes that one summary point, partnering with the students' union, is never proved by a later slide, and that slides 14 and 15 make the same point twice.

**The other samples** show the formats it reads: [`samples/canva-export.pptx`](samples/canva-export.pptx) has its titles in plain text boxes, as Canva exports them; [`samples/impress-deck.odp`](samples/impress-deck.odp) is a LibreOffice Impress deck; [`samples/messy-outline.md`](samples/messy-outline.md) is a storyline typed in a hurry; [`samples/messy-ghost-deck.csv`](samples/messy-ghost-deck.csv) is a ghost deck saved from Excel in Windows-1252 with its columns out of order; and [`samples/ghost-deck-template.csv`](samples/ghost-deck-template.csv) is the blank template. [`samples/make_samples.py`](samples/make_samples.py) writes them all, the same every time.

## Why it matters

It is a consulting toolkit for slide storylines and case competitions. The action-title discipline is what consulting interviews, case judges and managers test, and it is usually taught by someone reading your deck over your shoulder. Ghost deck is a tool for that job, not a simulation of it: it works on the deck a team actually wrote and hands back the fixes inside the deck itself.

It matters more now that decks are often drafted with AI assistants, which tend to produce tidy topic labels, confident figures that drift between slides and summaries that claim more than the slides show. Ghost deck does not use AI at all: every check is a plain rule it explains, so the team can see why something was flagged and disagree with it (mark it "Fine as it is").

## Open the app and run the companion

**The browser app.** On GitHub, open the branch, choose Code, Download ZIP, unzip it and double-click `app/index.html`. It needs no installation, no internet connection and no account, and works on a phone. Drop your deck on the first step.

**The Python companion** (Python 3.9 or later, standard library only) does the jobs that are easier from a folder or a script. Run it from the `companion` folder:

```bash
cd companion
python3 -m ghostdeck review ../samples/case-deck-v1.pptx --brief ../samples/case-brief.txt
python3 -m ghostdeck batch ../samples -o report.html --csv all-issues.csv --brief ../samples/case-brief.txt
python3 -m ghostdeck annotate ../samples/case-deck-v1.pptx -o reviewed.pptx --brief ../samples/case-brief.txt
python3 -m ghostdeck versions ../samples/case-deck-v1.pptx ../samples/case-deck-v2.pptx
python3 -m ghostdeck gate ../samples/case-deck-v2.pptx --max-high 0
python3 -m ghostdeck skeleton ../samples/messy-outline.md -o ghost.pptx
python3 -m ghostdeck retitle deck.pptx new-titles.csv -o deck-new-titles.pptx
python3 -m ghostdeck rehearsals ava-review.json ben-review.json --csv run-times.csv
python3 -m ghostdeck template -o ghost-deck-template.csv
```

- `review`: the same review as the app, as text, Markdown, CSV, JSON or HTML.
- `batch`: every deck in a folder (`.pptx`, `.odp`, `.md`, `.txt`, `.csv`) in one HTML report with a summary table, plus one combined CSV: a society can check every team's deck against the same brief before the judges see them.
- `annotate`: the review as comments in a copy of the deck; with `--review` it uses a review saved from the app, leaving out issues marked fixed or fine and writing in its new titles.
- `versions`: what changed between drafts: slides added, removed and retitled, issues fixed, new and still open.
- `gate`: exits with status 1 while the deck has fix-first issues, for a pre-submission check or a script.
- `skeleton`: turns an outline or ghost-deck CSV into a `.pptx` with the titles already in the title boxes, sections, bullets and notes, so a team can agree the storyline before anyone draws a chart.
- `retitle`: writes new titles into a copy of the deck from a CSV with a Slide column and a New title (or Title) column, for example a ghost-deck CSV the team rewrote in a spreadsheet.
- `rehearsals`: merges the timed runs kept in several review files (saved from the app with **Save the review**, one per presenter, say) into one table of planned, average and latest times per slide, with advice on what to trim.

`review`, `batch`, `versions`, `gate`, `annotate` and `rehearsals` take the same settings as the app: `--minutes`, `--mode live|read`, `--wpm`, `--speakers "Ava,Ben,Cara"`, `--appendix-from auto|none|N`, `--include-hidden` and `--brief FILE`. Run any command with `--help` for the rest.

**The tests.**

```bash
node --test tests/model.test.js                       # the browser app's model, in Node.js
python3 -m unittest discover -s tests -p "test_*.py"  # companion, parity, the app in Chromium, file formats, house rules
```

The browser tests need Playwright for Python with Chromium, and the format tests use python-pptx and LibreOffice when they are installed (see `requirements-dev.txt`); each skips cleanly when its tool is missing. `tests/test_parity.py` runs the browser app's model in Node.js (through `tests/parity_dump.js`) and the companion (through `companion/ghostdeck/dump.py`) on the same files, every sample with six settings combinations including two briefs and two dozen awkward inputs, and requires identical results, down to every message.

**Rebuilding the page.** `app/index.html` is assembled from `src/` (the model, the first screen's lightbox, the interface, the styles and the page) with the fonts and samples inlined: run `python3 tools/build_app.py` after changing anything in `src/` or `samples/` (it uses Node.js to write the first screen's sentence and slides from the sample's real result). `python3 samples/make_samples.py` regenerates the sample files, identically every time.

## Which language does what

| Part | Language | Lines (about) | What it does |
|---|---|---|---|
| Browser app (`src/`, built into `app/index.html`) | JavaScript, HTML, CSS | 5,440 | Everything a user needs: reading decks (its own unzip, inflate and XML reader, so no libraries), all the checks, the six steps, the rehearsal clock, writing comments and titles into a `.pptx`, every export |
| Companion (`companion/ghostdeck/`) | Python, standard library | 5,270 | The same reader and checks (proved identical by the parity tests), plus folder batches with an HTML report, version comparison, the pre-submission gate, building a deck from an outline, bulk retitling, annotating from a saved review and merging rehearsal runs |
| Samples and build (`samples/`, `tools/`) | Python | 570 | The seeded sample decks, outline, CSV and `.odp`, written with the companion's own `.pptx` writer; assembling the page |
| Tests (`tests/`) | JavaScript, Python | 2,150 | Model tests, parity, the companion's commands, the app driven in Chromium (uploads, downloads, an iframe, a phone screen, a 300-slide deck), decks from python-pptx and LibreOffice, house rules |

## How it works

**Reading.** A `.pptx` is a zip of XML files. The browser app unzips it with its own inflate code and reads `presentation.xml` for the slide order and section markers, each slide for its shapes (title and body placeholders, text boxes, groups, tables, SmartArt and charts, whose cached values hold the numbers), the layout name and the notes page. When a slide has no title placeholder, the title is the largest text in the top 30% of the slide. An `.odp` is read from its `content.xml` and chart objects in the same way. Outlines and CSVs become the same internal deck.

**Roles.** Each slide gets a role from its title and layout (agenda, divider, executive summary, recommendation, next steps, close, appendix, title slide or content). The appendix starts at the first slide titled Appendix, Backup or similar, or wherever you set it. Only content and recommendation slides are expected to make a point.

**A point or a label.** A title makes a point when it has at least four words and a verb, or at least six words and a figure. Finding the verb is a small grammar: auxiliaries (is, will, should), past tenses, "-ed" words not used as adjectives ("projected revenue" is a label, "revenue doubled" is a point), and a list of business verbs, some of which ("cost", "rise", "forecast") count only when the words around them show they are verbs. "Revenue forecast by city" stays a label.

**Figures.** Every number is read with its currency, scale ("m", "bn", "million") and unit, with ranges and rounding allowed for ("£4bn" agrees with "£4.2bn"). The word it measures is the nearest of about 100 business nouns within five words (market, revenue, users, price and so on), and figures for the same measure that disagree by more than rounding, and by less than half, on different slides are a clash, unless they sit beside different years. Days of the month ("31 January", "March 31,") are dates, not figures. Growth claims in titles are checked against every line and bar series on the slide (the ones the title names first): a title percentage agrees when it is the total change, the average change per year, the latest step when the title names that period ("grew 25% in 2026"), the level the title says it moved to or from ("rose to 81%", "from 12% to 18%"), or, for a chart of percentages, the change in points.

**The brief.** Each question in the brief (lines ending in a question mark, bullets, or lines starting with a task such as "Estimate" or "Recommend") is matched to the slide whose title and body share most of its words, each word weighted by how few slides it appears on. Half the question's words in a title is an answer; in a body only, it is buried. Questions about size, cost, price or payback also need a figure on that slide. When no slide answers a question, it names the slide that comes closest and the words it shares, so you can tell a near miss from a real gap.

**Timing.** A slide with speaker notes takes the notes at the speaking pace (140 words a minute unless you change it) plus five seconds; without notes it is estimated from its role, words, charts and tables. A ghost-deck CSV with a Speaker column keeps its own speakers. Otherwise, when you name the presenters, they get runs of whole slides that balance their time, handing over at section breaks where that costs less than 20 seconds of balance. Over the slot, label-titled slides are suggested for the appendix first.

**Writing back.** New titles are spliced into the title placeholder's XML (keeping the first run's formatting) and the zip is rebuilt with every other part copied byte for byte. Comments are written as PowerPoint comments (`ppt/comments/`), which PowerPoint and LibreOffice both show, with the relationships and content types the file needs.

**Every check.** Storyline: no title, label titles, questions as titles, long titles, vague or hedged titles, two slides making the same point, mixed title styles, the answer coming late, no ask at the end, agenda and sections disagreeing, summary points no slide backs, content after the closing slide, titles not in title boxes, and the three brief checks. Slides: placeholder text, title and chart disagreeing, title figures not on the slide, too many words, figures with no source, long and deeply nested bullets, text under 12 pt. Numbers and words: clashing figures, shares not adding to 100%, two currencies, mixed scale styles, acronyms never spelt out, words spelt two ways. Timing: over or well under the slot, one slide taking a large share, slides without notes.

## Limitations

- **It checks the writing, not the thinking.** It cannot tell whether the recommendation is right, whether a chart is the right chart, or whether a figure is true; it checks that the deck says things clearly and consistently and backs what it claims.
- The grammar is English only and deliberately simple. Some labels will pass and some points will be flagged (a title like "Demand peaks on Friday nights" reads as a label to it); every flag says why, and "Fine as it is" closes it.
- The brief is matched by shared words, so a slide that answers a question in quite different words ("€12m of capital" for "How much investment is needed?") is not found. The message says when no slide shares the question's words, so you can check by eye.
- It reads text, tables and chart values, not pictures: a chart pasted as an image, or text inside an image, is invisible to it.
- PDFs, old `.ppt` files and Keynote files cannot be read directly; export to `.pptx` first. Password-protected decks need the password removed.
- Figures are matched to measures by nearby words, so two different measures that share a word (a "market" figure for two different markets) can be flagged as a clash; the message shows both so you can decide. Percentages are only compared when the sentences around them share at least a third of their words, so a share of one thing and a share of another are not set against each other, but two percentages of the same thing described in quite different words can be missed.
- Timings are estimates until you rehearse with the clock. Font sizes inherited from the slide master are not checked, only sizes set on the text itself.
- Comments are written in PowerPoint's classic comment format, which desktop PowerPoint and LibreOffice show (PowerPoint may offer to convert them to its newer comments). Where they do not appear, for example after importing into Google Slides, use the fix list CSV instead.

## What could come next

- Read the chart and table numbers in pictures too, using text recognition that runs in the browser.
- A judge's view for case competitions: the brief, the judging criteria and every team's deck side by side, building on the companion's batch report.

## How it looks

A lightbox in a dark room, the way slides used to be checked before a talk. The room is petrol, the lightbox is the only light, and the colour comes from the tinted film in each mount, one tint per section. Problems are marked by hand in red wax pencil, on the slides and in each step's heading, and marking an issue as dealt with rubs its mark out. On a wide screen a loupe rests on the count and moves to the slide you point at or tab to. The slide viewer and the rehearsal clock are back in the dark; the timing is a strip of film. Movement is small, hides nothing, and is switched off when the device asks for reduced motion.

All sample content is invented. Font: Rubik, under the SIL Open Font License 1.1 (the licence text is in `src/fonts/`).
