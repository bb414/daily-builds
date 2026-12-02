"""Command line for the Final call companion.

Run from inside companion/:

    python3 -m final_call extract ../data/sample/pages --tracker ../data/sample/my-tracker.csv \\
        --referees ../data/sample/referees.csv --profile ../data/sample/profile.json \\
        --drafts ../data/sample/drafts --as-of 2026-12-02T09:00 -o plan.json
    python3 -m final_call board plan.json
    python3 -m final_call digest plan.json --days 7
    python3 -m final_call export plan.json --out exports
    python3 -m final_call check-drafts plan.json ../data/sample/drafts --cut-to shortened
    python3 -m final_call recheck plan.json ../data/sample/pages
    python3 -m final_call report plan.json -o report.html

Plan files are the same .json files the browser app saves and opens.
"""

import argparse
import io
import json
import os
import re
import shutil
import sys
import unicodedata
import zipfile
from typing import List, Optional, Tuple

from . import model as M
from .report import arrivals_text, board_text, html_report, out, short_inst

PAGE_EXTS = ('.html', '.htm', '.mhtml', '.mht', '.txt', '.md')
SAVE_PAGES_HINT = 'save each page there as .html, .mhtml (Chrome\'s single file), .txt or .md.'
DRAFT_EXTS = ('.txt', '.md', '.docx')
FIELD_NAMES = {'institution': 'University', 'title': 'Programme', 'deadline': 'Deadline', 'time': 'Time', 'zone': 'Time zone', 'status': 'Status',
               'fee': 'Application fee', 'url': 'Link', 'notes': 'Notes', 'country': 'Country', 'round': 'Round'}


class UserError(Exception):
    """A problem with what the user gave us: reported as a plain message, exit status 1."""


def say(*lines) -> None:
    for line in lines:
        print(out(line))


# ------------------------------------------------------------------ reading files
def read_bytes(path: str, what: str) -> bytes:
    if not os.path.exists(path):
        raise UserError('No %s at %s.' % (what, path))
    if os.path.isdir(path):
        raise UserError('%s is a folder: give the %s itself, not the folder it is in.' % (path, what))
    try:
        with open(path, 'rb') as fh:
            return fh.read()
    except OSError as e:
        raise UserError('Could not open %s: %s.' % (path, e.strerror or e)) from None


def decode(data: bytes) -> Tuple[str, str]:
    """Text from bytes: UTF-8 (with or without a BOM), UTF-16 with a BOM, else Windows-1252."""
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', errors='replace'), ''
    try:
        return data.decode('utf-8-sig'), ''
    except UnicodeDecodeError:
        return data.decode('cp1252', errors='replace'), 'not valid UTF-8, so read as Windows-1252'


def sniff(data: bytes, name: str) -> Optional[str]:
    """What a binary file is ('a PDF', 'a Word document', ...) or None for text."""
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return None
    if data.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
        except (zipfile.BadZipFile, ValueError):
            names = []
        if any(n.startswith('word/') for n in names) or name.lower().endswith('.docx'):
            return 'a Word document'
        if any(n.startswith('xl/') for n in names):
            return 'an Excel workbook'
        return 'a zip archive'
    for magic, what in ((b'%PDF', 'a PDF'), (b'\xd0\xcf\x11\xe0', 'an old Microsoft Office file'), (b'\x89PNG', 'an image'), (b'\xff\xd8\xff', 'an image'),
                        (b'GIF8', 'an image'), (b'{\\rtf', 'a Rich Text file')):
        if data.startswith(magic):
            return what
    return 'a binary file' if b'\x00' in data[:8192] else None


