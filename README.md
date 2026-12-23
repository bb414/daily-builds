# Carbon copy

**Opens the email files your mail program won't (winmail.dat, Outlook .msg, whole Gmail and Thunderbird mailboxes), gets the attachments out and keeps copies you can open for good, on your own device.**

![Carbon copy's first screen: the headline "This winmail.dat had three real files inside", and a letterbox in a pink door with the unreadable winmail.dat above it and the inventory, the deposit certificate and the meter readings hanging out of it on yellow slips](docs/01-winmail-opened.png)

## Who it is for, and the job it does

Email turns up in files people cannot open more often than it should:

- **A `winmail.dat` attachment.** Someone using Outlook sends you a message and Gmail, Apple Mail or your phone shows one unreadable file called winmail.dat instead of the attachments. The inventory, the contract or the invoice is inside it.
- **An Outlook `.msg` file.** A colleague drags an email out of Outlook and attaches it. On a Mac, a phone or in Gmail there is nothing to open it with.
- **A whole mailbox.** You are leaving university or a job, the account is about to close, and Google Takeout or Thunderbird gives you one huge `.mbox` file (or a 20 GB zip of one) with every folder squashed into labels, spam and trash included.
- **A record you need to keep.** A deposit dispute, a job offer, a sponsorship deal or a society's handover: you need the whole exchange, with its attachments, in a form you can print, show someone and prove has not been changed.

Carbon copy is for students, society committees, small businesses and anyone else in those situations. It reads the files, shows each message safely, lists every attachment, puts messages back into their conversations and folders, and hands back copies in the forms people actually need.

It all happens in your browser on your own device. Nothing you open is uploaded anywhere, which is the main difference from the winmail.dat and .msg viewer websites, which ask you to send your private mail to a stranger's server.

## Using it on your own files

Open `app/index.html` in any modern browser (double-click it; it works offline), then press **Choose your mail files** or drop them anywhere on the page. Several files at once are fine, and so is a whole folder (drag it in, or use "or a whole folder" beside the button); files in it that are not mail are left alone. If you open one by mistake, **What came in** has a "Take out" beside each of your files.

**What it reads**

| File | Where it comes from | Notes |
|------|--------------------|-------|
| `winmail.dat` (TNEF) | Outlook's rich-text sending | Attachments, the rich-text body (converted from compressed RTF), messages attached inside it |
| `.msg` | Dragged out of Outlook | Unicode and older 8-bit items (in their own code page), HTML bodies, bodies kept only as RTF, inline pictures, messages attached inside messages, meeting items, signed and encrypted items explained |
| `.eml` | Any mail program, saved messages | Every MIME structure, RFC 2047 and 2231 encoded names, quoted-printable and base64, old uuencoded attachments, calendar invitations, signed and encrypted messages |
| `.mbox` | Google Takeout, Thunderbird, Apple Mail, `mbox` exports | Gmail labels become folders, Thunderbird's deleted-but-not-cleared messages are flagged, `.sbd` subfolders nest, mailboxes of any size are read a slice at a time |
| `.emlx` | Apple Mail's own folders | Including whether Apple Mail had deleted it |
| `.zip` | Takeout downloads, zipped Apple Mail exports, Carbon copy keepsakes | Read from the directory at its end; a large mailbox inside is unpacked as a stream |

Things it explains rather than reads: Outlook `.pst`/`.ost` data files and Outlook for Mac `.olm` archives (with how to get `.msg` or `.eml` files out of them instead), encrypted S/MIME or PGP messages, rights-protected Outlook mail, damaged `.msg` files, and files that are not mail at all (a PDF renamed to `.eml`, say). Text in an unknown or wrongly labelled character set is read as closely as possible and says so.

**What you get back**

- Each attachment, saved on its own or all together in a zip arranged by sender, month, message or date.
- Any message as an `.eml` file, which opens in Outlook, Apple Mail and Thunderbird. For `.msg` and winmail.dat files this is a faithful rebuild; for anything that was already MIME it is the original bytes, untouched.
- **A keepsake zip**: a one-file `Mail archive.html` that reads and searches every message in any browser with no internet (a page per year for very large mailboxes), every message as `.eml` (by year or by folder), the attachments in folders (each distinct file once), `index.csv` with a row per message (and your note on why each was kept), optionally one `.mbox` per folder to import into Thunderbird or Apple Mail, a `Read me.txt` and `checksums.sha256`.
- **A printed record** of chosen messages or a whole conversation: sender, recipients, date, Message-ID, the text, your note on why it was kept, and the SHA-256 fingerprint of every attachment. A conversation record shows only what each person added, with the quoted history folded away, and numbers its pages.
- **A keep list** (`.json`) remembering which messages you marked and your notes, so you can carry on another day.

Spam, junk and trash folders (in English, Czech, Slovak, German and French) are left out of a keepsake unless you tick them. Messages you marked to keep are always kept, wherever they are filed.

**Checking a keepsake later.** Post the keepsake zip (or all its parts together) back into Carbon copy and it checks every file against the fingerprints it was made with, naming anything changed, missing or added. You can also run `shasum -a 256 -c checksums.sha256` (Mac) or `sha256sum -c checksums.sha256` (Linux) in the unzipped folder.

## A worked example on the sample files

The app opens with six invented files belonging to Ellis, a final-year student who is president of a university consulting society: a `winmail.dat` from a letting agent, three Outlook `.msg` files (a sponsor's terms, a treasurer's forward with the original invoice attached inside it, and an order confirmation from a Czech supplier in the Central European code page), an `.eml` deposit reminder and a 90-message Google Takeout mailbox of the society inbox.

- **The winmail.dat** holds the check-out inventory (PDF, 1.2 KB), the deposit protection certificate (PDF, 999 bytes) and the meter readings (CSV, 133 bytes), plus the agent's letter, which was stored as compressed Outlook rich text. Gmail would have shown only `winmail.dat`.
- **95 messages came in, 92 different ones.** Three turned up twice (the winmail.dat also sits inside the Takeout file, the sponsor's email is both a `.msg` and a Takeout message, and so is the deposit reminder); each is listed and kept once, with "also in" shown on the sheet.
- **62 conversations**, 14 of them with more than one message. The committee's weekly agenda threads open as a stack of sheets showing only what each person wrote.
- **19 attachments**, among them the society's minutes as Word files, budget spreadsheets (one named in Czech with RFC 2231 encoding), a calendar invitation and two messages attached to other messages.
- **40 pictures from the web held back**, 8 of them tracking pixels in the students' union newsletters that would have told the sender the message was opened.
- **Folders put back** from Gmail's labels: Inbox 73, Sent 11, Committee 46, Events 13, Sponsors 2, Spam 2, Trash 1, plus 5 loose files.
- **The keepsake** with the default choices holds 89 messages (spam and trash left out) and the 19 attachments: 112 files, 138 KB zipped. Posting it back in reports "All 111 files in Carbon copy 2026-12-22 match the fingerprints it was made with: nothing in it has changed." (The 112th file is the list of fingerprints itself.)

The nine awkward samples (under **What came in**, "Add the awkward samples") show what happens with mail people actually have lying around: an old Thunderbird mailbox with deleted messages, a uuencoded attachment, a damaged one and text with no character set; a Takeout download that stopped part-way; a message missing its closing marker and labelled UTF-8 when it was not; a zipped Apple Mail export; a single `.emlx`; an encrypted message; a PDF renamed to `.eml`; an Outlook `.pst`; and an Outlook item cut short in transit.

## Why it matters

People hand this job to websites that ask them to upload their private mail ("free winmail.dat opener", "open MSG online"), to paid apps, or to Outlook itself, which most students and small businesses do not have. None of those helps with a 20 GB Takeout file, and none of them proves later that a copy has not been altered. Carbon copy does the whole job offline: no uploads, no sign-up, no adverts, no subscription and no watermark.

## Opening the app and running the companion

**The app.** Double-click `app/index.html`. It is one self-contained file with no outside requests, so it also works with no internet connection and inside a frame.

**The companion** needs Python 3.9 or newer and nothing else (standard library only). From the repository's root folder:

```bash
python -m carboncopy open ~/Downloads/winmail.dat              # attachments and a readable .eml next to it
python -m carboncopy archive "Takeout/Mail" --out ~/Mail-archive  # a folder with an index, a website and fingerprints
python -m carboncopy split ~/Downloads/takeout.zip --out ~/Mailboxes   # one .mbox per Gmail label
python -m carboncopy extract ~/Mail-archive/Messages --kind documents --from accounts@ --since 2026-04-01 --out Invoices
python -m carboncopy conversation samples/society-inbox.mbox --subject "week 12" --list   # 4 messages, 4 people
python -m carboncopy verify ~/Downloads/"Carbon copy 2026-12-22.zip"
python -m carboncopy check ~/Downloads/*.msg                    # exit code 1 if anything could not be read
python -m carboncopy watch ~/Downloads/to-open                  # opens every mail file that turns up
```

`python -m carboncopy --help` and `python -m carboncopy COMMAND --help` explain every option.

**Tests.**

```bash
node --test tests/                                   # the browser app's model, loaded from app/index.html (Node.js 22 or newer;
                                                     # on older versions: node --test tests/test_model.js)
python3 -m unittest discover -s tests -p "test_*.py" # the companion, the two versions agreeing, and the app in headless Chromium
```

The browser tests use Playwright for Python and are skipped if it is not installed. The agreement tests need Node.js.

**Rebuilding.** The app is assembled from `src/` by `python3 tools/build_app.py` (it inlines the fonts, the stylesheet, the model, the interface and the samples). The samples are made by `python3 samples/make_samples.py` (seeded, so they come out the same every time), and the screenshots by `python3 tools/screenshots.py`.

## Screenshots

![The conversation view: the committee's weekly agenda thread as a stack of white sheets, oldest first, each showing only what its sender added, with the quoted text folded under it](docs/02-conversation.png)

![The Enclosures view: every file sent with the mail listed on yellow sheets, one each for documents, spreadsheets, invitations and messages, with the choice of folder layout and a preview of the zip beside them](docs/03-enclosures.png)

![The Keep view: a list of what the keepsake will hold with the button to make it, then which messages to keep, the folders with spam and trash unticked, and what goes in the zip](docs/04-keep.png)

![After making the keepsake: a white panel with a violet KEPT stamp saying how many messages and attachments were saved and how to open them](docs/05-kept.png)

![The one-file Mail archive.html from a keepsake, opened in a browser: a searchable list of kept messages on the left and the chosen message on the right](docs/06-archive.png)

![What came in, with the awkward samples added: each file with a tick or a cross, what it turned out to be, how many messages it held and, in plain English, what could not be read and why](docs/07-awkward-files.png)

![The app at phone width: the headline, the button to choose your mail files, and the three files from winmail.dat coming through the letterbox as one perforated strip](docs/08-phone.png)

## Which language does what

| Part | Language | Lines | What it does |
|------|----------|------:|--------------|
| `src/model/` | JavaScript | about 2,930 | Every format reader (MIME, mbox, emlx, zip, compound files, .msg, TNEF, compressed RTF and RTF to text or HTML), the HTML sanitiser, conversations, folders, every export, the zip writer and SHA-256. Runs in the browser and in Node.js. |
| `src/ui/`, `src/style.css`, `src/shell.html` | JavaScript, CSS, HTML | about 2,670 | The interface: the four views, reading huge mailboxes from disk, saving, printing and checking keepsakes. |
| `carboncopy/` | Python | about 6,250 | The same model ported line for line (the tests prove the two agree), plus the command-line tool: folders and zips of any size streamed with flat memory, a growing archive folder, splitting by folder, extracting by rule, conversation records, verifying and watching a folder. |
| `tests/` | JavaScript and Python | about 4,400 | 128 Node tests of the model; 133 Python tests of the companion, the agreement between the two versions on every sample and dozens of crafted files, and the app driven in headless Chromium. |
| `samples/` | Python | about 1,200 | Builds the invented sample mail, including real .msg compound files, TNEF and compressed RTF, written from Microsoft's published specifications. |

There are no outside libraries: every format is read by code in this repository. The two typefaces, Bricolage Grotesque and Spline Sans Mono, are embedded in the page under the SIL Open Font License (licences in `src/fonts/`).

## How it works

- **Finding out what a file is.** The first bytes decide, not the name: the compound-file signature means an Outlook item, `78 9F 3E 22` means TNEF, `!BDN` an Outlook data file, `PK` a zip, a `From ` line a mailbox, a header block an email.
- **Mailboxes.** A scanner walks the file line by line looking for `From ` lines that follow a blank line and look like a real separator, so a body line starting "From the minutes" does not split a message. It can be fed a slice at a time, which is how a mailbox bigger than memory is read: only a short summary of each message is kept, and a message is read again from the file when it is opened or saved.
- **Outlook's formats.** A `.msg` is a FAT-style compound file; the reader follows its sector chains, then reads the message's properties, recipients and attachments as Microsoft's specification lays them out. winmail.dat is a stream of tagged attributes. Both often keep the text only as compressed RTF, which is decompressed and either converted to text or, when Outlook wrapped HTML inside it, unwrapped back to the original HTML.
- **Showing mail safely.** HTML is rebuilt tag by tag with scripts, forms, frames and event handlers removed, links sent to a new tab, pictures from the web held back (and tracking pixels counted) unless you ask, and the result shown in a sandboxed frame with a content security policy that blocks scripts and outside requests.
- **Copies and conversations.** The same message in several files is matched by its Message-ID, or by sender, minute and subject when it has none (a bare winmail.dat). Conversations join replies by their In-Reply-To and References headers, Gmail's thread numbers and reply subjects shared with someone other than the mailbox's owner.
- **Keeping.** The keepsake zip is written a file at a time, with large mailboxes streamed and split into parts under 2 GB. Every file's SHA-256 goes into `checksums.sha256`.

## Limitations

- Outlook `.pst`/`.ost` data files and Outlook for Mac `.olm` archives are not read; both have a simple way to get `.msg` or `.eml` files out, which the app explains.
- Encrypted messages cannot be opened without the recipient's private key, and digital signatures are noted but not checked.
- Outlook meeting requests are shown as messages; their times come through only when the invitation was also sent as an `.ics`.
- Messages are not converted to PDF directly. The printed record goes through the browser's own "Save as PDF", or is saved as a page.
- In the browser, a mailbox over 256 MB is held as summaries; opening a message reads it again from the original file, so keep that file where it is until you have finished.

## What could come next

- Reading Outlook `.pst` files directly, the one big format still missing.
- Turning Outlook meeting requests into calendar entries, and collecting every invitation in a mailbox into one `.ics` to move a calendar to a new account.
