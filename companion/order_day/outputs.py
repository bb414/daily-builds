"""Writing a plan's files into a dated folder.

Every file is made by the model's own export functions, byte for byte what the browser
app downloads, so a spreadsheet, a supplier portal or the app itself can open them.
The folder also gets report.html, a printable page with everything on it.
"""

import datetime
import os
import re

from . import model as M
from . import report
from .report import warning_text  # noqa: F401 (used by the command line)


def default_folder(result):
    """./order-day-YYYY-MM-DD for the plan's date."""
    return 'order-day-' + M.iso_day(result['planDate'])


def _write(path, text, written):
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)
    written.append(path)


def real_orders(result):
    """Orders with something on them, in the model's supplier order."""
    return [o for o in result['orders'] if o['lines']]


def supplier_folder_name(o):
    return M.slug(o['name'])


def write_order(result, o, folder, written):
    """One supplier's folder: the order as CSV, an email draft and a delivery checklist."""
    os.makedirs(folder, exist_ok=True)
    _write(os.path.join(folder, M.order_file_name(result, o, 'csv')), M.order_csv(result, o), written)
    if not o['placeholder']:
        # an email needs a supplier to go to; lines with no supplier only get the CSV
        _write(os.path.join(folder, M.order_file_name(result, o, 'eml')), M.order_eml(result, o), written)
    name = 'delivery-checklist-' + M.slug(o['name']) + '-' + M.iso_day(o['sched']['delivery']) + '.txt'
    _write(os.path.join(folder, name), M.receiving_text(result, o), written)


def plan_state(files, choices, settings):
    """What goes into plan.json: the files with any kind or columns chosen for them, the choices and settings."""
    saved = []
    for f in files:
        saved.append({'name': f['name'], 'text': f['text'], 'kind': f.get('kind') or None,
                      'mapping': f.get('mapping') or None, 'ignored': bool(f.get('ignored'))})
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    return {'files': saved, 'choices': choices or {}, 'settings': settings or {}, 'savedAt': stamp}


_ORDER_FILE = re.compile(r'^(order-.+\.(csv|eml)|delivery-checklist-.+\.txt)$')


def clear_old_orders(folder):
    """Remove supplier folders left by an earlier run into the same folder, so an order that is
    no longer needed does not linger. Only folders holding nothing but order files are touched."""
    if not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        sub = os.path.join(folder, name)
        if not os.path.isdir(sub) or os.path.islink(sub):
            continue
        inside = os.listdir(sub)
        if inside and all(_ORDER_FILE.match(n) and os.path.isfile(os.path.join(sub, n)) for n in inside):
            for n in inside:
                os.remove(os.path.join(sub, n))
            os.rmdir(sub)


def write_plan(result, state, folder, extra_warnings=()):
    """Write everything for a plan into folder; returns the paths written, in order."""
    os.makedirs(folder, exist_ok=True)
    clear_old_orders(folder)
    written = []
    _write(os.path.join(folder, 'report.html'), report.render(result, extra_warnings), written)
    for o in real_orders(result):
        write_order(result, o, os.path.join(folder, supplier_folder_name(o)), written)
    _write(os.path.join(folder, 'all-orders.csv'), M.all_orders_csv(result), written)
    _write(os.path.join(folder, 'working.csv'), M.plan_csv(result), written)
    _write(os.path.join(folder, 'moves.csv'), M.moves_csv(result), written)
    _write(os.path.join(folder, 'pick-list.txt'), M.moves_text(result), written)
    _write(os.path.join(folder, 'out-of-date-watch.csv'), M.expiry_csv(result), written)
    _write(os.path.join(folder, 'order-days.ics'), M.calendar_ics(result), written)
    _write_bytes(os.path.join(folder, M.workbook_file_name(result)), M.workbook_bytes(result), written)
    for b in M.shop_briefings(result):
        _write(os.path.join(folder, 'week-' + M.slug(b['shop']) + '.txt'), b['text'], written)
    _write(os.path.join(folder, 'plan.json'), M.project_json(state), written)
    return written


def _write_bytes(path, data, written):
    with open(path, 'wb') as fh:
        fh.write(data)
    written.append(path)
