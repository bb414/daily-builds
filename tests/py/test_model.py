"""Unit tests for the planning model: booklets, handouts, posters, cards, parts and job files."""

import math

import pytest

from foldhere import model as M
from foldhere.units import js_num, js_number, js_round, math_round, truthy


def pages(n, w=595.28, h=841.89, facts=None):
    files = [{'name': 'doc.pdf', 'kind': 'pdf', 'pages': [{'media': [0, 0, w, h], 'facts': dict(facts or {})} for _ in range(n)]}]
    return M.page_list(files)['pages']


def nums(side):
    return [it['num'] for it in side['items']]


def real_pages(side):
    return [it['page'] + 1 if it['page'] >= 0 else None for it in side['items']]


# ------------------------------------------------------------------ behaving like the browser

@pytest.mark.parametrize('value, text', [(7.0, '7'), (7, '7'), (10.5, '10.5'), (0.1, '0.1'), (1e-7, '1e-7'), (1.5e-7, '1.5e-7'),
                                         (0.000001, '0.000001'), (1e21, '1e+21'), (1e16, '10000000000000000'), (-2.5, '-2.5'),
                                         (-0.0, '0'), (123456.789, '123456.789'), (True, 'true')])
def test_numbers_print_like_javascript(value, text):
    assert js_num(value) == text


def test_rounding_matches_the_browser():
    assert js_round(2.5, 0) == 3 and js_round(-2.5, 0) == -2
    assert js_round(0.6801, 4) == 0.6801 and js_round(1.0005, 3) == 1.001
    r = js_round(-0.0001, 3)
    assert r == 0 and math.copysign(1, r) == 1
    assert math_round(0.5) == 1 and math_round(-0.5) == 0 and math_round(2.4999) == 2
    assert js_round(math.inf) == math.inf


def test_number_coercion_and_truthiness():
    assert js_number('  12 ') == 12 and js_number('') == 0 and js_number(None) == 0 and js_number(True) == 1
    assert js_number('0x10') == 16 and math.isnan(js_number('12mm')) and js_number([]) == 0
    assert [truthy(v) for v in (0, 0.0, '', None, False, math.nan, [], {}, 'no', -1)] == [False] * 6 + [True] * 4


# ------------------------------------------------------------------ booklets

