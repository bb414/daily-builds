"""Ghost deck from the command line: review a deck before it goes out.

Run from the companion/ folder:

    python3 -m ghostdeck review DECK [settings] [--format text|md|csv|json|html] [-o FILE]
    python3 -m ghostdeck batch FOLDER [-o report.html] [--csv issues.csv] [settings]
    python3 -m ghostdeck versions V1 V2 [V3 ...] [-o FILE.md] [settings]
    python3 -m ghostdeck gate DECK [--max-high 0] [--max-medium N] [settings]
    python3 -m ghostdeck skeleton OUTLINE -o ghost.pptx
    python3 -m ghostdeck retitle DECK TITLES.csv -o NEW.pptx
    python3 -m ghostdeck template [-o FILE]

Settings: --minutes N, --mode live|read, --wpm N, --speakers "A,B,C",
--appendix-from auto|none|N and --include-hidden.
"""

import argparse
import csv
import io
import json
import os
import sys
import textwrap

from . import model, report, versions
from .dump import dump_bytes
from .skeleton import write_skeleton
from .versions import PRIORITIES, where

DECK_EXTENSIONS = ('.pptx', '.odp', '.md', '.txt', '.csv')
VERDICT_LINE = {
    'ready': 'Ready to send: nothing that has to be fixed first.',
    'nearly': 'Nearly there: no blockers, but more than three issues worth fixing.',
    'not-yet': 'Not yet: fix the "Fix first" issues before it goes out.',
}
WIDTH = 88


class CliError(Exception):
    """A problem with a file, reported in one line with exit status 2."""

    def __init__(self, where, reason):
        super().__init__('%s: %s' % (where, reason))
        self.reason = reason


