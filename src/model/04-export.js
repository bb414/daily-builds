// ---------------------------------------------------------------------------
// Part 4: what you take away. Purchase orders as CSV, email drafts and text,
// the moves as a pick list, the full working, a calendar and a plan file.
// ---------------------------------------------------------------------------

function slug(s) {
  return String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'order';
}

function orderFileName(result, o, ext) {
  return 'order-' + slug(o.name) + '-' + isoDay(o.sched.orderDay) + '.' + ext;
}

function deliverToName(result, o) {
  if (o.deliversTo === 'stockroom' && result.room >= 0) return result.shops[result.room].name;
  if (o.deliversTo === 'stockroom') return 'Stockroom';
  return 'Each shop';
}

function orderRows(result, o) {
  const rows = [];
  for (const l of o.lines) {
    rows.push([o.name, isoDay(o.sched.orderDay), isoDay(o.sched.delivery), l.pooled ? deliverToName(result, o) : l.shopName,
      l.sku, l.name, l.cases, l.caseSize, l.units, plainMoney(l.costP), plainMoney(l.lineP)]);
  }
  return rows;
}

const ORDER_HEADER = ['Supplier', 'Order day', 'Delivery day', 'Deliver to', 'SKU', 'Product', 'Cases', 'Case size',
  'Units', 'Unit cost', 'Line cost'];

function orderCSV(result, o) {
  return toCSV([ORDER_HEADER].concat(orderRows(result, o)));
}

function allOrdersCSV(result) {
  let rows = [ORDER_HEADER];
  for (const o of result.orders) if (o.lines.length) rows = rows.concat(orderRows(result, o));
  return toCSV(rows);
}

function groupByShop(o) {
  const groups = [];
  const at = Object.create(null);
  for (const l of o.lines) {
    const k = l.pooled ? '*' : l.shopName;
    if (at[k] == null) { at[k] = groups.length; groups.push({ name: l.pooled ? null : l.shopName, lines: [] }); }
    groups[at[k]].lines.push(l);
  }
  return groups;
}

// The order written out, ready to paste into an email or a supplier's portal.
function orderText(result, o) {
  const cur = result.settings.currency;
  const sig = String(result.settings.signature || '').trim();
  const out = [];
  out.push('Hello,');
  out.push('');
  out.push('Please could we order the following for delivery on ' + longDay(o.sched.delivery) + '.');
  out.push('');
  const groups = groupByShop(o);
  for (const g of groups) {
    out.push('Deliver to: ' + (g.name || deliverToName(result, o)));
    for (const l of g.lines) {
      const qty = l.caseSize > 1 ? l.cases + ' x case of ' + l.caseSize : l.units + ' x';
      out.push('  ' + padRight(qty, 16) + ' ' + l.name + (l.sku ? ' (' + l.sku + ')' : ''));
    }
    out.push('');
  }
  out.push('Total: ' + plural(o.cases, 'case') + ', ' + plural(o.units, 'unit') + (o.totalP ? ', ' + money(o.totalP, cur) + ' at our list prices' : '') + '.');
  out.push('');
  out.push('Thank you,');
  if (sig) out.push(sig);
  return out.join('\n') + '\n';
}

function padRight(s, n) { s = String(s); while (s.length < n) s += ' '; return s; }

// An email draft that opens in Outlook, Apple Mail or Thunderbird ready to send.
function orderEml(result, o) {
  const headers = [];
  if (o.email) headers.push('To: ' + o.email);
  headers.push('Subject: Order for delivery on ' + longDay(o.sched.delivery));
  headers.push('X-Unsent: 1');
  headers.push('MIME-Version: 1.0');
  headers.push('Content-Type: text/plain; charset=utf-8');
  headers.push('Content-Transfer-Encoding: 8bit');
  return headers.join('\r\n') + '\r\n\r\n' + orderText(result, o).replace(/\n/g, '\r\n');
}

function movesCSV(result) {
  const rows = [['Day', 'From', 'To', 'SKU', 'Product', 'Units', 'Why', 'Cost value']];
  for (const m of result.moves) {
    const p = result.products[m.product];
    rows.push([isoDay(result.planDate), result.shops[m.from].name, result.shops[m.to].name, p.sku, p.name, fmtUnits(m.qty),
      m.reason, plainMoney(m.valueP)]);
  }
  for (const s of result.sends) {
    const p = result.products[s.product];
    rows.push([isoDay(s.day), result.room >= 0 ? result.shops[result.room].name : 'Stockroom', result.shops[s.to].name, p.sku,
      p.name, fmtUnits(s.qty), s.reason, plainMoney(s.valueP)]);
  }
  return toCSV(rows);
}