def docx_text(data: bytes) -> str:
    """The text of a .docx: word/document.xml read the way the browser app reads it (model.docx_xml_to_text)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read('word/document.xml')
    return M.docx_xml_to_text(xml.decode('utf-8-sig', errors='replace'))


def scan_folder(folder: str, exts: Tuple[str, ...], kind: str) -> Tuple[List[dict], List[Tuple[str, str]]]:
    """Readable files in a folder as [{name, text, note}] plus [(name, why it was skipped)]."""
    if not os.path.exists(folder):
        raise UserError('No folder at %s.' % folder)
    if not os.path.isdir(folder):
        raise UserError('%s is a file, not a folder: give the folder that holds the %s.' % (folder, kind))
    good, skipped = [], []
    wanted = ', '.join(exts[:-1]) + ' and ' + exts[-1]
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name.startswith('.') or (os.path.isdir(path) and name == '__pycache__'):
            continue
        if os.path.isdir(path):
            skipped.append((name, 'a folder (folders inside are not searched)'))
            continue
        ext = os.path.splitext(name)[1].lower()
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
        except OSError as e:
            skipped.append((name, 'could not be opened (%s)' % (e.strerror or e)))
            continue
        what = sniff(data, name)
        if ext == '.docx' and ext in exts:
            try:
                text, note = docx_text(data), ''
            except (zipfile.BadZipFile, KeyError, ValueError, RuntimeError, NotImplementedError, EOFError):
                skipped.append((name, 'not a Word document that can be read (it may be damaged or password protected)'))
                continue
        elif ext not in exts:
            if what:
                hint = 'save the page as HTML or copy its text into a .txt file' if kind == 'pages' else 'save drafts as .txt, .md or .docx'
                skipped.append((name, 'it is %s, which cannot be read here: %s' % (what, hint)))
            else:
                skipped.append((name, 'only %s files are read' % wanted))
            continue
        elif what:
            skipped.append((name, 'the name ends in %s but it is %s' % (ext, what)))
            continue
        else:
            text, note = decode(data)
        if not text.strip():
            skipped.append((name, 'the file is empty'))
            continue
        good.append({'name': name, 'text': text, 'note': note})
    return good, skipped


def read_json_file(path: str, what: str):
    text, _ = decode(read_bytes(path, what))
    try:
        return json.loads(text)
    except ValueError as e:
        raise UserError('%s is not valid JSON (%s), so it cannot be used as the %s.' % (path, e, what)) from None


def load_plan(path: str, as_of: Optional[str] = None) -> dict:
    text, _ = decode(read_bytes(path, 'plan file'))
    try:
        project = M.load_project(text)
    except ValueError as e:
        raise UserError('%s: %s' % (path, e)) from None
    if as_of:
        project['asOf'] = as_of
    return project


def analyse(project: dict) -> dict:
    try:
        return M.analyse(project)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError) as e:
        raise UserError('This plan holds data the companion cannot work with (%s: %s). Open it in the browser app, save it again and retry.' % (type(e).__name__, e)) from None


def write_text(path: str, text: str) -> None:
    try:
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(out(text))
    except OSError as e:
        raise UserError('Could not write %s: %s.' % (path, e.strerror or e)) from None


def as_of_arg(value: str) -> str:
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?\Z', value)
    if not m or not M.valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))) or (m.group(4) and (int(m.group(4)) > 23 or int(m.group(5)) > 59)):
        raise argparse.ArgumentTypeError('use a date such as 2026-12-02 or 2026-12-02T09:00 (got %r)' % value)
    return value


def days_arg(value: str) -> int:
    if not re.match(r'\d{1,3}\Z', value) or not 1 <= int(value) <= 366:
        raise argparse.ArgumentTypeError('give a whole number of days from 1 to 366 (got %r)' % value)
    return int(value)


def slug(s: str, fallback: str) -> str:
    """A safe file-name part: accents dropped ('Nov\u00e1kov\u00e1' gives 'novakova'), other characters become hyphens."""
    ascii_text = unicodedata.normalize('NFKD', out(s)).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'^-|-$', '', re.sub(r'[^a-z0-9]+', '-', ascii_text.lower())) or fallback


# ------------------------------------------------------------------ matching drafts and pages
def match_draft(name: str, text: str, programmes: List[dict]) -> Tuple[List[dict], str]:
    """Programmes a draft is for, linked as the browser app links them (model.guess_draft_programmes):
    a university in its file name, else the university or subject it names most often."""
    hits = M.draft_programmes_by_name(name, programmes)
    if hits:
        return hits, 'file name'
    ids = M.guess_draft_programmes(name, text, programmes)
    return [p for p in programmes if p['id'] in ids], ('the university or subject it names most' if ids else '')


def programme_key(p: dict) -> str:
    """A key that find_by_key() resolves to this programme."""
    return M.lower(M.jstr(p.get('institution')) + ' ' + M.jstr(p.get('title')) + ' ' + M.jstr((p.get('source') or {}).get('name')))


def match_page(name: str, page: dict, programmes: List[dict], taken: set) -> Optional[dict]:
    """The plan's programme for a re-read page: the same file name, else model.same_programme."""
    for p in programmes:
        if p['id'] not in taken and (p.get('source') or {}).get('name') == name:
            return p
    return next((p for p in programmes if p['id'] not in taken and M.same_programme(p, page)), None)


