"""Carbon copy, the command-line companion to the browser app.

It opens email files that mail programs will not open (winmail.dat, Outlook
.msg, .eml, Apple .emlx, whole .mbox mailboxes such as Google Takeout or an old
Thunderbird profile, and zips of them), gets the attachments out and keeps
copies. Everything happens on this computer and uses only Python's standard
library (3.9 or later).

The modules port the app's model (src/model/*.js) one for one, with the same
algorithms, note codes and texts, so both give the same results for the same
file: core, headers, mime, containers, outlook (compound files, .msg, TNEF and
compressed RTF), html, files, threads (conversations), folders and export.
sources reads files and folder trees, a large mailbox a piece at a time (bare,
or inside a zip such as a Google Takeout download), archive writes the
archive folder and mailbox files, and verify checks a keepsake's fingerprints.

Commands, run as python -m carboncopy COMMAND (add --help to any of them):

  open FILE...          save each file's attachments and a readable .eml next
                        to it (or into --out DIR) and say what was inside
  archive SOURCE...     keep mail in a folder: Messages/<year>/*.eml (or by
    --out DIR           folder with --arrange folder), Attachments/ with each
                        file once, index.csv, Read me.txt, index.html with a
                        page per message, checksums.sha256 and, with
                        --mailboxes, Mailboxes/ with a .mbox per folder; run it
                        again later and only new messages are added
  merge SOURCE...       every distinct message once, oldest first, in one
    --out FILE.mbox     mboxrd mailbox
  split SOURCE...       a mailbox file per folder (Gmail label), each message
    --out DIR           once per folder, oldest first; never writes over one
  extract SOURCE...     just the attachments matching --kind, --from, --since,
    --out DIR           --until and --name, each once, with files.csv
  list SOURCE...        every message; --csv FILE writes the index, --json,
                        --threads numbers the conversations
  conversation SOURCE...  a printable record of one whole exchange, found by
    --subject TEXT      subject or by a person taking part (--list shows the
    or --with NAME      matches, --pick N chooses one; --attachments DIR also
                        saves its files, each once, with files.csv)
  check SOURCE...       what each file is and every problem found; exits 0 when
                        all read cleanly, 1 when something could not be read or
                        was cut short, encrypted or damaged, 2 for a usage mistake
  watch DIR             open each new mail file that appears in DIR into
                        DIR/opened/<file name>/ (--once to do it once)
  summary SOURCE...     what each file holds; --json gives the same objects the
                        app's model produces, for comparing the two
  verify KEEPSAKE...    check an archive folder, or a keepsake from the app
                        (unzipped, or its zip and all its parts), against its
                        checksums.sha256; exits 0 when nothing has changed

archive, merge, split, extract and list leave out the messages filed only in
spam, junk or trash (and deleted items), say how many, and take --include
FOLDER, --leave-out FOLDER and --all to choose otherwise.
"""

__version__ = '1.0.0'
