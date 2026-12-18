"""The command line: python3 -m oncue <command>.

Every command reads files the way the browser app does, says in plain words
why a file could not be read, and carries on with the rest. Nothing is ever
written over an existing file unless --force is given.
"""

import argparse
import csv
import os
import sys
import time

from . import disk, folders, media, report
from . import model as M
from .compat import js_num

ENCODINGS = list(M.ENCODING_LABELS)
FORMATS = list(M.OUTPUTS)
PRESETS = list(M.PRESETS)
FIX_DONE = {'ad': 'adverts or credits taken out', 'hi': 'sound labels taken out', 'ocr': 'scanning slips mended',
            'empty': 'empty lines taken out', 'dup': 'repeated lines joined', 'reflow': 'long lines re-broken',
            'split': 'lines split in two', 'overlap': 'overlaps ended', 'gap': 'flicker gaps closed',
            'extend': 'fast lines given more time'}


def plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


def read_all(paths, args, out):
    """Documents from every path; prints the reason for each file not read.
    Returns (documents, [(label, reason)] for the files not read)."""
    docs, rejected = [], []
    opts = {'encoding': args.read_as} if getattr(args, 'read_as', None) else None
    for path in paths:
        found, bad = disk.read_path(path, opts)
        for label, why in bad:
            out(label + ': not read. ' + why)
        rejected += bad
        docs += found
    return docs, rejected


def target_for(doc, fmt, tag, out_dir=None, always=False, force=False):
    """Where to save a document's new version: in out_dir or next to the
    original, named so players find it. The tag goes into the name when a
    file of that name is already there, the original or another (say the
    first version of a file that has since been synced), or always, if asked."""
    name = disk.name_for(doc.get('name') or os.path.basename(doc['path']), fmt, disk.lang_code(doc))
    path = os.path.join(out_dir or os.path.dirname(doc['path']), name)
    if always or (os.path.exists(path) and (disk.same_file(path, doc['path']) or not force)):
        path = disk.tagged(path, tag)
    return path if force else disk.free_path(path)


def save(doc, cues, fmt, path, args, out, encoding='utf-8', crlf=False):
    """Write one file and say so; False when it was left alone."""
    text = disk.render(doc, cues, fmt, crlf, False if getattr(args, 'no_speakers', False) else (True if getattr(args, 'speakers', False) else None))
    missing = M.unencodable(text, encoding)
    try:
        disk.write_text(path, text, encoding, getattr(args, 'force', False))
    except disk.Exists:
        out('  Not saved: ' + path + ' already exists (use --force to replace it).')
        return False
    except OSError as e:
        out('  Not saved: ' + path + ' could not be written (' + (e.strerror or str(e)).lower() + ').')
        return False
    out('  Saved as ' + path + ' (' + M.OUTPUTS[fmt]['label'] + ', ' + M.ENCODING_LABELS[encoding] + ').')
    if missing:
        shown = ' '.join('\u201c' + c + '\u201d' for c in missing[:8]) + (' and more' if len(missing) > 8 else '')
        out('  ' + M.ENCODING_LABELS[encoding] + ' has no room for ' + shown + '; they were written as question marks. UTF-8 holds every letter.')
    return True

# ------------------------------------------------------------ info


def describe(doc):
    """What was read, as the app's Read view puts it."""
    cues, enc, lang = doc['cues'], doc['encoding'], doc.get('lang') or {}
    last = max(c['end'] for c in cues)
    lines = [doc['label']]
    read = 'Read as ' + str(doc.get('formatName')) + ': ' + plural(len(cues), 'line') + ' running from ' + M.fmt_time(cues[0]['start'], 'clock') + ' to ' + M.fmt_time(last, 'clock')
    if lang.get('name'):
        read += ', in ' + ('' if lang.get('sure') else 'what looks like ') + lang['name']
    lines.append('  ' + read + '.')
    conf = {'likely': ' (very likely)', 'guess': ' (a best guess: check the letters below)'}.get(enc.get('confidence'), '')
    lines.append('  Letters: ' + str(enc.get('label')) + conf + ', because ' + str(enc.get('reason')) + '.')
    if enc.get('alternatives'):
        lines.append('  Other possible readings: ' + ', '.join(a['label'] + ' (' + js_num(a['score']) + ')' for a in enc['alternatives']) + '.')
    lines.append('  Language: ' + ((lang.get('name') or '') + ' (' + lang['code'] + ')' if lang.get('code') else 'not recognised') + '.')
    lines.append('  Span: ' + M.fmt_time(cues[0]['start'], 'default') + ' to ' + M.fmt_time(last, 'default') + ' (' + M.fmt_span(last - cues[0]['start']) + ').')
    speakers = list(dict.fromkeys(c['speaker'] for c in cues if c.get('speaker')))
    if speakers:
        lines.append('  Speakers: ' + ', '.join(speakers[:12]) + (' and more' if len(speakers) > 12 else '') + '.')
    odd = disk.warning_lines(doc)
    lines.append('  Oddities: none; nothing odd about the file itself.' if not odd else '  Oddities:')
    lines += ['    - ' + w for w in odd]
    lines.append('  First lines, as read:')
    lines += ['    ' + M.fmt_time(c['start'], 'srt') + '  ' + M.plain(c['text']).replace('\n', ' / ') for c in cues[:5]]
    return '\n'.join(lines)


