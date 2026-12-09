"""A self-contained HTML report for a supervisor.

One file with inline CSS and inline SVG only: no scripts, web fonts or
requests to anywhere, so it can be e-mailed or opened offline. It follows
the app's look (deep blue felt, highlighter colours for themes), reads on a
phone and prints on white paper. Names are replaced when the project's
anonymise setting is on, as in the app's exports.
"""

import html
from datetime import date

from . import model as M

HEX = M.HEX

CSS = """
:root{--felt:#1e3a6f;--panel:#172f5b;--ink:#eef3fc;--muted:#b9c6e0;--line:rgba(238,243,252,.16);--track:rgba(238,243,252,.12);
--mark-ink:#10213f}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--felt);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,
"Helvetica Neue",Arial,sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:24px 16px 48px}
header.top{padding:8px 0 4px}
.kicker{margin:0;color:var(--muted);font-size:.85rem;letter-spacing:.04em;text-transform:uppercase}
h1{font-size:clamp(1.6rem,4.5vw,2.4rem);line-height:1.15;margin:.2em 0 .3em}
h1 .hl{background:linear-gradient(transparent 12%,#f6ea4b 12%,#f6ea4b 88%,transparent 88%);color:var(--mark-ink);
padding:0 .2em;-webkit-box-decoration-break:clone;box-decoration-break:clone}
h2{font-size:1.35rem;margin:0 0 .6em}
h3{font-size:1.05rem;margin:1.2em 0 .4em}
p{margin:.4em 0 .8em}
.meta,.note{color:var(--muted);font-size:.92rem}
nav{margin:14px 0 6px;display:flex;flex-wrap:wrap;gap:6px}
nav a{color:var(--ink);text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:3px 11px;font-size:.88rem}
nav a:hover,nav a:focus{background:var(--panel);outline:none;border-color:var(--ink)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:16px 0 8px}
.stat{background:var(--panel);border-radius:12px;padding:12px 14px}
.stat b{display:block;font-size:1.6rem;line-height:1.1}
.stat span{color:var(--muted);font-size:.85rem}
.panel .stat{background:rgba(238,243,252,.07)}
section.panel{background:var(--panel);border-radius:14px;padding:18px 18px 12px;margin:18px 0;
box-shadow:0 1px 0 rgba(0,0,0,.25)}
.bars{display:grid;gap:10px}
.bar-row{display:grid;grid-template-columns:minmax(120px,1.2fr) 2fr 9.5em;gap:10px;align-items:center}
.bar-name{display:flex;align-items:center;gap:8px;min-width:0}
.bar-name span:last-child{overflow-wrap:anywhere}
.swatch{flex:none;width:14px;height:14px;border-radius:3px;display:inline-block}
svg.bar{width:100%;height:14px;display:block}
svg.bar .track{fill:var(--track)}
.bar-value{color:var(--muted);font-size:.88rem;white-space:nowrap;text-align:right}
@media (max-width:560px){.bar-row{grid-template-columns:1fr auto}.bar-value{text-align:right}.bar-row svg.bar{grid-column:1/-1;grid-row:2}}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 -4px;padding:0 4px}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;vertical-align:top;padding:7px 8px;border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--muted);font-size:.82rem}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.total td{font-weight:600;border-top:2px solid var(--line)}
.cell{display:inline-block;min-width:1.9em;text-align:center;border-radius:6px;padding:1px 6px;font-weight:600}
.cell.zero{color:var(--muted);font-weight:400}
.summary{display:block;color:var(--muted);font-size:.82rem;margin-top:3px;max-width:22em}
blockquote{margin:.5em 0 .9em;padding:0 0 0 12px;border-left:4px solid var(--q,#f6ea4b)}
blockquote p{margin:0}
blockquote mark{background:var(--q,#f6ea4b);color:var(--mark-ink);padding:.05em .25em;-webkit-box-decoration-break:clone;
box-decoration-break:clone;border-radius:2px}
blockquote footer{color:var(--muted);font-size:.85rem;margin-top:3px}
ul.codes{margin:.2em 0 .8em;padding-left:1.1em}
ul.codes li{margin:.15em 0}
.flag{display:inline-block;background:rgba(255,163,163,.18);border:1px solid rgba(255,163,163,.5);border-radius:6px;
padding:0 6px;margin:2px 4px 2px 0;font-size:.85rem}
.ok{color:#72e3a3}
svg.sat{width:100%;height:auto;display:block;color:var(--ink)}
svg.sat .old{fill:rgba(238,243,252,.35)}
svg.sat .new{fill:#f6ea4b}
svg.sat text{fill:currentColor;font-size:11px;font-family:inherit}
svg.sat .base{fill:none;stroke:currentColor;stroke-dasharray:4 3;opacity:.6}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:.85rem;color:var(--muted);margin:6px 0}
.legend i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:5px;vertical-align:-1px}
footer.page{color:var(--muted);font-size:.85rem;margin-top:28px}
figure.map{margin:18px 0 4px}
figure.map svg{width:100%;height:auto;display:block;border-radius:10px}
figure.map figcaption{color:var(--muted);font-size:.85rem;margin-top:6px}
.pin{display:inline-block;width:13px;height:13px;border-radius:50%;background:#f6ea4b;vertical-align:-1px}
.pin.set{background:transparent;border:3px solid #f6ea4b}
.pin.no{background:transparent;border:1px dashed var(--muted)}
td.qcol,th.qcol{min-width:13em}
.chip{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);border-radius:999px;padding:0 9px;
margin:2px 4px 2px 0;font-size:.82rem;white-space:nowrap}
.chip i{width:9px;height:9px;border-radius:50%;flex:none}
.answers{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:10px 0 6px}
.answer{background:rgba(238,243,252,.07);border-radius:10px;padding:10px 12px;border-top:4px solid #f6ea4b;min-width:0}
.answer.missing{border-top-color:var(--line);color:var(--muted)}
.answer h3{margin:0 0 .2em;font-size:.98rem}
.answer .asked{color:var(--muted);font-size:.85rem;margin:0 0 .4em;font-style:italic}
.answer p{overflow-wrap:anywhere}
a{color:#73cdff}
@media print{
 :root{--ink:#000;--muted:#333;--line:#bbb;--track:#e6e6e6;--panel:#fff}
 .answer{background:#fff;border:1px solid #bbb;break-inside:avoid}
 body{background:#fff;color:#000;font-size:11pt}
 .wrap{max-width:none;padding:0}
 nav{display:none}
 section.panel,.stat{background:#fff;border:1px solid #bbb;box-shadow:none;break-inside:avoid-page}
 section.panel{page-break-inside:auto}
 tr,blockquote{break-inside:avoid}
 .scroll{overflow:visible}
 a{color:#000;text-decoration:none}
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 svg.sat{color:#000}
 svg.sat .old{fill:#bbb}
}
"""


