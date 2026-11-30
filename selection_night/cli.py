"""Command-line tool for Selection night.

Run ``python -m selection_night --help`` for the commands:

  pick      pick this week's squads and write the team messages, sheets and calendar
  season    merge season records and report appearances, depth and who is due a game
  check     check a team sheet picked by hand against the same rules as the app
  merge     combine several reply files into one availability CSV
  chase     print the message chasing players who have not replied
  squad     start or extend a squad list from the replies, or proofread one
  change    repair the teams already sent after a drop-out and write the change message
  ahead     look several weeks ahead from a form that asks about more than one date
  fixtures  print the season's fixture list and write it as a calendar
  training  report training attendance from a register and who has stopped coming

Squad lists, replies, season records and team sheets can be CSV or .xlsx; WhatsApp
exports can be the .txt or the .zip the phone makes.
"""

import argparse
import datetime
import os
import re
import shutil
import sys
import textwrap

from . import model as M
from . import report

EXIT_OK = 0
EXIT_CHECK_RED = 1    # check: the hand-picked sheet has a red card
EXIT_PICK_RED = 2     # pick: at least one team has a red card; ahead: a week is short
EXIT_INPUT = 3        # a file is missing or unreadable, no players were found, or an option is wrong

LEVEL_LABELS = {'red': 'RED', 'yellow': 'YELLOW', 'info': 'INFO', 'green': 'GREEN'}
TEAM_WORDS = ['1sts', '2nds', '3rds']


class UserError(Exception):
    """A problem with the user's input: reported in one line, without a stack trace."""


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
REJECTED = re.compile(r'\.(xls|numbers|ods|docx?|pdf)$', re.I)
ZIPPED = re.compile(r'\.(zip|xlsx|xlsm)$', re.I)
XLSX_PARTS = re.compile(r'^xl/(workbook\.xml|_rels/workbook\.xml\.rels|sharedStrings\.xml|styles\.xml|worksheets/[^/]+\.xml)$')
READABLE = ('.csv', '.tsv', '.txt', '.json', '.xlsx', '.xlsm', '.zip')


def read_zip(path, data, notes=None):
    """An .xlsx workbook (first visible sheet with data, as CSV) or a zipped chat export (the chat),
    read as the app reads them."""
    import io
    import zipfile
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = [i.filename for i in zf.infolist() if not i.filename.endswith('/')]

        def text_of(name):
            return zf.read(name).decode('utf-8-sig', errors='replace')
        if 'xl/workbook.xml' in names:
            x = M.xlsx_to_rows({n: text_of(n) for n in names if XLSX_PARTS.match(n)})
            if x['error']:
                raise UserError('"%s": %s' % (path, x['error']))
            if notes is not None:
                notes.append('Read the sheet "%s" of %s.' % (x['sheetName'], os.path.basename(path)))
            return M.to_csv(x['rows'])
        chat = M.chat_entry(names)
        if not chat:
            raise UserError('"%s" has no chat (.txt) or spreadsheet inside.' % path)
        if notes is not None:
            notes.append('Read %s from %s.' % (chat, os.path.basename(path)))
        return text_of(chat)
    except zipfile.BadZipFile:
        raise UserError('"%s" does not look like a .zip file (no directory found).' % path)
    except (RuntimeError, NotImplementedError, zipfile.LargeZipFile, OSError) as e:
        raise UserError('"%s" is compressed or protected in a way this tool cannot read (%s). Unzip it and use the file inside.' % (path, e))


def read_text(path, what, notes=None):
    """Reads an input file the way the app does: text as UTF-8 (BOM removed), an .xlsx as CSV of
    its first visible sheet with data, and a zipped WhatsApp export as its chat. Clear errors otherwise,
    including for an empty file."""
    text = _read_text(path, what, notes)
    if not text.strip():
        raise UserError('The %s file "%s" is empty, so there is nothing to read.' % (what, path))
    return text


def _read_text(path, what, notes=None):
    if not os.path.exists(path):
        raise UserError('Cannot find the %s file "%s".' % (what, path))
    if os.path.isdir(path):
        raise UserError('"%s" is a folder, not a %s file.' % (path, what))
    if REJECTED.search(path):
        raise UserError('"%s": this tool reads .xlsx, .csv, .txt, .json and .zip files. Save the file as .xlsx or CSV and try again.' % path)
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError as e:
        raise UserError('Cannot read the %s file "%s": %s.' % (what, path, e.strerror or e))
    if ZIPPED.search(path) or data[:4] == b'PK\x03\x04':
        return read_zip(path, data, notes)
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16')
    if b'\x00' in data[:4096]:
        raise UserError('"%s" is not a text file. Use a CSV, an .xlsx, a WhatsApp chat export (.txt or .zip) or a saved project (.json).' % path)
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252', errors='replace')


def _well_formed(text):
    """Lone UTF-16 halves (from slicing as JavaScript does) become U+FFFD, as a browser download would."""
    return re.sub('[\ud800-\udfff]', '\ufffd', text)


def write_text(path, text):
    """Writes a text file; a CSV starts with a UTF-8 byte order mark so Excel shows accented names correctly."""
    try:
        with open(path, 'w', encoding='utf-8-sig' if path.lower().endswith('.csv') else 'utf-8', newline='') as f:
            f.write(_well_formed(text))
    except OSError as e:
        raise UserError('Cannot write "%s": %s.' % (path, e.strerror or e))


def make_dir(path):
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        raise UserError('Cannot create the folder "%s": %s.' % (path, e.strerror or e))
    return path


def expand_inputs(paths, exts=READABLE):
    """Files as given, and the matching files inside any folders (sorted by name)."""
    out = []
    for path in paths:
        if os.path.isdir(path):
            names = sorted(n for n in os.listdir(path) if not n.startswith('.') and n.lower().endswith(exts))
            if not names:
                raise UserError('The folder "%s" has no %s files in it.' % (path, ', '.join(exts)))
            out.extend(os.path.join(path, n) for n in names)
        else:
            out.append(path)
    return out


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
class Out:
    to_stderr = False  # merge sends its summary to standard error when the CSV goes to standard output

    @classmethod
    def line(cls, text=''):
        print(text, file=sys.stderr if cls.to_stderr else sys.stdout)


def say(text=''):
    Out.line(text)


def width():
    return max(60, min(100, shutil.get_terminal_size((100, 24)).columns))


def wrap(text, indent=2, hang=None):
    hang = indent if hang is None else hang
    return textwrap.fill(text, width(), initial_indent=' ' * indent, subsequent_indent=' ' * hang, break_on_hyphens=False)


def say_card(card, indent=2):
    """One referee's card: RED, YELLOW, INFO or GREEN, then the title and text, wrapped under each other."""
    label = LEVEL_LABELS.get(card['level'], card['level'].upper())
    say(textwrap.fill(card['title'] + ': ' + card['text'], width(), initial_indent=' ' * indent + '%-8s' % label,
                      subsequent_indent=' ' * (indent + 8), break_on_hyphens=False))


def say_bullet(text, indent=2):
    say(textwrap.fill(text, width(), initial_indent=' ' * indent + '- ', subsequent_indent=' ' * (indent + 2), break_on_hyphens=False))


def table(rows, indent=2, right=()):
    """Aligned columns; the last column is free to run on."""
    if not rows:
        return
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]) - 1)]
    for r in rows:
        cells = [(str(c).rjust(widths[i]) if i in right else str(c).ljust(widths[i])) for i, c in enumerate(r[:-1])]
        start = ' ' * indent + '  '.join(cells + [''])
        room = width() - len(start)
        last = str(r[-1])
        if room >= 30 and len(last) > room:
            say(textwrap.fill(last, width(), initial_indent=start, subsequent_indent=' ' * len(start), break_on_hyphens=False))
        else:
            say((start + last).rstrip())


def heading(text):
    say()
    say(text)


# ---------------------------------------------------------------------------
# Reading the inputs
# ---------------------------------------------------------------------------
def parse_columns(spec):
    """--columns "positions=Plays,fr=Scrum trained?": {field: header}, with the fields named as in SQUAD_FIELDS."""
    fields = [f for f, _ in M.SQUAD_FIELDS]
    out = {}
    for part in [x.strip() for x in spec.split(',') if x.strip()]:
        field, sep, header = part.partition('=')
        field, header = field.strip().lower(), header.strip()
        if not sep or not field or not header:
            raise UserError('Each part of --columns needs a field and a header, as in "positions=Plays" (not "%s").' % part)
        if field not in fields:
            raise UserError('"%s" in --columns is not a squad field. Use one of: %s.' % (field, ', '.join(fields)))
        out[field] = header
    if not out:
        raise UserError('--columns needs at least one field, as in --columns "positions=Plays,fr=Scrum trained?".')
    return out


def _header_matches(cell, header):
    a, b = M.js_trim(M.js_string(cell)).lower(), header.lower()
    return a == b or (M.norm(cell) != '' and M.norm(cell) == M.norm(header))


def squad_columns(text, spec, path):
    """The column map for read_squad with --columns: the usual guesses, with the named headers in their place."""
    wanted = parse_columns(spec)
    rows = M.parse_csv(text)
    auto = M.find_columns(rows, M.SQUAD_COLUMNS)
    order = ([auto['headerRow']] if auto else []) + [r for r in range(min(len(rows), 20)) if not auto or r != auto['headerRow']]
    for hr in order:
        found = {}
        for field, header in wanted.items():
            col = next((c for c, cell in enumerate(rows[hr]) if _header_matches(cell, header)), None)
            if col is None:
                break
            found[field] = col
        else:
            if auto and auto['headerRow'] == hr:
                mp = dict(auto['map'])
            else:
                guess = M.find_columns([rows[hr]], M.SQUAD_COLUMNS)
                mp = dict(guess['map']) if guess else {}
            for field, col in found.items():
                for other in [k for k, v in mp.items() if v == col and k != field]:
                    del mp[other]
                mp[field] = col
            if mp.get('name') is None and mp.get('first') is None:
                raise UserError('"%s" has no column the tool reads as the player\'s name; add one to --columns, as in "name=Player".' % path)
            return {'map': mp, 'headerRow': hr}
    header_row = rows[auto['headerRow']] if auto else next((r for r in rows if any(r)), [])
    missing = [h for f, h in wanted.items() if not any(_header_matches(c, h) for c in header_row)]
    raise UserError('Could not find a column headed %s in "%s" (--columns). Its columns are: %s.'
                    % (M.list_text(['"%s"' % h for h in missing]), path, ', '.join(c for c in header_row if c) or 'none'))


def load_squad(path, fmt_id, notes=None, columns=None):
    """The squad list: (text, squad). With --columns, squad['squadColumns'] holds the map to save with the project."""
    text = read_text(path, 'squad', notes)
    cols = squad_columns(text, columns, path) if columns else None
    squad = M.read_squad(text, {'format': fmt_id, 'columns': cols['map'] if cols else None, 'headerRow': cols['headerRow'] if cols else 0})
    squad['squadColumns'] = cols
    if not squad['players']:
        why = squad['problems'][0]['text'] if squad['problems'] else 'There are no player rows under the header row.'
        raise UserError(('No players found in "%s". ' % path) + why + ('' if columns else ' Name the columns with --columns, as in --columns "name=Player".'))
    warn_squad(squad, fmt_id, path)
    return text, squad


