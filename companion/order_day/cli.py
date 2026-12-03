"""The command line: python -m order_day <command>, run from the companion folder.

    plan      plan this week's orders from your files and write them into a dated folder
    weekly    the one command for every order day: merge new sales into the history, then plan
    merge     merge overlapping till exports into one sales history
    backtest  replay past weeks to see which spare-stock setting would have worked best
    check     only read the files and say what was understood

Exit codes: 0 when it worked, 1 for a problem with the command or a file (it says
which), 2 when there were no usable sales or stock count files to work from.
"""

import argparse
import json
import os
import shutil
import sys
import textwrap
import time

from . import backtest as B
from . import history as H
from . import inputs as I
from . import model as M
from . import outputs as O
from . import report as R

OK, PROBLEM, NO_DATA = 0, 1, 2


class Stop(Exception):
    """End the command early with an exit code, after its message has been printed."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ----- printing ---------------------------------------------------------------------

def width():
    return max(60, min(100, shutil.get_terminal_size((100, 24)).columns))


def say(text=''):
    print(text)


def wrapped(text, indent=0, first=None):
    """Print a paragraph wrapped to the terminal, indented."""
    pad = ' ' * indent
    say(textwrap.fill(text, width=width(), initial_indent=pad if first is None else first,
                      subsequent_indent=pad, break_on_hyphens=False, break_long_words=False))


def heading(text):
    say()
    say(text)


def fail(message, code=PROBLEM):
    """Print a problem to stderr and stop with the exit code."""
    print(textwrap.fill('Order day: ' + message, width=width(), subsequent_indent='  ', break_on_hyphens=False),
          file=sys.stderr)
    raise Stop(code)


# ----- describing files -------------------------------------------------------------------

LAYOUTS = {('sales', 'wide'): ', one column per day', ('stock', 'wide'): ', one column per shop',
           ('stock', 'list'): ', a pasted list'}


def shop_choice(f):
    """Which shop a file without a shop column was put against, and how that was decided."""
    how = f.get('assignedHow') or ''
    if how.startswith('named after the file'):
        how = 'named after the file, so if that is wrong add a Shop column or use --shop with merge'
    return 'Put against ' + f['assignedShop'] + (': ' + how if how else '')


def file_meta(f):
    """What a file was read as, in the app's words: "Sales. 3,796 rows read, all used. ...". """
    if f.get('error'):
        return 'Not used: ' + f['error']
    if f.get('ignored'):
        return 'Left out of the plan (as chosen in the saved plan).'
    kind = M.KINDS.get(f['kind'], 'File') + LAYOUTS.get((f['kind'], f['layout']), '')
    left = f['rowsRead'] - f['rowsUsed']
    meta = kind + '. ' + M.plural(f['rowsRead'], 'row') + ' read' + (', ' + M.count(left) + ' left out' if left
                                                                    else ', all used')
    if f['kind'] == 'sales' and f.get('firstDay') is not None:
        meta += '. ' + H.day_range(f['firstDay'], f['lastDay'])
    if f.get('assignedShop'):
        meta += '. ' + shop_choice(f)
    return meta + '.'


def print_files(read, title=None):
    heading(title or 'Read ' + M.plural(len(read), 'file'))
    namew = min(34, max([len(f['name']) for f in read] + [8]))
    for f in read:
        name = f['name'] if len(f['name']) <= namew else f['name'][:namew - 3] + '...'
        wrapped(file_meta(f), indent=4 + namew, first='  ' + name.ljust(namew) + '  ')


def print_notes(notes):
    if not notes:
        return
    heading('Notes')
    for n in notes:
        wrapped(n, indent=4, first='  - ')


# ----- running a plan ---------------------------------------------------------------------

def make_plan(files, choices, settings, today):
    """Run the model on the files, as the app does, keeping each file's encoding note."""
    result = M.run([{'name': f['name'], 'text': f['text']} for f in files], settings=settings, choices=choices,
                   file_options=I.file_options(files), today=today)
    enc = {f['name']: f.get('encodingNote') or '' for f in files}
    for r in result['files']:
        r['encodingNote'] = enc.get(r['name'], '')
    return result


def check_usable(read):
    """Stop with exit code 2 when there are no usable sales or no usable stock count."""
    sales = bool(I.usable(read, 'sales'))
    stock = bool(I.usable(read, 'stock'))
    if sales and stock:
        return
    what = ('none of these files gives usable sales or a usable stock count' if not sales and not stock else
            'none of these files gives usable sales' if not sales else 'none of these files is a usable stock count')
    say()
    fail('Nothing to plan: ' + what + '. Planning needs sales (a till export with a date, a product and the units '
         'sold) and a stock count (each product with the number on hand). Run "python -m order_day check" on the '
         'files to see what each one was read as.', NO_DATA)


