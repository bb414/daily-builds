"""Run the model on a job and print everything it decides and every file it would export.

The same as the app's tools/dump.js, so the two can be compared:

    python -m order_day.dump < job.json

job.json: {"files": [{"name": "...", "text": "..."}], "settings": {}, "choices": {},
           "fileOptions": {}, "today": "2026-12-03"}
"""

import json
import sys

from . import model as M


def dump(job):
    """Run a job and return {canonical, hero, headline, exports}, shaped as tools/dump.js shapes it."""
    today = M.parse_iso_day(job['today']) if M.js_truthy(job.get('today')) else None
    r = M.run(job.get('files') or [], settings=job.get('settings') or {}, choices=job.get('choices') or {},
              file_options=job.get('fileOptions') or {}, today=today)
    orders = {}
    for o in r['orders']:
        if not o['lines']:
            continue
        orders[o['name']] = {'csv': M.order_csv(r, o), 'text': M.order_text(r, o), 'eml': M.order_eml(r, o),
                             'receiving': M.receiving_text(r, o), 'file': M.order_file_name(r, o, 'csv')}
    return {
        'canonical': M.canonical(r),
        'hero': M.hero_line(r),
        'headline': M.headline(r),
        'exports': {'allOrders': M.all_orders_csv(r), 'plan': M.plan_csv(r), 'moves': M.moves_csv(r),
                    'movesText': M.moves_text(r), 'expiry': M.expiry_csv(r), 'calendar': M.calendar_ics(r),
                    'orders': orders},
    }


def main():
    job = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    # written as JSON.stringify writes it, so the output matches node tools/dump.js byte for byte
    sys.stdout.buffer.write(M.js_json_stringify(dump(job)).encode('utf-8'))
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
