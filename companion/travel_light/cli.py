"""The Travel light command line: inspect, pack, strip, check, watch and sheet.

Run it from the companion folder:

    cd companion
    python -m travel_light inspect ../samples

or from anywhere, by naming the folder that holds the package:

    PYTHONPATH=companion python -m travel_light pack samples --out packed --zip packed.zip
"""

import argparse
import datetime
import json
import math
import shlex
import sys
import time
from pathlib import Path

from . import model as M

# Files picked up when a folder is named. A file named on the command line is always read,
# whatever its name: the app judges files by their first bytes, not by their names.
PICTURE_EXTS = {'jpg', 'jpeg', 'jpe', 'jfif', 'png', 'webp', 'gif', 'heic', 'heif', 'hif', 'avif', 'bmp', 'dib', 'tif', 'tiff',
                'jxl', 'ico'} | set(M.RAW_EXTS)
GROUP_IDS = [g['id'] for g in M.GROUPS]
KEEPABLE = [g['id'] for g in M.GROUPS if g['canKeep']]
SHORT = {g['id']: g['short'] for g in M.GROUPS}
LEVEL_WORDS = {'stop': 'Cannot be packed', 'warn': 'Warning', 'decode': 'Needs converting', 'info': 'Note'}


def problem_text(p):
    """The app's words, except where the companion can do better than a browser."""
    if p['code'] == 'heic':
        try:
            from . import images
            if images.HEIF:
                return 'An iPhone HEIC photo. Browsers other than Safari cannot open it, but pack converts it here (pillow-heif is installed).'
        except ImportError:
            pass
        return 'An iPhone HEIC photo. To convert it here, install pillow-heif (pip install pillow-heif), or open the browser app in Safari.'
    return p['text']
STATE_FILE = '.travel-light-watch.json'


class Source:
    """A file to read, and the name it goes by (its path inside the folder that was named)."""

    def __init__(self, path, rel):
        self.path, self.rel = path, rel
        self.name = rel.as_posix()


def gather(paths, parser, skip=None):
    out, seen = [], set()

    def add(path, rel):
        key = path.resolve()
        if key not in seen:
            seen.add(key)
            out.append(Source(path, rel))
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for f in sorted(p.rglob('*')):
                rel = f.relative_to(p)
                if (f.is_file() and f.suffix[1:].lower() in PICTURE_EXTS and not any(part.startswith('.') for part in rel.parts)
                        and not (skip and skip.resolve() in f.resolve().parents)):
                    add(f, rel)
        elif p.is_file():
            add(p, Path(p.name))
        else:
            parser.error('%s: no such file or folder' % raw)
    return out


def analyse(data, name):
    """The model's reading of a file. The model is built not to throw, but a folder of
    thousands of files should never stop at one, so anything unexpected is reported."""
    try:
        return M.analyse_file(data, name)
    except Exception as e:  # noqa: BLE001 - one bad file must not stop a whole folder
        rec, kind = M.blank_record(name, len(data)), M.sniff(data, name)
        rec.update({k: kind[k] for k in ('kind', 'label', 'mime', 'ext', 'decode', 'canStrip')}, hiddenBytes=0)
        rec['problems'].append({'level': 'stop', 'code': 'damaged', 'text': 'The file could not be read: %s.' % e,
                                'short': 'its hidden details are damaged'})
        return rec


def read_sources(sources):
    """Yields (source, bytes, record) for each file that can be read."""
    for s in sources:
        try:
            data = s.path.read_bytes()
        except OSError as e:
            print('%s: could not be read (%s)' % (s.name, e.strerror or e), file=sys.stderr)
            continue
        yield s, data, analyse(data, s.name)


def parse_groups(text, allowed, parser, option):
    items = [t.strip() for t in (text or '').split(',') if t.strip()]
    bad = [t for t in items if t not in allowed]
    if bad:
        parser.error('%s: unknown group %s (choose from %s)' % (option, ', '.join(bad), ', '.join(allowed)))
    return items


def plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def distance(m):
    return '%d m' % m if m < 1000 else M.js_to_fixed(m / 1000, 1) + ' km'


def jsonable(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (bytes, bytearray)):
        return None
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    return v


def removed_groups(rec, policy):
    """The short names of the groups removed from a packed copy (the app's removedList)."""
    by = M.hidden_by_group(rec)
    return [g['short'] for g in M.GROUPS if by.get(g['id']) and not (g['canKeep'] and policy.get(g['id']))]


def taken_date(rec, path):
    """The date used for {date} and for sorting: when it was taken, or else the file's own time."""
    ex = rec['exif']
    date = (ex and (ex['dateTaken'] or ex['dateTime'])) or ''
    if not date:
        try:
            date = datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y:%m:%d %H:%M:%S')
        except OSError:
            pass
    return date


