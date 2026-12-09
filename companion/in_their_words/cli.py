"""The command line: python -m in_their_words <command> ...

Every command that takes a PROJECT accepts either a saved project
(.itw.json, from the app or from `build`) or a folder of study files, which
is read the way `build` reads it.
"""

import argparse
import json
import os
import re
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

KEY_WARNING = ('Keep the pseudonym key apart from the anonymised transcripts. Anyone who has both can put the real '
               'names back, so store the key where only the research team can reach it and never send it with the '
               'transcripts.')
HIDE_HELP = ('also replace this name or phrase, in any case, wherever it appears; repeat for more. TEXT=REPLACEMENT '
             'chooses what goes in its place ([redacted] if left out); to hide text that has "=" in it, end it with "="')
CHECK_WARNING = ('Read every transcript before you share it: the automatic search replaces the names, organisations '
                 'and contact details it recognises, not everything that could identify someone.')


def _sentence(msg):
    msg = str(msg).strip()
    return msg if msg.endswith(('.', '?', '!')) else msg + '.'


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
    """A saved project, or a folder of study files read as build reads it."""
    if not os.path.exists(path):
        raise ValueError('There is nothing at ' + path + '.')
    if os.path.isfile(path) and not path.lower().endswith('.json'):
        raise ValueError('%s is not a saved project (.itw.json) or a folder of study files.' % path)
    try:
        p, files, problems = F.load_study(path, name=name, recursive=True)
    except ValueError as e:
        raise ValueError('%s: %s' % (os.path.basename(path), e))
    for f, msg in problems:
        say('Could not open %s: %s' % (f, _sentence(msg)))
    return p


def need_transcripts(p, what):
    if not p['transcripts']:
        raise ValueError('There are no transcripts to %s.' % what)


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


def file_slug(name):
    """The start of every exported file's name, as the app makes it."""
    s = re.sub('[^a-z0-9]+', '-', (name or 'study').lower().replace('(invented)', '', 1))
    return re.sub('^-+|-+$', '', s)[:50] or 'study'


def parse_hide(value):
    """(text, replacement or None) from --hide TEXT or --hide TEXT=REPLACEMENT."""
    text, eq, replacement = value.rpartition('=')
    if not eq:
        return value, None
    return text, replacement or None


def apply_hides(p, args):
    """Add every --hide to the project's identifiers, as the app's Add a name does."""
    added = []
    for value in getattr(args, 'hide', None) or []:
        text, replacement = parse_hide(value)
        e = M.add_redaction(p, text, replacement)
        if e is None:
            raise ValueError('Nothing to hide in --hide "%s".' % value)
        added.append('%s (as %s)' % (e['text'], e['replacement']))
    if added:
        say('Also hiding: ' + '; '.join(added) + '.')
        if not p['settings'].get('anonymise'):
            say('Real names are shown in this output, so nothing is hidden; add --anonymise to hide them.')
    return added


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
            detail += [('Row %d (%s): %s' % (w['line'], w['text'], w['reason'])) if w.get('text') else ('Row %d: %s' % (w['line'], w['reason']))
                       for w in entry.get('warnings', [])]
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
        elif kind == 'error':
            detail = ['Could not read it: ' + _sentence(entry['note'])]
        else:
            detail = ['Set aside: ' + entry['note'] + '.']
        lines += ['    ' + d for d in detail]
    for f, msg in problems:
        lines += ['  ' + f, '    Could not open it: ' + _sentence(msg)]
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
    if not files and not problems:
        raise ValueError('There are no files to read in %s%s.' % (
            args.folder, '' if args.recursive else ' (add --recursive to read its sub-folders)'))
    name = args.name or os.path.basename(os.path.abspath(args.folder))
    p = M.build_from_files(files, name)
    say('Read %s from %s:' % (plural(len(files) + len(problems), 'file'), args.folder), '')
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
    if not p['transcripts'] and not p['codebook']['codes'] and not p.get('guide'):
        raise ValueError('Nothing in %s could be read as a transcript, codebook or interview guide, so no project '
                         'was saved.' % args.folder)
    write_bytes(args.output, M.to_json(p))
    say('', 'Saved the project to %s. Open it in the browser app with Open a saved project.' % args.output)
    return 0


