/* ---------- Excel workbooks (.xlsx) ---------- */

// Column headings that say what a whole column holds, so a membership list's
// "Email" column is taken out cell by cell even where the cells alone would
// not be recognised (a phone number saved as a number loses its leading 0).
const COLUMN_LABELS = [
  [/e-?mail/i, 'email'], [/\b(phone|mobile|tel|telephone|contact number)\b/i, 'phone'], [/sort\s*code/i, 'sortcode'],
  [/\b(account\s*(no|number|num)|acc\s*no|bank account)\b/i, 'account'], [/\b(national insurance|ni\s*(no|number))\b/i, 'ni'],
  [/\b(date of birth|dob|birth\s*date|birthday)\b/i, 'dob'], [/\b(post\s*code|zip)\b/i, 'postcode'],
  [/^(address|home address|street|address line \d|address \d|town|city)$/i, 'address'],
  [/^(name|full name|first name|forename|given name|surname|last name|family name|student name|member name|employee name|contact name|player)$/i, 'name'],
  [/\biban\b/i, 'iban'], [/\bcard\s*(no|number)\b/i, 'card'], [/\bnhs\b/i, 'nhs'],
  [/\b(student\s*(id|no|number)|employee\s*(id|no|number)|staff\s*(id|no|number)|membership\s*(no|number|id)|member\s*(no|number|id)|passport|customer\s*(id|no|number)|payroll\s*(no|number))\b/i, 'ref']
];

function columnKind(header) {
  const t = String(header || '').trim();
  if (!t || t.length > 40) return null;
  for (const [re, k] of COLUMN_LABELS) if (re.test(t)) return k;
  return null;
}

// What a cell under a heading must look like to count: a "Membership no"
// column's "Paid members" total is not a membership number.
const COLUMN_VALUE = {
  email: v => /@/.test(v), phone: v => digitsOnly(v).length >= 9, ref: v => /\d/.test(v), card: v => digitsOnly(v).length >= 12,
  account: v => digitsOnly(v).length >= 6, sortcode: v => digitsOnly(v).length === 6, ni: v => /\d/.test(v), nhs: v => digitsOnly(v).length === 10,
  iban: v => /\d/.test(v), dob: v => /\d/.test(v), postcode: v => /\d/.test(v),
  name: v => /[A-Za-z]/.test(v) && !/\d/.test(v) && !/\b(total|totals|subtotal|members|count|sum|average)\b/i.test(v)
};

// Excel keeps dates as day numbers counted from 30 December 1899.
function excelDate(n) {
  const d = new Date(Date.UTC(1899, 11, 30) + Math.round(Number(n)) * 86400000);
  return String(d.getUTCDate()).padStart(2, '0') + '/' + String(d.getUTCMonth() + 1).padStart(2, '0') + '/' + d.getUTCFullYear();
}

function colLetters(ref) { const m = /^([A-Z]+)/.exec(ref || ''); return m ? m[1] : ''; }
function colIndex(letters) { let n = 0; for (const ch of letters) n = n * 26 + (ch.charCodeAt(0) - 64); return n; }
function rowNumber(ref) { const m = /(\d+)$/.exec(ref || ''); return m ? parseInt(m[1], 10) : 0; }

