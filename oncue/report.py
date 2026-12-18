"""Self-contained HTML reports for the check and season commands.

Each report is one file with its styles inside and no outside requests, so it
opens anywhere, offline, and can be attached to an email as it is.
"""

import datetime
import html

from . import model as M

_STYLE = """
:root { --bg: #fafaf7; --ink: #1d1d1b; --muted: #66665f; --line: #deded6; --card: #ffffff; --bad: #b3261e; --warn: #8a5a00; --good: #1e6b34; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161614; --ink: #ecece6; --muted: #a3a39a; --line: #34342f; --card: #1f1f1c; --bad: #ff8a80; --warn: #f3c46b; --good: #86d39b; }
}
* { box-sizing: border-box; }
body { margin: 0; padding: 24px 16px 48px; background: var(--bg); color: var(--ink); font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1100px; margin: 0 auto; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 32px 0 8px; overflow-wrap: anywhere; }
td { overflow-wrap: anywhere; }
h3 { font-size: 16px; margin: 20px 0 6px; overflow-wrap: anywhere; }
p { margin: 6px 0; }
.muted { color: var(--muted); }
.bad { color: var(--bad); font-weight: 600; }
.warn { color: var(--warn); font-weight: 600; }
.good { color: var(--good); font-weight: 600; }
.wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; background: var(--card); border: 1px solid var(--line); margin: 8px 0 16px; }
th, td { text-align: left; vertical-align: top; padding: 7px 10px; border-bottom: 1px solid var(--line); }
th { font-size: 13px; color: var(--muted); font-weight: 600; }
td.num { font-variant-numeric: tabular-nums; white-space: nowrap; }
code { font: 13px/1.4 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; overflow-wrap: anywhere; }
td.file { min-width: 11em; font-size: 14px; overflow-wrap: anywhere; }
ul { margin: 6px 0; padding-left: 20px; }
footer { margin-top: 40px; color: var(--muted); font-size: 13px; }
"""


def esc(text):
    return html.escape(str(text), quote=True)


def page(title, intro, body):
    today = datetime.date.today()
    made = '%d %s %d' % (today.day, today.strftime('%B'), today.year)
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>' + esc(title) + '</title>\n'
            '<style>' + _STYLE + '</style>\n</head>\n<body>\n<main>\n<h1>' + esc(title) + '</h1>\n<p class="muted">' + intro + '</p>\n'
            + body + '\n<footer>Made by On cue ' + esc(M.VERSION) + ' on ' + made + '.</footer>\n</main>\n</body>\n</html>\n')


def plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


def counts_text(counts, serious_only=False):
    """'Too fast to read 2, line too long 5', in the order the app lists
    them. Sound labels are left out: they are only a problem for some files."""
    parts = []
    for kind, info in M.PROBLEM_KINDS.items():
        if counts.get(kind) and info['sev'] >= (2 if serious_only else 1):
            parts.append((info['label'] if not parts else info['label'].lower()) + ' ' + str(counts[kind]))
    return ', '.join(parts)


def labels_text(counts):
    """The lines with sound labels, said apart from the problems."""
    n = counts.get('hi', 0)
    return (plural(n, 'line') + ' with sound labels or speaker names, which only matter if the file is for viewers who can hear') if n else ''


def needing_a_look(check):
    """The problems that count, line by line (sound labels left out)."""
    rows = {}
    for prob in check['problems']:
        if M.PROBLEM_KINDS[prob['kind']]['sev'] >= 1:
            rows.setdefault(prob['i'], []).append(prob)
    return rows


def lines_needing_a_look(check):
    return len({p['i'] for p in check['problems'] if M.PROBLEM_KINDS[p['kind']]['sev'] >= 1})


def serious(check):
    return any(M.PROBLEM_KINDS[p['kind']]['sev'] >= 2 for p in check['problems'])


def _rejected_html(rejected):
    if not rejected:
        return ''
    return ('<h2>Not read</h2>\n<ul>' + ''.join('<li><b>' + esc(label) + '</b><br><span class="muted">' + esc(why) + '</span></li>'
                                              for label, why in rejected) + '</ul>\n')