def print_orders(result):
    real = O.real_orders(result)
    if not real:
        heading('No orders: every shop has enough until its next deliveries.')
        return
    heading('Orders')
    cur = result['settings']['currency']
    namew = max([len(o['name']) for o in real] + [8])
    say('  ' + 'Supplier'.ljust(namew) + '  Order day   Delivery     Cases        Total')
    for o in real:
        when = 'send today' if o['sched']['today'] else ''
        if o['placeholder']:
            when = 'no supplier given'
        elif o['status'] == 'undermin':
            when = (when + ', ' if when else '') + 'under the minimum'
        total = M.money(o['totalP'], cur)
        if o['missingCost'] == len(o['lines']):
            total = 'no costs'
        elif o['missingCost']:
            total += '+'
            when = (when + ', ' if when else '') + 'some cost prices missing'
        say('  ' + o['name'].ljust(namew) + '  ' + M.short_day(o['sched']['orderDay']).ljust(10) + '  ' +
            M.short_day(o['sched']['delivery']).ljust(10) + '  ' + str(o['cases']).rjust(5) + '  ' +
            total.rjust(11) + ('  ' + when if when else ''))


def print_moves(result):
    s = result['summary']
    bits = []
    if result['moves']:
        bits.append(M.fmt_units(s['movedUnits']) + ' units to move between shops today (' +
                    M.plural(len(result['moves']), 'move') + ')')
    if result['sends']:
        bits.append(M.plural(s['sentUnits'], 'unit') + ' on the van from the stockroom on ' +
                    M.short_day(result['sends'][0]['day']))
    if result['expiry']:
        bits.append(M.plural(s['atRiskUnits'], 'unit') + ' likely to go out of date')
    if bits:
        say()
        wrapped('Also: ' + '; '.join(bits) + '.')


def print_warnings(result, extra):
    items = [c['text'] for c in result['checks']] + [O.warning_text(w['text']) for w in result['warnings']] + list(extra)
    if not items:
        return
    heading('Check before you send')
    for w in items:
        wrapped(w, indent=4, first='  - ')


def print_written(folder, written, result):
    heading('Written to ' + folder)
    say('  ' + 'report.html'.ljust(32) + 'everything on one page, to read or print')
    for o in O.real_orders(result):
        what = 'order CSV and delivery checklist' if o['placeholder'] else 'order CSV, email draft, delivery checklist'
        say('  ' + (O.supplier_folder_name(o) + os.sep).ljust(32) + what)
    rest = [os.path.basename(p) for p in written if os.path.dirname(p) == folder and
            os.path.basename(p) != 'report.html']
    wrapped(', '.join(rest), indent=2, first='  ')


def print_plan(result, notes, extra, folder, written):
    """The terminal summary of a plan: what was read, the orders and where the files went."""
    say('Order day: plan for ' + M.long_day(result['planDate']))
    print_files(result['files'])
    print_notes(notes)
    say()
    wrapped(M.headline(result))
    wrapped(M.hero_line(result)['fact'])
    no_supplier = R.unassigned(result)
    if no_supplier:
        wrapped(R.unassigned_sentence(result, no_supplier))
    print_orders(result)
    print_moves(result)
    print_warnings(result, extra)
    print_written(folder, written, result)


def plan_and_write(files, choices, settings, out, notes):
    """Plan, write the folder and print the summary; shared by plan and weekly."""
    result = make_plan(files, choices, settings, I.today_number())
    extra = []
    if not I.usable(result['files'], 'sales') or not I.usable(result['files'], 'stock'):
        print_files(result['files'])
        print_notes(notes)
        check_usable(result['files'])
    folder = out or O.default_folder(result)
    state = O.plan_state(files, choices, settings)
    try:
        written = O.write_plan(result, state, folder, extra)
    except OSError as e:
        fail('Could not write the files into ' + folder + ': ' + (e.strerror or str(e)) + '.')
    print_plan(result, notes, extra, folder, written)
    return result


# ----- plan ---------------------------------------------------------------------------------

def split_plan_paths(paths, plan_file, notes):
    """A saved plan (.json) named among the paths is used as --plan-file."""
    rest = []
    for p in paths:
        if p.lower().endswith('.json') and os.path.isfile(p):
            if plan_file and os.path.realpath(plan_file) != os.path.realpath(p):
                fail('Two plan files given (' + plan_file + ' and ' + p + '). Start from one of them.')
            if not plan_file:
                notes.append('Started from the saved plan ' + p + ' (the same as --plan-file).')
            plan_file = p
            continue
        rest.append(p)
    return rest, plan_file


def cmd_plan(args):
    notes = []
    paths, plan_file = split_plan_paths(args.paths, args.plan_file, notes)
    saved = I.load_plan_file(plan_file) if plan_file else None
    new = I.gather(paths, notes) if paths else []
    files = I.add_files(saved['files'], new, notes) if saved else new
    choices = dict(saved['choices']) if saved else {}
    settings = dict(saved['settings']) if saved else {}
    if saved and new and settings.get('planDate') and not args.date:
        notes.append('The saved plan was for ' + str(settings['planDate']) + '. With new files added it plans for '
                     'the day after the last sale instead (use --date to choose the day).')
        settings['planDate'] = ''
    if args.settings:
        settings.update(I.load_settings(args.settings, notes))
    if args.date:
        I.parse_date_option(args.date)
        settings['planDate'] = args.date.strip()
    if not files:
        print_notes(notes)
        fail('No files to read. Give the till exports, stock count, product list and supplier list, or a folder '
             'holding them.', NO_DATA)
    plan_and_write(files, choices, settings, args.out, notes)
    return OK


# ----- merge ----------------------------------------------------------------------------------

