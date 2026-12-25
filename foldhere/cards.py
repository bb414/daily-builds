"""Cards, tickets and flyers to cut out (a port of app/src/model/06-cards.js)."""

import math

from .booklet import blank_item, line, pct, place_item, plural, rect, text
from .pages import typical_size
from .units import (CARD_SIZES, js_floor, js_num, js_number, js_or, js_round, known_paper, math_round, mm_to_pt,
                    paper_label, pt_to_mm, sheet_size, truthy, apply_to, shown_size)

CARD_DEFAULTS = {
    'paper': 'A4', 'size': 'auto', 'widthMm': 0, 'heightMm': 0, 'backs': 'auto', 'mode': 'auto', 'copies': 1,
    'gap': 0, 'marks': True, 'edge': 5, 'cutStack': False,
    'numbered': False, 'numberFrom': 1, 'numberCount': 0, 'numberDigits': 3, 'numberPrefix': 'No. ', 'numberAt': 'bottom-right', 'numberSize': 11,
    'numberPanel': True,
}
NUMBER_PLACES = ['bottom-right', 'bottom-left', 'top-right', 'top-left', 'both-ends']


def ticket_number(n, s):
    """A ticket number as printed: 'No. 007'."""
    digits = max(0, min(8, js_floor(js_or(js_number(s['numberDigits']), 0))))
    t = js_num(n)
    while len(t) < digits:
        t = '0' + t
    return str(s['numberPrefix'] if truthy(s['numberPrefix']) else '') + t


# Roughly how wide a number prints in Helvetica Bold (for the white panel behind it).
BOLD_WIDTHS = {' ': 278, '.': 278, ',': 278, '-': 333, '#': 556, ':': 333, '/': 278, 'N': 722, 'o': 611}


def number_width(string, size):
    w = 0
    for ch in string:
        w += 556 if ch.isdigit() and ch.isascii() else BOLD_WIDTHS.get(ch, 667)
    return (w * size) / 1000


def number_panel(px, py, width, size, align, turned):
    """The white panel behind a number, on the sheet, for upright or quarter-turned text."""
    pad = mm_to_pt(1)
    along0 = -width if align == 'right' else 0
    if not turned:
        return rect(px + along0 - pad, py - size * 0.22 - pad, width + 2 * pad, size * 0.95 + 2 * pad, {'c': 'g', 'w': 0.3, 'fill': 'w'})
    return rect(px - size * 0.73 - pad, py + along0 - pad, size * 0.95 + 2 * pad, width + 2 * pad, {'c': 'g', 'w': 0.3, 'fill': 'w'})


def _invert(m):
    det = m[0] * m[3] - m[1] * m[2]
    return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det]


def number_anchors(page, it, s, inset_mm=3):
    """Where a number goes: a corner (or both ends) of the ticket's whole slot, the way up the
    design reads, inset far enough to miss the printer's blank edge. Points are in the
    design's own (shown page) coordinates, so they turn with a turned design."""
    inv = _invert(it['md'])
    cx, cy, cw, ch = it['cell']
    corners = [apply_to(inv, x, y) for x, y in ((cx, cy), (cx + cw, cy), (cx, cy + ch), (cx + cw, cy + ch))]
    x0 = min(c[0] for c in corners)
    x1 = max(c[0] for c in corners)
    y0 = min(c[1] for c in corners)
    y1 = max(c[1] for c in corners)
    inset = mm_to_pt(js_or(inset_mm, 3)) / it['scale']
    size = js_or(js_number(s['numberSize']), 11) / it['scale']
    top = y1 - inset - size * 0.75
    at = s['numberAt'] if s['numberAt'] in NUMBER_PLACES else 'bottom-right'
    if at == 'both-ends':
        return [[x0 + inset, y0 + inset, 'left'], [x1 - inset, y0 + inset, 'right']]
    x = x1 - inset if 'right' in at else x0 + inset
    y = top if 'top' in at else y0 + inset
    return [[x, y, 'right' if 'right' in at else 'left']]