def check_report(results, rejected, preset):
    """results: [(document, check result)]; rejected: [(label, reason)]."""
    p = M.PRESETS[preset]
    body = []
    for doc, check in results:
        n = lines_needing_a_look(check)
        body.append('<h2>' + esc(doc['label']) + '</h2>')
        verdict = ('<span class="bad">Not ready</span>' if serious(check) else ('<span class="warn">Worth a look</span>' if n else '<span class="good">Ready</span>'))
        body.append('<p>' + verdict + ': ' + (esc(plural(n, 'line')) + ' of ' + str(len(doc['cues'])) + (' needs' if n == 1 else ' need') + ' a look.' if n else 'every line reads well at this pace.') + '</p>')
        if counts_text(check['counts']):
            body.append('<p class="muted">' + esc(counts_text(check['counts'])) + '.</p>')
        if labels_text(check['counts']):
            body.append('<p class="muted">Also ' + esc(labels_text(check['counts'])) + '.</p>')
        rows = needing_a_look(check)
        if rows:
            body.append('<div class="wrap"><table><tr><th>Line</th><th>Time</th><th>Words</th><th>What needs a look</th></tr>')
            for i in sorted(rows):
                c = doc['cues'][i]
                worst = max(M.PROBLEM_KINDS[q['kind']]['sev'] for q in rows[i])
                css = 'bad' if worst >= 2 else ''
                body.append('<tr><td class="num">' + str(i + 1) + '</td><td class="num">' + esc(M.fmt_time(c['start'], 'default')) + '</td><td>'
                            + esc(M.plain(c['text'])).replace('\n', '<br>') + '</td><td' + (' class="' + css + '"' if css else '') + '>'
                            + '<br>'.join(esc(M.PROBLEM_KINDS[q['kind']]['label'] + ': ' + q['msg']) for q in rows[i]) + '</td></tr>')
            body.append('</table></div>')
    body.append(_rejected_html(rejected))
    intro = ('Judged as ' + esc(p['label']) + ': ' + esc(p['hint']) + '. Lines marked in red break a rule that matters before uploading; '
             'the rest are worth a look.')
    return page('Subtitle check', intro, '\n'.join(body))


def season_report(folder, pairs, unmatched_subs, unmatched_films, rejected, preset):
    """pairs: list of dicts with film, subs, lang, describe, fps, confidence,
    before, after, counts, written and status."""
    done = sum(1 for p in pairs if p.get('written'))
    body = ['<p>' + esc(plural(len(pairs), 'subtitle file')) + ' matched to a film; ' + esc(str(done)) + ' written.</p>']
    if pairs:
        body.append('<h2>Subtitles and films</h2><div class="wrap"><table><tr><th>Film</th><th>Subtitles</th><th>Language</th>'
                    '<th>Timing found</th><th>Drift</th><th>Confidence</th><th>Agreement with the sound</th><th>Check</th><th>Saved as</th></tr>')
        for p in pairs:
            conf = p.get('confidence') or ''
            conf_html = '<span class="' + {'high': 'good', 'medium': 'warn', 'low': 'bad'}.get(conf, '') + '">' + esc(conf) + '</span>' if conf else ''
            agree = (str(p['before']) + '% before, ' + str(p['after']) + '% after') if p.get('after') is not None else ''
            counts = p.get('counts')
            serious_text, minor_text = counts_text(counts or {}, True), counts_text(counts or {})
            check = ('<span class="bad">' + esc(serious_text) + '</span>' if serious_text
                     else ('<span class="good">reads well</span>' if counts is not None and not minor_text else esc(minor_text)))
            saved = ('<code>' + esc(p['written']) + '</code>' if p.get('written') else '') + (('<br>' if p.get('written') else '') + '<span class="muted">' + esc(p['status']) + '</span>' if p.get('status') else '')
            body.append('<tr><td class="file">' + esc(p['film']) + '</td><td class="file">' + esc(p['subs']) + '</td><td>' + esc(p.get('lang') or 'not known')
                        + '</td><td>' + esc(p.get('describe') or '') + '</td><td>' + esc(p.get('fps') or ('none' if p.get('describe') else '')) + '</td><td>' + conf_html
                        + '</td><td class="num">' + esc(agree) + '</td><td>' + check + '</td><td>' + saved + '</td></tr>')
        body.append('</table></div>')
    if unmatched_subs or unmatched_films:
        body.append('<h2>Not matched</h2><ul>')
        body += ['<li><code>' + esc(name) + '</code>: ' + esc(why) + '</li>' for name, why in unmatched_subs + unmatched_films]
        body.append('</ul>')
    body.append(_rejected_html(rejected))
    p = M.PRESETS[preset]
    intro = ('Every subtitle file under <code>' + esc(folder) + '</code> matched to its film by episode number or name, lined up with '
             'that film\u2019s sound and checked as ' + esc(p['label']) + '. Agreement is the share of the time where words on screen and '
             'voices in the sound go together.')
    return page('Season sync report', intro, '\n'.join(body))
