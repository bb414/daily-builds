"""Posters printed across several sheets (a port of app/src/model/05-poster.js)."""

import math

from .booklet import line, pct, place_item, plural, rect, text
from .units import (POSTER_SIZES, compose, display_matrix, fit_page, js_floor, js_num, js_number, js_or, js_round,
                    known_paper, math_round, mm_to_pt, multiply, paper_label, pt_to_mm, round_matrix, scale_by,
                    sheet_size, shown_size, translate, truthy)

POSTER_DEFAULTS = {
    'page': 0, 'size': 'A2', 'widthMm': 0, 'paper': 'A4', 'orientation': 'auto',
    'overlap': 10, 'edge': 5, 'marks': True, 'labels': True, 'key': True,
}


class PlanError(ValueError):
    """Settings that cannot be laid out at all, explained in plain words."""


def tile_name(r, c):
    letters = ''
    x = r
    while True:
        letters = chr(65 + (x % 26)) + letters
        x = x // 26 - 1
        if x < 0:
            break
    return letters + js_num(c + 1)


def tile_count(length, printable, overlap):
    """How many sheets across and down for a finished size, with overlaps."""
    if length <= printable + 0.01:
        return 1
    return math.ceil((length - overlap) / (printable - overlap) - 1e-9)


def poster_size(page, s):
    shown = shown_size(page)
    if js_number(s['widthMm']) > 0:
        k = mm_to_pt(js_number(s['widthMm'])) / shown['w']
        return {'k': k, 'w': shown['w'] * k, 'h': shown['h'] * k, 'shown': shown}
    sw, sh = POSTER_SIZES.get(s['size'], POSTER_SIZES['A2']) if isinstance(s['size'], str) else POSTER_SIZES['A2']
    if shown['w'] > shown['h']:
        sw, sh = sh, sw
    k = min(sw / shown['w'], sh / shown['h'])
    return {'k': k, 'w': shown['w'] * k, 'h': shown['h'] * k, 'shown': shown}


def _orientations(s):
    if s['orientation'] == 'portrait':
        return [False]
    if s['orientation'] == 'landscape':
        return [True]
    return [False, True]


def _best_sheets(s, orientations, size, e, o, least):
    """The way round that needs fewest sheets, ignoring any whose printable part is not
    bigger than least."""
    best = None
    for landscape in orientations:
        sz = sheet_size(s['paper'], landscape)
        W, H = sz['w'], sz['h']
        pw = W - 2 * e
        ph = H - 2 * e
        if pw <= least or ph <= least:
            continue
        cols = tile_count(size['w'], pw, o)
        rows = tile_count(size['h'], ph, o)
        if not best or cols * rows < best['cols'] * best['rows']:
            best = {'landscape': landscape, 'W': W, 'H': H, 'pw': pw, 'ph': ph, 'cols': cols, 'rows': rows}
    return best


