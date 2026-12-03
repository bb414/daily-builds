// ---------------------------------------------------------------------------
// Part 2: reading the files people actually have.
// Each file is recognised by its column headings, whatever they are called and
// in whatever order, then read row by row. Every row that cannot be used is
// kept with the reason, so the person can see exactly what was left out.
// ---------------------------------------------------------------------------

const KINDS = {
  sales: 'Sales',
  stock: 'Stock count',
  products: 'Product list',
  suppliers: 'Supplier list',
  adjustments: 'Calendar changes',
  delivery: 'Delivery note',
};

// Column names people use, best first. Matching ignores case and punctuation.
const ROLE_ALIASES = {
  date: ['date', 'sale date', 'sales date', 'transaction date', 'business date', 'trading date', 'date sold',
    'created at', 'paid at', 'order date', 'day', 'datetime', 'date time', 'timestamp', 'time stamp'],
  qty: ['qty', 'quantity', 'units sold', 'qty sold', 'quantity sold', 'units', 'items sold', 'sold',
    'lineitem quantity', 'line item quantity', 'item quantity', 'no sold', 'number sold', 'sales qty', 'sales units',
    'unit sales', 'volume'],
  product: ['product', 'item', 'item name', 'product name', 'lineitem name', 'line item name', 'description',
    'product description', 'item description', 'title', 'product title', 'article', 'name'],
  sku: ['sku', 'item code', 'product code', 'lineitem sku', 'line item sku', 'variant sku', 'code', 'plu',
    'barcode', 'ean', 'upc', 'item id', 'product id', 'article number', 'ref', 'reference', 'stock code'],
  shop: ['store', 'shop', 'location', 'outlet', 'branch', 'site', 'store name', 'shop name', 'location name',
    'outlet name', 'venue', 'store location', 'deliver to', 'delivery address'],
  variant: ['variant', 'variant name', 'price point name', 'option', 'option1 value', 'size'],
  type: ['receipt type', 'transaction type', 'event type', 'line type', 'sale type', 'financial status', 'status',
    'type'],
  receipt: ['receipt number', 'receipt no', 'receipt', 'transaction id', 'order id', 'order number', 'order',
    'invoice', 'ticket', 'name'],
  cancelled: ['cancelled at', 'canceled at', 'voided', 'void', 'cancelled'],
  onhand: ['on hand', 'in stock', 'stock on hand', 'soh', 'qty on hand', 'quantity on hand', 'current stock',
    'stock level', 'closing stock', 'counted qty', 'count', 'stock', 'available', 'inventory', 'qty', 'quantity',
    'units'],
  expiry: ['best before', 'best before date', 'bbe', 'bb', 'expiry', 'expiry date', 'expires', 'use by', 'sell by',
    'date code'],
  onorder: ['on order', 'incoming', 'ordered', 'due in', 'in transit', 'on the way', 'expected', 'pending'],
  due: ['due', 'due date', 'arrives', 'arriving', 'delivery date', 'eta', 'expected date'],
  counted: ['counted', 'count date', 'counted on', 'stock date', 'date counted', 'as of', 'as at', 'stocktake date',
    'date'],
  category: ['category', 'department', 'product type', 'group', 'section', 'range', 'type'],
  supplier: ['supplier', 'supplier name', 'vendor', 'vendor name', 'wholesaler', 'supplied by', 'source'],
  casesize: ['case size', 'case qty', 'case quantity', 'pack size', 'pack qty', 'units per case', 'per case',
    'units per pack', 'outer', 'outer qty', 'order multiple', 'multiple', 'case', 'pack', 'inner'],
  cost: ['cost price', 'unit cost', 'cost', 'buy price', 'cost per unit', 'trade price', 'wholesale price',
    'purchase price', 'cost ex vat', 'unit price'],
  price: ['sell price', 'selling price', 'retail price', 'rrp', 'sale price', 'price'],
  shelflife: ['shelf life days', 'shelf life', 'best before days', 'life days', 'days life', 'shelf days',
    'expiry days', 'life'],
  minshelf: ['min on shelf', 'min stock', 'minimum stock', 'min display', 'display min', 'facings', 'par', 'min qty',
    'minimum', 'min'],
  status: ['status', 'range status', 'lifecycle', 'active', 'state'],
  email: ['email', 'e mail', 'order email', 'email address', 'contact email'],
  orderdays: ['order days', 'order day', 'ordering days', 'order on', 'order schedule', 'when to order', 'days',
    'schedule'],
  leadtime: ['lead time days', 'lead time', 'lead days', 'lead', 'days to deliver', 'delivery days'],
  minorder: ['minimum order', 'min order', 'minimum order value', 'min order value', 'mov', 'minimum spend',
    'minimum'],
  deliversto: ['delivers to', 'deliver to', 'delivered to', 'delivery to', 'delivery point', 'ship to', 'drop',
    'delivery'],
  deliverydays: ['delivers on', 'delivery days', 'delivery weekdays', 'deliveries on', 'delivery day', 'delivers'],
  contact: ['contact', 'contact name', 'rep'],
  notes: ['notes', 'note', 'comments', 'comment'],
  from: ['from', 'start', 'start date', 'from date', 'begins', 'date'],
  to: ['to', 'end', 'end date', 'to date', 'until', 'ends'],
  target: ['applies to', 'product', 'category', 'what', 'item', 'scope', 'products'],
  change: ['change', 'uplift', 'multiplier', 'adjustment', 'effect', 'factor', 'percent'],
  label: ['note', 'notes', 'reason', 'label', 'event', 'description'],
  delivered: ['qty delivered', 'quantity delivered', 'delivered', 'qty received', 'received', 'qty shipped', 'shipped',
    'despatched', 'dispatched', 'qty despatched', 'picked', 'supplied', 'qty supplied', 'cases', 'qty', 'quantity', 'units'],
  uom: ['uom', 'unit of measure', 'unit', 'units of', 'pack type', 'sold as', 'per'],
  charged: ['unit price', 'price each', 'unit cost', 'net price', 'price', 'cost', 'case price', 'price per case', 'rate'],
};