def now_stamp():
    t = datetime.datetime.now()
    return {'y': t.year, 'mo': t.month, 'd': t.day, 'h': t.hour, 'mi': t.minute, 's': t.second}


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def need_pillow():
    try:
        from . import images
    except ImportError:
        print('This command needs Pillow to read and save pictures: pip install Pillow', file=sys.stderr)
        raise SystemExit(2) from None
    return images


# ---------------------------------------------------------------------------
# inspect
# ---------------------------------------------------------------------------

def describe(rec):
    """A record as plain text, grouped as the app's "Inside one photo" panel shows it."""
    lines = [rec['name']]
    facts = [rec['label'] or 'file', M.human_bytes(rec['size'])]
    if M.js_truthy(rec['width']) and M.js_truthy(rec['height']):
        px = '%s x %s pixels' % (M.js_str(rec['width']), M.js_str(rec['height']))
        if rec['orientation'] != 1:
            px += ' (stored %s x %s, turned by a note)' % (M.js_str(rec['storedWidth']), M.js_str(rec['storedHeight']))
        facts.append(px)
    if rec['animated']:
        facts.append('animated, %s frames' % M.js_str(rec['frames']))
    lines.append('  ' + ', '.join(facts))
    for p in rec['problems']:
        lines.append('  %s: %s' % (LEVEL_WORDS.get(p['level'], p['level']), problem_text(p)))
    for n in rec['notes']:
        lines.append('  Note: ' + n)
    by = M.hidden_by_group(rec)
    for g in M.GROUPS:
        if by.get(g['id']):
            lines.append('  ' + g['label'])
            lines.extend('    %s: %s' % (h['label'], h['value']) for h in by[g['id']])
    if not rec['hidden']:
        lines.append('  Nothing hidden.')
    return '\n'.join(lines)


def describe_batch(s):
    lines = ['Across %s (%s, %s of it hidden details)' % (plural(s['files'], 'file'), M.human_bytes(s['bytes']), M.human_bytes(s['hiddenBytes']))]
    if s['places']:
        lines.append('  %s %s a location, in %s:' % (plural(s['withLocation'], 'file'), 'carries' if s['withLocation'] == 1 else 'carry',
                                                   plural(len(s['places']), 'place')))
        for i, p in enumerate(s['places']):
            where = ' within %s' % distance(p['spread']) if p['count'] > 1 else ''
            away = '' if i == 0 else ', %s from the first' % distance(p['fromFirst'])
            lines.append('    %s, %s: %s%s%s (%s)' % (M.js_to_fixed(p['lat'], 5), M.js_to_fixed(p['lon'], 5), plural(p['count'], 'file'),
                                                   where, away, ', '.join(p['files'])))
    else:
        lines.append('  No file carries a location.')
    for sr in s['serials']:
        lines.append('  Camera serial %s is in %s: %s' % (sr['serial'], plural(len(sr['files']), 'file'), ', '.join(sr['files'])))
    if s['names']:
        lines.append('  Names found: ' + ', '.join(s['names']))
    counts = ['%s %d' % (SHORT[k], v) for k, v in s['counts'].items() if v]
    if counts:
        lines.append('  Files with each kind of hidden detail: ' + ', '.join(counts))
    for key, one, many in (('thumbMismatch', 'has a hidden preview that may show what was cropped out', 'have hidden previews that may show what was cropped out'),
                           ('rotated', 'is stored turned, with a note to turn it back', 'are stored turned, with a note to turn them back'),
                           ('animated', 'is animated', 'are animated'), ('needsBrowser', 'needs converting', 'need converting'),
                           ('unreadable', 'cannot be packed', 'cannot be packed')):
        if s[key]:
            lines.append('  %s %s' % (plural(s[key], 'file'), one if s[key] == 1 else many))
    return '\n'.join(lines)


def find_look_alikes(read):
    """Near-identical shots among (source, bytes, record) triples, when Pillow is there."""
    try:
        from . import images
    except ImportError:
        return []
    pictures = []
    for s, data, rec in read:
        img = None
        if rec['decode'] != 'no' and not any(p['level'] == 'stop' for p in rec['problems']):
            try:
                img, _ = images.open_picture(data, rec)
            except images.Unreadable:
                img = None
        pictures.append((rec['name'], img, rec['size']))
    return images.look_alikes(pictures)


def describe_look_alikes(groups):
    lines = []
    for g in groups:
        others = [n for n in g['names'] if n != g['best']]
        lines.append('  Near-identical shots: %s; the sharpest is %s (edge sharpness %s against %s)' % (
            ', '.join(g['names']), g['best'], g['sharpness'][g['best']], ', '.join(str(g['sharpness'][n]) for n in others)))
    return '\n'.join(lines)