// A pick list for whoever drives the van, grouped by where it is collected from.
function movesText(result) {
  const out = [];
  const groups = {};
  const order = [];
  const add = (from, to, line, day) => {
    const k = day + '|' + from + '|' + to;
    if (!groups[k]) { groups[k] = []; order.push(k); }
    groups[k].push(line);
  };
  for (const m of result.moves) {
    const p = result.products[m.product];
    add(result.shops[m.from].name, result.shops[m.to].name, fmtUnits(m.qty) + ' x ' + p.name, result.planDate);
  }
  for (const s of result.sends) {
    const p = result.products[s.product];
    add(result.room >= 0 ? result.shops[result.room].name : 'Stockroom', result.shops[s.to].name, fmtUnits(s.qty) + ' x ' + p.name, s.day);
  }
  if (!order.length) return 'No stock to move.\n';
  order.sort((a, b) => {
    const da = +a.split('|')[0];
    const db = +b.split('|')[0];
    return da - db || (a < b ? -1 : a > b ? 1 : 0);
  });
  let lastDay = null;
  for (const k of order) {
    const [day, from, to] = k.split('|');
    if (day !== lastDay) { if (lastDay != null) out.push(''); out.push('Stock to move on ' + longDay(+day)); lastDay = day; }
    out.push('');
    out.push(from + ' to ' + to + ':');
    for (const l of groups[k]) out.push('  ' + l);
  }
  return out.join('\n') + '\n';
}

function expiryCSV(result) {
  const rows = [['Shop', 'SKU', 'Product', 'Units likely to go out of date', 'Best before', 'Cost value']];
  for (const x of result.expiry) {
    const p = result.products[x.product];
    rows.push([result.shops[x.shop].name, p.sku, p.name, x.qty, isoDay(x.bestBefore), plainMoney(x.valueP)]);
  }
  return toCSV(rows);
}

const STATUS_WORDS = {
  out: 'Out of stock', short: 'Runs out before the delivery', order: 'On this order', ok: 'Enough', over: 'More than needed',
  dead: 'Not selling', stopped: 'Not reordered', nocount: 'Not counted',
};

// Every line with the numbers behind it, for checking in a spreadsheet.
function planCSV(result) {
  const rows = [['Shop', 'SKU', 'Product', 'Supplier', 'Status', 'Sells a day', 'Days used', 'Out-of-stock days left out',
    'On hand now', 'Moved in', 'Moved out', 'From stockroom', 'Runs out', 'Next delivery', 'Delivery after',
    'Needed between deliveries', 'Spare kept', 'To buy (units)', 'Cases on this order', 'Units on this order',
    'Likely out of date', 'Why']];
  const nm = (l) => result.products[l.product].name;
  const sorted = result.lines.slice().sort((a, b) => a.shop - b.shop || (nm(a) < nm(b) ? -1 : nm(a) > nm(b) ? 1 : 0));
  for (const l of sorted) {
    const p = result.products[l.product];
    const e = l.ev || {};
    rows.push([result.shops[l.shop].name, p.sku, p.name, result.suppliers[l.supplier].name, STATUS_WORDS[l.status] || l.status,
      round2(l.rate), l.demand.n, l.demand.stockout.length, fmtUnits(l.onHandAfterMoves), fmtUnits(l.moveIn),
      fmtUnits(l.moveOut), fmtUnits(l.sendIn), l.runOut != null ? isoDay(l.runOut) : '', e.A1 != null ? isoDay(e.A1) : '',
      e.A2 != null ? isoDay(e.A2) : '', e.muCycle != null ? round1(e.muCycle) : '', e.floor != null ? round1(e.floor) : '',
      l.direct && e.qraw != null ? round1(e.qraw) : '', l.direct ? l.cases : '', l.direct ? l.units : '', l.atRisk || 0,
      l.reasons.join(' ')]);
  }
  return toCSV(rows);
}

function icsText(s) {
  return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
}

function utf8Len(ch) {
  const c = ch.codePointAt(0);
  return c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
}

// Calendar lines longer than 75 bytes continue on the next line after a space.
function foldLine(line) {
  const parts = [];
  let cur = '';
  let bytes = 0;
  for (const ch of Array.from(line)) {
    const n = utf8Len(ch);
    const limit = parts.length ? 74 : 75;
    if (bytes + n > limit) { parts.push(cur); cur = ''; bytes = 0; }
    cur += ch;
    bytes += n;
  }
  parts.push(cur);
  return parts.join('\r\n ');
}

function icsDate(z) { return isoDay(z).replace(/-/g, ''); }

