# On cue

**Puts subtitles back in time with your film, mends garbled letters and lines too fast to read, and saves them in the format your player or platform wants.**

On cue is for anyone with a subtitle file that is not quite right:

- **Watching a film or series with downloaded subtitles** (including Czech, Slovak or other language subtitles for practice). The lines arrive two seconds late, drift further out as the film goes on, or show "MÃ¡me" instead of "Máme".
- **Making videos for a society, a club or a course.** You have the words but need timed captions for YouTube, LinkedIn or Vimeo, or need to clean up the automatic captions a site gave you.
- **Turning a meeting recording's captions** (Teams and Zoom save WebVTT) into a tidy file or a transcript.
- **Learning a language with films.** You want both languages on screen at once, or side by side on paper.

The job is the same each time: get the subtitles in time with the picture, readable, and in a file your player accepts. Everything happens in your browser, on your own device: your subtitles and your films are never uploaded anywhere.

## Use it on your own files

Open `app/index.html` (double-click it; it works offline) and drop your files anywhere on the page, or use **Open subtitles and a film**. Several at once is fine, and so is a zip.

| What you bring | Read as |
|---|---|
| Subtitles | SubRip `.srt` (including messy ones: missing numbers, full stops in the times, blank lines inside, ASS tags, a time line cut off part way), WebVTT `.vtt` (Teams and Zoom captions with speaker names, YouTube automatic captions with word timings), Advanced SubStation `.ass` and `.ssa` (styles kept), YouTube `.sbv`, MicroDVD `.sub` (frame counts), SubViewer 2 `.sub`, Timed Text `.ttml`, `.dfxp` and `.xml` (clock times, frames or ticks), SAMI `.smi`, lyrics `.lrc`, EBU `.stl` (the broadcast format), a table of times as `.csv` or `.tsv` (see [`samples/template.csv`](samples/template.csv)), a timed transcript copied from a video page, a `.zip` from a subtitle site, or an On cue project file |
| Letters | UTF-8, UTF-16 (as Teams writes), and the old Windows and ISO code pages for Central European, Western, Cyrillic, Greek, Turkish and Baltic languages, worked out from the bytes with the reason shown, and the language guessed. Text garbled by an earlier wrong conversion ("Å™" for "ř", "â€™" for an apostrophe) is turned back |
| A film or its sound | Anything your browser plays: MP4, MOV, MKV, WebM, MP3, M4A, WAV, Ogg. MP4, MOV, MKV and WebM films of any size are read a slice at a time, so a two-hour film works |
| A script | The words of your video as a `.txt` file or pasted in, one speaker's turn a line, `Name: words` for the speaker (accented names such as `Zoë:` or `Jiří:` included) |

Files it cannot use are named with the reason: a web page saved as `.srt`, DVD or Blu-ray subtitles stored as pictures, a RAR archive, an empty file, or a film whose sound is Dolby Digital or DTS (browsers do not decode those; the Python version does, with ffmpeg).

What you take away:

- **The subtitles in time**, in the format you pick (SRT, WebVTT, ASS, YouTube SBV, Timed Text, MicroDVD, SubViewer, SAMI, LRC, a plain transcript or a spreadsheet CSV). It is named after the film, so VLC, Plex, Jellyfin and most televisions load it on their own. You choose the letters (UTF-8, or an old code page for an old television, with a warning for any letter it cannot hold) and the line ends. Every open file can go into one zip.
- **Captions made from your script**, timed to where people talk.
- **Two languages in one file** (stacked, or one at the top), a printable two-column study sheet, or a CSV of the pairs.
- **A project file** to carry on later.

## A worked example

The page opens on *Low Tide*, a three-minute film invented for this tool, with three invented subtitle files and a sound track whose actors speak in made-up syllables. Everything below comes from running the tool on them (`samples/`, made by `node tools/make_samples.js`).

- **The English file was 2.47 s late.** The tool found that from the sound alone. Afterwards, words are on screen while someone talks (and off in the pauses) 75% of the time, up from 47%. Every line is then within 0.1 s of when it is said.
- **The Czech file is in Windows-1250** (read as "very likely", from its letters: "Pořád je uvázaný"). It was made for the 25 frames-a-second television copy, so it runs fast: the first line was 1.09 s late and the last 6.25 s early. The tool tried each common frame-rate mix-up, found this one, and put every line within 0.15 s.
- **The director's cut file** is right for 21 lines, then 9.6 s late after a scene this copy has shorter. No single shift fits (the best one would reach 66% agreement), so the tool lines it up in two parts on its own: "Lines 1 to 21: 1.1 s late; Lines 22 to 46: 10.8 s late". Agreement with the sound rises from 50% as it came to 75%, and one shift for every line stays a click away.
- **Checked against a streaming service's style** (42 characters a line, 20 a second), 12 English lines need a look between them: two too fast to read, one that flashes by, five with a line too long, one with three lines, an overlap, a flicker, two scanning slips ("l'm", "wiII") and an advert. One click makes 13 changes: the advert out, both slips fixed, six lines re-broken, the overlap and the flicker ended, and two fast lines given more time.
- **From the script alone** (`samples/Low.Tide.2026.script.txt`), the 43 spoken lines become 49 captions. 36 lines start within half a second of when they are said; the median gap is 0.19 s and the worst 1.6 s. The music sting before the kettle scene is not mistaken for talking.
- **English and Czech paired:** all 46 lines match once the Czech drift is taken out, and come back as one file with the Czech in italics under the English.