def cmd_inspect(args, parser):
    read = list(read_sources(gather(args.paths, parser)))
    if not read:
        print('No files found in ' + ', '.join(args.paths) + '.')
        return 0
    records = [rec for _, _, rec in read]
    batch = M.batch_summary(records)
    batch['lookAlikes'] = find_look_alikes(read)
    if args.json:
        drop = {'jpeg', 'png', 'webp', 'gif', 'heif', 'exifRaw', 'xmpText'}
        out = {'files': [{k: v for k, v in r.items() if k not in drop} for r in records], 'batch': batch}
        print(json.dumps(jsonable(out), indent=2, ensure_ascii=False))
    else:
        for rec in records:
            print(describe(rec) + '\n')
        print(describe_batch(batch))
        if batch['lookAlikes']:
            print(describe_look_alikes(batch['lookAlikes']))
    if args.csv:
        rows = [['File', 'Group', 'Detail', 'Value', 'Why']]
        labels = {g['id']: g['label'] for g in M.GROUPS}
        for r in records:
            rows += [[r['name'], labels.get(h['group'], h['group']), h['label'], h['value'], h['why']] for h in r['hidden']]
        write_text(Path(args.csv), M.to_csv(rows))
        if not args.json:
            print('\nWrote %s (%s)' % (args.csv, plural(len(rows) - 1, 'hidden detail')))
    return 0


# ---------------------------------------------------------------------------
# pack, strip and watch
# ---------------------------------------------------------------------------

def preset_from_args(args, parser):
    """The preset, keep-choices and naming, from a settings file (if given) and the options,
    worked out the way the app's Adjust panel works them out."""
    preset_id, custom, policy = 'email', {}, dict(M.DEFAULT_POLICY)
    naming = {'pattern': '{name}', 'order': 'taken', 'lower': False, 'spaces': 'keep'}
    if getattr(args, 'settings', None):
        try:
            loaded = M.settings_from_json(Path(args.settings).read_text(encoding='utf-8'))
        except OSError as e:
            parser.error('--settings: %s' % e)
        if not loaded['ok']:
            parser.error('--settings: ' + loaded['error'])
        s = loaded['settings']
        preset_id, custom, policy, naming = s['preset'], s['custom'], s['policy'], s['naming']
    if args.preset:
        preset_id, custom = args.preset, {}
    base = M.resolve_preset(preset_id, {})
    if getattr(args, 'long_edge', None) is not None and args.long_edge != (base.get('longEdge') or base.get('width') or 0):
        custom['longEdge'] = args.long_edge
        if base.get('width'):
            custom.update(width=0, height=0)
    if getattr(args, 'quality', None) is not None and abs(args.quality / 100 - (base.get('quality') or 0.85)) > 0.004:
        custom['quality'] = args.quality / 100
    if getattr(args, 'limit_mb', None) is not None and args.limit_mb != (base.get('limitMB') or 0):
        custom['limitMB'] = args.limit_mb
    if getattr(args, 'format', None) and args.format != base['format']:
        custom['format'] = args.format
    if getattr(args, 'aspect', None):
        shape = next(a for a in M.ASPECTS if a['id'] == args.aspect)
        if shape['id'] != M.aspect_id(base.get('aspect')):
            custom['aspect'] = list(shape['ratio']) if shape['ratio'] else None
    if args.keep is not None:
        policy = {k: k in parse_groups(args.keep, KEEPABLE, parser, '--keep') for k in M.DEFAULT_POLICY}
    if getattr(args, 'pattern', None) is not None:
        naming['pattern'] = args.pattern or '{name}'
    for key, value in (('order', getattr(args, 'order', None)), ('lower', getattr(args, 'lower', None) or None),
                       ('spaces', 'hyphen' if getattr(args, 'hyphens', False) else None)):
        if value is not None:
            naming[key] = value
    return M.resolve_preset(preset_id, custom), policy, naming


def out_ext(it, keep_name):
    """The ending for a packed copy: the app's, or for cleaned copies the original one (case
    and all) unless it does not match what the file really is."""
    own = it['source'].path.suffix[1:]
    if keep_name and own.lower() in M.EXPECTED_EXTS.get(it['rec']['kind'], ()):
        return own
    return M.OUT_EXT.get(it['out']['format']) or it['rec']['ext']


def plan_outputs(items, naming, keep_folders, start=1, keep_name=False):
    """Names for packed copies, planned per folder when folders are kept."""
    groups = {}
    for it in items:
        groups.setdefault(it['source'].rel.parent if keep_folders else Path(), []).append(it)
    for folder, group in groups.items():
        plan = M.plan_names([{'name': it['source'].name, 'date': it['date'], 'width': it['out']['width'], 'height': it['out']['height'],
                              'camera': M.camera_name(it['rec']['exif']) if it['rec']['exif'] else '',
                              'ext': out_ext(it, keep_name)}
                             for it in group], naming['pattern'], {'order': naming['order'], 'lower': naming['lower'], 'spaces': naming['spaces'], 'start': start})
        for it, n in zip(group, plan['names']):
            it['outName'] = (folder / n['file']).as_posix()
        if plan['unknownTokens']:
            print('Note: the pattern has %s this tool does not know (%s); %s left as typed.' % (
                plural(len(plan['unknownTokens']), 'token'), ', '.join(plan['unknownTokens']), 'it is' if len(plan['unknownTokens']) == 1 else 'they are'))


