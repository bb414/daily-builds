# Háček

**Drill the words you collected in Quizlet, Anki, Pleco, Google Translate or a spreadsheet, with marking that tells a missing háček or a wrong tone from a wrong word, and see the slips you keep making.**

![The first screen: a raised grey page on a background of embossed accents. A white panel asks for "dinner" in Czech, holds the typed answer vecere, and shows večeře in very large black letters with č and ř highlighted in yellow, marked "Nearly: accents" with the two missing háčky named. Below are a "Drill your own words" button, a sample drill and the numbered contents](docs/01-hero.png)

## Who it is for and the job it does

Háček is for anyone learning Czech, Slovak or Mandarin (other languages work too) who collects vocabulary as they go: a Quizlet set from class, an Anki deck, Pleco flashcards, phrases saved in Google Translate, a handout in Excel, a list typed into a phone. Every week the job is the same. Gather this week's words, tidy them, drill them a little every day, and find out what keeps going wrong.

Ordinary flashcard apps do the drilling, but they mark typed answers letter for letter, so writing *vecere* for *večeře* is simply "wrong", and nobody tells you that it is always the háček on ř you forget, or that you write third tones as second tones. Háček does the whole job in one offline page:

- **Words in.** Bring in your exports as they are. It works out the format, the encoding, which column is which and which language each word is in, and says what it decided and which rows it could not read.
- **Check.** Duplicates, words typed without their accents (*dekuji* for *děkuji*), the same word with two meanings, Czech and Slovak mixed up, pinyin that is not Mandarin, all with one-click fixes that keep your answers.
- **Drill.** Type each answer. Marking knows accents, the i and y spelling rule, pinyin tones (including the tone changes of 不, 一 and two third tones), small typos and synonyms, and schedules each word with FSRS-5, the open memory model that recent versions of Anki also offer. You can also hear words and practise dictation, and plan to know a list by a date.
- **Patterns.** Which accented letters slip, against how often each came up; which tones you confuse; the stubborn words; what is coming up.
- **Take away.** An Anki deck, a Quizlet set, a spreadsheet, a fold-over revision sheet, cut-out flashcards, a weak-letter practice sheet, calendar reminders, a summary for a tutor, and a deck file to reopen anywhere.

Everything happens on your device. Nothing you load is sent anywhere.

## Use it on your own words

Open `app/index.html` and press **Drill your own words**, or drop files anywhere on the page. Your first file starts a deck of your own (the sample is put away). Háček reads:

| What you have | How to get it out | What Háček does with it |
|---|---|---|
| Quizlet set | Export, tab between term and definition | Works out which side is the word, even when the set is English first |
| Anki deck | File, Export, Notes in Plain Text (.txt) | Reads its header lines, deck and tag columns, strips formatting and sound tags; pinyin on the back becomes the reading |
| Pleco flashcards | Export as text or XML | Tone numbers become tone marks; traditional characters kept as notes; categories become tags |
| Google Translate | Saved phrases as CSV | Learner's language worked out per row |
| Excel, LibreOffice, Google Sheets | .xlsx, .ods or CSV | Any column names (Czech, Slovak, Chinese or English headers), several sheets, Windows-1250 or UTF-16 text, repeated empty rows |
| A typed list | Paste or a .txt file | `slovo - meaning`, `=`, `:`, arrows, numbering, headings such as "Lekce 7" or "Slovensky" |
| A text you are reading | Paste it under **New words from a text** | Finds the words not yet in your deck, with the sentence each came from |

A template with the expected columns is one click away (**Download a template**): `word, pinyin, meaning, notes, tags, language`. Only the word and meaning are needed.

What you get back is listed under **Take away** above. The deck file (`.hacek.json`) holds your words, every answer and the schedule; open it again from the same button or with the Python companion. Your deck is also kept in this browser between visits when the browser allows it.

## A worked example on the sample

