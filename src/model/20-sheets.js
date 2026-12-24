// ---------------------------------------------------------------------------
// Tables in: CSV and TSV in any delimiter, Excel .xlsx, LibreOffice .ods,
// tables in a saved web page, and text pasted from an email, a web page or a
// PDF. Everything becomes a grid of cells: { text, kind, day?, min?, num? }.
// ---------------------------------------------------------------------------

function blankCell() { return { text: '', kind: 'blank' }; }
function textCell(s) { const t = tidy(s); return t ? { text: t, kind: 'text' } : blankCell(); }

function splitCSV(text, delim) {
  const rows = [];
  let row = [], field = '', i = 0, inQ = false, quotedField = false;
  const n = text.length;
  while (i < n) {
    const c = text[i];
    if (inQ) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
        inQ = false; i++; continue;
      }
      field += c; i++; continue;
    }
    if (c === '"' && (field === '' || /^\s*$/.test(field))) { inQ = true; quotedField = true; field = ''; i++; continue; }
    if (c === delim) { row.push(field); field = ''; quotedField = false; i++; continue; }
    if (c === '\r' || c === '\n') {
      row.push(field); rows.push(row); row = []; field = ''; quotedField = false;
      if (c === '\r' && text[i + 1] === '\n') i++;
      i++; continue;
    }
    field += c; i++;
  }
  if (field !== '' || row.length || quotedField) { row.push(field); rows.push(row); }
  return rows;
}

function sniffDelimiter(text) {
  const sample = text.slice(0, 20000);
  let best = ',', bestScore = -1;
  [',', ';', '\t', '|'].forEach(function (d) {
    const rows = splitCSV(sample, d).filter(function (r) { return r.join('').trim() !== ''; }).slice(0, 60);
    if (!rows.length) return;
    const counts = {};
    rows.forEach(function (r) { counts[r.length] = (counts[r.length] || 0) + 1; });
    let mode = 1, modeN = 0;
    Object.keys(counts).forEach(function (k) { if (+k > 1 && counts[k] > modeN) { mode = +k; modeN = counts[k]; } });
    const score = mode > 1 ? modeN / rows.length * Math.min(mode, 12) : 0;
    if (score > bestScore) { bestScore = score; best = d; }
  });
  return best;
}

function parseCSVTable(text) {
  const delim = sniffDelimiter(text);
  const rows = splitCSV(text.replace(/^\ufeff/, ''), delim).map(function (r) { return r.map(textCell); });
  return { rows: rows, delimiter: delim };
}

// --- a small XML reader, enough for spreadsheet files ----------------------
const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0', ndash: '\u2013', mdash: '\u2014', pound: '\u00a3',
  euro: '\u20ac', hellip: '\u2026', rsquo: '\u2019', lsquo: '\u2018', ldquo: '\u201c', rdquo: '\u201d', eacute: '\u00e9', copy: '\u00a9' };
function decodeEntities(s) {
  return s.replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z]+);/gi, function (all, e) {
    if (e[0] === '#') {
      const cp = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return cp > 0 && cp < 0x110000 ? String.fromCodePoint(cp) : '';
    }
    const k = e.toLowerCase();
    return Object.prototype.hasOwnProperty.call(ENTITIES, k) ? ENTITIES[k] : all;
  });
}

// Returns a root node { name, attrs, children } where children are nodes or strings.
function parseXML(src) {
  const root = { name: '#root', attrs: {}, children: [] };
  const stack = [root];
  const re = /<!\[CDATA\[([\s\S]*?)\]\]>|<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<!DOCTYPE[^>]*>|<\/([^\s>]+)\s*>|<([^\s/>]+)((?:\s+[^\s=/>]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+)/g;
  let m;
  while ((m = re.exec(src))) {
    const top = stack[stack.length - 1];
    if (m[1] != null) top.children.push(m[1]);
    else if (m[2]) {
      for (let k = stack.length - 1; k > 0; k--) {
        if (stack[k].name === m[2]) { stack.length = k; break; }
      }
    } else if (m[3]) {
      const node = { name: m[3], attrs: {}, children: [] };
      const ar = /([^\s=]+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+))/g;
      let a;
      while ((a = ar.exec(m[4] || ''))) node.attrs[a[1]] = decodeEntities(a[3] != null ? a[3] : a[4] != null ? a[4] : a[5]);
      top.children.push(node);
      if (!m[5]) stack.push(node);
    } else if (m[6] != null) top.children.push(decodeEntities(m[6]));
  }
  return root;
}
function localName(n) { const i = n.indexOf(':'); return i >= 0 ? n.slice(i + 1) : n; }
function kids(node, name) {
  return node.children.filter(function (c) { return typeof c !== 'string' && (localName(c.name) === name || c.name === name); });
}
function kid(node, name) { const k = kids(node, name); return k.length ? k[0] : null; }
function findAll(node, name, out) {
  out = out || [];
  node.children.forEach(function (c) {
    if (typeof c === 'string') return;
    if (localName(c.name) === name || c.name === name) out.push(c);
    findAll(c, name, out);
  });
  return out;
}
function textOf(node) {
  if (typeof node === 'string') return node;
  return node.children.map(textOf).join('');
}

