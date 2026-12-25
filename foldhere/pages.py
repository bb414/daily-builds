"""The pages that came in (a port of app/src/model/02-pages.js).

A file, as read by the app (pdf-lib and pdf.js) or by this companion (pypdf):
  {name, kind: 'pdf' | 'image', pages: [{media, crop, trim, bleed, rotate, facts}]}
Boxes are [x0, y0, x1, y1] in points or None. facts are optional measurements:
  blank (bool), ink ([l, b, r, t] fractions of the shown page that hold anything),
  body and smallest (text sizes in points), imgPx ([w, h] of the largest picture) and
  imgShare (the share of the shown page's width that picture covers).
"""

import re

import math

from .units import js_num, js_number, js_or, js_string, math_round, name_size, norm_turn, num, plural, shown_size, truthy


def box_size(b):
    return [b[2] - b[0], b[3] - b[1]]


def norm_box(b):
    if not b or len(b) != 4:
        return None
    x0 = min(b[0], b[2])
    x1 = max(b[0], b[2])
    y0 = min(b[1], b[3])
    y1 = max(b[1], b[3])
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return [x0, y0, x1, y1]


def intersect(a, b):
    r = [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]
    return r if (r[2] - r[0] >= 1 and r[3] - r[1] >= 1) else None


def choose_box(p, use_trim=None):
    """Which part of a page to print. Viewers show the crop box; a file exported "with bleed
    and crop marks" also says where it will be trimmed, and that is the page the reader
    should get."""
    media = norm_box(p.get('media')) or [0, 0, 595.28, 841.89]
    box = media
    why = 'media'
    crop = norm_box(p.get('crop'))
    if crop:
        c = intersect(crop, media)
        if c:
            box = c
            why = 'crop'
    trim = norm_box(p.get('trim'))
    if use_trim is not False and trim:
        t = intersect(trim, box)
        if t and ((box[2] - box[0]) - (t[2] - t[0]) > 2 or (box[3] - box[1]) - (t[3] - t[1]) > 2):
            box = t
            why = 'trim'
    return {'box': box, 'why': why}


def looks_like_spreads(pages, name):
    """Was this file exported as spreads (two pages side by side on one wide page)?
    The tell: a single cover, then wide pages exactly twice its width, then maybe a single back."""
    if not pages or len(pages) < 2:
        return False
    # only pages stored the right way up (or upside down) can be cut down the middle
    if any(math.fmod(num(js_or(p.get('rotate'), 0)), 180) != 0 for p in pages):
        return False
    shown = []
    for p in pages:
        w, h = box_size(p['box'])
        r = norm_turn(js_or(p.get('rotate'), 0))
        shown.append([h, w] if r in (90, 270) else [w, h])
    w0, h0 = shown[0]
    n = len(shown)

    def is_spread(s):
        return abs(s[0] - 2 * w0) <= 0.02 * 2 * w0 and abs(s[1] - h0) <= 0.02 * h0

    if w0 < h0 and n >= 3:
        middle = all(is_spread(shown[i]) for i in range(1, n - 1))
        last = shown[n - 1]
        last_ok = is_spread(last) or (abs(last[0] - w0) <= 0.02 * w0 and abs(last[1] - h0) <= 0.02 * h0)
        if middle and last_ok:
            return True
    if re.search('spread', name if isinstance(name, str) else js_string(js_or(name, '')), re.I) and all(s[0] > s[1] * 1.2 for s in shown):
        return True
    return False


def split_spread(page):
    """Split a wide page into its left and right halves (rotation 0 or 180 only; a half turn
    swaps which half comes first)."""
    x0, y0, x1, y1 = page['box']
    mid = (x0 + x1) / 2
    left = [x0, y0, mid, y1]
    right = [mid, y0, x1, y1]
    r = norm_turn(js_or(page.get('rotate'), 0))
    halves = [right, left] if r == 180 else [left, right]
    out = []
    for i, box in enumerate(halves):
        facts = dict(js_or(page.get('facts'), {}))
        facts.update({'ink': None, 'blank': None})
        out.append({**page, 'id': page['id'] + (':L' if i == 0 else ':R'), 'half': i, 'box': box,
                    'w': box[2] - box[0], 'h': box[3] - box[1], 'facts': facts})
    return out


