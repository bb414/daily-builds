"""The command line: redact, check, find, earlier and watch.

Everything happens on this computer; nothing is sent anywhere. Exit codes:
0 when everything is clean, 1 when a removed detail was found again (or a
checked file leaks), 2 when a file could not be read.
"""

import argparse
import json
import os
import re
import sys
import time

from . import js
from .docx import DocxError, docx_all_text, docx_find_list, docx_inventory, docx_redact, unzip, zip_entries
from .finders import PURPOSE_BY_ID, kinds_for_purpose
from .page import INK_WORDS, kind_short, prove_gone, words_dropped
from .pdf import PdfDoc, PdfProblem, check_groups, compute_finds, document_text, earlier_versions, open_pdf, read_back, seal_pdf, worst_page_picture
from .report import html_report, risk_label
from .rules import UNSUPPORTED, default_rules, file_kind, handover_note, output_name, parse_rules, redaction_log, to_csv
from .xlsx import WorkbookError, xlsx_all_text_from, xlsx_find_list, xlsx_inventory, xlsx_read, xlsx_redact

PICTURES = ('png', 'jpeg', 'webp', 'gif', 'heic')
PICTURE_NOTE = 'Pictures have no words to search: open it in the app and drag boxes over what to take out. A rules file\'s page boxes do not apply to pictures.'
RECORD = 'redaction record.csv'
ZIP_RESCUED = 'This file was cut short. It was read from the parts that survived; check the sealed copy against the original.'
EXTRA_KEY = {'comments': 'comments', 'changes': 'changes', 'hidden': 'hidden', 'metadata': 'metadata', 'custom': 'metadata',
             'template': 'metadata', 'templatepath': 'metadata', 'rsids': 'metadata', 'docvars': 'metadata', 'people': 'metadata',
             'thumbnail': 'metadata', 'attachments': 'attachments', 'forms': 'forms', 'scripts': 'scripts', 'layers': 'layers',
             'earlier': 'earlier', 'bookmarks': 'bookmarks', 'links': 'links', 'invisible': 'rebuildHidden',
             'hiddensheets': 'hidden', 'hiddencells': 'hidden', 'abspath': 'metadata'}
KIND_WORDS = {'box': 'Box on the page', 'page': 'Page left out'}
SAVED_VERSION = re.compile(r' version \d+ of \d+\.pdf$', re.I)
NEEDS_A_LOOK = 'needs a look'


class Unreadable(Exception):
    """A file that cannot be read, with the reason in plain English."""


def plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def fmt_bytes(n):
    """Sizes the way the app shows them."""
    if n < 1024:
        return '%d bytes' % n
    if n < 1024 * 1024:
        return ('%.1f KB' if n < 10240 else '%.0f KB') % (n / 1024)
    return ('%.2f MB' if n < 10485760 else '%.1f MB') % (n / 1024 / 1024)


def say(*lines):
    for ln in lines:
        print(ln)


# ------------------------------------------------------------ choosing files and rules

def gather(paths, skip_dirs=()):
    """Files to work on: named files as they are, folders searched (sorted,
    all the way down) for PDFs, Word documents and Excel workbooks. Folders called "sealed" and
    the output folder are left alone, so sealed copies are never sealed again.
    Returns (files, pictures found in folders, paths that do not exist)."""
    files, pictures, missing = [], [], []
    skip = {os.path.abspath(d) for d in skip_dirs if d}
    for path in paths:
        if os.path.isfile(path):
            files.append(path)
        elif os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d != 'sealed' and os.path.abspath(os.path.join(root, d)) not in skip)
                for n in sorted(names):
                    ext = os.path.splitext(n)[1].lower()
                    if ext in ('.pdf', '.docx', '.xlsx'):
                        files.append(os.path.join(root, n))
                    elif ext in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.heic'):
                        pictures.append(os.path.join(root, n))
        else:
            missing.append(path)
    return files, pictures, missing


def build_rules(args):
    """The rules file (if any), then the options typed on the command line."""
    rules = default_rules()
    if getattr(args, 'rules', None):
        try:
            with open(args.rules, encoding='utf-8-sig') as f:
                res = parse_rules(f.read())
        except (OSError, UnicodeDecodeError) as e:
            raise Unreadable('The rules file could not be read: %s.' % (getattr(e, 'strerror', None) or e))
        if not res['ok']:
            raise Unreadable(res['notes'][0])
        for note in res['notes']:
            say('Rules file: ' + note)
        rules = res['rules']
    if getattr(args, 'purpose', None):
        rules['purpose'] = args.purpose
        rules['kinds'] = kinds_for_purpose(args.purpose)
        rules['statement'] = PURPOSE_BY_ID[args.purpose]['statement']
    rules['words'] += [w for w in (getattr(args, 'word', None) or []) if js.trim(w)]
    rules['keep'] += [w for w in (getattr(args, 'keep', None) or []) if js.trim(w)]
    if getattr(args, 'dpi', None):
        rules['quality']['dpi'] = args.dpi
    if getattr(args, 'labels', False):
        rules['style']['label'] = True
    if getattr(args, 'white', False):
        rules['style']['fill'] = 'white'
    if getattr(args, 'flatten_all', False):
        rules['extras']['flattenAll'] = True
    if getattr(args, 'png', False):
        rules['quality']['format'] = 'png'
    if getattr(args, 'remove_links', False):
        rules['extras']['links'] = True
    return rules


