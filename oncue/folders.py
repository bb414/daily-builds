"""Whole folders: matching subtitles to films, syncing a season at a time,
and watching a downloads folder for new subtitle files."""

import os
import re

from . import disk, media, report
from . import model as M
from .compat import rnd

_EPISODE = re.compile(r'(?<![A-Za-z0-9])[Ss](\d{1,2})[ ._-]?[Ee](\d{1,3})(?!\d)|(?<!\d)(\d{1,2})[xX](\d{2,3})(?!\d)')


def normalise(text):
    """Lower case, with every run of other characters as one space."""
    return ' '.join(re.findall(r'[^\W_]+', text.lower()))


def episode_code(name):
    """(season, episode, title before the code) from 'S01E02' or '1x02' in a name, or None."""
    m = _EPISODE.search(name)
    if not m:
        return None
    season, episode = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return int(season), int(episode), normalise(name[:m.start()])


def title_of(path):
    """A file's name without extension or language suffix, for comparing."""
    name = os.path.basename(path)
    base = disk.name_for(name, 'srt')[:-4] if disk.is_subtitle_name(name) else os.path.splitext(name)[0]
    return normalise(base)


def _only(candidates, folder):
    if len(candidates) == 1:
        return candidates[0]
    here = [f for f in candidates if os.path.dirname(f) == folder]
    return here[0] if len(here) == 1 else None


def match_film(sub, films):
    """The film a subtitle file belongs to, by episode code or by name.
    Returns (film, '') or (None, the reason none was chosen)."""
    folder, code = os.path.dirname(sub), episode_code(os.path.basename(sub))
    if code:
        label = 'S%02dE%02d' % code[:2]
        same = [f for f in films if (episode_code(os.path.basename(f)) or (None, None))[:2] == code[:2]]
        titled = [f for f in same if code[2] and (episode_code(os.path.basename(f))[2].startswith(code[2])
                                                   or code[2].startswith(episode_code(os.path.basename(f))[2]))]
        pick = _only(titled or same, folder)
        if pick:
            return pick, ''
        if not same:
            return None, 'no film with episode ' + label + ' was found'
        return None, 'several films have episode ' + label + ' (' + ', '.join(os.path.basename(f) for f in same) + '); rename one so it says which'
    title = title_of(sub)
    same = [f for f in films if title_of(f) == title]
    pick = _only(same, folder)
    if pick:
        return pick, ''
    if not same:
        return None, 'no film has the same name, and the name has no episode number (such as S01E02 or 1x02)'
    return None, 'several films have the same name (' + ', '.join(os.path.basename(f) for f in same) + ')'


def percent(share):
    return rnd(share * 100)


def find_files(folder):
    """(films, subtitle files) anywhere under a folder, hidden ones left out."""
    films, subs = [], []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for f in sorted(files):
            if f.startswith('.'):
                continue
            path = os.path.join(root, f)
            if media.is_media_name(f):
                films.append(path)
            elif disk.is_subtitle_name(f):
                subs.append(path)
    return films, subs


_TAGS = 'synced|fixed|retimed|shifted|unrolled|converted|utf8'
_TAGGED = re.compile(r'^(.+)\.(?:' + _TAGS + r')$', re.I)
# a number this tool adds to a taken name comes after a language code or a
# tag ("film.en-2"), so "Paddington-2" is a film of its own
_NUMBERED = re.compile(r'^(.+\.(?:[a-z]{2,3}(?:[-_][a-z]{2,4})?|' + _TAGS + r'))-\d+$', re.I)


def made_here(path):
    """A subtitle file this tool wrote beside another on an earlier run: its
    name is the other's with a tag this tool adds (film.en.synced.srt,
    film.en-2.srt) and the other is still there. A download that merely has
    "synced" in its name, with nothing beside it, is not one."""
    folder, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    while True:
        m = _NUMBERED.match(stem) or _TAGGED.match(stem)
        if not m:
            return False
        stem = m[1]
        if os.path.exists(os.path.join(folder, stem + ext)):
            return True