def result_row(it, policy):
    """One file as the app's record lists it (its results())."""
    rec, out = it['rec'], it.get('out')
    row = {'name': rec['name'], 'outName': it.get('outName', '') if out else '', 'label': rec['label'], 'size': rec['size'],
           'width': rec['width'], 'height': rec['height'], 'location': rec['location']}
    if out:
        row.update(outSize=out['size'], outWidth=out['width'], outHeight=out['height'], outQuality=out['quality'],
                   outFormat='same pixels' if out['lossless'] else out['format'].upper(), removed=removed_groups(rec, policy),
                   notes=out['notes'] + ([it['skipped']] if it.get('skipped') else []))
    else:
        row.update(outSize='', outWidth=0, outHeight=0, outQuality=None, outFormat='not packed', removed=[], notes=[it['reason']])
    return row


def file_line(it, policy):
    rec, out = it['rec'], it.get('out')
    if not out:
        return '  %s: not packed, %s' % (rec['name'], it['short'].rstrip('.'))
    how = 'same pixels' if out['lossless'] else '%s %d x %d%s' % (out['format'].upper(), out['width'], out['height'],
                                                                   '' if out['quality'] is None else ', quality %d' % M.js_round(out['quality'] * 100))
    gone = removed_groups(rec, policy)
    line = '  %s -> %s: %s -> %s, %s; %s' % (rec['name'], it['outName'], M.human_bytes(rec['size']), M.human_bytes(out['size']), how,
                                            'removed ' + ', '.join(gone) if gone else 'nothing hidden')
    if not out['verify']['ok']:
        line += '\n    Still inside the copy: ' + ', '.join(h['label'] for h in out['verify']['left'])
    if it.get('skipped'):
        line += ' (already in the output folder, left as it was)'
    return line


def strip_picture(data, rec, policy):
    """The app's "Same pixels, nothing hidden" preset: no decoding, so no Pillow needed."""
    stop = next((p for p in rec['problems'] if p['level'] == 'stop'), None)
    if stop:
        return {'status': 'skip', 'reason': stop['text'], 'short': stop.get('short', stop['text'])}
    res = M.strip_bytes(data, rec, policy)
    if not res['bytes']:
        return {'status': 'cannot', 'reason': res['notes'][0], 'short': 'it needs converting rather than cleaning; use pack'}
    return {'status': 'done', 'bytes': res['bytes'], 'size': len(res['bytes']), 'format': rec['kind'], 'width': rec['width'],
            'height': rec['height'], 'quality': None, 'lossless': True, 'notes': res['notes'],
            'verify': M.verify_output(res['bytes'], rec['name'], policy)}


def pack_items(sources, preset, policy, images, lossless_only=False, focus=None):
    """Packs each readable file; returns the items in order with 'out' or a reason."""
    items = []
    for s, data, rec in read_sources(sources):
        it = {'source': s, 'rec': rec, 'date': taken_date(rec, s.path)}
        out = strip_picture(data, rec, policy) if lossless_only else images.pack_picture(data, rec, preset, policy, focus)
        if out['status'] == 'done':
            it['out'] = out
        else:
            it.update(reason=out['reason'], short=out.get('short') or out['reason'])
        items.append(it)
    return items


def fit_total(items, total_mb, preset, policy, images, focus):
    """Shrinks the photos that can still shrink until the whole pack fits `total_mb`, as the
    app's fitWhole does: each gets a share in proportion to its size, a few rounds at most."""
    total = total_mb * 1e6
    for _ in range(3):
        packed = [it for it in items if it.get('out')]
        share = M.share_budget([{'size': it['out']['size'], 'fixed': M.js_truthy(it['out'].get('lossless'))} for it in packed], total)
        if share['fits']:
            return ''
        if not share['factor']:
            return 'The photos that cannot shrink (animations and same-pixel copies) already take more than %s MB.' % M.js_str(total_mb)
        for it, target in zip(packed, share['targets']):
            if target is None:
                continue
            it['budget'] = min(it.get('budget') or target, target)
            p = dict(preset, maxBytes=min(preset['maxBytes'], it['budget']) if preset['maxBytes'] else it['budget'])
            out = images.pack_picture(it['source'].path.read_bytes(), it['rec'], p, policy, focus)
            if out['status'] == 'done':
                out['notes'] = out['notes'] + ['Squeezed a little more so the whole pack fits in %s MB.' % M.js_str(total_mb)]
                it['out'] = out
    after = sum(it['out']['size'] + M.ZIP_ENTRY_BYTES for it in items if it.get('out'))
    return '' if after <= total else 'Even made smaller, the photos come to %s.' % M.human_bytes(after)