def finder_opts(rules):
    return {'kinds': rules['kinds'], 'words': rules['words'], 'keep': rules['keep']}


def read_file(path):
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError as e:
        raise Unreadable('It could not be opened: %s.' % (e.strerror or e))
    return data, file_kind(os.path.basename(path), data)


def open_word(data):
    try:
        entries = unzip(data)
    except DocxError as e:
        raise Unreadable('This Word file could not be opened: %s' % e)
    if not any(e['name'] == 'word/document.xml' for e in entries):
        raise Unreadable('This zip is not a Word document (it has no word/document.xml inside).')
    return entries


def open_workbook(data):
    try:
        entries = unzip(data)
    except DocxError as e:
        raise Unreadable('This workbook could not be opened: %s' % e)
    try:
        xlsx_read(entries)
    except (WorkbookError, ValueError) as e:
        raise Unreadable(str(e))
    return entries


def open_doc(path, data, password):
    try:
        return PdfDoc(os.path.basename(path), data, password)
    except PdfProblem as e:
        raise Unreadable(str(e))


# What sealing really takes away, by kind of file (white text in a Word file
# is only pointed out, as in the app).
CLEANED = {'pdf': {'comments', 'metadata', 'attachments', 'forms', 'scripts', 'bookmarks', 'layers', 'links', 'earlier', 'invisible'},
           'docx': {'changes', 'comments', 'hidden', 'metadata', 'custom', 'template', 'templatepath', 'rsids', 'docvars', 'people', 'thumbnail', 'links'},
           'xlsx': {'hiddensheets', 'hiddencells', 'comments', 'abspath', 'metadata', 'thumbnail'}}


def extras_removed(items, extras, kind):
    """What else the file carried that the sealed copy leaves behind."""
    return [it['label'].lower() for it in items
            if it['id'] in CLEANED[kind] and (it['id'] == 'earlier' or js.truthy(extras.get(EXTRA_KEY.get(it['id'], ''))))]


def not_handled(kind):
    return UNSUPPORTED.get(kind, UNSUPPORTED['unknown'])


# ------------------------------------------------------------ redact

def seal_file(path, rules, out_dir, password=None, taken=None, failed_dir=None):
    """Seal one file into out_dir and prove it by reading it back. Returns a
    result dict; raises Unreadable when the file cannot be read. With
    failed_dir, a copy whose proof found something again is written there
    instead, so nobody sending everything in out_dir sends it by mistake."""
    data, kind = read_file(path)
    name = os.path.basename(path)
    if kind in PICTURES:
        return {'path': path, 'skipped': PICTURE_NOTE}
    if kind not in ('pdf', 'docx', 'xlsx'):
        raise Unreadable(not_handled(kind))
    res = {'path': path, 'name': name, 'kind': kind, 'size': len(data), 'notes': [], 'extras': []}
    if kind == 'pdf':
        doc = open_doc(path, data, password)
        try:
            finds, boxes = compute_finds(doc, rules)
            sealed = seal_pdf(doc, rules, finds, boxes)
            res['notes'] = doc.notes
            res['extras'] = extras_removed(doc.inventory, rules['extras'], 'pdf')
        finally:
            doc.close()
        out = sealed['bytes']
        res.update(rebuilt=sealed['rebuilt'], pages=sealed['pages'], log=sealed['log'])
        text, leftovers = read_back(out), []
        removed = sealed['removed']
    elif kind == 'xlsx':
        entries = open_workbook(data)
        try:
            red = xlsx_redact(entries, rules, finder_opts(rules), set())
        except ValueError as e:
            raise Unreadable('This workbook could not be opened: %s.' % e)
        out = zip_entries(red['entries'])
        back = unzip(out)
        text = xlsx_all_text_from(back)
        leftovers = [i['label'].lower() for i in xlsx_inventory(back)['items'] if i['risk'] == 'high']
        res.update(xcounts=red['counts'], log=red['log'], extras=extras_removed(xlsx_inventory(entries)['items'], rules['extras'], 'xlsx'),
                   notes=[ZIP_RESCUED] if getattr(entries, 'rescued', False) else [])
        removed = [{'text': x['text'], 'kind': x['kind']} for x in red['log']]
    else:
        entries = open_word(data)
        try:
            red = docx_redact(entries, rules, finder_opts(rules), set())
        except ValueError as e:
            raise Unreadable('This Word file could not be opened: %s.' % e)
        out = zip_entries(red['entries'])
        back = unzip(out)
        text = docx_all_text(back)
        leftovers = [i['label'].lower() for i in docx_inventory(back)['items'] if i['risk'] == 'high']
        res.update(counts=red['counts'], log=red['log'], extras=extras_removed(docx_inventory(entries)['items'], rules['extras'], 'docx'),
                   notes=[ZIP_RESCUED] if getattr(entries, 'rescued', False) else [])
        removed = [{'text': x['text'], 'kind': x['kind']} for x in red['log']]
    proof = prove_gone(removed, text)
    if proof['left'] and failed_dir:
        out_dir = failed_dir
    os.makedirs(out_dir, exist_ok=True)
    target = output_name(name, 'redacted')
    taken = taken if taken is not None else set()
    stem, ext = os.path.splitext(target)
    k = 2
    while os.path.join(out_dir, target) in taken:
        target = '%s %d%s' % (stem, k, ext)
        k += 1
    target = os.path.join(out_dir, target)
    taken.add(target)
    with open(target, 'wb') as f:
        f.write(out)
    res.update(out=target, out_size=len(out), proof=proof, leftovers=leftovers)
    return res


