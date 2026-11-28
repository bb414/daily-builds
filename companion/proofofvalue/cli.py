"""Command line for Proof of value.

    python -m proofofvalue merge FOLDER [--org NAME] [--merge] [-o OUTDIR]   read a folder of form exports into one project
    python -m proofofvalue read FILE... [-o project.json]                   read exports (or a pasted table saved as .tsv) into a project
    python -m proofofvalue score PROJECT [-o scored.csv]                     rank every idea with its reasons
    python -m proofofvalue plan PROJECT [-o OUTDIR]                          choose the pilots and write charters, .ics and CSVs
    python -m proofofvalue judge PROJECT [--pilot ID] [--timelog F | --sales F] [--usage F] [--errors F] [--decide VERDICT --by NAME --note TEXT]
    python -m proofofvalue due PROJECT [--days N] [--today YYYY-MM-DD]       reviews due soon (exit code 3 when any is overdue)
    python -m proofofvalue changes PROJECT [--read EXPORT...] [--save]       what changed since the last checkpoint (next quarter's re-check)
    python -m proofofvalue workshop FOLDER --project PROJECT [--sheet FILE]  combine several people's estimate sheets
    python -m proofofvalue report PROJECT [-o report.html]                   a quarterly portfolio report as one HTML page
    python -m proofofvalue sensitivity PROJECT [-o sensitivity.csv]          which single estimate would flip each choice
    python -m proofofvalue logs FOLDER --project PROJECT [-o logs.csv]       analyse a folder of pilot time logs

Everything is read and written locally; nothing is sent anywhere.
"""

import argparse
import datetime
import os
import sys

from . import model as m
from . import jobs
from .report import report_html


def today_day(text=None):
    if text:
        d = m.from_iso(text)
        if d is None:
            raise SystemExit('--today must be a date like 2026-11-28')
        return d
    t = datetime.date.today()
    return m.days_from_civil(t.year, t.month, t.day)


def write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    # A CSV starts with a byte order mark so that spreadsheets open it as UTF-8, as the browser's downloads do.
    if path.lower().endswith('.csv'):
        text = '\ufeff' + text
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)
    print('Wrote ' + path)


def load_project(path):
    r = m.read_project(jobs.read_text(path))
    if not r['project']:
        raise SystemExit('%s: %s' % (path, ' '.join(r['messages'])))
    for msg in r['messages']:
        print('Note: ' + msg, file=sys.stderr)
    return r['project']


def cmd_merge(a):
    if not os.path.isdir(a.folder):
        raise SystemExit('%s is not a folder' % a.folder)
    res = jobs.merge_folder(a.folder, org=a.org, date=m.iso(today_day(a.today)), auto_merge=a.merge)
    out = a.output
    m.take_snapshot(res['project'], m.analyse(res['project']), today_day(a.today))
    write(os.path.join(out, 'project.json'), m.project_json(res['project'], today_day(a.today)))
    write(os.path.join(out, 'register.csv'), m.register_csv(res['project']))
    report = jobs.merge_report(res)
    write(os.path.join(out, 'merge-report.txt'), report)
    print(report, end='')
    return 0


def cmd_read(a):
    p = m.new_project()
    p['settings']['org'] = a.org
    for path in a.files:
        res = m.read_ideas(jobs.read_text(path), os.path.basename(path))
        if res['error']:
            print('%s: %s' % (path, res['error']), file=sys.stderr)
            continue
        add = m.add_ideas(p, res, m.iso(today_day(a.today)))
        print('%s: %s, %s added, %s, %s' % (path, m.plural(res['rows'], 'row'), m.plural(len(add['added']), 'idea'), m.plural(add['repeats'], 'repeat'),
                                            m.plural(sum(1 for x in res['messages'] if x['level'] == 'error'), 'problem')))
        for x in res['messages']:
            if x['level'] == 'error':
                print('    ' + x['text'])
        if add['capped']:
            print('    ' + add['messages'][-1])
    m.take_snapshot(p, m.analyse(p), today_day(a.today))
    write(a.output, m.project_json(p, today_day(a.today)))
    return 0


def cmd_score(a):
    p = load_project(a.project)
    an = m.analyse(p)
    if a.output:
        write(a.output, m.scored_csv(an))
    for s in an['scored'][:a.top]:
        print('%3d. %-5s %-42s score %3d  %s a year likely  %s' % (s['rank'], s['id'], s['title'][:42], s['priority'], m.gbp(s['annual'][1]),
                                                                  'governance review' if s['governance'] else ''))
    return 0