def read_history(path, notes):
    """An existing history file as an input record, or None when there is none yet."""
    if not os.path.exists(path):
        return None
    text, note = I.read_text_file(path)
    if note:
        notes.append(os.path.basename(path) + ': ' + note + '.')
    return {'name': os.path.basename(path), 'text': text, 'path': path, 'encodingNote': note}


def merge_into(history_path, paths, shop, notes, fresh=False):
    """Read the history (unless fresh) and the paths, merge them and write the history.

    Returns (merge result, all input records, their read results)."""
    hist = None if fresh else read_history(history_path, notes)
    if hist and not any(os.path.realpath(p) == os.path.realpath(history_path) for p in paths):
        notes.append(hist['name'] + ' already exists, so it is merged in too (use --fresh to start a new one).')
    taken = {hist['name']} if hist else set()
    files = I.gather(paths, notes, exclude=[history_path] if hist else [], taken=taken)
    inputs = ([hist] if hist else []) + files
    read = I.read_all(inputs, I.today_number())
    merged = H.merge(read, history_name=hist['name'] if hist else None, shop=shop)
    if not merged['rows']:
        print_files(read, 'Read ' + M.plural(len(read), 'file'))
        print_notes(notes)
        fail('No sales found to merge. Give till exports with a date, a product and the units sold.', NO_DATA)
    try:
        H.write_text(history_path, H.history_csv(merged))
    except OSError as e:
        fail('Could not write ' + history_path + ': ' + (e.strerror or str(e)) + '.')
    return merged, inputs, read


def print_merge(merged, history_path, others=True):
    for line in H.describe(merged, others):
        if len(line) > width():
            indent = len(line) - len(line.lstrip(' '))
            wrapped(line.strip(), indent=indent + 2, first=' ' * indent)
        else:
            say(line)
    say('Wrote ' + M.plural(len(merged['rows']), 'row') + ' to ' + history_path + '.')


def cmd_merge(args):
    notes = []
    merged, _, _ = merge_into(args.out, args.paths, args.shop, notes, fresh=args.fresh)
    print_merge(merged, args.out)
    print_notes(notes)
    return OK


# ----- weekly -----------------------------------------------------------------------------------

def cmd_weekly(args):
    folder = args.folder
    if not os.path.isdir(folder):
        fail(folder + ' is not a folder. Give the folder you put each week\'s exports in.')
    history = args.history or os.path.join(folder, 'history.csv')
    notes = []
    merged, inputs, read = merge_into(history, [folder], None, notes)
    say('Sales history: ' + history)
    print_merge(merged, history, others=False)
    # plan from the history and the folder's other files (stock count, product and supplier lists)
    text, _ = I.read_text_file(history)
    files = [{'name': os.path.basename(history), 'text': text, 'path': history, 'encodingNote': ''}]
    by_name = {r['name']: r for r in read}
    hist_name = os.path.basename(history)
    for f in inputs:
        r = by_name.get(f['name'])
        if f['name'] == hist_name or not r or r.get('kind') == 'sales':
            continue
        if r.get('error'):
            notes.append(f['name'] + ' is left out: ' + r['error'])
            continue
        files.append(f)
    settings = I.load_settings(args.settings, notes) if args.settings else {}
    if args.date:
        I.parse_date_option(args.date)
        settings['planDate'] = args.date.strip()
    say()
    plan_and_write(files, {}, settings, args.out, notes)
    return OK


# ----- check ------------------------------------------------------------------------------------

def _mapping_lines(f):
    """The columns used and not used, as the app's "Columns used" panel shows them."""
    header = f.get('header') or []
    mp = f.get('mapping') or {}
    used = set()
    lines = []
    if f['layout'] == 'wide' and f['kind'] == 'sales':
        dates = mp.get('dates') or []
        used.update(dates)
        days = [M.parse_date(header[c], f['dateOrder']) for c in dates]
        days = [d for d in days if d is not None]
        lines.append('One column per day: ' + M.plural(len(dates), 'date column') +
                     (' (' + H.day_range(min(days), max(days)) + ')' if days else '') + '.')
        for role in ('product', 'sku', 'shop'):
            if mp.get(role) is not None:
                used.add(mp[role])
                lines.append(M.ROLE_LABELS[role] + ' from "' + header[mp[role]] + '".')
    elif f['layout'] == 'wide':
        used.update(mp.get('shops') or [])  # the model's own note names the shop columns
        for role in ('product', 'sku'):
            if mp.get(role) is not None:
                used.add(mp[role])
                lines.append(M.ROLE_LABELS[role] + ' from "' + header[mp[role]] + '".')
    else:
        pairs = []
        for role in M.KIND_ROLES[f['kind']]:
            c = mp.get(role)
            if c is not None and isinstance(c, int) and c < len(header):
                used.add(c)
                pairs.append(M.ROLE_LABELS[role] + ' = "' + header[c] + '"')
        lines.append('Columns: ' + ', '.join(pairs) + '.')
    unused = [h for c, h in enumerate(header) if c not in used and h]
    if unused:
        lines.append('Not used: ' + ', '.join(unused) + '.')
    return lines