def esc(s):
    return html.escape('' if s is None else M.js_string(s), quote=True)


def colour(p, theme_id):
    th = M.theme_by_id(p, theme_id)
    return HEX.get(th.get('colour') if th else None, '#f6ea4b')


def _bar(share, fill, label):
    w = max(0.0, min(1.0, share)) * 100
    return ('<svg class="bar" viewBox="0 0 100 14" preserveAspectRatio="none" role="img" aria-label="%s">'
            '<rect class="track" width="100" height="14"/><rect width="%s" height="14" fill="%s"/></svg>'
            % (esc(label), M.num_str(M.js_round(w, 2)), fill))


def _plural(n, word, many=None):
    return '%s %s' % (M.locale_int(n), word if n == 1 else (many or word + 's'))


def _stats(p, prog, ag):
    cells = [(prog['transcripts'], 'transcripts'), (prog['segments'], 'coded excerpts'),
             (prog['codes'] - prog['unusedCodes'], 'codes in use'), (len(M.findings(p)), 'themes with evidence')]
    share = prog['codedSentences'] / prog['participantSentences'] if prog['participantSentences'] else 0
    cells.append((M.num_str(M.math_round(share * 100)) + '%', 'participant sentences coded'))
    bf = (p['second'].get('before') or M.compare_second(p)) if p.get('second') else None
    if bf and bf['pooled'] is not None:
        cells.append((M.to_fixed(bf['pooled'], 2), 'kappa before discussion, ' + bf['pooledLabel']))
    return '<div class="stats">' + ''.join('<div class="stat"><b>%s</b><span>%s</span></div>'
                                           % (esc(v if isinstance(v, str) else M.locale_int(v)), esc(k))
                                           for v, k in cells) + '</div>'


