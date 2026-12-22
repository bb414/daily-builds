"""Conversations: which messages belong together, and which part of each message
is new rather than quoted from the one before. A port of src/model/65-threads.js."""

import re

from . import core, files
from .core import BOL, EOL, WS

REPLY_PREFIX = re.compile('[' + WS + r']*((re|fw|fwd|aw|wg|sv|vs|odp|rif|tr|antw|ynt|enc|res|r)(\[[0-9]+\])?[' + WS + ']*:['
                          + WS + ']*)+', re.I | re.A)
_ASTRAL = re.compile('[\U00010000-\U0010ffff]')


def _strip_tag(t):
    """/^\\[[^\\]]{1,40}\\]\\s*/: a mailing list's [tag], of 1 to 40 UTF-16 units."""
    if t[:1] != '[':
        return t
    j = t.find(']', 1)
    if j < 2 or core.js_len(t[1:j]) > 40:
        return t
    return t[j + 1:].lstrip(core.WS_CHARS)


def normalise_subject(s):
    """The subject without reply and forward prefixes or a list's [tag], in lower case."""
    t = core.squash(s or '')
    for _ in range(5):
        before = t
        m = REPLY_PREFIX.match(t)
        t = _strip_tag(t[m.end():] if m else t)
        if t == before:
            break
    return core.trim(t.lower())


def conversation_subject(newest):
    """A conversation's subject for its title: its newest message's, as written but without the reply
    and forward prefixes that normalise_subject takes off."""
    s = newest.subject or '(no subject)'
    m = REPLY_PREFIX.match(s)
    return s[m.end():] or '(no subject)' if m else s


def people(m):
    return frozenset(a.address.lower() for a in [m.from_] + list(m.to) + list(m.cc) if a and a.address)


def thread_entry(m):
    """What threading needs of a message, besides its group key."""
    return m.message_id, m.thread_id, (m.in_reply_to,) + tuple(m.references), m.subject, people(m)


def thread_keys_from(keys, entries):
    """keys: group keys; entries: thread_entry() of each message. One conversation key each."""
    n = len(entries)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            if a < b:
                parent[b] = a
            else:
                parent[a] = b

    by_key, by_id, by_thread, by_subject = {}, {}, {}, {}
    for i, (mid, tid, _, _, _) in enumerate(entries):
        if keys[i] in by_key:
            union(i, by_key[keys[i]])
        else:
            by_key[keys[i]] = i
        if mid:
            by_id.setdefault(mid.lower(), i)
        if tid:
            if tid in by_thread:
                union(i, by_thread[tid])
            else:
                by_thread[tid] = i
    for i, (_, _, refs, _, _) in enumerate(entries):
        for r in refs:
            j = by_id.get(r.lower()) if r else None
            if j is not None:
                union(i, j)
    # The mailbox's owner is in nearly every message, so sharing them proves nothing:
    # anyone in more than half the messages (and at least three) is left out of the test.
    seen_in = {}
    for e in entries:
        for p in e[4]:
            seen_in[p] = seen_in.get(p, 0) + 1
    owners = frozenset(p for p, c in seen_in.items() if c >= 3 and c * 2 > n)
    for i, e in enumerate(entries):
        s = normalise_subject(e[3])
        if core.js_len(s) >= 4:
            by_subject.setdefault(s, []).append(i)
    for members in by_subject.values():
        if len(members) < 2 or len(members) > 400:
            continue
        # The model joins every pair that shares a person when at least one is a reply. The same
        # groups come from joining, for each person, everyone with them, if any of those is a reply.
        with_person, replied = {}, set()
        for i in members:
            reply = bool(REPLY_PREFIX.match(entries[i][3] or ''))
            for p in entries[i][4] - owners:
                with_person.setdefault(p, []).append(i)
                if reply:
                    replied.add(p)
        for p in replied:
            first = with_person[p][0]
            for i in with_person[p][1:]:
                union(first, i)
    return ['thread:' + keys[find(i)] for i in range(n)]


def thread_keys(messages):
    """One conversation key per message: replies to each other, Gmail's threads, copies of one
    message, and replies sharing their subject and a person with another message."""
    return thread_keys_from(files.group_keys(messages), [thread_entry(m) for m in messages])