# ------------------------------------------------------------------ extract
def cmd_extract(args) -> int:
    pages, skipped = scan_folder(args.pages_dir, PAGE_EXTS, 'pages')
    if not pages:
        for name, why in skipped:
            say('  skipped %s: %s.' % (name, why))
        raise UserError('No programme pages to read in %s: %s' % (args.pages_dir, SAVE_PAGES_HINT))
    # nowMs pins 'now' so the two builds below (before and after linking drafts) agree
    inputs = {'asOf': args.as_of, 'nowMs': M.as_of_ms_of({'asOf': None}), 'pages': [{'name': p['name'], 'text': p['text']} for p in pages]}
    if args.tracker:
        inputs['tracker'], _ = decode(read_bytes(args.tracker, 'tracker'))
    if args.referees:
        inputs['referees'], _ = decode(read_bytes(args.referees, 'referees file'))
    if args.profile:
        profile = read_json_file(args.profile, 'profile')
        if not isinstance(profile, dict):
            raise UserError('%s should hold your details as a JSON object ({"name": ..., "timeZone": ...}).' % args.profile)
        inputs['profile'] = profile
    busy_info, ics_text = None, None
    if args.exams:
        data = read_bytes(args.exams, 'exam calendar')
        what = sniff(data, args.exams)
        if what:
            raise UserError('%s is %s, not a calendar: export the timetable from your student portal as .ics.' % (args.exams, what))
        ics_text = decode(data)[0]
    drafts, draft_skips = scan_folder(args.drafts, DRAFT_EXTS, 'drafts') if args.drafts else ([], [])
    built = M.build_project(inputs)
    if drafts:
        programmes = built['project']['programmes']
        inputs['drafts'] = []
        for d in drafts:
            hits, how = match_draft(d['name'], d['text'], programmes)
            d['hits'], d['how'] = hits, how
            inputs['drafts'].append({'name': d['name'], 'text': d['text'], 'programmes': [programme_key(p) for p in hits]})
        built = M.build_project(inputs)
    project, report = built['project'], built['report']
    if ics_text is not None:
        busy_info = M.busy_from_ics(ics_text, project['profile'].get('timeZone') or 'Europe/London')
    added_busy = add_busy(project['profile'], busy_info) if busy_info else []

    say('Read %d page%s from %s:' % (len(pages), '' if len(pages) == 1 else 's', args.pages_dir))
    for pg, rep in zip(pages, report['pages']):
        say('  %s' % pg['name'], '      %s: %s, %d date%s found' % (rep['institution'], rep['title'], rep['dates'], '' if rep['dates'] == 1 else 's'))
        if pg['note']:
            say('      note: %s' % pg['note'])
        prog = next((p for p in project['programmes'] if p['id'] == rep['id']), {})
        if (prog.get('source') or {}).get('kind') == 'mhtml':
            say('      saved as a single file (.mhtml)' + (' from %s' % prog['url'] if prog.get('url') else ''))
        for w in rep['warnings']:
            say('      warning: %s' % w)
    for name, why in skipped:
        say('  skipped %s: %s.' % (name, why))
    tr = report['tracker']
    if tr is not None:
        say('', 'Tracker %s: %d row%s matched a page, %d added as new programme%s.' % (args.tracker, tr['matched'], '' if tr['matched'] == 1 else 's', tr['added'], '' if tr['added'] == 1 else 's'))
        if tr['mapping']:
            say('  Columns used: ' + ', '.join('%s from "%s"' % (FIELD_NAMES.get(k, k), M.trim(v)) for k, v in tr['mapping'].items()))
        for pr in tr['problems']:
            say('  line %s: %s' % (pr['line'], pr['reason']))
        for d in tr['differences']:
            say('  %s: your tracker says %s, the page gives %s.' % (d['institution'], d['tracker'], ', '.join(d['page']) or 'no deadline'))
        for p in project['programmes']:
            if (p.get('source') or {}).get('kind') == 'manual':
                say('  added from your tracker (no saved page): %s, %s' % (p['institution'] or 'no university given', p['title']))
    if args.referees:
        refs = project['referees']
        say('', 'Referees %s: %d read%s' % (args.referees, len(refs), (' (' + '; '.join('%s, %s' % (r['name'], r['kind']) for r in refs) + ')') if refs else ''))
        for pr in report['referees'] or []:
            say('  line %s: %s' % (pr['line'], pr['reason']))
    if busy_info:
        say('', 'Exam calendar %s: %d event%s, %s.' % (args.exams, busy_info['events'], '' if busy_info['events'] == 1 else 's',
                                                    'exams only' if busy_info['examsOnly'] else 'no exams named, so every event counts'))
        if not busy_info['periods']:
            say('  It has no events with dates in it, so nothing was added.')
        elif not added_busy:
            say('  Its busy periods are already covered by those in your details.')
        for b in added_busy:
            say('  added busy period: %s to %s (%s)' % (M.fmt_day(M.tt_local(b['from'])), M.fmt_day(M.tt_local(b['to'])), b['label']))
    if args.drafts:
        say('', 'Drafts from %s:' % args.drafts)
        for name, why in draft_skips:
            say('  skipped %s: %s.' % (name, why))
        for d in drafts:
            if d['hits']:
                say('  %s: for %s (matched by %s)' % (d['name'], '; '.join(p['institution'] for p in d['hits']), d['how']))
            else:
                say("  %s: not matched to a programme: put the university's name in the file name." % d['name'])
    existed = os.path.exists(args.out)
    write_text(args.out, M.serialise(project))
    say('', 'Wrote %s%s: %d programme%s, %d referee%s, %d draft%s%s. Open it in the browser app with "Open a plan".'
        % (args.out, ' (replacing the old file)' if existed else '', len(project['programmes']), '' if len(project['programmes']) == 1 else 's',
           len(project['referees']), '' if len(project['referees']) == 1 else 's', len(project['drafts']), '' if len(project['drafts']) == 1 else 's',
           ', dates worked out as at ' + args.as_of if args.as_of else ''))
    return 0