def _theme_strength(p, fnd):
    n = len(p['transcripts'])
    if not fnd:
        return '<p class="note">No theme has any coded excerpts yet.</p>'
    rows = []
    for th in fnd:
        fill = HEX.get(th['colour'], '#f6ea4b')
        label = th['prevalence'] + ', ' + _plural(th['segments'], 'excerpt')
        rows.append('<div class="bar-row"><div class="bar-name"><span class="swatch" style="background:%s"></span>'
                    '<span>%s</span></div>%s<div class="bar-value">%d of %d &middot; %s</div></div>'
                    % (fill, esc(th['name']), _bar(th['cases'] / n if n else 0, fill, label), th['cases'], n,
                       esc(_plural(th['segments'], 'excerpt'))))
    return ('<p class="note">How many participants raised each theme (the bar), and how many excerpts were coded to it.'
            '</p><div class="bars">' + ''.join(rows) + '</div>' + _map(p))


def _map(p):
    """The app's thematic map, drawn inline (an inline SVG needs no namespace)."""
    svg = M.thematic_map(p).replace(' xmlns="http://www.w3.org/2000/svg"', '', 1).replace('<svg ', '<svg role="img" ', 1)
    return ('<figure class="map">%s<figcaption>The thematic map: each theme with its codes around it. Circle size is the '
            'number of participants who raised the code; dashed lines join codes that come up together in two or more '
            'answers. Save it on its own with the map command.</figcaption></figure>' % svg)


def _evidence(p, fnd):
    out = []
    for th in fnd:
        fill = HEX.get(th['colour'], '#f6ea4b')
        out.append('<h3><span class="swatch" style="background:%s"></span> %s</h3><p class="note">%s (%s).</p>'
                   % (fill, esc(th['name']), esc(th['prevalence']), esc(_plural(th['segments'], 'excerpt'))))
        items = ['<li><b>%s</b> (%d of %d)%s</li>' % (esc(c['name']), c['cases'], th['of'],
                                                       ': ' + esc(c['definition']) if c['definition'] else '')
                 for c in th['codes'] if c['segments']]
        out.append('<ul class="codes">' + ''.join(items) + '</ul>')
        for q in th['quotes']:
            out.append('<blockquote style="--q:%s"><p><mark>\u201c%s\u201d</mark></p><footer>%s%s</footer></blockquote>'
                       % (fill, esc(q['text']), esc(q['who']), ', ' + esc(q['time']) if q['time'] else ''))
    return ''.join(out) or '<p class="note">Nothing coded yet.</p>'


def _who(t, anon):
    """A participant's number, with their name too when names are shown."""
    if anon or t.get('name') in (None, '', t.get('file')):
        return esc(t['pid'])
    return '%s<span class="summary">%s</span>' % (esc(t['pid']), esc(t['name']))


def _matrix(p, anon):
    m = M.matrix(p, 'theme')
    themes = p['codebook']['themes']
    names = p['attributes']['names']
    head = ('<tr><th scope="col">Participant</th>' + ''.join('<th scope="col">%s</th>' % esc(n) for n in names)
            + ''.join('<th scope="col"><span class="swatch" style="background:%s"></span> %s</th>'
                      % (HEX.get(th.get('colour'), '#f6ea4b'), esc(th['name'])) for th in themes) + '</tr>')
    rows = []
    for tid in m['rows']:
        t = M.transcript_by_id(p, tid)
        cells = ''.join('<td>%s</td>' % esc(t['attrs'].get(n) or '') for n in names)
        for th in themes:
            k = tid + '|' + th['id']
            count = len(m['cells'].get(k, []))
            note = p['notes'].get(k) or ''
            note = M.redact(p, note) if anon else note
            style = ' style="background:%s;color:#10213f"' % HEX.get(th.get('colour'), '#f6ea4b') if count else ''
            cells += ('<td><span class="cell%s"%s>%d</span>%s</td>'
                      % ('' if count else ' zero', style, count,
                         '<span class="summary">%s</span>' % esc(note) if note else ''))
        rows.append('<tr><th scope="row">%s</th>%s</tr>' % (_who(t, anon), cells))
    return ('<p class="note">Excerpts per participant and theme, in order of %s, with any summary written for the cell.'
            '</p><div class="scroll"><table><thead>%s</thead><tbody>%s</tbody></table></div>'
            % (esc(M.case_order(p)['by']), head, ''.join(rows)))