def cmd_info(args, out):
    failed = 0
    for path in args.files:
        docs, rejected = read_all([path], args, out)
        failed += len(rejected)
        for doc in docs:
            out(describe(doc))
            out('')
    return 1 if failed else 0

# ------------------------------------------------------------ convert, shift, fps


def cmd_convert(args, out):
    docs, rejected = read_all(args.files, args, out)
    failed = len(rejected)
    for doc in docs:
        out(doc['label'] + ': ' + plural(len(doc['cues']), 'line') + ' read as ' + str(doc.get('formatName')) + '.')
        path = target_for(doc, args.to, 'converted', args.out, force=args.force)
        failed += not save(doc, doc['cues'], args.to, path, args, out, args.encoding, args.crlf)
    return 1 if failed else 0


def _retime(args, out, a, b, done, tag):
    docs, rejected = read_all([args.file], args, out)
    failed = len(rejected)
    if args.out and len(docs) > 1:
        out('--out names one file, but ' + args.file + ' holds ' + plural(len(docs), 'subtitle file') + '; leave --out off to save each next to it.')
        return 1
    for doc in docs:
        cues = M.apply_linear(doc['cues'], a, b)
        out(doc['label'] + ': ' + done(doc, cues))
        early = sum(1 for c in cues if c['start'] < 0)
        if early:
            out('  ' + plural(early, 'line') + ' now start before the film does; they are saved as starting at 0:00.')
        fmt = disk.output_format(doc, args.format)
        failed += not save(doc, cues, fmt, args.out or target_for(doc, fmt, tag, always=True, force=args.force), args, out)
    return 1 if failed else 0


def cmd_shift(args, out):
    ms = M.parse_time_input(args.by, 25)
    if ms is None:
        out('That amount was not understood. Try -2.5 or 1:02.5 (a negative amount with a colon needs an equals sign: --by=-1:02.5).')
        return 2
    def done(doc, cues):
        return plural(len(cues), 'line') + ' moved ' + ('earlier' if ms < 0 else 'later') + ' by ' + M.fmt_span(ms) + '.'
    return _retime(args, out, 1, ms, done, 'shifted')


def cmd_fps(args, out):
    if args.source <= 0 or args.dest <= 0:
        out('Frame rates must be more than zero.')
        return 2
    ratio = M.fps_ratio(args.source, args.dest)

    def done(doc, cues):
        pair = M.describe_ratio(ratio)
        last = doc['cues'][-1]['start']
        text = ('changed from ' + js_num(args.source) + ' to ' + js_num(args.dest) + ' frames a second: the last line moves ' + M.fmt_span(cues[-1]['start'] - last)
                + (' later' if ratio > 1 else ' earlier') + '.')
        return text + (' (A file ' + pair['label'] + '.)' if pair else '')
    return _retime(args, out, ratio, 0, done, 'retimed')

# ------------------------------------------------------------ sync


def reference_for(path, out):
    """Speech found in a film or recording, or a subtitle file in time; with how to describe it."""
    name = os.path.basename(path)
    try:
        with open(path, 'rb') as fh:
            head = fh.read(64)
    except OSError as e:
        raise media.MediaError(name + ' could not be opened (' + (e.strerror or str(e)).lower() + ').') from None
    sniffed = M.sniff_binary(head, name)
    if media.is_media_name(path) or (sniffed and sniffed['kind'] == 'media'):
        out('Listening for voices in ' + name + '\u2026')
        act = media.speech_activity_of(path)
        if act['weak']:
            out('The sound is very even all the way through (music, or a quiet recording), so voices are hard to pick out. Check the result by ear.')
        return act, 'the sound of ' + name, 'sound'
    docs, rejected = disk.read_path(path)
    if not docs:
        raise media.MediaError(name + ' is neither a film nor subtitles to line up with: ' + rejected[0][1])
    return M.reference_activity(docs[0]['cues']), docs[0]['label'], 'subtitles'


