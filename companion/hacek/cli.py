"""Háček from the command line.

    python -m hacek import FILES_OR_FOLDERS... -o deck.hacek.json   bring in exports (any mix, whole folders, Anki .apkg)
    python -m hacek check deck.hacek.json [--fix]                   list problems; --fix makes the safe fixes
    python -m hacek drill deck.hacek.json                           today's drill in the terminal, saved after each answer
    python -m hacek report deck.hacek.json -o report.html           this week against last week, as one HTML page
    python -m hacek export deck.hacek.json --to apkg -o deck.apkg   apkg, anki, quizlet, csv or ics
    python -m hacek merge phone.hacek.json laptop.hacek.json -o deck.hacek.json
    python -m hacek coverage deck.hacek.json article.txt            words in a text that are not in your deck yet
    python -m hacek kindle vocab.db -o kindle-words.csv             words you looked up on a Kindle, to give meanings
    python -m hacek plan deck.hacek.json --by 2027-03-20 [-o plan.ics]  new words a day to be ready by a date
    python -m hacek weekly deck.hacek.json --inbox ~/Downloads/vocab  the weekly routine: new files in, fixes, report, reminders
    python -m hacek summary deck.hacek.json                         today's summary, ready to paste
    python -m hacek template -o words.csv                           an empty list to fill in

Run from the companion folder (or put it on PYTHONPATH). Standard library only.
"""
import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from . import model as M
from .anki import write_apkg
from .deckops import coverage, import_paths, kindle_words, merge
from .report import build_report


def plural(n, one, many=None):
    return f'{n} {one if n == 1 else (many or one + "s")}'


def load(path):
    p = Path(path)
    if not p.exists():
        sys.exit(f'No deck at {path}. Make one with: python -m hacek import YOUR_FILES -o {path}')
    try:
        return M.parse_project(M.decode_bytes(p.read_bytes())['text'])
    except ValueError as exc:
        sys.exit(f'{path}: {exc}')


def save(project, path):
    Path(path).write_text(M.serialise_project(project), encoding='utf-8')


def cmd_import(args):
    project = load(args.into) if args.into else M.empty_project(args.today)
    print(f'Reading into {args.output}:')
    before = (len(project['cards']), len(project['log']))
    try:
        reports = import_paths(project, args.paths, args.today, args.lang)
    except FileNotFoundError as exc:
        sys.exit(f'Not found: {exc}')
    if not reports and (len(project['cards']), len(project['log'])) == before:
        print(f'Nothing could be read, so {args.output} was not written. See the reasons above.')
        return 1
    if args.fix:
        n = M.apply_safe_fixes(project)
        print(f'Made {plural(n, "safe fix", "safe fixes")}.')
    save(project, args.output)
    langs = {}
    for c in project['cards']:
        langs[c['lang']] = langs.get(c['lang'], 0) + 1
    print(f'{plural(len(project["cards"]), "word")} ({", ".join(f"{n} {M.lang_name(k)}" for k, n in sorted(langs.items(), key=lambda x: -x[1]))}) '
          f'from {plural(len(reports), "file")}, saved to {args.output}.')
    problems = [(r['name'], p) for r in reports for p in r['problems']]
    if problems:
        print(f'{len(problems)} rows could not be read:')
        for name, p in problems[:20]:
            print(f'  {name} line {p["line"]}: {p["reason"]}')
    issues = [i for i in M.run_checks(project) if i['severity'] != 'info']
    if issues and not args.fix:
        print(f'{plural(len(issues), "thing")} to check: python -m hacek check {args.output}')


def cmd_check(args):
    project = load(args.deck)
    issues = M.run_checks(project)
    shown = [i for i in issues if args.all or i['severity'] != 'info']
    for i in shown:
        print(f'[{i["severity"]}] {i["message"]}')
    if not shown:
        print('Nothing to fix.')
    if args.fix:
        n = M.apply_safe_fixes(project)
        save(project, args.deck)
        print(f'Made {n} safe fixes and saved {args.deck}.')
    fixes = sum(1 for i in issues if i['severity'] == 'fix')
    return 1 if (args.strict and fixes and not args.fix) else 0


