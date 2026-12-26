"""Pocket edition's companion: makes and mends e-books from people's own files, like the browser app, from the command line."""

import sys

from .api import apply_meta, headline, open_file, pile_summary, sniff_format
from .book import bind_books, book_stats, chapter_words
from .office import read_odt, read_rtf
from .pdf import join_line_text, read_pdf_pages
from .pictures import PICTURE_PRESETS, picture_list, picture_plan
from .project import edit_chapters, eml_draft, read_pile, restore_book, save_pile
from .write import book_to_text, build_epub, mend_report, output_name, pile_csv, send_plan

# deeply nested pages are walked recursively, as the browser does
if sys.getrecursionlimit() < 20000:
    sys.setrecursionlimit(20000)

__all__ = ['PICTURE_PRESETS', 'apply_meta', 'bind_books', 'book_stats', 'book_to_text', 'build_epub', 'chapter_words', 'edit_chapters',
           'eml_draft', 'headline', 'join_line_text', 'mend_report', 'open_file', 'output_name', 'picture_list', 'picture_plan',
           'pile_csv', 'pile_summary', 'read_odt', 'read_pdf_pages', 'read_pile', 'read_rtf', 'restore_book', 'save_pile', 'send_plan',
           'sniff_format']
