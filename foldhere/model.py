"""The whole planning model in one place, under the same names the browser app exports
(in snake_case). The pieces live in units, pages, booklet, handout, poster, cards, checks
and files, one module for each part of app/src/model/."""

from .booklet import (BOOKLET_DEFAULTS, blank_item, booklet_plan, booklet_sequence, booklet_sheet_positions,  # noqa: F401
                      half_turn_side, line, list_nums, pct, place_item, plural, rect, text)
from .cards import CARD_DEFAULTS, card_grid, card_size, cards_plan  # noqa: F401
from .checks import (DEFAULTS, JOB_NAMES, JOBS, blank_checks, job_file, manual_steps, output_name,  # noqa: F401
                     output_parts, plan_each, plan_job, read_job_file, test_sheet_plan, text_checks)
from .files import (crc32, image_page, index_of_ascii, jpeg_info, latin1, orientation_turn, pdf_quick_facts,  # noqa: F401
                    png_info, safe_text, sniff, zip_store)
from .handout import HANDOUT_COUNTS, HANDOUT_DEFAULTS, LINES_COUNTS, handout_layout, handout_plan  # noqa: F401
from .pages import (apply_order, choose_box, describe_pages, looks_like_spreads, page_list, split_spread,  # noqa: F401
                    typical_size)
from .poster import POSTER_DEFAULTS, PlanError, poster_plan, poster_size, tile_count, tile_name  # noqa: F401
from .units import (CARD_SIZES, PAPER, PAPER_ORDER, POSTER_SIZES, PT_PER_MM, apply_to, compose,  # noqa: F401
                    display_matrix, fit_page, half_turn_matrix, js_num, js_round, math_round, mm_to_pt, multiply,
                    name_size, pt_to_mm, quarter_turn, scale_by, sheet_size, shown_size, translate)


def arrange(pages, order=None, turns=None, left_out=None):
    """The app's recompute step: keep the saved order for pages that still exist, add any
    new pages at the end (unless they were left out), then apply the order and turns."""
    left_out = list(left_out or [])
    known = set(p['id'] for p in pages)
    left_out = [pid for pid in left_out if pid in known]
    if order is not None:
        order = [pid for pid in order if (isinstance(pid, str) and (pid in known or pid.startswith('blank')))]
        order.extend(p['id'] for p in pages if p['id'] not in order and p['id'] not in left_out)
    else:
        order = [p['id'] for p in pages if p['id'] not in left_out]
    return apply_order(pages, order, turns or {})