# ----------------------------------------------------------------------
# Reading and writing files
# ----------------------------------------------------------------------
def read_bytes(path):
    try:
        with open(path, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        raise CliError(path, 'no such file') from None
    except IsADirectoryError:
        raise CliError(path, 'is a folder, not a file') from None
    except PermissionError:
        raise CliError(path, 'permission denied') from None
    except OSError as e:
        raise CliError(path, 'cannot be read (%s)' % (e.strerror or e)) from None


def load(path):
    """Read a deck, outline or CSV: (bytes, deck)."""
    data = read_bytes(path)
    try:
        return data, model.read_any(data, os.path.basename(path))
    except model.DeckError as e:
        raise CliError(path, e.message) from None


def review(path, settings):
    """Read and review one file: {'name', 'path', 'bytes', 'deck', 'analysis'}."""
    data, deck = load(path)
    try:
        analysis = model.analyse(deck, settings)
    except model.DeckError as e:
        raise CliError(path, e.message) from None
    except Exception as e:  # a fault in the checks themselves; say so plainly
        raise CliError(path, 'the review stopped on an internal error (%s: %s)' % (type(e).__name__, e)) from None
    return {'name': os.path.basename(path), 'path': path, 'bytes': data, 'deck': deck, 'analysis': analysis}


def write_output(path, content):
    """Write text (str) or bytes to path, or text to stdout when path is None or '-'."""
    if path in (None, '-'):
        sys.stdout.write(content if isinstance(content, str) else content.decode('utf-8'))
        return
    try:
        if isinstance(content, str):
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(content)
        else:
            with open(path, 'wb') as f:
                f.write(content)
    except OSError as e:
        raise CliError(path, 'cannot be written (%s)' % (e.strerror or e)) from None


def settings_of(args):
    """The review settings given on the command line; the model fills in the rest."""
    s = {}
    for key, attr in (('minutes', 'minutes'), ('mode', 'mode'), ('wpm', 'wpm'), ('speakers', 'speakers'), ('appendixFrom', 'appendix_from')):
        if getattr(args, attr, None) is not None:
            s[key] = getattr(args, attr)
    if getattr(args, 'include_hidden', False):
        s['includeHidden'] = True
    if getattr(args, 'brief', None):
        s['brief'] = model.decode_text(read_bytes(args.brief))
    return s


# ----------------------------------------------------------------------
# review
# ----------------------------------------------------------------------
def _wrap(text, indent):
    return textwrap.fill(text, WIDTH, initial_indent=indent, subsequent_indent=indent, break_on_hyphens=False)


def _storyline_lines(a):
    lines = []
    for x in a['slides']:
        if x['hidden'] and not x['presented']:
            continue
        mark, note = ' ', ''
        if x['verdict'] in report.VERDICT_NOTE and x['verdict'] != 'action':
            mark, note = 'x', '  <- ' + report.VERDICT_NOTE[x['verdict']]
        elif x['verdict'] in ('structural', 'appendix'):
            note = '  [%s]' % ('appendix' if x['inAppendix'] else x['role'])
        lines.append(' %s %3d  %s%s' % (mark, x['n'], x['title'] or '(no title)', note))
    return lines


def _timing_lines(a):
    t = a['timing']
    lines = [report.timing_sentence(a)]
    if a['settings']['mode'] == 'live':
        lines.append('%d of %d slides timed from speaker notes; the rest are estimates.' % (t['fromNotes'], len(t['rows'])))
        for sp in t['speakers']:
            lines.append('%s: slides %s, about %s%s.' % (sp['name'], model.list_slides(sp['slides']) or 'none', model.fmt_duration(sp['secs']),
                                                         ' (takes over mid-section)' if sp.get('handoverMidSection') else ''))
    return lines


def text_report(entry):
    a = entry['analysis']
    sm = a['summary']
    c = sm['counts']
    out = ['Ghost deck review: %s' % entry['name']]
    if a['deckTitle'] and a['deckTitle'] != entry['name']:
        out.append('"%s"' % a['deckTitle'])
    out += ['', VERDICT_LINE[sm['verdict']],
            '%d slides: %d presented, %d in the appendix, %d hidden.' % (sm['slides'], sm['presented'], sm['appendix'], sm['hidden']),
            '%d of %d content titles make a point.' % (sm['actionTitles'], sm['checkedTitles']),
            'Issues: %d fix first, %d fix, %d consider.' % (c['high'], c['medium'], c['low'])]
    for w in a['warnings']:
        out.append(_wrap('Note: ' + w['message'], ''))
    out += ['', 'Storyline, read title by title (x = says no point)'] + _storyline_lines(a)
    for sev, label in PRIORITIES:
        found = [it for it in a['issues'] if it['severity'] == sev]
        if not found:
            continue
        out += ['', '%s (%d)' % (label, len(found))]
        for it in found:
            out.append('  - %s: %s' % (where(it), it['label']))
            out.append(_wrap(it['message'], '    '))
            out.append(_wrap('Fix: ' + it['fix'], '    '))
    out += ['', 'Timing'] + [_wrap(s, '  ') for s in _timing_lines(a)]
    return '\n'.join(out) + '\n'


def markdown_report(entry):
    a = entry['analysis']
    out = [model.storyline_markdown(a, {}).rstrip('\n'), '', '## Issues', '']
    for it in a['issues']:
        out.append('- **%s**, %s (%s): %s Fix: %s' % (model.SEV_LABEL[it['severity']], where(it).lower(), it['label'], it['message'], it['fix']))
    if not a['issues']:
        out.append('No issues found.')
    return '\n'.join(out) + '\n'


def cmd_review(args):
    settings = settings_of(args)
    if args.format == 'json':
        out = dump_bytes(read_bytes(args.deck), os.path.basename(args.deck), settings)
        if 'error' in out:
            raise CliError(args.deck, out['error']['message'] or 'the review stopped on an internal error')
        content = json.dumps(out, indent=1, ensure_ascii=False) + '\n'
    else:
        entry = review(args.deck, settings)
        if args.format == 'csv':
            content = model.issues_csv(entry['analysis'], {})
        elif args.format == 'md':
            content = markdown_report(entry)
        elif args.format == 'html':
            content = report.render([entry])
        else:
            content = text_report(entry)
    write_output(args.output, content)
    return 0


# ----------------------------------------------------------------------
# batch
# ----------------------------------------------------------------------
def deck_files(folder, exclude=()):
    """Deck files directly inside folder, sorted by name; lock and hidden files left out."""
    try:
        names = sorted(os.listdir(folder), key=lambda n: (n.lower(), n))
    except FileNotFoundError:
        raise CliError(folder, 'no such folder') from None
    except NotADirectoryError:
        raise CliError(folder, 'is a file, not a folder') from None
    except OSError as e:
        raise CliError(folder, 'cannot be read (%s)' % (e.strerror or e)) from None
    skip = {os.path.realpath(p) for p in exclude if p}
    out = []
    for n in names:
        path = os.path.join(folder, n)
        if n.startswith(('.', '~$')) or not n.lower().endswith(DECK_EXTENSIONS) or not os.path.isfile(path):
            continue
        if os.path.realpath(path) not in skip:
            out.append(path)
    return out


def combined_csv(entries):
    """Every deck's issues in one CSV, with the deck's name first."""
    lines = []
    for e in entries:
        rows = list(csv.reader(io.StringIO(model.issues_csv(e['analysis'], {}), newline='')))
        if not lines:
            lines.append(model.csv_line(['Deck'] + rows[0]))
        lines += [model.csv_line([e['name']] + r) for r in rows[1:]]
    if not lines:
        lines.append(model.csv_line(['Deck', 'Slide', 'Priority', 'Area', 'Check', 'Issue', 'Suggested fix', 'Status', 'Note']))
    return '\r\n'.join(lines) + '\r\n'


def cmd_batch(args):
    settings = settings_of(args)
    files = deck_files(args.folder, exclude=(args.output, args.csv, args.brief))
    if not files:
        raise CliError(args.folder, 'no decks found (looked for %s files)' % ', '.join(DECK_EXTENSIONS))
    entries, skipped = [], []
    for path in files:
        try:
            entries.append(review(path, settings))
        except CliError as e:
            skipped.append((os.path.basename(path), e.reason))
    for e in entries:
        sm = e['analysis']['summary']
        print('%-40s %-13s %d fix first, %d fix, %d consider' % (e['name'], report.VERDICT[sm['verdict']], sm['counts']['high'],
                                                                sm['counts']['medium'], sm['counts']['low']))
    for name, reason in skipped:
        print('%-40s skipped: %s' % (name, reason))
    write_output(args.output, report.render(entries, skipped))
    print('Wrote %s (%d reviewed, %d skipped).' % (args.output, len(entries), len(skipped)))
    if args.csv:
        write_output(args.csv, combined_csv(entries))
        print('Wrote %s.' % args.csv)
    return 0


# ----------------------------------------------------------------------
# versions, gate
# ----------------------------------------------------------------------
def cmd_versions(args):
    settings = settings_of(args)
    reviews = [review(p, settings) for p in args.decks]
    diffs = [versions.compare(a, b) for a, b in zip(reviews, reviews[1:])]
    if args.output:
        write_output(args.output, versions.render_markdown(diffs))
        print('Wrote %s.' % args.output)
    else:
        sys.stdout.write(versions.render_text(diffs))
    return 0


def cmd_gate(args):
    entry = review(args.deck, settings_of(args))
    counts = entry['analysis']['summary']['counts']
    limits = [('high', args.max_high, 'fix-first'), ('medium', args.max_medium, 'fix')]
    blocking = [(sev, limit, word) for sev, limit, word in limits if limit is not None and counts[sev] > limit]
    summary = '%d fix first, %d fix, %d consider' % (counts['high'], counts['medium'], counts['low'])
    if not blocking:
        print('PASS %s: %s.' % (entry['name'], summary))
        return 0
    print('BLOCKED %s: %s.' % (entry['name'], '; '.join('%d %s %s (at most %d allowed)' % (counts[s], w, 'issue' if counts[s] == 1 else 'issues', lim)
                                                       for s, lim, w in blocking)))
    for sev, _, _ in blocking:
        for it in entry['analysis']['issues']:
            if it['severity'] == sev:
                print('  - %s: %s' % (where(it), it['label']))
                print(_wrap(it['message'], '    '))
    return 1


# ----------------------------------------------------------------------
# skeleton, retitle, template
# ----------------------------------------------------------------------
def cmd_skeleton(args):
    _, deck = load(args.outline)
    if deck['kind'] in ('pptx', 'odp'):
        raise CliError(args.outline, 'skeleton needs a Markdown or text outline or a ghost-deck CSV, not a deck')
    try:
        write_skeleton(deck, args.output)
    except OSError as e:
        raise CliError(args.output, 'cannot be written (%s)' % (e.strerror or e)) from None
    sections = len({s['section'] for s in deck['slides'] if s['section']})
    print('Wrote %s: %d slides from the outline%s.' % (args.output, len(deck['slides']),
                                                         ', in %d sections' % sections if sections else ''))
    return 0


def read_new_titles(path):
    """{slide number: new title} from a CSV with Slide and New title (or Title) columns."""
    rows = model.parse_csv(model.decode_text(read_bytes(path)))['rows']
    filled = [(i, r) for i, r in enumerate(rows, 1) if any(model.norm(c) for c in r)]
    head = [model.norm(h).lower() for h in filled[0][1]] if filled else []
    if 'slide' not in head or not ({'new title', 'title'} & set(head)):
        raise CliError(path, 'needs a "Slide" column and a "New title" (or "Title") column')
    sc = head.index('slide')
    tc = head.index('new title') if 'new title' in head else head.index('title')
    titles, problems = {}, []
    for i, r in filled[1:]:
        cell = model.norm(r[sc]) if sc < len(r) else ''
        title = model.norm(r[tc]) if tc < len(r) else ''
        if not cell.isdigit() or not cell.isascii():
            problems.append('Row %d: "%s" is not a slide number, so it was skipped.' % (i, cell))
        elif title:
            titles[int(cell)] = title
    return titles, problems


def cmd_retitle(args):
    data, deck = load(args.deck)
    if deck['kind'] != 'pptx':
        raise CliError(args.deck, 'retitle needs a .pptx deck')
    new_titles, problems = read_new_titles(args.titles)
    known = {s['n']: s for s in deck['slides']}
    try:
        result = model.retitle_pptx(data, deck, new_titles)
    except model.DeckError as e:
        raise CliError(args.deck, e.message) from None
    write_output(args.output, result['bytes'])
    for p in problems:
        print(p)
    for n in sorted(new_titles):
        if n not in known:
            print('No slide %d in %s.' % (n, os.path.basename(args.deck)))
        elif n in result['skipped']:
            print('Slide %d: could not be changed, because its title is not in a text box this tool can edit.' % n)
        elif n not in result['changed']:
            print('Slide %d: already has that title.' % n)
    if result['changed']:
        print('Changed the title on %s %s.' % ('slide' if len(result['changed']) == 1 else 'slides', model.list_slides(result['changed'])))
    else:
        print('No titles changed.')
    print('Wrote %s.' % args.output)
    return 0


# ----------------------------------------------------------------------
# annotate: the review as comments inside a copy of the deck
# ----------------------------------------------------------------------
def cmd_annotate(args):
    data, deck = load(args.deck)
    if deck['kind'] != 'pptx':
        raise CliError(args.deck, 'annotate needs a .pptx deck')
    settings, marks, new_titles = settings_of(args), {}, {}
    if args.review:
        rv = load_review(args.review)
        settings = dict(rv['settings'], **settings)
        marks, new_titles = rv['marks'], {int(k): v for k, v in rv['newTitles'].items() if str(k).isdigit()}
    if args.titles:
        extra, problems = read_new_titles(args.titles)
        new_titles.update(extra)
        for p in problems:
            print(p)
    analysis = model.analyse(deck, settings)
    from datetime import datetime, timezone
    when = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000')
    try:
        result = model.export_pptx(data, deck, analysis, {'newTitles': new_titles, 'marks': marks, 'comments': True, 'when': when})
    except model.DeckError as e:
        raise CliError(args.deck, e.message) from None
    write_output(args.output, result['bytes'])
    print('Wrote %s: %d comments on %d slides%s.' % (args.output, result['comments'], len(result['commented']),
                                                    (', new title on slide ' if len(result['changed']) == 1 else ', new titles on slides ')
                                                    + model.list_slides(result['changed']) if result['changed'] else ''))
    if result['skipped']:
        print(('Slide %s has no title box, so its new title was not written.' if len(result['skipped']) == 1
               else 'Slides %s have no title box, so their new titles were not written.') % model.list_slides(result['skipped']))
    return 0


# ----------------------------------------------------------------------
# rehearsals: timed runs from one or more saved reviews
# ----------------------------------------------------------------------
def load_review(path):
    """A saved review (.json from the browser app)."""
    try:
        return model.read_project(read_bytes(path))
    except model.DeckError as e:
        raise CliError(path, e.message) from None


def cmd_rehearsals(args):
    reviews = [(p, load_review(p)) for p in args.reviews]
    first = reviews[0][1]
    settings = dict(first['settings'], **settings_of(args))
    new_titles = first['newTitles']
    analysis = model.analyse(first['deck'], settings, {'newTitles': new_titles})
    titles = [s['title'] for s in first['deck']['slides']]
    runs = []
    for path, rv in reviews:
        if [s['title'] for s in rv['deck']['slides']] != titles:
            print('Note: %s is a review of a different version of the deck; its runs are matched by slide number.' % os.path.basename(path))
        for r in rv['rehearsals']:
            runs.append(dict(r, source=os.path.basename(path)))
    runs.sort(key=lambda r: r['at'])
    if not runs:
        raise CliError(args.reviews[0], 'has no timed runs yet: use "Start a timed run" on the Rehearse step, then save the review')
    summary = model.rehearsal_summary(analysis, runs)
    out = ['Timed runs of %s (%s slot)' % (analysis['deckTitle'] or analysis['deckName'], model.fmt_time(analysis['timing']['limit'])), '']
    for r, info in zip(runs, summary['runs']):
        out.append('  %-7s %s  %s%s  %s' % (info['label'], model.fmt_time(info['total']).rjust(6), (r['at'][:16].replace('T', ' ') or '').ljust(16),
                                          '' if info['complete'] else '  (stopped early)', r['source']))
    out += ['', summary['advice'], '']
    timed = {}
    for r in runs:
        for x in r['slides']:
            timed.setdefault(x['n'], []).append(x['secs'])
    out.append('  Slide  Planned  Average  Last run  Title')
    last = {row['n']: row for row in summary['last']['rows']}
    for row in analysis['timing']['rows']:
        got = timed.get(row['n'], [])
        avg = model.fmt_time(sum(got) / len(got)) if got else '-'
        lr = last[row['n']]['actual']
        out.append('  %5s  %7s  %7s  %8s  %s' % (row['n'], model.fmt_time(row['secs']), avg, model.fmt_time(lr) if lr is not None else '-',
                                                 model.clip(model.effective_title(analysis, new_titles, row['n']) or '(no title)', 60)))
    print('\n'.join(out))
    if args.csv:
        write_output(args.csv, model.rehearsal_csv(analysis, runs, new_titles))
        print('\nWrote %s.' % args.csv)
    return 0


def cmd_template(args):
    # with a byte order mark first, as the app's download has, so Excel reads it as UTF-8
    write_output(args.output, '\ufeff' + model.template_csv())
    if args.output not in (None, '-'):
        print('Wrote %s.' % args.output)
    return 0


# ----------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------
def _appendix_from(value):
    v = value.strip().lower()
    if v in ('auto', 'none') or (v.isdigit() and v.isascii() and int(v) >= 1):
        return v if v in ('auto', 'none') else int(v)
    raise argparse.ArgumentTypeError('use auto, none or a slide number')


def _count(value):
    if value.isdigit() and value.isascii():
        return int(value)
    raise argparse.ArgumentTypeError('use a whole number, 0 or more')


def build_parser():
    settings = argparse.ArgumentParser(add_help=False)
    g = settings.add_argument_group('review settings')
    g.add_argument('--minutes', type=float, help='time slot in minutes (default 10)')
    g.add_argument('--mode', choices=('live', 'read'), help='live: presented (default); read: sent round to read')
    g.add_argument('--wpm', type=float, help='speaking rate for the notes, in words a minute (default 140)')
    g.add_argument('--speakers', help='speakers in speaking order, comma separated, e.g. "Ava,Ben,Cara"')
    g.add_argument('--appendix-from', type=_appendix_from, metavar='auto|none|N', help='where the appendix starts (default auto)')
    g.add_argument('--include-hidden', action='store_true', help='count hidden slides as presented')
    g.add_argument('--brief', metavar='FILE', help='a text file with the case brief or the client\'s questions, to check each one is answered')

    parser = argparse.ArgumentParser(prog='ghostdeck', description='Review a slide deck before it goes out: storyline, slides, numbers and timing.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='COMMAND')

    p = sub.add_parser('review', parents=[settings], help='review one deck, outline or ghost-deck CSV')
    p.add_argument('deck', metavar='DECK')
    p.add_argument('--format', choices=('text', 'md', 'csv', 'json', 'html'), default='text', help='report format (default text)')
    p.add_argument('-o', '--output', metavar='FILE', help='write the report here instead of printing it')
    p.set_defaults(run=cmd_review)

    p = sub.add_parser('batch', parents=[settings], help='review every deck in a folder into one HTML report')
    p.add_argument('folder', metavar='FOLDER')
    p.add_argument('-o', '--output', metavar='FILE', default='report.html', help='HTML report to write (default report.html)')
    p.add_argument('--csv', metavar='FILE', help='also write every issue to one CSV, deck name first')
    p.set_defaults(run=cmd_batch)

    p = sub.add_parser('versions', parents=[settings], help='compare successive versions of the same deck')
    p.add_argument('decks', nargs='+', metavar='VERSION', help='two or more versions, oldest first')
    p.add_argument('-o', '--output', metavar='FILE', help='write the comparison as Markdown instead of printing it')
    p.set_defaults(run=cmd_versions)

    p = sub.add_parser('gate', parents=[settings], help='fail (exit status 1) if the deck has too many issues')
    p.add_argument('deck', metavar='DECK')
    p.add_argument('--max-high', type=_count, default=0, metavar='N', help='fix-first issues allowed (default 0)')
    p.add_argument('--max-medium', type=_count, metavar='N', help='fix issues allowed (default: any number)')
    p.set_defaults(run=cmd_gate)

    p = sub.add_parser('skeleton', help='turn an outline or ghost-deck CSV into a .pptx with the titles in place')
    p.add_argument('outline', metavar='OUTLINE')
    p.add_argument('-o', '--output', metavar='FILE', required=True, help='the .pptx to write')
    p.set_defaults(run=cmd_skeleton)

    p = sub.add_parser('retitle', help='write new titles from a CSV into a copy of a deck')
    p.add_argument('deck', metavar='DECK')
    p.add_argument('titles', metavar='TITLES.csv', help='columns Slide and New title (or Title)')
    p.add_argument('-o', '--output', metavar='FILE', required=True, help='the new .pptx to write')
    p.set_defaults(run=cmd_retitle)

    p = sub.add_parser('annotate', parents=[settings], help='write every open issue as a comment on its slide, in a copy of the deck')
    p.add_argument('deck', metavar='DECK')
    p.add_argument('-o', '--output', metavar='FILE', required=True, help='the annotated .pptx to write')
    p.add_argument('--review', metavar='REVIEW.json', help='a review saved from the browser app: issues marked fixed or fine are left out, and its new titles are written in')
    p.add_argument('--titles', metavar='TITLES.csv', help='new titles to write in as well (columns Slide and New title)')
    p.set_defaults(run=cmd_annotate)

    p = sub.add_parser('rehearsals', parents=[settings], help='timed runs from saved reviews: totals, slide by slide, and what to trim')
    p.add_argument('reviews', nargs='+', metavar='REVIEW.json', help='reviews saved from the browser app, e.g. one per presenter')
    p.add_argument('--csv', metavar='FILE', help='also write planned and actual seconds per slide for every run')
    p.set_defaults(run=cmd_rehearsals)

    p = sub.add_parser('template', help='write the ghost-deck CSV template')
    p.add_argument('-o', '--output', metavar='FILE', help='where to write it (default: print it)')
    p.set_defaults(run=cmd_template)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == 'versions' and len(args.decks) < 2:
        parser.error('versions needs at least two decks, oldest first')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    try:
        return args.run(args)
    except CliError as e:
        print('ghostdeck: error: %s' % e, file=sys.stderr)
        return 2
    except BrokenPipeError:
        # Whatever was reading the output (head, say) stopped early.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