def warn_squad(squad, fmt_id, path):
    """A rugby union squad with no positions or no front-row players has probably had a column missed."""
    if not M.get_format(fmt_id)['frontRowLaw']:
        return
    players = squad['players']
    missing = []
    if not any(p['positions'] for p in players):
        missing.append('no positions')
    if not any(p['fr'] for p in players):
        missing.append('no front-row trained players')
    if not missing:
        return
    unused = squad.get('ignored') or []
    print(textwrap.fill('Warning: %s were found in "%s".%s If a column holds them, name it with --columns, as in --columns "positions=Plays,fr=Scrum trained?".'
                        % (' and '.join(missing), path, (' Columns not used: ' + ', '.join(unused) + '.') if unused else ''), width(), subsequent_indent='  '),
          file=sys.stderr)


REPLY_FILES = ('.txt', '.csv', '.tsv', '.xlsx', '.xlsm', '.zip')
HISTORY_FILES = ('.csv', '.tsv', '.json', '.xlsx', '.xlsm')


def load_sources(paths, fmt_id, notes=None):
    """Reply files (and folders of them) as project sources, labelled as the app labels them."""
    sources, labels = [], set()
    for path in expand_inputs(paths, REPLY_FILES):
        text = read_text(path, 'replies', notes)
        name = os.path.basename(path)
        kind = M.read_replies(text, {'filename': name, 'format': fmt_id})['kind']
        label = 'WhatsApp chat (' + name + ')' if kind == 'whatsapp' else name
        base, k = label, 2
        while label in labels:
            label = '%s (%d)' % (base, k)
            k += 1
        labels.add(label)
        sources.append({'label': label, 'kind': kind, 'filename': name, 'text': text, 'since': None, 'fixtureColumn': None})
    return sources


def read_sources(sources, fmt_id):
    out = []
    for s in sources:
        r = M.read_replies(s['text'], {'kind': s['kind'], 'filename': s['filename'], 'format': fmt_id})
        r['label'] = s['label']
        out.append(r)
    require_replies(sources, out)
    return out


def has_replies(text, r):
    """Whether a reply file gave anything to go on: a chat with messages, or at least one answer that was understood."""
    if not text.strip():
        return False
    if r.get('kind') == 'whatsapp':
        return bool(r.get('messageCount'))
    return any(x.get('status') in ('in', 'out', 'maybe') for x in r.get('replies') or [])


def require_replies(sources, results):
    """Stops with a clear message when none of the reply files could be read, rather than picking from nothing."""
    if not sources or any(has_replies(s['text'], r) for s, r in zip(sources, results)):
        return
    names = M.list_text(['"%s"' % (s.get('filename') or s.get('label')) for s in sources])
    if all(not s['text'].strip() for s in sources):
        why = 'The file is empty.' if len(sources) == 1 else 'The files are empty.'
    else:
        why = next((p['text'] for r in results for p in r.get('problems') or []), '') or 'There are no answers under the header row.'
    raise UserError('No replies could be read from %s. %s' % (names, why))


def load_project(path):
    res = M.read_project(read_text(path, 'project'))
    if 'error' in res:
        raise UserError('"%s": %s' % (path, res['error']))
    return res['project']


def merge_history(history, entries):
    """Later entries replace the same date and team. Team sheets record no availability,
    so a replacement without it keeps the availability already on file."""
    lists = ('available', 'unavailable', 'noReply')
    index = {(h.get('date'), h.get('team') or ''): i for i, h in enumerate(history)}
    for e in entries:
        key = (e.get('date'), e.get('team') or '')
        if key in index:
            old = history[index[key]]
            if not any(e.get(k) for k in lists) and any(old.get(k) for k in lists):
                e = dict(e, **{k: list(old.get(k) or []) for k in lists})
            history[index[key]] = e
        else:
            index[key] = len(history)
            history.append(e)
    history.sort(key=lambda h: M.js_string(h.get('date')))
    return history


def load_history(paths, players):
    """Season records, app team-sheet CSVs or project files, merged in order. Returns (history, notes)."""
    history, notes = [], []
    for path in expand_inputs(paths, HISTORY_FILES):
        text = read_text(path, 'season record')
        name = os.path.basename(path)
        if path.lower().endswith('.json') or text.lstrip().startswith('{'):
            res = M.read_project(text)
            if 'error' in res:
                notes.append('Skipped %s: %s' % (name, res['error']))
                continue
            entries = res['project']['history']
            if not entries:
                notes.append('Skipped %s: the project has no season record yet.' % name)
                continue
        else:
            res = M.read_history(text, players)
            entries = res['history']
            if not entries:
                notes.append('Skipped %s: %s' % (name, res['problems'][0]['text'] if res['problems'] else 'no rows could be read.'))
                continue
            for p in res['problems']:
                notes.append('%s: %s' % (name, p['text']))
        merge_history(history, entries)
    if not history and notes:
        raise UserError('No season record could be read from %s. %s' % (M.list_text(['"%s"' % p for p in paths]), notes[0].split(': ', 1)[-1]))
    return history, notes


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
def parse_teams(text, fmt):
    teams = []
    for part in [p.strip() for p in text.split(',') if p.strip()]:
        label, sep, bench = part.rpartition(':')
        if not sep:
            label, bench = part, ''
        label = label.strip()
        if not label:
            raise UserError('Each team in --teams needs a name, as in "1st XV:8,2nd XV:5".')
        team = {'label': label, 'bench': fmt['defaultBench']}
        if bench.strip():
            if not re.fullmatch(r'\d+', bench.strip()):
                raise UserError('The bench size for %s in --teams must be a whole number, not "%s".' % (label, bench.strip()))
            team['bench'] = int(bench)
            if team['bench'] > fmt['maxBench']:
                raise UserError('%s: %s allows at most %d replacements, not %d.' % (label, fmt['name'], fmt['maxBench'], team['bench']))
        teams.append(team)
    if not teams:
        raise UserError('--teams needs at least one team, as in "1st XV:8,2nd XV:5".')
    return teams


def team_index(text, teams):
    t = M.norm(text)
    if re.fullmatch(r'\d+', t) and 1 <= int(t) <= len(teams):
        return int(t) - 1
    i = M.team_index_of_label(text, teams)
    if 0 <= i < len(teams):
        return i
    raise UserError('"%s" is not one of the teams (%s).' % (text, ', '.join(t['label'] for t in teams)))


def parse_fixture(text, teams):
    """TEAM|DATE|OPPONENT|home or away|KO|MEET|VENUE|MEET AT|NOTES (later fields optional)."""
    parts = [p.strip() for p in text.split('|')]
    parts += [''] * (9 - len(parts))
    if len(parts) > 9:
        raise UserError('Too many | in --fixture "%s".' % text)
    ti = team_index(parts[0], teams)
    date = ''
    if parts[1]:
        date = M.parse_date(parts[1], 'dmy')
        if not date:
            raise UserError('Could not read the date "%s" in --fixture (use YYYY-MM-DD or DD/MM/YYYY).' % parts[1])
    home = parts[3].lower()
    home = {'': '', 'h': 'home', 'home': 'home', 'a': 'away', 'away': 'away'}.get(home)
    if home is None:
        raise UserError('Home or away in --fixture must be "home" or "away", not "%s".' % parts[3])

    def time_of(value, words, what):
        value = re.sub(r'^(%s)\s*:?\s*' % words, '', value, flags=re.I)
        if not value:
            return ''
        v = M.parse_time(value)
        if v < 0:
            raise UserError('Could not read the %s time "%s" in --fixture (use HH:MM, as in 14:30).' % (what, value))
        return M.fmt_time(v)
    fx = {'date': date, 'opponent': parts[2], 'home': home, 'ko': time_of(parts[4], 'ko|kick-off|kick off', 'kick-off'),
          'meet': time_of(parts[5], 'meet', 'meet'), 'meetAt': parts[7], 'venue': parts[6], 'notes': parts[8]}
    return ti, fx


def next_saturday(today=None):
    today = today or datetime.date.today()
    return (today + datetime.timedelta(days=(5 - today.weekday()) % 7 or 7)).isoformat()


def iso_date(text, option):
    d = M.parse_date(text, 'dmy')
    if not d:
        raise UserError('Could not read the date "%s" for %s (use YYYY-MM-DD or DD/MM/YYYY).' % (text, option))
    return d


def apply_settings(settings, args):
    if args.format:
        settings['format'] = args.format
    fmt = M.get_format(settings['format'])
    if args.teams:
        settings['teams'] = parse_teams(args.teams, fmt)
    if args.fairness is not None:
        if not 0 <= args.fairness <= 100:
            raise UserError('--fairness must be between 0 (strongest side) and 100 (share the games).')
        settings['fairness'] = args.fairness
    if args.fair_window is not None:
        if args.fair_window < 1:
            raise UserError('--fair-window must be at least 1 weekend.')
        settings['fairWindow'] = args.fair_window
    if args.maybes:
        settings['maybes'] = args.maybes
    if args.fr_priority:
        settings['frPriority'] = args.fr_priority
    if args.no_protect_scrums:
        settings['protectScrums'] = False
    return settings


def describe_conds(conds, fmt, labels=None):
    def team(i):
        if labels and isinstance(i, int) and 0 <= i < len(labels):
            return labels[i]
        return TEAM_WORDS[i] if isinstance(i, int) and 0 <= i < len(TEAM_WORDS) else 'another team'
    bits = []
    if conds.get('bench'):
        bits.append('bench only')
    if conds.get('team') is not None:
        bits.append(('prefers the ' if conds.get('teamSoft') else 'only the ') + team(conds['team']))
    if conds.get('notTeam') is not None:
        bits.append('not the ' + team(conds['notTeam']))
    if conds.get('late'):
        bits.append('late' + (' (' + conds['late'] + ')' if conds['late'] != 'yes' else ''))
    if conds.get('lift'):
        bits.append('needs a lift')
    if conds.get('early'):
        bits.append('leaving early')
    if conds.get('offers'):
        bits.append('offers ' + M.list_text([(M.pos_by_n(fmt, n) or {'name': str(n)})['name'].lower() for n in conds['offers']]))
    if conds.get('injured'):
        bits.append('injured')
    return '; '.join(bits)


def when_text(iso):
    return iso.replace('T', ' ') if iso else ''


# ---------------------------------------------------------------------------
# pick
# ---------------------------------------------------------------------------
def say_replies(r, players):
    av = r['availability']
    by_id = {p['id']: p for p in players}
    heading('Replies')
    table([[s['label'], M.plural(len(s['replies']), 'reply', 'replies')] for s in r['sources']], 2)
    for s in r['sources']:
        for p in s['problems']:
            say(wrap(s['label'] + ': ' + p['text'], 4, 6))
    c = av['counts']
    say('  %d in, %d out, %d maybe, %d unclear, %d no reply' % (c['in'], c['out'], c['maybe'], c['unclear'], c['none']))
    if av['unmatched']:
        heading('Names not matched to the squad list')
        table([[u['name'], u['entry']['source'], u['method'] + (' (' + ', '.join(by_id[i]['name'] for i in u['candidates']) + ')' if u['candidates'] else '')]
               for u in av['unmatched']], 2)
    if av['conflicts']:
        heading('Sources that disagree (the latest reply is used)')
        table([[by_id[c['playerId']]['name'], '; '.join(e['source'] + ': ' + e['status'] for e in c['entries']), 'used ' + c['used']['status']]
               for c in av['conflicts']], 2)