VERDICTS = {'right': 'Right', 'accent': 'Nearly: accents', 'spelling': 'Nearly: i or y', 'tone': 'Nearly: tones', 'typo': 'Nearly: a typo',
            'close': 'Close', 'wrong': 'Not this time', 'blank': 'Here it is', 'synonym': 'Another word', 'other-language': 'Other language'}


def cmd_drill(args):
    project = load(args.deck)
    # --new and --direction shape this session only; the deck's own settings are saved unchanged.
    session = dict(project, settings=dict(project['settings']))
    if args.new is not None:
        session['settings']['newPerDay'] = args.new
    if args.direction:
        session['settings']['directions'] = args.direction
    queue = M.build_queue(session, args.today)[: args.limit or None]
    if not queue:
        print('Nothing waiting today.')
        return 0
    by_id = {c['id']: c for c in project['cards']}
    print(f'{len(queue)} to go. Type your answer and press Enter. Empty answer: show it. Ctrl+C or q: stop (everything answered is saved).')
    shown = {}
    pos = 0
    try:
        while pos < len(queue):
            item = queue[pos]
            card = by_id.get(item['id'])
            pos += 1
            if not card:
                continue
            key = item['id'] + item['dir']
            shown[key] = shown.get(key, 0) + 1
            print()
            label = M.lang_name(card['lang'])
            if item['dir'] == 'recall':
                extra = f'  {card["reading"]}' if card['lang'] == 'zh' and card.get('reading') and project['settings'].get('showPinyin') else ''
                print(f'[{pos}/{len(queue)}] {label}: {card["term"]}{extra}\n  What does it mean?')
            else:
                how = 'in pinyin (ni3 hao3 is fine)' if card['lang'] == 'zh' and card.get('reading') and project['settings'].get('zhAnswer') != 'hanzi' else 'in ' + label
                print(f'[{pos}/{len(queue)}] {card["meaning"]}\n  Write it {how}.' + (f'  ({card["notes"]})' if card.get('notes') else ''))
            retried = False
            while True:
                typed = input('> ').strip()
                if typed.lower() == 'q':
                    raise KeyboardInterrupt
                mark = M.mark_answer(project, card, item['dir'], typed)
                if mark['retry'] and not retried:
                    print(f'  {VERDICTS[mark["verdict"]]}: "{mark["other"]["term"]}" is another of your words for this. Try again.')
                    retried = True
                    continue
                if mark['retry']:
                    mark = dict(mark, verdict='wrong', grade=1, retry=False)
                break
            print(f'  {VERDICTS.get(mark["verdict"], mark["verdict"])}: {mark["expected"]}')
            for s in mark.get('slips') or []:
                print('   - ' + M.slip_label(s))
            for n in mark.get('notes') or []:
                print('   - ' + n)
            iv = M.preview_intervals(project, card['id'], item['dir'], args.today)
            names = ['Again', 'Hard', 'Good', 'Easy']
            options = '  '.join(f'{g}={names[g - 1]} ({iv[g]}d)' for g in range(1, 5))
            suggestion = mark['grade']
            while True:
                choice = input(f'  {options}. Enter = {names[suggestion - 1]}: ').strip().lower()
                if choice == 'q':
                    raise KeyboardInterrupt
                if choice in ('', '1', '2', '3', '4'):
                    break
                print('  Type 1, 2, 3 or 4, or press Enter for the suggestion (q stops).')
            g = int(choice) if choice else suggestion
            res = M.grade_item(project, item, g, args.today, mark, typed)
            save(project, args.deck)
            if res['requeue'] and shown[key] < 3:
                queue.insert(min(len(queue), pos + 4), item)
    except (KeyboardInterrupt, EOFError):
        print('\nStopped.')
    save(project, args.deck)
    print()
    print(M.session_summary(project, args.today))
    return 0


def cmd_report(args):
    project = load(args.deck)
    Path(args.output).write_text(build_report(project, args.today, args.days, args.title), encoding='utf-8')
    print(f'Wrote {args.output}.')