def write_outputs(items, out_dir, zip_path, skip_existing, policy, split_mb=None):
    """Writes the packed copies, then reads each one back to check nothing removed is left."""
    packed = [it for it in items if it.get('out')]
    if out_dir:
        for it in packed:
            target = out_dir / it['outName']
            if skip_existing and target.exists():
                it['skipped'] = 'Already in the output folder; left as it was.'
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(it['out']['bytes'])
            it['out']['verify'] = M.verify_output(target.read_bytes(), it['rec']['name'], policy)
    if zip_path:
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        entries = [{'name': it['outName'], 'bytes': it['out']['bytes']} for it in packed]
        if not split_mb:
            zip_path.write_bytes(M.make_zip(entries, now_stamp()))
            return [zip_path]
        parts = M.split_parts([len(e['bytes']) for e in entries], split_mb * 1e6)
        paths = []
        for n, part in enumerate(parts, 1):
            name = zip_path.with_name('%s-part-%d-of-%d%s' % (zip_path.stem, n, len(parts), zip_path.suffix or '.zip')) if len(parts) > 1 else zip_path
            name.write_bytes(M.make_zip([entries[i] for i in part['indexes']], now_stamp()))
            paths.append(name)
            print('%s: %s, %s%s' % (name.name, plural(len(part['indexes']), 'file'), M.human_bytes(part['bytes']), ' (one file alone is over the limit)' if part['over'] else ''))
        return paths
    return []


def report(items, policy, record_path, places):
    """Prints one line per file and the total; returns the exit status."""
    for it in items:
        print(file_line(it, policy))
    packed = [it for it in items if it.get('out')]
    leaky = [it for it in packed if not it['out']['verify']['ok']]
    before = sum(it['rec']['size'] for it in packed)
    after = sum(it['out']['size'] for it in packed)
    total = '%s, %s -> %s; ' % (plural(len(packed), 'file'), M.human_bytes(before), M.human_bytes(after))
    if leaky:
        total += 'but %s still %s details you asked to remove' % (plural(len(leaky), 'file'), 'carries' if len(leaky) == 1 else 'carry')
    else:
        total += 'nothing you removed is left'
    print('\n' + total)
    left_out = [it for it in items if not it.get('out')]
    if left_out:
        print('Not packed: ' + '; '.join('%s (%s)' % (it['rec']['name'], it['short'].rstrip('.')) for it in left_out))
    print('Written to ' + ' and '.join(str(p) for p in places) + '; record in ' + str(record_path))
    return 1 if leaky else 0


def cmd_pack(args, parser, lossless_only=False):
    if not args.out and not getattr(args, 'zip', None):
        parser.error('say where the packed files go: --out FOLDER, --zip FILE or both')
    images = None if lossless_only else need_pillow()
    if lossless_only:
        preset, policy = M.resolve_preset('original'), dict(M.DEFAULT_POLICY)
        naming = {'pattern': '{name}', 'order': 'added', 'lower': False, 'spaces': 'keep'}
        if args.keep is not None:
            policy = {k: k in parse_groups(args.keep, KEEPABLE, parser, '--keep') for k in M.DEFAULT_POLICY}
    else:
        preset, policy, naming = preset_from_args(args, parser)
    out_dir = Path(args.out) if args.out else None
    zip_path = Path(args.zip) if getattr(args, 'zip', None) else None
    sources = gather(args.paths, parser, skip=out_dir)
    if not sources:
        parser.error('no pictures found in ' + ', '.join(args.paths))
    if getattr(args, 'split_mb', None) and not zip_path:
        parser.error('--split-mb shares the photos out into several zips, so it needs --zip FILE')
    items = pack_items(sources, preset, policy, images, lossless_only, getattr(args, 'focus', None))
    if getattr(args, 'skip_lookalikes', False):
        groups = find_look_alikes([(it['source'], it['source'].path.read_bytes(), it['rec']) for it in items])
        for g in groups:
            for it in items:
                if it['rec']['name'] in g['names'] and it['rec']['name'] != g['best'] and it.get('out'):
                    del it['out']
                    it['reason'] = it['short'] = 'left out: a less sharp look-alike of %s' % g['best']
    if getattr(args, 'total_mb', None) and not lossless_only:
        problem = fit_total(items, args.total_mb, preset, policy, images, getattr(args, 'focus', None))
        if problem:
            print('Could not fit %s MB: %s' % (M.js_str(args.total_mb), problem))
    plan_outputs([it for it in items if it.get('out')], naming, args.keep_folders, keep_name=lossless_only)
    zips = write_outputs(items, out_dir, zip_path, getattr(args, 'skip_existing', False), policy, getattr(args, 'split_mb', None))
    if zips and len(zips) > 1:
        zip_path = zips[0].parent / (zip_path.stem + '-part-*' + zip_path.suffix)
    record_path = (out_dir or zip_path.parent) / ('travel-light-record-%04d-%02d-%02d.csv' % tuple(now_stamp()[k] for k in ('y', 'mo', 'd')))
    write_text(record_path, M.to_csv(M.report_rows([result_row(it, policy) for it in items])))
    return report(items, policy, record_path, [p for p in (out_dir, zip_path) if p])