# ----------------------------------------------------------------------
# anonymise
# ----------------------------------------------------------------------
def default_key_path(outdir):
    """Beside the folder of transcripts, not in it: anonymised/ gives anonymised-pseudonym-key.csv."""
    folder = os.path.abspath(outdir)
    return os.path.join(os.path.dirname(folder), os.path.basename(folder) + '-pseudonym-key.csv')


def cmd_anonymise(args):
    p = load(args.source)
    apply_hides(p, args)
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
    key = args.key or default_key_path(args.output)
    if os.path.abspath(os.path.dirname(os.path.abspath(key))).startswith(os.path.abspath(args.output) + os.sep) or \
            os.path.dirname(os.path.abspath(key)) == os.path.abspath(args.output):
        say('Note: the key is going inside the folder of anonymised transcripts; move it before you share them.')
    write_bytes(key, M.to_csv(rows))
    on = [r for r in p['redactions'] if r.get('on')]
    say('Wrote %s to %s: %s.' % (plural(len(written), 'anonymised transcript'), args.output, ', '.join(written)),
        'Replaced %s wherever they appear.' % plural(len(on), 'name or identifier', 'names and identifiers'),
        'Wrote the pseudonym key to %s, outside that folder.' % key if not args.key else
        'Wrote the pseudonym key to %s.' % key, '', 'Warning: ' + KEY_WARNING, CHECK_WARNING)
    return 0


# ----------------------------------------------------------------------
# agree
# ----------------------------------------------------------------------
def _check_input_file(path):
    if not os.path.exists(path):
        raise ValueError('There is nothing at %s.' % path)
    if os.path.isdir(path):
        raise ValueError('%s is a folder, not a file.' % path)


def _check_coding_file(path):
    if not os.path.exists(path):
        raise ValueError('There is nothing at %s.' % path)
    if os.path.isdir(path):
        raise ValueError('%s is a folder: give a coding table (.csv) or a saved project (.itw.json).' % path)


def cmd_agree(args):
    if len(args.codings) < 2:
        raise ValueError('Agreement needs at least two codings.')
    for path in args.codings:
        _check_coding_file(path)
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


def coverage_lines(p, cov=None):
    """Each question with how many interviews asked it and which did not."""
    cov = cov or M.guide_coverage(p)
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
    apply_hides(p, args)
    if args.guide:
        _check_input_file(args.guide)
        gd = M.parse_guide(F.read_text_file(args.guide))
        for w in gd['warnings']:
            say('Line %d (%s): %s' % (w['line'], w['text'], w['reason']))
        if not gd['guide']:
            raise ValueError('No questions found in %s. Put one question per line, numbered or ending with a question '
                             'mark.' % args.guide)
        if any(v for v in (p.get('guideMap') or {}).values()):
            say('Matches set by hand in the app are left out, as the app does when a new guide is read.')
        p['guide'], p['guideMap'] = gd['guide'], {}
        say('Read %s from %s.' % (plural(len(gd['guide']), 'question'), args.guide), '')
    if not p.get('guide'):
        raise ValueError('The project has no interview guide. Add one with --guide guide.txt (one question per line), '
                         'or put a file with guide or questions in its name in the study folder.')
    if not p['transcripts']:
        raise ValueError('There are no transcripts to match the guide to.')
    cov = M.guide_coverage(p)
    say(*coverage_lines(p, cov))
    if args.output:
        write_bytes(args.output, M.guide_csv(p, cov))
        say('', 'Wrote the answers to %s: one row per question, one column per participant.' % args.output)
    if args.html:
        write_bytes(args.html, R.guide_page(p, cov=cov))
        say('', 'Wrote %s: every participant\u2019s answer to each question side by side, with the codes in it. It is '
                'one file with no links to anywhere.' % args.html)
    if (args.output or args.html) and not p['settings'].get('anonymise'):
        say('The answers show real names, so keep them within the research team.')
    return 0