def cmd_export(args):
    project = load(args.deck)
    filt = {'lang': args.lang, 'tag': args.tag}
    out = args.output
    if args.to == 'apkg':
        counts = write_apkg(project, out, args.today, filt, history=not args.no_history)
        print(f'Wrote {out}: {counts["notes"]} notes, {counts["cards"]} cards ({counts["carried"]} keep their Háček schedule), {counts["reviews"]} past answers. '
              'In Anki: File, Import.')
        return
    text = {'anki': lambda: M.to_anki(project, filt), 'quizlet': lambda: M.to_quizlet(project, filt), 'csv': lambda: M.to_csv(project, filt),
            'ics': lambda: M.to_ics(project, args.today, {'time': args.time} if args.time else None)['text']}[args.to]()
    newline = '' if args.to in ('csv', 'ics') else None
    with open(out, 'w', encoding='utf-8', newline=newline) as f:
        f.write(text)
    print(f'Wrote {out}.')


def cmd_merge(args):
    base = load(args.decks[0])
    for other_path in args.decks[1:]:
        stats = merge(base, load(other_path))
        print(f'{other_path}: {stats["cards"]} new words, {stats["answers"]} new answers.')
    save(base, args.output)
    print(f'Saved {args.output}: {len(base["cards"])} words, {len(base["log"])} answers, schedule rebuilt from every answer.')


def cmd_coverage(args):
    project = load(args.deck)
    text = M.decode_bytes(Path(args.text).read_bytes())['text']
    if args.text.lower().endswith(('.srt', '.vtt')):
        text = '\n'.join(l for l in text.splitlines() if l.strip() and not l.strip().isdigit() and '-->' not in l and l.strip() != 'WEBVTT')
    lang = args.lang or M.guess_lang(text) or project['settings'].get('defaultLang', 'cs')
    res = coverage(project, text, lang)
    known = sum(n for _, n in res['known'])
    print(f'{M.lang_name(lang)} text: {res["tokens"]} words, {known} ({round(100 * known / max(1, res["tokens"]))}%) look like words in your deck.')
    if lang in ('cs', 'sk'):
        print('(Words are matched by their first five letters, so endings do not matter; treat it as a guide.)')
    print('Most frequent words that are not in your deck:')
    for w, n in res['unknown'][: args.top]:
        print(f'  {n:>3}  {w}')
    if args.output:
        with open(args.output, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['word', 'meaning', 'notes', 'tags', 'language'])
            for word, n in res['unknown'][: args.top]:
                w.writerow([word, '', f'seen {n} times in {Path(args.text).name}', 'Reading', M.lang_name(lang)])
        print(f'Wrote {args.output}: fill in the meanings, then bring it into your deck.')


def cmd_kindle(args):
    project = load(args.deck) if args.deck else None
    try:
        words = kindle_words(args.vocab, args.lang, project)
    except ValueError as exc:
        sys.exit(str(exc))
    with open(args.output, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['word', 'meaning', 'notes', 'tags', 'language'])
        for e in words:
            note = ('Seen in ' + e['book'] + ': ' if e['book'] else 'Seen in: ') + e['usage'] if e['usage'] else ''
            w.writerow([e['word'], '', note, 'Kindle' + (': ' + e['book'] if e['book'] else ''), M.lang_name(e['lang']) if e['lang'] in M.LANGS else e['lang']])
    langs = {}
    for e in words:
        langs[e['lang']] = langs.get(e['lang'], 0) + 1
    print(f'{len(words)} looked-up words not yet in your deck ({", ".join(f"{n} {k}" for k, n in langs.items()) or "none"}). '
          f'Wrote {args.output}: add the meanings, then: python -m hacek import {args.output} --into YOUR_DECK -o YOUR_DECK')