def cmd_sync(args, out):
    docs, rejected = read_all([args.subs], args, out)
    failed = len(rejected)
    if not docs:
        return 1
    if args.out and len(docs) > 1:
        out('--out names one file, but ' + args.subs + ' holds ' + plural(len(docs), 'subtitle file') + '; leave --out off to save each next to it.')
        return 1
    try:
        act, what, kind = reference_for(args.to, out)
    except media.MediaError as e:
        out(str(e))
        return 1
    for doc in docs:
        out(doc['label'] + ', against ' + what + ':')
        res, cues, split = folders.best_timing(doc['cues'], act, args.parts)
        if not res['ok']:
            out('  ' + res['why'])
            failed += 1
            continue
        if res['confidence'] == 'low' and kind == 'sound' and not args.anyway:
            fit = M.describe_sync(res, doc['cues'])
            out('  No clear match between these lines and the talking, so nothing was saved. The closest fit: '
                + fit[0].lower() + fit[1:] + ' Words and talking would agree only '
                + str(folders.percent(res['agreementAfter'])) + '% of the time. Is it the right film? If it is, add --anyway to save the closest fit.')
            failed += 1
            continue
        if split:
            out('  One shift does not fit every line, so it was lined up ' + folders.describe_timing(res, split, doc['cues']))
        else:
            out('  ' + M.describe_sync(res, doc['cues']))
        reason = {'high': 'the best fit stands well clear of any other', 'medium': 'the best fit is ahead, but not by much',
                  'low': 'little to go on, so check it by ear'}[res['confidence']]
        out('  Confidence: ' + res['confidence'] + ' (' + reason + ').')
        out('  Agreement with the ' + ('sound' if kind == 'sound' else 'other file') + ': ' + str(folders.percent(res['agreementBefore']))
            + '% before, ' + str(folders.percent(M.agreement(act['frames'], cues, 1, 0) if split else res['agreementAfter'])) + '% after.')
        fmt = disk.output_format(doc, args.format)
        path = args.out
        if not path and kind == 'sound' and media.is_video_name(args.to):
            name = M.output_name(doc['name'], fmt, {'lang': disk.lang_code(doc), 'videoName': os.path.basename(args.to)})
            path = os.path.join(os.path.dirname(args.to), name)
            if os.path.exists(path) and disk.same_file(path, doc['path']):
                path = disk.tagged(path, 'synced')
        failed += not save(doc, cues, fmt, path or target_for(doc, fmt, 'synced', always=True, force=args.force), args, out)
    return 1 if failed else 0

# ------------------------------------------------------------ captions from a script


def cmd_caption(args, out):
    """A script or untimed transcript, cut into captions and timed to the talking in a film."""
    try:
        with open(args.script, 'rb') as fh:
            raw = fh.read()
    except OSError as e:
        out(os.path.basename(args.script) + ' could not be opened (' + (e.strerror or str(e)).lower() + ').')
        return 1
    text = M.detect_encoding(raw)['text']
    pieces = M.split_script(text, args.preset)
    if not pieces:
        out(os.path.basename(args.script) + ' has no words to make captions from.')
        return 1
    start = M.parse_time_input(args.start) if args.start else 0
    end = M.parse_time_input(args.end) if args.end else None
    if start is None or (args.end and end is None):
        out('A --start or --end time was not understood. Try 0:45 or 1:02:30.')
        return 2
    act = None
    if args.to:
        try:
            act, what, kind = reference_for(args.to, out)
        except media.MediaError as e:
            out(str(e))
            return 1
        if kind != 'sound':
            out(os.path.basename(args.to) + ' is subtitles, not a film or recording; captions are timed to talking.')
            return 2
    res = M.time_script(pieces, act, args.preset, {'startMs': start, 'endMs': end})
    if not res['cues']:
        out('No captions came out of ' + os.path.basename(args.script) + ', so nothing was saved.')
        return 1
    lang = args.lang or M.guess_language(res['cues'], '')['code'] or 'en'
    if res.get('tooLittle'):
        out(plural(len(res['cues']), 'caption') + ' cut from ' + os.path.basename(args.script) + ' and laid out at reading pace from where the talking starts in '
            + os.path.basename(args.to) + ', as too little talking was found to time them to. A rough draft: check every line.')
    elif res['fromSound'] and res.get('shared'):
        out(plural(len(res['cues']), 'caption') + ' cut from ' + os.path.basename(args.script) + ' and spread over the talking in '
            + os.path.basename(args.to) + ' by their length, as its pauses were too few to match sentence by sentence. A rough draft: check every line.')
    elif res['fromSound']:
        out(plural(len(res['cues']), 'caption') + ' cut from ' + os.path.basename(args.script) + ' and timed to the talking in '
            + os.path.basename(args.to) + '. A first draft: play it through.')
    else:
        out(plural(len(res['cues']), 'caption') + ' cut from ' + os.path.basename(args.script) + ' and laid out at reading pace'
            + (' (no talking was found in the sound).' if args.to else ' (give --to FILM to time them to the talking).'))
    fmt = args.format or 'srt'
    base = args.to or args.script
    path = args.out or os.path.join(os.path.dirname(base), M.output_name(os.path.basename(base), fmt, {'lang': lang, 'tag': 'captions', 'videoName': os.path.basename(base)}))
    doc = {'name': os.path.basename(path), 'path': path, 'format': 'srt', 'meta': {}, 'lang': {'code': lang}}
    return 0 if save(doc, res['cues'], fmt, path, args, out) else 1


