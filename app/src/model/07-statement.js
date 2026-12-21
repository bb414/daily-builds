/* ---------------------------------------------------------------------------
   From the words on the pages to the statement's rows. Finds the table's
   headings (on one line or two), works out where each column sits from the
   headings and the way the amounts line up, reads each line into date,
   payment type, details, money out, money in and balance, joins details that
   run onto a second line, carries a date down when a bank prints it once a
   day, and reads the summary box, the period and the account.
--------------------------------------------------------------------------- */

/* Headings in English, and in Czech, Slovak and German for accounts held
   abroad. */
const ROLE_TESTS = [
  ['date2', /^(date posted|posted|posting date|posted date|date entered|entry date|datum zaúčtování|valuta|wertstellung)$/],
  ['date', /^((transaction|trans|txn|value|effective|payment) )?date( of transaction)?$|^(datum|dátum)( operace| transakce| pohybu| transakcie)?$|^buchungstag$|^buchungsdatum$/],
  ['type', /^(type|code|tran type|transaction type|payment type|pay type|typ|druh)$/],
  ['out', /^(paid out|money out|out|debits?|withdrawals?|payments( out)?|spent|outgoings|amount out|dr|debit amount|withdrawn|outgoing|výdaje?|výdavky|debet|soll|ausgang)$/],
  ['in', /^(paid in|money in|in|credits?|deposits?|receipts?|received|amount in|cr|credit amount|incoming|příjmy?|príjmy?|kredit|haben|eingang)$/],
  ['balance', /^(running )?balance( after)?$|^balance (b\/f )?$|^(zůstatek|zostatok|saldo|kontostand)$/],
  ['amount', /^(amount|value|transaction amount|sum|amount in currency|částka|čiastka|suma|betrag|objem)$/],
  ['desc', /details|description|particulars|narrative|^transactions?$|payee|merchant|reference|memo|^payment type and details$|^transaction details$|^what$|^popis|účel|zpráva|protistrana|^názov|buchungstext|verwendungszweck|beschreibung/]
];

function cleanHead(text) {
  return text.toLowerCase().replace(/\(?\s*[\u00a3$\u20ac]\s*\)?/g, ' ').replace(/\b(gbp|eur|usd)\b/g, ' ')
    .replace(/[():*.]/g, ' ').replace(/\s+/g, ' ').trim();
}

function roleOf(text) {
  const t = cleanHead(text);
  if (!t || t.length > 40) return null;
  for (const [role, re] of ROLE_TESTS) if (re.test(t)) return role;
  return null;
}
CF.roleOf = roleOf;

const MONEY_ROLES = ['out', 'in', 'amount', 'balance'];
const EXACT_OPEN = /^(balance brought forward|brought forward|balance b\/?f|opening balance|previous (statement )?balance|start(ing)? balance|balance from previous statement)$/i;
const EXACT_CLOSE = /^(balance carried forward|carried forward|balance c\/?f|closing balance|end(ing)? balance)$/i;
const OPEN_RE = /^(balance brought forward|brought forward|balance b\/?f|opening balance|previous balance|balance from previous( statement| page)?|start(ing)? balance|balance at start( of period)?|bal(ance)? b\/fwd|b\/f)\b/i;
const CLOSE_RE = /^(balance carried forward|carried forward|balance c\/?f|closing balance|balance at end( of period)?|end(ing)? balance|bal(ance)? c\/fwd|c\/f)\b|^(totals?|total for (this )?(page|period)|sub ?totals?)$/i;

/* Header cells: words on a line grouped by small gaps. */
function cellsOf(line) {
  const cells = [];
  let cur = null;
  for (const w of line.words) {
    if (cur && w.x0 - cur.x1 < 0.9 * line.size) { cur.words.push(w); cur.x1 = Math.max(cur.x1, w.x1); cur.text += ' ' + w.text; }
    else { cur = { words: [w], x0: w.x0, x1: w.x1, text: w.text, y: line.y }; cells.push(cur); }
  }
  return cells;
}

/* Finds a table heading on a page: one line, or two lines whose cells stack.
   Returns { cells: [{role, x0, x1, text}], y0, y1, lineIndex, lines } or null. */