def describe(res):
    """The plain-English summary of one sealed file."""
    lines = [res['name'], '  Sealed copy: ' + res['out']]
    facts = fmt_bytes(res['size']) + ' before, ' + fmt_bytes(res['out_size']) + ' now'
    if res['kind'] == 'pdf':
        facts += '. ' + (plural(res['rebuilt'], 'page') + ' rebuilt, %d kept exactly' % (res['pages'] - res['rebuilt']) if res['rebuilt'] else 'every page kept exactly')
    elif res['kind'] == 'xlsx':
        c, bits = res['xcounts'], []
        if c['cells']:
            bits.append(plural(c['cells'], 'cell') + ' redacted')
        if c['emptied']:
            bits.append(plural(c['emptied'], 'hidden cell') + ' emptied')
        if c['comments']:
            bits.append('comments removed')
        if c['properties']:
            bits.append('properties cleared')
        if bits:
            facts += '. ' + ', '.join(bits).capitalize()
    else:
        c, bits = res['counts'], []
        if c['changes']:
            bits.append('tracked changes accepted')
        if c['comments']:
            bits.append('comments removed')
        if c['hidden']:
            bits.append(plural(c['hidden'], 'hidden run') + ' removed')
        if c['properties']:
            bits.append('properties cleared')
        if bits:
            facts += '. ' + ', '.join(bits).capitalize()
    lines.append('  ' + facts + '.')
    counts = {}
    for entry in res['log']:
        label = KIND_WORDS.get(entry['kind']) or kind_short(entry['kind'])
        counts[label] = counts.get(label, 0) + 1
    if counts:
        lines.append('  Taken out: ' + ', '.join('%s (%d)' % (k, n) for k, n in counts.items()) + '.')
    if res['extras']:
        lines.append('  Also removed: ' + ', '.join(dict.fromkeys(res['extras'])) + '.')
    for note in res['notes']:
        lines.append('  Note: ' + note)
    proof = res['proof']
    if proof['left']:
        lines.append('  STILL READABLE. Found again: ' + ', '.join('"%s"' % x['text'] for x in proof['left']) + '. Do not send this copy.')
    elif proof['checked']:
        lines.append('  NOTHING UNDERNEATH. Read back and searched for %s: nothing found again.' % plural(proof['checked'], 'removed detail'))
    else:
        lines.append('  Nothing was marked to take out, so there was nothing to search for.')
    if res['leftovers']:
        lines.append('  Still in this file: ' + ', '.join(res['leftovers']) + '.')
    return lines


def write_records(results, record, with_text):
    """The record of what was taken out: one per output folder, or one file
    when --record is given."""
    groups = {}
    for r in results:
        rows = [dict(e, file=r['name']) for e in r['log']]
        dest = record or os.path.join(os.path.dirname(r['out']), RECORD)
        groups.setdefault(dest, []).extend(rows)
    for dest, rows in groups.items():
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        with open(dest, 'w', encoding='utf-8', newline='') as f:
            f.write(js.from_units(redaction_log(rows, with_text)))
        say('Record of what was taken out: ' + dest + (' (it holds the removed words: keep it private)' if with_text else ''))