def _codebook(p):
    cs = M.code_stats(p)
    out = []
    for th in p['codebook']['themes']:
        codes = [c for c in p['codebook']['codes'] if c.get('theme') == th['id']]
        if not codes:
            continue
        rows = ''.join('<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
                       '<td class="num">%d</td><td class="num">%d</td></tr>'
                       % (esc(c['name']), esc(c.get('definition')), esc(c.get('include')), esc(c.get('exclude')),
                          esc('; '.join(c['keywords'])), cs[c['id']]['caseCount'], cs[c['id']]['segments'])
                       for c in codes)
        out.append('<h3><span class="swatch" style="background:%s"></span> %s</h3><div class="scroll"><table><thead><tr>'
                   '<th scope="col">Code</th><th scope="col">Definition</th><th scope="col">Include when</th>'
                   '<th scope="col">Exclude when</th><th scope="col">Keywords</th><th scope="col" class="num">'
                   'Participants</th><th scope="col" class="num">Excerpts</th></tr></thead><tbody>%s</tbody></table></div>'
                   % (HEX.get(th.get('colour'), '#f6ea4b'), esc(th['name']), rows))
    return ''.join(out) or '<p class="note">The codebook is empty.</p>'


def _saturation(p):
    sat = M.saturation(p)
    pid = {t['id']: t['pid'] for t in p['transcripts']}
    per = sat['per']
    if not per:
        return '<p class="note">No transcript is coded yet, so there is nothing to show.</p>'
    top = max(x['cumulative'] for x in per) or 1
    step, h, base_y, head = 44, 176, 146, 34
    width = 40 + step * len(per)
    tall = base_y - head

    def num(v):
        return M.num_str(M.js_round(v, 2))
    bars = []
    for i, x in enumerate(per):
        x0 = 30 + i * step
        old = x['cumulative'] - len(x['fresh'])
        hy_old, hy_new = old / top * tall, len(x['fresh']) / top * tall
        bars.append('<rect class="old" x="%d" y="%s" width="28" height="%s"/>' % (x0, num(base_y - hy_old), num(hy_old)))
        bars.append('<rect class="new" x="%d" y="%s" width="28" height="%s"/>'
                    % (x0, num(base_y - hy_old - hy_new), num(hy_new)))
        bars.append('<text x="%d" y="%s" text-anchor="middle">%s</text>'
                    % (x0 + 14, num(base_y - hy_old - hy_new - 5), '+' + str(len(x['fresh'])) if x['fresh'] else '0'))
        bars.append('<text x="%d" y="%d" text-anchor="middle">%s</text>' % (x0 + 14, base_y + 16, esc(pid.get(x['tid']))))
    if len(per) > sat['base']:
        xb = 30 + sat['base'] * step - 8
        bars.append('<line class="base" x1="%d" y1="4" x2="%d" y2="%d"/>' % (xb, xb, base_y))
        bars.append('<text x="%d" y="12" text-anchor="end">base</text><text x="%d" y="12">runs</text>' % (xb - 5, xb + 5))
    svg = ('<svg class="sat" viewBox="0 0 %d %d" style="max-width:%dpx" role="img" aria-label="New and earlier codes '
           'for each interview in order">%s</svg>' % (width, h, int(width * 1.5), ''.join(bars)))
    if not sat['enough']:
        verdict = ('Saturation needs at least %d coded interviews (a base of %d and runs of %d); %d are coded so far.'
                   % (sat['base'] + sat['run'], sat['base'], sat['run'], len(per)))
    elif sat['reachedBy'] is not None:
        verdict = ('<span class="ok">Reached.</span> After interview %d, a run of %d added new codes amounting to %s%% '
                   'or less of the %d codes in the base.' % (sat['reachedBy'], sat['run'],
                                                            M.num_str(M.math_round(sat['threshold'] * 100)),
                                                            sat['baseCodes']))
    else:
        verdict = ('Not shown: no run of %d interviews fell to %s%% new codes or less.'
                   % (sat['run'], M.num_str(M.math_round(sat['threshold'] * 100))))
    runs = ''.join('<tr><td>%d to %d</td><td class="num">%d</td><td class="num">%s%%</td></tr>'
                   % (r['from'], r['to'], r['fresh'], M.to_fixed(r['ratio'] * 100, 1)) for r in sat['runs'])
    table = ('<div class="scroll"><table><thead><tr><th scope="col">Run of interviews</th><th scope="col" class="num">'
             'New codes</th><th scope="col" class="num">Share of base</th></tr></thead><tbody>%s</tbody></table></div>'
             % runs) if runs else ''
    return ('<p class="note">Interviews in order of %s. Code saturation after Guest, Namey and Chen (2020): a base of %d '
            'interviews, runs of %d, threshold %s%%.</p><div class="legend"><span><i style="background:#f6ea4b"></i>'
            'new codes</span><span><i style="background:rgba(238,243,252,.35);border:1px solid #888"></i>codes already '
            'seen</span></div>%s<p>%s</p>%s'
            % (esc(sat['by']), sat['base'], sat['run'], M.num_str(M.math_round(sat['threshold'] * 100)), svg, verdict,
               table))