CF.findHeader = function (lines) {
  let best = null;
  for (let i = 0; i < lines.length; i++) {
    const tries = [[i]];
    if (i + 1 < lines.length && lines[i + 1].y - lines[i].y < 2.2 * lines[i].size) tries.push([i, i + 1]);
    for (const set of tries) {
      let cells;
      if (set.length === 1) cells = cellsOf(lines[i]);
      else {
        const top = cellsOf(lines[i]), bottom = cellsOf(lines[i + 1]);
        cells = top.map(function (c) { return Object.assign({}, c, { parts: [c] }); });
        for (const b of bottom) {
          const hit = cells.find(function (c) { return b.x0 < c.x1 + 2 && b.x1 > c.x0 - 2; });
          if (hit) { hit.text += ' ' + b.text; hit.x0 = Math.min(hit.x0, b.x0); hit.x1 = Math.max(hit.x1, b.x1); hit.words = hit.words.concat(b.words); }
          else cells.push(Object.assign({}, b, { parts: [b] }));
        }
        cells.sort(function (p, q) { return p.x0 - q.x0; });
      }
      const roles = cells.map(function (c) { return roleOf(c.text); });
      if (roles.some(function (r) { return r === null; }) && roles.filter(function (r) { return r; }).length < 3) continue;
      const has = function (r) { return roles.indexOf(r) >= 0; };
      const money = ['out', 'in', 'amount', 'balance'].filter(has).length;
      if (!(has('date') || has('date2')) || !money || roles.filter(function (r) { return r; }).length < 3) continue;
      const unknown = roles.filter(function (r) { return !r; }).length;
      if (unknown > 1) continue;
      const score = roles.filter(function (r) { return r; }).length * 10 - unknown * 5 + (set.length === 1 ? 1 : 0);
      if (!best || score > best.score || (score === best.score && set.length > best.set.length && set.length === 2)) {
        const out = cells.map(function (c, k) { return { role: roles[k] || 'ignore', x0: c.x0, x1: c.x1, text: c.text }; });
        // a heading that only fits when its second line is added must use it
        best = { score, set, cells: out, y0: lines[i].y - lines[i].size, y1: lines[set[set.length - 1]].y + 2, lineIndex: set[set.length - 1] };
      }
    }
    if (best && best.set[0] === i) break;
  }
  if (!best) return null;
  // two date headings: the first is the transaction date, the other the posting date
  let seenDate = false;
  for (const c of best.cells) {
    if (c.role === 'date' || c.role === 'date2') {
      if (!seenDate) { c.role = 'date'; seenDate = true; } else c.role = 'date2';
    }
  }
  return best;
};