def poster_plan(pages, settings=None):
    s = {**POSTER_DEFAULTS, **(settings or {})}
    if not known_paper(s['paper']):
        s['paper'] = 'A4'
    decisions = []
    warnings = []
    real = [p for p in pages if p.get('kind') != 'blank']
    idx = max(0, min(len(pages) - 1, js_floor(js_or(js_number(s['page']), 0))))
    if idx < len(pages) and pages[idx].get('kind') == 'blank' and real:
        idx = next(i for i, p in enumerate(pages) if p.get('kind') != 'blank')
    page = pages[idx]
    size = poster_size(page, s)
    e = mm_to_pt(max(0, js_or(js_number(s['edge']), 0)))
    o = mm_to_pt(max(0, js_or(js_number(s['overlap']), 0)))
    orientations = _orientations(s)
    best = _best_sheets(s, orientations, size, e, o, o)
    if best is None:
        # the overlap leaves no room on the sheet: print without one rather than fail
        warnings.append({'level': 'look', 'code': 'overlap-too-big', 'text': 'An overlap of ' + js_num(math_round(pt_to_mm(o))) +
                         ' mm leaves no room on the sheet, so the sheets are printed edge to edge with no overlap.'})
        o = 0
        best = _best_sheets(s, orientations, size, e, o, 1)
    if best is None:
        raise PlanError("The printer's blank edge is bigger than the paper.")
    # a poster only a little bigger than the printable part of one sheet is shrunk to fit it
    if best['cols'] * best['rows'] > 1:
        one = None
        for ls in orientations:
            sz = sheet_size(s['paper'], ls)
            k1 = min((sz['w'] - 2 * e) / size['w'], (sz['h'] - 2 * e) / size['h'])
            if k1 >= 0.94 and (not one or k1 > one['k1']):
                one = {'ls': ls, 'k1': k1}
        if one:
            decisions.append({'code': 'shrunk-to-one', 'text': 'At full size it would just miss one sheet, so it is printed at ' + pct(one['k1']) + ' to fit on one with nothing to glue.'})
            size['k'] *= one['k1']
            size['w'] *= one['k1']
            size['h'] *= one['k1']
            sz = sheet_size(s['paper'], one['ls'])
            best.update({'landscape': one['ls'], 'W': sz['w'], 'H': sz['h'], 'pw': sz['w'] - 2 * e, 'ph': sz['h'] - 2 * e, 'cols': 1, 'rows': 1})
    return poster_sheets(page, idx, s, size, best, e, o, real, decisions, warnings)