def card_size(pages, s):
    typical = typical_size(pages)
    tmm = {'w': pt_to_mm(typical['w']), 'h': pt_to_mm(typical['h'])}
    if js_number(s['widthMm']) > 0 and js_number(s['heightMm']) > 0:
        w, h, why = js_number(s['widthMm']), js_number(s['heightMm']), 'custom'
    elif s['size'] == 'page' or (s['size'] == 'auto' and max(tmm['w'], tmm['h']) <= 160):
        w, h, why = tmm['w'], tmm['h'], 'page'
    else:
        key = 'A6' if s['size'] == 'auto' else s['size']
        preset = (CARD_SIZES.get(key) if isinstance(key, str) else None) or CARD_SIZES['A6']
        w, h, why = preset['w'], preset['h'], key
        # keep the card the same way round as the page
        if (w > h) != (tmm['w'] > tmm['h']) and abs(w - h) > 0.5:
            w, h = h, w
    return {'w': mm_to_pt(w), 'h': mm_to_pt(h), 'why': why}


def card_grid(cw, ch, s):
    """The most cards of this size that fit on a sheet, trying both ways round."""
    e = mm_to_pt(max(0, js_or(js_number(s['edge']), 0)))
    mark_space = mm_to_pt(5) if truthy(s['marks']) else 0
    gap = mm_to_pt(max(0, js_or(js_number(s['gap']), 0)))
    best = None
    for landscape in (False, True):
        sz = sheet_size(s['paper'], landscape)
        W, H = sz['w'], sz['h']
        uw = W - 2 * e - 2 * mark_space
        uh = H - 2 * e - 2 * mark_space
        for turn in (False, True):
            w = ch if turn else cw
            h = cw if turn else ch
            cols = max(0, math.floor((uw + gap) / (w + gap) + 1e-9))
            rows = max(0, math.floor((uh + gap) / (h + gap) + 1e-9))
            count = cols * rows
            if not best or count > best['count'] or (count == best['count'] and count > 0 and not turn and best['turn']):
                best = {'landscape': landscape, 'turn': turn, 'W': W, 'H': H, 'w': w, 'h': h, 'cols': cols, 'rows': rows, 'count': count, 'gap': gap, 'flush': False}
            # cards that divide the sheet exactly (A6, A5, A7 or DL on A4) use the whole sheet: the cuts
            # run through the middle and the printer's blank edge falls in each card's outer margin
            if gap == 0:
                fc = math_round(W / w)
                fr = math_round(H / h)
                if (fc >= 1 and fr >= 1 and abs(fc * w - W) <= mm_to_pt(1.5) and abs(fr * h - H) <= mm_to_pt(1.5) and
                        (fc * fr > best['count'] or not best['flush'] or (fc * fr == best['count'] and not turn and best['turn']))):
                    best = {'landscape': landscape, 'turn': turn, 'W': W, 'H': H, 'w': w, 'h': h, 'cols': fc, 'rows': fr, 'count': fc * fr, 'gap': 0, 'flush': True}
    return best


def _ink_near_edge(pages, real, margin):
    for i in real:
        ink = js_or(pages[i].get('facts'), {}).get('ink')
        if truthy(ink) and (ink[0] < margin or ink[1] < margin or ink[2] > 1 - margin or ink[3] > 1 - margin):
            return True
    return False