const SUFFIX_RE = /^(CR|DR|D|OD|C)\.?$/i;
const NUMERIC_RE = /^[(\-\u2212\u2013]?[\u00a3$\u20ac]?[(\-\u2212\u2013]?\d(?:[\d,.\s]*\d)?[)\-\u2212\u2013]?(CR|DR|D|OD|C)?$/i;

/* Joins a number with the bits printed next to it (a pound sign, a CR or D
   mark, a minus sign) into money tokens: { text, x0, x1, words }. */
function moneyTokens(words, style) {
  const out = [];
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    if (!NUMERIC_RE.test(w.text) && !/^[\u00a3$\u20ac]$/.test(w.text)) continue;
    let text = w.text, x0 = w.x0, x1 = w.x1;
    const used = [w];
    // 18 430,50 printed with a space between the thousands
    if (style === 'eu' && /^[(\-\u2212]?\d{1,3}$/.test(text)) {
      while (words[i + 1] && /^\d{3}(?:,\d{2})?$/.test(words[i + 1].text) && words[i + 1].x0 - x1 < 0.45 * w.size && !/,\d{2}$/.test(text)) {
        i++; text += ' ' + words[i].text; x1 = words[i].x1; used.push(words[i]);
      }
    }
    if (/^[\u00a3$\u20ac(\-]$/.test(w.text) && words[i + 1] && words[i + 1].x0 - w.x1 < 0.6 * w.size) {
      i++; text += words[i].text; x1 = words[i].x1; used.push(words[i]);
    }
    const nx = words[i + 1];
    if (nx && nx.x0 - x1 < 0.8 * nx.size && (SUFFIX_RE.test(nx.text) || /^[\-\u2212)]$/.test(nx.text))) {
      i++; text += ' ' + nx.text; x1 = nx.x1; used.push(nx);
    }
    const a = CF.parseAmount(text, style);
    if (a) out.push({ text, x0, x1, words: used, amount: a });
  }
  return out;
}
CF.moneyTokens = moneyTokens;

/* Builds column zones for a page from its heading and the amounts below it. */
CF.columnsFor = function (header, lines, style) {
  const startY = header.y1;
  const moneyCells = header.cells.filter(function (c) { return ['out', 'in', 'amount', 'balance'].indexOf(c.role) >= 0; });
  const below = lines.filter(function (l) { return l.y > startY; });
  const clusters = [];
  for (const ln of below) {
    for (const t of moneyTokens(ln.words, style)) {
      if (t.x0 < header.cells[0].x0 - 2) continue;
      let c = clusters.find(function (k) { return Math.abs(k.right - t.x1) < 3.5; });
      if (!c) { c = { right: t.x1, x0: t.x0, x1: t.x1, n: 0 }; clusters.push(c); }
      c.x0 = Math.min(c.x0, t.x0); c.x1 = Math.max(c.x1, t.x1); c.n++;
    }
  }
  const zones = header.cells.map(function (c) { return { role: c.role, head: c, x0: c.x0, x1: c.x1, money: moneyCells.indexOf(c) >= 0 }; });
  for (const k of clusters) {
    if (k.n < 1) continue;
    let bestZ = null, bestD = Infinity;
    for (const z of zones) {
      if (!z.money) continue;
      const overlap = Math.min(k.x1, z.head.x1) - Math.max(k.x0, z.head.x0);
      const d = overlap > 0 ? -overlap : Math.min(Math.abs(k.x1 - z.head.x1), Math.abs(k.x0 - z.head.x0)) ;
      if (d < bestD) { bestD = d; bestZ = z; }
    }
    if (bestZ && bestD < 60) {
      bestZ.dataX0 = Math.min(bestZ.dataX0 === undefined ? Infinity : bestZ.dataX0, k.x0);
      bestZ.dataX1 = Math.max(bestZ.dataX1 === undefined ? -Infinity : bestZ.dataX1, k.x1);
    }
  }
  zones.sort(function (p, q) { return p.x0 - q.x0; });
  for (const z of zones) {
    if (z.money) {
      z.l = Math.min(z.head.x0, z.dataX0 === undefined ? z.head.x0 : z.dataX0);
      z.r = Math.max(z.head.x1, z.dataX1 === undefined ? z.head.x1 : z.dataX1);
    } else { z.l = z.head.x0; z.r = z.head.x1; }
  }
  const cols = [];
  for (let i = 0; i < zones.length; i++) {
    const z = zones[i], n = zones[i + 1];
    let divider;
    if (n) {
      if (n.money && z.money) divider = (z.r + n.l) / 2;
      else if (n.money) divider = n.l - 2;
      else if (z.money) divider = (z.r + n.l) / 2;
      else divider = n.l - 2;
      if (divider < z.l + 4) divider = (z.l + n.l) / 2;
    }
    cols.push({ role: z.role, x1: divider === undefined ? Infinity : divider });
  }
  let left = -Infinity;
  for (const c of cols) { c.x0 = left; left = c.x1; }
  return cols.map(function (c) { return { role: c.role, x0: c.x0, x1: c.x1 }; });
};

function zoneOf(cols, x) {
  for (let i = 0; i < cols.length; i++) if (x >= cols[i].x0 && x < cols[i].x1) return i;
  return x < cols[0].x0 ? 0 : cols.length - 1;
}

/* Splits a line into cells by the page's columns. Money tokens go by their
   right edge (figures line up on the right); words by their middle. */
CF.cellsByColumn = function (line, cols, style) {
  const cells = cols.map(function () { return { words: [], money: [] }; });
  const tokens = moneyTokens(line.words, style);
  const used = new Set();
  for (const t of tokens) {
    const i = zoneOf(cols, t.x1 - 1);
    const role = cols[i].role;
    if (['out', 'in', 'amount', 'balance'].indexOf(role) >= 0) {
      cells[i].money.push(t);
      for (const w of t.words) used.add(w);
    }
  }
  for (const w of line.words) {
    if (used.has(w)) continue;
    const i = zoneOf(cols, (w.x0 + w.x1) / 2);
    cells[i].words.push(w);
  }
  return cells;
};

const TYPE_CODES = /^(DD|SO|BGC|BP|FPI|FPO|FP|DEB|DPC|CHQ|ATM|CPT|CR|DR|TFR|CHG|INT|VIS|POS|BAC|BACS|FT|IBP|OBP|PAY|SAL|COM|MPI|MPO|\)\)\))$/;