def cmd_plan(args):
    project = load(args.deck)
    plan = M.plan_for_date(project, args.today, {'target': args.by, 'lang': args.lang or '', 'tag': args.tag or '', 'minutes': args.minutes, 'perDay': args.per_day or 0})
    if plan.get('error'):
        sys.exit(plan['error'])
    what = ('"' + plan['tag'] + '"') if plan['tag'] else (M.lang_name(plan['lang']) if plan['lang'] else 'your deck')
    print(f'Ready by {M.long_date(plan["target"])} ({plural(plan["days"], "day")}): {plural(plan["words"], "word")} in {what}, {plan["newWords"]} not started yet.')
    if plan['newWords']:
        print(f'Learn {plural(plan["perDay"], "new word")} a day until {M.long_date(plan["lastNewDate"])}, then {plural(plan["spareDays"], "day")} of revision only.')
    avg = round(plan['avgMinutes'])
    print(('Under a minute a day on average,' if avg < 1 else f'About {plural(avg, "minute")} a day on average,') + f' {plan["peakMinutes"]} at most (on {M.long_date(plan["peakDate"])}). '
          + ('That fits' if plan['fits'] else 'That is more than') + f' your {plan["budget"]} minutes.')
    print(f'On the day you should recall about {round(100 * plan["readiness"])}% of them (estimated from your memory so far).')
    print()
    print('Week starting      New  Reviews  Minutes a day')
    for i in range(0, len(plan['daily']), 7):
        week = plan['daily'][i:i + 7]
        print(f'{M.long_date(week[0]["date"]):<18} {sum(d["new"] for d in week):>4}  {sum(d["reviews"] for d in week):>7}  {round(sum(d["minutes"] for d in week) / len(week)):>6}')
    if args.output:
        with open(args.output, 'w', encoding='utf-8', newline='') as f:
            f.write(M.plan_ics(plan, {'time': args.time}))
        print(f'Wrote {args.output}: one calendar entry a day with that day\'s plan.')
    if args.apply:
        project['settings']['newPerDay'] = plan['perDay']
        save(project, args.deck)
        print(f'Set {args.deck} to {plan["perDay"]} new words a day.')


def cmd_weekly(args):
    """The routine that comes round every week, in one command (it suits a scheduled job)."""
    import hashlib
    from .deckops import files_in
    deck_path = Path(args.deck)
    project = load(args.deck) if deck_path.exists() else M.empty_project(args.today)
    out_dir = Path(args.out) if args.out else deck_path.resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    seen = {s.get('sha1') for s in project['sources'] if s.get('sha1')}
    try:
        files = files_in([args.inbox]) if args.inbox else []
    except FileNotFoundError as exc:
        sys.exit(f'No inbox folder at {exc}.')
    fresh = []
    for f in files:
        if f.resolve() == deck_path.resolve() or f.suffix.lower() == '.json' and 'hacek' in f.name.lower():
            continue
        digest = hashlib.sha1(f.read_bytes()).hexdigest()
        if digest not in seen:
            fresh.append((f, digest))
    added = 0
    print(f'{len(fresh)} new or changed file{"" if len(fresh) == 1 else "s"} in {args.inbox}.' if args.inbox else 'No inbox given.')
    for f, digest in fresh:
        before = len(project['cards'])
        reports = import_paths(project, [f], args.today, None)
        for r in reports:
            r['sha1'] = digest
        added += len(project['cards']) - before
    fixes = M.apply_safe_fixes(project) if not args.no_fix else 0
    save(project, args.deck)
    report_path = out_dir / 'hacek-report.html'
    report_path.write_text(build_report(project, args.today, 7), encoding='utf-8')
    ics = M.to_ics(project, args.today, {'time': args.time} if args.time else None)
    (out_dir / 'hacek-reminders.ics').write_bytes(ics['text'].encode('utf-8'))
    a = M.analyse(project, args.today)
    issues = [i for i in M.run_checks(project) if i['severity'] == 'check']
    print(f'{plural(added, "new word")}; {plural(fixes, "safe fix", "safe fixes")} made; {plural(len(issues), "card")} to check by hand.')
    print(f'{plural(a["dueToday"], "review")} and {plural(a["newToday"], "new word")} waiting today; {plural(len(a["leeches"]), "stubborn word")}.')
    print(f'Wrote {report_path} and {out_dir / "hacek-reminders.ics"} ({plural(ics["events"], "reminder")}). Deck saved to {args.deck}.')


def cmd_summary(args):
    print(M.session_summary(load(args.deck), args.date or args.today))


def cmd_template(args):
    with open(args.output, 'w', encoding='utf-8', newline='') as f:
        f.write(M.template_csv())
    print(f'Wrote {args.output}.')