The sample is an invented learner who brought in six files over three weeks (a Quizlet set of Czech lessons, Pleco HSK 1 cards, Slovak phrases saved in Google Translate, a class handout saved from Czech Excel, a typed list and an Anki export) and drilled on 20 of the 24 days. Those files, plus three more format examples (a messy vocabulary tracker, a LibreOffice .ods list and Pleco XML), are in the [samples folder](samples/), made by a seeded script ([make_samples.py](samples/make_samples.py)) with their messes deliberately left in. The figures below are as on 11 December 2026, the sample's last day. When you open the app later, the sample's dates are moved forward so that its last day is today, so the dates you see will differ but the counts will not.

- **Words in:** 237 words (150 Czech, 56 Mandarin, 31 Slovak). The Excel handout was read as Windows-1250; its "Friday; pátek" row was turned round and *mäso* was filed as Slovak because of its ä. All 56 Pleco readings were converted from tone numbers to marks. Three rows could not be read, each listed with its line and reason (a word with no meaning, a line with no separator, an Anki note with an empty back).
- **Check:** two fixes worth making: *prosím* has two cards ("please" and "you're welcome") that drill better as one, and *dekuji* is *děkuji* typed without its accents. It also notes that *byt* (flat) and *být* (to be) differ only by an accent, which makes them good to drill side by side.
- **Patterns:** over 1,720 answers, **ř lost its háček in 10 of 37 answers that needed it (27%)**, the highest rate among letters written at least 15 times; ě slipped 15 times in 68 (6 missing háčky, 9 written as é). In Mandarin, third tones were written as second tones 37 times out of 175. The learner remembered 82% of words when reading (249 of 302 reviews) and 77% when writing (285 of 372). Nine words count as stubborn, led by *čaj* (11 misses in 15 answers).
- **Drill:** on 11 December, 70 reviews and 18 new words are waiting.
- **Ready by a date:** to know all 150 Czech words by 1 February 2027, the plan is 2 new words a day until 18 January, then 13 days of revision only. That is about 3 minutes a day on average, 9 at most, with about 95% recalled on the day (an estimate played forward 16 times from the learner's memory so far).
- **New words from a text:** in *"Babička nám v sobotu upekla buchty..."* 3 of the 20 words are already in the deck (*sobotu*, *večer*, *vlakem*, matched despite their endings); the rest are offered with their sentences, most frequent first.

## Why it matters

Benjamin's research asks why AI and digital tools so often stall at the pilot stage. Vocabulary apps are a small everyday version of that story. Most learners start one and drift back to a notebook, partly because the app ignores the lists they already have, and partly because its feedback ("wrong") is less useful than a teacher's ("you always forget the háček on ř"). Háček takes the opposite approach on both counts: it starts from the messy lists people really keep, and its marking explains itself. It also keeps the learner in charge. Slips are suggested grades you can overrule ("I was right"), the scheduler is a published, open model rather than a black box, and nothing leaves the device. The theme is **Language learning**, for Czech, Slovak and Mandarin, the three languages Benjamin uses besides English.

## Open the app and run the companion

**The app:** download this branch from GitHub (Code, then Download ZIP), unzip it and double-click `app/index.html`. It opens in any modern browser, works offline, and needs nothing installed. It also works inside a frame and on a phone.

**The Python companion** (Python 3.10 or later, standard library only):

```bash
cd companion
mkdir -p ~/hacek     # keep your own deck and outputs outside this folder
python -m hacek import ../samples -o ~/hacek/my.hacek.json                # a whole folder of exports, any mix
python -m hacek check ~/hacek/my.hacek.json --fix                         # duplicates, accent twins, mixed languages
python -m hacek drill ~/hacek/my.hacek.json                               # today's drill in the terminal, saved after each answer
python -m hacek export ~/hacek/my.hacek.json --to apkg -o ~/hacek/my.apkg # a real Anki package, schedule and history included
python -m hacek report ~/hacek/my.hacek.json -o ~/hacek/report.html       # this week against last week
python -m hacek plan ~/hacek/my.hacek.json --by 2027-03-20 -o ~/hacek/plan.ics  # new words a day to be ready by a date
python -m hacek weekly ~/hacek/my.hacek.json --inbox ~/Downloads/vocab    # the weekly routine in one command
python -m hacek --help                                                    # and merge, coverage, kindle, summary, template
```

Importing a folder skips any `.hacek.json` deck files inside it, so the sample deck in `samples/` is not mixed into yours.

**Tests:** `python -m unittest discover -s tests` from the top folder (about 110 tests). The agreement tests need Node.js; the browser tests need Playwright for Python and its Chromium; the Anki and calendar tests need `pip install anki icalendar`. Each group skips with a clear reason when its tool is missing.

## Screenshots

![Words in: 237 words from 6 files, with each file's format, encoding and language, what was decided while reading it (lines turned round, a Slovak word filed as Slovak, grammar notes moved out) and the rows it could not read](docs/02-words-in.png)

![Check: two fixes worth making (combine the two meanings of prosím, merge dekuji into děkuji) beside the deck in Czech alphabetical order with search, language, tag and order filters](docs/03-check.png)

![Drill: writing "dinner" as vecere is marked "Nearly: accents", with večeře set as large as the panel allows, č and ř highlighted, and four big grade buttons showing when the word would come back](docs/04-drill-accent-slip.png)

![Patterns: ř is the slipperiest letter, its háček missing in 10 of 37 answers, with bars for every accented letter and a table of the tones the learner needed against the tones they wrote](docs/05-patterns.png)

![Ready by a date: to know all Czech words by 16 February 2027, 2 new words a day until 29 January and then revision only, about 3 minutes a day, with a chart of minutes per day against a 20-minute budget](docs/06-ready-by-a-date.png)

![New words from a text: a pasted Czech paragraph, the share of its words already in the deck, and each new word with its sentence, a box for its dictionary form and a box for its meaning](docs/07-new-words-from-a-text.png)

![Take away: Anki deck, Quizlet set, spreadsheet, fold-over sheet, cut-out flashcards and weak-letter sheet, with the next step shown after downloading the Anki file](docs/08-take-away.png)

![The first screen on a phone: the same marked word filling the width, with big buttons under it](docs/09-phone-hero.png)

![A Mandarin writing drill on a phone, under the contents bar: "where" written as nar2 is marked "Nearly: tones", with nǎr highlighted and the note that it was written with tone 2](docs/10-phone-tone-slip.png)

**How it looks.** Háček is laid out like a careful hand-coded web page from about 1998: a raised grey page on a tiled background of embossed accents, a numbered contents bar of blue underlined links that turn purple once you have visited them, grooved rules, bordered tables and bevelled buttons and fields close to the browser's own. The drill comes first. The word you are working on sits in a sunken white panel in letters as large as will fit, so you can see exactly where each háček and tone mark goes, and after you answer the marks you missed are highlighted in yellow. It works from the keyboard: Enter checks the answer and takes the suggested grade, 1 to 4 choose another, H says the word if the device has a voice, and the up arrow steps the letter you just typed through its accents (e, é, ě) or the last pinyin syllable through its tones. On a phone the same steps are big buttons. Nothing moves, fades or slides. No fonts are bundled: text is set in Verdana where the device has it, or a close system sans (DejaVu Sans, Tahoma, Segoe UI, Arial, Helvetica), all of which carry every Czech and Slovak letter and the pinyin tone marks; Chinese uses the device's own Chinese font.

## Which language does what

| Part | Language | Lines | What it does |
|---|---|---|---|
| `app/index.html` (built from `app/src/`) | HTML, CSS, JavaScript | about 4,000 | The whole tool in one offline file: the model (2,150), the interface (1,290), styles (460) and the page (80) |
| `companion/hacek/` | Python | about 4,500 | The same model, line for line (3,500), plus Anki packages, folders, merging, the terminal drill, reports, plans, Kindle lookups and the weekly routine (1,000) |
| `tests/` | Python, JavaScript | about 2,100 | Unit tests, JavaScript against Python agreement tests, the reference FSRS values, browser tests, Anki and calendar checks |
| `samples/`, `tools/` | Python | about 750 | The seeded sample maker, the app builder, the screenshots and the scripts that recorded the test fixtures |

The browser app does everything a learner needs. The companion adds what a page cannot do well:

- reading and writing real Anki packages (`.apkg`), with each card's FSRS memory state and your answer history, so Anki carries on where Háček left off;
- whole folders of exports in one go, and a `weekly` command that only reads files that are new or changed since last time;
- merging decks from two devices, rebuilding the schedule from every answer in date order;
- Kindle Vocabulary Builder lookups (`vocab.db`) turned into a list to give meanings to;
- a drill in the terminal, a printable weekly report, and plans and summaries for scripts.

## How it works

- **Reading files.** Bytes are decoded by their byte order mark, then as UTF-8, then as Windows-1250 or Windows-1252, whichever gives more Czech and Slovak letters; text already garbled by the wrong encoding (`dÄ›kuji`) is repaired. The format is recognised from its content (Anki header lines, Pleco's tab layout or XML, language names in Google Translate's columns, a delimiter that is consistent from line to line). Columns are matched by their headers in English, Czech, Slovak or Chinese, or else by what they contain: Chinese characters, pinyin, Czech and Slovak letters, English words.
- **Languages.** ě, ř and ů only occur in Czech; ä, ô, ľ, ĺ and ŕ only in Slovak. Words with no telling letters go with the rest of their file.
- **Marking.** The typed answer and the expected one are lined up letter by letter, each letter split into its base and its marks, so a slip is named precisely: a háček left off, ů written as ú, i for y. Pinyin is split into syllables (with or without spaces, tone numbers or marks, *v* for *ü*) against the full list of Mandarin syllables, and tones are compared syllable by syllable, allowing the spoken tone changes of 不, 一 and two third tones. Another word of yours with the same meaning, or the Slovak word on a Czech card, earns a second try rather than a cross.
- **Scheduling.** FSRS-5 with its published default parameters and 90% desired retention, worked in whole days. The tests replay 20 review histories recorded from the reference implementation (py-fsrs 3.1.0) and match its stability, difficulty and intervals.
- **One model, two languages.** The browser's model (between `MODEL START` and `MODEL END` in `app/index.html`) and `companion/hacek/model.py` are written side by side; the agreement tests run both on the same files, answers and plans, including a seeded random number generator, and require identical results.

## Limitations

- Matching words in a text allows for endings by comparing the first letters, so it is a guide: *vlakem* is found as *vlak*, but *řece* is not found as *řeka*, and short words can match by accident.
- Mandarin text is split using the words already in your deck, so a new word next to an unknown one may be grouped with it; check the suggested word before adding it.
- Tone marking compares written pinyin; it cannot hear you speak.
- Two third tones in a row are accepted either way only when the card is written with its dictionary tones (*nǐ hǎo*): typing *ni2 hao3* is fine. A card written with the spoken tones (*ní hǎo*) expects them as written, because the reverse change cannot be told apart from a real second tone.
- Listening uses the voices installed on your device. Many computers and phones have Czech, Slovak and Chinese voices, but not all; Háček says when one is missing.
- Plans assume about 8 seconds an answer and your memory so far; they are estimates, not promises.
- The browser reads very large files (tens of thousands of words) in one go, so the page pauses for a second or two while it does.
- The companion reads Anki packages exported with "Support older Anki versions"; it explains how when given a newer one.

## What could come next

- Example sentences: pull a sentence for each word from your own texts and drill the word in context (cloze).
- A shared class deck: a teacher's list goes out, each student's slip patterns come back, anonymised, so the class sees which letters and tones to practise together.