def cmd_strip(args, parser):
    return cmd_pack(args, parser, lossless_only=True)


def cmd_watch(args, parser):
    """Packs each new or changed picture in a folder once it has stopped changing."""
    images = need_pillow()
    preset, policy, naming = preset_from_args(args, parser)
    folder, out_dir = Path(args.folder), Path(args.out)
    if not folder.is_dir():
        parser.error('%s: no such folder' % args.folder)
    state_path = out_dir / STATE_FILE
    try:
        state = json.loads(state_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        state = {}
    last_seen = {}
    print('Watching %s; packed copies go to %s.%s' % (folder, out_dir, '' if args.once else ' Press Ctrl+C to stop.'))
    try:
        while True:
            now = time.time()
            ready = []
            for s in gather([str(folder)], parser, skip=out_dir):
                try:
                    st = s.path.stat()
                except OSError:
                    continue
                sig = [st.st_size, st.st_mtime]
                settled = now - st.st_mtime >= args.settle and (args.once or last_seen.get(s.name) == sig)
                last_seen[s.name] = sig
                if settled and (state.get(s.name) or {}).get('sig') != sig:
                    ready.append((s, sig))
            packed = 0
            if ready:
                items = pack_items([s for s, _ in ready], preset, policy, images, focus=getattr(args, 'focus', None))
                again = {s.name for s, _ in ready}
                taken = {v['out'] for k, v in state.items() if v.get('out') and k not in again}
                done = [it for it in items if it.get('out')]
                packed = len(done)
                plan_outputs(done, naming, args.keep_folders, start=len(taken) + 1)  # {n} carries on from earlier passes
                for it in done:
                    old = (state.get(it['source'].name) or {}).get('out')
                    if old and old.rpartition('.')[2] == it['outName'].rpartition('.')[2]:
                        it['outName'] = old  # a changed picture replaces its earlier copy
                    else:
                        it['outName'] = free_name(it['outName'], taken)
                        if old:
                            (out_dir / old).unlink(missing_ok=True)
                    taken.add(it['outName'])
                write_outputs(items, out_dir, None, False, policy)
                sigs = {s.name: sig for s, sig in ready}
                for it in items:
                    state[it['source'].name] = {'sig': sigs[it['source'].name], 'out': it.get('outName'), 'row': result_row(it, policy)}
                for it in items:
                    print(file_line(it, policy))
                write_text(state_path, json.dumps(jsonable(state), indent=1, ensure_ascii=False))
                write_text(out_dir / 'travel-light-record.csv', M.to_csv(M.report_rows([v['row'] for v in state.values()])))
            if args.once:
                waiting = sum(1 for name, sig in last_seen.items() if (state.get(name) or {}).get('sig') != sig)
                print('%s packed this time%s.' % (plural(packed, 'picture'), '; %s still being written' % plural(waiting, 'file') if waiting else ''))
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print('\nStopped watching.')
        return 0


def free_name(name, taken):
    """name, or name-2, name-3 and so on if another source already packed to that name."""
    if name not in taken:
        return name
    stem, _, ext = name.rpartition('.')
    c = 2
    while '%s-%d.%s' % (stem, c, ext) in taken:
        c += 1
    return '%s-%d.%s' % (stem, c, ext)


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------

def cmd_check(args, parser):
    allowed = set(parse_groups(args.allow, GROUP_IDS, parser, '--allow')) if args.allow is not None else {'device', 'when'}
    sources = gather(args.paths, parser)
    failing, unreadable, checked = [], [], 0
    for s, _, rec in read_sources(sources):
        if rec['kind'] in M.NOT_IMAGE:
            unreadable.append(rec['name'])
            continue
        checked += 1
        bad = [h for h in rec['hidden'] if h['group'] not in allowed]
        if bad:
            failing.append((s, rec, bad))
    if unreadable:
        print('Not pictures, so not checked: ' + ', '.join(unreadable))
    if not checked:
        # A wrong path in a hook must not pass quietly.
        print('No pictures found to check in ' + ', '.join(args.paths) + '.', file=sys.stderr)
        return 2
    if not failing:
        print('%s checked: nothing hidden beyond what is allowed (%s).' % (plural(checked, 'picture'), ', '.join(sorted(allowed)) or 'nothing'))
        return 0
    print('%d of %s carry hidden details that are not allowed:' % (len(failing), plural(checked, 'picture')))
    for s, rec, bad in failing:
        by = {}
        for h in bad:
            by.setdefault(h['group'], []).append(h['label'])
        print('  %s: %s' % (rec['name'], '; '.join('%s (%s)' % (SHORT[g], ', '.join(labels)) for g, labels in by.items())))
    cleanable = [s for s, rec, _ in failing if rec['canStrip']]
    convert = [s for s, rec, _ in failing if not rec['canStrip'] and rec['kind'] != 'raw']
    raw = [rec['name'] for s, rec, _ in failing if rec['kind'] == 'raw']
    keep = sorted(allowed & set(KEEPABLE))
    if cleanable:
        cmd = ['python', '-m', 'travel_light', 'strip'] + [str(s.path) for s in cleanable] + ['--out', 'cleaned']
        if keep:
            cmd += ['--keep', ','.join(keep)]
        print('\nTo remove them without touching the pixels, run this, then replace the originals with the copies in cleaned/:')
        print('  ' + ' '.join(shlex.quote(c) for c in cmd))
    if convert:
        cmd = ['python', '-m', 'travel_light', 'pack'] + [str(s.path) for s in convert] + ['--out', 'converted', '--preset', 'web']
        print('\nThese need converting, which cleans them too:')
        print('  ' + ' '.join(shlex.quote(c) for c in cmd))
    if raw:
        print('\nCamera RAW files cannot be cleaned or converted here; export JPEGs from your camera software: ' + ', '.join(raw))
    return 1


# ---------------------------------------------------------------------------
# sheet
# ---------------------------------------------------------------------------

def cmd_sheet(args, parser):
    images = need_pillow()
    from . import sheet
    read = list(read_sources(gather(args.paths, parser)))
    entries = [(rec, images.preview_jpeg(data, rec)) for _, data, rec in read]
    batch = M.batch_summary([rec for rec, _ in entries])
    batch['lookAlikes'] = find_look_alikes(read)
    html = sheet.render(entries, batch, args.title)
    write_text(Path(args.out), html)
    print('Wrote %s: %s, %s' % (args.out, plural(len(entries), 'file'), M.human_bytes(len(html.encode('utf-8')))))
    return 0


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------

def _quality(text):
    v = int(text)
    if not 1 <= v <= 100:
        raise argparse.ArgumentTypeError('give a number from 1 to 100')
    return v


def _not_negative(kind):
    def parse(text):
        v = kind(text)
        if v < 0 or v != v:
            raise argparse.ArgumentTypeError('give a number of 0 or more')
        return v
    return parse


def add_keep(p):
    p.add_argument('--keep', metavar='GROUPS', help='hidden details to keep, comma separated, from: ' + ', '.join(KEEPABLE)
                   + '. Everything else is removed; hidden extra pictures and other data are always removed.')


def _focus(text):
    try:
        x, y = (float(v) for v in text.split(','))
    except ValueError:
        raise argparse.ArgumentTypeError('give the point as two fractions, for example 0.5,0.3') from None
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise argparse.ArgumentTypeError('both numbers must be between 0 and 1')
    return {'x': x, 'y': y}


def add_pack_options(p):
    p.add_argument('--preset', choices=[x['id'] for x in M.PRESETS],
                   help='; '.join('%s: %s' % (x['id'], x['label']) for x in M.PRESETS) + ' (default email)')
    p.add_argument('--long-edge', type=_not_negative(int), metavar='PIXELS', help='longest side of the packed copies')
    p.add_argument('--quality', type=_quality, metavar='1-100', help='JPEG and WebP quality')
    p.add_argument('--limit-mb', type=_not_negative(float), metavar='MB', help='largest file size; the quality, and if need be the size, is lowered to fit')
    p.add_argument('--format', choices=['jpeg', 'webp', 'png'], help='format of the packed copies')
    p.add_argument('--aspect', choices=[a['id'] for a in M.ASPECTS],
                   help='cut the copies to a shape (' + '; '.join('%s: %s' % (a['id'], a['label']) for a in M.ASPECTS)
                   + '), framed on the part of each photo with the most detail')
    p.add_argument('--focus', type=_focus, metavar='X,Y', help='frame shaped copies around this point instead, as fractions '
                   'of the width and height (0,0 is the top left; 0.5,0.5 the middle)')
    add_keep(p)
    p.add_argument('--pattern', metavar='TEXT', help='names for the packed copies, from {name} {n} {date} {time} {year} {month} {camera} {w} {h} (default {name})')
    p.add_argument('--order', choices=['taken', 'name', 'added'], help='order for {n}: when taken (default), by name, or as given')
    p.add_argument('--lower', action='store_true', help='lower-case names')
    p.add_argument('--hyphens', action='store_true', help='hyphens instead of spaces in names')
    p.add_argument('--keep-folders', action='store_true', help='keep the folder structure of named folders')
    p.add_argument('--settings', metavar='FILE', help='start from settings saved by the browser app (travel-light-settings.json); other options override them')


def build_parser():
    parser = argparse.ArgumentParser(
        prog='python -m travel_light',
        description='Travel light: get photos ready to send or upload. Shrinks, converts and cleans them (hidden location, serial '
                    'numbers, names, previews, video clips and so on), renames and packs them. Nothing is sent anywhere.',
        epilog='Run from the companion folder (cd companion), or from the repository root with PYTHONPATH=companion. '
               'Folders are read with everything inside them; files named directly are always read, whatever their names.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='COMMAND')

    p = sub.add_parser('inspect', help='list what is hidden in pictures', description='List each file\'s kind, size, pixels, problems and '
                       'hidden details, grouped as in the app, then where the photos were taken and which share a camera.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='pictures or folders')
    p.add_argument('--json', action='store_true', help='print JSON instead of text')
    p.add_argument('--csv', metavar='FILE', help='also write one row per hidden detail to a CSV file')
    p.set_defaults(func=cmd_inspect, command_parser=p)

    p = sub.add_parser('pack', help='shrink, clean, rename and pack pictures', description='Pack pictures the way the browser app does: '
                       'resized and re-saved to the preset, turned the right way, hidden details removed, renamed, then checked by reading '
                       'every copy back. A record CSV is written next to them.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='pictures or folders')
    p.add_argument('--out', metavar='DIR', help='folder for the packed copies')
    p.add_argument('--total-mb', type=_not_negative(float), metavar='MB', help='shrink the photos that can still shrink until '
                   'the whole pack fits this many MB (14 fits one email); each gets a share in proportion to its size')
    p.add_argument('--split-mb', type=_not_negative(float), metavar='MB', help='with --zip: share the photos out into several '
                   'zips of at most this many MB each, one per email or upload, named FILE-part-1-of-N.zip')
    p.add_argument('--skip-lookalikes', action='store_true', help='leave out near-identical shots (bursts, second tries), '
                   'keeping the sharpest of each set')
    p.add_argument('--zip', metavar='FILE', help='also (or instead) pack them into a zip file')
    p.add_argument('--skip-existing', action='store_true', help='leave files already in the output folder as they are')
    add_pack_options(p)
    p.set_defaults(func=cmd_pack, command_parser=p)

    p = sub.add_parser('strip', help='remove hidden details only, keeping every pixel', description='Remove hidden details without '
                       're-saving: the copies are byte for byte what the app\'s "Same pixels, nothing hidden" preset gives, and keep '
                       'their names (a wrong ending is put right). JPEG, PNG, WebP and GIF can be cleaned this way; other kinds need pack.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='pictures or folders')
    p.add_argument('--out', required=True, metavar='DIR', help='folder for the cleaned copies')
    add_keep(p)
    p.add_argument('--keep-folders', action='store_true', help='keep the folder structure of named folders')
    p.set_defaults(func=cmd_strip, command_parser=p)

    p = sub.add_parser('check', help='fail if pictures carry hidden details (for hooks and CI)', description='Exit with status 1, and a '
                       'list, if any picture carries hidden details outside the allowed groups; 0 if all are clean; 2 for a usage '
                       'error. Meant for a pre-commit hook, or a CI step before publishing a website\'s images.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='pictures or folders')
    p.add_argument('--allow', metavar='GROUPS', help='groups that may stay, comma separated, from: ' + ', '.join(GROUP_IDS)
                   + ' (default device,when)')
    p.set_defaults(func=cmd_check, command_parser=p)

    p = sub.add_parser('watch', help='pack pictures as they arrive in a folder', description='Watch a "to send" folder and pack each new '
                       'or changed picture once its size has stopped changing. What has been packed is remembered in the output folder.')
    p.add_argument('folder', metavar='DIR', help='the folder to watch')
    p.add_argument('--out', required=True, metavar='DIR', help='folder for the packed copies')
    add_pack_options(p)
    p.add_argument('--interval', type=_not_negative(float), default=2.0, metavar='SECONDS', help='how often to look (default 2)')
    p.add_argument('--settle', type=_not_negative(float), default=2.0, metavar='SECONDS',
                   help='how long a file must be left unchanged before it is packed (default 2)')
    p.add_argument('--once', action='store_true', help='look once, pack what is ready and stop')
    p.set_defaults(func=cmd_watch, command_parser=p)

    p = sub.add_parser('sheet', help='write a contact sheet of pictures and their hidden details', description='Write a self-contained '
                       'HTML page (no outside requests) with a thumbnail of each file, its problems and hidden details, and the batch summary.')
    p.add_argument('paths', nargs='+', metavar='PATH', help='pictures or folders')
    p.add_argument('--out', required=True, metavar='FILE', help='the HTML file to write, for example report.html')
    p.add_argument('--title', default='Contact sheet', help='heading for the page')
    p.set_defaults(func=cmd_sheet, command_parser=p)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    args = build_parser().parse_args(argv)
    return args.func(args, args.command_parser)