// --- Excel ------------------------------------------------------------------
const BUILTIN_DATE_FMTS = { 14: 'date', 15: 'date', 16: 'date', 17: 'date', 18: 'time', 19: 'time', 20: 'time', 21: 'time', 22: 'datetime',
  27: 'date', 30: 'date', 36: 'date', 45: 'time', 46: 'time', 47: 'time', 50: 'date', 57: 'date' };

function classifyFormat(code) {
  // [h]:mm and [hh]:mm are hours worked, a time
  if (/\[h+\]/i.test(String(code || ''))) return 'time';
  const c = String(code || '').replace(/"[^"]*"/g, '').replace(/\[[^\]]*\]/g, '').replace(/\\./g, '').toLowerCase();
  if (/general|^@$/.test(c) || !c) return null;
  const hasD = /[dy]/.test(c) || /mmm/.test(c), hasT = /[hs]/.test(c);
  if (hasD && hasT) return 'datetime';
  if (hasD) return 'date';
  if (hasT) return 'time';
  if (/^m+([^0#?]|$)/.test(c) && !/[0#]/.test(c)) return 'date';
  return null;
}

function serialToCell(v, kind, date1904) {
  const serial = +v;
  let days = Math.floor(serial + 1e-9);
  const frac = serial - days;
  const minutes = Math.round(frac * 1440);
  let dn;
  if (date1904) dn = dayNum(1904, 1, 1) + days;
  else {
    if (days >= 61) dn = dayNum(1899, 12, 30) + days;
    else dn = dayNum(1899, 12, 31) + days;
  }
  let mm = minutes, dd = dn;
  if (mm >= 1440) { mm -= 1440; dd += 1; }
  if (kind === 'time' && serial < 1) return { text: hm(mm), kind: 'time', min: mm, num: serial };
  if (kind === 'time') return { text: hm(mm), kind: 'time', min: mm, num: serial };
  if (kind === 'date' && mm === 0) return { text: isoDate(dd), kind: 'date', day: dd, num: serial };
  return { text: isoDate(dd) + ' ' + hm(mm), kind: 'datetime', day: dd, min: mm, num: serial };
}

function colIndex(ref) {
  const m = /^([A-Z]+)(\d+)$/i.exec(ref);
  if (!m) return null;
  let c = 0;
  for (let i = 0; i < m[1].length; i++) c = c * 26 + (m[1].toUpperCase().charCodeAt(i) - 64);
  return { c: c - 1, r: +m[2] - 1 };
}

function numText(n) {
  if (!isFinite(n)) return String(n);
  const r = Math.round(n * 1e9) / 1e9;
  return String(r);
}

function readXLSX(entries) {
  const wbE = zipEntry(entries, 'xl/workbook.xml');
  if (!wbE) throw new Error('This looks like a zip, but not an Excel workbook.');
  const wb = parseXML(utf8Decode(wbE.bytes()));
  const pr = findAll(wb, 'workbookPr')[0];
  const date1904 = !!(pr && (pr.attrs.date1904 === '1' || pr.attrs.date1904 === 'true'));
  const relsE = zipEntry(entries, 'xl/_rels/workbook.xml.rels');
  const rels = {};
  if (relsE) findAll(parseXML(utf8Decode(relsE.bytes())), 'Relationship').forEach(function (r) { rels[r.attrs.Id] = r.attrs.Target; });
  const shared = [];
  const ssE = zipEntry(entries, 'xl/sharedStrings.xml');
  if (ssE) {
    const ss = parseXML(utf8Decode(ssE.bytes()));
    findAll(ss, 'si').forEach(function (si) {
      const ts = findAll(si, 't').filter(function (t) { return true; });
      // ignore phonetic runs
      const rph = findAll(si, 'rPh');
      const skip = new Set();
      rph.forEach(function (r) { findAll(r, 't').forEach(function (t) { skip.add(t); }); });
      shared.push(ts.filter(function (t) { return !skip.has(t); }).map(textOf).join(''));
    });
  }
  const xfKinds = [];
  const stE = zipEntry(entries, 'xl/styles.xml');
  if (stE) {
    const st = parseXML(utf8Decode(stE.bytes()));
    const custom = {};
    findAll(st, 'numFmt').forEach(function (f) { custom[f.attrs.numFmtId] = f.attrs.formatCode; });
    const cellXfs = findAll(st, 'cellXfs')[0];
    if (cellXfs) kids(cellXfs, 'xf').forEach(function (xf) {
      const id = +xf.attrs.numFmtId || 0;
      xfKinds.push(custom[id] != null ? classifyFormat(custom[id]) : (BUILTIN_DATE_FMTS[id] || null));
    });
  }
  const sheets = [];
  findAll(wb, 'sheet').forEach(function (s) {
    const rid = s.attrs['r:id'] || s.attrs.id || Object.keys(s.attrs).filter(function (k) { return /:id$/.test(k); }).map(function (k) { return s.attrs[k]; })[0];
    let target = rels[rid];
    if (!target) return;
    target = target.replace(/^\//, '');
    if (!/^xl\//.test(target)) target = 'xl/' + target;
    const e = zipEntry(entries, target);
    if (!e) return;
    const x = parseXML(utf8Decode(e.bytes()));
    const rows = [];
    let maxC = 0;
    let lastRow = -1;
    findAll(x, 'row').forEach(function (row) {
      // a row without its number follows the one before it
      const r = row.attrs.r ? +row.attrs.r - 1 : lastRow + 1;
      lastRow = r;
      let nextC = 0;
      kids(row, 'c').forEach(function (c) {
        const pos = c.attrs.r ? colIndex(c.attrs.r) : { c: nextC, r: r };
        nextC = pos.c + 1;
        const t = c.attrs.t || 'n';
        const vNode = kid(c, 'v');
        const v = vNode ? textOf(vNode) : '';
        let cell;
        if (t === 's') cell = textCell(shared[+v] || '');
        else if (t === 'inlineStr') { const is = kid(c, 'is'); cell = textCell(is ? findAll(is, 't').map(textOf).join('') : ''); }
        else if (t === 'str') cell = textCell(v);
        else if (t === 'b') cell = { text: v === '1' ? 'TRUE' : 'FALSE', kind: 'bool' };
        else if (t === 'e') cell = textCell(v);
        else if (t === 'd') {
          const dm = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d))?/.exec(v);
          cell = dm ? (dm[4] ? { text: v, kind: 'datetime', day: dayNum(+dm[1], +dm[2], +dm[3]), min: +dm[4] * 60 + +dm[5] }
            : { text: v, kind: 'date', day: dayNum(+dm[1], +dm[2], +dm[3]) }) : textCell(v);
        } else if (v === '') cell = blankCell();
        else {
          const kind = xfKinds[+c.attrs.s || 0];
          cell = kind ? serialToCell(v, kind, date1904) : { text: numText(+v), kind: 'number', num: +v };
        }
        (rows[pos.r] = rows[pos.r] || [])[pos.c] = cell;
        if (pos.c + 1 > maxC) maxC = pos.c + 1;
      });
    });
    const merges = findAll(x, 'mergeCell').map(function (mc) {
      const parts = (mc.attrs.ref || '').split(':');
      const a = colIndex(parts[0]), b = colIndex(parts[1] || parts[0]);
      return a && b ? { r1: a.r, c1: a.c, r2: b.r, c2: b.c } : null;
    }).filter(Boolean);
    sheets.push({ name: s.attrs.name || 'Sheet', rows: finishGrid(rows, maxC, merges), merges: merges, hidden: s.attrs.state === 'hidden' });
  });
  return sheets;
}

function finishGrid(rows, maxC, merges) {
  const out = [];
  for (let r = 0; r < rows.length; r++) {
    const src = rows[r] || [];
    const row = [];
    for (let c = 0; c < maxC; c++) row.push(src[c] || blankCell());
    out.push(row);
  }
  (merges || []).forEach(function (m) {
    if (!out[m.r1]) return;
    const top = out[m.r1][m.c1];
    for (let r = m.r1; r <= m.r2 && r < out.length; r++) {
      for (let c = m.c1; c <= m.c2 && c < maxC; c++) {
        if (r === m.r1 && c === m.c1) { top.span = { rows: m.r2 - m.r1 + 1, cols: m.c2 - m.c1 + 1 }; continue; }
        out[r][c] = Object.assign({}, top, { merged: true, span: undefined });
      }
    }
  });
  // drop trailing blank rows
  while (out.length && out[out.length - 1].every(function (c) { return c.kind === 'blank'; })) out.pop();
  return out;
}

// --- LibreOffice / OpenDocument --------------------------------------------
function readODS(entries) {
  const e = zipEntry(entries, 'content.xml');
  if (!e) throw new Error('This looks like a zip, but not a spreadsheet.');
  const x = parseXML(utf8Decode(e.bytes()));
  const sheets = [];
  findAll(x, 'table').forEach(function (t) {
    const rows = [];
    const merges = [];
    let maxC = 0;
    findAll(t, 'table-row').forEach(function (row) {
      const rep = Math.min(+row.attrs['table:number-rows-repeated'] || 1, 200);
      const cells = [];
      row.children.forEach(function (c) {
        if (typeof c === 'string') return;
        const ln = localName(c.name);
        if (ln !== 'table-cell' && ln !== 'covered-table-cell') return;
        const crep = Math.min(+c.attrs['table:number-columns-repeated'] || 1, 400);
        let cell;
        const vt = c.attrs['office:value-type'];
        const ps = kids(c, 'p').map(function (p) {
          return p.children.map(function (k) {
            if (typeof k === 'string') return k;
            const kn = localName(k.name);
            if (kn === 's') return ' '.repeat(+k.attrs['text:c'] || 1);
            if (kn === 'tab') return ' ';
            if (kn === 'line-break') return ' ';
            return textOf(k);
          }).join('');
        });
        const shown = ps.join(' ');
        if (ln === 'covered-table-cell') cell = { text: '', kind: 'blank', covered: true };
        else if (vt === 'date') {
          const dm = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d))?/.exec(c.attrs['office:date-value'] || '');
          cell = dm ? (dm[4] && (+dm[4] || +dm[5]) ? { text: shown, kind: 'datetime', day: dayNum(+dm[1], +dm[2], +dm[3]), min: +dm[4] * 60 + +dm[5] }
            : { text: shown, kind: 'date', day: dayNum(+dm[1], +dm[2], +dm[3]) }) : textCell(shown);
        } else if (vt === 'time') {
          const tm = /PT(\d+)H(\d+)M/.exec(c.attrs['office:time-value'] || '');
          cell = tm ? { text: shown, kind: 'time', min: (+tm[1] % 24) * 60 + +tm[2] } : textCell(shown);
        } else if (vt === 'float' || vt === 'percentage' || vt === 'currency') {
          cell = { text: shown || numText(+c.attrs['office:value']), kind: 'number', num: +c.attrs['office:value'] };
        } else if (vt === 'boolean') cell = { text: shown, kind: 'bool' };
        else cell = textCell(shown);
        const span = +c.attrs['table:number-columns-spanned'] || 1, rspan = +c.attrs['table:number-rows-spanned'] || 1;
        for (let k = 0; k < crep; k++) {
          if (span > 1 || rspan > 1) merges.push({ r1: rows.length, c1: cells.length, r2: rows.length + rspan - 1, c2: cells.length + span - 1 });
          cells.push(Object.assign({}, cell));
        }
      });
      // trim trailing blanks inside the row
      while (cells.length && cells[cells.length - 1].kind === 'blank') cells.pop();
      for (let k = 0; k < rep; k++) { rows.push(cells.map(function (c) { return Object.assign({}, c); })); if (cells.length > maxC) maxC = cells.length; }
    });
    sheets.push({ name: t.attrs['table:name'] || 'Sheet', rows: finishGrid(rows, maxC, merges), merges: merges });
  });
  return sheets;
}

// --- Word documents ---------------------------------------------------------
// Rotas and fixture lists are often typed into Word. Tables come out as grids
// (gridSpan and vMerge become merged cells); the paragraphs come out as lines.
function readDOCX(entries) {
  const e = zipEntry(entries, 'word/document.xml');
  if (!e) throw new Error('This looks like a zip, but not a Word document.');
  const x = parseXML(utf8Decode(e.bytes()));
  const body = findAll(x, 'body')[0] || x;
  const runText = function (node) {
    let out = '';
    (function walk(n) {
      n.children.forEach(function (k) {
        if (typeof k === 'string') return;
        const ln = localName(k.name);
        if (ln === 't') out += textOf(k);
        else if (ln === 'tab') out += ' ';
        else if (ln === 'br' || ln === 'cr') out += ' ';
        else if (ln === 'delText' || ln === 'instrText') return;
        else if (ln === 'del') return;
        else walk(k);
      });
    })(node);
    return out;
  };
  const tables = [], lines = [];
  body.children.forEach(function (n) {
    if (typeof n === 'string') return;
    const ln = localName(n.name);
    if (ln === 'p') { lines.push(runText(n)); return; }
    if (ln !== 'tbl') { findAll(n, 'p').forEach(function (p) { lines.push(runText(p)); }); return; }
    const rows = [], merges = [];
    const vOpen = {};
    kids(n, 'tr').forEach(function (tr, ri) {
      const row = [];
      kids(tr, 'tc').forEach(function (tc) {
        const pr = kid(tc, 'tcPr');
        const span = pr && kid(pr, 'gridSpan') ? +kid(pr, 'gridSpan').attrs['w:val'] || 1 : 1;
        const vm = pr && kid(pr, 'vMerge');
        const text = kids(tc, 'p').map(runText).join(' ');
        const c0 = row.length;
        if (vm && vm.attrs['w:val'] !== 'restart' && vOpen[c0] != null) {
          const m = merges[vOpen[c0]];
          m.r2 = ri;
          for (let k = 0; k < span; k++) row.push(blankCell());
          return;
        }
        if (vm && vm.attrs['w:val'] === 'restart') { merges.push({ r1: ri, c1: c0, r2: ri, c2: c0 + span - 1 }); vOpen[c0] = merges.length - 1; }
        else { delete vOpen[c0]; if (span > 1) merges.push({ r1: ri, c1: c0, r2: ri, c2: c0 + span - 1 }); }
        row.push(textCell(text));
        for (let k = 1; k < span; k++) row.push(blankCell());
      });
      rows.push(row);
    });
    const maxC = rows.reduce(function (a, r) { return Math.max(a, r.length); }, 0);
    if (rows.length) tables.push({ name: 'Table ' + (tables.length + 1), rows: finishGrid(rows, maxC, merges), merges: merges });
  });
  return { tables: tables, lines: lines };
}

// --- Tables inside a saved web page ----------------------------------------
function readHTMLTables(html) {
  const src = html.replace(/<script[\s\S]*?<\/script>/gi, '').replace(/<style[\s\S]*?<\/style>/gi, '').replace(/<!--[\s\S]*?-->/g, '');
  const tables = [];
  const re = /<(\/?)(table|tr|td|th|br|p|div|li|caption)\b([^>]*)>/gi;
  const stack = [];
  let m, last = 0;
  let cur = null;
  function flushText(upto) {
    if (cur && cur.cell) cur.cell.text += src.slice(last, upto).replace(/<[^>]+>/g, ' ');
    else if (cur && cur.captionOpen) cur.caption += src.slice(last, upto).replace(/<[^>]+>/g, ' ');
  }
  function closeCell() { if (cur && cur.cell) { cur.row.push(cur.cell); cur.cell = null; } }
  function closeRow() { closeCell(); if (cur && cur.row) { cur.rows.push(cur.row); cur.row = null; } }
  while ((m = re.exec(src))) {
    flushText(m.index);
    last = re.lastIndex;
    const close = !!m[1], tag = m[2].toLowerCase(), attrs = m[3] || '';
    if (tag === 'table') {
      if (!close) { if (cur) stack.push(cur); cur = { rows: [], row: null, cell: null, caption: '', captionOpen: false }; }
      else if (cur) { closeRow(); tables.push(cur); cur = stack.pop() || null; }
    } else if (!cur) continue;
    else if (tag === 'caption') cur.captionOpen = !close;
    else if (tag === 'tr') { closeRow(); if (!close) cur.row = []; }
    else if (tag === 'td' || tag === 'th') {
      closeCell();
      if (!close) {
        if (!cur.row) cur.row = [];
        const cs = /colspan\s*=\s*["']?(\d+)/i.exec(attrs), rs = /rowspan\s*=\s*["']?(\d+)/i.exec(attrs);
        cur.cell = { text: '', colspan: cs ? Math.min(+cs[1], 50) : 1, rowspan: rs ? Math.min(+rs[1], 200) : 1 };
      }
    } else if (cur.cell && (tag === 'br' || tag === 'p' || tag === 'div' || tag === 'li')) cur.cell.text += ' ';
  }
  return tables.map(function (t) {
    const grid = [];
    const pending = [];
    t.rows.forEach(function (r, ri) {
      const row = [];
      let ci = 0;
      function fillPending() { while (pending[ci] && pending[ci].left > 0) { row[ci] = Object.assign({}, pending[ci].cell, { merged: true }); pending[ci].left--; ci++; } }
      r.forEach(function (c) {
        fillPending();
        const cell = textCell(decodeEntities(c.text));
        for (let k = 0; k < c.colspan; k++) {
          row[ci] = k ? Object.assign({}, cell, { merged: true }) : cell;
          if (c.rowspan > 1) pending[ci] = { cell: cell, left: c.rowspan - 1 };
          ci++;
        }
      });
      fillPending();
      grid.push(row);
    });
    const maxC = grid.reduce(function (a, r) { return Math.max(a, r.length); }, 0);
    return { name: clean(decodeEntities(t.caption)) || 'Table', rows: grid.map(function (r) { const o = []; for (let c = 0; c < maxC; c++) o.push(r[c] || blankCell()); return o; }) };
  }).filter(function (t) { return t.rows.length >= 2; });
}

// --- Text pasted from somewhere ---------------------------------------------
// Decides between tab-separated, comma-separated, columns lined up with
// spaces (copied out of a PDF) and plain lines (a fixture list).
function readPastedText(text) {
  const t = text.replace(/^\ufeff/, '').replace(/\r\n?/g, '\n');
  const lines = t.split('\n');
  const nonEmpty = lines.filter(function (l) { return l.trim(); });
  if (!nonEmpty.length) return { kind: 'empty', rows: [] };
  const tabbed = nonEmpty.filter(function (l) { return l.indexOf('\t') >= 0; }).length;
  if (tabbed >= Math.max(2, nonEmpty.length * 0.5)) {
    return { kind: 'table', how: 'tab-separated', rows: splitCSV(t, '\t').map(function (r) { return r.map(textCell); }) };
  }
  const delim = sniffDelimiter(t);
  if (delim !== '\t') {
    const rows = splitCSV(t, delim).filter(function (r) { return r.join('').trim(); });
    const multi = rows.filter(function (r) { return r.length >= 3; }).length;
    const counts = {};
    rows.forEach(function (r) { counts[r.length] = (counts[r.length] || 0) + 1; });
    const topCount = Math.max.apply(null, Object.keys(counts).map(function (k) { return counts[k]; }));
    if (multi >= rows.length * 0.6 && topCount >= rows.length * 0.6 && rows.length >= 2) {
      return { kind: 'table', how: delim === ',' ? 'comma-separated' : 'separated by "' + delim + '"', rows: splitCSV(t, delim).map(function (r) { return r.map(textCell); }) };
    }
  }
  const spaced = nonEmpty.filter(function (l) { return /\S {2,}\S/.test(l.trim()); });
  if (spaced.length >= nonEmpty.length * 0.7 && nonEmpty.length >= 2) {
    const split = nonEmpty.map(function (l) { return l.trim().split(/ {2,}/); });
    const counts = {};
    split.forEach(function (r) { counts[r.length] = (counts[r.length] || 0) + 1; });
    const mode = +Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; })[0];
    if (mode >= 3 && counts[mode] >= split.length * 0.6) {
      return { kind: 'table', how: 'columns lined up with spaces', rows: lines.map(function (l) { return l.trim() ? l.trim().split(/ {2,}/).map(textCell) : []; }) };
    }
  }
  return { kind: 'lines', lines: lines };
}

M.sheets = { splitCSV, sniffDelimiter, parseCSVTable, parseXML, readXLSX, readODS, readDOCX, readHTMLTables, readPastedText, classifyFormat, serialToCell, textCell };