// Which roles each kind of file uses, in the order they claim columns.
const KIND_ROLES = {
  sales: ['date', 'qty', 'sku', 'product', 'shop', 'variant', 'type', 'receipt', 'cancelled'],
  stock: ['shop', 'sku', 'product', 'onhand', 'expiry', 'onorder', 'due', 'counted'],
  products: ['sku', 'product', 'category', 'supplier', 'casesize', 'cost', 'price', 'shelflife', 'minshelf', 'status'],
  suppliers: ['supplier', 'email', 'orderdays', 'leadtime', 'minorder', 'deliversto', 'deliverydays', 'contact', 'notes'],
  adjustments: ['from', 'to', 'shop', 'target', 'change', 'label'],
  delivery: ['sku', 'product', 'delivered', 'uom', 'charged', 'shop', 'expiry'],
};

const ROLE_LABELS = {
  date: 'Date', qty: 'Units sold', product: 'Product', sku: 'SKU or code', shop: 'Shop', variant: 'Variant',
  type: 'Sale or refund', receipt: 'Receipt or order', cancelled: 'Cancelled', onhand: 'On hand',
  expiry: 'Best before', onorder: 'On order', due: 'Due', counted: 'Counted on', category: 'Category',
  supplier: 'Supplier', casesize: 'Case size', cost: 'Cost price', price: 'Sell price', shelflife: 'Shelf life (days)',
  minshelf: 'Min on shelf', status: 'Status', email: 'Email', orderdays: 'Order days', leadtime: 'Lead time (days)',
  minorder: 'Minimum order', deliversto: 'Delivers to', deliverydays: 'Delivers on', contact: 'Contact', notes: 'Notes', from: 'From', to: 'To',
  target: 'Applies to', change: 'Change', label: 'Note', delivered: 'Delivered', uom: 'Cases or units', charged: 'Price charged',
};

const REQUIRED = {
  sales: [['date'], ['qty'], ['product', 'sku']],
  stock: [['onhand'], ['product', 'sku']],
  products: [['product', 'sku']],
  suppliers: [['supplier']],
  adjustments: [['from'], ['change']],
  delivery: [['delivered'], ['product', 'sku']],
};

function aliasRank(header, role) {
  const h = normHeader(header);
  if (!h) return null;
  const list = ROLE_ALIASES[role];
  for (let i = 0; i < list.length; i++) if (h === list[i]) return i;
  // header contains a whole alias, e.g. "Qty (units)" or "Store location name"
  for (let i = 0; i < list.length; i++) {
    const a = list[i];
    if (a.length >= 3 && (' ' + h + ' ').indexOf(' ' + a + ' ') >= 0) return 100 + i;
  }
  return null;
}

// Give each role the column that matches it best; each column is used once.
function mapColumns(header, kind) {
  const roles = KIND_ROLES[kind];
  const cands = [];
  for (let c = 0; c < header.length; c++) {
    for (let r = 0; r < roles.length; r++) {
      const rank = aliasRank(header[c], roles[r]);
      if (rank != null) cands.push({ col: c, role: roles[r], rank: rank, order: r });
    }
  }
  cands.sort((a, b) => a.rank - b.rank || a.order - b.order || a.col - b.col);
  const mapping = {};
  const usedCols = new Set();
  for (const x of cands) {
    if (mapping[x.role] != null || usedCols.has(x.col)) continue;
    mapping[x.role] = x.col;
    usedCols.add(x.col);
  }
  return mapping;
}

function hasRequired(mapping, kind) {
  return REQUIRED[kind].every((alts) => alts.some((r) => mapping[r] != null));
}

function dateHeaderCount(row) {
  let n = 0;
  for (const c of row) {
    const p = dateParts(c);
    if (p && p.kind !== 'serial') n++;
  }
  return n;
}

// Scores a header row for each kind; distinctive columns count for more.
const DISTINCTIVE = {
  sales: { date: 2, qty: 2, receipt: 2, type: 1, variant: 1, cancelled: 1 },
  stock: { onhand: 3, expiry: 2, onorder: 2, due: 1, counted: 1 },
  products: { casesize: 3, cost: 2, supplier: 1, shelflife: 2, minshelf: 1, price: 1, category: 1, status: 1 },
  suppliers: { supplier: 1, orderdays: 3, leadtime: 3, minorder: 2, deliversto: 2, email: 1 },
  adjustments: { from: 1, to: 1, change: 3, target: 1, label: 1 },
  delivery: { delivered: 1, charged: 1, uom: 1 },
};

function scoreHeader(row, kind) {
  const mapping = mapColumns(row, kind);
  if (!hasRequired(mapping, kind)) return { score: 0, mapping: mapping };
  let s = 0;
  for (const role of Object.keys(mapping)) {
    const w = DISTINCTIVE[kind][role] || 0.5;
    const exact = aliasRank(row[mapping[role]], role) < 100;
    s += exact ? w : w * 0.6;
  }
  if (kind === 'suppliers' && mapping.orderdays == null && mapping.leadtime == null && mapping.minorder == null &&
    mapping.deliversto == null) s = 0;
  if (kind === 'products' && mapping.casesize == null && mapping.cost == null && mapping.supplier == null &&
    mapping.shelflife == null) s = 0;
  if (kind === 'stock' && aliasRank(row[mapping.onhand], 'onhand') >= ROLE_ALIASES.onhand.indexOf('qty') &&
    mapping.expiry == null && mapping.onorder == null && mapping.counted == null && mapping.shop == null) s *= 0.5;
  if (kind === 'adjustments' && aliasRank(row[mapping.change], 'change') == null) s = 0;
  return { score: s, mapping: mapping };
}

// Look at a parsed table and work out what it is and where its header row is.
function detectTable(rows) {
  const top = Math.min(rows.length, 15);
  let best = { kind: null, score: 0, headerRow: -1, mapping: {}, layout: 'long' };
  for (let i = 0; i < top; i++) {
    const r = rows[i];
    if (isBlankRow(r) || r.filter((c) => c !== '').length < 2) continue;
    // a sheet with one column per day
    const dates = dateHeaderCount(r);
    if (dates >= 5) {
      const score = 10 + dates / 100;
      if (score > best.score) best = { kind: 'sales', score: score, headerRow: i, mapping: wideMapping(r), layout: 'wide' };
      continue;
    }
    for (const kind of Object.keys(KIND_ROLES)) {
      if (kind === 'delivery') continue; // delivery notes are only read when the person loads one as such
      const sc = scoreHeader(r, kind);
      if (sc.score > best.score) best = { kind: kind, score: sc.score, headerRow: i, mapping: sc.mapping, layout: 'long' };
    }
  }
  if (!best.kind) {
    // one column per shop: a product column and several number columns
    const wide = detectWideStock(rows);
    if (wide) return wide;
  }
  return best;
}