/* Reads every page's table rows. opts.columns may give columns to use
   instead of the ones found: { all: cols } or { 'page number': cols }. */
CF.readTable = function (doc, opts) {
  opts = opts || {};
  const allTexts = [];
  for (const p of doc.pages) for (const l of p.lines) for (const w of l.words) allTexts.push(w.text);
  const style = CF.decimalStyle(allTexts);
  const order = CF.dateOrder(allTexts);
  const pages = [];
  const rows = [];
  let lastCols = null;
  let lastHeader = null;
  let pending = null;
  let current = null;
  for (const page of doc.pages) {
    const info = { n: page.n, header: null, columns: null, how: null, rows: 0, kind: page.kind, specials: [] };
    pages.push(info);
    if (!page.lines.length) continue;
    const forced = opts.columns && (opts.columns[String(page.n)] || opts.columns.all);
    let header = CF.findHeader(page.lines);
    let cols = null;
    if (forced) {
      cols = forced.map(function (c) { return { role: c.role, x0: c.x0 === null ? -Infinity : c.x0, x1: c.x1 === null ? Infinity : c.x1 }; });
      info.how = opts.keepGuess ? 'guessed' : 'yours';
      if (!header && lastHeader) header = { y1: 0, cells: lastHeader.cells, lineIndex: -1 };
      if (!header) header = { y1: 0, cells: [], lineIndex: -1 };
    } else if (header) {
      cols = CF.columnsFor(header, page.lines, style);
      info.how = 'headings';
    } else if (lastCols) {
      cols = lastCols;
      header = { y1: 0, cells: lastHeader.cells, lineIndex: -1 };
      info.how = 'previous page';
    } else {
      const g = CF.guessColumns(page.lines, style);
      if (g) { cols = g.cols; header = { y1: g.y1, cells: [], lineIndex: -1 }; info.how = 'guessed'; }
    }
    if (!cols) continue;
    info.header = header.lineIndex >= 0 ? { y: header.y1, cells: header.cells } : null;
    info.columns = cols.map(function (c) { return { role: c.role, x0: isFinite(c.x0) ? c.x0 : null, x1: isFinite(c.x1) ? c.x1 : null }; });
    lastCols = cols;
    if (header.cells.length) lastHeader = header;
    let lastRowY = null;
    let lineGap = 0;
    let ended = false;
    for (let li = 0; li < page.lines.length; li++) {
      const line = page.lines[li];
      if (line.y <= header.y1) continue;
      const cells = CF.cellsByColumn(line, cols, style);
      const get = function (role) {
        const parts = [];
        cols.forEach(function (c, i) {
          if (c.role === role) for (const w of cells[i].words) parts.push(w.text);
          // the end of a long description that runs on into a money column
          else if (role === 'desc' && MONEY_ROLES.indexOf(c.role) >= 0) {
            for (const w of cells[i].words) if (!SUFFIX_RE.test(w.text) && !/^[\u00a3$\u20ac]$/.test(w.text) && cells[i].money.every(function (t) { return w.x1 < t.x0; })) parts.push(w.text);
          }
        });
        return parts.join(' ');
      };
      const moneyOf = function (role) {
        let found = null;
        cols.forEach(function (c, i) { if (c.role === role && cells[i].money.length) found = cells[i].money[cells[i].money.length - 1]; });
        return found;
      };
      const dateText = get('date');
      const date = CF.parseDate(dateText, order);
      const date2Text = get('date2');
      const descText = get('desc');
      const typeText = get('type');
      const out = moneyOf('out'), inn = moneyOf('in'), amt = moneyOf('amount'), bal = moneyOf('balance');
      const fullText = line.text;
      // a balance line, not a payment: either its words are exactly a
      // balance phrase, or they start with one and nothing moved
      const still = !out && !inn && !amt;
      const dt0 = descText.trim();
      const special = (EXACT_OPEN.test(dt0) || (still && (OPEN_RE.test(dt0) || OPEN_RE.test(fullText.replace(/^\S+\s+/, ''))))) ? 'open'
        : (EXACT_CLOSE.test(dt0) || (still && CLOSE_RE.test(dt0))) ? 'close' : null;
      const hasMove = !!(out || inn || amt);
      const gap = lastRowY === null ? 0 : line.y - lastRowY;
      if (!lineGap && lastRowY !== null && gap > 0) lineGap = gap;
      if (special) {
        const v = bal || amt || inn || out;
        info.specials.push({ kind: special, y: line.y, text: descText || fullText, balance: v ? v.amount : null });
        if (special === 'open' && date) current = date;
        rows.push({ special, page: page.n, y: line.y, line: li, balance: v ? v.amount : null, text: (descText || fullText).trim(), date: date || current });
        lastRowY = line.y;
        pending = null;
        continue;
      }
      if (hasMove) {
        if (ended && !date) { /* a figure after the table ended: still a row */ }
        ended = false;
        if (date) current = date;
        const row = {
          page: page.n, y: line.y, line: li, date: date || current, dateText: dateText || (pending ? pending.dateText : ''),
          dateShown: !!date || !!(pending && pending.date), posted: CF.parseDate(date2Text, order),
          type: typeText, desc: [], out: out ? out.amount : null, in: inn ? inn.amount : null, amount: amt ? amt.amount : null,
          balance: bal ? bal.amount : null, x: { out: out && out.x1, in: inn && inn.x1, amount: amt && amt.x1, balance: bal && bal.x1 }
        };
        if (pending) {
          row.desc = pending.desc.concat(row.desc);
          if (!date && pending.date) { row.date = pending.date; current = pending.date; }
          if (!row.type && pending.type) row.type = pending.type;
          pending = null;
        }
        if (descText) row.desc.push(descText);
        if (!row.type) {
          const first = (row.desc[0] || '').split(' ')[0];
          if (TYPE_CODES.test(first) && row.desc[0].length > first.length) { row.type = first; row.desc[0] = row.desc[0].slice(first.length + 1); }
        }
        rows.push(row);
        info.rows++;
        lastRowY = line.y;
        continue;
      }
      if (bal && !descText && !typeText) {
        const prev = rows[rows.length - 1];
        if (prev && !prev.special && prev.balance === null && prev.page === page.n && gap < 2.2 * line.size) prev.balance = bal.amount;
        lastRowY = line.y;
        continue;
      }
      const text = [typeText, descText].filter(Boolean).join(' ').trim();
      if (!text) continue;
      const near = lastRowY !== null && gap <= Math.max(2.1 * line.size, lineGap * 1.6 + 1);
      if (date && descText) {
        pending = { date, dateText, desc: [descText], type: typeText };
        lastRowY = line.y;
        continue;
      }
      if (pending && near) { pending.desc.push(text); lastRowY = line.y; continue; }
      const prev = rows[rows.length - 1];
      if (near && prev && !prev.special && prev.page === page.n && !dateText) {
        prev.desc.push(text);
        lastRowY = line.y;
        continue;
      }
      if (lastRowY !== null && !near) ended = true;
    }
  }
  return { rows, pages, style, order };
};

