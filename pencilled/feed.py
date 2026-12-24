"""A living calendar feed: one .ics per person in a folder, kept up to date
run after run, so people subscribe once and see every week's changes
without duplicates.

The folder holds feed-state.json, which remembers each event's key, UID,
sequence number and a hash of what it looked like. On each run:

  * an event that is new gets SEQUENCE 0 (or the sequence its own calendar
    file gave it);
  * an event whose content changed gets SEQUENCE + 1;
  * an event that disappeared is written as STATUS:CANCELLED with
    SEQUENCE + 1, and stays in the feed until 30 days after its date, so
    calendars that check the feed now and then still see the cancellation;
  * an unchanged event keeps its sequence, so calendar apps leave it alone.

Change detection and the change messages use diff_events() and
change_message() from the model; the files come from to_ics() with its
seqFor, uidOverride and cancelled options, the same route update_ics() takes.
"""

import json
import os

from . import changes, core, output, session
from .jscompat import json_stringify
from .jobs import add_files, describe_calendar, noon_utc, unique_names, unreadable, write_text

STATE_FILE = 'feed-state.json'
# the model's message is for an update sent as an attachment; a subscribed feed has none
ATTACHED_LINE = 'The attached file moves the entries in your calendar; it does not add copies.'
FEED_LINE = 'Your subscribed calendar updates by itself, so there is nothing to open or import.'
KEEP_CANCELLED_DAYS = 30
_SNAPSHOT_KEYS = ('key', 'calendar', 'title', 'day', 'start', 'end', 'endDay', 'allDay', 'location', 'notes', 'category',
                  'tentative', 'status', 'kind', 'uid', 'seq', 'alarm')


def _snapshot(e):
    snap = {k: e[k] for k in _SNAPSHOT_KEYS if k in e}
    if e.get('src') and e['src'].get('text'):
        snap['src'] = {'text': e['src']['text']}
    return snap


def content_hash(ev, opts):
    """A hash of the event as it would be written, leaving out the lines that
    change on every run (DTSTAMP) or that the feed sets itself (SEQUENCE)."""
    lines = [ln for ln in output.vevent_lines(ev, opts, {'seq': 0})
             if not ln.startswith('DTSTAMP:') and not ln.startswith('SEQUENCE:')]
    return core.hash_text('\n'.join(lines))


def load_state(feed_dir):
    path = os.path.join(feed_dir, STATE_FILE)
    if not os.path.exists(path):
        return {'app': 'pencilled-in-feed', 'version': 1, 'calendars': {}}
    with open(path, encoding='utf-8') as f:
        st = json.load(f)
    if st.get('app') != 'pencilled-in-feed':
        raise ValueError('%s is not a Pencilled in feed state file.' % path)
    st.setdefault('calendars', {})
    return st


def save_state(feed_dir, st):
    path = os.path.join(feed_dir, STATE_FILE)
    tmp = path + '.tmp'
    write_text(tmp, json_stringify(st, 1) + '\n')
    os.replace(tmp, path)


def _keyed(events):
    """Events by key within one calendar, numbering repeats as diff_events does."""
    out = {}
    for e in events:
        k, n = e['key'], 1
        while k in out:
            n += 1
            k = '%s#%d' % (e['key'], n)
        out[k] = e
    return out