# ----------------------------------------------------------------------
# search
# ----------------------------------------------------------------------
def _find_code(p, name):
    """A code named exactly, or the codebook's clear best match for the name."""
    exact = [c for c in p['codebook']['codes'] if c['name'] == name]
    if exact:
        return exact[0]
    m = M.map_code_name(p, name)
    c = M.code_by_id(p, m['code'])
    if not c:
        raise ValueError('No code called \u201c%s\u201d in the codebook. The codes are: %s.'
                         % (name, ', '.join(x['name'] for x in p['codebook']['codes']) or 'none yet'))
    if m.get('weak'):
        raise ValueError('No code called \u201c%s\u201d; the nearest is \u201c%s\u201d, but the match is too loose to '
                         'code with. Give the code\u2019s name exactly.' % (name, c['name']))
    return c


def _kwic_line(p, hit, anon):
    k = M.kwic(p, hit, anon, 60)
    text = ''.join('[' + x['text'] + ']' if x['hit'] else x['text'] for x in k['parts'])
    codes = [M.code_by_id(p, c) for c in hit['codes']]
    coded = ('  (already coded: ' + ', '.join(c['name'] if c else '' for c in codes) + ')') if codes else ''
    return '  %s%s%s' % (k['time'] + '  ' if k['time'] else '', text, coded)


def _search_summary(p, r, n):
    if not r['hits']:
        return 'Nothing found'
    return '%s in %d of %s' % (plural(len(r['hits']), 'sentence'), r['cases'], plural(n, 'interview'))


def cmd_search(args):
    p = load(args.project)
    anon_before = p['settings'].get('anonymise')
    with_anon(p, args)
    apply_hides(p, args)
    anon = bool(p['settings'].get('anonymise'))
    queries = [args.query] if args.query else []
    if args.queries:
        _check_input_file(args.queries)
        queries += [M.trim(q) for q in F.read_text_file(args.queries).split('\n') if M.trim(q)]
    if not queries:
        raise ValueError('Give a query, such as "budget funding", or a file of queries with --queries.')
    if not p['transcripts']:
        raise ValueError('There are no transcripts to search.')
    opts = {'interviewer': bool(args.interviewer)}
    n = len(p['transcripts'])
    code = _find_code(p, args.code) if args.code else None
    rows, hits, seen = None, [], set()
    for q in queries:
        r = M.search(p, q, opts)
        if not r['terms']:
            say('\u201c%s\u201d: nothing to search for.' % q, '')
            continue
        say('%s (%s): %s.' % (' or '.join('\u201c' + t['text'] + ('\u2026' if t['prefix'] else '') + '\u201d'
                                          for t in r['terms']),
                              'everyone\u2019s words' if args.interviewer else 'participants\u2019 words only',
                              _search_summary(p, r, n)))
        if not args.quiet:
            last = None
            for h in r['hits']:
                if h['tid'] != last:
                    say('', M.transcript_by_id(p, h['tid'])['pid'])
                    last = h['tid']
                say(_kwic_line(p, h, anon))
        say('')
        for h in r['hits']:
            if (h['tid'], h['s']) not in seen:
                seen.add((h['tid'], h['s']))
                hits.append(h)
        if args.output:
            qrows = M.search_rows(p, q, opts)
            if len(queries) == 1:
                rows = qrows
            else:
                rows = rows or [['Query'] + qrows[0]]
                rows += [[q] + row for row in qrows[1:]]
    if len(queries) > 1:
        say('All %s together: %s.' % (plural(len(queries), 'query', 'queries'),
                                     _search_summary(p, {'hits': hits, 'cases': len({h['tid'] for h in hits})}, n)))
    if args.output and rows:
        write_bytes(args.output, M.to_csv(rows))
        say('Wrote the sentences to %s.' % args.output)
    if code:
        added = M.code_hits(p, hits, code['id'])
        say('Coded %s as \u201c%s\u201d%s%s.' % (plural(added, 'sentence'), code['name'],
                                                 '' if code['name'] == args.code else ', the nearest code to \u201c%s\u201d'
                                                 % args.code,
                                                 ' (%d already had it)' % (len(hits) - added) if len(hits) - added else ''))
    if args.save:
        p['settings']['anonymise'] = anon_before
        write_bytes(args.save, M.to_json(p))
        say('Saved the project to %s.' % args.save)
    elif code:
        say('Nothing is saved yet: add --save PATH to keep the coding.')
    return 0


