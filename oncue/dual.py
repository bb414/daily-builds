"""Two languages at once: pair the lines of two subtitle files for the same
film and write them as one file, a study sheet or a spreadsheet. The same
steps as the browser app, giving the same results."""

from .checks import RX_AD
from .core import fmt_time, plain
from .compat import js_regex
from .formats import escape_xml
from .sync import apply_linear, apply_parts, describe_sync, find_sync, find_sync_parts, reference_activity
from .writers import _ass_escape, _csv_cell

_ITALIC_WHOLE = js_regex(r'^<i>.*<\/i>$')
_EVERY_LINE = js_regex(r'^Every line was')
_FIRST_LINE = js_regex(r'^The first line')


def pair_cues(a, b):
    """Each line of b goes with the line of a it overlaps most (sharing at
    least a third of the shorter one's time, or 300 ms); the rest stand alone."""
    owner = []
    for cb in b:
        best, best_ov = -1, 0
        for i, ca in enumerate(a):
            if ca['start'] >= cb['end']:
                break
            ov = min(ca['end'], cb['end']) - max(ca['start'], cb['start'])
            if ov > best_ov:
                best_ov, best = ov, i
        if best < 0:
            owner.append(-1)
            continue
        shorter = min(a[best]['end'] - a[best]['start'], cb['end'] - cb['start'])
        owner.append(best if best_ov >= min(300, shorter / 3) else -1)
    pairs = [{'a': [i], 'b': [], 'start': ca['start'], 'end': ca['end']} for i, ca in enumerate(a)]
    for j, i in enumerate(owner):
        if i >= 0:
            pairs[i]['b'].append(j)
            pairs[i]['end'] = max(pairs[i]['end'], b[j]['end'])
        else:
            pairs.append({'a': [], 'b': [j], 'start': b[j]['start'], 'end': b[j]['end']})
    pairs = [p for _, p in sorted(enumerate(pairs), key=lambda x: (x[1]['start'], x[0]))]
    return {'pairs': pairs, 'onlyA': sum(1 for p in pairs if not p['b']), 'onlyB': sum(1 for p in pairs if not p['a']),
            'both': sum(1 for p in pairs if p['a'] and p['b'])}


def prepare_dual(a, b, opts=None):
    """Adverts and credits out, and the second file lined up with the first
    (drift and different cuts included) unless they already agree."""
    opts = opts or {}

    def clean(cues):
        return [c for c in cues if not RX_AD.search(plain(c['text']))]
    first, second, note = clean(a), clean(b), ''
    if opts.get('align') is not False and first and second:
        ref = reference_activity(first)
        res = find_sync(second, ref)
        if res['ok'] and (abs(res['a'] - 1) > 1e-9 or abs(res['b']) >= 100) and res['agreementAfter'] > res['agreementBefore'] + 0.02:
            parts = find_sync_parts(second, ref, {'base': res})
            if parts['better']:
                second = apply_parts(second, parts)
                note = 'The second file was lined up with the first in ' + str(len(parts['parts'])) + ' parts.'
            else:
                said = describe_sync(res, clean(b))
                said = _FIRST_LINE.sub('its first line', _EVERY_LINE.sub('it was', said, count=1), count=1)
                second = apply_linear(second, res['a'], res['b'])
                note = 'The second file was lined up with the first: ' + said
    return {'a': first, 'b': second, 'note': note, 'dropped': [len(a) - len(first), len(b) - len(clean(b))]}


def _wrap(text, how):
    if how == 'italic':
        return '\n'.join(line if _ITALIC_WHOLE.search(line) else '<i>' + plain(line) + '</i>' for line in text.split('\n'))
    if how == 'yellow':
        return '<font color="#ffe14d">' + plain(text) + '</font>'
    return text


def _joined(cues, idx):
    return '\n'.join(cues[i]['text'] for i in idx)


def dual_cues(a, b, paired, opts=None):
    """Cues showing both languages: stacked in one caption, or the second on
    its own at the top of the picture."""
    opts = opts or {}
    layout, how, out = opts.get('layout') or 'stack', opts.get('second') or 'italic', []
    for p in paired['pairs']:
        ta, tb = _joined(a, p['a']), _joined(b, p['b'])
        if layout == 'top':
            if ta:
                out.append({'start': p['start'], 'end': a[p['a'][-1]]['end'] if p['a'] else p['end'], 'text': ta, 'speaker': '', 'pos': '', 'style': 'Main'})
            if tb:
                out.append({'start': b[p['b'][0]]['start'] if p['b'] else p['start'], 'end': b[p['b'][-1]]['end'] if p['b'] else p['end'],
                            'text': plain(tb), 'speaker': '', 'pos': 'top', 'style': 'Second'})
        else:
            out.append({'start': p['start'], 'end': p['end'], 'text': ta + '\n' + _wrap(tb, how) if ta and tb else (ta or _wrap(tb, how)),
                        'speaker': '', 'pos': '', 'style': ''})
    return out


