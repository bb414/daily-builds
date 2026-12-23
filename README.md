# In their words

**Codes interview transcripts into themes you can defend, checks a second coder or an AI assistant quote by quote, and hands back a findings draft.**

In their words is for anyone with a pile of interview transcripts and a deadline: a final-year student writing an interview-based dissertation, a research assistant on a project with senior managers, a consulting society team turning stakeholder interviews into recommendations, a founder reading customer interviews. The job is always the same. Get the transcripts out of Teams, Zoom, Otter or Word into one place, hide the names, code what people said against a codebook, see which themes hold across people, check the coding with someone else, and write it up with the right quotes. It is usually done with highlighters on printouts, in a Word document full of comments, or in licensed software with a steep learning curve.

In their words does that job in one page that works offline. It reads the files your recording tool gave you, finds the names and organisations to hide, lets you code sentence by sentence, lays out a framework matrix and a thematic map, lines up answers question by question against your interview guide, checks a second coder's quotes against the transcripts before working out Cohen's kappa, and writes a findings draft for Word with the method paragraph already filled in.

There are two versions, built on the same model and tested to give exactly the same results:

- **The browser app** (`app/index.html`): one file, no installs. Double-click it. Your files are read on the page and never uploaded.
- **The Python companion** (`companion/`): the same model from the command line, for a whole folder of transcripts at once, agreement across three or more coders, an HTML report for a supervisor, export to the REFI-QDA format that NVivo, ATLAS.ti and MAXQDA import, and keyword lists run across a whole study. Standard library only.

![The first screen: the title set very large, a sentence from the sample study with a yellow highlighter across it and its code beneath, and under that all eight interviews as strips, sentence by sentence, in the colour of each theme, with how many people raised it; the button to code your own interviews and the seven numbered steps](docs/01-first-screen.jpg)

## What you put in

Drop any mix of these on the Transcripts step (or a .zip of them). Each file is sorted by what is in it, and anything that could not be read is listed with the reason: an empty file, a picture or a PDF renamed to .txt or .docx is turned away rather than added as an empty interview. Interviews are numbered P01, P02 and so on in file-name order, in the app and the companion alike.

| What | Where it usually comes from | What is read |
|------|-----------------------------|--------------|
| Transcripts | Microsoft Teams and Zoom captions (.vtt), Teams "Download as Word" (.docx), Otter text exports (.txt), SubRip (.srt), Google Meet text, Markdown notes (.md), typed transcripts, a table of turns (.csv) | Speakers, times and words. Labels written several ways ("Aisha", "AISHA KARIM", "Int") are joined up, header, footer and separator lines are skipped, captions split mid-sentence are stitched back together, the interviewer is found from the questions they ask. UTF-8, UTF-16 and old Windows text all read. |
| Codebook | A spreadsheet, a Word table pasted as text, an indented list | Theme, code, definition, include and exclude rules, keywords and colour. Common column names are recognised ("Area" or "Category" for the theme, "Tag" or "Label" for the code, "What we mean", "Use it when", "Do not use when", "Trigger words" and so on), and any column that is not used is named so you can rename it. Templates for stakeholder interviews, customer discovery and dissertations are built in. |
| Participant details | Your recruitment spreadsheet | Role, sector, outcome or anything else, matched by name, file name or P number. Used to compare groups and label quotes. |
| Interview guide | Your topic guide (.txt, .md, .csv) | One question per line; prompts and headings are ignored. Each question is matched to the interviewer turn that asks it, even when the wording changed on the day. |
| Your coding or a second coder's | A colleague's export, a spreadsheet, a table from a chat assistant, or a colleague's saved project | Quote, code and participant per row. Every quote is looked up in the transcripts: word for word, nearly, paraphrased or not there at all. |

Templates for every kind of file are in `templates/`, and most are on the Transcripts step too.

## What you get back