def _file_report(f):
    say()
    say(f['name'])
    if f.get('error'):
        wrapped('Not used: ' + f['error'], indent=2)
        return
    where = M.KINDS[f['kind']] + LAYOUTS.get((f['kind'], f['layout']), '')
    if f['layout'] != 'list':
        sep = {',': 'commas', ';': 'semicolons', '\t': 'tabs', '|': 'bars'}.get(f['delimiter'], f['delimiter'])
        where += ' (separated by ' + sep + ', headings on row ' + str(f['headerRow'] + 1) + ')'
    wrapped('Read as: ' + where + '.', indent=4, first='  ')
    if f['layout'] != 'list':
        for line in _mapping_lines(f):
            wrapped(line, indent=4, first='  ')
    left = f['rowsRead'] - f['rowsUsed']
    rows = 'Rows: ' + M.count(f['rowsRead']) + ' read, ' + (M.count(left) + ' left out' if left else 'all used')
    if f['kind'] == 'sales' and f.get('firstDay') is not None:
        rows += '. Sales from ' + H.day_range(f['firstDay'], f['lastDay'])
    wrapped(rows + '.', indent=4, first='  ')
    shops = sorted(set(r['shop'] for r in f['records'] if r.get('shop')))
    if shops:
        wrapped('Shops named: ' + ', '.join(shops) + '.', indent=4, first='  ')
    if f.get('assignedShop'):
        wrapped('No shop column. ' + shop_choice(f) + '.', indent=4, first='  ')
    notes = [n for n in f['notes'] if not n.startswith('No shop column:')]  # said above, without the app's "below"
    for n in notes:
        wrapped(n, indent=4, first='  ')
    if f['problems']:
        wrapped(M.plural(len(f['problems']), 'row') + ' left out or changed, and why:', indent=4, first='  ')
        for p in f['problems'][:5]:
            wrapped('row ' + str(p['row']) + ': ' + p['reason'] + (' ("' + p['text'] + '")' if p['text'] else ''),
                    indent=8, first='    ')
        if len(f['problems']) > 5:
            say('    and ' + M.count(len(f['problems']) - 5) + ' more.')


def days_text(days):
    """Weekdays in words: "Mon and Thu", "Mon to Sat", "any day"."""
    days = sorted(days)
    if len(days) == 7:
        return 'any day'
    runs = []
    for d in days:
        if runs and d == runs[-1][1] + 1:
            runs[-1][1] = d
        else:
            runs.append([d, d])
    parts = []
    for a, b in runs:
        if b - a >= 2:
            parts.append(M.WD_SHORT[a] + ' to ' + M.WD_SHORT[b])
        else:
            parts.extend(M.WD_SHORT[d] for d in range(a, b + 1))
    return parts[0] if len(parts) == 1 else ', '.join(parts[:-1]) + ' and ' + parts[-1]


def _supplier_line(s, cur):
    if s.get('placeholder'):
        return None
    days = days_text(s['orderDays'])
    t = s['name'] + ': orders ' + days + (' (assumed)' if s['orderDaysAssumed'] else '')
    t += ', delivered ' + M.plural(s['leadDays'], 'day') + ' later' + (' (assumed)' if s['leadAssumed'] else '')
    t += ' to ' + ('the stockroom' if s['deliversTo'] == 'stockroom' else 'each shop')
    if s['minOrderP']:
        t += ', minimum ' + M.money(s['minOrderP'], cur)
    if not s['listed']:
        t += '. Named in the product list but not in a supplier list'
    return t + '.'


def _shop_line(s):
    roles = []
    if s['isStockroom']:
        roles.append('the stockroom')
    if s['inSales']:
        roles.append('in the sales')
    if s['inStock']:
        roles.append('counted' if s['counted'] else 'in the stock files')
    t = s['name'] + ': ' + ', '.join(roles)
    others = [x for x in s['spellings'] if x != s['name']]
    if others:
        t += '; also written ' + ', '.join('"' + x + '"' for x in others)
    if s.get('first') is not None:
        t += '; sales ' + H.day_range(s['first'], s['last'])
    return t + '.'


def _together(read, data):
    heading('Putting them together')
    say('  Shops')
    for s in data['shops']:
        wrapped(_shop_line(s), indent=6, first='    ')
    guessed = [m for m in data['matchedByName'] if m['score'] < 1]
    exact = [m for m in data['matchedByName'] if m['score'] >= 1]
    if guessed:
        say('  Product names matched by spelling (check these)')
        for m in guessed:
            wrapped('"' + m['name'] + '" taken as ' + m['toName'] +
                    (' (' + m['to'] + ')' if m['to'] != m['toName'] else '') + ', ' +
                    str(int(round(m['score'] * 100))) + '% alike.', indent=6, first='    ')
    if exact:
        say('  Product names that match once capitals, sizes and short forms (choc, n, &) are set aside')
        wrapped(', '.join('"' + m['name'] + '"' for m in exact) + '.', indent=4, first='    ')
    if data['unmatched']:
        say('  Not on the product list, so left out (match them in the app, or add them to the list)')
        for u in data['unmatched']:
            t = '"' + u['name'] + '": ' + M.plural(u['rows'], 'row') + ' in ' + ', '.join(u['files'])
            if u['suggestion']:
                t += '; closest is ' + u['suggestion']
            wrapped(t + '.', indent=6, first='    ')
    lines = [x for x in (_supplier_line(s, M.DEFAULTS['currency']) for s in data['suppliers']) if x]
    if lines:
        say('  Suppliers')
        for t in lines:
            wrapped(t, indent=6, first='    ')
    catalogue = [p for p in data['products'] if p.get('inCatalogue')]
    sold = set(int(k.split('|')[1]) for k in data['firstSale'])
    say('  Products')
    wrapped(M.plural(len(catalogue), 'product') + ' on the product list; ' + M.count(len(sold)) +
            ' with sales in these files.' if data['hasCatalogue'] else
            'No product list: case sizes, costs and suppliers are unknown, so everything would be ordered in single '
            'units.', indent=6, first='    ')
    warns = [w['text'] for w in data['warnings']]
    if warns:
        say('  Worth a look')
        for w in warns:
            wrapped(w, indent=6, first='    - ')