def write_dual_ass(a, b, paired, opts=None):
    """Two styles a player shows as designed: the first language at the
    bottom in white, the second smaller in yellow, at the top or just above."""
    opts = opts or {}
    top = opts.get('layout') == 'top'
    ev = []
    for p in paired['pairs']:
        if p['a']:
            ev.append('Dialogue: 0,' + fmt_time(p['start'], 'ass') + ',' + fmt_time(a[p['a'][-1]]['end'], 'ass') + ',Main,,0,0,0,,'
                      + _ass_escape(_joined(a, p['a']), ''))
        if p['b']:
            ev.append('Dialogue: 1,' + fmt_time(b[p['b'][0]]['start'], 'ass') + ',' + fmt_time(b[p['b'][-1]]['end'], 'ass') + ',Second,,0,0,0,,'
                      + _ass_escape(plain(_joined(b, p['b'])), ''))
    return ('[Script Info]\nTitle: ' + (opts.get('title') or 'Two languages') + '\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n'
            'PlayResX: 1920\nPlayResY: 1080\n\n'
            '[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, '
            'Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
            'Style: Main,Arial,64,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,80,80,60,1\n'
            'Style: Second,Arial,52,&H004DE1FF,&H000000FF,&H00000000,&H80000000,0,1,0,0,100,100,0,0,1,3,1,'
            + ('8,80,80,50' if top else '2,80,80,200') + ',1\n\n'
            '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n' + '\n'.join(ev) + '\n')


def pairs_csv(a, b, paired, names):
    """One row per pair: times and the two languages side by side."""
    rows = [['number', 'start', 'end', names[0] or 'first', names[1] or 'second']]
    for k, p in enumerate(paired['pairs']):
        rows.append([k + 1, fmt_time(p['start'], 'vtt'), fmt_time(p['end'], 'vtt'),
                     ' '.join(plain(a[i]['text']).replace('\n', ' ') for i in p['a']),
                     ' '.join(plain(b[j]['text']).replace('\n', ' ') for j in p['b'])])
    return '\n'.join(','.join(_csv_cell(c) for c in r) for r in rows) + '\n'


def study_sheet(a, b, paired, opts=None):
    """A two-column study sheet: a self-contained page that prints on A4."""
    opts = opts or {}
    names = opts.get('names') or ['First language', 'Second language']
    rows = []
    for p in paired['pairs']:
        ta = '<br>'.join(escape_xml(plain(a[i]['text'])) for i in p['a']).replace('\n', '<br>')
        tb = '<br>'.join(escape_xml(plain(b[j]['text'])) for j in p['b']).replace('\n', '<br>')
        rows.append('<tr' + ('' if ta and tb else ' class="alone"') + '><td class="t">' + fmt_time(p['start'], 'clock') + '</td><td>'
                    + (ta or '<span class="gap">no line</span>') + '</td><td>' + (tb or '<span class="gap">no line</span>') + '</td></tr>')
    title = escape_xml(opts.get('title') or 'Study sheet')
    summary = (str(paired['both']) + ' lines in both languages' + (', ' + str(paired['onlyA']) + ' only in ' + escape_xml(names[0]) if paired['onlyA'] else '')
               + (', ' + str(paired['onlyB']) + ' only in ' + escape_xml(names[1]) if paired['onlyB'] else '') + '.')
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>'
            + title + '</title>\n<style>\n'
            'body { font: 15px/1.45 "Segoe UI", system-ui, sans-serif; color: #111; background: #fff; margin: 24px auto; max-width: 960px; padding: 0 16px; }\n'
            'h1 { font-size: 22px; margin: 0 0 4px; } p { color: #555; margin: 0 0 16px; }\n'
            'table { width: 100%; border-collapse: collapse; } th, td { text-align: left; vertical-align: top; padding: 6px 8px; border-bottom: 1px solid #ddd; }\n'
            'th { font-size: 13px; color: #555; border-bottom: 2px solid #111; } td.t { font-family: ui-monospace, monospace; color: #777; white-space: nowrap; width: 4.5em; }\n'
            'td:nth-child(3) { color: #333; font-style: italic; } tr.alone td { background: #f4f4f0; } .gap { color: #aaa; font-style: normal; }\n'
            '@page { size: A4; margin: 16mm; } @media print { body { margin: 0; max-width: none; } tr { break-inside: avoid; } }\n'
            '</style>\n</head>\n<body>\n<h1>' + title + '</h1>\n<p>' + summary + '</p>\n'
            '<table>\n<thead><tr><th>Time</th><th>' + escape_xml(names[0]) + '</th><th>' + escape_xml(names[1]) + '</th></tr></thead>\n<tbody>\n'
            + '\n'.join(rows) + '\n</tbody>\n</table>\n</body>\n</html>\n')