// Order days and deliveries as all-day calendar events.
function calendarICS(result) {
  const cur = result.settings.currency;
  const stamp = icsDate(result.planDate) + 'T000000Z';
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Order day//Purchase orders//EN', 'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH', 'X-WR-CALNAME:Orders and deliveries'];
  const ev = (day, uid, summary, desc) => {
    lines.push('BEGIN:VEVENT');
    lines.push('UID:' + uid + '@order-day.local');
    lines.push('DTSTAMP:' + stamp);
    lines.push('DTSTART;VALUE=DATE:' + icsDate(day));
    lines.push('DTEND;VALUE=DATE:' + icsDate(day + 1));
    lines.push(foldLine('SUMMARY:' + icsText(summary)));
    if (desc) lines.push(foldLine('DESCRIPTION:' + icsText(desc)));
    lines.push('TRANSP:TRANSPARENT');
    lines.push('END:VEVENT');
  };
  for (const o of result.orders) {
    if (!o.lines.length || o.placeholder) continue;
    const what = plural(o.cases, 'case') + (o.totalP ? ', ' + money(o.totalP, cur) : '');
    ev(o.sched.orderDay, isoDay(o.sched.orderDay) + '-order-' + slug(o.name), 'Order from ' + o.name + ' (' + what + ')',
      'Send the order to ' + o.name + (o.email ? ' (' + o.email + ')' : '') + ' for delivery on ' + longDay(o.sched.delivery) + '.');
    const listing = o.lines.map((l) => l.cases + ' x ' + l.name + (l.pooled ? '' : ' for ' + l.shopName)).join('\n');
    ev(o.sched.delivery, isoDay(o.sched.delivery) + '-delivery-' + slug(o.name), 'Delivery from ' + o.name + ' (' + what + ')',
      'Check it against the order:\n' + listing);
  }
  if (result.moves.length) {
    ev(result.planDate, isoDay(result.planDate) + '-moves', 'Move stock between shops (' + plural(result.moves.length, 'line') + ')', movesText(result).trim());
  }
  if (result.sends.length) {
    const d = result.sends[0].day;
    ev(d, isoDay(d) + '-van', 'Van from the stockroom (' + plural(result.sends.length, 'line') + ')', '');
  }
  lines.push('END:VCALENDAR');
  return lines.join('\r\n') + '\r\n';
}

// A checklist for when the delivery arrives.
function receivingText(result, o) {
  const out = ['Delivery from ' + o.name + ' due ' + longDay(o.sched.delivery), ''];
  for (const g of groupByShop(o)) {
    out.push((g.name || deliverToName(result, o)) + ':');
    for (const l of g.lines) out.push('  [ ] ' + l.cases + ' x ' + l.name + (l.caseSize > 1 ? ' (' + l.units + ' units)' : '') + '   received: ____   best before: ________');
    out.push('');
  }
  out.push('Short, damaged or swapped items: note them here and ask for a credit.');
  return out.join('\n') + '\n';
}

// ----- plan files ------------------------------------------------------------

function projectJSON(state) {
  return JSON.stringify({ app: 'order-day', version: VERSION, savedAt: state.savedAt || '', files: state.files.map((f) => ({
    name: f.name, text: f.text, kind: f.kind || null, mapping: f.mapping || null, ignored: !!f.ignored })),
  choices: state.choices || {}, settings: state.settings || {} }, null, 1);
}

function readProject(text) {
  let obj;
  try { obj = JSON.parse(text); } catch (e) { return { error: 'This is not an Order day plan file (it is not valid JSON).' }; }
  if (!obj || obj.app !== 'order-day' || !Array.isArray(obj.files)) return { error: 'This is not an Order day plan file.' };
  if (obj.version > VERSION) return { error: 'This plan file was saved by a newer version of Order day.' };
  return { files: obj.files.filter((f) => f && typeof f.name === 'string' && typeof f.text === 'string'),
    choices: obj.choices || {}, settings: obj.settings || {}, savedAt: obj.savedAt || '' };
}

const TEMPLATES = {
  sales: 'Date,Shop,SKU,Product,Units sold\r\n02/12/2026,High Street,TF-SC150,Salted caramel fudge 150g,6\r\n',
  stock: 'Shop,SKU,Product,On hand,Best before,On order\r\nHigh Street,TF-SC150,Salted caramel fudge 150g,7,29/12/2026,\r\n',
  products: 'SKU,Product,Category,Supplier,Case size,Cost price,Shelf life (days),Min on shelf,Status\r\nTF-SC150,Salted caramel fudge 150g,Fudge,Tollgate Fudge Kitchen,12,2.10,35,4,Active\r\n',
  suppliers: 'Supplier,Email,Order days,Lead time (days),Minimum order,Delivers to\r\nTollgate Fudge Kitchen,orders@example.com,"Mon, Thu",2,120,Each shop\r\n',
  adjustments: 'From,To,Shop,Applies to,Change,Note\r\n12/12/2026,24/12/2026,All,All,+30%,Christmas rush\r\n',
};