def training_text(training, pid):
    """'trained 2 of 2' or 'no training this week', as the app shows it ('' when the register has no sessions that week)."""
    if not training or not training['week'] or pid not in training['byId']:
        return ''
    tr = training['byId'][pid]
    return 'trained %d of %d' % (tr['week'], tr['weekSessions']) if tr['week'] else 'no training this week'


POLICY_WORDS = {'ignore': 'shown only; add --training-policy prefer or require to count it',
                'prefer': 'preferred: +15 for training this week, -10 without',
                'require': 'required: no train, no play, unless a player is needed to fill the squad'}


def say_training(r, settings):
    """pick and change: one line on the register and the policy, with its notes."""
    training, register = r.get('training'), r.get('register')
    if not training:
        return
    week = training['week']
    say(wrap('Training: %s in the register, %s in the week before the match%s.'
             % (M.plural(len(register['sessions']), 'session'), len(week),
                ' (' + ', '.join(M.fmt_date(d) for d in week) + ')' if week else ', so training does not count this week'), 0, 2))
    say(wrap('Training counts: ' + POLICY_WORDS.get(settings.get('training'), M.js_string(settings.get('training'))) + '.', 2, 4))
    for p in register['problems'][:5]:
        say(wrap(p['text'], 2, 4))
    if len(register['problems']) > 5:
        say('  ... and %d more notes about the register' % (len(register['problems']) - 5))
    if training['unmatched']:
        say(wrap('Not in the squad list: ' + ', '.join(M.js_string(u['name']) for u in training['unmatched']) + '.', 2, 4))


def load_training(state, settings, args, date, notes=None):
    """pick and change: --training and --training-policy, checked before the run."""
    if args.training_policy:
        settings['training'] = args.training_policy
    if args.training:
        state['trainingText'] = read_text(args.training, 'training register', notes)
    if state.get('trainingText'):
        reg = M.read_training(state['trainingText'], {'today': date})
        if not reg['sessions']:
            why = reg['problems'][0]['text'] if reg['problems'] else 'It has no sessions.'
            raise UserError('"%s": %s' % (args.training or 'the training register in the project', why))
    elif settings.get('training') in ('prefer', 'require') and args.training_policy:
        raise UserError('--training-policy %s needs a training register: add --training FILE.' % settings['training'])


def say_team(t, fx, fmt, by_id, training=None):
    named = len([s for s in t['starters'] if s['id']]) + len(t['bench'])
    fr = len([s for s in t['starters'] if s['id'] and by_id[s['id']]['fr']]) + len([b for b in t['bench'] if by_id[b['id']]['fr']])
    title = M.fixture_title(t, fx)
    line = M.fixture_line(fx)
    heading(title + (': ' + line if line else ''))
    say('  %d named (%d starting, %s)%s' % (named, len([s for s in t['starters'] if s['id']]), M.plural(len(t['bench']), 'replacement'),
                                           ', %d front-row trained' % fr if fmt['frontRowLaw'] or fmt.get('minFrontRow') else ''))
    rows = []
    for s in t['starters']:
        p = by_id.get(s['id']) if s['id'] else None
        rows.append([s['n'], (p['name'] + (' (' + p['role'] + ')' if p['role'] else '')) if p else 'TBC', s['pos']['name'],
                     training_text(training, s['id']) if p else ''])
    for b in t['bench']:
        p = by_id[b['id']]
        pos = M.pos_by_n(fmt, b['cover'])
        rows.append([b['n'], p['name'] + (' (' + p['role'] + ')' if p['role'] else ''), 'Replacement' + (' (' + pos['name'].lower() + ')' if pos else ''),
                     training_text(training, b['id'])])
    if not any(r[-1] for r in rows):
        rows = [r[:-1] for r in rows]
    table(rows, 4, right=(0,))
    say('  Checks')
    for c in t['checks']:
        say_card(c, 4)


def cmd_pick(args):
    if args.columns and not args.squad:
        raise UserError('--columns goes with --squad: it says which columns of the squad list hold what.')
    if args.project:
        if args.squad or args.replies:
            raise UserError('Use --project on its own, or --squad with --replies, not both.')
        state = load_project(args.project)
    else:
        if not args.squad:
            raise UserError('Give the squad list with --squad FILE (or a saved project with --project FILE).')
        if not args.replies:
            raise UserError('Give at least one replies file with --replies FILE (a WhatsApp export, form CSV, team-app CSV or list).')
        state = {'club': '', 'settings': M.default_settings(), 'squadText': '', 'sources': [], 'fixtures': [], 'manual': {}, 'matchFixes': {}, 'locks': {}, 'history': []}
    if args.club:
        state['club'] = args.club
    settings = apply_settings(state['settings'], args)
    fmt = M.get_format(settings['format'])
    read_notes = []
    if args.squad:
        text, squad = load_squad(args.squad, settings['format'], read_notes, args.columns)
        state['squadText'], state['squadColumns'] = text, squad['squadColumns']
        state['sources'] = load_sources(args.replies, settings['format'], read_notes)
    cols = state.get('squadColumns')
    use_cols = isinstance(cols, dict) and M.js_truthy(cols.get('map'))
    players = M.read_squad(state['squadText'], {'format': settings['format'], 'columns': cols['map'] if use_cols else None,
                                                'headerRow': cols.get('headerRow') if use_cols else 0})['players']
    if not players:
        raise UserError('No players found in the squad list of "%s".' % args.project)
    fixtures, known, default_date = fill_fixtures(state.get('fixtures'), settings['teams'], args)
    state['fixtures'] = fixtures
    load_training(state, settings, args, fixtures[0]['date'] if fixtures else '', read_notes)
    notes = []
    if args.history:
        extra, notes = load_history(args.history, players)
        state['history'] = merge_history(list(state.get('history') or []), extra)
    r = M.run(state)
    require_replies(state.get('sources') or [], r['sources'])
    players, sel, av = r['squad']['players'], r['selection'], r['availability']
    by_id = {p['id']: p for p in players}

    say('Squad: %s, %s' % (M.plural(len(players), 'player'), fmt['name']))
    for n in read_notes:
        say('  ' + n)
    if not known and not args.date:
        say('Match date: %s (next Saturday; set it with --date or --fixture)' % M.fmt_date(default_date, True))
    if state.get('history'):
        say('Season record: %s' % M.plural(len({h['date'] for h in state['history']}), 'weekend'))
    for n in notes[:8]:
        say(wrap(n, 2, 4))
    if len(notes) > 8:
        say('  ... and %d more notes about the season record' % (len(notes) - 8))
    say_training(r, settings)
    squad_notes = r['squad']['problems']
    if squad_notes:
        heading('Squad list notes')
        for p in squad_notes[:8]:
            say(wrap(p['text'], 2, 4))
        if len(squad_notes) > 8:
            say('  ... and %d more' % (len(squad_notes) - 8))
    say_replies(r, players)
    for t in sel['teams']:
        say_team(t, fixtures[t['index']], fmt, by_id, r.get('training'))
    if sel['decisions']:
        heading('Decisions')
        for d in sel['decisions']:
            say_bullet(d['text'])
    heading('Available but not picked (%d)' % len(sel['spare']))
    if sel['spare']:
        table([[by_id[i]['name'], sel['spareReasons'][i] or 'no reason recorded'] for i in sel['spare']], 2)
    else:
        say('  Nobody: every available player is in a squad.')
    if args.out:
        write_pick_files(args.out, r, state, fixtures)
    reds = [t['label'] for t in sel['teams'] if any(c['level'] == 'red' for c in t['checks'])]
    say()
    if reds:
        say('Red cards for %s.%s' % (M.list_text(reds), '' if args.no_fail else ' (exit code 2; add --no-fail to ignore)'))
        return EXIT_OK if args.no_fail else EXIT_PICK_RED
    say('No red cards.')
    return EXIT_OK


def fill_fixtures(base, teams, args):
    """One fixture per team: those given (project or sent sheet), then --fixture, then --date or next Saturday.
    Returns (fixtures, the dates that were known, the date used where none was)."""
    fixtures = [dict(f) if isinstance(f, dict) else {} for f in (base or [])][:len(teams)]
    while len(fixtures) < len(teams):
        fixtures.append({})
    for text in args.fixture or []:
        ti, fx = parse_fixture(text, teams)
        fixtures[ti] = fx
    known = [f.get('date') for f in fixtures if f.get('date')]
    default_date = iso_date(args.date, '--date') if args.date else (known[0] if known else next_saturday())
    for f in fixtures:
        if not f.get('date'):
            f['date'] = default_date
    return fixtures, known, default_date


def write_pick_files(out_dir, r, state, fixtures, change_text=None):
    """pick: a message per team and chase.txt; change: change-message.txt. Both: the CSV, calendar and printable sheets."""
    make_dir(out_dir)
    players, sel, av = r['squad']['players'], r['selection'], r['availability']
    written = []

    def put(name, text):
        write_text(os.path.join(out_dir, name), text)
        written.append(name)
    if change_text is not None:
        put('change-message.txt', (change_text or 'No changes to the teams sent.') + '\n')
    else:
        last = len(sel['teams']) - 1
        for t in sel['teams']:
            spare = sel['spare'][:2] if t['index'] == last else []
            put(M.slug(t['label']) + '-message.txt', M.team_message(t, sel, players, fixtures[t['index']], {'spare': spare}) + '\n')
    put('team-sheets.csv', M.to_csv(M.selection_rows(sel, players, fixtures, av)))
    events = [e for e in M.fixture_events(sel, players, fixtures) if e['date']]
    if events:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        put('matchday.ics', M.make_ics(events, stamp))
    date = fixtures[0].get('date') if fixtures else ''
    if change_text is None:
        put('chase.txt', M.chase_message(players, av, M.fmt_date(date) if date else '', '') + '\n')
    put('team-sheets.html', report.team_sheets_html(sel, players, fixtures, state.get('club') or ''))
    heading('Wrote %s to %s' % (M.plural(len(written), 'file'), out_dir))
    for name in written:
        say('  ' + name)


# ---------------------------------------------------------------------------
# season
# ---------------------------------------------------------------------------
APPEARANCE_HEADERS = ['Player', 'Usual team', 'Front row', 'Weekends recorded', 'Picked', 'Started', 'Replacement', 'Available, not picked',
                      'Unavailable', 'No reply', 'Available (%)', 'Picked when available (%)', 'Last played', 'Left out in a row',
                      'Most played position', 'Games by team', 'Flag']


def appearance_rows(stats, players, fmt):
    by_id = {p['id']: p for p in players}
    rows = [APPEARANCE_HEADERS]
    for s in stats['players']:
        p = by_id[s['id']]
        rows.append([p['name'], p['team'], 'Yes' if p['fr'] else '', s['weeks'], s['picked'], s['starts'], s['bench'], s['availNotPicked'],
                     s['unavailable'], s['noReply'], s['availRate'], s['pickRate'], s['lastPlayed'], s['streak'],
                     report.most_played(s, fmt), '; '.join('%s %d' % kv for kv in s['byTeam'].items()), s['flag']])
    return rows