def cmd_unroll(args, out):
    """Rolling automatic captions turned into whole lines."""
    docs, rejected = read_all(args.files, args, out)
    failed = len(rejected)
    for doc in docs:
        if not M.is_rolling(doc['cues']):
            out(doc['label'] + ': these captions do not roll (each one is new words), so there is nothing to unroll.')
            continue
        cues = M.unroll(doc['cues'], args.preset)
        out(doc['label'] + ': ' + plural(len(doc['cues']), 'rolling caption') + ' became ' + plural(len(cues), 'whole line') + '.')
        fmt = disk.output_format(doc, args.format)
        failed += not save(doc, cues, fmt, target_for(doc, fmt, 'unrolled', args.out, always=not args.out, force=args.force), args, out)
    return 1 if failed else 0

# ------------------------------------------------------------ two languages


def cmd_pair(args, out):
    """Two subtitle files for one film, paired line by line into one file."""
    docs, rejected = read_all([args.first, args.second], args, out)
    if len(docs) != 2:
        out('Pairing needs two readable subtitle files' + (' (a zip holding more than one counts as several).' if not rejected else '.'))
        return 1
    a, b = docs
    prep = M.prepare_dual(a['cues'], b['cues'], {'align': not args.no_align})
    paired = M.pair_cues(prep['a'], prep['b'])
    names = [(a.get('lang') or {}).get('name') or a['name'], (b.get('lang') or {}).get('name') or b['name']]
    out(a['label'] + ' with ' + b['label'] + ': ' + str(paired['both']) + ' lines paired'
        + ('; ' + str(paired['onlyA']) + ' only in ' + names[0] if paired['onlyA'] else '')
        + ('; ' + str(paired['onlyB']) + ' only in ' + names[1] if paired['onlyB'] else '') + '.')
    if sum(prep['dropped']):
        out('  Left out as adverts or credits: ' + ', '.join(plural(n, 'line') + ' from ' + nm for n, nm in zip(prep['dropped'], names) if n) + '.')
    if prep['note']:
        out('  ' + prep['note'])
    codes = (disk.lang_code(a) or 'a') + '-' + (disk.lang_code(b) or 'b')
    base = os.path.splitext(M.output_name(a['name'], 'srt', {}))[0]
    layout = 'top' if args.layout == 'top' else 'stack'
    if args.to == 'ass':
        text, ext = M.write_dual_ass(prep['a'], prep['b'], paired, {'layout': layout, 'title': base}), '.ass'
    elif args.to == 'html':
        text, ext = M.study_sheet(prep['a'], prep['b'], paired, {'names': names, 'title': base.replace('.', ' ').replace('_', ' ') + ': ' + ' and '.join(names)}), '.study.html'
    elif args.to == 'csv':
        text, ext = M.pairs_csv(prep['a'], prep['b'], paired, names), '.csv'
    else:
        cues = M.dual_cues(prep['a'], prep['b'], paired, {'layout': layout, 'second': 'yellow' if args.layout == 'stack-yellow' else 'italic'})
        text, ext = M.write_subtitles(cues, 'srt', {}), '.srt'
    path = args.out or os.path.join(os.path.dirname(a['path']), base + '.' + codes + ext)
    try:
        disk.write_text(path, text, 'utf-8', args.force)
    except disk.Exists:
        out('  Not saved: ' + path + ' already exists (use --force to replace it).')
        return 1
    out('  Saved as ' + path + '.')
    return 0

# ------------------------------------------------------------ check and fix


def problem_rows(doc, check):
    by_line = report.needing_a_look(check)
    return [(i, by_line[i]) for i in sorted(by_line)]


def preview(text, room=60):
    """A line's words on one line, cut with an ellipsis if longer than room."""
    flat = M.plain(text).replace('\n', ' / ')
    return flat if len(flat) <= room else flat[:room - 1] + '\u2026'