def add_busy(profile: dict, info: dict) -> List[dict]:
    """Busy periods from an exam calendar, skipping any already covered by one there, as the browser app does."""
    busy = profile.get('busy')
    if not isinstance(busy, list):
        busy = profile['busy'] = []
    added = []
    for p in info['periods']:
        if not any(isinstance(x.get('from'), str) and isinstance(x.get('to'), str) and x['from'] <= p['from'] and x['to'] >= p['to'] for x in busy if isinstance(x, dict)):
            busy.append(p)
            added.append(p)
    return added


# ------------------------------------------------------------------ board, digest, export, report
def cmd_board(args) -> int:
    project = load_plan(args.plan, args.as_of)
    a = analyse(project)
    width = max(80, shutil.get_terminal_size((120, 24)).columns)
    sys.stdout.write(board_text(project, a, width))
    return 0


def cmd_arrivals(args) -> int:
    project = load_plan(args.plan, args.as_of)
    a = analyse(project)
    sys.stdout.write(arrivals_text(project, a, max(80, shutil.get_terminal_size((120, 24)).columns)))
    return 0


def cmd_digest(args) -> int:
    project = load_plan(args.plan, args.as_of)
    text = M.week_digest(project, analyse(project), args.days)
    if args.out:
        write_text(args.out, text)
        say('Wrote the %d-day digest to %s.' % (args.days, args.out))
    else:
        sys.stdout.write(out(text))
    return 0


def cmd_export(args) -> int:
    project = load_plan(args.plan, args.as_of)
    a = analyse(project)
    ics = M.to_ics(project, a)
    files = [
        ('applications.ics', ics['text'], '%d calendar event%s' % (ics['events'], '' if ics['events'] == 1 else 's')),
        ('applications-tracker.csv', M.tracker_csv(project, a), '%d programme%s, earliest first' % (len(a['items']), '' if len(a['items']) == 1 else 's')),
        ('applications-to-do.csv', M.tasks_csv(project, a), '%d task%s' % (len(a['tasks']), '' if len(a['tasks']) == 1 else 's')),
        ('applications-documents.csv', M.documents_csv(project, a), 'what each programme asks for'),
        ('checklist.md', M.pack_markdown(project, a), 'departures and the to-do list as tick boxes'),
    ]
    refs = {r['id']: r for r in project.get('referees') or []}
    used = set()
    for letter in M.referee_letters(a, project.get('profile')):
        if not letter['subject']:
            continue
        r = refs.get(letter['refereeId']) or {}
        to = {'name': r.get('name'), 'email': r.get('email')}
        who = slug(r.get('name'), 'referee')
        files.append((os.path.join('referees', 'reference-request-%s.eml' % who), M.to_eml(to, letter['subject'], letter['body']), 'request to %s' % out(r.get('name'))))
        for c in letter['chases']:
            it = M._item_for(a, c['programmeId'])
            base = 'reference-reminder-%s-%s-%s' % (who, c['day'], slug(short_inst(it['p']) if it else '', 'programme'))
            name, n = base + '.eml', 2
            while name in used:
                name, n = '%s-%d.eml' % (base, n), n + 1
            used.add(name)
            files.append((os.path.join('referees', name), M.to_eml(to, c['subject'], c['body']), 'reminder to send on %s' % M.fmt_day(M.tt_local(c['day']))))
    for it in a['items']:
        if it.get('arrival') and it['arrival']['chase']:
            mail = M.decision_chase_email(it['p'], it['arrival'], project.get('profile'))
            files.append((os.path.join('decisions', 'decision-chase-%s.eml' % slug(short_inst(it['p']), 'programme')), M.to_eml(None, mail['subject'], mail['body']),
                          'ask %s for an update on the decision' % out(it['p'].get('institution'))))
    for name, text, _ in files:
        write_text(os.path.join(args.out, name), text)
    say('Wrote %d file%s to %s:' % (len(files), '' if len(files) == 1 else 's', args.out))
    for name, _, what in files:
        say('  %s (%s)' % (name, what))
    if not any(n.startswith('referees') for n, _, _ in files):
        say('  No referee emails: the plan has no referees assigned to open applications.')
    return 0