def seal_many(files, rules, args, out_for):
    results, unreadable, leaks, taken = [], 0, 0, set()
    for path in files:
        try:
            res = seal_file(path, rules, out_for(path), args.password, taken)
        except Exception as e:  # anything unexpected is reported for this file and the rest carry on
            unreadable += 1
            say(os.path.basename(path), '  Could not be sealed: ' + plain_error(e), '')
            continue
        if res.get('skipped'):
            say(os.path.basename(path), '  Skipped: ' + res['skipped'], '')
            continue
        say(*describe(res), '')
        results.append(res)
        leaks += len(res['proof']['left'])
    return results, unreadable, leaks


def plain_error(e):
    if isinstance(e, Unreadable):
        return str(e)
    return 'something went wrong while sealing it (%s).' % (str(e).rstrip('.') or type(e).__name__)


def cmd_redact(args):
    rules = build_rules(args)
    files, pictures, missing = gather(args.paths, [args.out])
    for p in missing:
        say(p, '  Could not be sealed: there is no such file or folder.', '')
    for p in pictures:
        say(p, '  Skipped: ' + PICTURE_NOTE, '')
    if not files and not missing:
        say('No PDFs, Word documents or Excel workbooks were found there.')
    out_for = (lambda p: args.out) if args.out else (lambda p: os.path.join(os.path.dirname(os.path.abspath(p)), 'sealed'))
    results, unreadable, leaks = seal_many(files, rules, args, out_for)
    if results:
        write_records(results, args.record, args.with_text)
        note = handover_note([{'outName': os.path.basename(r['out']), 'log': r['log']} for r in results], rules['purpose'])
        say('', 'A note to send with them:', note, '')
        if args.note:
            with open(args.note, 'w', encoding='utf-8') as f:
                f.write(note + '\n')
            say('The note is saved in ' + args.note)
    say(summary_line(results, leaks, unreadable + len(missing)))
    return 2 if unreadable or missing else (1 if leaks else 0)


def summary_line(results, leaks, unreadable):
    if leaks:
        line = '%s still readable. Look above before sending.' % plural(leaks, 'detail is', 'details are')
    else:
        taken = sum(len(r['log']) for r in results)
        line = '%s ready. %s taken out, nothing left underneath.' % (plural(len(results), 'sealed copy', 'sealed copies'), plural(taken, 'thing'))
    return line + (' %s could not be read.' % plural(unreadable, 'file') if unreadable else '')


# ------------------------------------------------------------ check

def verdict_line(c):
    """The verdict in the same words as the app's."""
    covered = sum(1 for g in c['groups'] if g['cls'] == 'covered')
    unseen = len(c['groups']) - covered
    minor = sum(1 for i in c['items'] if i['risk'] != 'high')
    if c.get('picture'):
        return {'bad': False, 'text': 'A picture cannot hide words under its boxes: what you see is what there is.'}
    if c.get('kind') in ('docx', 'xlsx'):
        if c['leaks']:
            return {'bad': True, 'text': '%s in this file %s away more than it shows.' % (plural(c['leaks'], 'risky thing'), 'gives' if c['leaks'] == 1 else 'give')}
        return {'bad': False, 'text': 'Nothing risky hidden in this file; the minor details it carries are listed below.' if minor else 'Nothing hidden in this file.'}
    if c.get('scan'):
        return {'bad': c['leaks'] > 0, 'text': 'This is a scan, so there are no words under its boxes. ' +
                ('But the file carries %s.' % plural(c['leaks'], 'other risk') if c['leaks'] else 'Nothing else hidden either.')}
    if covered:
        return {'bad': True, 'text': '%s on this file %s words that are still there.%s' % (
            plural(covered, 'black box', 'black boxes'), 'hides' if covered == 1 else 'hide', (' And %s of text nobody can see.' % plural(unseen, 'piece')) if unseen else '')}
    if unseen:
        return {'bad': True, 'text': '%s of text in this file cannot be seen on the page, but anyone can copy it out.' % plural(unseen, 'piece')}
    if c['leaks']:
        return {'bad': True, 'text': 'No words under boxes, but %s in the file %s more away.' % (plural(c['leaks'], 'risky thing'), 'gives' if c['leaks'] == 1 else 'give')}
    return {'bad': False, 'text': 'Nothing under the boxes and nothing risky hidden; the minor details it carries are listed below.' if minor
            else 'Nothing found under the boxes, and nothing hidden in the file.'}