def cmd_plan(a):
    p = load_project(a.project)
    if a.start:
        if m.from_iso(a.start) is None:
            raise SystemExit('--start must be a date like 2027-01-11')
        p['round']['start'] = a.start
    if a.capacity is not None:
        p['round']['capacity'] = a.capacity
    if a.budget is not None:
        p['round']['budget'] = a.budget * 100
    an = m.analyse(p)
    pf = an['portfolio']
    stem = a.output
    charters = an['drafts'] + p['pilots']
    write(os.path.join(stem, 'portfolio.csv'), m.portfolio_csv(an))
    write(os.path.join(stem, 'charters.md'), m.charters_markdown(charters, p['settings']['org']))
    write(os.path.join(stem, 'pilot-reviews.ics'), m.ics_file(charters, today_day(a.today)))
    print('%s for %s: %d of %d people-weeks, %s of %s from the budget (%s searched%s).' % (
        m.plural(len(pf['chosen']), 'pilot'), p['round']['name'], pf['weeks'] + pf['committedWeeks'], p['round']['capacity'], m.gbp(pf['spend'] + pf['committedSpend']),
        m.gbp(p['round']['budget']), m.plural(pf['nodes'], 'combination'), '; stopped early' if not pf['proven'] else ''))
    if pf['committed']:
        print('  already agreed for this round: ' + '; '.join('%s %s (%d people-weeks, %s)' % (c['id'], c['title'], c['weeks'], m.gbp(c['spend'])) for c in pf['committed']))
    for msg in pf['messages']:
        print('  ' + msg)
    chosen = set(c['id'] for c in pf['chosen'])
    for d in an['duplicates']:
        if d['a'] in chosen and d['b'] in chosen:
            print('  Warning: %s and %s look like the same idea, so the plan may count the same work twice; merge them first.' % (d['a'], d['b']))
    for c in an['drafts']:
        if c['measure'] == 'sales':
            print('  %s %-40s minimum worthwhile %s a site a day, target %s, %d site-days each side, payback %s' % (
                c['ideaId'], c['title'][:40], m.gbp_pence(c['salesMinimum']), m.gbp_pence(c['salesTarget']), c['samples'], m.months_text(c['payback'])))
        else:
            print('  %s %-40s minimum worthwhile %d%%, target %d%%, %d timings each side, payback %s' % (
                c['ideaId'], c['title'][:40], c['minimum'], c['target'], c['samples'], m.months_text(c['payback'])))
        for k in m.charter_checks(c, today_day(a.today), p['settings']['longestWeeks']):
            print('      %s %s' % ('fix:' if k['level'] == 'fix' else 'note:', k['text']))
    for w in m.what_more(p, an['scored']):
        print('  ' + w['text'])
    for x in pf['left'][:a.top]:
        print('  left out %s %s: %s' % (x['id'], x['title'], x['why']))
    return 0


def cmd_judge(a):
    p = load_project(a.project)
    ident = a.pilot
    if not ident:
        waiting = [x for x in p['pilots'] if x['status'] == 'agreed']
        if not waiting:
            raise SystemExit('No pilot is waiting for a verdict; name one with --pilot.')
        ident = waiting[0]['ideaId']
    pl = m.find_pilot(p, ident)
    if not pl:
        raise SystemExit('No agreed pilot %s in this project.' % ident)
    for key, path in (('timelog', a.timelog), ('usage', a.usage), ('errorlog', a.errors), ('saleslog', a.sales)):
        if path:
            pl['evidence'][key] = {'name': os.path.basename(path), 'text': jobs.read_text(path)}
    v = m.judge_pilot(pl)
    print('%s %s: %s' % (pl['ideaId'], pl['title'], m.VERDICT_WORDS[v['verdict']].upper()))
    for r in v['reasons']:
        print('  ' + r)
    for c in v['cautions']:
        print('  Caution: ' + c)
    if v['log']:
        for msg in v['log']['messages'][:a.top]:
            print('  ' + msg)
    if a.decide:
        if pl['status'] != 'agreed':
            raise SystemExit('This pilot has already been decided.')
        if a.decide != v['verdict'] and not (a.note or '').strip():
            raise SystemExit('Logging "%s" goes against the agreed rule (%s): add --note saying why.' % (a.decide, v['verdict']))
        m.decide(p, ident, a.decide, m.iso(today_day(a.today)), a.by or '', a.note or '')
        print('Logged: %s.' % m.VERDICT_WORDS[a.decide])
    if a.decide or a.save or a.output:
        write(a.output or a.project, m.project_json(p, today_day(a.today)))
    elif a.timelog or a.usage or a.errors or a.sales:
        print('Not saved: add --save to keep this evidence in %s, or -o FILE to write a copy.' % a.project)
    return 0