def cmd_season(args):
    _, squad = load_squad(args.squad, args.format, None, args.columns)
    players = squad['players']
    fmt = M.get_format(args.format)
    history, notes = load_history(args.inputs, players)
    for n in notes[:12]:
        say(wrap(n, 0, 2))
    if len(notes) > 12:
        say('... and %d more notes' % (len(notes) - 12))
    if not history:
        raise UserError('No season record found in %s.' % ', '.join('"%s"' % p for p in args.inputs))
    stats = M.season_stats(history, players)
    by_id = {p['id']: p for p in players}
    dates = stats['dates']
    if notes:
        say()
    say('Season record: %s, %s to %s, %s' % (M.plural(stats['weekends'], 'weekend'), M.fmt_date(dates[0], True), M.fmt_date(dates[-1], True),
                                            M.plural(len([h for h in history if h.get('team')]), 'team sheet')))
    used = [s for s in stats['players'] if s['picked']]
    say('Players used: %d of %d' % (len(used), len(players)))
    due = [s for s in stats['players'] if s['flag']]
    due.sort(key=lambda s: (s['flag'] != 'due a game', -s['availNotPicked'], s['pickRate'], by_id[s['id']]['name']))
    heading('Players due a game')
    if due:
        rows = [['Player', 'Usual team', 'Picked', 'Left out', 'Picked when available', 'Why']]
        for s in due:
            p = by_id[s['id']]
            rows.append([p['name'], p['team'], s['picked'], s['availNotPicked'], '%d%%' % s['pickRate'], s['flag'][0].upper() + s['flag'][1:]])
        table(rows, 2, right=(2, 3, 4))
    else:
        say('  Nobody: everyone who has been available has had a fair share of games.')
    if args.out:
        make_dir(args.out)
        write_text(os.path.join(args.out, 'season-record.csv'), M.to_csv(M.history_rows(history, players)))
        write_text(os.path.join(args.out, 'appearances.csv'), M.to_csv(appearance_rows(stats, players, fmt)))
        write_text(os.path.join(args.out, 'season-report.html'), report.season_report_html(history, players, fmt['id'], args.club or ''))
        heading('Wrote 3 files to %s' % args.out)
        for name in ('season-record.csv', 'appearances.csv', 'season-report.html'):
            say('  ' + name)
    return EXIT_OK


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------
SHEET_COLUMNS = {'n': ['number', 'no', 'shirt', 'shirt number', 'num', '#'], 'name': ['player', 'name', 'player name'], 'team': ['team', 'xv', 'side', 'squad']}


def read_sheet(text, players, fmt, default_label):
    """A hand-picked sheet: returns ([(label, [(number, player id)])], problems)."""
    rows = M.parse_csv(text)
    cols = M.find_columns(rows, SHEET_COLUMNS)
    if not cols or cols['map'].get('n') is None or cols['map'].get('name') is None:
        raise UserError('The team sheet needs a Number column and a Player column (and, for several teams, a Team column).')
    mp, teams, problems = cols['map'], {}, []
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        get = lambda k: (row[mp[k]] if mp.get(k) is not None and mp[k] < len(row) else '')
        label = get('team') or default_label
        team = teams.setdefault(label, {'numbers': {}, 'ids': {}})
        number = M.js_parse_int(get('n'))
        name = get('name')
        if number != number or number < 1:
            problems.append('Row %d: "%s" is not a shirt number.' % (r + 1, get('n')))
            continue
        if not name or M.norm(name) in ('tbc', 'tba', 'tbd'):
            continue
        mm = M.match_name(name, players)
        if not mm['id']:
            problems.append('Row %d: "%s" is not in the squad list (%s).' % (r + 1, name, mm['method']))
            continue
        if number in team['numbers']:
            problems.append('Row %d: %s has number %d, which is already taken in the %s.' % (r + 1, name, number, label))
            continue
        if mm['id'] in team['ids']:
            problems.append('Row %d: %s is named twice in the %s.' % (r + 1, name, label))
            continue
        team['numbers'][number] = mm['id']
        team['ids'][mm['id']] = number
    out = []
    for label, team in teams.items():
        bench = len([n for n in team['numbers'] if n > fmt['starters']])
        if bench > fmt['maxBench']:
            problems.append('The %s names %d replacements; %s allows at most %d.' % (label, bench, fmt['name'], fmt['maxBench']))
        out.append((label, sorted(team['numbers'].items())))
    return out, problems


def sheet_selection(sheet, players, availability, fmt):
    """Builds the same selection structure pick_teams makes, so the app's checks run unchanged."""
    settings = M.default_settings()
    settings['format'] = fmt['id']
    settings['teams'] = [{'label': label, 'bench': len([n for n, _ in picks if n > fmt['starters']])} for label, picks in sheet]
    by_id = {p['id']: p for p in players}
    avail = availability['avail']
    team_of = {p['id']: M.team_index_of_label(p['team'], settings['teams']) for p in players}
    offers = {pid: a['conds']['offers'] for pid, a in avail.items() if a.get('conds') and a['conds'].get('offers')}
    teams = []
    for ti, (label, picks) in enumerate(sheet):
        ctx = {'fmt': fmt, 'settings': settings, 'deficits': {}, 'teamOf': team_of, 'teamIndex': ti, 'avail': avail, 'offers': offers, 'forStart': True}
        numbers = dict(picks)
        starters = []
        for ps in fmt['positions']:
            pid = numbers.get(ps['n'], '')
            starters.append({'n': ps['n'], 'pos': ps, 'id': pid, 'parts': M.score_parts(by_id[pid], ps['n'], ctx) if pid else None, 'locked': True})
        ctx = dict(ctx, forStart=False)
        bench = []
        for n, pid in picks:
            if n <= fmt['starters']:
                continue
            bv = M.bench_value(by_id[pid], '', ctx)
            bench.append({'id': pid, 'cover': bv['pos'] if bv else 0, 'parts': bv['parts'] if bv else None, 'versatility': bv['versatility'] if bv else 0,
                          'locked': True, 'why': 'locked', 'n': n})
        teams.append({'index': ti, 'label': label, 'benchSize': len(bench), 'benchAsked': len(bench), 'starters': starters, 'bench': bench, 'frCap': 99})
    sel = {'format': fmt['id'], 'teams': teams, 'spare': [], 'decisions': [], 'deficits': {}}
    M.explain_and_check(sel, players, availability, settings, [], {})
    return sel


def cmd_check(args):
    fmt = M.get_format(args.format)
    _, squad = load_squad(args.squad, fmt['id'], None, args.columns)
    players = squad['players']
    sheet, problems = read_sheet(read_text(args.sheet, 'team sheet'), players, fmt, args.team)
    if not any(numbers for _, numbers in sheet):
        raise UserError('No players from the squad list were found on the team sheet "%s"%s' % (args.sheet, ': ' + problems[0] if problems else '.'))
    say('Squad: %s, %s. Sheet: %s.' % (M.plural(len(players), 'player'), fmt['name'], M.list_text(['%s (%d named)' % (label, len(numbers)) for label, numbers in sheet])))
    date = iso_date(args.date, '--date') if args.date else ''
    sources = read_sources(load_sources(args.replies, fmt['id']), fmt['id']) if args.replies else []
    availability = M.build_availability(players, sources, {'date': date})
    if not args.replies:
        # Without replies, assume everyone not on the injury list is available.
        manual = {pid: 'in' for pid, a in availability['avail'].items() if a['status'] == 'none'}
        availability = M.build_availability(players, [], {'date': date, 'manual': manual})
        say('No replies given, so everyone not on the injury list is taken as available.')
    sel = sheet_selection(sheet, players, availability, fmt)
    by_id = {p['id']: p for p in players}
    reds = 0
    for t in sel['teams']:
        named = len([s for s in t['starters'] if s['id']]) + len(t['bench'])
        fr = len([i for i in [s['id'] for s in t['starters'] if s['id']] + [b['id'] for b in t['bench']] if by_id[i]['fr']])
        heading('%s: %d named (%d starting, %s), %d front-row trained' % (t['label'], named, len([s for s in t['starters'] if s['id']]),
                                                                          M.plural(len(t['bench']), 'replacement'), fr))
        for c in t['checks']:
            say_card(c)
        reds += len([c for c in t['checks'] if c['level'] == 'red'])
    if problems:
        heading('Problems with the sheet')
        for p in problems:
            say_card({'level': 'red', 'title': 'Sheet', 'text': p})
        reds += len(problems)
    say()
    if reds:
        say('%s. Fix these before the team goes out.' % M.plural(reds, 'red card'))
        return EXIT_CHECK_RED
    say('No red cards: the sheet is legal.')
    return EXIT_OK


# ---------------------------------------------------------------------------
# merge and chase
# ---------------------------------------------------------------------------
def replies_availability(args):
    fmt = M.get_format(args.format)
    _, squad = load_squad(args.squad, fmt['id'], None, args.columns)
    sources = read_sources(load_sources(args.replies, fmt['id']), fmt['id'])
    date = iso_date(args.date, '--date') if args.date else ''
    return fmt, squad['players'], sources, M.build_availability(squad['players'], sources, {'date': date})


def cmd_merge(args):
    fmt, players, sources, av = replies_availability(args)
    rows = [['Player', 'Reply', 'Source', 'When', 'Message', 'Conditions', 'Matched by']]
    for p in players:
        a = av['avail'][p['id']]
        e = a['entry']
        source = e['source'] if e and a['by'] == 'reply' else ('Squad list (injured)' if a['by'] == 'injury list' else (e['source'] if e else ''))
        rows.append([p['name'], M.status_word(a['status']), source, when_text(e['when']) if e else '', e['text'] if e else '',
                     describe_conds(a['conds'], fmt), e['method'] if e else ''])
    for u in av['unmatched']:
        e = u['entry']
        rows.append([u['name'], M.status_word(e['status'] or 'none'), e['source'], when_text(e['when']), e['text'], describe_conds(e['conds'], fmt),
                     'Not matched: ' + u['method']])
    csv_text = M.to_csv(rows)
    if args.out:
        write_text(args.out, csv_text)
    else:
        sys.stdout.write(_well_formed(csv_text))
        Out.to_stderr = True
    by_id = {p['id']: p for p in players}
    c = av['counts']
    say('Read %s from %s: %d in, %d out, %d maybe, %d unclear, %d no reply.' % (
        M.plural(sum(len(s['replies']) for s in sources), 'reply', 'replies'), M.plural(len(sources), 'file'), c['in'], c['out'], c['maybe'], c['unclear'], c['none']))
    if args.out:
        say('Wrote %s (%s).' % (args.out, M.plural(len(rows) - 1, 'row')))
    heading('Conflicts between sources')
    if av['conflicts']:
        table([[by_id[x['playerId']]['name'], '; '.join('%s said %s' % (e['source'], e['status']) for e in x['entries']), 'using ' + x['used']['status']]
               for x in av['conflicts']], 2)
    else:
        say('  None.')
    heading('Names that could not be matched')
    if av['unmatched']:
        table([[u['name'], u['entry']['source'], u['method'] + (': ' + ', '.join(by_id[i]['name'] for i in u['candidates']) if u['candidates'] else '')]
               for u in av['unmatched']], 2)
    else:
        say('  None.')
    Out.to_stderr = False
    return EXIT_OK


def cmd_chase(args):
    _, players, _, av = replies_availability(args)
    date = iso_date(args.date, '--date') if args.date else ''
    say(M.chase_message(players, av, M.fmt_date(date) if date else '', args.deadline or ''))
    return EXIT_OK


# ---------------------------------------------------------------------------
# change
# ---------------------------------------------------------------------------
SENT_COLUMNS = {'date': ['date', 'match date', 'fixture date'], 'team': ['team', 'xv', 'side', 'squad'], 'opponent': ['opponent', 'opposition', 'v', 'vs', 'against'],
                'home': ['home or away', 'home away', 'h a'], 'n': ['number', 'no', 'shirt', 'shirt number', 'num', '#'], 'name': ['player', 'name', 'player name']}


