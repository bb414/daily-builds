"""Pocket edition's companion: makes and mends e-books from people's own files, like the browser app, from the command line."""

import sys

from .api import apply_meta, headline, open_file, pile_summary, sniff_format
from .book import bind_books, book_stats, chapter_words
from .pdf import join_line_text, read_pdf_pages
from .write import book_to_text, build_epub, mend_report, output_name, pile_csv, send_plan

# deeply nested pages are walked recursively, as the browser does
if sys.getrecursionlimit() < 20000:
    sys.setrecursionlimit(20000)

__all__ = ['apply_meta', 'bind_books', 'book_stats', 'book_to_text', 'build_epub', 'chapter_words', 'headline', 'mend_report',
           'join_line_text', 'open_file', 'output_name', 'pile_csv', 'pile_summary', 'read_pdf_pages', 'send_plan', 'sniff_format']