# ----------------------------------------------------------------------
# map
# ----------------------------------------------------------------------
def cmd_map(args):
    p = load(args.project)
    need_transcripts(p, 'draw a map of')
    opts = {'minTurns': args.min_turns} if args.min_turns else {}
    data = M.thematic_map(p, dict(opts, data=True))
    write_bytes(args.output, M.thematic_map(p, opts))
    n = args.min_turns or 2
    say('Wrote the thematic map to %s: %s, %s and %s between codes that come up together in %s or more answers.'
        % (args.output, plural(len(data['themes']), 'theme'), plural(len(data['codes']), 'code'),
           plural(len(data['links']), 'link'), M.num_str(n)))
    if not data['codes']:
        say('Nothing is coded yet, so the map shows no themes.')
    say('It is an SVG picture: it opens in any web browser, and Word and PowerPoint insert it as a picture.')
    return 0


# ----------------------------------------------------------------------
# pack and second
# ----------------------------------------------------------------------
def cmd_pack(args):
    p = load(args.project)
    if not p['transcripts']:
        raise ValueError('There are no transcripts to put in a coding pack.')
    p['settings']['anonymise'] = True  # a pack is always anonymised
    apply_hides(p, args)
    files = M.coding_pack_files(p)
    write_bytes(args.output, M.make_zip(files))
    say('Wrote the coding pack to %s:' % args.output, *['  ' + n for n, _ in files])
    say('', 'Send it to your second coder. The transcripts have names, organisations and contact details replaced '
            'and nothing is coded. When they send back their saved project (or the coding template filled in), '
            'add it with: python -m in_their_words second %s THEIR-FILE --save %s'
        % (args.project, args.project if args.project.lower().endswith('.json') else 'study.itw.json'),
        '', CHECK_WARNING)
    return 0