@pytest.mark.parametrize('n', [4, 8, 12, 16])
def test_booklet_order_for_whole_sheets(n):
    plan = M.plan_job('booklet', pages(n))
    assert plan['counts']['blanks'] == 0 and len(plan['sides']) == n // 2
    for j in range(n // 4):
        front, back = plan['sides'][2 * j], plan['sides'][2 * j + 1]
        assert (front['face'], back['face']) == ('front', 'back') and front['sheet'] == back['sheet'] == j + 1
        assert nums(front) == [n - 2 * j, 2 * j + 1]
        assert nums(back) == [2 * j + 2, n - 2 * j - 1]
        assert real_pages(front) == nums(front)
    assert plan['decisions'][1]['text'] == M.plural(n, 'page') + ' is a multiple of four, so no blank pages are needed.'


def test_booklet_odd_counts_put_blanks_before_the_back_cover():
    plan = M.plan_job('booklet', pages(7))
    assert plan['counts']['bookletPages'] == 8 and plan['counts']['blanks'] == 1
    front1, back1 = plan['sides'][0], plan['sides'][1]
    assert real_pages(front1) == [7, 1]          # the back cover stays the last page
    assert real_pages(back1) == [2, None]        # booklet page 7 is the blank
    assert '7 pages make a 8-page booklet, so a blank page goes before the back cover.' in [d['text'] for d in plan['decisions']]


def test_booklet_pages_sit_against_the_fold():
    plan = M.plan_job('booklet', pages(8))
    W = plan['sheet']['w']
    left, right = plan['sides'][0]['items']
    assert left['placed'][0] + left['placed'][2] == pytest.approx(W / 2, abs=0.002) and right['placed'][0] == pytest.approx(W / 2, abs=0.002)
    assert left['clip'] is None
    actual = M.plan_job('booklet', pages(8, 700, 900), {'fit': 'actual'})
    assert actual['sides'][0]['items'][0]['clip'] == [0, 0, M.js_round(W / 2, 3), 595.28]
    crept = M.plan_job('booklet', pages(8), {'creep': True})
    assert crept['sides'][0]['items'][0]['clip'] is None and crept['sides'][2]['items'][1]['clip'] == [420.945, 0, 420.945, 595.28]
    blank = M.apply_order(pages(3), ['0:0', 'blank', '0:1', '0:2'])
    assert M.plan_job('booklet', blank)['sides'][1]['items'][0]['page'] == -1


@pytest.mark.parametrize('n, where, expected', [
    (5, 'auto', [0, 1, 2, 3, 4, -1, -1, -1]),
    (13, 'auto', list(range(12)) + [-1, -1, -1, 12]),
    (6, 'after-cover', [0, -1, -1, 1, 2, 3, 4, 5]),
    (6, 'end', [0, 1, 2, 3, 4, 5, -1, -1]),
    (1, 'before-back', [0, -1, -1, -1]),
])
def test_booklet_blank_placement(n, where, expected):
    assert M.booklet_sequence(n, where)['seq'] == expected


def test_right_to_left_swaps_each_pair():
    ltr = M.plan_job('booklet', pages(8))
    rtl = M.plan_job('booklet', pages(8), {'rtl': True})
    for a, b in zip(ltr['sides'], rtl['sides']):
        assert nums(b) == nums(a)[::-1]
    assert rtl['decisions'][-1]['code'] == 'rtl'


def test_sections_restart_the_folding_but_not_the_numbers():
    plan = M.plan_job('booklet', pages(16), {'section': 2})
    assert plan['counts']['sections'] == 2 and [s['section'] for s in plan['sides']] == [1, 1, 1, 1, 2, 2, 2, 2]
    assert nums(plan['sides'][0]) == [8, 1] and nums(plan['sides'][4]) == [16, 9]
    assert any(d['code'] == 'sections' for d in plan['decisions'])
    assert plan['steps'][3].startswith('Keep each section together')


def test_thick_booklets_and_creep():
    thick = M.plan_job('booklet', pages(100))
    assert [w['code'] for w in thick['warnings']][:1] == ['thick'] and thick['warnings'][0]['level'] == 'fix'
    assert 'too thick to staple' in thick['steps'][-1]
    creep = M.plan_job('booklet', pages(32), {'creep': True, 'thickness': 0.2})
    inner = creep['sides'][-1]['items'][0]
    assert inner['cell'][0] == js_round(M.mm_to_pt(4) + M.mm_to_pt(0.2) * 7, 3)
    assert 'move up to 1.4 mm' in [d['text'] for d in creep['decisions'] if d['code'] == 'creep'][0]


def test_long_edge_printers_get_backs_turned_round():
    plan = M.plan_job('booklet', pages(8), {'longEdgeOnly': True})
    back = plan['sides'][1]
    assert back['turnedHalf'] and plan['flip'] == 'long' and back['items'][0]['m'][0] < 0
    assert plan['sides'][0].get('turnedHalf') is None


def test_landscape_pages_are_turned_and_mixed_sizes_warned():
    files = [{'name': 'doc.pdf', 'kind': 'pdf', 'pages': [{'media': [0, 0, 595.28, 841.89]}] * 3},
             {'name': 'wide.pdf', 'kind': 'pdf', 'pages': [{'media': [0, 0, 841.89, 595.28]}]}]
    plan = M.plan_job('booklet', M.apply_order(M.page_list(files)['pages'], None))
    turned = [d for d in plan['decisions'] if d['code'] == 'turned']
    assert turned and turned[0]['pages'] == [4]
    small = pages(2) + M.page_list([{'name': 'small.pdf', 'kind': 'pdf', 'pages': [{'media': [0, 0, 300, 300]}] * 2}])['pages']
    assert 'mixed-scale' in [w['code'] for w in M.plan_job('booklet', small)['warnings']]


def test_cover_separate_makes_its_own_part():
    plan = M.plan_job('booklet', pages(12), {'cover': 'separate'})
    parts = M.output_parts(plan)
    assert [p['key'] for p in parts] == ['cover', 'inside'] and parts[0]['sides'] == [0, 1]
    assert [d for d in plan['decisions'] if d['code'] == 'cover'][0]['text'].startswith('The cover sheet (pages 1, 2, 11 and 12)')


# ------------------------------------------------------------------ handouts

@pytest.mark.parametrize('per, rows, cols, landscape', [(6, 3, 2, False), (2, 2, 1, False), (4, 2, 2, True), (9, 3, 3, True), (16, 4, 4, True)])
def test_handout_grid_for_slides(per, rows, cols, landscape):
    # portrait is kept unless landscape prints the slides more than 3% bigger
    plan = M.plan_job('handout', pages(20, 720, 405), {'perSheet': per})
    assert (plan['counts']['rows'], plan['counts']['cols'], plan['sheet']['landscape']) == (rows, cols, landscape)
    assert plan['flip'] == ('short' if landscape else 'long')
    assert plan['headline'] == '20 slides on ' + M.plural(math.ceil(math.ceil(20 / per) / 2), 'sheet') + '.'


def test_handout_choices_for_portrait_pages_and_odd_settings():
    assert M.plan_job('handout', pages(10), {'perSheet': 2})['counts']['cols'] == 2
    odd = M.plan_job('handout', pages(10), {'perSheet': 7})
    assert odd['settings']['perSheet'] == 6
    lined = M.plan_job('handout', pages(10), {'perSheet': 6, 'lines': True})
    assert lined['counts']['perSide'] == 4 and lined['decisions'][0]['code'] == 'lines-limit'
    assert any(m['t'] == 'line' for m in lined['sides'][0]['marks'])
    one = M.plan_job('handout', pages(5), {'perSheet': 1, 'sides': 'one'})
    assert one['duplex'] is False and one['flip'] is None and [s['face'] for s in one['sides']] == ['front'] * 5


def test_handout_down_order_and_header():
    plan = M.plan_job('handout', pages(4, 720, 405), {'perSheet': 4, 'order': 'down'}, {'title': 'Week 6'})
    items = plan['sides'][0]['items']
    assert items[0]['cell'][0] == items[1]['cell'][0] and items[0]['cell'][1] > items[1]['cell'][1]
    header = [m['text'] for m in plan['sides'][0]['marks'] if m['t'] == 'text' and m['s'] == 8]
    assert header == ['Week 6', 'side 1 of 1']


# ------------------------------------------------------------------ posters

@pytest.mark.parametrize('size, tiles, rows, cols', [('A3', 4, 2, 2), ('A2', 8, 4, 2), ('A1', 12, 3, 4), ('A0', 21, 7, 3)])
def test_poster_tile_counts(size, tiles, rows, cols):
    plan = M.plan_job('poster', pages(1), {'size': size})
    assert (plan['counts']['tiles'], plan['counts']['rows'], plan['counts']['cols']) == (tiles, rows, cols)
    assert len(plan['sides']) == tiles + 1 and plan['sides'][0]['part'] == 'key'
    assert [s['title'] for s in plan['sides'][1:3]] == ['Sheet A1', 'Sheet A2' if cols > 1 else 'Sheet B1']


def test_poster_just_too_big_is_shrunk_onto_one_sheet():
    plan = M.plan_job('poster', pages(1), {'size': 'A3', 'paper': 'A3'})
    assert plan['decisions'][0]['code'] == 'shrunk-to-one' and plan['counts']['tiles'] == 1 and len(plan['sides']) == 1
    assert plan['decisions'][0]['text'] == 'At full size it would just miss one sheet, so it is printed at 97% to fit on one with nothing to glue.'


def test_poster_tiles_cover_the_poster_and_resolution_is_checked():
    plan = M.plan_job('poster', pages(1, facts={'imgPx': [600, 800], 'imgShare': 1}), {'size': 'A1', 'key': False})
    tiles = [s['items'][0] for s in plan['sides']]
    assert all(t['clip'] == t['placed'] for t in tiles) and tiles[0]['tile'] == 'A1'
    assert plan['warnings'][0]['code'] == 'low-res' and plan['counts']['dpi'] == 26
    assert M.tile_name(26, 2) == 'AA3' and M.tile_count(100, 100, 10) == 1 and M.tile_count(250, 100, 10) == 3


def test_poster_overlap_too_big_prints_edge_to_edge():
    plan = M.plan_job('poster', pages(1), {'overlap': 400})
    assert plan['warnings'][0]['code'] == 'overlap-too-big' and plan['sides'][2]['items'][0]['md'][4] == pytest.approx(M.mm_to_pt(5) - (841.89 - 2 * M.mm_to_pt(5)), abs=0.001)
    assert 'with 0 mm overlaps' in plan['decisions'][-1]['text']
    with pytest.raises(M.PlanError, match="The printer's blank edge is bigger than the paper."):
        M.plan_job('poster', pages(1), {'edge': 400})
    key = M.plan_job('poster', pages(1), {'size': 'A3'})['sides'][0]['marks']
    assert [m['text'] for m in key if m['t'] == 'text' and m['s'] == 10] == ['2 rows of 2 sheets, 297 x 420 mm when put together.']


# ------------------------------------------------------------------ cards

@pytest.mark.parametrize('size, per, flush', [('business', 10, False), ('A6', 4, True), ('A7', 8, True), ('DL', 3, True), ('A5', 2, True), ('credit', 10, False)])
def test_card_grids(size, per, flush):
    plan = M.plan_job('cards', pages(1), {'size': size})
    assert plan['counts']['perSheet'] == per
    assert ('flush' in [d['code'] for d in plan['decisions']]) is flush


def test_flush_a6_on_a4_fills_the_sheet():
    plan = M.plan_job('cards', pages(3, 297.64, 419.53))
    cells = [it['cell'] for it in plan['sides'][0]['items']]
    assert plan['counts']['perSheet'] == 4 and plan['sheet']['landscape'] is False
    assert min(c[0] for c in cells) == 0 and max(c[0] + c[2] for c in cells) == pytest.approx(595.28, abs=1.2)
    assert all(m['w'] == 0.3 for m in plan['sides'][0]['marks'])


def test_backs_sit_in_mirrored_columns():
    plan = M.plan_job('cards', pages(2, 240.94, 155.91))
    front, back = plan['sides'][0], plan['sides'][1]
    cols = plan['counts']['cols']
    assert plan['duplex'] and plan['flip'] == ('short' if plan['sheet']['landscape'] else 'long')
    for i, (f, b) in enumerate(zip(front['items'], back['items'])):
        r, c = divmod(i, cols)
        mirror = front['items'][r * cols + (cols - 1 - c)]
        assert b['cell'] == mirror['cell'] and f['page'] == 0 and b['page'] == 1


def test_cut_and_stack_order():
    plan = M.plan_job('cards', pages(14), {'size': 'A7', 'cutStack': True})
    first, second = plan['sides'][0]['items'], plan['sides'][1]['items']
    assert [it['page'] for it in first] == [0, 2, 4, 6, 8, 10, 12, -1]
    assert [it['page'] for it in second] == [1, 3, 5, 7, 9, 11, 13, -1]
    assert any(d['code'] == 'cut-stack' for d in plan['decisions'])


def test_cards_too_big_and_gap_cost():
    big = M.plan_job('cards', pages(1), {'size': 'page', 'paper': 'A5'})
    assert big['warnings'][0]['code'] == 'card-too-big' and big['counts']['perSheet'] == 1
    gapped = M.plan_job('cards', pages(1, 240.94, 155.91), {'gap': 5})
    assert 'gap-costs' in [w['code'] for w in gapped['warnings']]


# ------------------------------------------------------------------ parts, test sheet, job files, names

def test_manual_duplex_parts():
    plan = M.plan_job('booklet', pages(12))
    parts = M.output_parts(plan, {'manual': True, 'reverseBacks': True, 'turnBacks': True})
    assert [p['key'] for p in parts] == ['all-fronts', 'all-backs']
    assert parts[0]['sides'] == [0, 2, 4] and parts[1]['sides'] == [5, 3, 1] and parts[1]['turnBacks'] is True
    one_sided = M.plan_job('poster', pages(1))
    assert [p['key'] for p in M.output_parts(one_sided, {'manual': True})] == ['all']
    assert 'reverse order' in M.manual_steps(plan, {'reverseBacks': True})[2]


def test_test_sheet_plan():
    plan = M.test_sheet_plan('A4', True, 'short', True)
    assert len(plan['sides']) == 4 and plan['sheet'] == {'w': 841.89, 'h': 595.28, 'paper': 'A4', 'landscape': True}
    assert plan['sides'][1].get('turnedHalf') and plan['sides'][0]['marks'][0]['text'] == '1 FRONT'


def test_reading_job_files():
    saved = M.job_file('handout', {'handout': {'perSheet': 4, 'lines': True}}, pages(2), [{'name': 'doc.pdf', 'pages': [{}, {}]}])
    read = M.read_job_file(saved)
    assert read['ok'] and read['job'] == 'handout' and read['settings']['handout']['perSheet'] == 4
    assert read['settings']['booklet'] == M.BOOKLET_DEFAULTS and read['order'] == ['0:0', '0:1'] and read['problems'] == []
    odd = M.read_job_file({'app': 'Fold here', 'kind': 'print job', 'version': 3, 'job': 'zine', 'settings': {'poster': {'widthMm': '700', 'size': 'A1'}}})
    assert odd['job'] == 'booklet' and odd['settings']['poster']['size'] == 'A1' and odd['settings']['poster']['widthMm'] == 0
    assert odd['problems'] == ['This job was saved by a newer version; anything it does not know is left at the usual setting.',
                               'The job type "zine" is unknown, so it opens as a booklet.',
                               'The setting "widthMm" for poster was not understood and is left as usual.']
    assert M.read_job_file({'app': 'Other'})['problems'] == ['This file was not saved by Fold here.']
    assert M.read_job_file('text')['problems'] == ['This is not a Fold here job file.']
    assert M.read_job_file({'app': 'Fold here', 'kind': 'print job'})['problems'] == ['The job type "undefined" is unknown, so it opens as a booklet.']
    b5 = M.read_job_file({'app': 'Fold here', 'kind': 'print job', 'job': 'cards', 'settings': {'cards': {'paper': 'B5', 'copies': 2}}})
    assert b5['settings']['cards']['paper'] == 'A4' and b5['settings']['cards']['copies'] == 2
    assert b5['problems'] == ['The paper size "B5" is not one Fold here knows, so cards use A4.']
    assert M.plan_job('booklet', pages(4), {'paper': 'B5'})['sheet']['paper'] == 'A4'


def test_output_names():
    plan = M.plan_job('handout', pages(4), {'perSheet': 4})
    assert M.output_name('Spring term (final).PDF', plan) == 'Spring-term-final-4-up-A4.pdf'
    assert M.output_name('', None) == 'pages-booklet-A4.pdf'
    assert M.output_name('ü.pdf', M.test_sheet_plan(), 'x') == 'pages-test-sheet-A4-x.pdf'


def test_page_list_choices():
    files = [{'name': 'a.pdf', 'kind': 'pdf', 'pages': [{'media': [0, 0, 600, 800], 'trim': [9, 9, 591, 791], 'facts': {'blank': True}},
                                                         {'media': [0, 0, 600, 800], 'crop': [10, 10, 590, 790]}]}]
    listed = M.page_list(files, {'dropBlank': True})
    assert [p['id'] for p in listed['pages']] == ['0:1'] and listed['pages'][0]['boxWhy'] == 'crop'
    assert [d['code'] for d in listed['decisions']] == ['trim', 'blank-dropped']
    assert listed['decisions'][1]['text'] == '1 blank page in your files was left out.'
    kept = M.page_list(files, {'useTrim': False})['pages']
    assert kept[0]['box'] == [0, 0, 600, 800]
    ordered = M.apply_order(kept, ['0:1', 'blank', '0:0'], {'0:1': 90})
    assert [p['id'] for p in ordered] == ['0:1', 'blank-1', '0:0'] and ordered[0]['rotate'] == 90 and ordered[1]['w'] == 780
    assert M.apply_order(kept, None, {'0:0': '90', '0:1': 'x'})[0]['rotate'] == 90
    sideways = [{'media': [0, 0, 600, 800], 'rotate': 90}] + [{'media': [0, 0, 1200, 800]}] * 3
    assert not M.looks_like_spreads(M.page_list([{'name': 'spreads.pdf', 'kind': 'pdf', 'pages': sideways}], {'split': 'no'})['pages'], 'spreads.pdf')
    assert [p['id'] for p in M.arrange(kept, ['0:1', 'gone'], None, [])] == ['0:1', '0:0']
    assert M.describe_pages(pages(3) + pages(1, 841.89, 595.28)) == '4 pages, A4 portrait (one A4 landscape)'