def build_parser():
    p = argparse.ArgumentParser(prog='python -m hacek', description='Háček: your own word lists, drilled with marking that understands accents and tones.')
    p.add_argument('--today', default=date.today().isoformat(), help='treat this date (YYYY-MM-DD) as today')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('import', help='bring exports and whole folders into a deck')
    s.add_argument('paths', nargs='+')
    s.add_argument('-o', '--output', required=True)
    s.add_argument('--into', help='add to this existing deck file')
    s.add_argument('--lang', help='language code for every word (cs, sk, zh, ...)')
    s.add_argument('--fix', action='store_true', help='make the safe fixes straight away')
    s.set_defaults(func=cmd_import)
    s = sub.add_parser('check', help='list duplicates, accent twins, mixed-up languages and bad pinyin')
    s.add_argument('deck')
    s.add_argument('--fix', action='store_true')
    s.add_argument('--all', action='store_true', help='include notes such as synonyms')
    s.add_argument('--strict', action='store_true', help='exit with status 1 if fixes are waiting (for scripts)')
    s.set_defaults(func=cmd_check)
    s = sub.add_parser('drill', help="today's drill in the terminal")
    s.add_argument('deck')
    s.add_argument('--new', type=int)
    s.add_argument('--limit', type=int)
    s.add_argument('--direction', choices=['both', 'recall', 'produce'])
    s.set_defaults(func=cmd_drill)
    s = sub.add_parser('report', help='this week against last week, as HTML')
    s.add_argument('deck')
    s.add_argument('-o', '--output', default='hacek-report.html')
    s.add_argument('--days', type=int, default=7)
    s.add_argument('--title')
    s.set_defaults(func=cmd_report)
    s = sub.add_parser('export', help='Anki package or text, Quizlet, CSV or calendar')
    s.add_argument('deck')
    s.add_argument('--to', choices=['apkg', 'anki', 'quizlet', 'csv', 'ics'], required=True)
    s.add_argument('-o', '--output', required=True)
    s.add_argument('--lang')
    s.add_argument('--tag')
    s.add_argument('--time', help='reminder time for ics, HH:MM')
    s.add_argument('--no-history', action='store_true', help='apkg: leave out past answers')
    s.set_defaults(func=cmd_export)
    s = sub.add_parser('merge', help='combine decks from two devices; the schedule is rebuilt from every answer')
    s.add_argument('decks', nargs='+')
    s.add_argument('-o', '--output', required=True)
    s.set_defaults(func=cmd_merge)
    s = sub.add_parser('coverage', help='which words in a text are not in your deck yet')
    s.add_argument('deck')
    s.add_argument('text')
    s.add_argument('--lang')
    s.add_argument('--top', type=int, default=30)
    s.add_argument('-o', '--output', help='write the unknown words as a CSV to fill in and import')
    s.set_defaults(func=cmd_coverage)
    s = sub.add_parser('kindle', help='words you looked up on a Kindle (vocab.db), as a list to fill in')
    s.add_argument('vocab')
    s.add_argument('-o', '--output', default='kindle-words.csv')
    s.add_argument('--lang', help='only this language code (cs, sk, zh, ...)')
    s.add_argument('--deck', help='leave out words already in this deck')
    s.set_defaults(func=cmd_kindle)
    s = sub.add_parser('plan', help='new words a day to know a list by a date')
    s.add_argument('deck')
    s.add_argument('--by', required=True, help='the date, YYYY-MM-DD')
    s.add_argument('--lang')
    s.add_argument('--tag')
    s.add_argument('--minutes', type=int, default=20, help='minutes a day you can give it')
    s.add_argument('--per-day', type=int, help='new words a day, instead of working it out')
    s.add_argument('--time', default='19:30', help='time of day for the calendar entries')
    s.add_argument('-o', '--output', help='write the plan as a calendar (.ics)')
    s.add_argument('--apply', action='store_true', help='set the deck to the planned new words a day')
    s.set_defaults(func=cmd_plan)
    s = sub.add_parser('weekly', help='new files from an inbox folder, safe fixes, report and reminders in one go')
    s.add_argument('deck')
    s.add_argument('--inbox', help='folder where you drop this week\'s exports')
    s.add_argument('--out', help='folder for the report and reminders (default: next to the deck)')
    s.add_argument('--time', help='reminder time, HH:MM')
    s.add_argument('--no-fix', action='store_true', help='do not make the safe fixes')
    s.set_defaults(func=cmd_weekly)
    s = sub.add_parser('summary', help="today's summary, ready to paste")
    s.add_argument('deck')
    s.add_argument('--date')
    s.set_defaults(func=cmd_summary)
    s = sub.add_parser('template', help='an empty word list to fill in')
    s.add_argument('-o', '--output', default='hacek-template.csv')
    s.set_defaults(func=cmd_template)
    return p


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    args = build_parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == '__main__':
    sys.exit(main())