def cmd_second(args):
    p = load(args.project)
    if not p['transcripts']:
        raise ValueError('There are no transcripts to compare with.')
    base = os.path.basename(args.coding)
    _check_coding_file(args.coding)
    text = F.read_text_file(args.coding)
    if args.coding.lower().endswith('.json'):
        name = args.name or re.sub(r'(?i)\.itw\.json\Z|\.json\Z', '', base, count=1)
        sec = M.import_second_project(p, text, name)
        say('Second coder %s, from their project: %s placed sentence by sentence.'
            % (sec['name'], plural(len(sec['items']), 'excerpt')))
        say(*['  ' + w['reason'] + '.' for w in sec['warnings']])
    else:
        name = args.name or re.sub(r'\.[^.]+\Z', '', base, count=1)
        sec = M.import_second_coder(p, text, name)
        q = M.quote_check(p)
        say('Second coder %s: %s, %d word for word, %d nearly, %d paraphrased, %d not in any transcript%s.'
            % (sec['name'], plural(q['total'], 'quote'), q['exact'], q['near'], q['paraphrase'], q['missing'],
               ' (%d found in a different transcript)' % q['elsewhere'] if q['elsewhere'] else ''))
        say(*['  Row %d: %s' % (w['line'], w['reason']) for w in sec['warnings']])
    unmapped = [n for n, c in sec['codeMap'].items() if not c]
    if unmapped:
        say('Codes with no match in the codebook, left out of agreement: ' + ', '.join(unmapped) + '.')
    loose = ['%s (read as %s)' % (x['name'], M.code_by_id(p, sec['codeMap'].get(x['name']))['name'])
             for x in sec['codeNames'] if x.get('weak') and M.code_by_id(p, sec['codeMap'].get(x['name']))]
    if loose:
        say('Matched only loosely, so check them: ' + '; '.join(loose) + '.')
    bf = sec['before']
    if bf['pooled'] is None:
        say('', 'No transcript was coded by both of you, so there is no agreement to work out yet.')
    else:
        say('', 'Agreement before any discussion: pooled Cohen\u2019s kappa %s (%s on the Landis and Koch scale), over '
                '%s in %s coded by both. This is the figure to report.'
            % (M.to_fixed(bf['pooled'], 2), bf['pooledLabel'], plural(bf['units'], 'participant sentence'),
               plural(len(bf['transcripts']), 'transcript')))
    dl = [d for d in M.disagreements(p) if not d['resolved']]
    if dl:
        say('', '%s to discuss:' % plural(len(dl), 'open disagreement'))
        for d in dl[:args.limit]:
            t = M.transcript_by_id(p, d['tid'])
            c = M.code_by_id(p, d['code'])
            where = 'sentence %d' % (d['from'] + 1) if d['from'] == d['to'] else 'sentences %d to %d' % (d['from'] + 1,
                                                                                                         d['to'] + 1)
            say('  %s %s: %s, %s' % (t['pid'], where, c['name'] if c else d['code'],
                                     'only you' if d['kind'] == 'mine' else 'only ' + sec['name']))
        if len(dl) > args.limit:
            say('  ... and %d more. Settle them in the app\u2019s Second coder step.' % (len(dl) - args.limit))
    if args.save:
        write_bytes(args.save, M.to_json(p))
        say('', 'Saved the project with the second coder to %s.' % args.save)
    else:
        say('', 'Nothing is saved yet: add --save PATH to keep the second coder in the project.')
    return 0


# ----------------------------------------------------------------------
# report, export, qdpx, suggest, dump
# ----------------------------------------------------------------------
def cmd_report(args):
    p = with_anon(load(args.project), args)
    need_transcripts(p, 'report on')
    apply_hides(p, args)
    write_bytes(args.output, R.build_report(p))
    say('Wrote the report to %s. It is one file with no links to anywhere, so you can e-mail it or print it.'
        % args.output)
    if not p['settings'].get('anonymise'):
        say('It shows real names, so keep it within the research team.')
    return 0


def cmd_export(args):
    p = load(args.project)
    anon_saved = p['settings'].get('anonymise')
    with_anon(p, args)
    need_transcripts(p, 'export')
    apply_hides(p, args)
    anon = bool(p['settings'].get('anonymise'))
    slug = file_slug(p['name'])
    # What the app's Write up step offers, in its order, then the tables from the other steps.
    out = [(slug + '-findings.docx', D.build_docx(D.findings_blocks(p), p['name'] + ': findings')),
           (slug + '-findings.md', M.findings_markdown(p)),
           (slug + '-codebook.docx', D.build_docx(D.codebook_blocks(p), p['name'] + ': codebook')),
           (slug + '-thematic-map.svg', M.thematic_map(p)),
           (slug + '-framework-matrix.csv', M.matrix_csv(p)),
           (slug + '-coded-excerpts.csv', M.segments_csv(p))]
    if p.get('guide'):
        out.append((slug + '-question-by-question.csv', M.guide_csv(p)))
    out += [(slug + '-transcripts' + ('-anonymised' if anon else '') + '.zip', M.transcripts_zip(p, anon)),
            (slug + '-report.html', R.build_report(p))]
    shown = p['settings'].get('anonymise')
    p['settings']['anonymise'] = anon_saved  # the project as it was saved, with any --hide added
    out.append((slug + '.itw.json', M.to_json(p)))
    p['settings']['anonymise'] = shown
    out.append((slug + '-codebook.csv', M.codebook_csv(p)))
    if p.get('second'):
        out += [(slug + '-agreement.csv', M.agreement_csv(p)), (slug + '-quote-check.csv', M.quote_check_csv(p))]
    for name, data in out:
        write_bytes(os.path.join(args.to, name), data)
    say('Wrote %s to %s:' % (plural(len(out), 'file'), args.to), *['  ' + n for n, _ in out])
    if not anon:
        say('These show real names, so keep them within the research team.')
    return 0