_LINE = r'[^\n]'
QUOTE_STARTS = [
    re.compile(BOL + r'On ' + _LINE + r'{1,200}(\n' + _LINE + r'{0,200})?(wrote|napsal|napsala|nap\u00edsal|schrieb|a \u00e9crit|'
               r'escribi\u00f3|scrisse|schreef|skrev)[' + WS + r']*:[ \t]*' + EOL),
    re.compile(BOL + r'Dne ' + _LINE + r'{1,200}(\n' + _LINE + r'{0,200})?(napsal|napsala)[' + WS + r']*(\(a\))?[' + WS + r']*:[ \t]*' + EOL),
    # /i in JavaScript folds ASCII letters and the upper and lower case of each accented one.
    re.compile(BOL + r'-{2,}[' + WS + r']*(Original Message|P[\u016f\u016e]vodn[\u00ed\u00cd] zpr[\u00e1\u00c1]va|'
               r'P[\u00f4\u00d4]vodn[\u00e1\u00c1] spr[\u00e1\u00c1]va|Urspr[\u00fc\u00dc]ngliche Nachricht|Message d\'origine|'
               r'Mensaje original)[' + WS + r']*-{2,}[ \t]*' + EOL, re.I | re.A),
    re.compile(BOL + r'_{10,}[ \t]*\n(From|Od|Von|De): '),
    re.compile(BOL + r'(From|Od|Von|De): ' + _LINE + r'+\n(Sent|Date|Odesl\u00e1no|Gesendet|Envoy\u00e9|Datum): '),
    re.compile(BOL + r'>' + _LINE + r'*\n>'),
]


def _utf16_view(s):
    """s with each character outside the BMP as two surrogates, so regex counts and positions are
    in UTF-16 units, as JavaScript's are."""
    def pair(m):
        v = ord(m.group()) - 0x10000
        return chr(0xD800 + (v >> 10)) + chr(0xDC00 + (v & 0x3FF))
    return _ASTRAL.sub(pair, s)


FORWARD_PREFIX = re.compile('[' + WS + r']*(fw|fwd|wg|tr|enc|rv)[' + WS + ']*:', re.I | re.A)
FORWARD_MARK = re.compile(BOL + r'(-{2,}[' + WS + r']*(Forwarded message|P[\u0159\u0158]eposlan[\u00e1\u00c1] zpr[\u00e1\u00c1]va|'
                          r'Preposlan[\u00e1\u00c1] spr[\u00e1\u00c1]va|Weitergeleitete Nachricht)[' + WS + r']*-{2,}|'
                          r'Begin forwarded message:)', re.I | re.A)


def quoted_split(text, subject=None):
    """Split a message's text into what the sender wrote and the earlier messages quoted below it.
    Forwarded messages are left whole: there, the forwarded part is the point (Outlook forwards look
    like replies, so the subject is checked too). Returns (fresh, quoted)."""
    text = text or ''
    view = _utf16_view(text)
    at = -1
    for pattern in QUOTE_STARTS:
        m = pattern.search(view)
        if m and (at < 0 or m.start() < at):
            at = m.start()
    if at <= 0:
        return text, ''
    if subject and FORWARD_PREFIX.match(subject):
        return text, ''
    fwd = FORWARD_MARK.search(view)
    if fwd and fwd.start() <= at:
        return text, ''
    fresh = core.fix_surrogates(view[:at]).rstrip(core.WS_CHARS)
    if not fresh:
        return text, ''
    return fresh, core.fix_surrogates(view[at:])


def numbered(group_keys, entries, dates):
    """Conversations among messages that may include copies, numbered from 1 in the order of each one's
    oldest message (undated last). Copies count once, as in the app. Returns the number of each message's
    conversation and {number: indices of its distinct messages, oldest first}."""
    first, uniq = {}, []
    for i, k in enumerate(group_keys):
        if k not in first:
            first[k] = i
            uniq.append(i)
    members = {}
    for i, k in zip(uniq, thread_keys_from([group_keys[i] for i in uniq], [entries[i] for i in uniq])):
        members.setdefault(k, []).append(i)

    def order(i):
        return (float('inf') if dates[i] is None else dates[i], i)
    lists = sorted((sorted(v, key=order) for v in members.values()), key=lambda v: order(v[0]))
    convos, number_of = {}, {}
    for n, v in enumerate(lists, 1):
        convos[n] = v
        for i in v:
            number_of[group_keys[i]] = n
    return [number_of[k] for k in group_keys], convos


def conversations(messages):
    """The messages of each conversation, oldest first: {key: [indices]}, in order of first appearance."""
    out = {}
    for i, k in enumerate(thread_keys(messages)):
        out.setdefault(k, []).append(i)
    for members in out.values():
        members.sort(key=lambda i: (float('inf') if messages[i].date_ms is None else messages[i].date_ms, i))
    return out