function wideMapping(header) {
  const mapping = { dates: [] };
  for (let c = 0; c < header.length; c++) {
    const p = dateParts(header[c]);
    if (p && p.kind !== 'serial') { mapping.dates.push(c); continue; }
    const h = normHeader(header[c]);
    if (mapping.sku == null && aliasRank(header[c], 'sku') != null) { mapping.sku = c; continue; }
    if (mapping.shop == null && aliasRank(header[c], 'shop') != null) { mapping.shop = c; continue; }
    if (/^(total|sum|week total|grand total|average|avg)$/.test(h)) continue;
    if (mapping.product == null && h) mapping.product = c;
  }
  return mapping;
}

function detectWideStock(rows) {
  for (let i = 0; i < Math.min(rows.length, 10); i++) {
    const r = rows[i];
    if (isBlankRow(r)) continue;
    let productCol = null;
    let skuCol = null;
    for (let c = 0; c < r.length; c++) {
      if (skuCol == null && aliasRank(r[c], 'sku') != null) skuCol = c;
      else if (productCol == null && aliasRank(r[c], 'product') != null) productCol = c;
    }
    if (productCol == null && skuCol == null) continue;
    const shopCols = [];
    for (let c = 0; c < r.length; c++) {
      if (c === productCol || c === skuCol || !r[c]) continue;
      const h = normHeader(r[c]);
      if (/^(total|sum|notes?|comments?)$/.test(h)) continue;
      let numeric = 0;
      let filled = 0;
      for (let k = i + 1; k < Math.min(rows.length, i + 40); k++) {
        const v = (rows[k] || [])[c];
        if (v == null || v === '') continue;
        filled++;
        if (parseNumber(v) != null) numeric++;
      }
      if (filled === 0 || numeric / filled >= 0.8) shopCols.push(c);
    }
    if (shopCols.length >= 1) {
      return { kind: 'stock', score: 1, headerRow: i, layout: 'wide',
        mapping: { product: productCol, sku: skuCol, shops: shopCols } };
    }
  }
  return null;
}

// Pasted notes such as "salted caramel fudge - 7" or "Brownies x6".
function looksLikePastedList(rows) {
  const filled = rows.filter((r) => !isBlankRow(r));
  if (!filled.length) return false;
  const single = filled.filter((r) => r.filter((c) => c !== '').length <= 1).length;
  return single / filled.length >= 0.8;
}

function splitPastedLine(line) {
  const s = String(line || '').trim();
  if (!s) return null;
  let m = /^(.*?)[\s:=\-–,]*\bx\s*(\d+(?:\.\d+)?)\s*$/i.exec(s);
  if (m && m[1].trim()) return { name: m[1].trim(), qty: parseFloat(m[2]) };
  m = /^(.*?\D)[\s:=\-–,]+(\d+(?:\.\d+)?)\s*(units?|pcs?|bags?|boxes?|tins?)?\s*$/i.exec(s);
  if (m && m[1].trim()) return { name: m[1].replace(/[\s:=\-–,]+$/, '').trim(), qty: parseFloat(m[2]) };
  m = /^(\d+(?:\.\d+)?)\s*(x\s+|\s+)(.+)$/i.exec(s);
  if (m) return { name: m[3].trim(), qty: parseFloat(m[1]) };
  return { name: s, qty: null };
}

function cell(row, col) {
  if (col == null || !row) return '';
  const v = row[col];
  return v == null ? '' : String(v).trim();
}

const SKIP_NAMES = /^(total|totals|grand total|sub ?total|subtotal|sum|summary|net total|report total)\b/i;

function problem(list, row, reason, text) {
  list.push({ row: row, reason: reason, text: text == null ? '' : String(text).slice(0, 120) });
}