def _checks(p, anon):
    rows, notes = [], []
    for t in p['transcripts']:
        c = M.interview_checks(p, t)
        rows.append('<tr><th scope="row">%s</th><td>%s</td><td class="num">%s</td><td class="num">%s%%</td>'
                    '<td class="num">%d</td><td class="num">%s%%</td><td class="num">%d</td><td class="num">%d</td>'
                    '<td class="num">%d</td><td class="num">%d</td></tr>'
                    % (_who(t, anon), esc(t.get('formatLabel')), '' if c['minutes'] is None else M.num_str(c['minutes']),
                       M.num_str(M.math_round(c['interviewerShare'] * 100)), c['questions'],
                       M.num_str(M.math_round(c['closedShare'] * 100)), len(c['leading']), len(c['doubles']),
                       len(c['longTurns']), c['inaudible']))
        if c['flags']:
            lead = ''.join('<blockquote style="--q:#ffa3a3"><p>%s</p><footer>%s</footer></blockquote>'
                           % (esc(M.redact(p, x['text']) if anon else x['text']), esc(x['reason'])) for x in c['leading'])
            notes.append('<h3>%s</h3><p>%s</p>%s' % (esc(t['pid']), ''.join('<span class="flag">%s</span>' % esc(f)
                                                                           for f in c['flags']), lead))
    return ('<p class="note">How each interview was run: the interviewer\u2019s share of the words, closed questions, '
            'leading and double questions, and interviewer turns over 60 words.</p><div class="scroll"><table><thead><tr>'
            '<th scope="col">Participant</th><th scope="col">Read as</th><th scope="col" class="num">Minutes</th>'
            '<th scope="col" class="num">Interviewer words</th><th scope="col" class="num">Questions</th>'
            '<th scope="col" class="num">Closed</th><th scope="col" class="num">Leading</th><th scope="col" class="num">'
            'Double</th><th scope="col" class="num">Long turns</th><th scope="col" class="num">Inaudible</th></tr></thead>'
            '<tbody>%s</tbody></table></div>%s'
            % (''.join(rows), ''.join(notes) or '<p class="ok">No interview raised a flag.</p>'))