def cmd_due(a):
    p = load_project(a.project)
    today = today_day(a.today)
    print(jobs.due_text(p, today, a.days), end='')
    overdue = [r for r in m.reviews_due(p, today, a.days) if r['overdue']]
    return 3 if overdue else 0


def cmd_changes(a):
    p = load_project(a.project)
    today = today_day(a.today)
    if a.read:
        for path in a.read:
            res = m.read_ideas(jobs.read_text(path), os.path.basename(path))
            if res['error']:
                print('%s: %s' % (path, res['error']), file=sys.stderr)
                continue
            add = m.add_ideas(p, res, m.iso(today))
            print('%s: %s added, %d already in the project.' % (path, m.plural(len(add['added']), 'new idea'), add['repeats']))
            if add['capped']:
                print('    ' + add['messages'][-1])
    an = m.analyse(p)
    ch = m.changes_since(p, an)
    if not ch:
        print('This project has no checkpoint yet; save it (or use --save) and the next run will compare with it.')
    else:
        print('What changed since %s:' % m.date_text(m.from_iso(ch['since'])))
        for t in m.changes_text(ch):
            print('  - ' + t)
    print(jobs.due_text(p, today, 14), end='')
    if a.save or a.output:
        if a.save:
            m.take_snapshot(p, an, today)
        write(a.output or a.project, m.project_json(p, today))
    elif a.read:
        print('Not saved: add --save to update %s (and set a new checkpoint), or -o FILE to write a copy.' % a.project)
    return 0


def cmd_workshop(a):
    p = load_project(a.project)
    if a.sheet:
        write(a.sheet, m.ratings_template(p))
        if not a.folder:
            return 0
    if not a.folder or not os.path.isdir(a.folder):
        raise SystemExit('Give a folder of filled-in estimate sheets (or --sheet FILE for a blank one).')
    ratings = []
    for path in jobs.list_tables(a.folder):
        r = m.read_ratings(jobs.read_text(path), p, os.path.basename(path))
        if r['error']:
            print('%s: %s' % (os.path.basename(path), r['error']))
            continue
        print('%s: %s%s' % (os.path.basename(path), m.plural(len(r['ratings']), 'estimate'), '' if not r['messages'] else ', %s could not be used' % m.plural(len(r['messages']), 'entry', 'entries')))
        for msg in r['messages']:
            print('    ' + msg)
        ratings.extend(r['ratings'])
    if not ratings:
        raise SystemExit('No estimates could be read.')
    summary = m.combine_ratings(p, ratings)
    flags = [(r, f) for r in summary for f in r['flags']]
    people = sorted(set(x['rater'] for x in ratings))
    print('Combined %s from %s for %s; %s to talk through.' % (m.plural(len(ratings), 'estimate'), m.plural(len(people), 'person', 'people'), m.plural(len(summary), 'idea'),
                                                             m.plural(len(flags), 'disagreement')))
    for r, f in flags:
        print('  %s %s: %s' % (r['id'], r['title'], f))
    out = a.output or os.path.dirname(os.path.abspath(a.project))
    write(os.path.join(out, 'combined-estimates.csv'), m.ratings_csv(summary))
    m.take_snapshot(p, m.analyse(p), today_day(a.today))
    write(os.path.join(out, 'project-with-estimates.json'), m.project_json(p, today_day(a.today)))
    return 0


def cmd_report(a):
    p = load_project(a.project)
    write(a.output, report_html(p, today_day(a.today), a.title))
    return 0


def cmd_sensitivity(a):
    p = load_project(a.project)
    res = jobs.sensitivity(p, a.limit)
    if a.output:
        write(a.output, jobs.sensitivity_csv(res))
    print(jobs.sensitivity_text(res), end='')
    return 0