// Read one file. kindOverride and mappingOverride come from the person's choices in the app.
function readFile(name, text, opts) {
  const o = opts || {};
  const out = { name: name, kind: null, layout: 'long', mapping: {}, header: [], headerRow: -1, records: [],
    problems: [], notes: [], rowsRead: 0, rowsUsed: 0, shopHint: '', dateOrder: 'dmy', delimiter: ',' };
  if (looksBinary(text)) {
    out.error = 'This does not look like a text or CSV file. Save it from your spreadsheet as CSV (comma separated) and try again.';
    return out;
  }
  const parsed = parseCSV(text);
  out.delimiter = parsed.delimiter;
  const rows = parsed.rows;
  while (rows.length && isBlankRow(rows[rows.length - 1])) rows.pop();
  if (!rows.length) { out.error = 'The file is empty.'; return out; }
  out.shopHint = name;
  if (o.kind === 'stock-list' || (!o.kind && looksLikePastedList(rows))) {
    return readPastedStock(out, rows, o);
  }
  let det = detectTable(rows);
  if (o.kind && o.kind !== det.kind) {
    // the person says what the file is: find the best header row for that kind
    det = { kind: o.kind, score: 0, headerRow: -1, mapping: {}, layout: 'long' };
    for (let i = 0; i < Math.min(rows.length, 15); i++) {
      if (o.kind === 'sales' && dateHeaderCount(rows[i]) >= 5) {
        det = { kind: 'sales', score: 9, headerRow: i, mapping: wideMapping(rows[i]), layout: 'wide' };
        break;
      }
      const sc = scoreHeader(rows[i], o.kind);
      const loose = mapColumns(rows[i], o.kind);
      const n = Object.keys(loose).length;
      if (sc.score > det.score || (det.headerRow < 0 && n >= 1)) {
        det = { kind: o.kind, score: sc.score || n / 100, headerRow: i, mapping: loose, layout: 'long' };
      }
    }
    if (det.headerRow < 0 && o.kind === 'stock') {
      const wide = detectWideStock(rows);
      if (wide) det = wide;
    }
    if (det.headerRow < 0) {
      // nothing matched: take the first row with two filled cells as the header and let the person map it
      for (let i = 0; i < Math.min(rows.length, 15); i++) {
        if (rows[i].filter((c) => c !== '').length >= 2) { det = { kind: o.kind, score: 0, headerRow: i, mapping: {}, layout: 'long' }; break; }
      }
    }
  }
  if (!det.kind || det.headerRow < 0) {
    out.error = 'Could not recognise this file. It needs a header row with columns such as Date, Product and Units sold (sales), Product and On hand (a stock count), or SKU, Supplier and Case size (a product list). You can download a template from this page.';
    return out;
  }
  out.kind = det.kind;
  out.layout = det.layout;
  out.headerRow = det.headerRow;
  out.header = rows[det.headerRow];
  out.mapping = o.mapping && o.mapping.__layout === det.layout ? stripMeta(o.mapping) : det.mapping;
  // a title above the header often names the shop, e.g. "Market Hall daily sales"
  const titles = rows.slice(0, det.headerRow).map((r) => r.filter(Boolean).join(' ')).filter(Boolean);
  if (titles.length) out.shopHint = titles.join(' ') + ' ' + name;
  const body = rows.slice(det.headerRow + 1);
  const firstRow = det.headerRow + 2; // 1-based row numbers as a spreadsheet shows them
  if (!body.some((r) => !isBlankRow(r))) {
    out.error = 'There is nothing under the headings in this file.';
    return out;
  }
  if (!hasRequired(out.mapping, out.kind) && out.layout === 'long') {
    const missing = REQUIRED[out.kind].filter((alts) => !alts.some((r) => out.mapping[r] != null))
      .map((alts) => alts.map((r) => ROLE_LABELS[r]).join(' or '));
    out.error = 'Missing a column for ' + missing.join(', ') + '. Choose which column holds it below.';
    out.needsMapping = true;
    return out;
  }
  if (out.kind === 'sales' && out.layout === 'wide') return readWideSales(out, body, firstRow, o);
  if (out.kind === 'sales') return readSales(out, body, firstRow, o);
  if (out.kind === 'stock' && out.layout === 'wide') return readWideStock(out, body, firstRow, o);
  if (out.kind === 'stock') return readStock(out, body, firstRow, o);
  if (out.kind === 'products') return readProducts(out, body, firstRow);
  if (out.kind === 'suppliers') return readSuppliers(out, body, firstRow);
  if (out.kind === 'adjustments') return readAdjustments(out, body, firstRow, o);
  if (out.kind === 'delivery') return readDelivery(out, body, firstRow, o);
  return out;
}

function stripMeta(m) {
  const c = {};
  for (const k of Object.keys(m)) if (k !== '__layout') c[k] = m[k];
  return c;
}

function readSales(out, body, firstRow, o) {
  const mp = out.mapping;
  const dateValues = body.map((r) => cell(r, mp.date)).filter(Boolean).slice(0, 2000);
  const ord = dateOrderFor(dateValues);
  out.dateOrder = ord.order;
  if (ord.note) out.notes.push(ord.note);
  let lastReceipt = null;
  let carried = {};
  let refunds = 0;
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    // order-level fields are often only on the first line of an order: carry them down
    const receipt = cell(r, mp.receipt);
    if (receipt && receipt !== lastReceipt) { carried = {}; lastReceipt = receipt; }
    const get = (role) => {
      const v = cell(r, mp[role]);
      if (v) { if (receipt) carried[role] = v; return v; }
      return receipt && carried[role] ? carried[role] : '';
    };
    const name0 = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    const first = cell(r, 0);
    if (SKIP_NAMES.test(name0) || SKIP_NAMES.test(first)) { problem(out.problems, rowNo, 'A total row, not a sale', r.join(' ')); continue; }
    if (!name0 && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    const cancelled = get('cancelled');
    if (cancelled) { problem(out.problems, rowNo, 'Cancelled, so not counted', name0 || sku); continue; }
    const typ = get('type').toLowerCase();
    if (/void|cancel/.test(typ)) { problem(out.problems, rowNo, 'Voided, so not counted', name0 || sku); continue; }
    const day = parseDate(get('date'), out.dateOrder, o.yearHint);
    if (day == null) { problem(out.problems, rowNo, 'Could not read the date "' + get('date') + '"', name0 || sku); continue; }
    const qRaw = cell(r, mp.qty);
    let qty = parseNumber(qRaw);
    if (qty == null) {
      const w = wordNumber(qRaw);
      problem(out.problems, rowNo, qRaw ? 'Could not read the quantity "' + qRaw + '"' + (w != null ? ' (written as a word: type ' + w + ' instead)' : '') : 'No quantity', name0 || sku);
      continue;
    }
    if (/refund|return/.test(typ) && qty > 0) { qty = -qty; refunds++; } else if (qty < 0) refunds++;
    let name = name0;
    const variant = cell(r, mp.variant);
    if (variant && !/^(regular|default|default title|standard|none|-)$/i.test(variant) &&
      name.toLowerCase().indexOf(variant.toLowerCase()) < 0) name = name + ' ' + variant;
    const shop = cell(r, mp.shop);
    out.records.push({ day: day, shop: shop, sku: sku, name: name, qty: qty, row: rowNo });
    out.rowsUsed++;
  }
  if (refunds) out.notes.push(plural(refunds, 'refund') + ' taken off the sales.');
  if (mp.shop == null) out.notes.push('No shop column: every sale is put against one shop, chosen below.');
  return finishSales(out);
}

function finishSales(out) {
  if (out.records.length) {
    let lo = out.records[0].day;
    let hi = lo;
    for (const r of out.records) { if (r.day < lo) lo = r.day; if (r.day > hi) hi = r.day; }
    out.firstDay = lo;
    out.lastDay = hi;
  }
  return out;
}

