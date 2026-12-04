"""Command line for the Section 104 model.

Run it from the companion folder:

    cd companion
    python -m section104 report ../data/sample --out /tmp/cgt

or from anywhere with the package on the path:

    PYTHONPATH=companion python -m section104 check data/sample

Exit status: 0 when all is well, 1 when `check` finds a blocking problem or a
statement disagrees (and when `reconcile` finds a disagreement), 2 for bad input
(a missing folder, a file that cannot be read, an empty folder, a bad option).
"""

import argparse
import html
import os
import re
import sys
import textwrap

from . import model as M
from .jscompat import O
from .loader import load_path, apply_person, read_text, unlisted_price_lists, InputError, OUTPUT_MARKER
from .report import build_html

EXIT_OK, EXIT_FAIL, EXIT_INPUT = 0, 1, 2


# ---- Option types --------------------------------------------------------------

def iso_date(s):
    if not re.match(r'^\d{4}-\d{2}-\d{2}\Z', s) or M.parse_date(s) != s:
        raise argparse.ArgumentTypeError('"%s" is not a date: use the form 2026-04-05' % s)
    return s


def amount(s):
    v = M.parse_amount(s)
    if v is None:
        raise argparse.ArgumentTypeError('"%s" is not an amount: use a number such as 34000' % s)
    return v


def tax_year(s):
    m = re.match(r'^(\d{4})-(\d{2})\Z', s)
    if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
        raise argparse.ArgumentTypeError('"%s" is not a tax year: use the form 2025-26' % s)
    return s


# ---- Shared steps --------------------------------------------------------------

def prepare(args, add=None):
    """Load the input, apply the person's figures, and run the model.
    `add(loaded)`, if given, can add files to the project before it runs."""
    loaded = load_path(args.path)
    project = loaded.project
    if add:
        add(loaded)
    apply_person(project, getattr(args, 'income', None), getattr(args, 'band_extension', None), getattr(args, 'losses_before', None))
    if not project.files:
        if loaded.unreadable:
            raise InputError('None of the files could be read: ' + '; '.join('%s %s' % u for u in loaded.unreadable) + '.')
        raise InputError('There is nothing to read in %s.' % args.path)
    as_of = getattr(args, 'as_of', None) or loaded.as_of or M.today_iso()
    run = M.run(project, as_of)
    return loaded, project, run


def person_income(project):
    p = project.get('person') or O()
    if 'income' not in p or p.get('income') is None or p.get('income') == '':
        return None
    v = M.js_number(p.get('income'))
    return None if v != v else v