def _second(p, ag):
    q = M.quote_check(p)
    labels = [('exact', 'word for word'), ('near', 'nearly word for word'), ('paraphrase', 'paraphrased'),
              ('missing', 'not in any transcript'), ('elsewhere', 'in a different transcript')]
    cards = '<div class="stats">' + ''.join('<div class="stat"><b>%d</b><span>%s</span></div>' % (q[k], esc(v))
                                            for k, v in labels) + '</div>'
    out = ['<p>%s gave %s. Each was looked for in the transcripts before agreement was worked out.</p>%s'
           % (esc(p['second']['name']), esc(_plural(q['total'], 'quote')), cards)]
    unmapped = [n for n, c in p['second']['codeMap'].items() if not c]
    if unmapped:
        out.append('<p class="note">Codes with no match in your codebook (left out of agreement): %s.</p>'
                   % esc(', '.join(unmapped)))
    if ag:
        rows = []
        for r in ag['codes']:
            c = M.code_by_id(p, r['code'])
            rows.append('<tr><td>%s</td><td class="num">%s</td><td>%s</td><td class="num">%s</td><td class="num">%d</td>'
                        '<td class="num">%d</td><td class="num">%d</td></tr>'
                        % (esc(c['name'] if c else r['code']), '' if r['kappa'] is None else M.to_fixed(r['kappa'], 2),
                           esc(r['label']), '' if r['agreement'] is None else M.to_fixed(r['agreement'] * 100, 1) + '%',
                           r['both'], r['onlyMine'], r['onlyTheirs']))
        rows.append('<tr class="total"><td>All codes (pooled)</td><td class="num">%s</td><td>%s</td><td class="num">%s'
                    '</td><td></td><td></td><td></td></tr>'
                    % ('' if ag['pooled'] is None else M.to_fixed(ag['pooled'], 2), esc(ag['pooledLabel']),
                       '' if ag['pooledAgreement'] is None else M.to_fixed(ag['pooledAgreement'] * 100, 1) + '%'))
        bf = p['second'].get('before') or M.compare_second(p)
        dl = M.disagreements(p)
        still = sum(1 for d in dl if not d['resolved'])
        if bf and bf['pooled'] is not None:
            out.append('<p>Before any discussion, the pooled Cohen\u2019s kappa was <b>%s</b> (%s): the figure to report. '
                       'The table shows agreement now, after any disagreements you have settled.</p>'
                       % (M.to_fixed(bf['pooled'], 2), esc(bf['pooledLabel'])))
        out.append('<p class="note">Cohen\u2019s kappa at sentence level over %s in %s coded by both, with Landis and '
                   'Koch (1977) labels. Of %s, %d still open.</p>'
                   % (esc(_plural(ag['units'], 'participant sentence')), esc(_plural(len(ag['transcripts']), 'transcript')),
                      esc(_plural(len(dl), 'disagreement')), still))
        out.append('<div class="scroll"><table><thead><tr><th scope="col">Code</th><th scope="col" class="num">Kappa</th>'
                   '<th scope="col">Strength</th><th scope="col" class="num">Agreement</th><th scope="col" class="num">'
                   'Both</th><th scope="col" class="num">Only you</th><th scope="col" class="num">Only second coder</th>'
                   '</tr></thead><tbody>%s</tbody></table></div>' % ''.join(rows))
    return ''.join(out)


def _chip(p, code_id, count=None):
    c = M.code_by_id(p, code_id)
    name = c['name'] if c else code_id
    return ('<span class="chip"><i style="background:%s"></i>%s%s</span>'
            % (colour(p, c.get('theme') if c else None), esc(name), '' if count is None else ' ' + M.num_str(count)))


def _question_codes(p, qc, qid):
    """The codes in the answers to one question, most frequent first."""
    counts = qc.get(qid) or {}
    return [(c, counts[c]) for c in sorted(counts, key=lambda c: -counts[c])]