def cmd_check(args):
    notes = []
    files = I.gather(args.paths, notes)
    read = I.read_all(files, I.today_number())
    say('Order day: what was understood in ' + M.plural(len(read), 'file'))
    data = M.assemble([f for f in read if not f.get('error') and f.get('kind')], {})
    for f in read:
        _file_report(f)
    if any(not f.get('error') and f.get('kind') for f in read):
        _together(read, data)
    print_notes(notes)
    if not I.usable(read, 'sales') or not I.usable(read, 'stock'):
        check_usable(read)
    say()
    if H.double_counted(read):
        folder = len(args.paths) == 1 and os.path.isdir(args.paths[0])
        wrapped('Some sales files overlap. Planning takes each shop-day once, from the newer export, so this is '
                'safe; to keep one tidy history instead, ' +
                ('run python -m order_day weekly ' + _quote(args.paths[0]) if folder else
                 'run python -m order_day merge with the sales files and --out history.csv') + '.')
    wrapped('Ready to plan: python -m order_day plan ' + ' '.join(_quote(p) for p in args.paths))
    return OK


def _quote(p):
    return '"' + p + '"' if ' ' in p else p


# ----- backtest ------------------------------------------------------------------------------------

def parse_levels(text):
    notes = []
    out = []
    for part in (text or '').split(','):
        if part.strip():
            out.append(I._as_level(part.strip(), 'The level "' + part.strip() + '"', notes))
    if not out:
        fail('Give at least one service level, for example --levels 0.9,0.95.')
    return sorted(set(out))


def _bt_row(label, t, cur):
    share = B.met_share(t)
    days = t['days'] or 1
    waste = M.fmt_units(t['wasteUnits'])
    if t['wasteUnits'] >= 0.5 and t['wasteP']:
        waste += ' (' + M.money(int(round(t['wasteP'])), cur) + ')'
    return ('  ' + label.ljust(6) + M.count(int(round(t['sold']))).rjust(8) + M.count(int(round(t['short']))).rjust(8) +
            ('' if share is None else B.pct(share)).rjust(8) + M.count(t['emptyDays']).rjust(8) +
            M.count(t['cases']).rjust(7) + M.money(int(round(t['spendP'])), cur).rjust(13) +
            M.count(int(round(t['heldUnits'] / days))).rjust(9) + '  ' + waste)


def print_backtest(result, data, cur, seconds):
    shops = [s for s in data['shops'] if not s['isStockroom']]
    rooms = [s for s in data['shops'] if s['isStockroom']]
    say('Order day backtest: ' + M.plural(result['weeks'], 'week') + ' replayed, ' +
        H.day_range(result['start'], result['end']) + ' (' + '%.1f' % seconds + ' seconds)')
    wrapped(M.plural(len(shops), 'shop') + (' and a stockroom' if rooms else '') + ', ' +
            M.plural(len([p for p in data['products'] if p.get('inCatalogue')]) or len(data['products']), 'product') +
            '. Every level starts from the same place and sees the same sales; only the spare stock differs. '
            '"Short" is what customers would have bought had the shelf not been empty, "Empty" is how many '
            'times a shop ran out of a product on a day someone wanted it, and "Held" is the average stock at '
            'the end of each day, stockroom included.')
    head = ('  ' + 'Level'.ljust(6) + 'Sold'.rjust(8) + 'Short'.rjust(8) + 'Met'.rjust(8) + 'Empty'.rjust(8) +
            'Cases'.rjust(7) + 'Spend'.rjust(13) + 'Held'.rjust(9) + '  Thrown away')
    groups = [('All products', None)] + [(c, c) for c in result['categories']]
    for title, cat in groups:
        heading(title)
        say(head)
        for level, t in B.figures(result, cat):
            say(_bt_row(B.level_text(level), t, cur))