## Why it matters

People handle this job today in one of four ways:

- **Subtitle Edit** is excellent but Windows-only and dense.
- **VLC's delay keys** fix the timing only while you watch, and are forgotten next time.
- **Online sync and caption sites** make you upload the film or the subtitles. Many also add a watermark or ask for a subscription.
- **Auto-caption apps** send your speech to a server.

On cue does the same jobs on your own device, with no account, no upload, no advert and no watermark. It explains each decision as it makes it: which letters it read and why, how far out the file was, and why a file is refused. It also handles the awkward cases those tools leave to you: drift from a different frame rate, a file made for another cut, and letters garbled twice.

## Open it and run the companion

- **The app:** download the branch (Code, then Download ZIP on GitHub), unzip it, and double-click `app/index.html`. Nothing else is needed.
- **The Python companion** needs Python 3.10 or later and the standard library. [ffmpeg](https://ffmpeg.org) (a program, not a Python package) is needed only for films other than WAV and for `mux`; numpy is used if present, for speed. From the branch folder, on a copy of the samples so the originals stay as they are:

```
cp -r samples my-try
python3 -m oncue info my-try/Low.Tide.2026.cs.srt
python3 -m oncue check my-try/Low.Tide.2026.en.srt my-try/Low.Tide.2026.cs.srt --preset tv --report my-try/check.html
python3 -m oncue sync my-try/Low.Tide.2026.cs.srt --to my-try/Low.Tide.2026.wav
python3 -m oncue caption my-try/Low.Tide.2026.script.txt --to my-try/Low.Tide.2026.wav
python3 -m oncue pair my-try/Low.Tide.2026.en.srt my-try/Low.Tide.2026.cs.srt --to html
```

`check` ends with exit status 1 when any line breaks a rule that matters before uploading (the sample's English file does, on purpose), so it can stop a build. These three are patterns for your own folders and films, with your own names in place of these:

```
python3 -m oncue season ~/Films/Low.Tide.Season.1 --report report.html
python3 -m oncue watch ~/Downloads
python3 -m oncue mux film.mkv film.cs.srt film.en.srt
```

`season` matches each subtitle file in a folder to its episode (`S01E02` or `1x02` in the names), syncs it and writes a report; a file already named for its episode keeps its name, and the synced copy goes beside it with `.synced` in the name. `python3 -m oncue --help` lists every command: `info`, `convert`, `shift`, `fps`, `sync`, `caption`, `pair`, `unroll`, `check`, `fix`, `season`, `watch` and `mux`. Nothing is ever overwritten without `--force`: a command that saves beside the original (`convert`, `shift`, `fps`, `fix`, `unroll`, and `sync` to a sound file) adds `-2` to a name that is taken, and one that saves under the film's name says so and saves nothing. Speaker names read from a field of their own (WebVTT voice tags, the ASS Name field, a spreadsheet column) are written into the words when the new format has no place for them, as in the app; `--no-speakers` leaves them out, and `caption --speakers` writes a script's speakers in. A negative shift written with a colon needs an equals sign (`--by=-1:02.5`); `--by -2.5` works as it is.

- **Tests:** `node --test tests/*.test.js` (the browser app's model, and films made with ffmpeg if it is installed) and `python3 -m unittest discover -s tests` (the Python companion; that the two versions give identical results on every sample; and the page itself in headless Chromium if Playwright is installed).

## Screenshots

![The first screen: a black clapperboard on a night film set saying 2.5 seconds late, with the first subtitles lined up under the voices in the sound, beside the button to open your own subtitles and film](docs/01-first-screen.png)

![The Sync view: a drawing of the sample film with its subtitle and whoever is talking, the timeline of the sound with the voices found, the subtitles as they came and on cue, and the result: 2.47 s late, with agreement up from 47% to 75%](docs/02-sync.png)

![The director's cut file lined up in two parts on its own: lines 1 to 21 1.1 s late and lines 22 to 46 10.8 s late, with agreement up from 50% to 75% and a button to use one shift instead](docs/03-parts.png)

![The Check view: 12 lines need a look against a streaming service's style, a reading-speed chart with two red bars, the problems by kind, and the 13 changes ready to make, listed](docs/04-check.png)

![Captions from a script: 49 captions timed to the talking, open in the Edit view with the first line selected](docs/05-script.png)

![The Save view: the four main formats, letters and line ends, the file name and a preview, and two languages in one file with 46 lines paired](docs/06-save.png)

![The first screen on a phone, with the clapperboard and the open button stacked](docs/07-phone.png)

## Which language does what

| Part | Language | Lines (roughly) | What it does |
|---|---|---|---|
| `app/index.html` | HTML, CSS, JavaScript | 4,830 (3,110 model, 1,280 page, 420 styles and markup) | The whole job in a browser: reading, syncing by sound or by another file, part-by-part sync, checks and mends, captions from a script, two languages, saving in 11 formats, long films a slice at a time |
| `oncue/` | Python (standard library; ffmpeg and numpy optional) | 6,300 | The same model, giving identical results, plus what a browser cannot do: whole season folders matched to their episodes with an HTML report, any film or sound codec through ffmpeg, a watched downloads folder, putting subtitles into a film as tracks, a check that fails a build, and every job as a command |
| `tests/` | JavaScript and Python | 2,690 | Every reader and writer, the sync accuracy against the sample's true timings, the media readers on real films, the page in a browser and inside a frame, and a test that the two versions agree exactly |
| `tools/make_samples.js` | JavaScript | 190 | Writes every sample file from a fixed seed |

## How it works

- **Reading.** Each file is checked for what it really is (zip, picture subtitles, a film, a web page), then its letters are decoded: a byte order mark, then UTF-16's pattern of empty bytes, then strict UTF-8. Failing those, each old code page is scored by how well its accented letters fit one language. A wrong Cyrillic or Greek reading gives itself away by putting a Cyrillic letter inside a Latin word. Each format has its own forgiving reader.
- **Finding speech.** The sound is filtered to the voice band (250 Hz to 3 kHz) and measured in 10 ms frames. A threshold is set from the recording's own quiet and loud parts, and breaths between words are smoothed over.
- **Sync.** Where the subtitles say someone is talking is compared with where the sound says so, at every possible shift at once, by FFT cross-correlation in 100 ms steps. Lines that are only sound labels ("[DOOR SLAMS]") are left out of the comparison. The same search runs for each common frame-rate mix-up (25 and 23.976, 24 and 25, and others); a speed change has to win clearly. The best answer is then fine-tuned to 10 ms. Another subtitle file that is already in time can stand in for the sound.
- **Part-by-part sync.** Every line gets its own shift on a 100 ms grid. Keeping the previous line's shift is free and changing it costs a fixed penalty, with lines kept in order. Dynamic programming finds the best overall answer, the idea behind the alass tool, and runs of one shift become the parts.
- **Long films.** MP4, MOV (including fragmented recordings), MKV and WebM are read through their own index or block structure a slice at a time. Only the sound is decoded, by the browser's WebCodecs, and fed to a speech finder that keeps one number per 10 ms. An hour-long 800 MB film takes about 18 seconds in Chromium.
- **Captions from a script.** The words are cut into captions that fit the chosen style. Whole sentences are then matched to runs of talking by dynamic programming, the way sentence aligners match two translations (Gale and Church), and each sentence's time is shared among its captions at the pauses. Long sounds much steadier than the recording's own talking, such as music, are not taken for talking. When the talking hardly pauses, the longest runs are cut at their quietest moments; if the sentences still cannot be matched one by one, the captions share the talking by their length and the tool says so.
- **Checks and mends** follow the chosen style: characters a line, lines, characters a second, shortest and longest time on screen, and the gap between lines. Re-breaking chooses balanced lines, breaking after a full stop or a comma, or before "and" or "at the end", and never leaving "the", "to" or "this" at the end of a line when another break fits.
- **Two languages.** The second file is lined up with the first (in parts if needed), then each line of it goes with the line of the first it overlaps most.

## Limitations

- It does not write subtitles from speech. Captions are timed from a script or file you bring, or typed in Edit.
- Sync by sound needs talking and pauses. A film with music under every word, or a file of mostly sound labels, gives a weak match; the tool says so and does not move anything (the command line saves the closest fit only if you add `--anyway`). You can then line up by ear using two lines you can hear.
- Browsers cannot decode Dolby Digital, DTS or TrueHD sound. For those films, sync by ear or use the Python version with ffmpeg. Files of picture subtitles (VobSub, PGS) need OCR first.
- Part-by-part sync assumes the parts differ by a shift, not by speed. Scanning-slip fixes are for English.
- Timing a script is a first draft: on the sample, seven lines in 43 start more than half a second out. Check it by ear.

## What could come next

- Shot changes from the picture, so line starts and ends can snap to cuts as broadcasters ask.
- A translation pass: export the lines in a layout translation tools import, then bring the translation back in, in time.
- Burning captions into a short video for platforms that do not take subtitle files.

## Notes

The fonts are Big Shoulders Display and Atkinson Hyperlegible Next and Mono, embedded in the page under the SIL Open Font License 1.1. No other library is used: the readers, the FFT, the zip writer and the WAV reader are written for this tool. The sample film, its subtitles, the committee meeting and every name in the samples are invented.