// Everything the plan decided, in a fixed shape, so the Python companion can be checked
// against this model number for number.
function canonical(result) {
  const r9 = (x) => (x == null ? null : Math.round(x * 1e9) / 1e9);
  const pn = (i) => result.products[i].sku || result.products[i].name;
  return {
    planDate: isoDay(result.planDate),
    shops: result.shops.map((s) => ({ name: s.name, stockroom: s.isStockroom, counted: s.counted })),
    lines: result.lines.map((l) => ({ shop: result.shops[l.shop].name, product: pn(l.product), status: l.status,
      rate: r9(l.rate), phi: r9(l.phi), onHand: r9(l.onHandAfterMoves), moveIn: r9(l.moveIn), moveOut: r9(l.moveOut),
      sendIn: r9(l.sendIn), runOut: l.runOut == null ? null : isoDay(l.runOut), cases: l.cases, atRisk: l.atRisk || 0,
      stockout: l.demand.stockout.map(isoDay), outliers: l.demand.outlier.map((o) => isoDay(o.day)), reasons: l.reasons })),
    orders: result.orders.filter((o) => o.lines.length).map((o) => ({ supplier: o.name, orderDay: isoDay(o.sched.orderDay),
      delivery: isoDay(o.sched.delivery), totalP: o.totalP, status: o.status, notes: o.notes,
      lines: o.lines.map((l) => ({ shop: l.shopName, product: l.sku || l.name, cases: l.cases, units: l.units, lineP: l.lineP, reasons: l.reasons })) })),
    moves: result.moves.map((m) => ({ product: pn(m.product), from: result.shops[m.from].name, to: result.shops[m.to].name, qty: r9(m.qty), kind: m.kind, reason: m.reason })),
    sends: result.sends.map((x) => ({ product: pn(x.product), to: result.shops[x.to].name, qty: r9(x.qty), day: isoDay(x.day) })),
    expiry: result.expiry.map((x) => ({ shop: result.shops[x.shop].name, product: pn(x.product), qty: x.qty, bestBefore: isoDay(x.bestBefore) })),
    warnings: result.warnings.map((w) => w.text),
    checks: result.checks.map((c) => c.level + ': ' + c.text),
    suppliers: result.suppliers.map((s) => ({ name: s.name, deliversTo: s.deliversTo, leadDays: s.leadDays, leadWorking: !!s.leadWorking, deliveryDays: s.deliveryDays || null })),
    summary: result.summary,
    unmatched: result.data.unmatched.map((u) => ({ key: u.key, rows: u.rows, suggestion: u.suggestion })),
    files: result.files.map((f) => ({ name: f.name, kind: f.kind, layout: f.layout, rowsRead: f.rowsRead, rowsUsed: f.rowsUsed,
      problems: f.problems.length, error: f.error || null })),
  };
}

const API = {
  VERSION: VERSION, DEFAULTS: DEFAULTS, KINDS: KINDS, ROLE_LABELS: ROLE_LABELS, KIND_ROLES: KIND_ROLES,
  STATUS_WORDS: STATUS_WORDS, TEMPLATES: TEMPLATES, WEEKDAYS: WEEKDAYS, NO_SUPPLIER: NO_SUPPLIER,
  dayNumber: dayNumber, civil: civil, weekday: weekday, isoDay: isoDay, ukDay: ukDay, longDay: longDay,
  shortDay: shortDay, parseIsoDay: parseIsoDay, dateParts: dateParts, parseDate: parseDate, dateOrderFor: dateOrderFor,
  parseNumber: parseNumber, toPence: toPence, money: money, plainMoney: plainMoney, fmtUnits: fmtUnits, plural: plural,
  round1: round1, nameTokens: nameTokens, normName: normName, nameScore: nameScore, similarText: similarText,
  editDistance: editDistance, shopKey: shopKey, looksLikeStockroom: looksLikeStockroom, parseCSV: parseCSV,
  toCSV: toCSV, detectDelimiter: detectDelimiter, zFor: zFor, normalCdf: normalCdf, mapColumns: mapColumns,
  detectTable: detectTable, readFile: readFile, parseOrderDays: parseOrderDays, parseLeadTime: parseLeadTime,
  parseChange: parseChange, splitPastedLine: splitPastedLine, adjustmentFromForm: adjustmentFromForm,
  assemble: assemble, plan: plan, run: run, simulate: simulate, schedule: schedule, headline: headline, heroLine: heroLine,
  describeMult: describeMult, orderCSV: orderCSV, allOrdersCSV: allOrdersCSV, orderText: orderText,
  orderEml: orderEml, orderFileName: orderFileName, movesCSV: movesCSV, movesText: movesText, expiryCSV: expiryCSV,
  planCSV: planCSV, calendarICS: calendarICS, receivingText: receivingText, projectJSON: projectJSON,
  readProject: readProject, deliverToName: deliverToName, slug: slug, canonical: canonical, count: count, xlsxSheets: xlsxSheets, sheetFileNames: sheetFileNames,
};