function readWideSales(out, body, firstRow, o) {
  const mp = out.mapping;
  const header = out.header;
  const ord = dateOrderFor(mp.dates.map((c) => header[c]));
  out.dateOrder = ord.order;
  if (ord.note) out.notes.push(ord.note);
  const days = mp.dates.map((c) => parseDate(header[c], out.dateOrder, o.yearHint));
  const badCols = mp.dates.filter((c, k) => days[k] == null);
  if (badCols.length) out.notes.push(plural(badCols.length, 'date column') + ' could not be read and were left out.');
  // a column that is blank all the way down is a day the shop was shut
  const shut = new Set();
  mp.dates.forEach((c, k) => {
    if (days[k] == null) return;
    const any = body.some((r) => !isBlankRow(r) && !SKIP_NAMES.test(cell(r, mp.product)) && cell(r, c) !== '');
    if (!any) shut.add(days[k]);
  });
  if (shut.size) out.notes.push(plural(shut.size, 'day') + ' with every cell blank read as closed.');
  out.closedDays = Array.from(shut).sort((a, b) => a - b);
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    if (SKIP_NAMES.test(name) || SKIP_NAMES.test(sku)) { problem(out.problems, rowNo, 'A total row, not a product', name); continue; }
    if (!name && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    let used = false;
    mp.dates.forEach((c, k) => {
      const z = days[k];
      if (z == null || shut.has(z)) return;
      const v = cell(r, c);
      if (v === '') return;
      const q = parseNumber(v);
      if (q == null) { problem(out.problems, rowNo, 'Could not read "' + v + '" for ' + shortDay(z), name || sku); return; }
      out.records.push({ day: z, shop: cell(r, mp.shop), sku: sku, name: name, qty: q, row: rowNo });
      used = true;
    });
    if (used) out.rowsUsed++;
  }
  return finishSales(out);
}

function readStock(out, body, firstRow, o) {
  const mp = out.mapping;
  const expVals = body.map((r) => cell(r, mp.expiry)).filter(Boolean)
    .concat(body.map((r) => cell(r, mp.due)).filter(Boolean))
    .concat(body.map((r) => cell(r, mp.counted)).filter(Boolean));
  const ord = dateOrderFor(expVals);
  out.dateOrder = ord.order;
  let negatives = 0;
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    if (SKIP_NAMES.test(name) || SKIP_NAMES.test(cell(r, 0))) { problem(out.problems, rowNo, 'A total row, not a product', name); continue; }
    if (!name && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    const qRaw = cell(r, mp.onhand);
    let qty = qRaw === '' ? null : parseNumber(qRaw);
    if (qty == null) {
      problem(out.problems, rowNo, qRaw ? 'Could not read the count "' + qRaw + '"' : 'No count', name || sku);
      continue;
    }
    if (qty < 0) { negatives++; qty = 0; }
    const expRaw = cell(r, mp.expiry);
    let expiry = null;
    if (expRaw) {
      expiry = parseDate(expRaw, out.dateOrder, o.yearHint);
      if (expiry == null) problem(out.problems, rowNo, 'Could not read the best-before date "' + expRaw + '", so it is treated as undated', name || sku);
    }
    const ooRaw = cell(r, mp.onorder);
    let onOrder = 0;
    if (ooRaw) {
      const v = parseNumber(ooRaw);
      if (v == null) problem(out.problems, rowNo, 'Could not read the on-order quantity "' + ooRaw + '"', name || sku);
      else onOrder = Math.max(0, v);
    }
    const due = cell(r, mp.due) ? parseDate(cell(r, mp.due), out.dateOrder, o.yearHint) : null;
    const counted = cell(r, mp.counted) ? parseDate(cell(r, mp.counted), out.dateOrder, o.yearHint) : null;
    out.records.push({ shop: cell(r, mp.shop), sku: sku, name: name, qty: qty, expiry: expiry, onOrder: onOrder,
      due: due, counted: counted, row: rowNo });
    out.rowsUsed++;
  }
  if (negatives) out.notes.push(plural(negatives, 'negative count') + ' (sold before it was booked in) counted as none.');
  if (mp.shop == null) out.notes.push('No shop column: the count is put against one shop, chosen below.');
  return out;
}

function readWideStock(out, body, firstRow) {
  const mp = out.mapping;
  out.notes.push('One column per shop: ' + mp.shops.map((c) => out.header[c]).join(', ') + '.');
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    if (SKIP_NAMES.test(name)) { problem(out.problems, rowNo, 'A total row, not a product', name); continue; }
    if (!name && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    let used = false;
    for (const c of mp.shops) {
      const v = cell(r, c);
      if (v === '') continue;
      const q = parseNumber(v);
      if (q == null) { problem(out.problems, rowNo, 'Could not read "' + v + '" for ' + out.header[c], name || sku); continue; }
      out.records.push({ shop: out.header[c], sku: sku, name: name, qty: Math.max(0, q), expiry: null, onOrder: 0,
        due: null, counted: null, row: rowNo });
      used = true;
    }
    if (used) out.rowsUsed++;
  }
  out.notes.push('Blank cells are left out rather than counted as none.');
  return out;
}

function readPastedStock(out, rows, o) {
  out.kind = 'stock';
  out.layout = 'list';
  out.mapping = {};
  let shop = '';
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    if (isBlankRow(r)) continue;
    const line = r.filter((c) => c !== '').join(' ');
    out.rowsRead++;
    const parts = splitPastedLine(line);
    if (!parts) continue;
    if (parts.qty == null) {
      // a heading line such as "High St count Wed night" names the shop
      if (i === 0 || /count|stock|shop|store/i.test(line)) {
        shop = line.replace(/\b(count|counts|counted|stock|stocktake|wed|weds|wednesday|mon|monday|tue|tues|tuesday|thu|thur|thurs|thursday|fri|friday|sat|saturday|sun|sunday|night|morning|evening|am|pm|close|closing|open|opening|end|start|of|day|today|tonight|after|before)\b/gi, ' ').replace(/[\d/:.]+/g, ' ').replace(/\s+/g, ' ').trim();
        if (!out.shopHint || out.shopHint === out.name) out.shopHint = line + ' ' + out.name;
        out.rowsRead--; // a heading, not a row of stock
        continue;
      }
      problem(out.problems, i + 1, 'No count on this line', line);
      continue;
    }
    out.records.push({ shop: shop, sku: '', name: parts.name, qty: Math.max(0, parts.qty), expiry: null, onOrder: 0,
      due: null, counted: null, row: i + 1 });
    out.rowsUsed++;
  }
  out.notes.push('Read as a pasted list: one product and its count per line.');
  return out;
}

function parseStatus(s) {
  const t = String(s || '').toLowerCase();
  if (!t) return 'active';
  if (/discontinu|delist|stopped|inactive|no longer|^no$|^false$|^0$|dead/.test(t)) return 'discontinued';
  if (/end of season|seasonal end|last order|run ?down|run out|clear|finish/.test(t)) return 'ending';
  return 'active';
}