def poster_sheets(page, idx, s, size, best, e, o, real, decisions, warnings):
    landscape, W, H, pw, ph, cols, rows = (best[k] for k in ('landscape', 'W', 'H', 'pw', 'ph', 'cols', 'rows'))
    sides = []
    sheet_no = 0
    tiles = rows * cols
    wide_mm = js_num(math_round(pt_to_mm(size['w'])))
    high_mm = js_num(math_round(pt_to_mm(size['h'])))
    if truthy(s['key']) and tiles > 1:
        sheet_no += 1
        key_marks = []
        kx = mm_to_pt(15)
        ky = mm_to_pt(70)
        area = [kx, ky, W - 2 * kx, H - ky - mm_to_pt(40)]
        fit = fit_page(page, area, {'turn': 'never', 'fit': 'fit'})
        kscale = fit['scale'] / size['k']  # sheet points per poster point
        px, py = fit['placed'][0], fit['placed'][1]
        tiles_w = cols * pw - (cols - 1) * o
        tiles_h = rows * ph - (rows - 1) * o
        # tile outlines over the miniature
        for r in range(rows):
            for c in range(cols):
                x0 = c * (pw - o)
                y_top = r * (ph - o)
                rw = min(pw, size['w'] - x0)
                rh = min(ph, size['h'] - y_top)
                bx = px + x0 * kscale
                by = py + (size['h'] - y_top - rh) * kscale
                key_marks.append(rect(bx, by, rw * kscale, rh * kscale, {'c': 'm', 'w': 0.8}))
                key_marks.append(text(bx + (rw * kscale) / 2, by + (rh * kscale) / 2 - 5, 14, tile_name(r, c), {'a': 'center', 'c': 'm', 'b': True}))
        key_marks.append(text(kx, H - mm_to_pt(20), 16, 'Poster key', {'b': True}))
        key_marks.append(text(kx, H - mm_to_pt(27), 10, plural(rows, 'row') + ' of ' + plural(cols, 'sheet') + ', ' + wide_mm + ' x ' + high_mm + ' mm when put together.', {'c': 'g'}))
        key_steps = [
            '1  Trim each sheet along its dashed line (left and top edges only; the first column and top row keep theirs).',
            '2  Lay the sheets out by their letters and numbers, as above.',
            '3  Slide each trimmed edge over its neighbour until the pictures meet, then tape it from the back.',
        ]
        for i, t in enumerate(key_steps):
            key_marks.append(text(kx, mm_to_pt(55) - i * mm_to_pt(7), 9.5, t))
        if tiles_w < size['w'] - 0.5 or tiles_h < size['h'] - 0.5:
            key_marks.append(text(kx, mm_to_pt(28), 8, 'Some of the poster falls outside the sheets.', {'c': 'm'}))
        key_item = place_item(idx, page, area, {'turn': 'never', 'fit': 'fit'})
        key_item['key'] = True
        sides.append({'sheet': sheet_no, 'section': 1, 'face': 'front', 'part': 'key', 'title': 'Key sheet', 'items': [key_item], 'marks': key_marks})
    for r in range(rows):
        for c in range(cols):
            sheet_no += 1
            x0 = c * (pw - o)
            y_top = r * (ph - o)
            rw = min(pw, size['w'] - x0)
            rh = min(ph, size['h'] - y_top)
            md = compose(translate(e - x0, H - e - size['h'] + y_top), scale_by(size['k']))
            m = multiply(md, display_matrix(page['w'], page['h'], js_or(page.get('rotate'), 0)))
            clip = [js_round(v, 3) for v in [e, H - e - rh, rw, rh]]
            name = tile_name(r, c)
            item = {'page': idx, 'm': round_matrix(m), 'md': round_matrix(md), 'scale': js_round(size['k'], 4), 'turned': False,
                    'placed': list(clip), 'cell': list(clip), 'clip': list(clip), 'tile': name}
            marks = []
            if truthy(s['marks']):
                dashed = {'c': 'm', 'w': 0.6, 'dash': [4, 3]}
                if c > 0:
                    marks.append(line(e + o, H - e, e + o, H - e - rh, dashed))
                if r > 0:
                    marks.append(line(e, H - e - o, e + rw, H - e - o, dashed))
                # corner ticks where the neighbour's edge will sit
                t = mm_to_pt(3)
                if c < cols - 1:
                    marks.append(line(e + rw - o, H - e, e + rw - o, H - e - t, {'c': 'g'}))
                    marks.append(line(e + rw - o, H - e - rh, e + rw - o, H - e - rh + t, {'c': 'g'}))
                if r < rows - 1:
                    marks.append(line(e, H - e - rh + o, e + t, H - e - rh + o, {'c': 'g'}))
                    marks.append(line(e + rw, H - e - rh + o, e + rw - t, H - e - rh + o, {'c': 'g'}))
            if truthy(s['labels']) and tiles > 1:
                # the label goes in a strip that is cut off or hidden under the next sheet
                lbl = name + '  (row ' + js_num(r + 1) + ', column ' + js_num(c + 1) + ')'
                if c > 0:
                    marks.append(text(e + o / 2 + 3, H - e - mm_to_pt(6), 7, lbl, {'c': 'm', 'r': 270}))
                elif r > 0:
                    marks.append(text(e + mm_to_pt(4), H - e - o / 2 - 2.5, 7, lbl, {'c': 'm'}))
                elif cols > 1:
                    marks.append(text(e + rw - o / 2 + 3, H - e - mm_to_pt(6), 7, lbl, {'c': 'm', 'r': 270}))
                else:
                    marks.append(text(e + mm_to_pt(4), H - e - rh + o / 2 - 2.5, 7, lbl, {'c': 'm'}))
            sides.append({'sheet': sheet_no, 'section': 1, 'face': 'front', 'part': 'tile', 'items': [item], 'marks': marks, 'title': 'Sheet ' + name})
    # resolution of the picture once enlarged
    facts = js_or(page.get('facts'), {})
    dpi = None
    img_px = facts.get('imgPx')
    if truthy(img_px) and js_number(img_px[0]) > 0:
        share = facts['imgShare'] if js_number(facts.get('imgShare')) > 0 else 1
        dpi = img_px[0] / ((size['w'] * share) / 72)
        if dpi < 60:
            warnings.append({'level': 'fix', 'code': 'low-res', 'text': 'The picture is ' + js_num(img_px[0]) + ' pixels wide, which is only about ' + js_num(math_round(dpi)) +
                             ' dots per inch at this size: it will look blocky even from a few steps back. A smaller poster, or a bigger original, will look better.'})
        elif dpi < 110:
            warnings.append({'level': 'look', 'code': 'soft', 'text': 'The picture works out at about ' + js_num(math_round(dpi)) + ' dots per inch at this size: fine from a couple of metres, a little soft up close.'})
        else:
            decisions.append({'code': 'res', 'text': 'The picture has enough detail for this size (about ' + js_num(math_round(dpi)) + ' dots per inch).'})
    elif page.get('kind') == 'pdf':
        decisions.append({'code': 'vector', 'text': 'This page is made of text and shapes, which stay sharp at any size.'})
    label = paper_label(s['paper'])
    way = 'landscape' if landscape else 'portrait'
    decisions.append({'code': 'poster', 'text': 'Page ' + js_num(idx + 1) + ' is enlarged ' + js_num(js_round(size['k'], 2)) + ' times to ' + wide_mm + ' x ' + high_mm + ' mm, on ' +
                      plural(tiles, 'sheet') + ' of ' + label + ' (' + js_num(rows) + ' down, ' + js_num(cols) + ' across, ' + way + ') with ' +
                      js_num(math_round(pt_to_mm(o))) + ' mm overlaps to glue.'})
    if len(real) > 1:
        decisions.append({'code': 'one-page', 'text': 'A poster is made from one page; the other ' + js_num(len(real) - 1) + ' are left out. Choose which page to enlarge if it is not the first.'})
    # a last column or row holding only a thin strip: a slightly smaller poster saves those sheets
    strip_w = size['w'] - ((cols - 1) * (pw - o) + o) if cols > 1 else None
    strip_h = size['h'] - ((rows - 1) * (ph - o) + o) if rows > 1 else None
    k_fit = 1
    if strip_w is not None and strip_w < mm_to_pt(30):
        k_fit = min(k_fit, ((cols - 1) * (pw - o) + o) / size['w'])
    if strip_h is not None and strip_h < mm_to_pt(30):
        k_fit = min(k_fit, ((rows - 1) * (ph - o) + o) / size['h'])
    if k_fit < 1 and k_fit >= 0.85:
        nw = size['w'] * k_fit * 0.999
        nh = size['h'] * k_fit * 0.999
        fewer = tile_count(nw, pw, o) * tile_count(nh, ph, o)
        thin = strip_w if strip_w is not None and strip_w < mm_to_pt(30) else strip_h
        if fewer < tiles:
            warnings.append({'level': 'note', 'code': 'sliver', 'text': 'The last ' + ('column' if thin == strip_w else 'row') + ' of sheets carries only a ' +
                             js_num(math_round(pt_to_mm(thin))) + ' mm strip. A poster ' + js_num(math.ceil((1 - k_fit) * 100)) + '% smaller (' +
                             js_num(math.floor(pt_to_mm(nw))) + ' mm wide) would need ' + js_num(fewer) + ' sheets instead of ' + js_num(tiles) + '.'})
    if tiles > 24:
        warnings.append({'level': 'look', 'code': 'many-sheets', 'text': js_num(tiles) + ' sheets is a lot to line up. A3 paper, or a smaller size, would need fewer.'})
    steps = [
        'Print at actual size (100%) on one side only.',
        'Paper: ' + label + ', ' + way + '.',
        'Use the key sheet to lay the sheets out by their labels (A1 is the top left).' if tiles > 1 else 'It fits on one sheet: no trimming needed.',
        'Trim along each dashed magenta line, slide that edge over its neighbour until the picture lines up, and tape it from the back.' if tiles > 1 else '',
    ]
    return {
        'job': 'poster', 'settings': s, 'sheet': {'w': js_round(W, 2), 'h': js_round(H, 2), 'paper': s['paper'], 'landscape': landscape},
        'flip': None, 'duplex': False, 'sides': sides, 'decisions': decisions, 'warnings': warnings, 'steps': [t for t in steps if t],
        'counts': {'pages': 1, 'sheets': len(sides), 'tiles': tiles, 'rows': rows, 'cols': cols, 'widthMm': js_round(pt_to_mm(size['w']), 1),
                   'heightMm': js_round(pt_to_mm(size['h']), 1), 'dpi': math_round(dpi) if truthy(dpi) else None},
        'headline': wide_mm + ' x ' + high_mm + ' mm on ' + plural(tiles, 'sheet') + '.',
        'finished': wide_mm + ' x ' + high_mm + ' mm',
    }
