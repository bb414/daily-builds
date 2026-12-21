"""Carried forward, the Python companion: turns PDF bank and credit-card
statements into checked spreadsheet rows, on your own computer, reading them
exactly as the browser app does.

    from carried_forward import read_statement, make_book, export_rows, to_csv
    st = read_statement(open('statement.pdf', 'rb').read(), 'statement.pdf')
    book = make_book([st])
    print(to_csv(export_rows(book)))

Bank downloads (CSV, TSV, OFX, QFX and QIF) are read with read_data(bytes,
name) and joined on to the PDF statements of the same account by make_book.

Text inside the model is kept as UTF-16 code units, as in the browser app;
jscompat.text() turns it into ordinary text.
"""

from .book import apply_edits, export_rows, issuer_key, make_book, period_choices, read_with_layouts
from .check import file_key, read_statement, reconcile
from .data import read_data
from .dump import dump, dump_statement
from .export import (PRESETS, export_name, safe_name, to_csv, to_ofx, to_qif, to_xlsx, verdict_words, read_work_file,
                     work_file)
from .pdf import PdfDoc, PdfError
from .text import read_pdf
from .values import money, parse_amount, parse_date, find_period

__all__ = [
    'apply_edits', 'export_rows', 'issuer_key', 'make_book', 'period_choices', 'read_with_layouts', 'file_key',
    'read_statement', 'reconcile', 'read_data', 'dump', 'dump_statement', 'PRESETS', 'export_name', 'safe_name',
    'to_csv', 'to_ofx', 'to_qif', 'to_xlsx', 'verdict_words', 'read_work_file', 'work_file', 'PdfDoc', 'PdfError',
    'read_pdf', 'money', 'parse_amount', 'parse_date', 'find_period',
]

__version__ = '1.0.0'