function readProducts(out, body, firstRow) {
  const mp = out.mapping;
  const seen = new Set();
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    if (!name && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    const key = sku ? 'sku:' + sku.toLowerCase() : 'name:' + normName(name);
    if (seen.has(key)) { problem(out.problems, rowNo, 'Listed twice: the first one is used', name || sku); continue; }
    seen.add(key);
    const caseRaw = cell(r, mp.casesize);
    let caseSize = caseRaw ? parseNumber(caseRaw) : null;
    if (caseRaw && caseSize == null) {
      const m = /(\d+)/.exec(caseRaw);
      caseSize = m ? +m[1] : null;
    }
    if (caseSize != null) caseSize = Math.round(caseSize);
    if (caseSize != null && caseSize < 1) caseSize = null;
    if (caseSize == null) problem(out.problems, rowNo, caseRaw ? 'Could not read the case size "' + caseRaw + '": ordered in single units' : 'No case size: ordered in single units', name || sku);
    const costRaw = cell(r, mp.cost);
    const cost = costRaw ? parseNumber(costRaw) : null;
    if (costRaw && cost == null) problem(out.problems, rowNo, 'Could not read the cost "' + costRaw + '"', name || sku);
    const life = cell(r, mp.shelflife) ? parseNumber(cell(r, mp.shelflife)) : null;
    const minShelf = cell(r, mp.minshelf) ? parseNumber(cell(r, mp.minshelf)) : null;
    const price = cell(r, mp.price) ? parseNumber(cell(r, mp.price)) : null;
    out.records.push({ sku: sku, name: name || sku, category: cell(r, mp.category) || 'Other',
      supplier: cell(r, mp.supplier), caseSize: caseSize || 1, caseKnown: caseSize != null,
      costP: cost != null && cost >= 0 ? toPence(cost) : null, priceP: price != null ? toPence(price) : null,
      shelfLife: life != null && life > 0 ? Math.round(life) : null,
      minShelf: minShelf != null && minShelf > 0 ? minShelf : 0, status: parseStatus(cell(r, mp.status)), row: rowNo });
    out.rowsUsed++;
  }
  return out;
}

// "Mon, Thu", "Mon/Thu", "Monday and Thursday", "Mon-Sat", "Weekdays", "Daily"
function parseOrderDays(raw) {
  const s = String(raw || '').toLowerCase().trim();
  if (!s || /^(any|anytime|any day|daily|every day|everyday|all|all days|7 days)$/.test(s)) return { days: [0, 1, 2, 3, 4, 5, 6], assumed: !s };
  if (/^(weekdays|week days|working days|business days)$/.test(s)) return { days: [1, 2, 3, 4, 5], assumed: false };
  const names = [['sun', 0], ['mon', 1], ['tue', 2], ['wed', 3], ['thu', 4], ['fri', 5], ['sat', 6]];
  const find = (tok) => { for (const [n, i] of names) if (tok.startsWith(n)) return i; return null; };
  const days = new Set();
  const range = /([a-z]{3,9})\s*(?:-|–|to)\s*([a-z]{3,9})/g;
  let m;
  let rest = s;
  while ((m = range.exec(s)) !== null) {
    const a = find(m[1]);
    const b = find(m[2]);
    if (a != null && b != null) {
      let d = a;
      for (let k = 0; k < 7; k++) { days.add(d); if (d === b) break; d = (d + 1) % 7; }
      rest = rest.replace(m[0], ' ');
    }
  }
  for (const tok of rest.split(/[^a-z]+/)) {
    if (tok.length < 2) continue;
    const d = find(tok);
    if (d != null) days.add(d);
  }
  if (!days.size) return { days: [0, 1, 2, 3, 4, 5, 6], assumed: true };
  return { days: Array.from(days).sort((a, b) => a - b), assumed: false };
}

// "2", "next day", "48 hours", "3 working days", "1 week"
function parseLeadTime(raw) {
  const s = String(raw || '').toLowerCase().trim();
  if (!s) return { days: 2, assumed: true };
  const working = /working|business|week ?day/.test(s);
  if (/same day/.test(s)) return { days: 0, assumed: false };
  if (/next (working |business )?day|overnight|tomorrow/.test(s)) return { days: 1, assumed: false, working: working };
  if (working) { const w = /(\d+)/.exec(s); if (w) return { days: +w[1], assumed: false, working: true }; }
  let m = /(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b/.exec(s);
  if (m) return { days: Math.max(0, Math.ceil(parseFloat(m[1]) / 24)), assumed: false };
  m = /(\d+(?:\.\d+)?)\s*(w|wk|wks|week|weeks)\b/.exec(s);
  if (m) return { days: Math.round(parseFloat(m[1]) * 7), assumed: false };
  m = /(\d+(?:\.\d+)?)/.exec(s);
  if (m) return { days: Math.round(parseFloat(m[1])), assumed: false };
  return { days: 2, assumed: true };
}

function parseDeliversTo(raw) {
  const s = String(raw || '').trim();
  if (!s) return { mode: 'each', assumed: true };
  if (looksLikeStockroom(s)) return { mode: 'stockroom', assumed: false };
  return { mode: 'each', assumed: !/\b(each|every|all|direct|shops|branches|outlets)\b/i.test(s) };
}

function readSuppliers(out, body, firstRow) {
  const mp = out.mapping;
  const seen = new Set();
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.supplier);
    if (!name) { problem(out.problems, rowNo, 'No supplier name', r.join(' ')); continue; }
    const key = name.toLowerCase();
    if (seen.has(key)) { problem(out.problems, rowNo, 'Listed twice: the first one is used', name); continue; }
    seen.add(key);
    const od = parseOrderDays(cell(r, mp.orderdays));
    const lt = parseLeadTime(cell(r, mp.leadtime));
    const minRaw = cell(r, mp.minorder);
    const min = minRaw ? parseNumber(minRaw) : null;
    if (minRaw && min == null) problem(out.problems, rowNo, 'Could not read the minimum order "' + minRaw + '"', name);
    const dt = parseDeliversTo(cell(r, mp.deliversto));
    const dd = cell(r, mp.deliverydays) ? parseOrderDays(cell(r, mp.deliverydays)) : null;
    out.records.push({ name: name, email: cell(r, mp.email), orderDays: od.days, orderDaysAssumed: od.assumed,
      leadDays: lt.days, leadAssumed: lt.assumed, leadWorking: !!lt.working, deliveryDays: dd && !dd.assumed ? dd.days : null,
      minOrderP: min != null && min > 0 ? toPence(min) : 0,
      deliversTo: dt.mode, deliversToAssumed: dt.assumed, deliversToText: cell(r, mp.deliversto), contact: cell(r, mp.contact), notes: cell(r, mp.notes), row: rowNo });
    out.rowsUsed++;
  }
  return out;
}

