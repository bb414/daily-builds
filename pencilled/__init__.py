"""Pencilled in, the Python companion.

A faithful port of the browser app's model (src/model/*.js): it reads staff
rotas, fixture lists, term cards, lecture timetables, saved web pages and
calendar files, checks the events, and writes .ics, CSV and .xlsx files
byte for byte as the app does. Standard library only.

The modules mirror the JavaScript files:

    core      00-core.js     day numbers, text decoding, stable hashes
    zipfiles  10-zip.js      reading and writing zips
    sheets    20-sheets.js   CSV, .xlsx, .ods, web-page tables, pasted text
    parse     30-parse.js    dates and times as people write them
    layout    40-layout.js   what kind of schedule a table is
    extract   45-extract.js  events out of grids, lists, timetables, lines
    ics       50-ics.js      calendar files in, repeats and time zones
    checks    60-checks.js   the findings
    output    70-output.js   .ics, CSV, .xlsx and messages out
    changes   80-changes.js  changes, update files and hours
    session   90-session.js  a working session from files to findings

Events, findings and calendars are plain dicts with the same keys as the
JavaScript objects (camelCase), so JSON from either side compares directly.
Function names are the JavaScript ones in snake_case (dayNum is day_num).

    from pencilled import session
    st = session.new_state(today)
    st['sources'] += session.sources_from_file(st, 'rota.xlsx', data)
    built = session.build(st)
"""

from . import changes, checks, core, extract, ics, layout, output, parse, session, sheets, zipfiles  # noqa: F401

__version__ = '1.0'