- A **findings draft** in Word (.docx) and Markdown: each theme with how many people raised it, its codes with definitions, the best quotes (or the ones you starred) labelled with the participant number and a detail such as sector, and a method paragraph covering anonymisation, the codebook, code saturation and inter-coder agreement.
- A **codebook appendix** (.docx and .csv), a **framework matrix** (.csv) with your one-line summaries, **coded excerpts** (.csv), a **question-by-question** grid (.csv), a **thematic map** (.svg and .png), the **quote check** and **agreement** tables (.csv), **anonymised transcripts** (.zip) with the names you ticked replaced, and a **printable report**.
- A **coding pack** (.zip) for a second coder: the transcripts with names already replaced, the codebook, a starter project they open in the app, a spreadsheet template and instructions.
- A **project file** (.itw.json) to save your work and open it again later or on another computer. The browser also keeps a copy as you go, where it is allowed to.

## The seven steps

1. **Transcripts.** Bring the files in, check each was read the way you meant (who is the interviewer, which lines were skipped), and hide names, organisations, e-mail addresses, phone numbers and postcodes. Each interview also gets a quick check of how it was run: how much the interviewer talked, leading questions, double questions and passages marked inaudible.

![Eight interviews read from eight different file layouts, each with a bar showing how much of the talking the interviewer did, and the names still to check](docs/02-transcripts.jpg)

2. **Code.** Read each interview, select a sentence or several, and pick a code from the bar that opens beside the words: press a number, or type the first letters of a code's name and Enter. The strips along the top show how much of each interview is coded, and in which themes. Keyword suggestions appear as dotted underlines you can take or leave. A search box runs across every transcript, shows each hit in context, and codes the ones you tick in one go.