// "+30%", "-20%", "x1.3", "1.3", "closed", "double", "half"
function parseChange(raw) {
  const s = String(raw || '').toLowerCase().trim();
  if (!s) return null;
  if (/closed|shut|no trade|no sales/.test(s)) return 0;
  if (/double|twice/.test(s)) return 2;
  if (/half/.test(s)) return 0.5;
  let m = /^([+-]?)\s*(\d+(?:\.\d+)?)\s*%$/.exec(s);
  if (m) {
    const v = parseFloat(m[2]) / 100;
    const mult = m[1] === '-' ? 1 - v : 1 + v;
    return mult >= 0 ? mult : null;
  }
  m = /^[x×*]\s*(\d+(?:\.\d+)?)$/.exec(s) || /^(\d+(?:\.\d+)?)\s*[x×]$/.exec(s) || /^(\d+(?:\.\d+)?)$/.exec(s);
  if (m) return parseFloat(m[1]);
  return null;
}

function readAdjustments(out, body, firstRow, o) {
  const mp = out.mapping;
  const vals = body.map((r) => cell(r, mp.from)).concat(body.map((r) => cell(r, mp.to))).filter(Boolean);
  const ord = dateOrderFor(vals);
  out.dateOrder = ord.order;
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const from = parseDate(cell(r, mp.from), out.dateOrder, o.yearHint);
    if (from == null) { problem(out.problems, rowNo, 'Could not read the start date "' + cell(r, mp.from) + '"', r.join(' ')); continue; }
    const toRaw = cell(r, mp.to);
    const to = toRaw ? parseDate(toRaw, out.dateOrder, o.yearHint) : from;
    if (to == null) { problem(out.problems, rowNo, 'Could not read the end date "' + toRaw + '"', r.join(' ')); continue; }
    const mult = parseChange(cell(r, mp.change));
    if (mult == null) { problem(out.problems, rowNo, 'Could not read the change "' + cell(r, mp.change) + '": write it like +30%, -20%, x1.5 or closed', r.join(' ')); continue; }
    const shop = cell(r, mp.shop);
    const target = cell(r, mp.target);
    out.records.push({ from: Math.min(from, to), to: Math.max(from, to), shop: /^(all|any|every|all shops|)$/i.test(shop) ? '' : shop,
      target: /^(all|any|everything|all products|)$/i.test(target) ? '' : target, mult: mult,
      label: cell(r, mp.label) || (mult === 0 ? 'Closed' : ''), row: rowNo });
    out.rowsUsed++;
  }
  return out;
}

// Turn typed rows from the app's own form into adjustments.
function adjustmentFromForm(f) {
  const from = parseIsoDay(f.from);
  const to = parseIsoDay(f.to || f.from);
  const mult = parseChange(f.change);
  if (from == null || to == null || mult == null) return null;
  return { from: Math.min(from, to), to: Math.max(from, to), shop: f.shop || '', target: f.target || '', mult: mult,
    label: f.label || '', row: 0 };
}

// ----- Excel workbooks ------------------------------------------------------
// The app and the companion each unzip an .xlsx file themselves; this turns the XML
// parts inside it into CSV text, one per sheet with anything in it, so every reader
// above works on spreadsheets too. Cells formatted as dates become ISO dates.

function xmlDecode(s) {
  return String(s || '').replace(/&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-fA-F]+);/g, (m, e) => {
    if (e === 'lt') return '<';
    if (e === 'gt') return '>';
    if (e === 'amp') return '&';
    if (e === 'quot') return '"';
    if (e === 'apos') return "'";
    const code = e[1] === 'x' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return String.fromCodePoint(code);
  });
}

function xmlAttr(tag, name) {
  const m = new RegExp('\\s' + name + '="([^"]*)"').exec(tag);
  return m ? xmlDecode(m[1]) : null;
}

function xmlTexts(xml) { // all the <t> text runs inside a piece of XML, joined
  let out = '';
  const re = /<t\b([^>]*?)(\/>|>([\s\S]*?)<\/t>)/g;
  let m;
  while ((m = re.exec(xml)) !== null) out += m[3] ? xmlDecode(m[3]) : '';
  return out;
}

const DATE_FORMAT_IDS = new Set([14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 30, 36, 45, 46, 47, 50, 57]);

function dateStyles(stylesXml) {
  const custom = Object.create(null);
  const nf = /<numFmt\b[^>]*>/g;
  let m;
  while ((m = nf.exec(stylesXml || '')) !== null) {
    const id = +xmlAttr(m[0], 'numFmtId');
    // a date format has day, month or year codes outside quotes and brackets
    const code = (xmlAttr(m[0], 'formatCode') || '').replace(/"[^"]*"|\[[^\]]*\]|\\./g, '').toLowerCase();
    custom[id] = /[dmy]/.test(code) && !/^general$/.test(code);
  }
  const xfs = /<cellXfs\b[^>]*>([\s\S]*?)<\/cellXfs>/.exec(stylesXml || '');
  const out = [];
  if (!xfs) return out;
  const xf = /<xf\b[^>]*>/g;
  while ((m = xf.exec(xfs[1])) !== null) {
    const id = +(xmlAttr(m[0], 'numFmtId') || 0);
    out.push(DATE_FORMAT_IDS.has(id) || custom[id] === true);
  }
  return out;
}

function columnIndex(ref) {
  const m = /^([A-Z]+)/.exec(ref || '');
  if (!m) return -1;
  let n = 0;
  for (const ch of m[1]) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n - 1;
}