def cmd_report(args) -> int:
    project = load_plan(args.plan, args.as_of)
    a = analyse(project)
    write_text(args.out, html_report(project, a, os.path.basename(args.plan)))
    say('Wrote %s: the board, the checks for %d programme%s, %d referee email%s and %d task%s. Open it in a browser to read or print it.'
        % (args.out, len(a['items']), '' if len(a['items']) == 1 else 's', len([r for r in a['referees'] if r['load']]), '' if len([r for r in a['referees'] if r['load']]) == 1 else 's',
           len(a['tasks']), '' if len(a['tasks']) == 1 else 's'))
    return 0


# ------------------------------------------------------------------ check-drafts
def draft_findings(c: dict, p: dict) -> List[Tuple[str, str]]:
    """Plain-English findings for one draft against one programme."""
    lim = c['limit']
    if lim:
        unit = lim.get('unit')
        if unit == 'characters':
            count = '%s characters %s' % (M.locale_num(c['measure']), 'without spaces' if lim.get('spaces') is False else 'with spaces')
            over_unit = 'characters'
        elif unit == 'pages':
            count = 'about %s pages (%s words at %d a page%s)' % (M.jstr(c['measure']), M.locale_num(c['words']), M.words_per_page(lim),
                                                               {250: ', double-spaced', 330: ', one-and-a-half spaced'}.get(M.words_per_page(lim), ''))
            over_unit = 'pages'
        else:
            count, over_unit = '%s words' % M.locale_num(c['measure']), 'words'
        verdict = {'over': '%s %s over: cut it.' % (M.jstr(c['over']), over_unit), 'under': '%s %s under the minimum: add to it.' % (M.jstr(c['over']), over_unit),
                   'short': 'Well under the limit, so there is room to say more.', 'fits': 'It fits.'}.get(c['limitState'], c['limitState'])
        length = '%s; the limit is %s. %s' % (count, M.describe_limit(lim), verdict[:1].upper() + verdict[1:])
    else:
        length = '%s words, %s characters: the page gives no limit.' % (M.locale_num(c['words']), M.locale_num(c['chars']))
    lines = [('Length', length)]
    if c['leftovers']:
        lines.append(('Other universities named', '; '.join('%s (%d time%s, from %s)' % (x['name'], x['count'], '' if x['count'] == 1 else 's', x['from']) for x in c['leftovers']) + '. Take them out.'))
    else:
        lines.append(('Other universities named', 'none.'))
    lines.append(('Placeholders left', ', '.join(c['placeholders']) + '. Fill them in.' if c['placeholders'] else 'none.'))
    own = short_inst(p)
    lines.append(('Names %s' % own, 'yes.' if c['mentionsOwn'] else 'no. Say why this university and this programme in particular.'))
    if p.get('topics'):
        labels = {t['key']: t['label'] for t in M.TOPICS}
        if c['missingTopics']:
            lines.append(('Topics their questions ask about', 'not clearly covered: ' + ', '.join(labels.get(k, k).lower() for k in c['missingTopics']) + '.'))
        else:
            lines.append(('Topics their questions ask about', 'all covered.'))
    return [(out(k), out(v)) for k, v in lines]


CUT_ROLES = {'keep': 'Keep', 'frame': 'Keep (frame)', 'rewrite': 'Rewrite', 'trim': 'Trim', 'cut': 'Cut first'}


def _and_list(numbers: List[int]) -> str:
    text = ', '.join(str(n) for n in numbers)
    return re.sub(r', (\d+)$', r' and \1', text)