def cmd_check(args, out):
    docs, rejected = read_all(args.files, args, out)
    preset, results, serious = M.PRESETS[args.preset], [], False
    for doc in docs:
        check = M.check_cues(doc['cues'], args.preset, {'lang': disk.lang_code(doc)})
        results.append((doc, check))
        n = report.lines_needing_a_look(check)
        out(doc['label'] + ' (judged as ' + preset['label'] + ': ' + preset['hint'] + ')')
        out('  ' + (plural(n, 'line') + ' of ' + str(len(doc['cues'])) + (' needs' if n == 1 else ' need') + ' a look.' if n else 'Every line reads well at this pace.'))
        if report.counts_text(check['counts']):
            out('  ' + report.counts_text(check['counts']) + '.')
        for i, probs in problem_rows(doc, check):
            c = doc['cues'][i]
            out('  Line ' + str(i + 1) + ' at ' + M.fmt_time(c['start'], 'default') + ' (' + preview(c['text']) + '): '
                + '; '.join(p['msg'] for p in probs) + '.')
        if report.labels_text(check['counts']):
            out('  Also ' + report.labels_text(check['counts']) + '.')
        serious = serious or report.serious(check)
    if args.csv:
        with open(args.csv, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['file', 'line', 'start', 'end', 'kind', 'problem', 'severity', 'detail', 'text'])
            for doc, check in results:
                for p in check['problems']:
                    c = doc['cues'][p['i']]
                    w.writerow([doc['label'], p['i'] + 1, M.fmt_time(c['start'], 'vtt'), M.fmt_time(c['end'], 'vtt'), p['kind'],
                                M.PROBLEM_KINDS[p['kind']]['label'], M.PROBLEM_KINDS[p['kind']]['sev'], p['msg'], M.plain(c['text'])])
        out('Problems listed in ' + args.csv + '.')
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as fh:
            fh.write(report.check_report(results, rejected, args.preset))
        out('Report saved as ' + args.report + '.')
    if serious or rejected:
        out('Not ready: ' + ('some lines break a rule that matters before uploading' if serious else 'some files could not be read') + '.')
        return 1
    return 0


def cmd_fix(args, out):
    docs, rejected = read_all(args.files, args, out)
    failed = len(rejected)
    options = dict(M.FIX_DEFAULTS, removeHI=args.remove_hi, split=args.split, removeAds=not args.keep_ads)
    for doc in docs:
        code = disk.lang_code(doc)
        fixed = M.fix_cues(doc['cues'], args.preset, options, code)
        tally = {}
        for entry in fixed['log']:
            tally[entry['kind']] = tally.get(entry['kind'], 0) + 1
        out(doc['label'] + ': ' + (', '.join(FIX_DONE[k] + ' ' + str(v) for k, v in tally.items()) + '.' if tally else 'nothing to change.'))
        left = M.check_cues(fixed['cues'], args.preset, {'lang': code})
        if report.lines_needing_a_look(left):
            out('  Still worth a look by eye: ' + report.counts_text(left['counts']) + '.')
        fmt = disk.output_format(doc, args.to)
        failed += not save(doc, fixed['cues'], fmt, target_for(doc, fmt, 'fixed', args.out, always=not args.out, force=args.force), args, out)
    return 1 if failed else 0

# ------------------------------------------------------------ folders and films


def cmd_season(args, out):
    if not os.path.isdir(args.folder):
        out(args.folder + ' is not a folder.')
        return 2
    pairs, unmatched, lonely, rejected = folders.season(args.folder, args.lang, args.to, args.preset, args.force, args.report, say=out, anyway=args.anyway)
    written = sum(1 for p in pairs if p.get('written'))
    out(plural(len(pairs), 'subtitle file') + ' matched to a film, ' + str(written) + ' saved; ' + plural(len(unmatched), 'subtitle file')
        + ' and ' + plural(len(lonely), 'film') + ' not matched.')
    if args.report:
        out('Report saved as ' + args.report + '.')
    return 1 if any(p.get('failed') for p in pairs) else 0


def cmd_watch(args, out):
    if not os.path.isdir(args.folder):
        out(args.folder + ' is not a folder.')
        return 2
    watcher = folders.Watcher(args.folder, args.force)
    out('Watching ' + args.folder + ' for new subtitle files. Press Ctrl+C to stop.')
    rounds = 0
    try:
        while True:
            for line in watcher.poll():
                out(line)
            rounds += 1
            if args.rounds and rounds >= args.rounds:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        out('Stopped watching.')
    return 0


def cmd_mux(args, out):
    try:
        path, tracks = media.mux(args.film, args.subs, args.out, args.force, args.lang)
    except media.MediaError as e:
        out(str(e))
        return 1
    out('Saved as ' + path + ', with ' + plural(len(tracks), 'subtitle track') + ':')
    for label, tag in tracks:
        out('  ' + label + ' (' + tag + ')')
    return 0

# ------------------------------------------------------------ the parser