function xlsxSheets(parts) {
  const get = (p) => parts[p] || parts['/' + p] || '';
  const workbook = get('xl/workbook.xml');
  const rels = get('xl/_rels/workbook.xml.rels');
  if (!workbook) return { error: 'This .xlsx file has no workbook inside it. Open it in your spreadsheet and save it again, or save it as CSV.' };
  const targets = Object.create(null);
  const rr = /<Relationship\b[^>]*>/g;
  let m;
  while ((m = rr.exec(rels)) !== null) {
    let t = xmlAttr(m[0], 'Target') || '';
    t = t.replace(/^\/+/, '');
    if (!/^xl\//.test(t)) t = 'xl/' + t;
    targets[xmlAttr(m[0], 'Id')] = t;
  }
  const shared = [];
  const ss = /<si\b([^>]*?)(\/>|>([\s\S]*?)<\/si>)/g;
  const sst = get('xl/sharedStrings.xml');
  while ((m = ss.exec(sst)) !== null) shared.push(m[3] ? xmlTexts(m[3]) : '');
  const isDate = dateStyles(get('xl/styles.xml'));
  const out = [];
  const sr = /<sheet\b[^>]*>/g;
  while ((m = sr.exec(workbook)) !== null) {
    const name = xmlAttr(m[0], 'name') || 'Sheet';
    const target = targets[xmlAttr(m[0], 'r:id')] || '';
    const xml = get(target);
    if (!xml) continue;
    const rows = [];
    const rowRe = /<row\b([^>]*?)(\/>|>([\s\S]*?)<\/row>)/g;
    let rm;
    while ((rm = rowRe.exec(xml)) !== null) {
      const rAttr = xmlAttr('<row' + rm[1] + '>', 'r');
      const rowNo = rAttr ? +rAttr - 1 : rows.length;
      while (rows.length < rowNo) rows.push([]);
      const cells = [];
      const cellRe = /<c\b([^>]*?)(\/>|>([\s\S]*?)<\/c>)/g;
      let cm;
      while ((cm = cellRe.exec(rm[3] || '')) !== null) {
        const attrs = '<c' + cm[1] + '>';
        const body = cm[3] || '';
        let col = columnIndex(xmlAttr(attrs, 'r'));
        if (col < 0) col = cells.length;
        const t = xmlAttr(attrs, 't') || 'n';
        const vm = /<v>([\s\S]*?)<\/v>/.exec(body);
        const v = vm ? xmlDecode(vm[1]) : '';
        let value = '';
        if (t === 's') value = shared[+v] != null ? shared[+v] : '';
        else if (t === 'inlineStr') value = xmlTexts(body);
        else if (t === 'str') value = v;
        else if (t === 'b') value = v === '1' ? 'TRUE' : 'FALSE';
        else if (t === 'e') value = '';
        else if (v !== '') {
          const style = +(xmlAttr(attrs, 's') || 0);
          const num = parseFloat(v);
          value = isDate[style] && isFinite(num) && num > 0 ? isoDay(Math.floor(num) - 25569) : v;
        }
        while (cells.length < col) cells.push('');
        cells[col] = value;
      }
      rows[rowNo] = cells;
    }
    if (rows.some((r) => r.some((c) => String(c).trim() !== ''))) out.push({ sheet: name, rows: rows });
  }
  if (!out.length) return { error: 'This .xlsx file has no sheet with anything in it.' };
  return { sheets: out.map((x) => ({ sheet: x.sheet, text: toCSV(x.rows.map((r) => r.map((c) => (c == null ? '' : c)))) })) };
}

// Names for the CSV made from each sheet: the workbook's name, plus the sheet when there are several.
function sheetFileNames(fileName, sheets) {
  const base = fileName.replace(/\.(xlsx|xlsm)$/i, '');
  return sheets.map((s) => (sheets.length === 1 ? base + '.xlsx' : base + ' (' + s.sheet + ').xlsx'));
}

// ----- delivery notes -------------------------------------------------------
// What a supplier says it delivered: quantities in cases or units, and the price charged.

function readDelivery(out, body, firstRow, o) {
  const mp = out.mapping;
  const qtyHeader = normHeader(out.header[mp.delivered]);
  const priceHeader = mp.charged != null ? normHeader(out.header[mp.charged]) : '';
  const casesColumn = /\b(cases?|outers?|cs|ctns?|cartons?)\b/.test(qtyHeader);
  const pricePerCase = /\bcase|outer|carton\b/.test(priceHeader);
  const expVals = body.map((r) => cell(r, mp.expiry)).filter(Boolean);
  out.dateOrder = dateOrderFor(expVals).order;
  for (let i = 0; i < body.length; i++) {
    const r = body[i];
    const rowNo = firstRow + i;
    if (isBlankRow(r)) continue;
    out.rowsRead++;
    const name = cell(r, mp.product);
    const sku = cell(r, mp.sku);
    if (SKIP_NAMES.test(name) || SKIP_NAMES.test(cell(r, 0)) || /^(delivery|carriage|postage|vat|discount)\b/i.test(name)) {
      problem(out.problems, rowNo, 'A total or charge row, not a product', r.join(' '));
      continue;
    }
    if (!name && !sku) { problem(out.problems, rowNo, 'No product name or code', r.join(' ')); continue; }
    const qRaw = cell(r, mp.delivered);
    const q = parseNumber(qRaw);
    if (q == null) { problem(out.problems, rowNo, qRaw ? 'Could not read the quantity "' + qRaw + '"' : 'No quantity', name || sku); continue; }
    const uom = cell(r, mp.uom).toLowerCase();
    const inCases = uom ? /^(cases?|cs|ctns?|cartons?|outers?|boxes|box)\b/.test(uom) : casesColumn;
    const pRaw = cell(r, mp.charged);
    const price = pRaw ? parseNumber(pRaw) : null;
    if (pRaw && price == null) problem(out.problems, rowNo, 'Could not read the price "' + pRaw + '"', name || sku);
    const expRaw = cell(r, mp.expiry);
    out.records.push({ sku: sku, name: name, qty: Math.max(0, q), inCases: inCases, priceP: price != null ? toPence(price) : null,
      pricePerCase: pricePerCase, shop: cell(r, mp.shop),
      expiry: expRaw ? parseDate(expRaw, out.dateOrder, o.yearHint) : null, row: rowNo });
    out.rowsUsed++;
  }
  out.notes.push(casesColumn || out.records.some((x) => x.inCases) ? 'Quantities read as cases where the note says so.' : 'Quantities read as single units.');
  return out;
}