def cards_plan(pages, settings=None):
    s = {**CARD_DEFAULTS, **(settings or {})}
    if not known_paper(s['paper']):
        s['paper'] = 'A4'
    decisions = []
    warnings = []
    real = [i for i, p in enumerate(pages) if p.get('kind') != 'blank']
    size = card_size(pages, s)
    grid = card_grid(size['w'], size['h'], s)
    shrunk = False
    label = paper_label(s['paper'])
    edge_mm = max(0, js_or(js_number(s['edge']), 0))
    if grid['count'] == 0:
        # too big for the paper: one to a sheet, shrunk to fit
        sz = sheet_size(s['paper'], size['w'] > size['h'])
        W, H = sz['w'], sz['h']
        e = mm_to_pt(edge_mm) + (mm_to_pt(5) if truthy(s['marks']) else 0)
        k = min((W - 2 * e) / size['w'], (H - 2 * e) / size['h'])
        grid = {'landscape': size['w'] > size['h'], 'turn': False, 'W': W, 'H': H, 'w': size['w'] * k, 'h': size['h'] * k,
                'cols': 1, 'rows': 1, 'count': 1, 'gap': 0}
        shrunk = True
        warnings.append({'level': 'look', 'code': 'card-too-big', 'text': 'A card this size does not fit on ' + label + ', so it is printed one to a sheet at ' + pct(k) + '.'})
    W, H, w, h, cols, rows, count, gap = (grid[k] for k in ('W', 'H', 'w', 'h', 'cols', 'rows', 'count', 'gap'))
    flush = grid.get('flush')
    backs = ('pairs' if len(real) == 2 else 'none') if s['backs'] == 'auto' else s['backs']
    designs = []
    if backs == 'pairs':
        for i in range(0, len(real), 2):
            designs.append({'front': real[i], 'back': real[i + 1] if i + 1 < len(real) else -1})
    else:
        designs = [{'front': i, 'back': -1} for i in real]
    numbered = truthy(s['numbered'])
    mode = 'sequence' if numbered else (('repeat' if len(designs) == 1 else 'sequence') if s['mode'] == 'auto' else s['mode'])
    copies = max(1, js_floor(js_or(js_number(s['copies']), 1)))
    first = js_floor(js_or(js_number(s['numberFrom']), 0))
    grid_w = cols * w + (cols - 1) * gap
    grid_h = rows * h + (rows - 1) * gap
    x0 = (W - grid_w) / 2
    y0 = (H - grid_h) / 2

    def cell_at(r, c):
        return [x0 + c * (w + gap), y0 + grid_h - (r + 1) * h - r * gap, w, h]

    # sheets: each is a list of design indices by cell (or -1 for empty)
    sheets = []
    numbers = []
    if numbered:
        # numbered tickets: one slot per ticket, designs taken in turn
        total = min(5000, js_floor(js_number(s['numberCount']))) if js_number(s['numberCount']) > 0 else count * copies
        S = max(1, math.ceil(total / count))
        sheets = [[-1] * count for _ in range(S)]
        numbers = [[None] * count for _ in range(S)]
        for i in range(total):
            si = i % S if truthy(s['cutStack']) else i // count
            ci = i // S if truthy(s['cutStack']) else i % count
            sheets[si][ci] = i % len(designs)
            numbers[si][ci] = first + i
    elif mode == 'repeat':
        for di in range(len(designs)):
            for _ in range(copies):
                sheets.append([di] * count)
    else:
        slots = [di for di in range(len(designs)) for _ in range(copies)]
        S = max(1, math.ceil(len(slots) / count))
        sheets = [[-1] * count for _ in range(S)]
        for i, di in enumerate(slots):
            if truthy(s['cutStack']):
                sheets[i % S][i // S] = di
            else:
                sheets[i // count][i % count] = di
    two_sided = any(d['back'] >= 0 for d in designs)
    sides = []
    cut_marks = []
    if truthy(s['marks']) and truthy(flush):
        e = mm_to_pt(edge_mm)
        ln = mm_to_pt(4)
        for c in range(1, cols):
            x = x0 + c * w
            cut_marks.append(line(x, H - e, x, H - e - ln, {'w': 0.3}))
            cut_marks.append(line(x, e, x, e + ln, {'w': 0.3}))
        for r in range(1, rows):
            y = y0 + r * h
            cut_marks.append(line(e, y, e + ln, y, {'w': 0.3}))
            cut_marks.append(line(W - e, y, W - e - ln, y, {'w': 0.3}))
    elif truthy(s['marks']):
        ln = mm_to_pt(4)
        off = mm_to_pt(1)
        xs = []
        ys = []
        for c in range(cols):
            cx = cell_at(0, c)[0]
            xs.extend([cx, cx + w])
        for r in range(rows):
            cy = cell_at(r, 0)[1]
            ys.extend([cy, cy + h])
        ux = []
        for x in xs:
            if not any(abs(v - x) < 0.01 for v in ux):
                ux.append(x)
        uy = []
        for y in ys:
            if not any(abs(v - y) < 0.01 for v in uy):
                uy.append(y)
        for x in ux:
            cut_marks.append(line(x, y0 + grid_h + off, x, y0 + grid_h + off + ln, {'w': 0.3}))
            cut_marks.append(line(x, y0 - off, x, y0 - off - ln, {'w': 0.3}))
        for y in uy:
            cut_marks.append(line(x0 - off, y, x0 - off - ln, y, {'w': 0.3}))
            cut_marks.append(line(x0 + grid_w + off, y, x0 + grid_w + off + ln, y, {'w': 0.3}))
    for si, cells in enumerate(sheets):
        front = {'sheet': si + 1, 'section': 1, 'face': 'front', 'part': 'all', 'items': [], 'marks': list(cut_marks),
                 'title': 'Sheet ' + js_num(si + 1) + (', front' if two_sided else '')}
        back = {'sheet': si + 1, 'section': 1, 'face': 'back', 'part': 'all', 'items': [], 'marks': [], 'title': 'Sheet ' + js_num(si + 1) + ', back'}
        for i, di in enumerate(cells):
            r = i // cols
            c = i % cols
            cell = cell_at(r, c)
            if di < 0:
                front['items'].append(blank_item(cell, {'empty': True}))
                continue
            d = designs[di]
            it = place_item(d['front'], pages[d['front']], cell, {'turn': 'auto', 'fit': 'fit'}, {'num': d['front'] + 1})
            front['items'].append(it)
            if numbered and numbers[si][i] is not None:
                it['ticket'] = numbers[si][i]
                # on sheets filled edge to edge, keep numbers clear of the printer's blank edge
                inset_mm = max(3, js_or(js_number(s['edge']), 0) + 1.5) if truthy(flush) else 3
                for ax, ay, align in number_anchors(pages[d['front']], it, s, inset_mm):
                    px, py = apply_to(it['md'], ax, ay)
                    nsize = js_or(js_number(s['numberSize']), 11)
                    if truthy(s['numberPanel']):
                        front['marks'].append(number_panel(px, py, number_width(ticket_number(numbers[si][i], s), nsize), nsize, align, it['turned']))
                    front['marks'].append(text(px, py, nsize, ticket_number(numbers[si][i], s), {'a': align, 'r': 90 if it['turned'] else 0, 'b': True}))
                # a ticket and its stub: where the design leaves room at the ends, a dashed line shows where to tear or cut
                if s['numberAt'] == 'both-ends':
                    px, py, pw, ph = it['placed']
                    cx, cy, cw, ch = it['cell']
                    dash = {'c': 'g', 'w': 0.4, 'dash': [2, 2]}
                    if not it['turned'] and px - cx >= mm_to_pt(12):
                        front['marks'].append(line(px, cy, px, cy + ch, dash))
                        front['marks'].append(line(px + pw, cy, px + pw, cy + ch, dash))
                    if it['turned'] and py - cy >= mm_to_pt(12):
                        front['marks'].append(line(cx, py, cx + cw, py, dash))
                        front['marks'].append(line(cx, py + ph, cx + cw, py + ph, dash))
            if two_sided:
                # flipping a sheet like a book page swaps left and right, so backs sit in mirrored columns
                bcell = cell_at(r, cols - 1 - c)
                if d['back'] >= 0:
                    back['items'].append(place_item(d['back'], pages[d['back']], bcell, {'turn': 'auto', 'fit': 'fit'}, {'num': d['back'] + 1}))
                else:
                    back['items'].append(blank_item(bcell, {'empty': True}))
        sides.append(front)
        if two_sided:
            sides.append(back)
    filled = sum(len([v for v in cells if v >= 0]) for cells in sheets)
    size_text = js_num(math_round(pt_to_mm(w) * 10) / 10) + ' x ' + js_num(math_round(pt_to_mm(h) * 10) / 10) + ' mm'
    if size['why'] == 'page':
        named = 'the size of the page, ' + size_text
    elif size['why'] == 'custom':
        named = size_text
    else:
        preset = CARD_SIZES.get(size['why']) if isinstance(size['why'], str) else None
        named = preset['label'] if preset else size_text
    way = 'landscape' if grid['landscape'] else 'portrait'
    if not shrunk:
        decisions.append({'code': 'card-grid', 'text': js_num(count) + ' cards to a sheet (' + js_num(rows) + ' down, ' + js_num(cols) + ' across on ' + way + ' ' +
                          label + '), each ' + named + (', turned to fit more' if grid['turn'] else '') + '.'})
    if truthy(flush):
        edge_words = js_num(math_round(js_or(js_number(s['edge']), 0)))
        decisions.append({'code': 'flush', 'text': 'These fill the sheet edge to edge, so the cuts run through the middle. The ' + edge_words +
                          " mm the printer leaves blank at the paper's edge falls on the outer edge of the cards round the outside, so keep anything important that far in from a card's edge."})
        if _ink_near_edge(pages, real, mm_to_pt(edge_mm) / max(w, h)):
            warnings.append({'level': 'look', 'code': 'flush-edge', 'text': 'The design has something within ' + edge_words +
                             ' mm of its edge, which the printer may leave off on the outer cards. A gap of 2 mm or more between cards keeps every card whole, at the cost of fewer to a sheet.'})
    if not shrunk and js_number(s['gap']) > 0:
        tight = card_grid(size['w'], size['h'], {**s, 'gap': 0})
        if tight['count'] > count:
            lose = truthy(tight['flush']) and _ink_near_edge(pages, real, mm_to_pt(max(0, js_or(js_number(s['edge']), 0))) / max(tight['w'], tight['h']))
            warnings.append({'level': 'note' if lose else 'look', 'code': 'gap-costs', 'text': 'With no gap between cards, ' + js_num(tight['count']) + ' would fit on each sheet instead of ' +
                             js_num(count) + (', edge to edge' if tight['flush'] else '') +
                             (", but the printer's blank edge would cut into the design of the outer cards." if lose else '.')})
    if two_sided:
        decisions.append({'code': 'backs', 'text': 'Every second page is the back of the card before it. The backs are placed in mirrored columns so they line up when the sheet is turned over.'})
    if mode == 'repeat':
        decisions.append({'code': 'repeat', 'text': 'The card is repeated to fill the sheet.' if len(designs) == 1 else 'Each design fills its own sheet.'})
    elif not numbered:
        room = len(sheets) * count
        decisions.append({'code': 'sequence', 'text': plural(len(designs) * copies, 'card') + ' in order across ' + plural(len(sheets), 'sheet') +
                          (', with ' + js_num(room - filled) + ' spaces left empty' if filled < room else '') + '.'})
    if numbered and filled:
        last = first + filled - 1
        place = ('at both ends of each ticket (the ticket and its stub)' if s['numberAt'] == 'both-ends' else
                 'at the ' + (s['numberAt'] if s['numberAt'] in NUMBER_PLACES else 'bottom-right').replace('-', ' ', 1) + ' of each ticket')
        decisions.append({'code': 'numbered', 'text': 'Numbered ' + ticket_number(first, s) + ' to ' + ticket_number(last, s) + ', ' + place + '.'})
        if not truthy(s['cutStack']) and len(sheets) > 1:
            warnings.append({'level': 'note', 'code': 'number-order', 'text': 'Turn on cut-and-stack order and, once the stack is cut, each pile runs in number order.'})
    if mode == 'sequence' and truthy(s['cutStack']):
        decisions.append({'code': 'cut-stack', 'text': 'Cut-and-stack order: cut the whole pile at once and each stack comes out in order, ready to put one on top of the next.'})
    bleedy = not truthy(flush) and _ink_near_edge(pages, real, 0.004)
    if bleedy and js_number(s['gap']) == 0:
        warnings.append({'level': 'look', 'code': 'bleed-gap', 'text': 'The design has colour right up to its edge. With no gap between cards, a cut a hair off shows a sliver of the next card: a 2 mm gap and trimming each card is safer.'})
    if backs == 'pairs' and len(real) % 2 == 1:
        warnings.append({'level': 'look', 'code': 'odd-backs', 'text': 'There is an odd number of pages, so the last card has no back.'})
    flip = ('short' if grid['landscape'] else 'long') if two_sided else None
    steps = [
        'Print at actual size (100%), not "Fit".',
        'Paper: ' + label + ', ' + way + (', card or heavy paper if your printer takes it.' if two_sided else '.'),
        'Print on both sides and flip on the ' + flip + ' edge. Print the test sheet first: backs only line up if the printer feeds straight.' if two_sided else 'Print on one side.',
        'Cut along the marks at the edges with a guillotine, or a craft knife and metal ruler: all the cuts one way first, then the other.' if truthy(s['marks']) else 'Cut along the card edges.',
    ]
    return {
        'job': 'cards', 'settings': s, 'sheet': {'w': js_round(W, 2), 'h': js_round(H, 2), 'paper': s['paper'], 'landscape': grid['landscape']},
        'flip': flip, 'duplex': two_sided, 'sides': sides, 'decisions': decisions, 'warnings': warnings, 'steps': steps,
        'counts': {'pages': len(real), 'perSheet': count, 'sheets': len(sheets), 'cards': filled, 'rows': rows, 'cols': cols, 'designs': len(designs),
                   'widthMm': js_round(pt_to_mm(w), 1), 'heightMm': js_round(pt_to_mm(h), 1)},
        'headline': (plural(filled, 'numbered ticket') + ' on ' + plural(len(sheets), 'sheet') + '.') if numbered else
                    (js_num(count) + (' card' if count == 1 else ' cards') + ' to a sheet, ' + plural(len(sheets), 'sheet') + '.'),
        'finished': size_text,
    }