def page_list(files, opts=None):
    """Make the list of pages in reading order, with the decisions made on the way.
      useTrim (default true), split ('auto' | 'yes' | 'no'), dropBlank (false)"""
    opts = opts or {}
    pages = []
    decisions = []
    for f, file in enumerate(files or []):
        if not truthy(file) or not file.get('pages'):
            continue
        own = []
        for i, p in enumerate(file['pages']):
            chosen = choose_box(p, opts.get('useTrim'))
            box = chosen['box']
            own.append({
                'id': str(f) + ':' + str(i), 'file': f, 'index': i, 'half': None,
                'kind': 'image' if file.get('kind') == 'image' else 'pdf',
                'box': box, 'w': box[2] - box[0], 'h': box[3] - box[1], 'rotate': norm_turn(js_or(p.get('rotate'), 0)),
                'boxWhy': chosen['why'], 'facts': js_or(p.get('facts'), {}), 'name': file.get('name'),
            })
        name = js_string(file.get('name')) if 'name' in file else 'undefined'
        trimmed = len([p for p in own if p['boxWhy'] == 'trim'])
        if trimmed:
            decisions.append({'code': 'trim', 'file': f, 'text': name + ' was saved with bleed and crop marks, so ' +
                              ('every page' if trimmed == len(own) else js_num(trimmed) + ' pages') +
                              ' will be printed at the trimmed size the designer marked.'})
        spreads = looks_like_spreads(own, file.get('name'))
        split = opts.get('split') == 'yes' or (opts.get('split') != 'no' and spreads)
        if spreads:
            decisions.append({'code': 'spreads-split' if split else 'spreads-kept', 'file': f, 'text': (
                name + ' was saved as spreads (two pages side by side). Each spread has been cut back into its two pages so they can be put in booklet order.'
                if split else name + ' looks like it was saved as spreads, but they have been kept whole as you asked.')})
        for p in own:
            wide = p['w'] > p['h'] * 1.2
            if split and wide and p['rotate'] in (0, 180):
                pages.extend(split_spread(p))
            else:
                pages.append(p)
    if truthy(opts.get('dropBlank')):
        keep = [p for p in pages if not (truthy(p.get('facts')) and truthy(p['facts'].get('blank')))]
        if len(keep) != len(pages) and keep:
            dropped = len(pages) - len(keep)
            decisions.append({'code': 'blank-dropped', 'text': plural(dropped, 'blank page') + ' in your files ' + ('was' if dropped == 1 else 'were') + ' left out.'})
            return {'pages': keep, 'decisions': decisions}
    return {'pages': pages, 'decisions': decisions}


def is_blank_id(pid):
    s = pid if isinstance(pid, str) else js_string(pid)
    return s == 'blank' or s.startswith('blank')


def apply_order(pages, order, turns=None):
    """Put the pages in the order the person chose. order is a list of page ids, or 'blank'
    for an inserted blank page; turns maps page id to an extra clockwise turn in degrees."""
    if not truthy(order):
        order = [p['id'] for p in pages]
    by_id = {p['id']: p for p in pages}
    out = []
    blanks = 0
    for pid in order:
        if is_blank_id(pid):
            like = out[-1] if out else (pages[0] if pages else None)
            w = shown_size(like)['w'] if like else 595.28
            h = shown_size(like)['h'] if like else 841.89
            blanks += 1
            out.append({'id': 'blank-' + js_num(blanks) if pid == 'blank' else pid, 'kind': 'blank', 'file': -1, 'index': -1,
                        'half': None, 'box': [0, 0, w, h], 'w': w, 'h': h, 'rotate': 0, 'facts': {'blank': True}, 'name': ''})
            continue
        key = pid if isinstance(pid, str) else js_string(pid)
        p = by_id.get(key)
        if not p:
            continue
        given = turns.get(key) if isinstance(turns, dict) else None
        extra = js_or(js_number(given), 0) if truthy(given) else 0
        if truthy(extra):
            out.append({**p, 'rotate': ((p['rotate'] + extra) % 360 + 360) % 360})
        else:
            out.append(p)
    return out


def typical_size(pages):
    """The most common shown size among the pages, which decides the layout."""
    counts = {}
    best = None
    best_n = 0
    for p in pages:
        if p.get('kind') == 'blank':
            continue
        s = shown_size(p)
        key = js_num(math_round(s['w'])) + 'x' + js_num(math_round(s['h']))
        counts[key] = counts.get(key, 0) + 1
        if counts[key] > best_n:
            best_n = counts[key]
            best = s
    return best or (shown_size(pages[0]) if pages else {'w': 595.28, 'h': 841.89})


def describe_pages(pages):
    """Short description of a page list: "14 pages, A4 portrait (one A4 landscape)"."""
    real = [p for p in pages if p.get('kind') != 'blank']
    names = {}
    for p in real:
        s = shown_size(p)
        n = name_size(s['w'], s['h'])
        names[n] = names.get(n, 0) + 1
    keys = sorted(names, key=lambda k: -names[k])
    text = js_num(len(real)) + (' page' if len(real) == 1 else ' pages')
    if keys:
        text += ', ' + keys[0]
        rest = [('one ' if names[k] == 1 else js_num(names[k]) + ' ') + k for k in keys[1:]]
        if rest:
            text += ' (' + ', '.join(rest) + ')'
    return text