def cmd_logs(a):
    p = load_project(a.project)
    rows = jobs.logs_folder(a.folder, p, a.pilot or '')
    if a.output:
        write(a.output, jobs.logs_csv(rows))
    for r in rows:
        if r['error']:
            print('%s: %s' % (r['file'], r['error']))
            continue
        s = r['saving']
        f = m.gbp_pence if r['measure'] == 'sales' else m.pct_bp
        print('%s (%s %s): %d before, %d during, %d left out; %s %s (%s to %s): %s' % (
            r['file'], r['pilot'], r['title'], r['nBefore'], r['nAfter'], r['excluded'], 'extra sales a site a day' if r['measure'] == 'sales' else 'saving',
            f(s['point']) if s else '-', f(s['lo']) if s else '-', f(s['hi']) if s else '-', m.VERDICT_WORDS.get(r['verdict'], 'no verdict')))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='proofofvalue', description='Score staff AI ideas, choose pilots, agree the stop-or-scale rule up front and judge the evidence.')
    ap.add_argument('--today', help='treat this date (YYYY-MM-DD) as today')
    sub = ap.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('merge', help='read a folder of form exports into one project')
    s.add_argument('folder')
    s.add_argument('--org', default='')
    s.add_argument('--merge', action='store_true', help='merge each near-duplicate into the earlier idea')
    s.add_argument('-o', '--output', default='merged')
    s.set_defaults(fn=cmd_merge)

    s = sub.add_parser('read', help='read exports into a new project file')
    s.add_argument('files', nargs='+')
    s.add_argument('--org', default='')
    s.add_argument('-o', '--output', default='project.json')
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser('score', help='rank every idea')
    s.add_argument('project')
    s.add_argument('-o', '--output')
    s.add_argument('--top', type=int, default=30)
    s.set_defaults(fn=cmd_score)

    s = sub.add_parser('plan', help='choose pilots and write charters, review dates and the portfolio')
    s.add_argument('project')
    s.add_argument('--start')
    s.add_argument('--capacity', type=int)
    s.add_argument('--budget', type=int, help='pounds')
    s.add_argument('--top', type=int, default=10)
    s.add_argument('-o', '--output', default='plan')
    s.set_defaults(fn=cmd_plan)

    s = sub.add_parser('judge', help="judge a pilot's evidence against its agreed rule, and optionally log the decision")
    s.add_argument('project')
    s.add_argument('--pilot')
    s.add_argument('--timelog')
    s.add_argument('--usage')
    s.add_argument('--errors')
    s.add_argument('--sales', help='a daily sales log, for a pilot judged on extra sales')
    s.add_argument('--decide', choices=['scale', 'extend', 'stop'])
    s.add_argument('--by')
    s.add_argument('--note')
    s.add_argument('--top', type=int, default=12)
    s.add_argument('--save', action='store_true', help='save the new evidence back into the project file')
    s.add_argument('-o', '--output', help='write the updated project here instead of changing the project file')
    s.set_defaults(fn=cmd_judge)

    s = sub.add_parser('due', help='reviews due in the next N days')
    s.add_argument('project')
    s.add_argument('--days', type=int, default=30)
    s.set_defaults(fn=cmd_due)

    s = sub.add_parser('changes', help='what changed since the last checkpoint, optionally after reading new exports on top')
    s.add_argument('project')
    s.add_argument('--read', nargs='*', help='exports to read on top (repeats are skipped)')
    s.add_argument('--save', action='store_true', help='save the project file with a new checkpoint after reporting')
    s.add_argument('-o', '--output', help='write the updated project here instead of changing the project file')
    s.set_defaults(fn=cmd_changes)

    s = sub.add_parser('workshop', help="combine a folder of people's estimate sheets into the project")
    s.add_argument('folder', nargs='?')
    s.add_argument('--project', required=True)
    s.add_argument('--sheet', help='write a blank estimates sheet for the project\'s ideas to this file')
    s.add_argument('-o', '--output', help='folder for the combined estimates and the updated project')
    s.set_defaults(fn=cmd_workshop)

    s = sub.add_parser('report', help='a quarterly portfolio report as HTML')
    s.add_argument('project')
    s.add_argument('--title', default='')
    s.add_argument('-o', '--output', default='portfolio-report.html')
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser('sensitivity', help='which single estimate would flip each choice')
    s.add_argument('project')
    s.add_argument('--limit', type=int, default=12)
    s.add_argument('-o', '--output')
    s.set_defaults(fn=cmd_sensitivity)

    s = sub.add_parser('logs', help='analyse a folder of pilot time logs')
    s.add_argument('folder')
    s.add_argument('--project', required=True)
    s.add_argument('--pilot')
    s.add_argument('-o', '--output')
    s.set_defaults(fn=cmd_logs)

    a = ap.parse_args(argv)
    return a.fn(a)