def read_sent_sheet(text, players, fmt, path):
    """The teams as sent, from a team-sheets CSV: numbers 1 to the starters start, higher ones are replacements,
    teams in the order they appear. Returns (snapshot, fixtures)."""
    rows = M.parse_csv(text)
    cols = M.find_columns(rows, SENT_COLUMNS)
    if not cols or cols['map'].get('n') is None or cols['map'].get('name') is None:
        raise UserError('"%s" needs Number and Player columns: use the team-sheets CSV exported by the app or by pick.' % path)
    mp, teams, problems = cols['map'], {}, []
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue

        def get(k, row=row):
            return row[mp[k]] if mp.get(k) is not None and mp[k] < len(row) else ''
        label = get('team') or 'Team'
        team = teams.setdefault(label, {'starters': [], 'bench': [], 'fixture': {}})
        fx = team['fixture']
        if get('date') and not fx.get('date'):
            fx['date'] = M.parse_date(get('date'), 'dmy')
        if get('opponent') and not fx.get('opponent'):
            fx['opponent'] = get('opponent')
        if get('home') and not fx.get('home'):
            fx['home'] = {'home': 'home', 'away': 'away', 'h': 'home', 'a': 'away'}.get(M.norm(get('home')), '')
        number, name = M.js_parse_int(get('n')), get('name')
        if number != number or number < 1 or not name or M.norm(name) in ('tbc', 'tba'):
            continue
        mm = M.match_name(name, players)
        if not mm['id']:
            problems.append('row %d, "%s" (%s)' % (r + 1, name, mm['method']))
            continue
        (team['starters'] if number <= fmt['starters'] else team['bench']).append({'n': number, 'id': mm['id']})
    if problems:
        raise UserError('Some players in the sent team sheet are not in the squad list: %s.' % '; '.join(problems))
    if not teams:
        raise UserError('No teams found in "%s".' % path)
    snap = {'at': '', 'format': fmt['id'], 'teams': [{'label': label, 'starters': sorted(t['starters'], key=lambda x: x['n']), 'bench': sorted(t['bench'], key=lambda x: x['n'])}
                                                      for label, t in teams.items()]}
    return snap, [t['fixture'] for t in teams.values()]


def cmd_change(args):
    read_notes = []
    text = read_text(args.sent, 'sent team sheet', read_notes)
    if args.sent.lower().endswith('.json') or text.lstrip().startswith('{'):
        res = M.read_project(text)
        if 'error' in res:
            raise UserError('"%s": %s' % (args.sent, res['error']))
        state = res['project']
        if not state.get('sent'):
            raise UserError('"%s" is a project with no teams marked as sent. Mark them as sent in the app, or use the team-sheets CSV of that week.' % args.sent)
        settings = apply_settings(state['settings'], args)
        if args.columns and not args.squad:
            raise UserError('--columns goes with --squad: it says which columns of the squad list hold what.')
        if args.squad:
            text_s, squad = load_squad(args.squad, settings['format'], read_notes, args.columns)
            state['squadText'], state['squadColumns'] = text_s, squad['squadColumns']
        if args.replies:
            state['sources'] = load_sources(args.replies, settings['format'], read_notes)
    else:
        if not args.squad:
            raise UserError('Give the squad list with --squad FILE (or pass a project file as --sent).')
        if not args.replies:
            raise UserError('Give the latest replies with --replies FILE (a WhatsApp export, form or team-app CSV, or a list).')
        settings = M.default_settings()
        if args.format:
            settings['format'] = args.format
        fmt = M.get_format(settings['format'])
        squad_text, squad = load_squad(args.squad, fmt['id'], read_notes, args.columns)
        sent, sheet_fixtures = read_sent_sheet(text, squad['players'], fmt, args.sent)
        settings['teams'] = [{'label': t['label'], 'bench': len(t['bench'])} for t in sent['teams']]
        settings = apply_settings(settings, args)
        state = {'club': '', 'settings': settings, 'squadText': squad_text, 'squadColumns': squad['squadColumns'], 'sources': load_sources(args.replies, fmt['id'], read_notes),
                 'fixtures': sheet_fixtures, 'manual': {}, 'matchFixes': {}, 'locks': {}, 'sent': sent, 'reasons': {}, 'history': []}
    if args.club:
        state['club'] = args.club
    fmt = M.get_format(settings['format'])
    cols = state.get('squadColumns')
    use_cols = isinstance(cols, dict) and M.js_truthy(cols.get('map'))
    players = M.read_squad(state['squadText'], {'format': fmt['id'], 'columns': cols['map'] if use_cols else None,
                                                'headerRow': cols.get('headerRow') if use_cols else 0})['players']
    if not players:
        raise UserError('No players found in the squad list.')
    manual, reasons = dict(state.get('manual') or {}), dict(state.get('reasons') or {})
    for item in args.out_of or []:
        name, _, reason = item.partition(':')
        mm = M.match_name(name.strip(), players, state.get('matchFixes') or {})
        if not mm['id'] or mm['id'] == '__ignore':
            by_id = {p['id']: p for p in players}
            maybe = ', '.join(by_id[i]['name'] for i in mm['candidates'] if i in by_id)
            raise UserError('"%s" in --out-of is not a player in the squad list (%s%s).' % (name.strip(), mm['method'], ': ' + maybe if maybe else ''))
        manual[mm['id']] = 'out'
        if reason.strip():
            reasons[mm['id']] = reason.strip()
    state['manual'], state['reasons'] = manual, reasons
    fixtures, _, _ = fill_fixtures(state.get('fixtures'), settings['teams'], args)
    state['fixtures'] = fixtures
    load_training(state, settings, args, fixtures[0]['date'] if fixtures else '', read_notes)
    notes = []
    if args.history:
        extra, notes = load_history(args.history, players)
        state['history'] = merge_history(list(state.get('history') or []), extra)
    r = M.run(state)
    require_replies(state.get('sources') or [], r['sources'])
    sel, by_id = r['selection'], {p['id']: p for p in r['squad']['players']}
    say('Squad: %s, %s' % (M.plural(len(players), 'player'), fmt['name']))
    for n in read_notes + notes[:8]:
        say('  ' + n)
    say_training(r, settings)
    sent = state['sent']
    say('Sent: ' + ', '.join('%s (%d named)' % (t['label'], len(t['starters']) + len(t['bench'])) for t in sent['teams']))
    if sel.get('withdrawn'):
        say(textwrap.fill('Dropped out since: ' + ', '.join(by_id[i]['name'] + (' (' + M.js_string(reasons[i]) + ')' if reasons.get(i) else '') if i in by_id else i
                                                           for i in sel['withdrawn']) + '.', width(), subsequent_indent='  '))
    message = M.change_message(sel, r['squad']['players'], fixtures, reasons)
    heading('Change message')
    if message:
        for line in message.split('\n'):
            say(('  ' + line).rstrip())
    else:
        say('  No changes: everyone sent is still available, so the teams stand.')
    for t in sel['teams']:
        heading('%s checks' % t['label'])
        for c in t['checks']:
            say_card(c, 2)
    if sel['decisions']:
        heading('Decisions')
        for d in sel['decisions']:
            say_bullet(d['text'])
    if args.out:
        write_pick_files(args.out, r, state, fixtures, change_text=message)
    reds = [t['label'] for t in sel['teams'] if any(c['level'] == 'red' for c in t['checks'])]
    say()
    if reds:
        say('Red cards for %s.%s' % (M.list_text(reds), '' if args.no_fail else ' (exit code 2; add --no-fail to ignore)'))
        return EXIT_OK if args.no_fail else EXIT_PICK_RED
    say('No red cards.')
    return EXIT_OK


# ---------------------------------------------------------------------------
# squad
# ---------------------------------------------------------------------------
def positions_read(p, fmt):
    """'N8 > BF/OF': first choice first, '/' between positions read at the same rank."""
    ranks = {}
    for q in p['positions']:
        code = (M.pos_by_n(fmt, q['n']) or {'code': str(q['n'])})['code']
        if code not in ranks.setdefault(q['rank'], []):  # both locks are 'LK'
            ranks[q['rank']].append(code)
    return ' > '.join('/'.join(ranks[r]) for r in sorted(ranks))


def front_row_read(p):
    if p['frFlag'] is True:
        return 'trained'
    if p['frFlag'] is False:
        return 'not trained'
    return 'yes (front-row position listed)' if p['fr'] else ''


def cmd_squad_check(args, fmt):
    notes = []
    text, squad = load_squad(args.squad, fmt['id'], notes, args.columns)
    cols = squad['columns']
    headers = cols.get('headers') or []
    say('Read %s from %s (%s).' % (M.plural(len(squad['players']), 'player'), os.path.basename(args.squad), fmt['name']))
    for n in notes:
        say('  ' + n)
    used = ', '.join('%s (%s)' % (headers[i] if i < len(headers) else '?', field) for field, i in cols['map'].items() if i is not None)
    say(textwrap.fill('Header row %d; columns used: %s.' % (cols['headerRow'] + 1, used), width(), subsequent_indent='  '))
    if squad['ignored']:
        say(textwrap.fill('Columns not used: ' + ', '.join(squad['ignored']) + '.', width(), subsequent_indent='  '))
    heading('How each row was read (positions: first choice first, "/" for the same rank)')
    rows = [['Row', 'Player', 'Positions', 'Front row', 'Rating', 'Team', 'As written']]
    for p in squad['players']:
        rows.append([p['row'], p['name'] + (' (' + p['role'] + ')' if p['role'] else ''), positions_read(p, fmt) or '-', front_row_read(p) or '-',
                     M.js_string(p['rating']) + ('' if p['ratingGiven'] else ' (default)'), p['team'] or '-', p['posText'] or '-'])
    table(rows, 2, right=(0,))
    fr = [p for p in squad['players'] if p['fr']]
    say()
    say(wrap('Front-row trained: %d (%s).' % (len(fr), ', '.join(p['name'] for p in fr) or 'none'), 0, 2))
    if squad['problems']:
        heading('Worth checking (%d)' % len(squad['problems']))
        for p in squad['problems']:
            say_bullet(p['text'])
    else:
        say('Nothing to check: every row was read cleanly.')
    return EXIT_OK