def _coverage(p, cov, qc, link=False):
    """The table of which interview asked which question."""
    n = len(cov['order'])
    pid = {t['id']: t['pid'] for t in p['transcripts']}
    head = ('<tr><th scope="col" class="qcol">Question</th>' + ''.join('<th scope="col" class="num">%s</th>' % esc(pid.get(tid))
                                                           for tid in cov['order'])
            + '<th scope="col" class="num">Asked</th><th scope="col">Codes in the answers</th></tr>')
    rows = []
    for q in cov['questions']:
        text = esc(q['text'])
        if link:
            text = '<a href="#%s">%s</a>' % (esc(q['id']), text)
        cells = ''
        for c in cov['cases']:
            m = c['matches'].get(q['id'])
            who = esc(pid.get(c['tid']))
            if not m:
                cells += '<td class="num"><span class="pin no" role="img" aria-label="%s did not ask this"></span></td>' % who
            else:
                cells += ('<td class="num"><span class="pin%s" role="img" aria-label="%s asked this%s"></span></td>'
                          % (' set' if m.get('set') else '', who, ' (matched by hand)' if m.get('set') else ''))
        codes = ' '.join(_chip(p, c, k) for c, k in _question_codes(p, qc, q['id'])[:3])
        rows.append('<tr><td class="qcol"><b>%s.</b> %s</td>%s<td class="num">%d of %d</td><td>%s</td></tr>'
                    % (M.num_str(q['n']), text, cells, q['asked'], n, codes))
    late = ['%s %s' % (pid.get(c['tid']), M.num_str(c['outOfOrder'])) for c in cov['cases'] if c['outOfOrder']]
    every = sum(1 for q in cov['questions'] if q['asked'] == n)
    return ('<p class="note">Each guide question matched to the interviewer\u2019s turn that asks it, even when the '
            'wording changed on the day. %s of %s asked in every interview. A filled pin means asked, a ring means the '
            'match was set by hand, a dashed ring means not asked as far as the wording shows.</p><div class="legend">'
            '<span><span class="pin"></span> asked</span><span><span class="pin set"></span> set by hand</span><span>'
            '<span class="pin no"></span> not asked</span></div><div class="scroll"><table><thead>%s</thead><tbody>%s'
            '</tbody></table></div><p class="note">%s</p>'
            % (M.num_str(every), esc(_plural(len(cov['questions']), 'question')), head, ''.join(rows),
               esc('Questions asked earlier than the one before them in the guide: '
                   + ', '.join(late) + '.') if late else 'Every interview kept to the order of the guide.'))


def _questions(p):
    return _coverage(p, M.guide_coverage(p), M.question_codes(p))


def _page(title, kicker, p, anon, made, lead, nav, body, footer):
    return ('<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>%s</title>\n'
            '<style>%s</style>\n</head>\n<body>\n<div class="wrap">\n<header class="top"><p class="kicker">In their words '
            '&middot; %s</p><h1><span class="hl">%s</span></h1><p class="meta">Made on %s from %s. %s'
            '</p>%s<nav aria-label="Sections">%s</nav></header>\n<main>%s</main>\n<footer class="page">%s</footer>\n'
            '</div>\n</body>\n</html>\n'
            % (esc(title), CSS.strip(), esc(kicker), esc(p['name']), esc(made),
               esc(_plural(len(p['transcripts']), 'transcript')),
               'Names and other identifiers are replaced.' if anon else 'Real names are shown: do not share this %s.'
               % ('report' if kicker.startswith('report') else 'page'), lead, nav, body, footer))


def _made(today):
    return (today or date.today()).strftime('%d %B %Y').lstrip('0')