def cut_plan_lines(t: dict) -> List[str]:
    """The cut plan for a draft that is over the limit, worded as in the browser app (empty when it fits)."""
    if len(t['rows']) < 2 or t['target'] is None or t['total'] <= t['target']:
        return []
    if t['cuts']:
        summary = 'Cut paragraph%s %s to reach %s %s%s.' % ('s' if len(t['cuts']) > 1 else '', _and_list([i + 1 for i in t['cuts']]), M.locale_num(t['after']), t['unit'],
                                                           ', then trim the rest by about %d%%' % t['trimPct'] if t['trimPct'] else '')
    else:
        summary = 'Trim every paragraph by about %d%%.' % t['trimPct']
    if t['missing']:
        summary += ' Nothing in it answers: ' + ', '.join(M._topic_label(k) for k in t['missing']) + '.'
    lines = ['Plan the cut to %s %s: %s' % (M.locale_num(t['target']), t['unit'], summary)]
    for r in t['rows']:
        role = 'Cut' if r['i'] in t['cuts'] else CUT_ROLES[r['role']]
        names = ' Names %s.' % ', '.join(r['names']) if r['names'] and r['role'] != 'rewrite' else ''
        lines.append('%d. %s: %s%s (%s)' % (r['i'] + 1, role, r['reason'], names, M.locale_num(r['measure'])))
    return [out(l) for l in lines]