def cmd_squad(args):
    fmt = M.get_format(args.format)
    if args.check:
        if not args.squad:
            raise UserError('--check needs the squad list: squad --squad FILE --check')
        if args.from_replies:
            raise UserError('Use --check on its own (with --squad), or --from-replies, not both.')
        return cmd_squad_check(args, fmt)
    if not args.from_replies:
        raise UserError('Give reply files with --from-replies FILE ... to start or extend a squad list, or proofread one with --squad FILE --check.')
    notes = []
    if args.columns and not args.squad:
        raise UserError('--columns goes with --squad: it says which columns of the squad list hold what.')
    players = load_squad(args.squad, fmt['id'], notes, args.columns)[1]['players'] if args.squad else []
    sources = read_sources(load_sources(args.from_replies, fmt['id'], notes), fmt['id'])
    av = M.build_availability(players, sources, {})
    # A name that could be more than one squad player is listed for the user, not added.
    ambiguous, seen = [], set()
    for u in av['unmatched']:
        if u['candidates'] and M.norm(u['name']) not in seen:
            seen.add(M.norm(u['name']))
            ambiguous.append(u)
    found = M.names_from_replies([u for u in av['unmatched'] if not u['candidates']])
    out_players, added = list(players), []
    for name in found['names']:
        if not name or any(M.norm(p['name']) == M.norm(name) for p in out_players):
            continue
        p = M.new_player(name)
        out_players.append(p)
        added.append(p)
    if not out_players:
        raise UserError('No names found in the replies, so there is no squad list to write.')
    csv_text = M.squad_to_csv(out_players)
    if args.out:
        write_text(args.out, csv_text)
    else:
        sys.stdout.write(_well_formed(csv_text))
        Out.to_stderr = True
    for n in notes:
        say(n)
    if players:
        say('Kept the %s in %s and added %s from the replies.' % (M.plural(len(players), 'player'), os.path.basename(args.squad), M.plural(len(added), 'name')))
    else:
        say('Started a squad list with %s from the replies.' % M.plural(len(added), 'name'))
    if added:
        say(textwrap.fill('Added: ' + ', '.join(p['name'] for p in added) + '.', width(), initial_indent='  ', subsequent_indent='    '))
        say('  Add their positions (and mark front-row trained players) before picking a team.')
    if args.out:
        say('Wrote %s (%s).' % (args.out, M.plural(len(out_players), 'player')))
    if found['numbers']:
        heading('Replies from numbers not saved as contacts (add these players by hand)')
        first = {}
        for u in av['unmatched']:
            first.setdefault(M.js_trim(u['name'] or ''), u['entry'])
        table([[n, first[n]['source'] if n in first else '', '"%s"' % (first[n]['text'] or '').replace('\n', ' ')[:60] if n in first else ''] for n in found['numbers']], 2)
    if ambiguous:
        by_id = {p['id']: p for p in players}
        heading('Names that could be more than one player (not added)')
        table([[u['name'], ', '.join(by_id[i]['name'] for i in u['candidates'] if i in by_id)] for u in ambiguous], 2)
    Out.to_stderr = False
    return EXIT_OK


# ---------------------------------------------------------------------------
# ahead and fixtures
# ---------------------------------------------------------------------------
VERDICT_LABELS = {'ok': 'OK', 'tight': 'TIGHT', 'short': 'SHORT'}


def load_fixture_list(path, notes=None, today=None):
    """The season's fixture list (dates without a year read as the nearest to today). Returns (fixtures, problems)."""
    fl = M.read_fixture_list(read_text(path, 'fixture list', notes), {'today': today or datetime.date.today().isoformat()})
    if not fl['fixtures']:
        why = fl['problems'][0]['text'] if fl['problems'] else 'There are no fixture rows under the header row.'
        raise UserError('No fixtures found in "%s". %s' % (path, why))
    return fl['fixtures'], fl['problems']


def grid_order(players):
    """The app's grid order: front-row players first, then as in the squad list."""
    return sorted(players, key=lambda p: (not p['fr'], p['row']))


def ahead_grid(players, ahead, weeks):
    """Each player's answer for each week, with an injury shown as out, as the app's grid does."""
    who, _ = M.ahead_who(players, ahead)
    rows = []
    for p in grid_order(players):
        row = who.get(p['id'])
        cells = []
        for wi, w in enumerate(weeks):
            st, conds = M.ahead_status(p, row, wi, w['date'])
            cells.append({'status': st, 'injured': bool(conds.get('injured'))})
        rows.append({'player': p, 'cells': cells, 'note': row.get('note') or '' if row else ''})
    return rows


def weeks_ahead_csv(grid, weeks):
    rows = [['Player', 'Front row', 'Usual team'] + [M.fmt_date(w['date'], True) for w in weeks] + ['Note']]
    for g in grid:
        p = g['player']
        rows.append([p['name'], 'Yes' if p['fr'] else '', p['team']]
                    + ['Out (injured)' if c['injured'] else M.status_word(c['status']) for c in g['cells']] + [g['note']])
    return M.to_csv(rows)


def fixtures_text(week, teams):
    titles = [M.fixture_title(teams[i], f) for i, f in enumerate(week['fixtures']) if f and i < len(teams)]
    return '; '.join(titles)


def say_weeks(res, fmt, teams, fixtures_given):
    rugby = fmt['frontRowLaw'] or bool(fmt.get('minFrontRow'))
    law = fmt['frontRowLaw']
    header = ['Date', 'In', 'Maybe', 'Out', 'No reply', 'Expected', 'Needed'] + (['Front row'] if rugby else []) + (['FR needed'] if law else []) + ['Verdict']
    rows = [header]
    for w in res['weeks']:
        c = w['counts']
        rows.append([M.fmt_date(w['date']), c['in'], c['maybe'], c['out'], c['none'], w['expected'], w['placesWanted']]
                    + ([w['frIn']] if rugby else []) + ([w['frWanted']] if law else []) + [VERDICT_LABELS.get(w['verdict'], w['verdict'])])
    widths = [max(len(str(r[i])) for r in rows) for i in range(len(header))]
    right = set(range(1, len(header) - 1))
    lead = 2 + widths[0] + 2
    for k, r in enumerate(rows):
        cells = [str(v).rjust(widths[i]) if i in right else str(v).ljust(widths[i]) for i, v in enumerate(r)]
        say(('  ' + '  '.join(cells)).rstrip())
        if k == 0:
            continue
        w = res['weeks'][k - 1]
        notes = []
        if fixtures_given:
            notes.append(fixtures_text(w, teams) or 'No fixture in the list')
        notes.append(w['text'])
        if w['counts'].get('unclear'):
            notes.append(M.plural(w['counts']['unclear'], 'answer') + ' could not be read; see the form notes.')
        for n in notes:
            say(wrap(n, lead, lead + 2))
        if k < len(rows) - 1:
            say()


def cmd_ahead(args):
    settings = apply_settings(M.default_settings(), args)
    fmt = M.get_format(settings['format'])
    read_notes = []
    _, squad = load_squad(args.squad, settings['format'], read_notes, args.columns)
    players = squad['players']
    if args.year is not None and not 1900 <= args.year <= 2200:
        raise UserError('--year must be a year such as 2026, not %d.' % args.year)
    today = iso_date(args.today, '--today') if args.today else datetime.date.today().isoformat()
    # With --year the dates are read as before; otherwise each is the nearest to today, leaning to the weeks ahead.
    opts = {'year': args.year, 'format': settings['format']} if args.year else {'today': today, 'format': settings['format']}
    ahead = M.read_ahead(read_text(args.form, 'availability form', read_notes), opts)
    if not ahead['weeks']:
        raise UserError('"%s": %s' % (args.form, ahead['problems'][0]['text']))
    fixture_list, fixture_problems = load_fixture_list(args.fixtures, read_notes, today) if args.fixtures else ([], [])
    history, history_notes = load_history(args.history, players) if args.history else ([], [])
    res = M.ahead_weeks(players, ahead, settings, {'history': history, 'fixtureList': fixture_list})
    weeks, teams = res['weeks'], settings['teams']

    say('Squad: %s, %s' % (M.plural(len(players), 'player'), fmt['name']))
    for n in read_notes:
        say('  ' + n)
    say('Form: %s about %s; %d matched to the squad' % (M.plural(len(ahead['rows']), 'answer'), M.plural(len(weeks), 'date'), res['replied']))
    if args.fixtures:
        say('Fixture list: %s' % M.plural(len(fixture_list), 'fixture'))
    if history:
        say('Season record: %s (for how often non-repliers usually end up available)' % M.plural(len({h['date'] for h in history}), 'weekend'))
    else:
        say('No season record given: half of those who have not replied are expected to be available.')
    say('Teams: ' + ', '.join('%s (%s)' % (t['label'], M.plural(fmt['defaultBench'] if t.get('bench') is None else t['bench'], 'replacement')) for t in teams))
    for n in history_notes[:8]:
        say(wrap(n, 2, 4))
    heading('Weeks ahead')
    say(wrap('Expected: those in plus the share of those not replied who usually play. Needed: places in every squad'
             + (', and the front-row players Law 3.8 asks for.' if fmt['frontRowLaw'] else '.'), 2, 2))
    say()
    say_weeks(res, fmt, teams, bool(args.fixtures))
    if res['unmatched']:
        heading('Names in the form not matched to the squad list (%d)' % len(res['unmatched']))
        by_id = {p['id']: p for p in players}
        for u in res['unmatched']:
            maybe = [by_id[i]['name'] for i in u['candidates'] if i in by_id]
            say_bullet(u['name'] + (' (could be ' + M.list_text(maybe) + ')' if maybe else ''))
    form_notes = ahead['problems'] + fixture_problems
    if form_notes:
        heading('Form and fixture list notes')
        for p in form_notes[:10]:
            say(wrap(p['text'], 2, 4))
        if len(form_notes) > 10:
            say('  ... and %d more' % (len(form_notes) - 10))
    shouts = [M.shout_message(w, settings, players, ahead) for w in weeks if w['verdict'] != 'ok']
    if shouts:
        heading('Shout-outs for the weeks not yet in full')
        for text in shouts:
            say()
            for line in text.split('\n'):
                say(wrap(line, 2, 2))
    if args.out:
        make_dir(args.out)
        grid = ahead_grid(players, ahead, weeks)
        write_text(os.path.join(args.out, 'weeks-ahead.csv'), weeks_ahead_csv(grid, weeks))
        write_text(os.path.join(args.out, 'shout-outs.txt'),
                   ('\n\n'.join(shouts) if shouts else 'No shout-outs needed: every team can be named in full on every date.') + '\n')
        write_text(os.path.join(args.out, 'weeks-ahead.html'),
                   report.weeks_ahead_html(res, grid, settings, ahead['problems'] + fixture_problems, args.club or '', bool(args.fixtures)))
        heading('Wrote 3 files to %s' % args.out)
        for name in ('weeks-ahead.csv', 'shout-outs.txt', 'weeks-ahead.html'):
            say('  ' + name)
    short = [M.fmt_date(w['date']) for w in weeks if w['verdict'] == 'short']
    tight = [M.fmt_date(w['date']) for w in weeks if w['verdict'] == 'tight']
    say()
    if short:
        say('Short: %s cannot be named legally yet.%s' % (M.list_text(short), '' if args.no_fail else ' (exit code 2; add --no-fail to ignore)'))
        return EXIT_OK if args.no_fail else EXIT_PICK_RED
    if tight:
        say('Every team can be named, though %s %s a smaller bench.' % (M.list_text(tight), 'needs' if len(tight) == 1 else 'need'))
    else:
        say('Every team can be named in full on every date.')
    return EXIT_OK