def guide_page(p, today=None):
    """Question by question: one section per guide question with every
    participant\u2019s answer side by side and the codes in it."""
    anon = bool(p['settings'].get('anonymise'))
    cov, qc = M.guide_coverage(p), M.question_codes(p)
    n = len(cov['order'])
    sections = [('coverage', 'Which interview asked what', _coverage(p, cov, qc, link=True))]
    for q in p.get('guide') or []:
        cards = []
        set_by_hand = 0
        for a in M.answers_to(p, q['id'], anon):
            t = M.transcript_by_id(p, a['tid'])
            m = next(c for c in cov['cases'] if c['tid'] == a['tid'])['matches'].get(q['id'])
            set_by_hand += 1 if m and m.get('set') else 0
            who = '<h3>%s</h3>' % _who(t, anon)
            if not a['asked']:
                cards.append('<div class="answer missing">%s<p>Not asked in this interview, as far as the wording shows.'
                             '</p></div>' % who)
                continue
            th = None
            if a['codes']:
                c = M.code_by_id(p, a['codes'][0])
                th = c.get('theme') if c else None
            cards.append('<div class="answer" style="border-top-color:%s">%s<p class="asked">Asked as \u201c%s\u201d%s</p>'
                         '<p>%s</p>%s</div>'
                         % (colour(p, th) if a['codes'] else 'var(--line)', who, esc(a['question']),
                            ' (matched by hand)' if m and m.get('set') else '', esc(a['answer'] or '(no answer recorded)'),
                            '<p>' + ' '.join(_chip(p, c) for c in a['codes']) + '</p>' if a['codes'] else ''))
        qs = next(x for x in cov['questions'] if x['id'] == q['id'])
        pid = {t['id']: t['pid'] for t in p['transcripts']}
        note = 'Asked in %d of %d' % (qs['asked'], n)
        if qs['missing']:
            note += '; not asked in ' + ', '.join(pid.get(tid) for tid in qs['missing'])
        if set_by_hand:
            note += '; %s set by hand' % _plural(set_by_hand, 'match', 'matches')
        codes = _question_codes(p, qc, q['id'])
        inner = ('<p class="note">%s%s.</p>%s<div class="answers">%s</div>'
                 % (esc(q['topic'] + '. ') if q.get('topic') else '', esc(note),
                    '<p>Codes in the answers: ' + ' '.join(_chip(p, c, k) for c, k in codes) + '</p>' if codes else '',
                    ''.join(cards)))
        sections.append((q['id'], M.num_str(q['n']) + '. ' + q['text'], inner))
    nav = ''.join('<a href="#%s">%s</a>' % (esc(sid), 'Coverage' if sid == 'coverage' else 'Q' + esc(sid[1:]))
                  for sid, _, _ in sections)
    body = ''.join('<section class="panel" id="%s" aria-labelledby="%s-h"><h2 id="%s-h">%s</h2>%s</section>'
                   % (esc(sid), esc(sid), esc(sid), esc(title), inner) for sid, title, inner in sections)
    every = sum(1 for x in cov['questions'] if x['asked'] == n)
    lead = ('<div class="stats"><div class="stat"><b>%s</b><span>guide questions</span></div><div class="stat"><b>%s</b>'
            '<span>asked in every interview</span></div><div class="stat"><b>%s</b><span>questions unasked across the '
            'interviews</span></div></div>' % (M.num_str(len(cov['questions'])), M.num_str(every),
                                                M.locale_int(sum(n - x['asked'] for x in cov['questions']))))
    return _page(p['name'] + ': question by question', 'question by question', p, anon, _made(today), lead, nav, body,
                 'Made with the In their words companion. A question counts as asked when an interviewer turn matches its '
                 'wording closely enough, or when the match was set by hand in the app; check the gaps before you write '
                 'about them.')


def build_report(p, today=None):
    """The report as one HTML string."""
    anon = bool(p['settings'].get('anonymise'))
    prog = M.progress(p)
    ag = M.agreement(p) if p.get('second') else None
    fnd = M.findings(p)
    made = _made(today)
    sections = [('method', 'Method', '<p>%s</p>' % esc(M.methods_paragraph(p) or 'No transcripts yet.')),
                ('themes', 'Theme strength', _theme_strength(p, fnd)),
                ('evidence', 'Themes and evidence', _evidence(p, fnd)),
                ('matrix', 'Framework matrix', _matrix(p, anon)),
                ('codebook', 'Codebook', _codebook(p)),
                ('saturation', 'Saturation', _saturation(p)),
                ('checks', 'Interview checks', _checks(p, anon))]
    if p.get('guide') and p['transcripts']:
        sections.append(('questions', 'Questions', _questions(p)))
    if p.get('second'):
        sections.append(('second', 'Quote check and agreement', _second(p, ag)))
    nav = ''.join('<a href="#%s">%s</a>' % (sid, esc(title)) for sid, title, _ in sections)
    body = ''.join('<section class="panel" id="%s" aria-labelledby="%s-h"><h2 id="%s-h">%s</h2>%s</section>'
                   % (sid, sid, sid, esc(title), inner) for sid, title, inner in sections)
    return _page(p['name'] + ': report', 'report for supervision', p, anon, made, _stats(p, prog, ag), nav, body,
                 'Made with the In their words companion. Counts are of coded excerpts and participants, not a measure '
                 'of importance; read them alongside the quotes.')