def check_file(path, password=None, picture=False):
    c = {'path': path, 'name': os.path.basename(path), 'state': 'ready', 'items': [], 'groups': [], 'leaks': 0}
    try:
        data, kind = read_file(path)
        c['kind'] = kind
        if kind == 'pdf':
            doc = open_doc(path, data, password)
            try:
                c['items'], c['groups'], c['scan'] = doc.inventory, check_groups(doc), doc.scan
                c['dropped'] = doc.facts['droppedWords']
                if doc.rescued:
                    c['rescued'] = doc.rescued['pages']
                if picture:
                    c['picture_page'], c['picture_png'] = worst_page_picture(doc, c['groups'])
            finally:
                doc.close()
        elif kind in ('docx', 'xlsx'):
            entries = open_word(data) if kind == 'docx' else open_workbook(data)
            c['items'] = (docx_inventory if kind == 'docx' else xlsx_inventory)(entries)['items']
            if getattr(entries, 'rescued', False):
                c['notes'] = [ZIP_RESCUED]
        elif kind in PICTURES:
            c['picture'] = True
        else:
            raise Unreadable(not_handled(kind))
    except Unreadable as e:
        return dict(c, state='failed', problem=str(e))
    c['leaks'] = len(c['groups']) + sum(1 for i in c['items'] if i['risk'] == 'high' and i['id'] not in ('undercover', 'invisible'))
    c['verdict'] = verdict_line(c)
    return c


def _quoted(s):
    return s if s.startswith('"') and s.endswith('"') else '"%s"' % s


def check_lines(c):
    if c['state'] != 'ready':
        return [c['name'], '  Could not be checked: ' + c['problem']]
    lines = [c['name'], '  ' + c['verdict']['text']]
    for g in c['groups'][:12]:
        lines.append('  - %s, page %d: %s' % (INK_WORDS[g['cls']], g['page'] + 1, g['text'].replace('\n', ' / ')))
    for it in c['items']:
        if it['id'] in ('undercover', 'invisible'):
            continue
        samples = (' ' + ', '.join(_quoted(str(s)[:100]) for s in it['samples'][:4])) if it['samples'] else ''
        lines.append('  - %s: %s%s' % (risk_label(it), it['detail'], samples))
    if c.get('rescued'):
        lines.append('  This file was cut short or damaged; %s rescued and checked.' % plural(c['rescued'], 'page was', 'pages were'))
    lines += ['  ' + n for n in c.get('notes', [])]
    return lines


def cmd_check(args):
    files, pictures, missing = gather(args.paths)
    checks = [check_file(p, args.password, picture=bool(args.html)) for p in files + pictures]
    checks += [{'path': p, 'name': os.path.basename(p), 'state': 'failed', 'problem': 'There is no such file or folder.', 'groups': [], 'items': []} for p in missing]
    if args.json:
        keep = ('name', 'path', 'kind', 'state', 'problem', 'verdict', 'leaks', 'items', 'dropped', 'rescued', 'notes')
        out = [dict({k: c[k] for k in keep if k in c}, groups=[{'cls': g['cls'], 'page': g['page'] + 1, 'text': g['text'], 'box': g['box']} for g in c['groups']]) for c in checks]
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        for c in checks:
            say(*check_lines(c), '')
    if args.html:
        with open(args.html, 'w', encoding='utf-8') as f:
            f.write(html_report(checks))
        if not args.json:
            say('Report written to ' + args.html)
    if not checks and not args.json:
        say('No files were found there.')
    if any(c['state'] != 'ready' for c in checks):
        return 2
    return 1 if any(c['verdict']['bad'] for c in checks) else 0


# ------------------------------------------------------------ find

def find_rows(path, rules, password):
    data, kind = read_file(path)
    name = os.path.basename(path)
    if kind == 'pdf':
        doc = open_doc(path, data, password)
        try:
            finds, boxes = compute_finds(doc, rules)
            if doc.rescued:
                say('%s: %s' % (name, doc.notes[0]))
        finally:
            doc.close()
        rows = [{'file': name, 'where': 'page %d' % (f['page'] + 1), 'kind': f['kind'], 'why': f['why'], 'text': f['text']} for f in finds]
        for b in boxes:
            marked = b['source'] == 'marked'
            rows.append({'file': name, 'where': 'page %d' % (b['page'] + 1), 'kind': 'covered' if marked else 'box',
                         'why': 'Marked for redaction in another program' if marked else 'A box on every page', 'text': ''})
        return rows
    if kind in ('docx', 'xlsx'):
        entries = open_word(data) if kind == 'docx' else open_workbook(data)
        if getattr(entries, 'rescued', False):
            say('%s: %s' % (name, ZIP_RESCUED))
        if kind == 'docx':
            return [{'file': name, 'where': '%s paragraph %d' % (f['partLabel'], f['para'] + 1), 'kind': f['kind'], 'why': f['why'], 'text': f['text']}
                    for f in docx_find_list(entries, rules, finder_opts(rules))]
        return [{'file': name, 'where': f['where'], 'kind': f['kind'], 'why': f['why'], 'text': f['text']}
                for f in xlsx_find_list(entries, rules, finder_opts(rules))['list']]
    raise Unreadable(('Skipped. ' + PICTURE_NOTE) if kind in PICTURES else not_handled(kind))