def minutes_text(n):
    if n % 1440 == 0:
        return 'a day' if n == 1440 else M.plural(n // 1440, 'day')
    if n % 60 == 0:
        return 'an hour' if n == 60 else M.plural(n // 60, 'hour')
    return M.plural(n, 'minute')


def cmd_fixtures(args):
    notes = []
    fixture_list, problems = load_fixture_list(args.fixtures, notes, iso_date(args.today, '--today') if args.today else None)
    for name, value in (('--meet-home', args.meet_home), ('--meet-away', args.meet_away), ('--alarm', args.alarm)):
        if value < 0:
            raise UserError('%s must be 0 or more minutes, not %d.' % (name, value))
    teams = []
    for f in fixture_list:
        if f['team'] and f['team'] not in teams:
            teams.append(f['team'])
    chosen = [f for f in fixture_list if not args.team or M.norm(f['team']) == M.norm(args.team)]
    if not chosen:
        raise UserError('No fixtures for "%s" in "%s"%s.' % (args.team, args.fixtures, ' (teams in the list: ' + ', '.join(teams) + ')' if teams else ''))
    events = M.season_events(fixture_list, {'team': args.team, 'club': args.club, 'meetHome': args.meet_home, 'meetAway': args.meet_away, 'alarm': args.alarm})
    for n in notes:
        say(n)
    say('Fixture list: %s, %s to %s%s' % (M.plural(len(chosen), 'fixture'), M.fmt_date(chosen[0]['date'], True), M.fmt_date(chosen[-1]['date'], True),
                                         ' (' + chosen[0]['team'] + ')' if args.team else ''))
    rows = [['Date', 'Fixture', 'KO', 'Meet', 'Competition', 'Venue']]
    for f, ev in zip(chosen, events):
        meet = M.fmt_time(ev['start']) if isinstance(ev['start'], int) and ev['start'] >= 0 else ''
        rows.append([M.fmt_date(f['date'], True), M.fixture_title({'label': f['team'] or 'Match'}, f), f['ko'] or 'TBC', meet, f['competition'], f['venue']])
    heading('Fixtures')
    table(rows, 2)
    if problems:
        heading('Fixture list notes')
        for p in problems[:10]:
            say(wrap(p['text'], 2, 4))
        if len(problems) > 10:
            say('  ... and %d more' % (len(problems) - 10))
    say()
    if args.out:
        folder = os.path.dirname(args.out)
        if folder:
            make_dir(folder)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        write_text(args.out, M.make_ics(events, stamp))
        say('Wrote %s to %s (meet %d minutes before home kick-offs and %d before away ones, unless the list gives a meet time%s).'
            % (M.plural(len(events), 'match', 'matches'), args.out, args.meet_home, args.meet_away,
               '; a reminder ' + minutes_text(args.alarm) + ' before' if args.alarm else ''))
    else:
        say('Add --out season.ics to write the season calendar.')
    return EXIT_OK


# ---------------------------------------------------------------------------
# training
# ---------------------------------------------------------------------------
TRAINING_HEADERS = ['Player', 'Usual team', 'Trained this week', 'Sessions this week', 'Trained in the last 4 weeks', 'Sessions in the last 4 weeks',
                    'Last trained', '1 week back', '2 weeks back', '3 weeks back', '4 weeks back', 'Flag']


def week_back(d, day):
    """1 for a session in the seven days before the day, 2 for the seven before that, and so on (0 if not before it)."""
    gap = M.days_between(d, day)
    return (gap + 6) // 7 if gap == gap and gap > 0 else 0


def training_weeks(players, register, day, stats):
    """Sessions attended by each player in each of the four weeks before the day."""
    by_week = {p['id']: [set(), set(), set(), set()] for p in players}
    held = [set(), set(), set(), set()]
    for d in register['sessions']:
        k = week_back(d, day)
        if 1 <= k <= 4:
            held[k - 1].add(d)
    cache = {}
    for m in register['marks']:
        if m['name'] not in cache:
            cache[m['name']] = M.match_name(m['name'], players, {})['id']
        pid = cache[m['name']]
        k = week_back(m['date'], day)
        if m['present'] and pid in by_week and 1 <= k <= 4:
            by_week[pid][k - 1].add(m['date'])
    return by_week, held


def cmd_training(args):
    notes = []
    _, squad = load_squad(args.squad, args.format, notes, args.columns)
    players = squad['players']
    date = iso_date(args.date, '--date') if args.date else ''
    register = M.read_training(read_text(args.register, 'training register', notes), {'today': date or datetime.date.today().isoformat()})
    if not register['sessions']:
        raise UserError('"%s": %s' % (args.register, register['problems'][0]['text'] if register['problems'] else 'It has no sessions.'))
    stats = M.training_stats(players, register, date)
    day = date or M.add_days(register['sessions'][-1], 1)
    by_week, held = training_weeks(players, register, day, stats)
    stopped = [p for p in players if by_week[p['id']][2] and by_week[p['id']][3] and not by_week[p['id']][0] and not by_week[p['id']][1] and (held[0] or held[1])]
    week, month = stats['week'], stats['month']

    say('Squad: %s' % M.plural(len(players), 'player'))
    for n in notes:
        say('  ' + n)
    sessions = register['sessions']
    say('Register: %s, %s to %s (%s)' % (M.plural(len(sessions), 'session'), M.fmt_date(sessions[0], True), M.fmt_date(sessions[-1], True),
                                        'one row per player per session' if register['layout'] == 'long' else 'one column per session'))
    say(wrap('Week before %s: %s%s; last four weeks: %s.' % (M.fmt_date(day, True), M.plural(len(week), 'session'),
                                                             ' (' + M.list_text([M.fmt_date(d) for d in week]) + ')' if week else '', M.plural(len(month), 'session')), 0, 2))
    heading('Attendance')
    rows = [['Player', 'Usual team', 'This week', 'Last 4 weeks', 'Last trained']]
    for p in players:
        tr = stats['byId'][p['id']]
        rows.append([p['name'], p['team'] or '', '%d of %d' % (tr['week'], tr['weekSessions']), '%d of %d' % (tr['recent'], tr['recentSessions']),
                     M.fmt_date(tr['last']) if tr['last'] else 'no record'])
    table(rows, 2)
    heading('Stopped coming (trained three and four weeks back, not in the last two)')
    if stopped:
        for p in stopped:
            last = stats['byId'][p['id']]['last']
            say_bullet(p['name'] + (' (' + p['team'] + ')' if p['team'] else '') + ', last trained ' + M.fmt_date(last))
    elif not held[2] or not held[3]:
        say(wrap('Nobody can be said to have stopped yet: the register has no sessions %s back.'
                 % ('three or four weeks' if not held[2] and not held[3] else 'three weeks' if not held[2] else 'four weeks'), 2, 2))
    elif not held[0] and not held[1]:
        say('  Nobody: there were no sessions in the last two weeks.')
    else:
        say('  Nobody.')
    if stats['unmatched']:
        heading('Names in the register not in the squad list (%d)' % len(stats['unmatched']))
        by_id = {p['id']: p for p in players}
        for u in stats['unmatched']:
            maybe = [by_id[i]['name'] for i in u['candidates'] if i in by_id]
            say_bullet(M.js_string(u['name']) + (' (could be ' + M.list_text(maybe) + ')' if maybe else ''))
    if register['problems']:
        heading('Register notes')
        for p in register['problems'][:10]:
            say(wrap(p['text'], 2, 4))
        if len(register['problems']) > 10:
            say('  ... and %d more' % (len(register['problems']) - 10))
    if args.out:
        out_rows = [TRAINING_HEADERS]
        names = {p['id'] for p in stopped}
        for p in players:
            tr = stats['byId'][p['id']]
            out_rows.append([p['name'], p['team'] or '', tr['week'], tr['weekSessions'], tr['recent'], tr['recentSessions'], tr['last']]
                            + [len(x) for x in by_week[p['id']]] + ['stopped coming' if p['id'] in names else ''])
        folder = os.path.dirname(args.out)
        if folder:
            make_dir(folder)
        write_text(args.out, M.to_csv(out_rows))
        say()
        say('Wrote %s' % args.out)
    return EXIT_OK


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------
class Parser(argparse.ArgumentParser):
    """argparse with British spelling and the input-error exit code."""

    def error(self, message):
        message = message.replace('unrecognized', 'unrecognised')
        self.print_usage(sys.stderr)
        self.exit(EXIT_INPUT, '%s: error: %s\n' % (self.prog, message))


EPILOG = """exit codes:
  0  done, no red cards
  1  check: the sheet has at least one red card
  2  pick: at least one team has a red card; ahead: a week is short (unless --no-fail)
  3  a file is missing or unreadable, no players were found, or an option is wrong

Run "python -m selection_night COMMAND --help" for the options of each command."""


def build_parser():
    fmt_ids = list(M.FORMATS)
    fmt_help = 'the game: ' + ', '.join('%s (%s)' % (k, v['name']) for k, v in M.FORMATS.items()) + '. Default union15.'
    p = Parser(prog='python -m selection_night', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EPILOG,
               description=textwrap.fill('Selection night: read the week\'s availability replies, match them to the squad list and pick legal, '
                                         'fair matchday squads (World Rugby Law 3.8 front-row numbers included), all offline.', 79))
    sub = p.add_subparsers(dest='command', metavar='COMMAND', parser_class=Parser)
    sub.required = True

    def command(name, help_text, description, example):
        return sub.add_parser(name, help=help_text, description=textwrap.fill(description, 79, break_on_hyphens=False), epilog='example:\n  ' + example,
                              formatter_class=argparse.RawDescriptionHelpFormatter)

    def settings_options(c, history_help):
        c.add_argument('--history', metavar='FILE', action='append', help=history_help)
        c.add_argument('--teams', metavar='LIST', help='teams in order with bench sizes, as in "1st XV:8,2nd XV:5" (the default)')
        c.add_argument('--fairness', type=int, metavar='0-100', help='0 picks the strongest side, 100 shares the games most; default 40')
        c.add_argument('--fair-window', type=int, metavar='N', help='weekends of history used for fairness; default 6')
        c.add_argument('--maybes', choices=['short', 'include', 'never'], help='pick maybes only when short (default), always, or never')
        c.add_argument('--fr-priority', choices=['top', 'most'], help='when front-row players are short: keep the top team\'s bench full (top, default) or name the most players (most)')
        c.add_argument('--no-protect-scrums', action='store_true', help='do not cut benches to keep every team\'s scrums contested')

    def selection_options(c, out_help):
        settings_options(c, 'a season record (CSV or .xlsx), team-sheet CSV, project file or folder of them, for fairness (repeatable)')
        c.add_argument('--fixture', metavar='SPEC', action='append',
                       help='"TEAM|YYYY-MM-DD|OPPONENT|home/away|KO HH:MM|MEET HH:MM|VENUE" (later fields optional; add "|MEET PLACE|NOTES" if wanted). Repeat per team')
        c.add_argument('--date', metavar='DATE', help='match date for teams without a --fixture date; default next Saturday')
        c.add_argument('--club', metavar='NAME', help='club name for the printed sheets')
        c.add_argument('--training', metavar='FILE', help='a training register, CSV or .xlsx: one column per session, or Date, Name and Present columns')
        c.add_argument('--training-policy', choices=['ignore', 'prefer', 'require'],
                       help='how training this week counts: ignore (shown only, the default), prefer (+15 for training, -10 without) or require (no train, no play)')
        c.add_argument('--out', metavar='DIR', help=out_help)
        c.add_argument('--no-fail', action='store_true', help='exit 0 even when a team has a red card')

    def squad_options(c, required=True):
        c.add_argument('--squad', metavar='FILE', required=required, help='the squad list, CSV or .xlsx (Name, Positions, Front row trained, Rating, Usual team, ...)')
        c.add_argument('--columns', metavar='FIELD=HEADER,...',
                       help='which squad columns hold what, when the headers are not recognised, as in "positions=Plays,fr=Scrum trained?,team=Normally plays for" '
                            '(fields: ' + ', '.join(f for f, _ in M.SQUAD_FIELDS) + ')')
        c.add_argument('--format', choices=fmt_ids, default='union15' if required else None, metavar='FORMAT', help=fmt_help)

    c = command('pick', 'pick this week\'s squads and write the team messages, sheets and calendar',
                'Reads the replies, picks every team in order (strongest or fairest, as set) and prints each squad with the referee\'s '
                'cards: RED must be fixed, YELLOW is worth a look. With --out it also writes a message per team, team-sheets.csv, '
                'matchday.ics, chase.txt and team-sheets.html (printable, with a referee\'s sheet).',
                'python -m selection_night pick --squad squad.csv --replies chat.txt --replies form.csv \\\n'
                '      --fixture "1st XV|2026-12-05|Haddon Moor|away|14:30|11:45|Haddon Moor RFC" --out week')
    squad_options(c, required=False)
    c.add_argument('--replies', metavar='FILE', action='append', help='a reply file or folder: WhatsApp export (.txt or .zip), form or team-app CSV or .xlsx, or a pasted list (repeatable)')
    c.add_argument('--project', metavar='FILE', help='a project file saved by the app (.json), instead of --squad and --replies')
    selection_options(c, 'folder to write the messages, CSV, calendar, chase message and printable sheets')
    c.set_defaults(func=cmd_pick)

    c = command('change', 'repair the teams already sent after a drop-out and write the change message',
                'For the Friday-night drop-out. Reads the teams as they were sent (the team-sheets CSV from the app or from pick, or a project '
                'with teams marked as sent) and the latest replies, keeps everyone sent who is still available where they were, fills the gaps '
                'with the fewest changes and prints the message to send, with the new referee\'s cards. Bench sizes are those sent unless '
                '--teams is given. With --out it writes change-message.txt, team-sheets.csv, team-sheets.html and matchday.ics.',
                'python -m selection_night change --squad squad.csv --sent week/team-sheets.csv --replies chat.txt \\\n'
                '      --out-of "Tom Hadley:ill" --out week-changed')
    squad_options(c, required=False)
    c.add_argument('--sent', metavar='FILE', required=True, help='the teams as sent: team-sheets CSV (or .xlsx) from the app or pick, or a project file with a sent snapshot')
    c.add_argument('--replies', metavar='FILE', action='append', help='a reply file or folder, as for pick (taken from the project when --sent is one)')
    c.add_argument('--out-of', metavar='NAME[:REASON]', action='append', help='a player who has dropped out, with an optional reason, as in "Tom Hadley:ill" (repeatable)')
    selection_options(c, 'folder to write change-message.txt, team-sheets.csv, team-sheets.html and matchday.ics')
    c.set_defaults(func=cmd_change)

    c = command('season', 'merge season records and report appearances, depth and who is due a game',
                'Merges season-record CSVs, team-sheet CSVs exported by the app and project files (later files replace the same date and '
                'team) and prints the players due a game. With --out it writes season-record.csv, appearances.csv and season-report.html.',
                'python -m selection_night season --squad squad.csv season-so-far.csv week-sheets/ --out season')
    squad_options(c)
    c.add_argument('inputs', metavar='INPUT', nargs='+', help='season record CSVs, team-sheet CSVs, project files, or folders of them')
    c.add_argument('--club', metavar='NAME', help='club name for the report')
    c.add_argument('--out', metavar='DIR', help='folder to write season-record.csv, appearances.csv and season-report.html')
    c.set_defaults(func=cmd_season)

    c = command('check', 'check a team sheet picked by hand against the same rules as the app',
                'Checks a hand-picked team sheet (CSV with Number and Player columns and, for several teams, a Team column; 1 to 15 start '
                'and 16 up are replacements in union) with the app\'s own checks: Law 3.8 front-row numbers and replacement cover, untrained '
                'players in the front row, out of position, picked but unavailable, injured, no scrum-half cover and more. Exit code 1 on a red card.',
                'python -m selection_night check --squad squad.csv --sheet my-team.csv --replies chat.txt')
    squad_options(c)
    c.add_argument('--sheet', metavar='FILE', required=True, help='the team sheet CSV')
    c.add_argument('--replies', metavar='FILE', action='append', help='reply files to check availability against (without them, everyone not injured counts as available)')
    c.add_argument('--team', metavar='NAME', default='1st XV', help='team name when the sheet has no Team column; default "1st XV"')
    c.add_argument('--date', metavar='DATE', help='match date, for injuries with a return date')
    c.set_defaults(func=cmd_check)

    c = command('merge', 'combine several reply files into one availability CSV',
                'Reads chat exports, form CSVs, team-app CSVs and pasted lists, keeps each player\'s latest answer and writes one CSV '
                '(Player, Reply, Source, When, Message, Conditions, Matched by). Prints conflicts between sources and names that could not be '
                'matched. Without --out the CSV goes to standard output and the summary to standard error.',
                'python -m selection_night merge --squad squad.csv chat.txt form.csv --out availability.csv')
    squad_options(c)
    c.add_argument('replies', metavar='REPLIES', nargs='+', help='reply files')
    c.add_argument('--out', metavar='FILE.csv', help='where to write the availability CSV')
    c.add_argument('--date', metavar='DATE', help='match date, for injuries with a return date')
    c.set_defaults(func=cmd_merge)

    c = command('chase', 'print the message chasing players who have not replied',
                'Prints a message for the squad chat naming everyone who has not replied, the maybes and the unclear answers.',
                'python -m selection_night chase --squad squad.csv --replies chat.txt --date 2026-12-05 --deadline "Thursday 9pm"')
    squad_options(c)
    c.add_argument('--replies', metavar='FILE', action='append', required=True, help='reply files (repeat for more)')
    c.add_argument('--date', metavar='DATE', help='match date to mention, as in "Sat 5 Dec"')
    c.add_argument('--deadline', metavar='TEXT', help='when replies are needed by, as in "Thursday 9pm"')
    c.set_defaults(func=cmd_chase)

    c = command('squad', 'start or extend a squad list from the replies, or proofread one',
                'With --from-replies, reads the replies and writes a squad list: the players in --squad (if given) plus everyone who replied '
                'but is not in it yet. Replies from phone numbers not saved as contacts are listed so you can add those players by hand, and '
                'names that could be more than one player are listed rather than added. With --squad FILE --check, prints how every row\'s '
                'positions, front-row flag, rating and team were read, and anything worth checking, before the season starts.',
                'python -m selection_night squad --from-replies chat.zip form.xlsx --squad squad.csv --out squad-new.csv\n'
                '  python -m selection_night squad --squad squad-register.xlsx --check')
    squad_options(c, required=False)
    c.set_defaults(format='union15')
    c.add_argument('--from-replies', metavar='FILE', nargs='+', help='reply files or folders to take names from')
    c.add_argument('--check', action='store_true', help='proofread the squad list given with --squad')
    c.add_argument('--out', metavar='FILE.csv', help='where to write the squad list (default: standard output)')
    c.set_defaults(func=cmd_squad)

    c = command('ahead', 'look several weeks ahead from a form that asks about more than one date',
                'Reads a form with one column per date (a Google Forms grid exports as "Which Saturdays can you play? [12 Dec]") and, '
                'week by week, counts who is in, maybe, out and not replied, the front-row players, how many usually end up available '
                '(from the season record) and whether every team can be named in full (OK), only with a smaller bench (TIGHT) or not '
                'legally at all (SHORT). With --out it writes weeks-ahead.csv (one row per player, one column per date), shout-outs.txt '
                '(a message asking for players for every week that is not OK) and weeks-ahead.html (printable). Exit code 2 if a week is short.',
                'python -m selection_night ahead --squad squad.csv --form availability-ahead.csv \\\n'
                '      --fixtures fixtures.csv --history season-so-far.csv --out ahead')
    squad_options(c)
    c.add_argument('--form', metavar='FILE', required=True, help='the form export, CSV or .xlsx, with a Name column and one column per date')
    c.add_argument('--fixtures', metavar='FILE', help='the season\'s fixture list (Date, Team, Opponent, H/A, KO, Venue, Competition), to name each week\'s matches')
    settings_options(c, 'a season record, team-sheet CSV, project file or folder of them, for how often players who have not replied usually play (repeatable)')
    c.add_argument('--today', metavar='DATE', help='read the form as on this date: dates without a year are the nearest ones, leaning to the weeks ahead; default today')
    c.add_argument('--year', type=int, metavar='YYYY', help='instead, give dates without a year this year (the next year once they pass the new year)')
    c.add_argument('--club', metavar='NAME', help='club name for the printable page')
    c.add_argument('--out', metavar='DIR', help='folder to write weeks-ahead.csv, shout-outs.txt and weeks-ahead.html')
    c.add_argument('--no-fail', action='store_true', help='exit 0 even when a week is short')
    c.set_defaults(func=cmd_ahead)

    c = command('fixtures', 'print the season\'s fixture list and write it as a calendar',
                'Reads the fixture list (CSV or .xlsx with Date, Team, Opponent, H/A, KO, Meet, Venue and Competition columns), prints it '
                'and, with --out, writes a calendar file for phones and email calendars. Each event starts at the meet time: the one in the '
                'list, or the usual margin before kick-off.',
                'python -m selection_night fixtures --fixtures fixtures.csv --team "1st XV" --club "Corvid Park" --out season.ics')
    c.add_argument('--fixtures', metavar='FILE', required=True, help='the season\'s fixture list')
    c.add_argument('--team', metavar='NAME', help='only this team\'s fixtures (as named in the Team column)')
    c.add_argument('--club', metavar='NAME', help='club name to put before each event\'s title')
    c.add_argument('--meet-home', type=int, default=75, metavar='MINUTES', help='meet this long before a home kick-off; default 75')
    c.add_argument('--meet-away', type=int, default=120, metavar='MINUTES', help='meet this long before an away kick-off; default 120')
    c.add_argument('--alarm', type=int, default=1440, metavar='MINUTES', help='reminder this long before the meet; default 1440 (a day), 0 for none')
    c.add_argument('--today', metavar='DATE', help='dates without a year are read as the nearest to this date; default today')
    c.add_argument('--out', metavar='FILE.ics', help='where to write the season calendar')
    c.set_defaults(func=cmd_fixtures)

    c = command('training', 'report training attendance from a register and who has stopped coming',
                'Reads a training register (one row per player and one column per session marked Y, or Date, Name and Present columns) and '
                'prints each player\'s attendance in the week before the match and over the last four weeks, the regular players who have '
                'stopped coming (trained three and four weeks back but not in the last two) and names in the register that are not in the '
                'squad list. With --out it writes the same as a CSV. Give the register to pick or change with --training to use it in selection.',
                'python -m selection_night training --squad squad.csv --register training-register.csv --date 2026-12-05 --out training.csv')
    squad_options(c)
    c.add_argument('--register', metavar='FILE', required=True, help='the training register, CSV or .xlsx')
    c.add_argument('--date', metavar='DATE', help='the match date: "this week" is the seven days before it; default the day after the last session')
    c.add_argument('--out', metavar='FILE.csv', help='where to write training.csv')
    c.set_defaults(func=cmd_training)
    return p


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(errors='replace')
            sys.stderr.reconfigure(errors='replace')
        except (ValueError, OSError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UserError as e:
        Out.to_stderr = False
        print('Error: %s' % e, file=sys.stderr)
        return EXIT_INPUT
    except KeyboardInterrupt:
        print('Stopped.', file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The output was piped into something that stopped reading (such as head).
        try:
            sys.stdout = open(os.devnull, 'w')
        except OSError:
            pass
        return EXIT_OK