def text_table(headers, rows, right=()):
    """Rows of strings laid out in columns for the terminal."""
    widths = [len(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    def line(cells):
        return '  '.join((c.rjust(widths[i]) if i in right else c.ljust(widths[i])) for i, c in enumerate(cells)).rstrip()
    out = [line(headers), line(['-' * w for w in widths])]
    out.extend(line(r) for r in rows)
    return '\n'.join(out)


def write_file(folder, name, text, written):
    path = os.path.join(folder, name)
    try:
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
    except OSError as e:
        raise InputError('Could not write %s: %s.' % (path, e.strerror or e))
    written.append(name)


def make_folder(folder):
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise InputError('%s is a file, not a folder.' % folder)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as e:
        raise InputError('Could not make the folder %s: %s.' % (folder, e.strerror or e))
    if not os.path.isdir(folder):
        raise InputError('%s is a file, not a folder.' % folder)


def plain_text(fragment):
    """An HTML sentence such as the headline, as plain text for the terminal."""
    return html.unescape(re.sub(r'<[^>]*>', '', fragment))


def print_notes(loaded):
    for n in loaded.notes:
        print('Note: ' + n)
    for name, reason in loaded.unreadable:
        print('Warning: %s %s.' % (name, reason))


def verdict_text(y):
    if y.mustReport:
        return 'Must report'
    if any(r.must == 'sa' for r in y.reasons):
        return 'Report if in Self Assessment'
    if y.net < 0:
        return 'Loss to claim by ' + M.short_date(y.lossDeadline)
    return 'Nothing to report' if y.disposals else 'No sales'


def broker_table(run):
    """Each year's sales with a broker's own figure: their total against the figure worked out here."""
    rows = []
    for name in run.yearList:
        b = run.years[name].brokerCheck
        if b and b.sales:
            rows.append([name, str(b.sales), M.fmt_money(b.broker), M.fmt_money(b.ours), M.fmt_money(b.diff)])
    if not rows:
        return ''
    return text_table(['Tax year', 'Sales', "Brokers' total", 'Worked out here', 'Difference'], rows, right=(1, 2, 3, 4))


def broker_warnings(run):
    """Years where the brokers' figures differ from the ones here by more than a pound."""
    out = []
    for name in run.yearList:
        b = run.years[name].brokerCheck
        if b and b.sales and abs(b.diff) > 1:
            out.append("%s: your brokers' own figures for %d sale%s come to %s, but with HMRC's matching rules they come to %s, %s %s. "
                       "Use the figures worked out here on your return; the report explains each sale." % (
                           name, b.sales, '' if b.sales == 1 else 's', M.fmt_money(b.broker), M.fmt_money(b.ours), M.fmt_money(abs(b.diff)),
                           'more' if b.diff > 0 else 'less'))
    return out


def years_table(run):
    rows = []
    for name in run.yearList:
        y = run.years[name]
        rows.append([name, str(y.disposals), M.fmt_money(y.net), M.fmt_money(y.taxable), M.fmt_money(y.tax.total) if y.tax else '-', verdict_text(y)])
    return text_table(['Tax year', 'Sales', 'Net gain', 'Taxable gain', 'Est. tax', 'Report?'], rows, right=(1, 2, 3, 4))


# ---- report --------------------------------------------------------------------

def cmd_report(args):
    loaded, project, run = prepare(args)
    if args.year and args.year not in run.years:
        raise InputError('There are no figures for %s. The tax years worked out are %s.' % (args.year, ', '.join(run.yearList)))
    focus = args.year or run.focusYear
    out = args.out or 'section104-report'
    make_folder(out)
    written = []
    write_file(out, OUTPUT_MARKER, 'Written by the Section 104 companion. Folders holding this file are not read as input.\n', [])
    for y in run.yearList:
        write_file(out, 'computation-%s.csv' % y, M.computation_csv(run.match.disposals, y), written)
    write_file(out, 'pool-ledger.csv', M.pool_csv(run.match), written)
    write_file(out, 'ledger.csv', M.ledger_csv(run.ledger, run.match), written)
    for y in run.yearList:
        write_file(out, 'summary-%s.txt' % y, M.summary_text(run, y), written)
    events = [e for y in run.yearList for e in M.reminders_for(run, y)] + M.plan_reminders(run)
    upcoming = [e for e in events if e.date >= run.asOf]
    write_file(out, 'reminders.ics', M.ics_file(upcoming, run.asOf.replace('-', '') + 'T000000Z'), written)
    write_file(out, 'report.html', build_html(run, loaded.unreadable, person_income(project), os.path.basename(os.path.normpath(args.path))), written)

    print(plain_text(M.headline(run, False)))
    print()
    print_notes(loaded)
    c = run.counts
    print('Section 104 report for %s, worked out to %s.' % (args.path, M.long_date(run.asOf)))
    print('Read %d file%s: %d trades, %d sales, %d duplicate%s removed, %d row%s skipped.' % (
        c.files, '' if c.files == 1 else 's', c.trades, c.disposals, c.duplicates, '' if c.duplicates == 1 else 's', c.skipped, '' if c.skipped == 1 else 's'))
    print()
    print(years_table(run))
    broker = broker_table(run)
    if broker:
        print()
        print("Your brokers' own figures, for the sales that have one (brokers use an average cost for every sale):")
        print(broker)
    y = run.years[focus]
    print()
    print('%s (%s):' % (focus, y.long))
    print('  Gains %s, losses %s, net %s; taxable gain %s%s.' % (M.fmt_money(y.gains), M.fmt_money(y.losses), M.fmt_money(y.net), M.fmt_money(y.taxable),
                                                               ', estimated tax ' + M.fmt_money(y.tax.total) if y.tax else ''))
    for r in y.reasons:
        print('  - ' + r.text)
    if person_income(project) is None:
        print('  No income given, so no tax estimate: add --income.')
    blocks = len([p for p in run.problems if p.level == 'block']) + len(loaded.unreadable)
    warns = len([p for p in run.problems if p.level == 'warn'])
    disagree = len([r for r in run.reconcile if not r.ok])
    print()
    print('Problems: %d must be fixed, %d to check%s. Run "check" for the full list.' % (
        blocks, warns, ', %d statement%s disagree%s' % (disagree, '' if disagree == 1 else 's', 's' if disagree == 1 else '') if disagree else ''))
    print('Wrote %d files to %s: %s.' % (len(written), out, ', '.join(written)))
    if len(upcoming) < len(events):
        print('The calendar holds the %d reminders from %s on; %d earlier ones were left out.' % (len(upcoming), M.short_date(run.asOf), len(events) - len(upcoming)))
    return EXIT_OK


# ---- check ---------------------------------------------------------------------

def _section(title, lines):
    print(title)
    if lines:
        for l in lines:
            print('  ' + l)
    else:
        print('  None.')
    print()


def _txn_line(run, t):
    a = run.ledger.assets.get(t.asset) or O()
    name = a.name or t.name or t.ticker
    price = ('%s %s' % (M.js_str(t.price), t.ccy)) if t.price is not None else t.ccy
    return '%s  %s %s %s at %s  (%s line %s)' % (M.short_date(t.date), t.kind, M.fmt_qty(t.qty), name, price, t.file, t.line)


def checked_years(run):
    """Every tax year with sales, and the current one."""
    years = [y for y in run.yearList if run.years[y].disposals]
    if run.planYear not in years:
        years.append(run.planYear)
    return sorted(years)


LEVEL_TAGS = {'ok': '[ok]   ', 'warn': '[warn] ', 'block': '[block]'}
# The checklist item that asks for income: the command line takes it as --income.
INCOME_WANTED = 'No income given yet'


def _item_lines(level, text, width=110):
    """One checklist item, wrapped under its level tag."""
    return textwrap.wrap(text, width=width, initial_indent='  ' + LEVEL_TAGS.get(level, '[%s]' % level) + ' ',
                         subsequent_indent=' ' * 10, break_on_hyphens=False) or ['']


def cmd_check(args):
    loaded, project, run = prepare(args)
    print_notes(loaded)
    print('Checking %s, worked out to %s.' % (args.path, M.long_date(run.asOf)))
    print()
    blocking = set()
    if loaded.unreadable:
        print('Files that could not be opened')
        for u in loaded.unreadable:
            print('\n'.join(_item_lines('block', '%s %s.' % u)))
            blocking.add(('unreadable',) + tuple(u))
        print()
    # The model's checklist for each year: the same checks, in the same order, as the app shows.
    for y in checked_years(run):
        rd = M.readiness(run, y)
        print('%s (%s): %d of %d checks clear' % (y, run.years[y].long, rd.ok, rd.total))
        for x in rd['items']:
            text = '%s. %s' % (x.title, x.text)
            if x.title == INCOME_WANTED:
                text += ' Here, give it with --income N (for example --income 34000).'
            print('\n'.join(_item_lines(x.level, text)))
            if x.level == 'block':
                blocking.add((x.title, x.text))
        print()
    print('Details')
    print()
    skipped = []
    for r in run.reads:
        for s in r.skipped:
            skipped.append('%s line %s: %s.  [%s]' % (r.name, s.line, s.reason, s.raw))
    if skipped:
        _section('Rows that were skipped', skipped)
    fx = []
    for ccy in M.jkeys(run.ledger.fxNeeded):
        for t in run.ledger.fxNeeded[ccy]:
            fx.append(_txn_line(run, t) + ': no %s rate' % ccy)
    if fx:
        fx.append('Add a Bank of England rates file (DATE and XUDLUSS columns) or Date, Currency, Rate.')
        _section('Trades with no exchange rate', fx)
    short = ['%s, sale %d on %s: sold %s more than your files show you holding.' % (d.assetName, d.n, M.short_date(d.date), M.fmt_qty(d.short))
             for d in run.match.disposals if d.short]
    if short:
        _section('Sales of more than you held', short)
    dis = []
    for r in run.reconcile:
        if r.ok:
            continue
        dis.append('%s (%s, as at %s):' % (r.file, r.account, M.short_date(r.asOf)))
        for x in r.rows:
            if not x.ok:
                dis.append('  %s: statement %s, your files %s. %s' % (x.name, M.fmt_qty(x.statement), M.fmt_qty(x.files), x.text))
    if dis:
        _section('Statements that disagree with your files', dis)
    other = ['[%s] %s' % (M.js_str(p.level), p.text) for p in run.problems
             if p.level != 'block' and not (p.level == 'warn' and p.file)]
    other += ['[warn] ' + w for w in broker_warnings(run)]
    other += ['[decision] ' + d.text for d in run.ledger.decisions]
    other += ['[check] "%s" might be the same holding as %s.' % (s.aName, s.bName) for s in run.ledger.suggestions]
    _section('Other things to look at', other)
    blocks = len(blocking)
    disagree = len([r for r in run.reconcile if not r.ok])
    if blocks or disagree:
        bits = []
        if blocks:
            bits.append('%d blocking problem%s' % (blocks, '' if blocks == 1 else 's'))
        if disagree:
            bits.append('%d statement%s that disagree%s' % (disagree, '' if disagree == 1 else 's', 's' if disagree == 1 else ''))
        print('Not ready to file: %s.' % ' and '.join(bits))
        return EXIT_FAIL
    print('Ready: no blocking problems, and every statement agrees with your files.')
    return EXIT_OK


# ---- harvest -------------------------------------------------------------------

PRICE_HEADS = ['price', 'pricegbp', 'price£', 'pricep', 'pricepence', 'pricegbx', 'lastprice', 'currentprice', 'close', 'closeprice', 'closingprice',
               'last', 'mid', 'midprice', 'bid', 'unitprice', 'pricepershare', 'priceshare', 'sharepricegbp', 'marketprice', 'quote']
_PENCE_HEAD = re.compile(r'\(p\)|pence|gbx', re.I)


def read_prices(path):
    """Prices in pounds from a CSV with Ticker, ISIN or Name and a Price column."""
    try:
        text, _ = read_text(path)
    except OSError as e:
        raise InputError('Could not open the prices file %s: %s.' % (path, e.strerror or e))
    parsed = M.parse_csv(text)
    rows = parsed.rows
    ids = set(M.SYN.asset) | set(M.SYN.isin) | set(M.SYN.name)
    hi = -1
    for i, r in enumerate(rows[:40]):
        sq = [M.squash(c) for c in r.cells]
        if any(s in PRICE_HEADS for s in sq) and any(s in ids for s in sq):
            hi = i
            break
    if hi < 0:
        raise InputError('The prices file %s needs a header row naming a price column (such as Price) and Ticker, ISIN or Name.' % path)
    headers = [M.clean(c) for c in rows[hi].cells]
    sq = [M.squash(h) for h in headers]
    pi = next(sq.index(h) for h in PRICE_HEADS if h in sq)
    ti, ii, ni = M.find_col(headers, 'asset'), M.find_col(headers, 'isin'), M.find_col(headers, 'name')
    ci = M.find_col(headers, 'priceCcy')
    pence_col = bool(_PENCE_HEAD.search(headers[pi]))
    entries, notes = [], []
    for r in rows[hi + 1:]:
        if M.is_blank_row(r.cells):
            continue
        a = M.parse_amount(M.at(r.cells, pi), full=True, decimal_comma=parsed.delimiter == ';', allow_decimal_comma=True)
        label = M.cell(r.cells, ti) or M.cell(r.cells, ii) or M.cell(r.cells, ni)
        if not a:
            notes.append('line %d (%s): no price it could read' % (r.line, label or 'no name'))
            continue
        ccy = M.cell(r.cells, ci).upper() if ci >= 0 else ''
        v = a.value
        if not a.pence and (pence_col or ccy == 'GBX'):
            v = v / 100
        elif a.ccy and a.ccy != 'GBP' or (ccy and ccy not in ('GBP', 'GBX')):
            notes.append('line %d (%s): the price is not in pounds, so it was left out' % (r.line, label))
            continue
        tk = M.cell(r.cells, ti)
        isin = M.norm_isin(M.cell(r.cells, ii)) or M.norm_isin(tk)
        entries.append(O(line=r.line, ticker='' if M.norm_isin(tk) else M.norm_ticker(tk), isin=isin, name=M.cell(r.cells, ni), price=v))
    if not entries:
        raise InputError('No prices could be read from %s.' % path)
    return entries, notes


def price_for(h, entries):
    for e in entries:
        if e.isin and h.isin and e.isin == h.isin:
            return e
    for e in entries:
        if e.ticker and (e.ticker == h.ticker or h.asset in ('T:' + e.ticker, 'C:' + e.ticker)):
            return e
    for e in entries:
        if e.name and M.name_similarity(e.name, h.name) >= 0.75:
            return e
    return None


def short_note(note):
    if note.startswith('No price'):
        return 'no price given'
    if note.startswith('The price is at or below'):
        return 'below average cost: selling makes a loss'
    if note.startswith('Even one share'):
        return 'one share is over the target'
    return ''


def cmd_harvest(args):
    def add_price_lists(loaded):
        loaded.project.files.extend(unlisted_price_lists(loaded))
    # --prices comes first; without it, a price list among the files (or beside a manifest) gives the prices.
    loaded, project, run = prepare(args, None if args.prices else add_price_lists)
    lists = [r.name for r in run.reads if r.kind == 'prices' and not r.error]
    if args.prices:
        entries, notes = read_prices(args.prices)
        price_of = lambda h: price_for(h, entries)
    else:
        if not run.priceList:
            if lists:
                raise InputError('None of the prices in %s are for your holdings. Give the prices with --prices prices.csv '
                                 '(Ticker, ISIN or Name, and a Price column in pounds).' % ', '.join(lists))
            raise InputError('harvest needs today\'s prices: give --prices prices.csv (Ticker, ISIN or Name, and a Price column in pounds), '
                             'or put a price list in the folder.')
        notes = []
        price_of = lambda h: run.priceList.get(h.asset)
    year = run.years[run.planYear]
    target = args.target if args.target is not None else year.aeaLeft
    fee = args.fee or 0
    pct = (args.pct or 0) / 100.0
    sell_date = args.sell_date or run.asOf
    end, safe_from = M.add_days(sell_date, 30), M.add_days(sell_date, 31)
    print_notes(loaded)
    for n in notes:
        print('Note: prices file ' + n + '.')
    if args.prices and lists:
        print('Note: the prices come from %s (--prices), not from %s.' % (args.prices, ', '.join(lists)))
    if not args.prices:
        used = [n for n in lists if any(v.file == n for v in run.priceList.values())]
        print('Prices from %s (give --prices to use others).' % ', '.join(used))
    print('Tax year %s: net gains so far %s, allowance left %s.' % (run.planYear, M.fmt_money(year.net), M.fmt_money(year.aeaLeft)))
    if args.target is None and target <= 0:
        print('There is no allowance left this tax year, so there is no tax-free gain to take. Use --target to choose a gain anyway.')
    print('Target gain per holding: %s. Selling on %s; outside an ISA it is safe to buy the same shares again from %s.' % (
        M.fmt_money(target), M.short_date(sell_date), M.short_date(safe_from)))
    if fee or pct:
        print('Dealing costs: %s a sale plus %s%% of the sale.' % (M.fmt_money(fee), M.js_str(args.pct or 0)))
    print()
    csv_rows, rows = [], []
    for h in run.holdings:
        if not (h.qty > 1e-9):
            continue
        e = price_of(h)
        regs = M.regular_buys(run.ledger.trades, h.asset, run.asOf)
        catches = []
        for rg in regs:
            hit = [d for d in rg.next if sell_date <= d <= end]
            if hit:
                catches.append((rg, hit[0]))
        actual = [t for t in run.ledger.trades if t.asset == h.asset and t.kind == 'buy' and sell_date < t.date <= end]
        regular_text = '; '.join('%s every %s, next %s' % (rg.label, rg.every, M.short_date(M.at(rg.next, 0))) for rg in regs)
        watch = ['%s around %s' % (rg.label, M.short_date(d)) for rg, d in catches] + ['purchase in your files on %s' % M.short_date(t.date) for t in actual]
        res = M.shares_for_gain(h, e.price, target, fee, pct) if e else None
        sell_qty = proceeds = gain = per_share = real_gain = None
        everything = ''
        if not e:
            note = 'No price for this holding in the prices file.'
        elif res is None:
            note = 'The price must be above zero.'
        elif res.loss:
            per_share, gain = res.perShare, res.gain
            note = 'The price is at or below your average cost: selling everything would make a loss of %s.' % M.fmt_money(-res.gain)
        else:
            per_share, sell_qty, gain, proceeds = res.perShare, res.qty, res.gain, res.proceeds
            everything = 'Yes' if res.all else 'No'
            note = 'Selling all of it still stays within the target.' if res.all else ''
            if res.qty <= 0:
                note = 'Even one share would make a gain above the target.'
            if (catches or actual) and res.qty > 0:
                sim = M.plan_sales(run.ledger, [O(asset=h.asset, date=sell_date, qty=res.qty, price=e.price, fee=fee, pct=pct)], project.get('person'), run.asOf)
                if sim.results:
                    real_gain = sim.results[0].gain
                note = (note + ' ' if note else '') + 'Buy no more until %s, or the sale is matched with the new shares.' % M.short_date(safe_from)
        csv_rows.append([h.name, h.ticker or '', h.isin or '', M.num_q(h.qty), M.r2(h.avg), e.price if e else '', per_share if per_share is not None else '',
                         M.num_q(sell_qty) if sell_qty is not None else '', proceeds if proceeds is not None else '', gain if gain is not None else '', everything,
                         regular_text, '; '.join(watch), real_gain if real_gain is not None else '', safe_from if watch else '', note])
        rows.append([h.name[:34], M.fmt_qty(h.qty), M.fmt_money(h.avg), M.fmt_money(e.price) if e else '-',
                     M.fmt_qty(sell_qty) if sell_qty is not None else '-', M.fmt_money(gain) if gain is not None else '-',
                     ('within 30 days: ' + '; '.join(watch)) if watch else short_note(note)])
    if not rows:
        print('There are no holdings left in your taxable accounts.')
        return EXIT_OK
    out = args.out or 'harvest-%s.csv' % run.planYear
    folder = os.path.dirname(out)
    if folder:
        make_folder(folder)
    text = M.to_csv(['Holding', 'Ticker', 'ISIN', 'Quantity held', 'Average cost (GBP)', 'Price (GBP)', 'Gain per share (GBP)', 'Quantity to sell',
                     'Proceeds (GBP)', 'Gain (GBP)', 'Sells the whole holding', 'Regular purchases', 'Purchases within 30 days of the sale',
                     'Gain if those purchases go ahead (GBP)', 'Safe to buy again from', 'Note'], csv_rows)
    try:
        with open(out, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
    except OSError as e:
        raise InputError('Could not write %s: %s.' % (out, e.strerror or e))
    print(text_table(['Holding', 'Held', 'Avg cost', 'Price', 'Sell', 'Gain', 'Watch out'], rows, right=(1, 2, 3, 4, 5)))
    print()
    print('Each row is a choice on its own: gains from several holdings share the same allowance.')
    print('Wrote %s.' % out)
    return EXIT_OK


# ---- merge ---------------------------------------------------------------------

def cmd_merge(args):
    loaded, project, run = prepare(args)
    out = args.out or 'ledger.csv'
    folder = os.path.dirname(out)
    if folder:
        make_folder(folder)
    try:
        with open(out, 'w', encoding='utf-8', newline='') as fh:
            fh.write(M.ledger_csv(run.ledger, run.match))
    except OSError as e:
        raise InputError('Could not write %s: %s.' % (out, e.strerror or e))
    print_notes(loaded)
    led = run.ledger
    n_trades = len([t for t in led.trades if t.kind in ('buy', 'sell')])
    n_splits = len([t for t in led.trades if t.kind == 'split'])
    n_income = len([t for t in led.trades if t.kind == 'income'])
    files = len([r for r in run.reads if r.kind == 'trades' and not r.error])
    parts = ['%d trade%s' % (n_trades, '' if n_trades == 1 else 's'), '%d split%s or exchange%s' % (n_splits, '' if n_splits == 1 else 's', '' if n_splits == 1 else 's')]
    if n_income:
        parts.append('%d entr%s of fund income added to cost' % (n_income, 'y' if n_income == 1 else 'ies'))
    print('Merged %s from %d file%s into %s.' % (', '.join(parts[:-1]) + ' and ' + parts[-1], files, '' if files == 1 else 's', out))
    print()
    if led.duplicates:
        print('Removed as duplicates (%d):' % len(led.duplicates))
        rows = []
        def where(t):
            return '%s line %s' % (t.file, t.line) if t.line else '%s (split lines)' % t.file
        for d in led.duplicates:
            t, o = d.txn, d.of
            name = (led.assets.get(t.asset) or O()).name or t.name
            q = M.fmt_qty(t.ratio) + ':1' if t.kind == 'split' else ('' if t.kind == 'dividend' else M.fmt_qty(t.qty))
            rows.append([t.date, t.kind.capitalize(), q, name[:32], where(t), where(o)])
        print(text_table(['Date', 'Type', 'Quantity', 'Holding', 'Removed', 'Same as'], rows, right=(2,)))
    else:
        print('No duplicates were found.')
    left = []
    if led.taxFree:
        left.append('%d trade%s in tax-free accounts (ISA, SIPP), which have no capital gains' % (len(led.taxFree), '' if len(led.taxFree) == 1 else 's'))
    nfx = sum(len(v) for v in led.fxNeeded.values())
    if nfx:
        left.append('%d trade%s with no exchange rate (%s): add a rates file' % (nfx, '' if nfx == 1 else 's', ', '.join(M.jkeys(led.fxNeeded))))
    if led.transfers:
        n = len(led.transfers)
        left.append('1 transfer, which is not a sale or a purchase' if n == 1 else '%d transfers, which are not sales or purchases' % n)
    if led.dividends:
        left.append('%d dividend%s' % (len(led.dividends), '' if len(led.dividends) == 1 else 's'))
    bad = [r.name for r in run.reads if r.error] + [u[0] for u in loaded.unreadable]
    if bad:
        left.append('files that could not be read: ' + ', '.join(bad))
    if run.counts.skipped:
        left.append('%d row%s that could not be read (run "check" to see them)' % (run.counts.skipped, '' if run.counts.skipped == 1 else 's'))
    if left:
        print()
        print('Left out of the ledger:')
        for l in left:
            print('  - ' + l + '.')
    return EXIT_OK


# ---- reconcile -----------------------------------------------------------------

def cmd_reconcile(args):
    loaded, project, run = prepare(args)
    print_notes(loaded)
    if not run.reconcile:
        raise InputError('No holdings statement was found in %s. Add a positions or holdings export (columns such as Ticker and Quantity) to compare.' % args.path)
    any_bad = False
    for r in run.reconcile:
        print('%s, for %s, as at %s: %s' % (r.file, r.account, M.long_date(r.asOf) or 'the last trade', 'agrees' if r.ok else 'DISAGREES'))
        rows = [[x.name[:36], M.fmt_qty(x.statement), M.fmt_qty(x.files), M.fmt_qty(x.diff), x.text] for x in r.rows]
        print(text_table(['Holding', 'Statement', 'Your files', 'Difference', 'Result'], rows, right=(1, 2, 3)))
        print()
        any_bad = any_bad or not r.ok
    print('Some statements disagree with your files.' if any_bad else 'Every statement agrees with your files.')
    return EXIT_FAIL if any_bad else EXIT_OK


# ---- Parser --------------------------------------------------------------------

def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('path', help='a folder of exports, a project file saved from the app, a manifest.json, or one CSV or Excel file')
    common.add_argument('--as-of', type=iso_date, metavar='YYYY-MM-DD', help='work to this date (default: the manifest date, else today)')
    person = argparse.ArgumentParser(add_help=False)
    person.add_argument('--income', type=amount, metavar='N', help='taxable income for the year, for the tax estimate')
    person.add_argument('--band-extension', type=amount, metavar='N', help='pension or Gift Aid payments that extend the basic rate band')
    person.add_argument('--losses-before', type=amount, metavar='N', help='capital losses brought forward from before the first year')

    p = argparse.ArgumentParser(prog='section104', description='UK capital gains from broker exports, with the share matching rules '
                                '(same day, next 30 days, Section 104 pool). The same model as the Section 104 browser app.',
                                epilog='Exit status: 0 all well; 1 a check failed or a statement disagrees; 2 bad input. '
                                'From the repository root run it as: PYTHONPATH=companion python -m section104 ...')
    p.add_argument('--version', action='version', version='section104 companion, model ' + M.VERSION)
    sub = p.add_subparsers(dest='command', metavar='command')

    r = sub.add_parser('report', parents=[common, person], help='write the computation, ledgers, summaries, reminders and an HTML report',
                       description='Work out every tax year and write computation-<year>.csv, pool-ledger.csv, ledger.csv, summary-<year>.txt, '
                       'reminders.ics and report.html into the output folder.')
    r.add_argument('--year', type=tax_year, metavar='YYYY-YY', help='the tax year to summarise on screen (default: the last finished year with sales)')
    r.add_argument('--out', metavar='DIR', help='output folder (default: section104-report)')
    r.set_defaults(func=cmd_report)

    c = sub.add_parser('check', parents=[common, person], help='a pre-filing gate: list every problem, exit 1 if any blocks filing',
                       description='List files that could not be read, skipped rows, trades with no exchange rate, sales of more than you held '
                       'and statements that disagree. Exits with status 1 if anything blocks filing.')
    c.set_defaults(func=cmd_check)

    h = sub.add_parser('harvest', parents=[common, person], help='how much of each holding to sell to use the allowance left',
                       description='For every holding, the number of shares to sell for a gain equal to the annual exempt amount left this tax year '
                       '(or --target), and the regular purchases that would catch the sale under the 30-day rule.')
    h.add_argument('--prices', metavar='prices.csv', help='current prices in pounds: Ticker, ISIN or Name, and Price '
                   '(default: a price list in the folder, such as data/sample/prices-2026-12-04.csv)')
    h.add_argument('--target', type=amount, metavar='N', help='gain to aim for (default: the allowance left this tax year)')
    h.add_argument('--fee', type=amount, metavar='N', help='dealing fee per sale in pounds')
    h.add_argument('--pct', type=amount, metavar='N', help='dealing charge as a percentage of the sale, for example 0.5')
    h.add_argument('--sell-date', type=iso_date, metavar='YYYY-MM-DD', help='the day you would sell (default: the as-of date)')
    h.add_argument('--out', metavar='FILE', help='CSV to write (default: harvest-<year>.csv)')
    h.set_defaults(func=cmd_harvest)

    m = sub.add_parser('merge', parents=[common], help='merge overlapping exports into one clean, de-duplicated ledger CSV',
                       description='Read every export, drop trades that appear in more than one file, and write one ledger in the template layout.')
    m.add_argument('--out', metavar='FILE', help='CSV to write (default: ledger.csv)')
    m.set_defaults(func=cmd_merge)

    k = sub.add_parser('reconcile', parents=[common], help='compare each holdings statement with what your files add up to',
                       description='Compare every holdings statement found with the trades in the files, account by account. Exits 1 if any disagree.')
    k.set_defaults(func=cmd_reconcile)
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return EXIT_INPUT
    try:
        return args.func(args)
    except InputError as e:
        print('section104: ' + str(e), file=sys.stderr)
        return EXIT_INPUT
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:  # the reader went away, as with `| head`
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass
        return 141
    except Exception as e:  # a fault in this tool, not in the input: say so briefly
        if os.environ.get('SECTION104_DEBUG'):
            raise
        print('section104: something went wrong inside the tool (%s: %s). Set SECTION104_DEBUG=1 to see the details.' % (type(e).__name__, e), file=sys.stderr)
        return 3
