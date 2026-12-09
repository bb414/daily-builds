"""The command line: python -m in_their_words <command> ...

Every command that takes a PROJECT accepts either a saved project
(.itw.json, from the app or from `build`) or a folder of study files, which
is read the way `build` reads it.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from . import __version__
from . import agree as AG
from . import docx as D
from . import files as F
from . import model as M
from . import qdpx as Q
from . import report as R
from .dump import dump_folder

KEY_WARNING = ('Keep pseudonym-key.csv apart from the anonymised transcripts. Anyone who has both can put the real '
               'names back, so store the key where only the research team can reach it and never send it with the '
               'transcripts.')
CHECK_WARNING = ('Read every transcript before you share it: the automatic search replaces the names, organisations '
                 'and contact details it recognises, not everything that could identify someone.')


def say(*lines):
    for line in lines:
        print(line)


def plural(n, word, many=None):
    return '%s %s' % (M.locale_int(n), word if n == 1 else (many or word + 's'))


def write_bytes(path, data):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(data if isinstance(data, bytes) else data.encode('utf-8'))


def load(path, name=None):
    if not os.path.exists(path):
        raise ValueError('There is nothing at ' + path + '.')
    p, _, problems = F.load_study(path, name=name, recursive=True)
    for f, msg in problems:
        say('Could not open %s: %s' % (f, msg))
    return p


def saved_time(path):
    """When the project was saved (for repeatable exports), as ISO 8601 UTC."""
    if os.path.isfile(path):
        try:
            with open(path, 'rb') as fh:
                saved = json.loads(M.decode_bytes(fh.read())['text'].lstrip('\ufeff')).get('saved')
            if isinstance(saved, str) and len(saved) >= 19:
                return saved[:19] + 'Z'
        except ValueError:
            pass
        stamp = os.path.getmtime(path)
    else:
        stamp = max([os.path.getmtime(os.path.join(d, n)) for d, _, ns in os.walk(path) for n in ns] or [0])
    return datetime.fromtimestamp(stamp, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def with_anon(p, args):
    if getattr(args, 'real_names', False):
        p['settings']['anonymise'] = False
    elif getattr(args, 'anonymise', False):
        p['settings']['anonymise'] = True
    return p


# ----------------------------------------------------------------------
# build
# ----------------------------------------------------------------------
def _transcript_lines(t):
    out = ['Transcript (%s), read as %s: %s, %s.' % (t['pid'], t['formatLabel'], plural(len(t['turns']), 'turn'),
                                                     plural(t['words'], 'word'))]
    if t['speakers']:
        out.append('Speakers: ' + ', '.join('%s (%s)' % (s['label'], s['role']) for s in t['speakers']) + '.')
    out += [w['reason'] if not w.get('line') else 'Row %d: %s' % (w['line'], w['reason']) for w in t['warnings']]
    out += t['decisions']
    for s in t['skipped']:
        out.append('Skipped line %d (%s): %s' % (s['line'], s['reason'].lower(), s['text'][:90]))
    return out


def build_summary(p, files, problems):
    """Lines describing what each file was read as, and what was set aside."""
    lines, used = [], set()
    seconds = [e for e in p['log'] if e['kind'] == 'second coder']
    for entry in p['log']:
        lines.append('  ' + entry['file'])
        kind, detail = entry['kind'], []
        if kind == 'transcript':
            t = next((x for x in p['transcripts'] if x['file'] == entry['file'] and x['id'] not in used), None)
            if t:
                used.add(t['id'])
                detail = _transcript_lines(t)
        elif kind == 'codebook':
            detail = ['Codebook: %s; the study now has %s in %s.' % (
                plural(M.to_num(entry['note'].split(' ')[0]), 'new code'), plural(len(p['codebook']['codes']), 'code'),
                plural(len(p['codebook']['themes']), 'theme'))]
            detail += ['Row %d: %s' % (w['line'], w['reason']) for w in entry.get('warnings', [])]
        elif kind == 'participants':
            detail = ['Participant details: ' + entry['note'] + '.']
            detail += ['Row %d (%s): %s' % (w['line'], w['text'], w['reason']) for w in entry.get('warnings', [])]
        elif kind == 'coding':
            detail = ['Your coding: %s placed in the transcripts.' % plural(M.to_num(entry['note'].split(' ')[0]),
                                                                             'excerpt')]
            detail += ['Row %d: %s' % (w['line'], w['reason']) for w in entry.get('warnings', [])]
            detail += ['Row %d: not found word for word, so not placed: \u201c%s\u201d' % (r['line'], r['quote'][:70])
                       for r in entry.get('results', []) if r['status'] in ('paraphrase', 'missing')]
        elif kind == 'second coder' and entry is not seconds[-1]:
            detail = ['Read as a second coder (%s), then replaced by %s.' % (entry['note'], seconds[-1]['file'])]
        elif kind == 'second coder':
            q = M.quote_check(p)
            detail = ['Second coder: %s, %d word for word, %d nearly, %d paraphrased, %d not in any transcript.'
                      % (plural(q['total'], 'quote'), q['exact'], q['near'], q['paraphrase'], q['missing'])]
            unmapped = [n for n, c in p['second']['codeMap'].items() if not c]
            if unmapped:
                detail.append('Codes with no match in the codebook: ' + ', '.join(unmapped) + '.')
            sec = p['second']
            loose = ['%s (read as %s)' % (n['name'], M.code_by_id(p, sec['codeMap'].get(n['name']))['name'])
                     for n in sec['codeNames'] if n.get('weak') and M.code_by_id(p, sec['codeMap'].get(n['name']))]
            if loose:
                detail.append('Matched only loosely, so check them: ' + '; '.join(loose) + '.')
            bf = sec.get('before') or {}
            if bf.get('pooled') is not None:
                detail.append('Agreement before any discussion: pooled kappa %s (%s), %s.'
                              % (M.to_fixed(bf['pooled'], 2), bf['pooledLabel'],
                                 plural(len(bf['disagreements']), 'disagreement')))
        elif kind == 'guide':
            n = M.to_num(entry['note'].split(' ')[0])
            detail = ['Interview guide: %s.' % plural(n, 'question') if n else
                      'Interview guide, but no questions found: put one question per line, numbered or ending with a '
                      'question mark.']
            detail += ['Line %d (%s): %s' % (w['line'], w['text'], w['reason']) for w in entry.get('warnings', [])]
        else:
            detail = ['Set aside: ' + entry['note'] + '.']
        lines += ['    ' + d for d in detail]
    for f, msg in problems:
        lines += ['  ' + f, '    Could not open it: ' + msg]
    return lines


def cmd_build(args):
    if not os.path.isdir(args.folder):
        raise ValueError(args.folder + ' is not a folder.')
    files, problems = F.read_study_folder(args.folder, second=args.second, recursive=args.recursive)
    if args.second and not any(f.get('role') == 'second' for f in files) and os.path.isfile(args.second):
        base = os.path.basename(args.second)
        files.append({'name': base, 'data': F.read_text_file(args.second), 'role': 'second',
                      'label': os.path.splitext(base)[0]})
    if args.second and not any(f.get('role') == 'second' for f in files):
        say('No file called %s in the folder, so nobody is marked as the second coder.' % os.path.basename(args.second))
    name = args.name or os.path.basename(os.path.abspath(args.folder))
    p = M.build_from_files(files, name)
    say('Read %s from %s:' % (plural(len(files), 'file'), args.folder), '')
    say(*build_summary(p, files, problems))
    if not args.recursive:
        subs = sorted(n for n in os.listdir(args.folder) if os.path.isdir(os.path.join(args.folder, n))
                      and not n.startswith('.') and n not in ('__MACOSX', '__pycache__'))
        if subs:
            say('', 'Left out the sub-folder%s %s; add --recursive to read %s too.'
                % ('s' if len(subs) > 1 else '', ', '.join(subs), 'them' if len(subs) > 1 else 'it'))
    if p.get('guide') and p['transcripts']:
        say('', *guide_summary(p))
    kinds = {}
    for r in p['redactions']:
        kinds[r['kind']] = kinds.get(r['kind'], 0) + 1
    if p['redactions']:
        say('', 'Anonymising: found %s (%s). Review them in the app before you share anything.'
            % (plural(len(p['redactions']), 'name or identifier', 'names and identifiers'),
               ', '.join('%d %s' % (n, k) for k, n in kinds.items())))
    write_bytes(args.output, M.to_json(p))
    say('', 'Saved the project to %s. Open it in the browser app with Open a saved project.' % args.output)
    return 0


# ----------------------------------------------------------------------
# anonymise
# ----------------------------------------------------------------------
def cmd_anonymise(args):
    p = load(args.source)
    if not p['transcripts']:
        raise ValueError('There are no transcripts to anonymise.')
    os.makedirs(args.output, exist_ok=True)
    rows, written = [['Real name', 'Pseudonym', 'File']], []
    for (fname, text), t in zip(M.transcript_files(p, True), p['transcripts']):
        write_bytes(os.path.join(args.output, fname), text)
        written.append(fname)
        for s in t['speakers']:
            if s['label'] == 'Unknown speaker':
                continue
            pseudonym = M.speaker_name(p, t, s['id'], True)
            for real in [s['label']] + list(s.get('aliases') or []):
                if not M.is_generic_label(real):
                    rows.append([real, pseudonym, fname])
    key = args.key or os.path.join(args.output, 'pseudonym-key.csv')
    write_bytes(key, M.to_csv(rows))
    on = [r for r in p['redactions'] if r.get('on')]
    say('Wrote %s to %s: %s.' % (plural(len(written), 'anonymised transcript'), args.output, ', '.join(written)),
        'Replaced %s wherever they appear.' % plural(len(on), 'name or identifier', 'names and identifiers'),
        'Wrote the pseudonym key to %s.' % key, '', 'Warning: ' + KEY_WARNING, CHECK_WARNING)
    return 0


# ----------------------------------------------------------------------
# agree
# ----------------------------------------------------------------------
def cmd_agree(args):
    if len(args.codings) < 2:
        raise ValueError('Agreement needs at least two codings.')
    p = load(args.project)
    coders = [AG.load_coder(p, path, args.project) for path in args.codings]
    res = AG.agreement_many(p, coders)
    tags = AG.letters(len(coders))
    say('Coders:')
    for tag, c in zip(tags, coders):
        f = c['found']
        say('  %s  %s: %s located (%d word for word, %d nearly, %d paraphrased, %d not found).'
            % (tag, c['name'], plural(len(c['segments']), 'excerpt'), f['exact'], f['near'], f['paraphrase'],
               f['missing']))
        if c['unmapped']:
            say('     Codes with no match in the codebook, left out: ' + ', '.join(c['unmapped']) + '.')
        for w in c['warnings']:
            say('     ' + w)
    if not res['transcripts']:
        say('', 'No transcript was coded by every coder, so there is nothing to compare.')
        return 1
    say('', 'Agreement on %s in %s coded by every coder:' % (plural(res['units'], 'participant sentence'),
                                                             plural(len(res['transcripts']), 'transcript')), '')
    say(AG.format_table(AG.agreement_rows(p, res)), '')
    for x in res['pairs']:
        k = x['pooled']
        say('Pooled Cohen\u2019s kappa, %s v %s: %s (%s on the Landis and Koch scale).'
            % (tags[x['a']], tags[x['b']], '-' if k is None else M.to_fixed(k, 2), x['pooledLabel']))
    a = res['pooledAlpha']
    say('Krippendorff\u2019s alpha across all %d coders: %s. Krippendorff suggests 0.80 or more for firm conclusions '
        'and 0.667 as the lowest for tentative ones.' % (len(coders), '-' if a is None else M.to_fixed(a, 2)))
    if args.csv:
        write_bytes(args.csv, AG.agreement_csv(p, res))
        say('', 'Wrote the table to %s.' % args.csv)
    return 0


# ----------------------------------------------------------------------
# guide
# ----------------------------------------------------------------------
def _pids(p, tids):
    return ', '.join(M.transcript_by_id(p, tid)['pid'] for tid in tids)


def _out_of_order(p, cov):
    late = ['%s %s' % (M.transcript_by_id(p, c['tid'])['pid'], M.num_str(c['outOfOrder']))
            for c in cov['cases'] if c['outOfOrder']]
    if not late:
        return 'Every interview asked the questions in the order of the guide.'
    return ('Questions asked earlier than the one before them in the guide: '
            + ', '.join(late) + '.')


def guide_summary(p):
    """A few lines on how closely the interviews kept to the guide."""
    cov = M.guide_coverage(p)
    n = len(cov['order'])
    every = [q for q in cov['questions'] if q['asked'] == n]
    some = [q for q in cov['questions'] if 0 < q['asked'] < n]
    never = [q for q in cov['questions'] if not q['asked']]
    out = ['Interview guide: %s of %s asked in every one of the %s.'
           % (M.num_str(len(every)), plural(len(cov['questions']), 'question'), plural(n, 'interview'))]
    if some:
        out.append('  Asked in some: ' + ', '.join('%s (%d of %d)' % (M.num_str(q['n']), q['asked'], n) for q in some)
                   + '.')
    if never:
        out.append('  Not asked in any: ' + ', '.join(M.num_str(q['n']) for q in never) + '.')
    out += ['  ' + _out_of_order(p, cov),
            '  Run the guide command to read the answers to each question side by side.']
    return out


def coverage_lines(p):
    """Each question with how many interviews asked it and which did not."""
    cov = M.guide_coverage(p)
    n = len(cov['order'])
    by_hand = {}
    for c in cov['cases']:
        for qid, m in c['matches'].items():
            if m.get('set'):
                by_hand[qid] = by_hand.get(qid, 0) + 1
    out = ['Each question matched to the interviewer\u2019s turn that asks it, in %s:' % plural(n, 'interview'), '']
    for q in cov['questions']:
        line = 'Asked in %d of %d' % (q['asked'], n)
        if by_hand.get(q['id']):
            line += ' (%s set by hand)' % plural(by_hand[q['id']], 'match', 'matches')
        if q['missing']:
            line += '; not asked in ' + _pids(p, q['missing'])
        out += ['  %s. %s' % (M.num_str(q['n']), q['text']), '     ' + line + '.']
    every = sum(1 for q in cov['questions'] if q['asked'] == n)
    out += ['', '%s of %s asked in every interview.' % (M.num_str(every), plural(len(cov['questions']), 'question')),
            _out_of_order(p, cov)]
    return out


def cmd_guide(args):
    p = with_anon(load(args.project), args)
    if args.guide:
        gd = M.parse_guide(F.read_text_file(args.guide))
        for w in gd['warnings']:
            say('Line %d (%s): %s' % (w['line'], w['text'], w['reason']))
        if not gd['guide']:
            raise ValueError('No questions found in %s. Put one question per line, numbered or ending with a question '
                             'mark.' % args.guide)
        p['guide'] = gd['guide']
        say('Read %s from %s.' % (plural(len(gd['guide']), 'question'), args.guide))
        if any(v for v in (p.get('guideMap') or {}).values()):
            say('Matches set by hand in the app are kept, and refer to questions by their number in the guide.')
        say('')
    if not p.get('guide'):
        raise ValueError('The project has no interview guide. Add one with --guide guide.txt (one question per line), '
                         'or put a file with guide or questions in its name in the study folder.')
    if not p['transcripts']:
        raise ValueError('There are no transcripts to match the guide to.')
    say(*coverage_lines(p))
    if args.output:
        write_bytes(args.output, M.guide_csv(p))
        say('', 'Wrote the answers to %s: one row per question, one column per participant.' % args.output)
    if args.html:
        write_bytes(args.html, R.guide_page(p))
        say('', 'Wrote %s: every participant\u2019s answer to each question side by side, with the codes in it. It is '
                'one file with no links to anywhere.' % args.html)
    if (args.output or args.html) and not p['settings'].get('anonymise'):
        say('The answers show real names, so keep them within the research team.')
    return 0


# ----------------------------------------------------------------------
# report, export, qdpx, suggest, dump
# ----------------------------------------------------------------------
def cmd_report(args):
    p = with_anon(load(args.project), args)
    write_bytes(args.output, R.build_report(p))
    say('Wrote the report to %s. It is one file with no links to anywhere, so you can e-mail it or print it.'
        % args.output)
    if not p['settings'].get('anonymise'):
        say('It shows real names, so keep it within the research team.')
    return 0


def cmd_export(args):
    p = with_anon(load(args.project), args)
    anon = bool(p['settings'].get('anonymise'))
    out = [('findings.docx', D.build_docx(D.findings_blocks(p), p['name'] + ': findings')),
           ('findings.md', M.findings_markdown(p)),
           ('codebook.docx', D.build_docx(D.codebook_blocks(p), p['name'] + ': codebook')),
           ('codebook.csv', M.codebook_csv(p)), ('framework-matrix.csv', M.matrix_csv(p)),
           ('coded-excerpts.csv', M.segments_csv(p))]
    if p.get('second'):
        out += [('agreement.csv', M.agreement_csv(p)), ('quote-check.csv', M.quote_check_csv(p))]
    out.append(('transcripts-anonymised.zip' if anon else 'transcripts.zip', M.transcripts_zip(p, anon)))
    for name, data in out:
        write_bytes(os.path.join(args.to, name), data)
    say('Wrote %s to %s:' % (plural(len(out), 'file'), args.to), *['  ' + n for n, _ in out])
    if not anon:
        say('These show real names, so keep them within the research team.')
    return 0


def cmd_qdpx(args):
    p = with_anon(load(args.project), args)
    data = Q.qdpx_bytes(p, user=args.user, when=saved_time(args.project))
    write_bytes(args.output, data)
    n = len(p['segments'])
    say('Wrote %s with %s, %s and %s.' % (args.output, plural(len(p['transcripts']), 'transcript'),
                                          plural(len(p['codebook']['codes']), 'code'), plural(n, 'coded excerpt')),
        'Import it in NVivo, ATLAS.ti or MAXQDA as a REFI-QDA project (.qdpx).')
    return 0


def cmd_suggest(args):
    p = load(args.project)
    anon = bool(p['settings'].get('anonymise'))
    rows = [['Participant', 'Time', 'Sentence', 'Suggested code', 'Theme', 'Matched terms']]
    for s in M.suggestions(p):
        t = M.transcript_by_id(p, s['tid'])
        c = M.code_by_id(p, s['code'])
        th = M.theme_by_id(p, c.get('theme'))
        text = t['sentences'][s['s']]['text']
        rows.append([t['pid'], M.fmt_time(t['turns'][t['sentences'][s['s']]['turn']]['start']),
                     M.redact(p, text) if anon else text, c['name'], th['name'] if th else '', '; '.join(s['terms'])])
    n = len(rows) - 1
    say('%s for participant sentences nobody has coded yet, from the codebook\u2019s keywords.'
        % plural(n, 'suggestion'))
    if args.output:
        write_bytes(args.output, M.to_csv(rows))
        say('Wrote them to %s. Review each one: a keyword match is a hint, not a coding decision.' % args.output)
    else:
        for r in rows[1:args.limit + 1]:
            say('', '%s %s  %s' % (r[0], r[1], r[2][:160]), '  -> %s (%s)' % (r[3], r[5]))
        if n > args.limit:
            say('', '... and %d more. Use -o suggestions.csv to keep them all.' % (n - args.limit))
    return 0


def cmd_dump(args):
    sys.stdout.flush()
    sys.stdout.buffer.write(dump_folder(args.folder, args.second).encode('utf-8'))
    sys.stdout.buffer.flush()
    return 0


def make_parser():
    ap = argparse.ArgumentParser(prog='python -m in_their_words',
                                 description='In their words, the companion: build, anonymise, compare coders and '
                                             'export interview studies offline.')
    ap.add_argument('--version', action='version', version='%(prog)s ' + __version__)
    sub = ap.add_subparsers(dest='command', metavar='command')
    sub.required = True

    def anon_flags(sp):
        g = sp.add_mutually_exclusive_group()
        g.add_argument('--real-names', action='store_true', help='show real names whatever the project says')
        g.add_argument('--anonymise', action='store_true', help='replace names whatever the project says')

    b = sub.add_parser('build', help='build a project from a folder of transcripts and tables')
    b.add_argument('folder')
    b.add_argument('-o', '--output', required=True, help='where to save the project (.itw.json)')
    b.add_argument('--name', help='the study name (the folder name if left out)')
    b.add_argument('--second', help='the coding table from a second coder')
    b.add_argument('--recursive', action='store_true', help='read sub-folders too')
    b.set_defaults(func=cmd_build)

    a = sub.add_parser('anonymise', help='write anonymised transcripts and a pseudonym key')
    a.add_argument('source', metavar='FOLDER_OR_PROJECT')
    a.add_argument('-o', '--output', required=True, metavar='OUTDIR')
    a.add_argument('--key', help='where to write the pseudonym key (in OUTDIR if left out)')
    a.set_defaults(func=cmd_anonymise)

    g = sub.add_parser('agree', help='agreement across two or more coders')
    g.add_argument('codings', nargs='+', metavar='CODING', help='coding tables (.csv) or saved projects (.json)')
    g.add_argument('--project', required=True, help='the project whose transcripts and codebook are the reference')
    g.add_argument('--csv', help='also write the table as CSV')
    g.set_defaults(func=cmd_agree)

    r = sub.add_parser('report', help='a self-contained HTML report for a supervisor')
    r.add_argument('project')
    r.add_argument('-o', '--output', required=True)
    anon_flags(r)
    r.set_defaults(func=cmd_report)

    e = sub.add_parser('export', help='every output the app offers, into a folder')
    e.add_argument('project')
    e.add_argument('--to', required=True, metavar='DIR')
    anon_flags(e)
    e.set_defaults(func=cmd_export)

    q = sub.add_parser('qdpx', help='a REFI-QDA project for NVivo, ATLAS.ti or MAXQDA')
    q.add_argument('project')
    q.add_argument('-o', '--output', required=True)
    q.add_argument('--user', default='Researcher', help='the name recorded as the coder')
    anon_flags(q)
    q.set_defaults(func=cmd_qdpx)

    gd = sub.add_parser('guide', help='which interview asked which guide question, and the answers side by side')
    gd.add_argument('project')
    gd.add_argument('--guide', help='an interview guide to use instead of the project\u2019s (.txt, .md or .csv)')
    gd.add_argument('-o', '--output', help='write the answers as CSV, one row per question')
    gd.add_argument('--html', help='write a self-contained page with the answers to each question side by side')
    anon_flags(gd)
    gd.set_defaults(func=cmd_guide)

    s = sub.add_parser('suggest', help='keyword suggestions for sentences nobody has coded')
    s.add_argument('project')
    s.add_argument('-o', '--output', help='write the suggestions as CSV')
    s.add_argument('--limit', type=int, default=20, help='how many to print when not writing a file')
    s.set_defaults(func=cmd_suggest)

    d = sub.add_parser('dump', help='the parity summary that tests/dump_model.js also prints')
    d.add_argument('folder')
    d.add_argument('--second', help='the file name of the second coder\u2019s table')
    d.set_defaults(func=cmd_dump)
    return ap


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    args = make_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as e:
        sys.stdout.flush()
        print('Could not finish: %s' % e, file=sys.stderr)
        return 1