def cmd_find(args):
    rules = build_rules(args)
    files, pictures, missing = gather(args.paths)
    rows, bad = [], len(missing)
    for p in missing:
        say('%s: there is no such file or folder.' % p)
    for p in pictures:
        say('%s: skipped. %s' % (p, PICTURE_NOTE))
    for p in files:
        try:
            rows += find_rows(p, rules, args.password)
        except Unreadable as e:
            say('%s: %s' % (os.path.basename(p), e))
            bad += 1
    cols = [{'label': 'File', 'key': 'file'}, {'label': 'Page or part', 'key': 'where'},
            {'label': 'What', 'get': lambda r: kind_short(r['kind'])}, {'label': 'Why', 'key': 'why'}, {'label': 'Text', 'key': 'text'}]
    if args.csv:
        with open(args.csv, 'w', encoding='utf-8', newline='') as f:
            f.write(js.from_units(to_csv(rows, cols)))
        say('%s written to %s' % (plural(len(rows), 'thing to take out', 'things to take out'), args.csv))
    else:
        table = [[c['label'] for c in cols]] + [[js.string(c['get'](r) if 'get' in c else r[c['key']]).replace('\n', ' / ') for c in cols] for r in rows]
        widths = [min(40, max(len(row[i]) for row in table)) for i in range(len(cols))]
        for k, row in enumerate(table):
            say('  '.join((cell if len(cell) <= 40 else cell[:39] + '…').ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
            if k == 0:
                say('  '.join('-' * w for w in widths))
        say('', plural(len(rows), 'thing') + ' would be taken out.')
    return 2 if bad else 0


# ------------------------------------------------------------ earlier

def cmd_earlier(args):
    """Each file is handled on its own, so one unreadable file does not stop
    the rest; the exit code is the worst of them (2 unreadable, 1 an earlier
    version says more, 0 nothing earlier says more). Folders are searched for
    PDFs, as the other commands do; only PDFs keep earlier versions. Copies
    this command saved before ("... version 1 of 2.pdf") are passed over in
    folders, so running it twice does not unpack them again."""
    worst, paths = 0, []
    for path in args.files:
        if os.path.isdir(path):
            paths += [f for f in gather([path], [args.out])[0] if f.lower().endswith('.pdf') and not SAVED_VERSION.search(os.path.basename(f))]
        else:
            paths.append(path)
    if not paths:
        say('No PDFs were found there.')
    for n, path in enumerate(paths):
        if n:
            say('')
        worst = max(worst, earlier_file(path, args))
    return worst


def earlier_file(path, args):
    name = os.path.basename(path)
    if not os.path.exists(path):
        say(path + ': there is no such file or folder.')
        return 2
    try:
        data, kind = read_file(path)
        if kind != 'pdf':
            raise Unreadable('Only PDFs keep earlier versions inside them like this, and this is not a PDF.')
        latest = open_pdf(data, args.password)
    except (Unreadable, PdfProblem) as e:
        say(name + ': ' + str(e))
        return 2
    try:
        latest_text = document_text(latest)
    finally:
        latest.close()
    versions = earlier_versions(data, args.password)
    total = len(versions) + 1
    if not versions:
        say('%s: only one version is saved in this file; there is nothing earlier.' % name)
        return 0
    out_dir = args.out or os.path.dirname(os.path.abspath(path))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(name)[0]
    found = 0
    say('%s holds %s saved before the latest.' % (name, plural(len(versions), 'earlier version')))
    for v in versions:
        target = os.path.join(out_dir, '%s version %d of %d.pdf' % (stem, v['number'], total))
        with open(target, 'wb') as f:
            f.write(v['data'])
        dropped = words_dropped(v['text'], latest_text)
        found += bool(dropped)
        say('', 'Version %d of %d (%s, %s): saved as %s' % (v['number'], total, plural(v['pages'], 'page'), fmt_bytes(len(v['data'])), target))
        say('  Words only this version has: ' + (' '.join(dropped) if dropped else 'none; it has the same words as the latest.'))
    return 1 if found else 0


# ------------------------------------------------------------ watch

def cmd_watch(args):
    rules = build_rules(args)
    if not os.path.isdir(args.folder):
        say('%s is not a folder.' % args.folder)
        return 2
    seen, worst, quiet = {}, 0, False
    say('Watching %s; sealed copies go to %s.%s' % (args.folder, args.out, '' if args.once else ' Press Ctrl+C to stop.'))
    try:
        while True:
            code, busy = watch_pass(args, rules, seen)
            worst = max(worst, code)
            # Say so when a look finds nothing to do, so a silent screen is never
            # mistaken for a stuck program; while watching, say it once per quiet
            # spell rather than every few seconds.
            if not busy and not quiet:
                say('Nothing new or changed in %s.' % args.folder)
            quiet = not busy
            if args.once:
                return worst
            time.sleep(max(1.0, args.interval))
    except KeyboardInterrupt:
        say('Stopped watching.')
        return 0


def watch_pass(args, rules, seen):
    """One look at the folder: seal anything new or changed (by size and time
    of last change). Without --once a file must look the same on two looks
    in a row first, so a file still being copied in is not sealed half done.
    Returns (exit code, whether anything was sealed, tried or is waiting).

    A copy whose proof finds something again goes into a "needs a look"
    folder inside the output folder, never beside the good copies, because
    people often send the whole output folder without opening each file."""
    files, _, _ = gather([args.folder], [args.out])
    failed_dir = os.path.join(args.out, NEEDS_A_LOOK)
    worst, busy, taken = 0, False, set()
    for path in files:
        st = os.stat(path)
        stamp = (st.st_size, st.st_mtime_ns)
        before = seen.get(path)
        if before and before[0] == stamp and before[1]:
            continue
        if not args.once and (not before or before[0] != stamp):
            seen[path] = (stamp, False)
            busy = True
            continue
        seen[path] = (stamp, True)
        name = output_name(os.path.basename(path), 'redacted')
        if any(os.path.exists(t) and os.path.getmtime(t) >= st.st_mtime for t in (os.path.join(args.out, name), os.path.join(failed_dir, name))):
            continue  # sealed on an earlier run and not changed since
        busy = True
        try:
            res = seal_file(path, rules, args.out, args.password, taken, failed_dir)
        except Exception as e:  # one bad file must not stop the watching
            say('%s: could not be sealed: %s' % (os.path.basename(path), plain_error(e)))
            worst = 2
            continue
        if res.get('skipped'):
            continue
        proof = res['proof']
        rescued = ''.join(' ' + n for n in res['notes'] if 'cut short' in n)
        if proof['left']:
            # A copy sealed on an earlier look, before the file changed, may
            # still sit in the output folder under the usual name: say so.
            older = os.path.join(args.out, name)
            say('%s: NOT SAFE TO SEND. After sealing, %s could still be read: %s. The copy was put in %s, away from the sealed copies; '
                'do not send it.%s%s' % (res['name'], plural(len(proof['left']), 'detail'), ', '.join('"%s"' % x['text'] for x in proof['left']), res['out'],
                                       ' The copy in %s was made from the file before it changed.' % older if os.path.exists(older) else '', rescued))
        else:
            say('%s: sealed as %s, %s taken out, nothing underneath.%s' % (res['name'], os.path.basename(res['out']), plural(len(res['log']), 'thing'), rescued))
        append_record(os.path.join(args.out, RECORD), [dict(e, file=res['name']) for e in res['log']], args.with_text)
        worst = max(worst, 1 if proof['left'] else 0)
    return worst, busy


def append_record(dest, rows, with_text):
    text = js.from_units(redaction_log(rows, with_text))
    if os.path.exists(dest):
        text = text.split('\r\n', 1)[1]
    with open(dest, 'a', encoding='utf-8', newline='') as f:
        f.write(text)


# ------------------------------------------------------------ arguments

def _rule_options(p):
    g = p.add_argument_group('what to take out')
    g.add_argument('--rules', metavar='FILE', help='a rules file saved from the app ("Save these choices for next time") or by hand')
    g.add_argument('--purpose', choices=sorted(PURPOSE_BY_ID), help='what the document is for: landlord (proof of income or address, the default), '
                   'official (one detail for an employer or university), public (sharing with strangers) or anonymise (coursework or research)')
    g.add_argument('--word', action='extend', nargs='+', metavar='TEXT', help='your own words to take out, such as a name; put quotes round words with spaces')
    g.add_argument('--keep', action='extend', nargs='+', metavar='TEXT', help='words that must never be taken out')
    g.add_argument('--password', metavar='PASSWORD', help='the password of a locked PDF (it stays on this computer)')


def _seal_options(p):
    g = p.add_argument_group('how the sealed copy looks')
    g.add_argument('--dpi', type=int, choices=(150, 200, 300), help='sharpness of rebuilt pages: 150 for screens, 200 (the default) for screens and printing, 300 for small print')
    g.add_argument('--labels', action='store_true', help='write what was taken out, such as [Sort code], on each box')
    g.add_argument('--white', action='store_true', help='white boxes instead of black ones')
    g.add_argument('--flatten-all', action='store_true', help='rebuild every page as a picture, not just pages with something taken out')
    g.add_argument('--png', action='store_true', help='rebuild pages as PNG pictures (sharper, larger files) instead of JPEG')
    g.add_argument('--remove-links', action='store_true', help='take out every clickable link and link address (normally links stay, unless they hold something taken out)')
    g.add_argument('--with-text', action='store_true', help='put the removed words in the record too (then keep the record private)')


def parser():
    top = argparse.ArgumentParser(prog='python -m underneath', description='Nothing underneath, on your own computer: redact PDFs, Word documents and Excel workbooks so the '
                                  'words are really gone, and check files other people redacted. Nothing is sent anywhere.')
    sub = top.add_subparsers(dest='command', metavar='COMMAND', required=True)
    p = sub.add_parser('redact', help='make sealed copies with personal details taken out', description='Make a sealed copy of each PDF, Word document and Excel workbook, '
                       'read it back to prove the details are gone, and write a record of what was taken out. Exit code 0: all clean; '
                       '1: something taken out was found again; 2: a file could not be read.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='files or folders (folders are searched for PDFs, Word documents and Excel workbooks)')
    _rule_options(p)
    _seal_options(p)
    p.add_argument('--out', metavar='FOLDER', help='where the sealed copies go (normally a folder called "sealed" next to each file)')
    p.add_argument('--record', metavar='FILE.csv', help='where to write the record (normally "redaction record.csv" in the output folder)')
    p.add_argument('--note', metavar='FILE.txt', help='also save the note to send with the files (it says what kind of thing was taken out, never the details)')
    p.set_defaults(run=cmd_redact)
    p = sub.add_parser('check', help='look for words left under black boxes and other leaks in files someone else redacted',
                       description='Read each file the way anyone who receives it could, and say what it still gives away. '
                       'Exit code 0: nothing found; 1: something leaks; 2: a file could not be read.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='files or folders')
    p.add_argument('--html', metavar='REPORT.html', help='also write a report as a web page, with pictures of the leaking pages')
    p.add_argument('--json', action='store_true', help='print the findings as JSON instead of sentences')
    p.add_argument('--password', metavar='PASSWORD', help='the password of a locked PDF')
    p.set_defaults(run=cmd_check)
    p = sub.add_parser('find', help='list everything that would be taken out, without changing anything',
                       description='List what redact would take out of each file. Nothing is written except the --csv file.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='files or folders')
    _rule_options(p)
    p.add_argument('--csv', metavar='FILE', help='write the list as a spreadsheet (CSV) instead of a table (it holds the words: keep it private)')
    p.set_defaults(run=cmd_find)
    p = sub.add_parser('earlier', help='save the earlier versions a PDF keeps inside it, and show what they say that the latest does not',
                       description='A PDF edited and saved again often keeps the earlier version inside. This saves each one as its own file '
                       '("<name> version 1 of 2.pdf" and so on). Exit code 0: nothing earlier says more; 1: an earlier version has words the latest does not; '
                       '2: a file could not be read.')
    p.add_argument('files', nargs='+', metavar='PATH', help='PDFs to look inside, or folders to search for PDFs')
    p.add_argument('--out', metavar='FOLDER', help='where to save them (normally the folder the PDF is in)')
    p.add_argument('--password', metavar='PASSWORD', help='the password of a locked PDF')
    p.set_defaults(run=cmd_earlier)
    p = sub.add_parser('watch', help='seal anything put in a "to send" folder', description='Keep an eye on a folder and seal each new or changed '
                       'PDF, Word document or Excel workbook into the output folder, one line per file. A copy that still shows something '
                       'it should not goes into a "needs a look" folder inside the output folder instead, so it is never sent by mistake.')
    p.add_argument('folder', metavar='FOLDER', help='the folder to watch')
    p.add_argument('--out', metavar='FOLDER', required=True, help='where the sealed copies go')
    p.add_argument('--interval', type=float, default=5, metavar='SECONDS', help='how often to look (default: every 5 seconds)')
    p.add_argument('--once', action='store_true', help='look once, seal what is there, and stop')
    _rule_options(p)
    _seal_options(p)
    p.set_defaults(run=cmd_watch)
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except Unreadable as e:
        say(str(e))
        return 2


if __name__ == '__main__':
    sys.exit(main())