/* Columns for a table with no headings: dates on the left, then figures
   lined up on their right edges. */
CF.guessColumns = function (lines, style) {
  const order = 'dmy';
  const clusters = [];
  let dateLeft = Infinity, dateRight = -Infinity, firstY = null;
  for (const ln of lines) {
    const first = ln.words.slice(0, 3).map(function (w) { return w.text; });
    let dateEnd = -1;
    for (let k = 1; k <= Math.min(3, first.length); k++) {
      if (CF.parseDate(first.slice(0, k).join(' '), order)) dateEnd = k;
    }
    const toks = moneyTokens(ln.words, style);
    if (dateEnd < 0 || !toks.length) continue;
    if (firstY === null) firstY = ln.y - ln.size;
    dateLeft = Math.min(dateLeft, ln.words[0].x0);
    dateRight = Math.max(dateRight, ln.words[dateEnd - 1].x1);
    for (const t of toks) {
      if (t.x0 < ln.words[dateEnd - 1].x1 + 20) continue;
      let c = clusters.find(function (k) { return Math.abs(k.right - t.x1) < 3.5; });
      if (!c) { c = { right: t.x1, x0: t.x0, n: 0 }; clusters.push(c); }
      c.x0 = Math.min(c.x0, t.x0); c.n++;
    }
  }
  const good = clusters.filter(function (c) { return c.n >= 2; }).sort(function (a, b) { return a.right - b.right; });
  if (!good.length || !isFinite(dateLeft)) return null;
  const roles = good.length >= 3 ? ['out', 'in', 'balance'] : good.length === 2 ? ['amount', 'balance'] : ['amount'];
  const use = good.slice(-roles.length);
  const cols = [{ role: 'date', x0: -Infinity, x1: dateRight + 3 }];
  const descEnd = use[0].x0 - 3;
  cols.push({ role: 'desc', x0: dateRight + 3, x1: descEnd });
  let left = descEnd;
  use.forEach(function (c, i) {
    const next = use[i + 1];
    const right = next ? (c.right + next.x0) / 2 : Infinity;
    cols.push({ role: roles[i], x0: left, x1: right });
    left = right;
  });
  return { cols, y1: firstY === null ? 0 : firstY - 1 };
};