![Coding P01: coded sentences tinted and underlined in each theme's colour, code labels in the margin with star, memo and remove buttons, two sentences selected with the bar of codes open beside them, and the whole codebook on the right](docs/03-code.jpg)

3. **Codebook.** Themes in columns under a rule in their own colour, each code with its definition, when to use it, keywords and how many people it covers. Merge, move, recolour or delete codes; start from a template.

4. **Themes.** How many people raised each theme, a thematic map, a framework matrix of participants by themes with a summary per cell, how groups differ (for example pilots that scaled against those that stalled), codes that come up together, and whether new interviews were still turning up new codes (code saturation, after Guest, Namey and Chen, 2020).

![The thematic map: six themes in the middle, each joined to its codes, with circles sized by how many people raised each code](docs/04-thematic-map.jpg)

![The framework matrix of eight participants by six themes, shaded grey by how many excerpts each gave, with P01's cell open to its quotes and a box for the one-line summary](docs/05-framework-matrix.jpg)

5. **Questions.** Which guide questions each interview actually asked, and every participant's answer to a question side by side with the codes in it. Fix a match by picking the right interviewer turn.

![Guide coverage: nine questions down the side, eight interviews across, a filled square where each question was asked](docs/06-questions.jpg)

6. **Second coder.** Bring in a colleague's coding, their saved project, or an AI assistant's table. Every quote is checked against the transcripts first, their code names are matched to yours, and agreement is worked out sentence by sentence as Cohen's kappa, code by code and pooled, with the figure before discussion kept for your method. Then settle each disagreement: add their code, keep yours, or remove yours.

![The second coder: kappa 0.54, moderate, with 34 quotes found word for word, 2 nearly, 4 paraphrased and 3 not in any transcript, each shown beside the passage it was closest to](docs/07-second-coder.jpg)

7. **Write up.** The findings draft as it will appear, the method paragraph to copy, quote choices per theme, and the downloads for the write-up. The tables that belong to one step (the codebook .csv, the map .png, the quote check and agreement .csv files) are downloaded from that step.

![The write-up: the method paragraph and the first theme with its codes and quotes, and the list of downloads](docs/08-write-up.jpg)

On a phone the codes open as a sheet from the bottom of the screen when you tap a sentence, and the later sections of each step, each theme in the codebook and each theme in the draft start folded.

![Coding on a phone: a sentence selected and the sheet of codes open below it](docs/09-phone-coding.jpg)

## How it looks

The page is set in the International Typographic Style, like a Swiss annual report of the 1960s turned into a working tool. A fourteen-column grid is drawn faintly behind everything, two columns for each of the seven steps, and the cover, the interview list and the theme counts sit on it. Text is flush left and ragged right, in black on white with one signal red for the main button, flags and anything that needs checking. Each step opens with what it found, set large ("2 of 9 guide questions were asked in every interview"), and its sections are divided by hairline rules. Figures are set as typographic tables and bar rules: the framework matrix is shaded in greys, agreement and prevalence are black bars on a hairline. The only other colours are each theme's own, kept to the data: the highlighter on a coded sentence, the strip that stands for each interview, the square beside a theme's name and the rule above its column. The type is Inter Tight, a neo-grotesk, set tightly. On screen the thematic map is drawn in the same black and white; the .svg and .png files you download keep the colours they have always had, so they match the companion's.

Motion is small and has a job: the highlighter runs across the cover's quote once, and across each sentence as you code it; a red rule under the steps shows how far down the page you are, and steps and sections settle into place as they appear. All of it is off when your system asks for reduced motion.

## Worked example: the sample study

The app opens with an invented study already coded: eight 3-minute interviews with managers about why AI pilots stall (2,757 words in all), each exported from a different tool, plus a 15-code codebook in 6 themes, participant details, a 9-question interview guide, the researcher's coding (49 excerpts) and a second coder's table standing in for a chat assistant asked to code the same transcripts.

- **Reading.** All eight files are read, including the typed-up one with a byte order mark, Windows line endings, three spellings of the participant's name and a "[crosstalk]" note. 37 names and details are found to hide, among them 8 organisations, a colleague called Graham, an e-mail address and a phone number; the app lists them as 20 rows, with the spellings of each person's name grouped together.
- **How the interviews were run.** In P03 the interviewer did 41% of the talking, with two turns over 60 words; P06 has two leading questions ("Wouldn't you say the real problem was the budget?") and a double question.
- **Themes.** "Value nobody could show" was raised by 7 of 8 participants, ahead of "Nobody owns it after the pilot", "People and trust" and "Data and systems" (6 each). The one person who never raised it, P07, is the one whose team recorded a baseline before the pilot. Comparing groups, both pilots that scaled had a business owner from day one and started small with one measure; none of the four that stalled did, and three of those four hit the funding cycle.
- **Saturation.** The first four interviews produced all 15 codes and later runs added none, so by Guest, Namey and Chen's rule (base 4, runs of 2, 5% threshold) saturation was reached by interview 4.
- **Guide.** Only 2 of the 9 guide questions were asked in every interview. P06 skipped six of them, which matches the leading questions found in the same interview.
- **Second coder.** Of the assistant's 43 quotes, 34 are word for word, 2 nearly, 4 paraphrased and **3 are not in any transcript at all**: one has P01 saying the innovation team "saw it as their baby", which nobody said. Six of its code names only loosely match the codebook and are flagged to check. Agreement before discussion is a pooled kappa of 0.54 (moderate), from 0.80 on the two risk codes down to below zero on "Sponsor moved on", which is where the codebook definition needs work. 39 disagreements are listed to settle.
- **Search.** "budget funding" finds 6 sentences in 3 of 8 interviews; five are already coded as the funding code and the sixth can be coded from the results list.

The method paragraph the app writes for this study begins: "8 interview transcripts were analysed (median length 3 minutes, 327 words). Transcripts were anonymised, with names, organisations and contact details replaced, and coded sentence by sentence against a codebook of 15 codes grouped into 6 themes."

## Why it matters

Interviews are how most people find out why something did or did not work, and the analysis is where they go wrong: codes drift, quotes get tidied, the second opinion is skipped or invented. Three of the themes this project series follows meet here.

- **Human-AI interaction and over-reliance on AI.** People now ask chat assistants to code their transcripts. The second-coder step treats the assistant as a coder to be checked, not trusted: quotes it invented or paraphrased are caught before they reach a dissertation in quotation marks, and its agreement with a human coder is measured rather than assumed.
- **AI adoption beyond the pilot.** The sample study mirrors real interview research on why AI pilots stall (unclear value, no owner after the pilot, data, trust, sign-off), so the tool doubles as a template for that kind of study.
- **Consulting toolkits.** Stakeholder and customer interviews are the raw material of most consulting projects; the framework matrix, thematic map and question-by-question grid are the working tools of interview synthesis.

## How to open it

**The app.** Download the branch (on GitHub: Code, then Download ZIP), unzip it and double-click `app/index.html`. It opens in any modern browser with the sample loaded. Choose **Code your own interviews** to start a study of your own, drop your files in, and save the project from the top bar when you stop. The browser also keeps your study between visits; if you start another, the previous one is kept too and the first screen offers to switch back. Nothing is sent anywhere, so it works offline and with confidential transcripts.

**The Python companion** (Python 3.9 or later, no packages to install). From the branch folder:

```bash
cd companion
python -m in_their_words --help

# Build a study from a whole folder of files and open the result in the app
python -m in_their_words build ../sample --recursive --name "Why AI pilots stall" -o out/study.itw.json --second assistant-coding.csv

python -m in_their_words report out/study.itw.json -o out/report.html      # one page for a supervisor
python -m in_their_words export out/study.itw.json --to out/export/         # every download the app offers (see below)
python -m in_their_words qdpx out/study.itw.json -o out/study.qdpx          # for NVivo, ATLAS.ti or MAXQDA
python -m in_their_words agree ../sample/my-coding.csv ../sample/assistant-coding.csv --project out/study.itw.json
python -m in_their_words search out/study.itw.json "budget funding" -o out/hits.csv
python -m in_their_words guide out/study.itw.json -o out/by-question.csv --html out/by-question.html
python -m in_their_words anonymise out/study.itw.json -o out/anonymised/
python -m in_their_words pack out/study.itw.json -o out/coding-pack.zip
python -m in_their_words map out/study.itw.json -o out/map.svg
python -m in_their_words suggest out/study.itw.json -o out/suggestions.csv

# When your second coder sends their project or table back
python -m in_their_words second out/study.itw.json THEIR-FILE.itw.json --save out/study.itw.json
```

Everything goes into `out/`, which Git ignores. `export` writes the findings (.docx and .md), the codebook appendix (.docx and .csv), the thematic map (.svg), the framework matrix, coded excerpts and question-by-question tables (.csv), the transcripts (.zip), the HTML report and the project, plus the quote check and agreement tables when there is a second coder. The map as a .png comes only from the app. `anonymise` writes the pseudonym key beside the folder (`out/anonymised-pseudonym-key.csv`), not inside it, so the transcripts can be sent on without it. `--hide TEXT` (or `--hide TEXT=REPLACEMENT`, as often as you like) hides a name the automatic search missed, in `anonymise`, `export`, `pack`, `report`, `qdpx`, `guide` and `search`.

**The tests.**

```bash
node --test tests/                                             # the model, in Node.js (222 tests)
python3 -m unittest discover -s companion/tests -t companion    # the companion (268 tests)
python3 -m unittest tests.test_parity                           # the app and the companion agree (8 tests)
python3 -m unittest tests.test_ui                               # the page in headless Chromium (10 tests, needs Playwright)
```

To change the sample, edit `tools/make_sample.py` (seeded, so it always writes the same files), run it, then `python3 tools/embed_sample.py` to put the new sample into the app.

## Which language does what

| Part | Language | Lines (roughly) | What it does |
|------|----------|-----------------|--------------|
| `app/index.html` | JavaScript, HTML, CSS | 4,900 (2,650 model, 1,500 interface, 700 styles and markup) | The whole tool: reading, anonymising, coding, analysis, agreement, the guide, search, the map and every export, with the sample and an open-licence font embedded. |
| `companion/in_their_words/` | Python (standard library) | 6,500 | The same model ported line for line, plus folders, multi-coder agreement with Krippendorff's alpha, REFI-QDA export, HTML reports, keyword lists and command-line work. |
| `tests/` and `companion/tests/` | JavaScript and Python | 6,000 | Model tests in Node.js, companion tests, a parity test that compares both versions' output on six folders of messy files, and browser tests. |
| `tools/` | Python | 870 | The seeded sample generator and the script that embeds the sample in the app. |

## How it works

- **The unit is the sentence.** Every transcript becomes turns (speaker, start time, text) and each turn becomes sentences, with care over abbreviations, initials and decimals. Codes attach to runs of sentences. That makes coding quick to do by click or keyboard, makes agreement measurable, and lets a coding pack line up with the original exactly.
- **Reading files.** Each format has its own reader (captions, speaker-and-time headings, labelled lines, tables). A label has to recur, or be a known role word, before it counts as a speaker, so "One thing: the data was bad" stays speech. Labels that are shorter, longer or capitalised forms of each other are joined. Word files are unzipped by a small built-in inflater, so nothing is fetched.
- **Anonymising.** Names come from the speaker labels (and their parts), organisations from phrases such as "at Kestrelmoor Mutual", colleagues from cues such as "our partner, Graham", plus e-mail addresses, phone numbers, links and postcodes. Names are matched as written or in capitals, so "Will" the person is hidden but "I will check" is not. A surname that is also an everyday word (Price, Hill, Young) is found but left unticked, so "Price, mostly" keeps its meaning unless you tick it. Replacements are applied whenever text is shown or exported; the original stays in the project.
- **Finding quotes.** A quote is matched word for word first (allowing "..." gaps, and treating "[redacted]" or a P number copied from a coding pack as a gap), then against windows of whole sentences by the longest common run of words. 100% is word for word, 85% or more nearly, 55% or more paraphrased; anything less is not in the transcript.
- **Agreement.** For each code, every participant sentence in the transcripts both coders covered is a unit: both coded it, only you, only them, or neither. Cohen's kappa comes from those counts, and the pooled figure from all codes together, labelled on the Landis and Koch (1977) scale. The figure before discussion is kept, because it is the honest one to report.
- **Saturation.** In the order of interview dates, the base is the codes found in the first four interviews; each following run of two interviews is checked for new codes as a share of the base (Guest, Namey and Chen, 2020).
- **The guide.** Each question is scored against every interviewer turn by the share of its words the turn covers, best matches first and one turn per question; the answer runs to the next turn that asks a guide question, so follow-up prompts stay with their question.
- **The thematic map** is laid out by fixed rules (codes round the left and right of an ellipse grouped by theme, themes inside at the middle of their codes), so the same coding always draws the same picture in the app and the companion.

## Limitations

- It counts and arranges; it does not interpret. Prevalence ("7 of 8 people") is a guide to what to read closely, not a finding on its own, and with small groups the comparisons are prompts, not evidence.
- Anonymising is a strong first pass, not a guarantee. Names that never appear as a speaker or after a cue word (a town, a product, a nickname) need adding by hand, and indirect identifiers (a unique job title) need judgement.
- Sentence splitting is tuned for English. Transcripts without punctuation are split into long chunks.
- Keyword suggestions are only as good as the keywords; they are not a model of meaning.
- Kappa at sentence level is one reasonable choice among several; some methods texts prefer agreement on whole excerpts. The excerpt-level matches are shown too.
- One transcript is one case. A focus group is coded as a single case, though its speakers are told apart.
- The sample study, its people and organisations are invented, and its interviews are short.

## What could come next

- Audio timestamps that open the recording at the right second, for checking an inaudible passage.
- Codebook versions with a dated log of merges and renames, as an audit trail for the method chapter.
- Reading REFI-QDA projects back in, so a study can move from NVivo or ATLAS.ti into the app as well as out.

## Files

- `app/index.html`: the app (everything in one file).
- `companion/`: the Python companion and its tests and fixtures.
- `sample/`: the sample study (eight transcripts in `sample/transcripts/`, `codebook.csv`, `participants.csv`, `interview-guide.txt`, `my-coding.csv`, `assistant-coding.csv`).
- `templates/`: blank templates for a transcript, a codebook, participant details, an interview guide and a coding table.
- `tests/`: model tests in Node.js, the parity test and the browser tests.
- `tools/`: `make_sample.py` and `embed_sample.py`.
- `docs/`: the screenshots above.

The sample data is synthetic: every person, organisation, e-mail address and phone number in it is invented (07700 900xxx numbers are reserved for drama). The font, Inter Tight (Copyright 2022 The Inter Project Authors), is used under the SIL Open Font License 1.1 and embedded in the page.