function relTargets(entries, relsPath, baseDir) {
  const m = entryMap(entries);
  const out = {};
  const e = m.get(relsPath);
  if (!e) return out;
  for (const x of xmlTokens(partText(e))) {
    if (x.text || x.tag !== 'Relationship') continue;
    let t = attr(x.t, 'Target') || '';
    if (!/External/.test(attr(x.t, 'TargetMode') || '')) t = t.startsWith('/') ? t.slice(1) : baseDir + t;
    out[attr(x.t, 'Id')] = { target: t.replace(/\/[^/]+\/\.\.\//g, '/'), type: attr(x.t, 'Type') || '', external: /External/.test(attr(x.t, 'TargetMode') || '') };
  }
  return out;
}

function siText(toks, a, b) {
  let t = '', inPh = 0, inT = false;
  for (let i = a; i <= b; i++) {
    const x = toks[i];
    if (!x.text && x.tag === 'rPh' && !x.self) { inPh += x.close ? -1 : 1; continue; }
    if (!x.text && x.tag === 't' && !x.self) { inT = !x.close; continue; }
    if (x.text && inT && !inPh) t += decodeXml(x.t);
  }
  return t;
}

// Read a workbook: its sheets (with hidden state), cells with their text,
// hidden rows and columns, shared strings and which column headings mean what.
function xlsxRead(entries) {
  const m = entryMap(entries);
  const wbE = m.get('xl/workbook.xml');
  if (!wbE) throw new Error('This zip is not an Excel workbook (it has no xl/workbook.xml inside).');
  const rels = relTargets(entries, 'xl/_rels/workbook.xml.rels', 'xl/');
  const shared = [];
  const ssE = m.get('xl/sharedStrings.xml');
  if (ssE) {
    const toks = xmlTokens(partText(ssE));
    for (let i = 0; i < toks.length; i++) if (!toks[i].text && toks[i].tag === 'si' && !toks[i].close) {
      if (toks[i].self) { shared.push(''); continue; }
      const end = elementEnd(toks, i);
      shared.push(siText(toks, i, end));
      i = end;
    }
  }
  const sheets = [];
  for (const x of xmlTokens(partText(wbE))) {
    if (x.text || x.tag !== 'sheet' || x.close) continue;
    const rid = attr(x.t, 'r:id');
    const target = rels[rid] ? rels[rid].target : null;
    sheets.push({ name: attr(x.t, 'name') || 'Sheet', state: attr(x.t, 'state') || 'visible', path: target, cells: [], hiddenRows: new Set(), hiddenCols: [] });
  }
  for (const sh of sheets) {
    const e = sh.path && m.get(sh.path);
    if (!e) { sh.missing = true; continue; }
    const toks = xmlTokens(partText(e));
    let cell = null, inV = false, inF = false, inIs = 0, inT = false, inPh = 0;
    for (let i = 0; i < toks.length; i++) {
      const x = toks[i];
      if (x.text) {
        if (!cell) continue;
        if (inV) cell.v += decodeXml(x.t);
        else if (inF) cell.f += decodeXml(x.t);
        else if (inIs && inT && !inPh) cell.is += decodeXml(x.t);
        continue;
      }
      if (x.tag === 'row' && !x.close && /\bhidden="(1|true)"/.test(x.t)) { const r = parseInt(attr(x.t, 'r') || '', 10); if (r > 0) sh.hiddenRows.add(r); }
      else if (x.tag === 'col' && !x.close && /\bhidden="(1|true)"/.test(x.t)) sh.hiddenCols.push([parseInt(attr(x.t, 'min'), 10), parseInt(attr(x.t, 'max'), 10)]);
      else if (x.tag === 'c') {
        if (x.close) { if (cell) sh.cells.push(cell); cell = null; continue; }
        const c = { ref: attr(x.t, 'r') || '', type: attr(x.t, 't') || 'n', v: '', f: '', is: '' };
        if (x.self) { continue; }
        cell = c;
      } else if (x.tag === 'v' && !x.self) inV = !x.close;
      else if (x.tag === 'f' && !x.self) inF = !x.close;
      else if (x.tag === 'is' && !x.self) inIs += x.close ? -1 : 1;
      else if (x.tag === 't' && !x.self && inIs) inT = !x.close;
      else if (x.tag === 'rPh' && !x.self && inIs) inPh += x.close ? -1 : 1;
    }
    for (const c of sh.cells) {
      c.row = rowNumber(c.ref); c.col = colIndex(colLetters(c.ref));
      c.text = c.type === 's' ? (shared[parseInt(c.v, 10)] || '') : (c.type === 'inlineStr' ? c.is : c.v);
      c.hidden = sh.state !== 'visible' || sh.hiddenRows.has(c.row) || sh.hiddenCols.some(([a, b]) => c.col >= a && c.col <= b);
    }
    // The heading row: the first of the top five rows with two or more words in it.
    sh.columnKinds = {};
    const byRow = new Map();
    for (const c of sh.cells) if (c.row <= 5 && (c.type === 's' || c.type === 'inlineStr' || c.type === 'str') && c.text.trim()) { if (!byRow.has(c.row)) byRow.set(c.row, []); byRow.get(c.row).push(c); }
    const headRow = [...byRow.keys()].sort((a, b) => a - b).find(r => byRow.get(r).length >= 2);
    if (headRow) { sh.headRow = headRow; for (const c of byRow.get(headRow)) { const k = columnKind(c.text); if (k) sh.columnKinds[c.col] = { kind: k, label: c.text.trim() }; } }
  }
  return { sheets, shared };
}

// Every find in a workbook, one per stretch of a cell (or the whole cell when
// its column heading says what it holds). Cells that will be emptied because
// they are hidden are not listed: they go anyway.
function xlsxFindList(entries, rules, findOpts) {
  const book = xlsxRead(entries);
  const ex = (rules && rules.extras) || {};
  const on = findOpts.kinds || {};
  const list = [];
  book.sheets.forEach((sh, si) => {
    for (const c of sh.cells) {
      if (!c.text || (ex.hidden && c.hidden)) continue;
      const where = sh.name + '!' + c.ref;
      const ck = sh.columnKinds[c.col];
      if (ck && on[ck.kind] && c.row > sh.headRow && c.text.trim() && (!COLUMN_VALUE[ck.kind] || COLUMN_VALUE[ck.kind](c.text))) {
        let why = 'In the "' + ck.label + '" column';
        const isNum = c.type === 'n' && /^\d+(\.\d+)?$/.test(c.text);
        if (ck.kind === 'dob' && isNum && +c.text > 0 && +c.text < 80000) why += ' (a date saved as a day number: ' + excelDate(c.text) + ')';
        else if (ck.kind === 'phone' && isNum && !/^0/.test(c.text)) why += ' (saved as a number, so its first 0 is missing)';
        list.push({ kind: ck.kind, start: 0, end: c.text.length, text: c.text, why, sheet: si, ref: c.ref, where, key: si + '|' + c.ref + '|0|' + c.text.length });
        continue;
      }
      for (const f of findAll(c.text, findOpts)) list.push(Object.assign({}, f, { sheet: si, ref: c.ref, where, key: si + '|' + c.ref + '|' + f.start + '|' + f.end }));
    }
  });
  return { book, list };
}

function xlsxInventory(entries) {
  const items = [];
  const add = (id, label, detail, risk, samples, count) => items.push({ id, label, detail, risk, samples: (samples || []).filter(Boolean).slice(0, 6), count: count == null ? 1 : count });
  let book;
  try { book = xlsxRead(entries); } catch (e) { return { items }; }
  const hiddenSheets = book.sheets.filter(s => s.state !== 'visible' && s.cells.some(c => c.text));
  if (hiddenSheets.length) add('hiddensheets', 'Hidden sheets', plural0(hiddenSheets.length, 'sheet') + ' hidden from view' + (hiddenSheets.some(s => s.state === 'veryHidden') ? ' (one so hidden that Excel\'s Unhide does not list it)' : '') + ', with everything on ' + (hiddenSheets.length === 1 ? 'it' : 'them') + ' still in the file.', 'high', hiddenSheets.map(s => s.name + ' (' + s.cells.filter(c => c.text).length + ' cells)'), hiddenSheets.length);
  const hiddenCells = [];
  let rows = 0, cols = 0;
  for (const sh of book.sheets) {
    if (sh.state !== 'visible') continue;
    rows += sh.hiddenRows.size; cols += sh.hiddenCols.reduce((s, [a, b]) => s + (b - a + 1), 0);
    for (const c of sh.cells) if (c.hidden && c.text) hiddenCells.push(sh.name + '!' + c.ref + ': ' + c.text);
  }
  if ((rows || cols) && hiddenCells.length) add('hiddencells', 'Hidden rows and columns', (rows ? plural0(rows, 'row') : '') + (rows && cols ? ' and ' : '') + (cols ? plural0(cols, 'column') : '') + ' hidden, holding ' + plural0(hiddenCells.length, 'filled cell') + '. Anyone can unhide them.', hiddenCells.length ? 'high' : 'low', hiddenCells, hiddenCells.length);
  const notes = [], authors = new Set();
  for (const e of entries) {
    if (/^xl\/comments\d*\.xml$/.test(e.name)) {
      const toks = xmlTokens(partText(e));
      toks.forEach((x, i) => { if (x.text && i > 0 && toks[i - 1].tag === 'author' && !toks[i - 1].close) authors.add(decodeXml(x.t)); });
      for (let i = 0; i < toks.length; i++) if (!toks[i].text && toks[i].tag === 'comment' && !toks[i].close && !toks[i].self) { const end = elementEnd(toks, i); notes.push(siText(toks, i, end)); i = end; }
    }
    if (/^xl\/threadedComments\//.test(e.name)) { const toks = xmlTokens(partText(e)); toks.forEach((x, i) => { if (x.text && i > 0 && toks[i - 1].tag === 'text' && !toks[i - 1].close) notes.push(decodeXml(x.t)); }); }
  }
  const said = notes.filter(n => n.trim());
  notes.length = 0; notes.push(...said);
  if (notes.length) add('comments', 'Comments and notes', plural0(notes.length, 'comment') + (authors.size ? ' by ' + [...authors].join(', ') : '') + '.', 'high', notes, notes.length);
  const wb = partText(entryMap(entries).get('xl/workbook.xml'));
  const abs = /absPath[^>]*url="([^"]*)"/.exec(wb);
  if (abs) add('abspath', 'Where it was saved', 'The folder the workbook was last saved in, often with a user name: ' + decodeXml(abs[1]), 'medium', [decodeXml(abs[1])]);
  const core = entryMap(entries).get('docProps/core.xml'), app = entryMap(entries).get('docProps/app.xml');
  const props = Object.assign({}, core ? propValues(partText(core)) : {}, app ? propValues(partText(app)) : {});
  const who = ['creator', 'lastModifiedBy', 'Company', 'Manager', 'title', 'subject', 'keywords', 'description'].filter(k => props[k]).map(k => ({ creator: 'Author', lastModifiedBy: 'Last saved by', Company: 'Company', Manager: 'Manager', title: 'Title', subject: 'Subject', keywords: 'Keywords', description: 'Comments field' }[k] + ': ' + props[k]));
  if (who.length) add('metadata', 'Document properties', 'Names and notes saved in File, Info, not on any sheet.', 'medium', who, who.length);
  const pivots = entries.filter(e => /^xl\/pivotCache\/pivotCacheRecords\d*\.xml$/.test(e.name));
  if (pivots.length) add('pivot', 'Pivot table data store', 'A pivot table keeps its own full copy of the data it was built from, even rows the table does not show.', 'high', [], pivots.length);
  const ext = entries.filter(e => /^xl\/externalLinks\/_rels\//.test(e.name)).map(e => { const t = /Target="([^"]*)"/.exec(partText(e)); return t ? decodeXml(t[1]) : ''; }).filter(Boolean);
  if (ext.length) add('extlinks', 'Links to other files', 'Formulas that read other workbooks; the links name where those files are.', 'medium', ext, ext.length);
  const thumb = entries.find(e => /^docProps\/thumbnail\./i.test(e.name));
  if (thumb) add('thumbnail', 'Preview picture', 'A small picture of the first sheet as it was when last saved.', 'medium', [thumb.name]);
  return { items, book };
}

function plural0(n, one) { return n + ' ' + one + (n === 1 ? '' : 's'); }

function blankTextIn(xml, tags) {
  const toks = xmlTokens(xml);
  return xmlJoin(toks.map((x, i) => (x.text && i > 0 && !toks[i - 1].text && !toks[i - 1].close && tags.includes(toks[i - 1].tag)) ? { t: '', text: true } : x));
}

function redactString(text, finds, rules) {
  let t = text;
  mergeFinds(finds).sort((a, b) => b.start - a.start).forEach(f => { t = t.slice(0, f.start) + blockFor(f, rules) + t.slice(f.end); });
  return t;
}

// Make the cleaned and redacted workbook. A cell with something taken out
// becomes a plain text cell holding the redacted words (its formula goes);
// shared strings no cell uses any more are emptied so the originals are gone.
function xlsxRedact(entries, rules, findOpts, skip) {
  const ex = rules.extras || {};
  const { book, list } = xlsxFindList(entries, rules, findOpts);
  const log = [];
  const counts = { cells: 0, emptied: 0, comments: 0, properties: 0 };
  const byCell = new Map();
  const active = list.filter(f => !(skip && skip.has(f.key)));
  const wholeValues = new Set(active.filter(f => f.start === 0 && f.end === f.text.length).map(f => f.text));
  // A value shown elsewhere (a pivot table's data store, a chart's cache) is
  // blocked when it holds a find, or is the whole of a cell being taken out.
  const scrub = v => {
    const fi = findAll(v, findOpts);
    if (fi.length) return redactString(v, fi, rules);
    if (wholeValues.has(v)) return blockFor({ kind: 'word' }, rules);
    return null;
  };
  for (const f of active) {
    const k = f.sheet + '|' + f.ref;
    if (!byCell.has(k)) byCell.set(k, []);
    byCell.get(k).push(f);
  }
  const usedShared = new Set();
  const sheetOut = new Map();
  book.sheets.forEach((sh, si) => {
    const e = sh.path && entryMap(entries).get(sh.path);
    if (!e) return;
    const toks = xmlTokens(partText(e));
    const out = [];
    const cellText = new Map(sh.cells.map(c => [c.ref, c]));
    for (let i = 0; i < toks.length; i++) {
      const x = toks[i];
      if (!x.text && x.tag === 'c' && !x.close) {
        const end = elementEnd(toks, i);
        const ref = attr(x.t, 'r') || '';
        const c = cellText.get(ref);
        if (c && ex.hidden && c.hidden && c.text) { counts.emptied++; i = end; continue; }
        const finds = byCell.get(si + '|' + ref);
        if (c && finds && finds.length) {
          const text = redactString(c.text, finds, rules);
          let open = x.t.replace(/\st="[^"]*"/, '').replace(/\/?>$/, '') + ' t="inlineStr">';
          out.push({ t: open, tag: 'c' }, { t: '<is><t xml:space="preserve">' + encodeXml(text) + '</t></is>', text: true }, { t: '</c>', tag: 'c', close: true });
          finds.forEach(f => log.push({ where: f.where, kind: f.kind, why: f.why, text: f.text }));
          counts.cells++;
          i = end;
          continue;
        }
        if (c && c.type === 's') usedShared.add(parseInt(c.v, 10));
        for (let k = i; k <= end; k++) out.push(toks[k]);
        i = end;
        continue;
      }
      out.push(x);
    }
    sheetOut.set(sh.path, xmlJoin(out));
  });
  const outEntries = [];
  for (const e of entries) {
    const name = e.name;
    if (sheetOut.has(name)) { outEntries.push({ name, data: utf8(sheetOut.get(name)) }); continue; }
    if (/^docProps\/thumbnail\./i.test(name) && ex.metadata) continue;
    let xml = null;
    if (name === 'xl/sharedStrings.xml') {
      const toks = xmlTokens(partText(e));
      const out = [];
      let idx = 0;
      for (let i = 0; i < toks.length; i++) {
        const x = toks[i];
        if (!x.text && x.tag === 'si' && !x.close) {
          const end = x.self ? i : elementEnd(toks, i);
          if (usedShared.has(idx)) for (let k = i; k <= end; k++) out.push(toks[k]);
          else out.push({ t: '<si><t></t></si>', text: true });
          idx++; i = end; continue;
        }
        out.push(x);
      }
      xml = xmlJoin(out);
    } else if (/^xl\/comments\d*\.xml$/.test(name)) {
      if (ex.comments) { xml = blankTextIn(partText(e), ['t', 'author']); counts.comments++; }
      else xml = xmlJoin(xmlTokens(partText(e)).map(x => x.text ? (() => { const v = decodeXml(x.t); const fi = findAll(v, findOpts); return fi.length ? { t: encodeXml(redactString(v, fi, rules)), text: true } : x; })() : x));
    } else if (/^xl\/threadedComments\//.test(name) && ex.comments) {
      xml = blankTextIn(partText(e), ['text']);
    } else if (/^xl\/persons\//.test(name) && ex.comments) {
      xml = partText(e).replace(/displayName="[^"]*"/g, 'displayName=""').replace(/userId="[^"]*"/g, 'userId=""');
    } else if (/^xl\/pivotCache\/pivotCache(Records|Definition)\d*\.xml$/.test(name)) {
      xml = xmlJoin(xmlTokens(partText(e)).map(x => {
        if (x.text || x.close || !/^(s|n)$/.test(x.tag) && x.tag !== 'cacheField') return x;
        const v = attr(x.t, 'v');
        if (v == null) return x;
        const nv = scrub(v);
        return nv == null ? x : { ...x, t: setAttr(x.t, 'v', nv) };
      }));
    } else if (/^xl\/charts\/chart\d*\.xml$/.test(name)) {
      xml = xmlJoin(xmlTokens(partText(e)).map(x => {
        if (!x.text) return x;
        const nv = scrub(decodeXml(x.t));
        return nv == null ? x : { t: encodeXml(nv), text: true };
      }));
    } else if (name === 'xl/workbook.xml') {
      let toks = xmlTokens(partText(e));
      if (ex.metadata) {
        const out = [];
        for (let i = 0; i < toks.length; i++) {
          const x = toks[i];
          if (!x.text && x.tag === 'mc:AlternateContent' && !x.close && !x.self) {
            const end = elementEnd(toks, i);
            if (/absPath/.test(xmlJoin(toks.slice(i, end + 1)))) { i = end; continue; }
          }
          if (!x.text && /absPath$/.test(x.tag)) continue;
          out.push(x);
        }
        toks = out;
      }
      // Ask Excel to recalculate, so formulas that used a removed value show the block.
      let s2 = xmlJoin(toks);
      if (/<calcPr\b/.test(s2)) s2 = s2.replace(/<calcPr\b(?![^>]*fullCalcOnLoad)/, '<calcPr fullCalcOnLoad="1"');
      else s2 = s2.replace('</workbook>', '<calcPr fullCalcOnLoad="1"/></workbook>');
      xml = s2;
    } else if (PROP_PARTS.includes(name)) {
      xml = cleanPropsPart(partText(e), ex, findOpts, rules);
      if (ex.metadata) counts.properties++;
    }
    if (xml != null) outEntries.push({ name, data: utf8(xml) });
    else outEntries.push(e);
  }
  if (ex.metadata) outEntries.forEach((e, i) => {
    if (e.name === '_rels/.rels') outEntries[i] = { name: e.name, data: utf8(xmlJoin(dropElements(xmlTokens(partText(e)), (tag, x) => tag === 'Relationship' && /thumbnail/.test(attr(x.t, 'Type') || '')).toks)) };
    if (e.name === '[Content_Types].xml') outEntries[i] = { name: e.name, data: utf8(xmlJoin(dropElements(xmlTokens(partText(e)), (tag, x) => tag === 'Override' && /thumbnail/i.test(attr(x.t, 'PartName') || '')).toks)) };
  });
  return { entries: outEntries, log, counts };
}

function xlsxAllTextFrom(entries) {
  const bits = [];
  for (const e of entries) {
    if (!/\.(xml|rels)$/.test(e.name)) continue;
    const xml = partText(e);
    bits.push(...textNodes(xml));
    xmlTokens(xml).forEach(x => { if (!x.text && !x.close) for (const a of ['v', 'url', 'Target', 'displayName', 'name']) { const v = attr(x.t, a); if (v) bits.push(v); } });
  }
  return bits.join('\n');
}
