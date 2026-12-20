"""Putting you through: the Python companion to the browser app.

A faithful port of the model in app/index.html (between MODEL START and MODEL
END). It reads contact exports, tidies names, numbers and emails, finds the
same person across files and writes the address book back out, giving the same
results as the browser. Standard library only.

The objects are plain dicts with the same field names as the browser model's,
so the two are easy to compare (see putting_you_through.dump).
"""

from .book import (apply_edits, build, compare_books, copy_card, evaluate_pair, find_doubles, merge_cards, name_info, name_relation,
                   names_agree, people_of, preflight, read_back, resolve, sort_key, summary, tidy_contact)
from .dates import UNREADABLE, iso_date, parse_date
from .emails import DOMAIN_TYPOS, read_email
from .names import (display_name, fold, jaro_winkler, kin_word, needs_recase, recase, same_first_name, split_name, tokens)
from .phones import BY_CC, BY_ID, COUNTRIES, PHONE_WHY, format_phone, parse_phone, split_phones
from .readers import (FIELD_LABEL, FIELDS, blank_contact, guess_heading, guess_mapping, parse_ldif, parse_lines, parse_vcards,
                      read_file, read_table)
from .textio import (ModelError, b64_decode, b64_encode, crc32, csv_text, decode_single_byte, decode_text, inflate_raw, parse_csv,
                     qp_decode_bytes, qp_encode, read_xlsx, sniff_delimiter, to_bytes, unzip, utf8_decode, utf8_encode, write_xlsx,
                     zip_store)
from .writers import (CONTACT_FORMATS, DESTINATIONS, birthdays_ics, changes_csv, mailing_csv, export_people, google_csv, outlook_csv, safe_name, sheet_rows, template_csv, vcard)

__all__ = [
    'apply_edits', 'build', 'compare_books', 'copy_card', 'evaluate_pair', 'find_doubles', 'merge_cards', 'name_info', 'name_relation',
    'names_agree', 'people_of', 'preflight', 'read_back', 'resolve', 'sort_key', 'summary', 'tidy_contact', 'UNREADABLE', 'iso_date', 'parse_date', 'DOMAIN_TYPOS', 'read_email',
    'display_name', 'fold', 'jaro_winkler', 'kin_word', 'needs_recase', 'recase', 'same_first_name', 'split_name', 'tokens', 'BY_CC',
    'BY_ID', 'COUNTRIES', 'PHONE_WHY', 'format_phone', 'parse_phone', 'split_phones', 'FIELD_LABEL', 'FIELDS', 'blank_contact',
    'guess_heading', 'guess_mapping', 'parse_ldif', 'parse_lines', 'parse_vcards', 'read_file', 'read_table', 'ModelError', 'b64_decode',
    'b64_encode', 'crc32', 'csv_text', 'decode_single_byte', 'decode_text', 'inflate_raw', 'parse_csv', 'qp_decode_bytes', 'qp_encode',
    'read_xlsx', 'sniff_delimiter', 'to_bytes', 'unzip', 'utf8_decode', 'utf8_encode', 'write_xlsx', 'zip_store', 'CONTACT_FORMATS', 'DESTINATIONS', 'birthdays_ics', 'mailing_csv',
    'changes_csv', 'export_people', 'google_csv', 'outlook_csv', 'safe_name', 'sheet_rows', 'template_csv', 'vcard',
]
