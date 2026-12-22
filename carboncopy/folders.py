"""Folders: Gmail keeps folders as labels on one huge "All mail" file, other programs as one
mailbox file per folder. Either way, each message is put back in the folders it was in, so it
can be kept, or left out, by folder. A port of src/model/68-folders.js."""

import re

from .core import DOT
from .export import safe_name

SYSTEM_LABEL = re.compile(r'(opened|unread|important|starred|category ' + DOT + r'*)\Z', re.I | re.A)
# Compared in lower case, in the languages the app reads mail in.
LEFT_OUT_LABEL = re.compile('(spam|junk|junk[ -]?e-?mail|bulk|bulk mail|trash|bin|deleted|deleted items|deleted messages|papierkorb|'
                            'gel\u00f6schte elemente|ko\u0161|k\u00f4\u0161|nevy\u017e\u00e1dan\u00e1 po\u0161ta|odstran\u011bn\u00e1 po\u0161ta|'
                            'nevy\u017eiadan\u00e1 po\u0161ta|odstr\u00e1nen\u00e1 po\u0161ta|corbeille|courrier ind\u00e9sirable|'
                            '\u00e9l\u00e9ments supprim\u00e9s)\\Z')
_ARCHIVED = re.compile(r'archived\Z', re.I | re.A)
_MBOX = re.compile(r'mbox\Z', re.I | re.A)
_MBOX_END = re.compile(r'\.(mbox|mbx)\Z', re.I | re.A)
_SBD = re.compile(r'\.sbd\Z', re.I | re.A)
_INBOX = re.compile(r'inbox\Z', re.I | re.A)
_SENT = re.compile(r'sent( mail| items)?\Z', re.I | re.A)
_ARCHIVE = re.compile(r'archive\Z', re.I | re.A)
LOOSE = 'Loose messages'


def folder_names_of(labels, fmt, file):
    """folderNames from what it looks at: the labels, the format and the source file's name."""
    named = ['Archive' if _ARCHIVED.match(l) else l for l in labels if not SYSTEM_LABEL.match(l)]
    if named:
        return list(dict.fromkeys(named))
    if labels:
        return ['Archive']
    path = file.split('/') if file else []
    file = path[-1] if path else ''
    if fmt == 'mbox' and file and not _MBOX.match(file):
        # Thunderbird keeps subfolders in a "Name.sbd" folder beside the "Name" mailbox.
        base = _MBOX_END.sub('', file, 1)
        i = len(path) - 2
        while i >= 0 and _SBD.search(path[i]) and base:
            base = _SBD.sub('', path[i], 1) + '/' + base
            i -= 1
        if base:
            return [base]
    return [LOOSE]


def folder_names(msg):
    """Gmail labels without the system ones ("Archived" as "Archive"; only system labels means
    Archive), otherwise a mailbox file's own name, otherwise Loose messages."""
    return folder_names_of(msg.labels, msg.format, (msg.source or {}).get('file') or '')


def left_out(name):
    """A folder people leave out (spam, junk, trash) unless they ask for it."""
    return bool(LEFT_OUT_LABEL.match(name.lower()))


def _rank(name):
    if _INBOX.match(name):
        return 0
    if _SENT.match(name):
        return 1
    if _ARCHIVE.match(name):
        return 2
    return 4 if left_out(name) else 3


def folder_list_from(names_per_message):
    """folderList from the folder names of each message."""
    counts = {}
    for names in names_per_message:
        for f in names:
            counts[f] = counts.get(f, 0) + 1
    # Inbox, Sent and Archive first, spam and trash last, the rest by name as JavaScript compares strings
    order = sorted(counts, key=lambda f: (_rank(f), f.lower().encode('utf-16-be', 'surrogatepass')))
    return [{'name': f, 'count': counts[f], 'leftOut': left_out(f)} for f in order]


def folder_list(msgs):
    """Every folder with how many messages it holds, the usual ones first, and whether it is one
    people leave out (spam, junk, trash) unless they ask."""
    return folder_list_from(folder_names(m) for m in msgs)


def folder_path(name):
    """A folder name as a path: "Clubs/Rugby" stays nested, each part made safe."""
    return '/'.join(safe_name(p, 60) for p in name.split('/'))