def cmd_backtest(args):
    levels = parse_levels(args.levels)
    if args.weeks < 1:
        fail('--weeks should be 1 or more.')
    notes = []
    settings = I.load_settings(args.settings, notes) if args.settings else {}
    files = I.gather(args.paths, notes)
    today = I.today_number()
    read = B.combine_sales(I.read_all(files, today), today, notes)
    good = [f for f in read if not f.get('error') and f.get('kind')]
    if not I.usable(read, 'sales'):
        print_files(read)
        print_notes(notes)
        fail('No usable sales among these files, so there is nothing to replay.', NO_DATA)
    if not I.usable(read, 'products'):
        notes.append('No product list: case sizes, costs and shelf lives are unknown, so the replay orders single '
                     'units and nothing goes out of date.')
    data = M.assemble(good, {})
    started = time.time()
    result = B.run(data, settings, levels, args.weeks, notes)
    if result is None:
        fail('Not enough sales history to replay: it needs at least two weeks of sales.', NO_DATA)
    cur = M.with_defaults(settings)['currency']
    print_backtest(result, data, cur, time.time() - started)
    recs = B.recommendations(result, cur)
    heading('What would have worked best')
    for cat, _, sentence in recs:
        wrapped(cat + ': ' + sentence, indent=4, first='  ')
    chosen = {cat: lv for cat, lv, _ in recs if lv is not None}
    try:
        H.write_text(args.out, B.table_csv(result))
    except OSError as e:
        fail('Could not write ' + args.out + ': ' + (e.strerror or str(e)) + '.')
    say()
    wrapped('To plan with these levels, pass a settings file holding ' + json.dumps({'categoryService': chosen}) +
            ' to plan or weekly with --settings' + (' (written to ' + args.save_settings + ')' if args.save_settings
                                                     else ', or add --save-settings settings.json to write it') + '.')
    if args.save_settings:
        save_settings(args.save_settings, chosen)
    say('The full table is in ' + args.out + '.')
    print_notes(notes)
    return OK


def save_settings(path, chosen):
    """Write the recommended levels into a settings file, keeping anything else already in it."""
    current = {}
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as fh:
                current = json.load(fh)
        except (OSError, ValueError):
            fail(path + ' exists but is not a settings file this can add to. Choose another name.')
        if not isinstance(current, dict):
            fail(path + ' exists but is not a settings file this can add to. Choose another name.')
    current['categoryService'] = chosen
    try:
        H.write_text(path, json.dumps(current, indent=2) + '\n')
    except OSError as e:
        fail('Could not write ' + path + ': ' + (e.strerror or str(e)) + '.')


# ----- goods-in: check a delivery against its order ----------------------------------------------

def _order_to_check(args, notes):
    """The order to check: from a saved plan (choosing the supplier) or an order CSV."""
    if args.order:
        text, _ = I.read_text_file(args.order)
        order = M.order_from_csv(text)
        if order.get('error'):
            fail(args.order + ': ' + order['error'])
        return order, {}
    saved = I.load_plan_file(args.plan)
    result = make_plan(saved['files'], saved['choices'], saved['settings'], I.today_number())
    real = [o for o in result['orders'] if o['lines'] and not o.get('placeholder')]
    if not real:
        fail(args.plan + ' has no orders to check a delivery against.')
    if args.supplier:
        want = args.supplier.lower()
        pick = [o for o in real if want in o['name'].lower()]
        if not pick:
            fail('No order from "' + args.supplier + '" in ' + args.plan + '. Its orders are from: ' +
                 ', '.join(o['name'] for o in real) + '.')
        o = pick[0]
    elif len(real) == 1:
        o = real[0]
    else:
        fail(args.plan + ' has orders from ' + ', '.join(o['name'] for o in real) + ': say which with --supplier.')
    return M.order_for_check(result, o), result['settings']


def _read_note(path, notes):
    """The delivery note's records (a CSV, text or .xlsx file)."""
    names = set()
    got = I.gather([path], notes, taken=names)
    if not got:
        fail('Could not read the delivery note ' + path + '.')
    f = got[0]
    note = M.read_file(f['name'], f['text'], {'kind': 'delivery', 'yearHint': I.today_number()})
    if note.get('error'):
        fail(path + ': ' + note['error'])
    return note


def cmd_goods_in(args):
    if not args.plan and not args.order:
        fail('Say which order to check: --plan with the plan file you saved when ordering, or --order with the '
             'order CSV.')
    notes = []
    order, settings = _order_to_check(args, notes)
    cur = M.with_defaults(settings)['currency']
    signature = args.signature if args.signature is not None else M.with_defaults(settings)['signature']
    note = _read_note(args.delivery, notes)
    matched = M.match_delivery(order, note['records'])
    check = M.check_delivery(order, matched['received'], matched['extras'], {'currency': cur})
    say('Order day: delivery from ' + order['supplier'] +
        (' due ' + M.long_day(order['delivery']) if order.get('delivery') is not None else ''))
    say()
    left = note['rowsRead'] - note['rowsUsed']
    wrapped(M.plural(note['rowsRead'], 'row') + ' read from ' + note['name'] +
            (', ' + str(left) + ' left out' if left else '') + '. ' + ' '.join(note['notes'] + matched['notes']))
    say()
    wrapped(M.delivery_summary(check, cur))
    problem_lines = [l for l in check['lines'] if l['status'] not in ('ok', 'cheaper')] + check['extras']
    if problem_lines:
        heading('To raise with ' + order['supplier'])
        for l in problem_lines:
            where = ' (' + l['shop'] + ')' if l['shop'] else ''
            got = M.fmt_units(l['delivered']) + ((' case' if l['delivered'] == 1 else ' cases') if l.get('inCases') else '')
            issues = '; '.join(l['issues'])
            wrapped(l['name'] + where + ': ordered ' + M.fmt_units(l['ordered']) + ', received ' + got + '. ' +
                    issues[:1].upper() + issues[1:] + '.', indent=4, first='  ')
    stem = M.slug(order['supplier']) + ('-' + M.iso_day(order['delivery']) if order.get('delivery') is not None else '')
    out = args.out or '.'
    try:
        os.makedirs(out, exist_ok=True)
        H.write_text(os.path.join(out, 'goods-in-' + stem + '.csv'), M.goods_in_csv(check))
        written = ['goods-in-' + stem + '.csv']
        if check['problems']:
            H.write_text(os.path.join(out, 'delivery-' + stem + '.eml'), M.credit_eml(check, cur, signature))
            written.append('delivery-' + stem + '.eml')
    except OSError as e:
        fail('Could not write into ' + out + ': ' + (e.strerror or str(e)) + '.')
    heading('Written to ' + out)
    for w in written:
        say('  ' + w + ('    the email to the supplier, opens as a draft' if w.endswith('.eml') else
                        '    a line-by-line record of what arrived'))
    print_notes(notes)
    return OK