def publish(paths, feed_dir, today, tz='Europe/London', region='england-wales', alarm=60, prefix=''):
    """Bring the feed folder up to date with the schedules in `paths`.

    Returns {'calendars': [(name, file, counts)], 'changes': text, 'missing': [...], 'built': ...}.
    """
    st = session.new_state(today)
    st['settings'].update({'tz': tz, 'region': region, 'alarm': alarm, 'titlePrefix': prefix or ''})
    missing = add_files(st, paths)
    # a file that could not be read would look as if all its entries had gone, and cancel them for everyone
    bad = unreadable(st, missing)
    if bad:
        return {'refused': bad, 'missing': missing, 'state': st, 'calendars': [], 'changes': '', 'built': None, 'summaries': {}}
    os.makedirs(feed_dir, exist_ok=True)
    built = session.build(st)
    fs = load_state(feed_dir)
    now = noon_utc(today)
    opts = {'tz': tz, 'now': now, 'alarm': alarm, 'titlePrefix': prefix or '', 'describeSource': True, 'series': ''}
    live = [e for e in built['events'] if e.get('status') != 'CANCELLED']
    by_cal = {}
    for e in live:
        by_cal.setdefault(e['calendar'], []).append(e)
    names = list(fs['calendars'])
    names += [n for n in by_cal if n not in fs['calendars']]
    taken = {c['file'][:-4] for c in fs['calendars'].values() if c.get('file')}
    new_stems = unique_names([n for n in names if n not in fs['calendars']], taken=taken | {'feed-state', 'changes'})
    # what the feed said last time, for the change messages
    old_live = []
    for n in names:
        for k, ent in (fs['calendars'].get(n) or {}).get('events', {}).items():
            if ent.get('state') == 'live':
                ev = dict(ent['event'])
                ev['id'] = 'feed:' + k
                ev.setdefault('status', 'CONFIRMED')
                old_live.append(ev)
    diff = changes.diff_events(old_live, live)
    report = []
    for n in names:
        cal_state = fs['calendars'].get(n) or {'file': new_stems[n] + '.ics', 'events': {}}
        old = cal_state['events']
        new = _keyed(by_cal.get(n, []))
        counts = {'new': 0, 'changed': 0, 'unchanged': 0, 'cancelled': 0, 'dropped': 0}
        entries = {}
        seq_of = {}
        for k, e in new.items():
            h = content_hash(e, opts)
            prev = old.get(k)
            if prev is None:
                seq = e.get('seq') or 0
                counts['new'] += 1
            elif prev.get('state') == 'live' and prev.get('hash') == h:
                seq = prev['seq']
                counts['unchanged'] += 1
            else:
                seq = max(prev['seq'] + 1, e.get('seq') or 0)
                counts['changed'] += 1
            uid = prev['uid'] if prev else output.uid_for(e, opts['series'])
            entries[k] = {'uid': uid, 'seq': seq, 'hash': h, 'state': 'live', 'event': _snapshot(e)}
            seq_of[id(e)] = seq
        cancelled = []
        for k, prev in old.items():
            if k in new:
                continue
            ev = dict(prev['event'])
            if today > ev.get('endDay', ev['day']) + KEEP_CANCELLED_DAYS:
                counts['dropped'] += 1
                continue
            if prev.get('state') == 'live':
                ent = dict(prev, seq=prev['seq'] + 1, state='cancelled', cancelledOn=core.iso_date(today))
                counts['cancelled'] += 1
            else:
                ent = prev
            entries[k] = ent
            ev['id'] = 'feed:' + k
            ev['_seq'] = ent['seq']
            ev['_uid'] = ent['uid']
            cancelled.append(ev)
        evs = list(new.values())
        # every entry keeps the UID it was first published with
        uids = {e['id']: entries[k]['uid'] for k, e in new.items()}
        uids.update({ev['id']: ev['_uid'] for ev in cancelled})
        text = output.to_ics(evs, dict(opts, name=n, cancelled=cancelled, uidOverride=uids,
                                       seqFor=lambda e: e['_seq'] if '_seq' in e else seq_of.get(id(e), 0)))
        write_text(os.path.join(feed_dir, cal_state['file']), text)
        fs['calendars'][n] = {'file': cal_state['file'], 'events': entries}
        report.append((n, cal_state['file'], counts))
    fs['updated'] = core.iso_date(today)
    fs['tz'] = tz
    save_state(feed_dir, fs)
    msgs = []
    for n in names:
        d = diff['calendars'].get(n)
        if d:
            m = changes.change_message(n, d)
            if m:
                msgs.append('To ' + n + '\n\n' + m.replace(ATTACHED_LINE, FEED_LINE))
    text = ('\n\n' + '-' * 60 + '\n\n').join(msgs) + '\n' if msgs else 'No changes since the last run.\n'
    write_text(os.path.join(feed_dir, 'changes.txt'), text)
    summaries = {c['name']: describe_calendar(c) for c in built['calendars']}
    return {'calendars': report, 'changes': text, 'missing': missing, 'built': built, 'state': st, 'summaries': summaries}