def season(folder, lang='auto', fmt='srt', preset='streaming', force=False, report_path=None, ffmpeg='auto', say=print, anyway=False):
    """Sync every subtitle file in a folder tree to its own film's sound.

    Writes '<film base name>.<language>.<ext>' next to each film (never over
    an existing file unless force is set) and, if asked, an HTML report.
    Returns (pairs, unmatched subtitles, unmatched films, rejected).
    """
    def rel(p):
        return os.path.relpath(p, folder)

    films, subs = find_files(folder)
    by_film, unmatched_subs = {}, []
    for sub in subs:
        if made_here(sub):
            unmatched_subs.append((rel(sub), 'made by an earlier run, so left alone'))
            continue
        film, why = match_film(sub, films)
        if film:
            by_film.setdefault(film, []).append(sub)
        else:
            unmatched_subs.append((rel(sub), why))
    unmatched_films = [(rel(f), 'no subtitle file matched it') for f in films if f not in by_film]
    pairs, rejected, taken = [], [], set()
    for film in sorted(by_film):
        try:
            activity, trouble = media.speech_activity_of(film, ffmpeg), ''
        except media.MediaError as e:
            activity, trouble = None, str(e)
        entries = []
        for sub in by_film[film]:
            row = {'film': rel(film), 'subs': rel(sub)}
            pairs.append(row)
            docs, bad = disk.read_path(sub)
            if not docs:
                rejected.extend(bad)
                row.update(status='not read: ' + bad[0][1], failed=True)
                say(_season_line(row))
                continue
            doc = docs[0]
            code = disk.lang_code(doc) if lang == 'auto' else lang
            row['lang'] = (doc['lang'].get('name') or code) if lang == 'auto' else code
            name = M.output_name(doc['name'], fmt, {'lang': code, 'videoName': os.path.basename(film)})
            entries.append((row, sub, doc, code, os.path.join(os.path.dirname(film), name)))
        for row, sub, doc, code, target in entries:
            others = [s for (_, s, _, _, t) in entries if t == target and s != sub]
            if others and os.path.exists(target) and disk.same_file(target, sub):
                # most likely saved by an earlier run from the other file
                row['status'] = 'already named for its film; left alone, as ' + rel(others[0]) + ' gives the same name'
            else:
                _season_pair(row, film, sub, doc, code, target, activity, trouble, fmt, preset, force, taken, rel, anyway)
            say(_season_line(row))
    for name, why in unmatched_subs + unmatched_films:
        say(name + ': not matched: ' + why + '.')
    if report_path:
        with open(report_path, 'w', encoding='utf-8') as fh:
            fh.write(report.season_report(folder, pairs, unmatched_subs, unmatched_films, rejected, preset))
    return pairs, unmatched_subs, unmatched_films, rejected


def best_timing(cues, activity, parts='auto'):
    """The global sync, then part-by-part sync when it clearly fits better
    (parts='auto'), always ('on') or never ('off'). Returns the sync result,
    the moved lines and the parts result (None when one shift is used)."""
    res = M.find_sync(cues, activity)
    if not res['ok']:
        return res, None, None
    split = None if parts == 'off' else M.find_sync_parts(cues, activity, {'base': res})
    if split and (len(split['parts']) < 2 or (parts == 'auto' and not split['better'])):
        split = None
    if split:
        return res, M.apply_parts(cues, split), split
    return res, M.apply_linear(cues, res['a'], res['b']), None


def describe_timing(res, split, cues):
    """One sentence for the command line and the report."""
    if split:
        return 'in ' + str(len(split['parts'])) + ' parts (made for a different cut): ' + '; '.join(p['text'] for p in M.describe_parts(split, cues)) + '.'
    return M.describe_sync(res, cues)


def _season_pair(row, film, sub, doc, code, target, activity, trouble, fmt, preset, force, taken, rel, anyway=False):
    if trouble:
        row.update(status=trouble, failed=True)
        return
    res, cues, split = best_timing(doc['cues'], activity)
    if not res['ok']:
        row.update(status=res['why'], failed=True)
        return
    row.update(describe=describe_timing(res, split, doc['cues']), fps=res['fps']['label'] if res['fps'] else '',
               confidence=res['confidence'], before=percent(res['agreementBefore']),
               after=percent(M.agreement(activity['frames'], cues, 1, 0) if split else res['agreementAfter']))
    row['counts'] = M.check_cues(cues, preset, {'lang': code, 'mediaEnd': activity['durationMs']})['counts']
    if res['confidence'] == 'low':
        if not anyway:
            # nothing written, so the name stays free for a file that does match
            row.update(status='no clear match, so nothing was written: is it the right film? (--anyway saves the closest fit)', failed=True)
            return
        row['status'] = 'low confidence: check it by ear'
    while target in taken:
        target = re.sub(r'(\.[^.]+)$', r'-2\1', target)
    taken.add(target)
    if os.path.exists(target) and disk.same_file(target, sub) and not force:
        # already named for its film: the original stays, the synced copy sits beside it
        target = disk.tagged(target, 'synced')
        row['status'] = (row.get('status', '') + '; ' if row.get('status') else '') + 'the original was left as it is (use --force to rewrite it in place)'
    try:
        disk.write_text(target, disk.render(doc, cues, fmt), 'utf-8', force)
        row['written'] = rel(target)
    except disk.Exists:
        row['status'] = os.path.basename(target) + ' already exists (use --force to replace it)'