def cmd_qdpx(args):
    p = with_anon(load(args.project), args)
    need_transcripts(p, 'put in a REFI-QDA project')
    apply_hides(p, args)
    data = Q.qdpx_bytes(p, user=args.user, when=saved_time(args.project))
    write_bytes(args.output, data)
    n = len(p['segments'])
    say('Wrote %s with %s, %s and %s.' % (args.output, plural(len(p['transcripts']), 'transcript'),
                                          plural(len(p['codebook']['codes']), 'code'), plural(n, 'coded excerpt')),
        'Import it in NVivo, ATLAS.ti or MAXQDA as a REFI-QDA project (.qdpx).')
    return 0


def cmd_suggest(args):
    p = load(args.project)
    need_transcripts(p, 'suggest codes for')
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
    if not os.path.isdir(args.folder):
        raise ValueError(('%s is not a folder.' if os.path.exists(args.folder) else 'There is nothing at %s.')
                         % args.folder)
    sys.stdout.flush()
    sys.stdout.buffer.write(dump_folder(args.folder, args.second).encode('utf-8'))
    sys.stdout.buffer.flush()
    return 0


PROJECT_HELP = 'a saved project (.itw.json) or a folder of study files'


def make_parser():
    ap = argparse.ArgumentParser(
        prog='python -m in_their_words',
        description='In their words, the companion: build a study from a folder of transcripts, anonymise it, compare '
                    'coders, search it, draw the thematic map and write the reports and exports the browser app '
                    'makes, all offline. Every command that takes a PROJECT also takes a folder of study files, read '
                    'the way build reads it.',
        epilog='For the options of one command: python -m in_their_words COMMAND --help')
    ap.add_argument('--version', action='version', version='%(prog)s ' + __version__)
    sub = ap.add_subparsers(dest='command', metavar='COMMAND')
    sub.required = True

    def command(name, summary, description, func):
        sp = sub.add_parser(name, help=summary, description=description)
        sp.set_defaults(func=func)
        return sp

    def project(sp):
        sp.add_argument('project', metavar='PROJECT', help=PROJECT_HELP)

    def hide_flag(sp):
        sp.add_argument('--hide', action='append', default=[], metavar='TEXT[=REPLACEMENT]', help=HIDE_HELP)

    def anon_flags(sp):
        hide_flag(sp)
        g = sp.add_mutually_exclusive_group()
        g.add_argument('--real-names', action='store_true', help='show real names, whatever the project says')
        g.add_argument('--anonymise', action='store_true', help='replace names, whatever the project says')

    b = command('build', 'build a project from a folder of transcripts and tables',
                'Read every transcript, codebook, participant table, interview guide and coding table in a folder, '
                'say what each file was read as, and save the project for the browser app.', cmd_build)
    b.add_argument('folder', metavar='FOLDER', help='the folder of study files')
    b.add_argument('-o', '--output', required=True, metavar='PROJECT', help='where to save the project (.itw.json)')
    b.add_argument('--name', help='the study\u2019s name (the folder\u2019s name if left out)')
    b.add_argument('--second', metavar='FILE', help='the coding table from a second coder')
    b.add_argument('--recursive', action='store_true', help='read sub-folders too')

    a = command('anonymise', 'write anonymised transcripts and a pseudonym key',
                'Write every transcript with names, organisations and contact details replaced, and a key of real '
                'names and pseudonyms beside the folder (not in it), to keep apart from them.', cmd_anonymise)
    a.add_argument('source', metavar='PROJECT', help=PROJECT_HELP)
    a.add_argument('-o', '--output', required=True, metavar='FOLDER', help='the folder to write the transcripts to')
    a.add_argument('--key', metavar='FILE',
                   help='where to write the pseudonym key (beside the folder if left out: FOLDER-pseudonym-key.csv)')
    hide_flag(a)

    g = command('agree', 'agreement across two or more coders',
                'Cohen\u2019s kappa for each pair of coders and Krippendorff\u2019s alpha across all of them, code by '
                'code, on the participant sentences of the transcripts every coder coded.', cmd_agree)
    g.add_argument('codings', nargs='+', metavar='CODING',
                   help='coding tables (.csv) or saved projects (.itw.json), coding packs included')
    g.add_argument('--project', required=True, metavar='PROJECT',
                   help='the project whose transcripts and codebook are the reference')
    g.add_argument('--csv', metavar='FILE', help='also write the table as CSV')

    r = command('report', 'a self-contained HTML report for a supervisor',
                'One HTML file with the method, themes and evidence, the thematic map, the framework matrix, the '
                'codebook, saturation, interview checks, questions and agreement. It has no links to anywhere, so it '
                'can be e-mailed or printed.', cmd_report)
    project(r)
    r.add_argument('-o', '--output', required=True, metavar='FILE', help='where to write the report (.html)')
    anon_flags(r)

    e = command('export', 'every output the app offers, into a folder',
                'Everything the app\u2019s Write up step offers: the findings (.docx and .md), the codebook appendix '
                '(.docx), the thematic map (.svg), the framework matrix and coded excerpts (.csv), the answers '
                'question by question (.csv, when there is an interview guide), the transcripts (.zip, anonymised '
                'unless real names are shown), the HTML report and the project (.itw.json); then the codebook (.csv), '
                'and agreement and the quote check (.csv) when there is a second coder. Every name starts with the '
                'study\u2019s name, as in the app.', cmd_export)
    project(e)
    e.add_argument('--to', required=True, metavar='FOLDER', help='the folder to write into')
    anon_flags(e)

    q = command('qdpx', 'a REFI-QDA project for NVivo, ATLAS.ti or MAXQDA',
                'A .qdpx exchange file with the transcripts, codebook and coding, for NVivo, ATLAS.ti or MAXQDA.',
                cmd_qdpx)
    project(q)
    q.add_argument('-o', '--output', required=True, metavar='FILE', help='where to write it (.qdpx)')
    q.add_argument('--user', default='Researcher', help='the name recorded as the coder (Researcher if left out)')
    anon_flags(q)

    gd = command('guide', 'which interview asked which guide question, and the answers side by side',
                 'Match each question in the interview guide to the interviewer\u2019s turn that asks it, say which '
                 'interviews skipped it or asked it out of order, and write the answers question by question.',
                 cmd_guide)
    project(gd)
    gd.add_argument('--guide', metavar='FILE',
                    help='an interview guide to use instead of the project\u2019s (.txt, .md or .csv)')
    gd.add_argument('-o', '--output', metavar='FILE', help='write the answers as CSV, one row per question')
    gd.add_argument('--html', metavar='FILE',
                    help='write a self-contained page with the answers to each question side by side')
    anon_flags(gd)

    se = command('search', 'find words in every transcript, with each match in context',
                 'Search every transcript, ignoring word endings, and print each matching sentence with a few words '
                 'either side. The matches can be written as CSV and coded in one go.', cmd_search)
    project(se)
    se.add_argument('query', nargs='?', metavar='QUERY',
                    help='words to find: budget funding finds either word, words in double quotes must appear '
                         'together, measur* finds any ending')
    se.add_argument('--queries', metavar='FILE', help='a file of queries, one per line, run one after another')
    se.add_argument('--interviewer', action='store_true', help='search the interviewers\u2019 words too')
    se.add_argument('-o', '--output', metavar='FILE',
                    help='write the matching sentences as CSV (with a Query column for --queries)')
    se.add_argument('--code', metavar='NAME', help='code every matching sentence with this code')
    se.add_argument('--save', metavar='PROJECT', help='save the project (with the new coding) here')
    se.add_argument('--quiet', action='store_true', help='print the counts only')
    anon_flags(se)

    mp = command('map', 'the thematic map as an SVG picture (opens in browsers, Word and PowerPoint)',
                 'Draw the thematic map, as the app does: each theme with its codes around it, circles sized by the '
                 'participants who raised each code, and dashed lines between codes that come up together. The SVG '
                 'opens in browsers, Word and PowerPoint; there is no PNG option, because making one needs more '
                 'than Python\u2019s standard library (the app can save a PNG).', cmd_map)
    project(mp)
    mp.add_argument('-o', '--output', required=True, metavar='FILE', help='where to write the map (.svg)')
    mp.add_argument('--min-turns', type=int, metavar='N',
                    help='join two codes when they come up together in at least N answers (2 if left out)')

    pk = command('pack', 'a coding pack for a second coder: anonymised transcripts, codebook, starter project',
                 'A zip for a second coder with instructions, an anonymised starter project for the app, the '
                 'codebook, a coding template and one text file per transcript.', cmd_pack)
    project(pk)
    pk.add_argument('-o', '--output', required=True, metavar='FILE', help='where to write the pack (.zip)')
    hide_flag(pk)

    sc = command('second', 'add a second coder from their saved project or coding table',
                 'Add a colleague\u2019s coding as the second coder, from the project they saved from a coding pack '
                 'or from a coding table, and say how far you agreed before any discussion.', cmd_second)
    project(sc)
    sc.add_argument('coding', metavar='THEIR_FILE', help='their saved project (.itw.json) or coding table (.csv)')
    sc.add_argument('--name', help='the second coder\u2019s name (the file\u2019s name if left out)')
    sc.add_argument('--save', metavar='PROJECT', help='save the project with the second coder here')
    sc.add_argument('--limit', type=int, default=20, metavar='N', help='how many open disagreements to list (20)')

    s = command('suggest', 'keyword suggestions for sentences nobody has coded',
                'Suggest codes for participant sentences nobody has coded yet, from the codebook\u2019s keywords. '
                'A suggestion is a hint, not a coding decision.', cmd_suggest)
    project(s)
    s.add_argument('-o', '--output', metavar='FILE', help='write the suggestions as CSV')
    s.add_argument('--limit', type=int, default=20, metavar='N', help='how many to print when not writing a file (20)')

    d = command('dump', 'the parity summary that tests/dump_model.js also prints',
                'Print the canonical JSON summary of a folder that tests/dump_model.js prints from the browser '
                'app\u2019s model, for checking that the two agree.', cmd_dump)
    d.add_argument('folder', metavar='FOLDER', help='the folder of study files')
    d.add_argument('--second', metavar='FILE', help='the file name of the second coder\u2019s table')
    return ap


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    args = make_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:  # the output was cut short (for example by head); say nothing more
        try:
            sys.stdout = open(os.devnull, 'w')
        except OSError:
            pass
        return 1
    except (ValueError, OSError) as e:
        sys.stdout.flush()
        print('Could not finish: %s' % e, file=sys.stderr)
        return 1