def _same_folder(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def shortened_name(draft_name: str, p: dict, taken: set) -> str:
    """DRAFT-for-UNIVERSITY.txt, or DRAFT-EXT-for-UNIVERSITY.txt when another draft (a.txt and a.docx) already took that name."""
    base, ext = os.path.splitext(draft_name)
    name = '%s-for-%s.txt' % (base, slug(short_inst(p), 'programme'))
    if name.lower() in taken:
        name = '%s-%s-for-%s.txt' % (base, slug(ext, 'draft'), slug(short_inst(p), 'programme'))
    taken.add(name.lower())
    return name


def cmd_check_drafts(args) -> int:
    if args.cut_to and _same_folder(args.cut_to, args.drafts_dir):
        raise UserError('--cut-to %s is the drafts folder itself. Give another folder (for example --cut-to shortened), so a shortened copy can never replace a draft '
                        'and is not read as a draft next time.' % args.cut_to)
    report_path = args.out or (os.path.join(args.cut_to, 'drafts-report.md') if args.cut_to else None)
    project = load_plan(args.plan)
    programmes = project['programmes']
    if not programmes:
        raise UserError('%s has no programmes to check drafts against: run extract first.' % args.plan)
    drafts, skipped = scan_folder(args.drafts_dir, DRAFT_EXTS, 'drafts')
    inputs = {os.path.normcase(os.path.realpath(os.path.join(args.drafts_dir, d['name']))) for d in drafts}
    if report_path and os.path.normcase(os.path.realpath(report_path)) in inputs:
        raise UserError('--out %s is one of the drafts: give another file for the report.' % report_path)
    taken: set = set()
    for name, why in skipped:
        say('  skipped %s: %s.' % (name, why))
    if not drafts:
        raise UserError('No drafts to check in %s: save them there as .txt, .md or .docx.' % args.drafts_dir)
    md = ['# Draft check', '', 'Plan: %s. %d draft%s checked against %d programme%s.' % (os.path.basename(args.plan), len(drafts), '' if len(drafts) == 1 else 's', len(programmes), '' if len(programmes) == 1 else 's'), '']
    for d in drafts:
        hits, how = match_draft(d['name'], d['text'], programmes)
        say('', d['name'])
        md += ['## ' + d['name'], '']
        if not hits:
            msg = "Not matched to a programme: put the university's name in the file name (for example harbourline-statement.docx)."
            say('  ' + msg)
            md += [msg, '']
            continue
        say('  matched by %s' % how)
        md += ['Matched by %s.' % how, '']
        for p in hits:
            c = M.check_draft(d['text'], p, programmes)
            title = out('%s: %s' % (p.get('institution'), p.get('title')))
            say('  ' + title)
            md += ['### ' + title, '']
            for k, v in draft_findings(c, p):
                say('    %s: %s' % (k, v))
                md.append('- **%s:** %s' % (k, v))
            md.append('')
            t = M.tailor_plan(d['text'], p, programmes)
            plan = cut_plan_lines(t)
            if plan:
                say('    ' + plan[0])
                for line in plan[1:]:
                    say('      ' + line)
                md += [plan[0], ''] + ['%s' % line for line in plan[1:]] + ['']
            if args.cut_to:
                path = os.path.join(args.cut_to, shortened_name(d['name'], p, taken))
                if os.path.normcase(os.path.realpath(path)) in inputs:  # belt and braces: never write over a draft
                    raise UserError('Not writing %s: a draft of that name was read from %s. Give --cut-to another folder.' % (path, args.drafts_dir))
                write_text(path, t['shortened'])
                say('    Wrote %s: %s %s%s.' % (path, M.locale_num(t['after']), t['unit'],
                                          ', paragraph%s %s cut' % ('s' if len(t['cuts']) > 1 else '', _and_list([i + 1 for i in t['cuts']])) if t['cuts'] else ', nothing cut'))
    if report_path:
        write_text(report_path, '\n'.join(md))
        say('', 'Wrote the report to %s.' % report_path)
    else:
        say('', 'To keep these findings as a Markdown file, add --out FILE (or --cut-to DIR, which puts drafts-report.md beside the shortened drafts).')
    return 0


# ------------------------------------------------------------------ recheck
def cmd_recheck(args) -> int:
    project = load_plan(args.plan)
    pages, skipped = scan_folder(args.pages_dir, PAGE_EXTS, 'pages')
    for name, why in skipped:
        say('  skipped %s: %s.' % (name, why))
    if not pages:
        raise UserError('No programme pages to read in %s: %s' % (args.pages_dir, SAVE_PAGES_HINT))
    tz = project['profile'].get('timeZone') or 'Europe/London'
    as_of_ms = M.as_of_ms_of(dict(project, asOf=args.as_of) if args.as_of else project)
    as_of_local = M.utc_to_local(tz, as_of_ms)
    taken, report, updates = set(), [], []
    for pg in pages:
        new = M.read_programme({'name': pg['name'], 'text': pg['text']}, as_of_local, {'userZone': tz})
        old = match_page(pg['name'], new, project['programmes'], taken)
        if not old:
            report.append((pg['name'], ['Not in the plan yet: %s, %s. Run extract again to add it.' % (out(new['institution']), out(new['title']))]))
            continue
        taken.add(old['id'])
        changes = M.compare_programs(old, new)
        if changes:
            report.append(('%s (%s)' % (out(old.get('institution')), pg['name']), [out(c['text']) for c in changes]))
            updates.append((old, new))
    found = sum(len(changes) for _, changes in report)
    for name, changes in report:
        say(name)
        for c in changes:
            say('  - ' + c)
    if not report:
        say('No changes: %d page%s match the plan.' % (len(taken), '' if len(taken) == 1 else 's'))
    else:
        say('', '%d change%s found.%s' % (found, '' if found == 1 else 's', '' if args.apply else ' Run recheck again with --apply to save them into the plan, or update it in the browser app.'))
    for p in project['programmes']:
        if p['id'] not in taken and (p.get('source') or {}).get('kind') in ('html', 'mhtml', 'text'):
            say('Not checked (no saved page called %s): %s.' % (out(p['source']['name']), out(p.get('institution'))))
    if args.apply:
        if updates:
            today = args.as_of[:10] if args.as_of else M.local_day_of(M.as_of_ms_of({'profile': project['profile']}), tz)
            for old, new in updates:
                project['programmes'][project['programmes'].index(old)] = M.apply_reread(old, new, today)['programme']
            write_text(args.plan, M.serialise(project))
            say('Saved the updated plan to %s: %d programme%s re-read. Statuses, notes, dates you added and links to referees and drafts were kept; the changes are in each programme\'s history (%s).'
                % (args.plan, len(updates), '' if len(updates) == 1 else 's', today))
        else:
            say('Nothing to save in %s.' % args.plan)
    return 2 if report else 0


# ------------------------------------------------------------------ the parser
class Parser(argparse.ArgumentParser):
    """argparse that exits with status 1 (not 2) on bad input."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, '%s: error: %s\n' % (self.prog, message))


def build_parser() -> Parser:
    parser = Parser(prog='python3 -m final_call', formatter_class=argparse.RawDescriptionHelpFormatter,
                    description='Final call companion: read saved programme pages into a plan the browser app can open, and work with that plan from the command line.',
                    epilog='Run it from inside the companion folder:  cd companion && python3 -m final_call COMMAND --help\nExit status: 0 when all went well, 1 for bad input (recheck uses 2 when it finds changes).')
    sub = parser.add_subparsers(dest='command', metavar='COMMAND', parser_class=Parser)
    sub.required = True
    as_of_help = 'work as if it were this date and time in your own time zone (YYYY-MM-DD or YYYY-MM-DDTHH:MM); by default the plan\'s fixed date, else now'

    p = sub.add_parser('extract', help='read a folder of saved pages (plus tracker, referees, profile and drafts) into a plan file',
                       description='Read every .html, .htm, .mhtml, .mht, .txt and .md page in PAGES_DIR and write a plan file the browser app can open. Other files are skipped with a note.')
    p.add_argument('pages_dir', metavar='PAGES_DIR', help='folder of saved programme pages')
    p.add_argument('--tracker', metavar='CSV', help='your own tracker spreadsheet saved as CSV (any columns)')
    p.add_argument('--referees', metavar='CSV', help='your referees: a CSV with Name, Role, Type, Email and Time zone, or one per line')
    p.add_argument('--profile', metavar='JSON', help='your details (time zone, home country, degree, English test) as JSON')
    p.add_argument('--exams', metavar='ICS', help='an exam timetable or other calendar (.ics): its exam periods are added to your details as busy weeks')
    p.add_argument('--drafts', metavar='DIR', help='folder of statement drafts (.txt, .md or .docx), linked by the university named in the file name or the text')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help='fix the date the plan is worked out from (YYYY-MM-DD or YYYY-MM-DDTHH:MM); by default now')
    p.add_argument('-o', '--out', required=True, metavar='PLAN', help='the plan file to write (.json)')
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser('board', help='print the departures board', description='Print the departures board: when each application closes in your time and theirs, the time left, why that date binds and the next step.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json) from extract or the browser app')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help=as_of_help)
    p.set_defaults(func=cmd_board)

    p = sub.add_parser('arrivals', help='after you apply: when to hear, offers to reply to and late decisions',
                       description='Print the arrivals board: for each application sent, when to expect a decision or the date to reply to an offer by, what the offer says and what it would cost you, then your offers side by side and an email for any decision that is two weeks late.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help=as_of_help)
    p.set_defaults(func=cmd_arrivals)

    p = sub.add_parser('digest', help='what is due in the next few days, as plain text', description='Print what is due and what closes in the next few days: handy for a cron job or an email to yourself.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('--days', type=days_arg, default=7, help='how many days ahead to look (default 7)')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help=as_of_help)
    p.add_argument('--out', metavar='FILE', help='write the digest to this file instead of printing it')
    p.set_defaults(func=cmd_digest)

    p = sub.add_parser('export', help='write the calendar, CSVs, checklist and referee emails', description='Write applications.ics, the tracker, to-do and documents CSVs, checklist.md, in referees/ one email draft (.eml) per referee request and per reminder, and in decisions/ one per decision that is two weeks late.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('--out', required=True, metavar='DIR', help='folder to write into (made if needed)')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help=as_of_help)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser('check-drafts', help='check statement drafts against the programmes', description='Check every .txt, .md and .docx draft in DRAFTS_DIR: length against the limit in the programme\'s own unit, other universities\' names left in, placeholders, whether it names the right university and which asked-for topics it misses.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('drafts_dir', metavar='DRAFTS_DIR', help='folder of drafts')
    p.add_argument('--out', metavar='FILE', help='also write the findings as a Markdown report to FILE (with --cut-to and no --out, it goes to DIR/drafts-report.md)')
    p.add_argument('--cut-to', metavar='DIR', help='also write the shortened version of each draft for each programme there, as DRAFT-for-UNIVERSITY.txt (the cut plan\'s paragraphs left out); '
                   'it must not be the drafts folder, so no draft is ever replaced')
    p.set_defaults(func=cmd_check_drafts)

    p = sub.add_parser('recheck', help='compare freshly saved pages with the plan', description='Read the pages in PAGES_DIR again and say what changed since the plan was made, in the same words as the browser app: dates added, removed or moved (with their times and zones), statement limits and questions, references, documents, fees and entry requirements. Exit status 0 means no changes, 2 means changes were found.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('pages_dir', metavar='PAGES_DIR', help='folder of saved programme pages')
    p.add_argument('--apply', action='store_true', help="save the changes into PLAN, keeping your statuses, notes, dates you added and the programme ids, and note them in each programme's history")
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help="read the pages as at this date (YYYY-MM-DD or YYYY-MM-DDTHH:MM) and date the history entry with it; by default the plan's fixed date for reading and today for the history")
    p.set_defaults(func=cmd_recheck)

    p = sub.add_parser('report', help='write a printable HTML summary for a careers adviser', description='Write a standalone HTML page (no scripts, nothing fetched from the internet) with the board, the checks for each programme, the referee emails and the to-do list.')
    p.add_argument('plan', metavar='PLAN', help='plan file (.json)')
    p.add_argument('-o', '--out', required=True, metavar='FILE', help='HTML file to write')
    p.add_argument('--as-of', type=as_of_arg, metavar='DATE', help=as_of_help)
    p.set_defaults(func=cmd_report)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UserError as e:
        sys.stdout.flush()
        print('error: %s' % out(str(e)), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('Stopped.', file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError, IndexError, ValueError) as e:
        # Odd data in a hand-edited plan or page; set FINAL_CALL_DEBUG=1 to see the traceback.
        if os.environ.get('FINAL_CALL_DEBUG'):
            raise
        sys.stdout.flush()
        print('error: something in the input could not be handled (%s: %s). Check the files given, or set FINAL_CALL_DEBUG=1 for details.' % (type(e).__name__, out(str(e))), file=sys.stderr)
        return 1