def _season_line(row):
    head = row['subs'] + ' with ' + row['film'] + ': '
    if not row.get('describe'):
        return head + row.get('status', 'not synced') + '.'
    text = head + row['describe'].rstrip('.') + ' (' + row['confidence'] + ' confidence)'
    if row.get('written'):
        text += '; saved as ' + row['written']
    if row.get('status'):
        text += '; ' + row['status']
    return text + '.'


class Watcher:
    """Looks for new subtitle files in one folder each time poll() is called.

    A file is handled once it has stopped growing (the same size and time on
    two looks in a row). Files already there when watching starts, and files
    the watcher writes itself, are left alone.
    """

    def __init__(self, folder, force=False, ffmpeg='auto'):
        self.folder, self.force, self.ffmpeg = folder, force, ffmpeg
        self.seen, self.pending, self.written, self.sound = self._look(), {}, set(), {}

    def _look(self):
        found = {}
        for name in os.listdir(self.folder):
            path = os.path.join(self.folder, name)
            if not name.startswith('.') and os.path.isfile(path) and (disk.is_subtitle_name(name) or name.lower().endswith('.zip')):
                st = os.stat(path)
                found[path] = (st.st_size, st.st_mtime_ns)
        return found

    def poll(self):
        """Handle whatever has finished arriving; returns one line per file."""
        lines = []
        for path, signature in sorted(self._look().items()):
            if path in self.written or self.seen.get(path) == signature:
                continue
            if self.pending.get(path) == signature:
                del self.pending[path]
                self.seen[path] = signature
                lines.extend(self.handle(path))
            else:
                self.pending[path] = signature
        return lines

    def _films(self):
        return sorted(os.path.join(self.folder, n) for n in os.listdir(self.folder) if media.is_media_name(n) and not n.startswith('.'))

    def _activity(self, film):
        st = os.stat(film)
        key = (film, st.st_size, st.st_mtime_ns)
        if key not in self.sound:
            self.sound[key] = media.speech_activity_of(film, self.ffmpeg)
        return self.sound[key]

    def _save(self, doc, cues, path, fmt):
        if os.path.exists(path) and (not self.force or disk.same_file(path, doc['path'])):
            raise disk.Exists(path)
        disk.write_text(path, disk.render(doc, cues, fmt), 'utf-8', True)
        self.written.add(path)
        return os.path.basename(path)

    def handle(self, path):
        docs, rejected = disk.read_path(path)
        lines = [label + ': not read. ' + why for label, why in rejected]
        for doc in docs:
            lines.append(doc['label'] + ': ' + self._handle_doc(doc))
        return lines

    def _handle_doc(self, doc):
        enc = doc['encoding'].get('encoding')
        garbled = any(w['kind'] == 'mojibake' for w in doc['warnings'])
        old = enc in M.CODEPAGES
        fmt, code = disk.output_format(doc), disk.lang_code(doc)
        letters = ('letters read as ' + doc['encoding']['label'] + ' and saved as UTF-8' if old
                   else ('garbled letters turned back' if garbled else ''))
        film, _ = match_film(doc['path'] if 'member' not in doc else os.path.join(self.folder, doc['name']), self._films())
        notes = []
        if film:
            try:
                res, cues, _ = best_timing(doc['cues'], self._activity(film))
            except media.MediaError as e:
                res, cues = {'ok': False, 'why': str(e)}, None
            if res['ok'] and res['confidence'] == 'low':
                res = {'ok': False, 'why': 'no clear match between the lines and its talking'}
            if res['ok']:
                target = os.path.join(self.folder, M.output_name(doc['name'], fmt, {'lang': code, 'videoName': os.path.basename(film)}))
                if os.path.exists(target) and disk.same_file(target, doc['path']):
                    target = disk.tagged(target, 'synced')
                try:
                    saved = self._save(doc, cues, target, fmt)
                except disk.Exists:
                    return 'synced to ' + os.path.basename(film) + ', but ' + os.path.basename(target) + ' already exists, so nothing was written'
                found = M.describe_sync(res, doc['cues']).rstrip('.')
                done = 'synced to ' + os.path.basename(film) + ': ' + found[0].lower() + found[1:] + ' (' + res['confidence'] + ' confidence)'
                return done + (', ' + letters if letters else '') + '; saved as ' + saved
            notes.append('not synced to ' + os.path.basename(film) + ': ' + res['why'].rstrip('.'))
        if old or garbled or 'member' in doc:
            tag = 'utf8' if 'member' not in doc else None
            target = os.path.join(self.folder, disk.name_for(doc['name'], fmt, code, tag))
            try:
                saved = self._save(doc, doc['cues'], target, fmt)
            except disk.Exists:
                return '; '.join(notes + [os.path.basename(target) + ' already exists, so nothing was written'])
            what = letters or 'taken out of the zip'
            return '; '.join(notes + [what + '; saved as ' + saved])
        return '; '.join(notes + ['already in UTF-8, so left as it is' if notes else 'already in UTF-8 with no film of the same name here, so left as it is'])