def build_parser():
    p = argparse.ArgumentParser(
        prog='python3 -m oncue',
        description='On cue: read, check, fix, sync and convert subtitle files, offline. The same model as the browser app, '
                    'plus what a browser cannot do: films of any size (through ffmpeg), whole seasons at once, a watched '
                    'downloads folder, and subtitles put inside a copy of a film.',
        epilog='Run "python3 -m oncue COMMAND --help" for the details of one command. Nothing is ever written over an '
               'existing file unless you add --force.')
    sub = p.add_subparsers(dest='command', metavar='COMMAND', required=True)

    def reading(q):
        q.add_argument('--read-as', metavar='ENCODING', choices=ENCODINGS,
                       help='read the letters in this encoding instead of working it out, for example windows-1250 '
                            '(one of: ' + ', '.join(ENCODINGS) + ')')

    def writing(q):
        q.add_argument('--no-speakers', action='store_true',
                       help='leave speaker names out of the words; by default, names read from a field of their own (WebVTT voice tags, '
                            'the ASS Name field, a spreadsheet column) are written as "Name: words" when saving to a format with no such field')

    q = sub.add_parser('info', help='what was read from each file: format, letters, language, lines and oddities',
                       description='Show what was read from each subtitle file: its format, how its letters were encoded and why '
                                   'that was decided, the language, the number of lines, the time they span and anything odd about the '
                                   'file. Zip files are opened and each subtitle file inside is shown.')
    q.add_argument('files', nargs='+', metavar='FILE', help='subtitle files (zips of them and On cue project files are opened too)')
    reading(q)
    q.set_defaults(run=cmd_info)

    q = sub.add_parser('convert', help='save subtitle files in another format or encoding',
                       description='Save each file in another format (and, if you like, another encoding). The new file is named '
                                   'so players find it next to the film, such as Film.cs.vtt.')
    q.add_argument('files', nargs='+', metavar='FILE', help='subtitle files (zips of them and On cue project files are opened too)')
    q.add_argument('--to', required=True, choices=FORMATS, metavar='FORMAT', help='the format to save in: ' + ', '.join(FORMATS))
    q.add_argument('--encoding', default='utf-8', choices=ENCODINGS, metavar='ENCODING',
                   help='the encoding to save in (default utf-8, which holds every letter; utf-8-bom suits some older televisions)')
    q.add_argument('--crlf', action='store_true', help='end lines the Windows way (\\r\\n)')
    q.add_argument('--out', metavar='DIR', help='the folder to save in (default: next to each file)')
    q.add_argument('--force', action='store_true', help='replace files that are already there')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_convert)

    q = sub.add_parser('shift', help='move every line earlier or later',
                       description='Move every line by the same amount. Amounts are read as the app reads them: 2.5 or 2,5 '
                                   '(seconds), 1:02.5, 1m 2s, 800ms or 00:00:01:12 (frames at 25 a second). Negative amounts move '
                                   'lines earlier: --by -2.5 works as it is, but one with a colon needs an equals sign so it is not taken for an option: --by=-1:02.5.')
    q.add_argument('file', metavar='FILE', help='the subtitle file to move')
    q.add_argument('--by', required=True, metavar='AMOUNT', help='how far to move: positive is later, negative earlier')
    q.add_argument('--format', choices=FORMATS, metavar='FORMAT', help='save in this format (default: the file\u2019s own)')
    q.add_argument('--out', metavar='FILE', help='where to save (default: next to the file, with .shifted in the name)')
    q.add_argument('--force', action='store_true', help='replace the file named by --out if it is already there')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_shift)

    q = sub.add_parser('fps', help='retime a file made for another frame rate',
                       description='Retime a file made for one frame rate to play with a copy at another, such as a file made for '
                                   'a 25 frames-a-second television release playing on a 23.976 film copy (--from 25 --to 23.976).')
    q.add_argument('file', metavar='FILE', help='the subtitle file to retime')
    q.add_argument('--from', dest='source', type=float, required=True, metavar='FPS', help='the frame rate the file was made for')
    q.add_argument('--to', dest='dest', type=float, required=True, metavar='FPS', help='the frame rate of the copy you are watching')
    q.add_argument('--format', choices=FORMATS, metavar='FORMAT', help='save in this format (default: the file\u2019s own)')
    q.add_argument('--out', metavar='FILE', help='where to save (default: next to the file, with .retimed in the name)')
    q.add_argument('--force', action='store_true', help='replace the file named by --out if it is already there')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_fps)

    q = sub.add_parser('caption', help='cut a script into captions and time them to the talking in a film',
                       description='Turn the words of a video (a script, or a transcript without times; one speaker\u2019s turn '
                                   'a line, \u201cName: words\u201d for the speaker) into captions cut to a style, timed to where people '
                                   'talk in the film or recording. Music and other steady sounds are skipped. A first draft to check by ear.')
    q.add_argument('script', metavar='SCRIPT', help='a text file of the words (.txt, any common encoding)')
    q.add_argument('--to', metavar='FILM_OR_SOUND', help='the film or recording to time them to (leave off to lay them out at reading pace)')
    q.add_argument('--preset', choices=PRESETS, default='streaming', help='the caption style (default: streaming, as in the app; social gives short lines for phone video)')
    q.add_argument('--start', metavar='TIME', help='where the talking starts, to skip an intro (e.g. 0:12)')
    q.add_argument('--end', metavar='TIME', help='where the talking ends, to skip an outro')
    q.add_argument('--lang', metavar='CODE', help='language code for the file name (default: worked out from the words)')
    q.add_argument('--format', choices=FORMATS, metavar='FORMAT', help='save in this format (default: srt)')
    q.add_argument('--out', metavar='FILE', help='where to save (default: named after the film, ending .<lang>.captions.srt)')
    q.add_argument('--speakers', action='store_true', help='write each caption\u2019s speaker (from \u201cName: words\u201d) into its words')
    q.add_argument('--force', action='store_true', help='replace a file that is already there')
    q.set_defaults(run=cmd_caption)

    q = sub.add_parser('pair', help='two languages in one file, a study sheet or a spreadsheet',
                       description='Pair the lines of two subtitle files for the same film (say Czech and English) and write '
                                   'them as one dual-language subtitle file, a two-column study sheet to print, or a spreadsheet. '
                                   'The second file is first lined up with the first, drift and different cuts included; lines '
                                   'with no partner are counted, so a missing translation shows.')
    q.add_argument('first', metavar='FIRST', help='the main language, shown at the bottom')
    q.add_argument('second', metavar='SECOND', help='the other language')
    q.add_argument('--to', choices=('srt', 'ass', 'html', 'csv'), default='srt', help='what to write (default: srt)')
    q.add_argument('--layout', choices=('stack-italic', 'stack-yellow', 'top'), default='stack-italic',
                   help='the second language under the first in italics or yellow, or at the top of the picture')
    q.add_argument('--no-align', action='store_true', help='pair the files as they are, without lining up the second first')
    q.add_argument('--out', metavar='FILE', help='where to save (default: next to the first file, named with both language codes)')
    q.add_argument('--force', action='store_true', help='replace a file that is already there')
    reading(q)
    q.set_defaults(run=cmd_pair)

    q = sub.add_parser('unroll', help='turn rolling automatic captions into whole lines',
                       description='Automatic captions downloaded from video sites roll up: each caption repeats the line before '
                                   'and adds a few words. This turns them into ordinary captions that each show once.')
    q.add_argument('files', nargs='+', metavar='FILE', help='caption files (.vtt, .srt, .zip)')
    q.add_argument('--preset', choices=PRESETS, default='streaming', help='line length to keep to (default: streaming)')
    q.add_argument('--format', choices=FORMATS, metavar='FORMAT', help='save in this format (default: the file\u2019s own)')
    q.add_argument('--out', metavar='DIR', help='save into this folder (default: next to each file, with .unrolled in the name)')
    q.add_argument('--force', action='store_true', help='replace a file that is already there')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_unroll)

    q = sub.add_parser('sync', help='line subtitles up with a film\u2019s sound or with another subtitle file',
                       description='Find how far out the subtitles are, and whether they were made for another frame rate, by '
                                   'comparing them with where people talk in a film or sound file (a WAV is read directly; anything '
                                   'else needs ffmpeg), or with another subtitle file that is already in time. Prints what was found, '
                                   'how sure it is, and how well the lines and the voices agree before and after.')
    q.add_argument('subs', metavar='SUBS', help='the subtitle file to line up')
    q.add_argument('--to', required=True, metavar='FILM_SOUND_OR_SUBTITLES', help='the film, sound file or subtitle file to line up with')
    q.add_argument('--parts', choices=('auto', 'on', 'off'), default='auto',
                   help='subtitles made for a different cut need a different shift in each part: auto (the default) splits '
                        'only when that clearly fits better, on always tries, off keeps one shift for the whole file')
    q.add_argument('--format', choices=FORMATS, metavar='FORMAT', help='save in this format (default: the file\u2019s own)')
    q.add_argument('--out', metavar='FILE', help='where to save (default: named after the film next to it, or next to the '
                                                 'subtitles with .synced in the name)')
    q.add_argument('--force', action='store_true', help='replace a file that is already there')
    q.add_argument('--anyway', action='store_true', help='save the closest fit even when there is no clear match')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_sync)

    q = sub.add_parser('check', help='check files against a house style; exits 1 if anything serious is found',
                       description='Check each file against a house style: reading speed, line length, number of lines, time on '
                                   'screen, gaps, overlaps, adverts, scanning slips and more. Exits with 1 if any line breaks a rule '
                                   'that matters before uploading (or a file could not be read), so it can stop an upload script; '
                                   'otherwise 0.')
    q.add_argument('files', nargs='+', metavar='FILE', help='subtitle files (zips of them and On cue project files are opened too)')
    q.add_argument('--preset', default='streaming', choices=PRESETS,
                   help='the house style: ' + '; '.join(k + ' (' + M.PRESETS[k]['label'] + ')' for k in PRESETS) + '. Default streaming.')
    q.add_argument('--csv', metavar='FILE', help='also list every problem in a spreadsheet file (UTF-8 with a marker, so Excel reads the letters)')
    q.add_argument('--report', metavar='FILE.html', help='also save a report to open in a browser')
    reading(q)
    q.set_defaults(run=cmd_check)

    q = sub.add_parser('fix', help='mend what the check finds and save the result',
                       description='Mend what the check finds: take out adverts and credits, fix scanning slips (English only), '
                                   're-break long lines, end overlaps, close flicker gaps, join repeated lines and give fast lines more '
                                   'time where there is room. Each mended file is saved next to the original with .fixed in its name.')
    q.add_argument('files', nargs='+', metavar='FILE', help='subtitle files (zips of them and On cue project files are opened too)')
    q.add_argument('--preset', default='streaming', choices=PRESETS, help='the house style to mend to (default streaming)')
    q.add_argument('--remove-hi', action='store_true', help='also take out sound labels and speaker names meant for deaf viewers')
    q.add_argument('--split', action='store_true', help='split lines that still do not fit into two, sharing the time')
    q.add_argument('--keep-ads', action='store_true', help='leave adverts and credits in')
    q.add_argument('--to', choices=FORMATS, metavar='FORMAT', help='save in this format (default: the file\u2019s own)')
    q.add_argument('--out', metavar='DIR', help='the folder to save in, under the original names (default: next to each file)')
    q.add_argument('--force', action='store_true', help='replace files that are already there')
    reading(q)
    writing(q)
    q.set_defaults(run=cmd_fix)

    q = sub.add_parser('season', help='sync every subtitle file in a folder to its own film',
                       description='Find every subtitle file and every film or sound file under a folder, match them by episode '
                                   'number (S01E02 or 1x02) or by name, line each subtitle file up with its own film\u2019s sound, and '
                                   'save it next to the film as "<film name>.<language>.<ext>", which players pick up on their own. '
                                   'Existing files are never replaced without --force. Films other than WAV need ffmpeg.')
    q.add_argument('folder', metavar='FOLDER', help='the folder holding the films and subtitles (subfolders are searched too)')
    q.add_argument('--lang', default='auto', metavar='CODE', help='the language code for the new names, such as en or cs (default auto: as recognised)')
    q.add_argument('--to', default='srt', choices=FORMATS, metavar='FORMAT', help='the format to save in (default srt)')
    q.add_argument('--preset', default='streaming', choices=PRESETS, help='the house style to check against (default streaming)')
    q.add_argument('--report', metavar='FILE.html', help='also save a report of every pair, unmatched file and problem')
    q.add_argument('--force', action='store_true', help='replace files that are already there')
    q.add_argument('--anyway', action='store_true', help='save the closest fit even where there is no clear match')
    q.set_defaults(run=cmd_season)

    q = sub.add_parser('watch', help='watch a downloads folder and tidy up new subtitle files as they arrive',
                       description='Keep an eye on a folder (such as Downloads). When a new subtitle file or subtitle zip arrives '
                                   'and has finished downloading, save it as UTF-8 next to the original if its letters were in an '
                                   'old code page or garbled, and if a film with a matching name is in the same folder, line it up '
                                   'with that film. Prints one line per file. Stop with Ctrl+C.')
    q.add_argument('folder', metavar='FOLDER', help='the folder to watch, such as your Downloads folder')
    q.add_argument('--interval', type=float, default=5, metavar='SECONDS', help='how often to look, in seconds (default 5)')
    q.add_argument('--force', action='store_true', help='replace files that are already there (never the downloaded file itself)')
    q.add_argument('--rounds', type=int, default=0, help=argparse.SUPPRESS)
    q.set_defaults(run=cmd_watch)

    q = sub.add_parser('mux', help='put subtitle files inside a copy of a film (needs ffmpeg)',
                       description='Put one or more subtitle files into a copy of a film as tracks viewers can switch on and off, '
                                   'each tagged with its language (ISO 639-2). MKV keeps SRT and ASS as they are; for MP4 they '
                                   'become mov_text. Letters in old code pages are turned into UTF-8 on the way. The film itself is '
                                   'never changed.')
    q.add_argument('film', metavar='FILM', help='the film to copy (it is never changed)')
    q.add_argument('subs', nargs='+', metavar='SUBS', help='the subtitle files to put in, in the order the tracks should appear')
    q.add_argument('--out', metavar='FILE', help='the new film (default: next to the film with .subtitled in the name; .mkv, .mp4, .m4v, .mov or .webm)')
    q.add_argument('--lang', nargs='+', metavar='CODE', help='language codes for the tracks in order, such as en cs (default: as recognised)')
    q.add_argument('--force', action='store_true', help='replace the new film if it is already there')
    q.set_defaults(run=cmd_mux)
    return p


def main(argv=None):
    """Run one command; returns the exit status."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    args = build_parser().parse_args(argv)
    # "~/Films" in quotes reaches us as it is; read it as the shell would
    for key, value in vars(args).items():
        if isinstance(value, str) and value.startswith('~'):
            setattr(args, key, os.path.expanduser(value))
        elif isinstance(value, list):
            setattr(args, key, [os.path.expanduser(v) if isinstance(v, str) and v.startswith('~') else v for v in value])

    def out(line=''):
        print(line, flush=True)

    try:
        return args.run(args, out)
    except media.MediaError as e:
        out(str(e))
        return 1
    except KeyboardInterrupt:
        out('Stopped.')
        return 130
    except BrokenPipeError:
        # the reader of our output (such as head) has gone; stop quietly
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
