# Travel light

**Gets phone and camera photos ready to send or upload: shrinks, converts, renames and packs them, and takes out the location, serial numbers and names hidden inside, all on your own device.**

Travel light is for anyone who sends photos on: the society committee member putting event photos on the website, the applicant whose portal refuses anything over 2 MB, the team captain sharing match photos in the group chat, the shop owner sending product shots to a stockist. The job is always the same handful of chores. The photos are too big (a phone photo is 4,000 pixels across and 3 to 8 MB; a camera's can be 20 MB), sometimes in the wrong format (iPhone HEIC, PNG screenshots, WebP from a chat), sometimes on their side, badly named, too many to attach to one email, and carrying a second layer nobody sees: where each one was taken to a few metres, when, on what phone or camera, often the camera's serial number and its owner's name, the names of people tagged in them, a hidden preview that may still show what you cropped out, and on many phones a few seconds of video.

Your photos are read and packed by the page in your own browser. Nothing is uploaded, there is no account, no limit on how many, no adverts and no watermark.

## Using it on your own photos

Open `app/index.html` (double-click it; it works offline). It opens with an invented sample already packed. To use your own, drop photos or a whole folder anywhere on the page, use the space at the top of the film strip, or paste a screenshot. The sample is put away when your first file arrives.

**What it reads.** JPEG (including photos stored on their side, progressive JPEGs, print-colour CMYK files, motion photos with a video clip on the end, and files cut short by a failed download, which it repairs so they open); PNG (including screenshots, transparent logos, animated PNG and the text image generators hide inside); WebP (still and animated); GIF; BMP; AVIF; HEIC from iPhones (its hidden details are always listed; the picture converts in Safari, and the companion converts it anywhere); camera RAW files (DNG, NEF, CR2, CR3, ARW, RW2 and others: packed from the full JPEG preview the camera saved inside, never the undeveloped data); and TIFF and JPEG XL where the browser can open them. A file that is not a picture at all (a PDF named `.jpg`, a saved web page, an empty or damaged file) is named and explained, and the rest of the batch carries on.

**What you get back.**

- The packed photos, as one zip, several zips sized one per email, or one by one, named as you like (`{date} {n}`, `{camera}`, `{name}` and so on, with clashes and unsafe characters handled).
- A record of what changed (CSV): every file, its old and new size, pixels, format, quality and which hidden details were removed.
- Your settings as a file to reopen next time (they are also remembered in this browser where it allows).
- Before anything is packed, every copy is read back: a copy that still carries something you chose to remove is held back and named, never packed.

**The four views.**

- **Compare**: the original and the packed copy split by a line you drag, with a loupe that shows both at the packed size, 1:1 to 4:1, so you can judge quality where it matters. Per photo you can turn it, change its quality, leave it out, download or copy it, and for shaped outputs drag the frame to choose what stays.
- **Contact sheet**: every file at a glance, problems first, with the weight before and after. Near-identical shots (a burst, a second try) are found and the sharpest is named; one click leaves out the rest.
- **Hidden details**: what the batch says about you (places, with a sketch of how far apart they are; shared camera serial numbers; names), and for each group (location, names, serial numbers, device, date) a choice to remove or keep. Pictures inside pictures and edit history are always removed. For one photo at a time, everything it carries, with the hidden preview shown beside the photo when it does not match.
- **Out tray**: what the photos are for (email and chat, an upload form with a 2 MB limit, a web page, a 4:5 social post, or the same pixels with nothing hidden), size, quality, format and shape (keep it, 4:5, square, 16:9, 3:2, 9:16), what to do if the whole pack is too big (shrink everything to fit, or split it into one zip per email), the names, and the pack button.

Travel light is also deliberately careful in places people get caught out: "2 MB" means 2,000,000 bytes on some sites and 2,097,152 on others, so it aims a little under the smaller; when re-saving would not make a photo smaller it keeps the original pixels and only strips them (unless the photo has to change shape or format, as a HEIC or a 4:5 crop must); upload forms and email get JPEG, PNG or GIF, never WebP; screenshots stay PNG so text stays crisp unless that would be much bigger; transparent logos are never flattened into JPEG; animated GIFs are never reduced to their first frame; and a photo stored sideways is turned for good, so programs that ignore the turning note still show it the right way up.

## Worked example

The sample is an invented Saturday: a bake sale stall in a park in the morning, a rugby match in the afternoon, and a few files from a phone's downloads folder. Every person, camera, phone and shop in it is invented; the places are public parks and playing fields. The page paints the sample at real phone and camera sizes when it opens. These figures are from Chrome, whose encoder sets the exact sizes; another browser will differ slightly.

- **14 files weighing 57.7 MB pack to 6.34 MB for email and chat**, small enough for one email. The camera's `DSC_0082.JPG` goes from 20.0 MB (6000 × 4000) to 647 KB (2048 × 1365), 97% lighter, and under the loupe the grass and the ball's stitching hold up.
- **Eight of them say where they were taken**: six within 19 m of one spot, one 2.4 km away and one 74 km away. Two carry the same camera serial number (3041187) and the camera owner's name. `DSC_0082.JPG` names two people tagged in it.
- `DSC_0090-edit.jpg` was cropped in an editor, but **its hidden preview still shows the whole frame, door number included**. `IMG_4131.JPG` has a 1.9 MB video clip after the picture. All of it is removed; in all, 1.98 MB of the sample is hidden data.
- `IMG_4127.JPG` and `IMG_4129.JPG` are **two shots of the same moment**; the second is shaken (edge sharpness 368 against 578), so the first is kept.
- `IMG_4188.HEIC` is listed with its hidden details but cannot be converted in Chrome (Safari can, and the companion does); `team-sheet.jpg` is a PDF, not a photo; `IMG_4190.JPG` is cut short and is repaired so the part that arrived opens.
- With **Upload form, 2 MB limit**, every photo comes in under 1.94 MB (the largest is 1.93 MB) as JPEG or PNG, 15.2 MB in all; split into zips of up to 6 MB, kept in order, that is three zips of three, three and six photos.

## Why it matters

People do this job with sites like TinyPNG or iLoveIMG, with Photoshop, or by trusting the phone's share sheet. Those websites upload every photo to someone else's server (location and all), cap the number or size of files, and fill the page with adverts; the desktop software is paid; the share sheet gives no control and often keeps the location. Most of them also do only one of the chores, so photos go through two or three tools before they are ready. Doing it in the browser on your own device is faster, private by construction, and works on a train with no signal.

## Opening the app and running the companion

- **App:** download the branch (on GitHub: Code, then Download ZIP), unzip it and double-click `app/index.html`. Any current browser works; Chrome, Edge and Firefox also save WebP.
- **Companion (Python 3):** `pip install -r companion/requirements.txt` (Pillow), and `pip install pillow-heif` too if you have iPhone HEIC photos. Then from the `companion` folder, or with `PYTHONPATH=companion` from the repository root:

```bash
python -m travel_light inspect ~/Pictures/Saturday            # what the photos give away, look-alikes included
python -m travel_light pack ~/Pictures/Saturday --out ready --preset portal --pattern "{date} {n}"
python -m travel_light pack ~/Pictures/Saturday --zip mail.zip --split-mb 14 --skip-lookalikes
python -m travel_light strip site/images --out cleaned        # same pixels, nothing hidden
python -m travel_light check site/images                      # exit 1 if anything gives away a location or a name
python -m travel_light watch ~/ToSend --out ~/ToSend/ready     # packs photos as they arrive
python -m travel_light sheet ~/Pictures/Saturday --out sheet.html
```

The companion does what the browser cannot do as well: whole folder trees in one go (keeping the folders with `--keep-folders`), HEIC conversion anywhere, a `check` command that fails a pre-commit hook or CI job when a website's images still carry a location or a serial number, a `watch` command for a "to send" folder, and a self-contained HTML contact sheet for looking through a folder before anything is sent (keep that one to yourself: it lists what the photos give away). It reads the app's saved settings with `--settings`. On the samples in this repository (the same scenes at 40% of the size) it packs the 13 photos among the 14 files, 9.53 MB, to 4.94 MB in about a second.

- **Tests:** `node --test tests/test_model.js` and `python -m unittest discover -s tests -p "test_*.py"` (the browser tests need Playwright for Python with Chromium; the agreement tests need Node).
- **Rebuilding:** the app is built from `src/` by `python tools/build_app.py`; `python tools/make_samples.py` remakes `samples/`, and `python tools/screenshots.py` the screenshots.

## Screenshots

![The Compare view: a camera photo of a rugby ball on grass split into original and packed halves, a round loupe magnifying the ball's stitching, the film strip of the batch on the left with a red china-marker ring around the 20 MB photo, 20.0 MB to 647 KB on the photo, and 57.7 MB to 6.34 MB for the whole batch in huge figures above](docs/01-compare.jpg)

![The Contact sheet: two near-identical stall photos with the sharper one marked, above a black contact sheet of every file with problems first, including a PDF and a HEIC file that cannot be packed](docs/02-contact-sheet.jpg)

![Hidden details: a summary of eight photos giving away three places, a sketch of how far apart the places are, and a remove or keep switch for each kind of hidden detail](docs/03-hidden-details.jpg)

![Inside one photo: everything a cropped camera photo carries, from the owner's name to its serial number, and its hidden preview beside it still showing the front door and house number that were cropped out](docs/04-inside-one-photo.jpg)

![Framing a 4:5 post: the whole stall photo with the part that stays outlined by a frame that can be dragged](docs/05-framing.jpg)

![The Out tray after packing for a 2 MB upload form, split into three zips of up to 6 MB with a link to each, and a note that every copy was read back](docs/06-out-tray.jpg)

![The app at phone width: the film strip across the top, the compare view, and the pack bar along the bottom](docs/07-phone.jpg)

![The companion's contact sheet report: the batch summary of places, serial numbers and names, then a card for each photo with its hidden details](docs/08-companion-sheet.jpg)

## Which language does what

| Part | Language | Lines (about) | What it does |
|---|---|---|---|
| Browser app, model | JavaScript | 2,650 | Reads every format byte by byte (JPEG segments, PNG chunks, RIFF, GIF blocks, ISO boxes, TIFF directories, EXIF, XMP, IPTC, ICC), finds RAW previews, removes hidden details without re-saving, writes EXIF, plans sizes, shapes and formats, searches for the quality that fits a limit, shares a total, splits zips, finds look-alikes, names files, writes zips and CSV. Runs in Node too, for the tests. |
| Browser app, interface | JavaScript, CSS, HTML | 3,300 | Paints the sample, decodes and encodes with the browser, and draws the light table: film strip, compare stage and loupe, contact sheet, hidden details, out tray. |
| Companion | Python | 4,550 | The same model, ported line for line, plus a Pillow pipeline and the command line: inspect, pack, strip, check, watch and sheet. |
| Tests and tools | Python, JavaScript | 2,400 | Unit tests on both sides, an agreement test that runs the app's model in Node against the Python model on over 1,700 cases (every sample, damaged and fuzzed files, every planning function), end-to-end browser tests, and the build, sample and screenshot tools. |

## How it works

The page never sends a file anywhere: it reads each file's bytes with the browser's File API and does everything locally.

1. **Reading.** A file's kind is judged by its first bytes, never its name. Each format has its own small parser that walks the file's structure, so the tool knows exactly where every piece of metadata sits and how big it is, what the picture's real size and orientation are, whether it is cut short, and whether anything is stored after the end of the picture. EXIF directories, XMP packets and IPTC records are read into plain-English findings, grouped by what they give away.
2. **Packing.** For a smaller copy the browser decodes the picture (turned the right way), resizes it, and encodes it as JPEG, WebP or PNG. With a size limit, the quality is found by a binary search between the preset's quality and a floor of 0.55, and only if even that is too big is the picture made smaller. With "Same pixels" nothing is decoded: the file is rebuilt from its own bytes without the metadata segments and chunks, keeping only the note that says which way up it goes, so the picture data is copied byte for byte.
3. **Checking.** Every packed copy is parsed again with the same readers before it can be packed, and the out tray says so.
4. **Batches.** Places are clustered by distance (within 150 m counts as one place); look-alikes are found with a 64-bit difference hash of a 9 × 8 greyscale copy, and sharpness is measured only for photos in a group, as the variance of the Laplacian at 1024 pixels across. Shapes are cut where the most edge detail is, with a gentle pull towards the middle.
5. **The companion** is the same model in Python, kept in step by the agreement test, with Pillow doing the decoding and encoding.

## Limitations

- HEIC photos cannot be converted in Chrome, Edge or Firefox, which lack the decoder; Safari converts them, and so does the companion with `pillow-heif`. Their hidden details are always listed.
- Camera RAW files are packed from the JPEG preview inside them, which is what the camera showed; a RAW file whose preview is small makes a small copy. Olympus ORF previews, kept in the maker notes, are not found.
- Wide-colour photos (Display P3 from recent phones) are converted to standard sRGB, as browsers draw them, so the most saturated colours may soften slightly. CMYK files are converted the same way.
- Keeping "names" or "device" carries over what is in the EXIF block; names stored only in XMP or IPTC (people tagged by a photo app) are always removed.
- Pixel sizes depend on each browser's encoder, so the same settings give slightly different file sizes in different browsers.
- A simple WebP cannot carry a turning note, so a sideways simple WebP is left as stored in the "Same pixels" preset (re-saving turns it properly).
- Very large batches are read one file at a time from disk and the packed copies are kept in the browser's memory, so a pack of thousands of photos is better done with the companion.

## What could come next

- Blurring faces or number plates and painting over parts of a photo before sharing, kept as an edit list so it can be redone.
- A shared "house style" settings file for a society or team (sizes, names, what to keep), opened from a link.