/* ---- the summary box, the account and who issued it ------------------- */

const SUMMARY_LABELS = [
  ['opening', /^(opening balance|previous (statement )?balance|start(ing)? balance|balance at start|balance from (your )?previous statement|last statement balance|balance on \S.*|balance as at \S.*|počáteční zůstatek|počiatočný zostatok|anfangssaldo|alter kontostand)$/],
  ['closing', /^(closing balance|new balance|end(ing)? balance|balance at end|statement balance|outstanding balance|current balance|amount (now )?owed|konečný zůstatek|konečný zostatok|endsaldo|neuer kontostand)$/],
  ['in', /^(total )?(paid in|money in|credits|deposits|payments in|payments and credits|payments & credits|payments ?\/ ?credits|receipts|total in|total credits|total deposits|in|příjmy|príjmy|kreditní obraty|haben)$/],
  ['out', /^(total )?(paid out|money out|debits|withdrawals|payments out|total out|total debits|total withdrawals|new spending|purchases|spending|new transactions|out|výdaje|výdavky|debetní obraty|soll)$/],
  ['interest', /^(interest( charged| on purchases)?|total interest)$/],
  ['fees', /^(fees( and charges)?|charges|fees & charges|total fees)$/],
  ['minimum', /^(minimum (payment|amount)( due)?)$/],
  ['limit', /^(credit limit)$/]
];

/* Label and figure pairs on a line, read left to right, so two boxes side
   by side ("Previous balance 412.60  Minimum payment 25.00") both count. */
CF.labelPairs = function (line, style) {
  const pairs = [];
  const toks = moneyTokens(line.words, style);
  const used = new Set();
  for (const t of toks) for (const w of t.words) used.add(w);
  let label = [];
  for (const w of line.words) {
    if (used.has(w)) {
      const t = toks.find(function (k) { return k.words.indexOf(w) >= 0; });
      if (t && t.words[0] === w && label.length) {
        pairs.push({ label: label.join(' '), amount: t.amount, x: t.x1 });
        label = [];
      }
      continue;
    }
    label.push(w.text);
  }
  return pairs;
};

CF.readSummary = function (doc, period, style) {
  const found = {};
  const pages = doc.pages.slice(0, 1).concat(doc.pages.length > 1 ? [doc.pages[doc.pages.length - 1]] : []);
  for (const p of pages) {
    for (const ln of p.lines) {
      for (const pair of CF.labelPairs(ln, style)) {
        const full = pair.label.toLowerCase().replace(/[:\u00a3]/g, ' ').replace(/\s+/g, ' ').trim();
        // "Closing balance on 30 Sept 2026": the date is not part of the label
        const dated = /^(.*?balance|.*?zůstatek|.*?zostatok|.*?saldo) (on|at|as at|as of|k|ke|zum|am) (\S.*)$/.exec(full);
        const label = dated && !/^balance$/.test(dated[1]) ? dated[1] : full;
        for (const [key, re] of SUMMARY_LABELS) {
          if (!re.test(label)) continue;
          let k = key;
          if (/^balance (on|as at) /.test(label)) {
            const d = CF.parseDate(label.replace(/^balance (on|as at) /, '').replace(/,/g, ''), 'dmy');
            if (d && period && period.start && d.y !== null) {
              const iso = CF.iso(d.y, d.m, d.d);
              k = iso <= period.start ? 'opening' : 'closing';
            } else if (found.opening) k = 'closing';
          }
          if (found[k] === undefined) found[k] = { amount: pair.amount, label: pair.label, page: p.n };
          break;
        }
      }
    }
  }
  return found;
};