# ----- the parser -----------------------------------------------------------------------------------

class Parser(argparse.ArgumentParser):
    """argparse with a plain message and exit code 1 for a mistyped command."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print('Order day: ' + message + '. Add --help to see how to use it.', file=sys.stderr)
        raise Stop(PROBLEM)


def _sub(subs, name, summary, description, example):
    """A command with its description wrapped paragraph by paragraph (paragraphs split by a blank line)."""
    text = '\n\n'.join(textwrap.fill(para, 78) for para in description.split('\n\n'))
    return subs.add_parser(name, help=summary, description=text, epilog='Example:\n  ' + example,
                           formatter_class=argparse.RawDescriptionHelpFormatter)


PATHS_HELP = 'files or folders (a folder\'s .csv, .tsv and .txt files are read; folders inside it are not)'


def build_parser():
    p = Parser(prog='python -m order_day', formatter_class=argparse.RawDescriptionHelpFormatter,
               description='Order day plans a small shop\'s supplier orders from its own till exports, a stock '
                           'count, a product list and a supplier list.',
               epilog='Run "python -m order_day COMMAND --help" for each command.\n\n'
                      'Exit codes: 0 when it worked, 1 for a problem with the command or a file,\n'
                      '2 when there were no usable sales or stock count files.')
    subs = p.add_subparsers(dest='command', metavar='COMMAND', parser_class=Parser)

    sp = _sub(subs, 'plan', 'plan the orders and write them into a dated folder',
              'Read the files, plan the orders and write them into a folder: one folder per supplier with the order '
              'as CSV, an email draft and a delivery checklist, plus all the orders, an orders workbook (.xlsx, with '
              'live totals), the working, the moves and pick list, the out-of-date watch, a week sheet for each '
              'shop, a calendar, plan.json (opens in the browser app) and report.html (everything on one '
              'printable page).\n\n'
              'Starting from a plan saved by the app keeps its choices (shops, product matches, settings and '
              'changes typed in). When new files are added to it, the plan is for the day after the last sale '
              'unless --date says otherwise.',
              'python -m order_day plan ../data/sample --date 2026-12-03 --out this-week')
    sp.add_argument('paths', nargs='*', metavar='PATH', help=PATHS_HELP)
    sp.add_argument('--date', help='the day you are ordering, as YYYY-MM-DD (default: the day after the last sale)')
    sp.add_argument('--out', metavar='DIR', help='where to write the files (default: ./order-day-YYYY-MM-DD)')
    sp.add_argument('--settings', metavar='FILE', help='a JSON file of settings, such as {"serviceLevel": 0.9, '
                    '"categoryService": {"Fresh": 0.85}}')
    sp.add_argument('--plan-file', metavar='FILE', help='start from a plan saved by the browser app; files given '
                    'as well are added to it, and one with the same name replaces the saved copy')
    sp.set_defaults(run=cmd_plan)

    sp = _sub(subs, 'weekly', 'merge new sales into the history, then plan',
              'The one command for every order day. Merges the folder\'s sales exports into the history file '
              '(created if missing; overlapping days are taken from the newest export, so nothing counts twice), then '
              'plans from the history and the folder\'s stock count, product list and supplier list, writing the '
              'dated folder as plan does.',
              'python -m order_day weekly ~/Orders --history ~/Orders/history.csv')
    sp.add_argument('folder', metavar='FOLDER', help='the folder you put each week\'s exports and stock count in')
    sp.add_argument('--history', metavar='FILE', help='the sales history to merge into (default: FOLDER/history.csv)')
    sp.add_argument('--out', metavar='DIR', help='where to write the plan (default: ./order-day-YYYY-MM-DD)')
    sp.add_argument('--date', help='the day you are ordering, as YYYY-MM-DD (default: the day after the last sale)')
    sp.add_argument('--settings', metavar='FILE', help='a JSON file of settings, as for plan')
    sp.set_defaults(run=cmd_weekly)

    sp = _sub(subs, 'merge', 'merge overlapping till exports into one sales history',
              'Merge sales exports of any layout into one long CSV (Date, Shop, SKU, Product, Units sold), one row '
              'per shop, product and day. When two files cover the same shop on the same day, that day is taken '
              'only from the file whose dates end latest (the newest export, with any late refunds). If the --out '
              'file already exists it is merged in too, so this week\'s export can be added to last week\'s history.',
              'python -m order_day merge till-week-47.csv till-week-48.csv --out history.csv')
    sp.add_argument('paths', nargs='+', metavar='PATH', help=PATHS_HELP)
    sp.add_argument('--out', metavar='FILE', required=True, help='the history file to write (merged into if it exists)')
    sp.add_argument('--shop', metavar='NAME', help='the shop for files without a shop column (default: the one the '
                    'model would choose from the file\'s title or name)')
    sp.add_argument('--fresh', action='store_true', help='start a new history instead of merging into the --out file')
    sp.set_defaults(run=cmd_merge)

    sp = _sub(subs, 'backtest', 'replay past weeks to find the best spare-stock setting',
              'Answers "which spare-stock setting would have worked best for my shops?" from your own sales. Give '
              'the sales, the product list and the supplier list; a stock count is optional and only shows which '
              'place is the stockroom (its numbers are for today, not for the weeks replayed).\n\n'
              'The last weeks before the last sale are played again, day by day, for each service level. On every '
              'order day (and van day) the model\'s own plan runs on the sales up to the day before and the '
              'replayed stock; its orders arrive after the lead time, its van sends and moves between shops '
              'happen, the real sales are taken off the shelf (a sale with nothing on the shelf is lost) and stock '
              'past its best-before date is thrown away. Every line starts at its order-up-to level; for suppliers '
              'who deliver to the stockroom, the shops start with enough until the van after next and the '
              'stockroom holds the rest.\n\n'
              'Simplifications: past sales stand in for demand, so a day the real shop ran out counts as no '
              'demand; products now discontinued or end of season count as on sale, as they were then; and each '
              'run uses one level for every category, so the advice for a category comes from those runs.',
              'python -m order_day backtest ../data/sample --weeks 8 --levels 0.85,0.9,0.95,0.98')
    sp.add_argument('paths', nargs='+', metavar='PATH', help=PATHS_HELP)
    sp.add_argument('--weeks', type=int, default=8, help='how many weeks to replay (default 8)')
    sp.add_argument('--levels', default='0.85,0.9,0.95,0.98', help='the service levels to try, comma separated '
                    '(default 0.85,0.9,0.95,0.98)')
    sp.add_argument('--out', metavar='FILE', default='backtest.csv', help='where to write the table (default '
                    'backtest.csv)')
    sp.add_argument('--settings', metavar='FILE', help='other settings to plan with (van days, rounding and so on)')
    sp.add_argument('--save-settings', metavar='FILE', help='write the recommended level for each category into '
                    'this settings file, ready for plan --settings')
    sp.set_defaults(run=cmd_backtest)

    sp = _sub(subs, 'check', 'only read the files and say what was understood',
              'Reads the files without planning anything and reports what was understood: each file\'s kind, layout, '
              'columns, rows read and left out (with the first few reasons), the shops found, product names matched '
              'by spelling and names not on the product list. Useful before a first run.',
              'python -m order_day check ../data/messy')
    sp.add_argument('paths', nargs='+', metavar='PATH', help=PATHS_HELP)
    sp.set_defaults(run=cmd_check)

    sp = _sub(subs, 'goods-in', 'check a delivery against its order and draft the credit request',
              'When a delivery arrives, compares the supplier\'s delivery note (CSV, text or .xlsx, quantities in '
              'cases or units, prices per unit or per case) with what was ordered: lines short, over or missing, '
              'items not ordered (often swaps), and prices above your list. Writes a goods-in record CSV and, '
              'when anything needs raising, an email draft asking for a credit.\n\nThe order comes from the plan '
              'file you saved when ordering (--plan, with --supplier when it has several orders) or from an '
              'order CSV saved by the app or by plan (--order).',
              'python -m order_day goods-in --plan plan.json --supplier Tollgate --delivery delivery-note.csv')
    sp.add_argument('--delivery', required=True, metavar='FILE', help='the supplier\'s delivery note or invoice')
    sp.add_argument('--plan', metavar='FILE', help='the plan file saved when the order was placed')
    sp.add_argument('--supplier', metavar='NAME', help='which supplier\'s order to check (part of the name is enough)')
    sp.add_argument('--order', metavar='FILE', help='an order CSV saved by the app or by plan, instead of --plan')
    sp.add_argument('--signature', metavar='TEXT', help='how to sign the email (default: the plan\'s signature)')
    sp.add_argument('--out', metavar='DIR', help='where to write the files (default: this folder)')
    sp.set_defaults(run=cmd_goods_in)
    return p


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
        sys.stderr.reconfigure(errors='replace')
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if not getattr(args, 'run', None):
            parser.print_help()
            return PROBLEM
        return args.run(args)
    except Stop as s:
        return s.code
    except I.InputError as e:
        print(textwrap.fill('Order day: ' + str(e), width=width(), subsequent_indent='  ', break_on_hyphens=False), file=sys.stderr)
        return PROBLEM
    except KeyboardInterrupt:
        print('Order day: stopped.', file=sys.stderr)
        return 130
    except BrokenPipeError:
        # the output was piped into something that stopped reading (such as head): stop quietly
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass
        return PROBLEM