/* The account's currency: pounds unless the statement says otherwise. */
CF.findCurrency = function (text) {
  const t = text.slice(0, 4000);
  if (/\b(měna|mena|currency|währung)[:\s]*(czk|eur|usd|gbp|chf|pln)\b/i.test(t)) return /\b(czk|eur|usd|gbp|chf|pln)\b/i.exec(t.match(/\b(měna|mena|currency|währung)[:\s]*(czk|eur|usd|gbp|chf|pln)\b/i)[0])[0].toUpperCase();
  if (/\bKč\b|\bCZK\b/.test(t)) return 'CZK';
  if (/\u20ac|\bEUR\b/.test(t) && !/\u00a3|\bGBP\b/.test(t)) return 'EUR';
  return 'GBP';
};

CF.readAccount = function (doc) {
  const first = doc.pages[0];
  const text = doc.pages.slice(0, 2).map(function (p) { return p.lines.map(function (l) { return l.text; }).join('\n'); }).join('\n');
  const acc = {};
  let m = /sort\s*code[:\s]*(\d{2})[\s\-](\d{2})[\s\-](\d{2})/i.exec(text);
  if (m) acc.sortCode = m[1] + '-' + m[2] + '-' + m[3];
  m = /account\s*(?:number|no\.?)[:\s]*(\d{6,10})\b/i.exec(text);
  if (m) acc.number = m[1];
  m = /(?:card|account)\s*(?:number\s*)?ending\s*(?:in\s*)?[:\s]*(\d{4})\b/i.exec(text) || /(?:[*x\u2022]{4}[\s-]?){3}(\d{4})\b/i.exec(text);
  if (m) acc.cardEnding = m[1];
  m = /\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?)\b/.exec(text);
  if (m && /^GB|^IE|^[A-Z]{2}\d{2}/.test(m[1])) acc.iban = m[1].replace(/\s/g, '');
  m = /(?:roll|member(?:ship)?|customer)\s*(?:number|no\.?)?[:\s]*([A-Z0-9\-]*\d[A-Z0-9\-]*)\b/i.exec(text)
    || /(?:číslo účtu|číslo účtu\/kód banky|account)[:\s]*(\d{1,6}-?\d{2,10}\/\d{4})/i.exec(text);
  if (m) acc.other = m[1];
  let issuer = '';
  if (first) {
    const top = first.lines.filter(function (l) { return l.y < first.height * 0.22; });
    let biggest = 0;
    for (const l of top) biggest = Math.max(biggest, l.size);
    const big = top.filter(function (l) { return l.size >= biggest - 0.5; });
    if (big.length) {
      const w = big[0].words.filter(function (x) { return x.size >= biggest - 0.5; });
      let ws = [];
      for (const x of w) { if (ws.length && x.x0 - ws[ws.length - 1].x1 > 2 * x.size) break; ws.push(x); }
      issuer = ws.map(function (x) { return x.text; }).join(' ');
    }
  }
  acc.issuer = issuer.replace(/\s+/g, ' ').trim();
  // what kind of account: from the top of the first page, not the payments
  let topText = '';
  if (first) {
    const head = CF.findHeader(first.lines);
    const cut = head ? head.y0 : first.height * 0.35;
    topText = first.lines.filter(function (l) { return l.y < cut; }).map(function (l) { return l.text; }).join('\n');
  }
  const lower = topText.toLowerCase();
  acc.kind = /credit limit|minimum payment|card number|available credit|card ending|new spending/.test(lower) ? 'card'
    : /saver|savings|isa\b|interest rate|roll number/.test(lower) ? 'savings' : 'current';
  if (acc.sortCode && acc.number) acc.key = acc.sortCode + ' ' + acc.number;
  else if (acc.iban) acc.key = acc.iban;
  else if (acc.cardEnding) acc.key = (acc.issuer || 'card') + ' card ' + acc.cardEnding;
  else if (acc.other) acc.key = (acc.issuer || '') + ' ' + acc.other;
  else acc.key = acc.issuer || 'account';
  acc.label = acc.sortCode && acc.number ? acc.sortCode + ' \u2026' + acc.number.slice(-4)
    : acc.cardEnding ? 'card ending ' + acc.cardEnding
    : acc.iban ? acc.iban.slice(0, 4) + ' \u2026' + acc.iban.slice(-4)
    : acc.other ? acc.other : '';
  return acc;
};
