// ---------------------------------------------------------------- lists: CSV

function csvRows(text, delim) {
  const rows = [];
  let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; } else q = false;
      } else cell += ch;
    } else if (ch === '"' && cell.replace(/[ \t]/g, '') === '') { q = true; cell = ''; }
    else if (ch === delim) { row.push(cell); cell = ''; }
    else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); rows.push(row); row = []; cell = '';
    } else cell += ch;
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push(row); }
  // Excel writes ="00123" to keep leading zeros
  return rows.map((r) => r.map((c) => (/^="(.*)"$/.test(c) ? c.slice(2, -1) : c)));
}

function sniffDelimiter(text) {
  const sample = text.slice(0, 20000);
  let best = ',', bestScore = -1;
  for (const d of ['\t', ',', ';', '|']) {
    const rows = csvRows(sample, d).slice(0, 30).filter((r) => r.some((c) => c.trim() !== ''));
    if (!rows.length) continue;
    const counts = Object.create(null);
    for (const r of rows) counts[r.length] = (counts[r.length] || 0) + 1;
    let mode = 1, freq = 0;
    for (const k in counts) if (counts[k] > freq || (counts[k] === freq && +k > mode)) { mode = +k; freq = counts[k]; }
    if (mode < 2) continue;
    const score = freq * 10 + mode;
    if (score > bestScore) { bestScore = score; best = d; }
  }
  return best;
}

// ---------------------------------------------------------------- lists: Excel (.xlsx)

function excelDate(serial, date1904) {
  const clock = Math.round((serial % 1) * 86400);
  const two = (n) => String(n).padStart(2, '0');
  if (serial >= 0 && serial < 1) return `${two(Math.floor(clock / 3600) % 24)}:${two(Math.floor(clock / 60) % 60)}`; // a time on its own
  const ms = Math.round(((date1904 ? serial + 1462 : serial) - 25569) * 86400000);
  const d = new Date(ms);
  const day = `${d.getUTCFullYear()}-${two(d.getUTCMonth() + 1)}-${two(d.getUTCDate())}`;
  if (clock === 0 || clock === 86400) return day;
  return `${day} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`;
}
function styledNumber(raw, style) {
  const n = Number(raw);
  if (!style || raw === '' || !isFinite(n)) return plainNumber(raw);
  if (style.percent) return plainNumber(String(Number((n * 100).toPrecision(12)))) + '%';
  return formatNumber(n, `${style.sign}#,##0${style.places ? '.' + '0'.repeat(style.places) : ''}`);
}
function plainNumber(v) {
  const n = Number(v);
  if (!isFinite(n)) return String(v);
  return String(Number(n.toPrecision(15)));
}
function colIndex(ref) {
  const m = /^([A-Z]+)/.exec(ref || '');
  if (!m) return -1;
  let n = 0;
  for (const ch of m[1]) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n - 1;
}
function colLetter(i) {
  let s = '';
  i += 1;
  while (i) { const r = (i - 1) % 26; s = String.fromCharCode(65 + r) + s; i = Math.floor((i - 1) / 26); }
  return s;
}

function readXlsx(zip) {
  const notes = [];
  const wbXml = zipGet(zip, 'xl/workbook.xml');
  if (!wbXml) throw new Error('this does not look like an Excel workbook (no xl/workbook.xml inside)');
  const wb = parseXml(fromUtf8(wbXml));
  const date1904 = findAll(wb, 'workbookPr').some((n) => /^(1|true)$/.test(attr(n, 'date1904') || ''));
  const relsXml = zipGet(zip, 'xl/_rels/workbook.xml.rels');
  const rels = {};
  if (relsXml) for (const r of findAll(parseXml(fromUtf8(relsXml)), 'Relationship')) rels[attr(r, 'Id')] = attr(r, 'Target');
  const strings = [];
  const sst = zipGet(zip, 'xl/sharedStrings.xml');
  if (sst) {
    for (const si of findAll(parseXml(fromUtf8(sst)), 'si')) {
      // plain text, or rich text runs; skip phonetic guides
      let s = '';
      for (const c of si.c) {
        if (isEl(c, 't')) s += textOf(c);
        else if (isEl(c, 'r')) s += textOf(child(c, 't'));
      }
      strings.push(s);
    }
  }
  const dateStyles = [], moneyStyles = [];
  const stylesXml = zipGet(zip, 'xl/styles.xml');
  if (stylesXml) {
    const st = parseXml(fromUtf8(stylesXml));
    const custom = {};
    for (const f of findAll(st, 'numFmt')) custom[attr(f, 'numFmtId')] = attr(f, 'formatCode') || '';
    const xfs = child(findAll(st, 'cellXfs')[0] || { c: [] }, 'xf') ? children(findAll(st, 'cellXfs')[0], 'xf') : [];
    xfs.forEach((xf, i) => {
      const id = +(attr(xf, 'numFmtId') || 0);
      const code = custom[id] || '';
      const stripped = code.replace(/"[^"]*"/g, '').replace(/\[[^\]]*\]/g, '');
      // £#,##0.00 and 0% are part of what the cell says, so they are kept
      const sign = /[£$€]/.exec(code.replace(/\[\$([^\]-]*)[^\]]*\]/g, '$1'));
      const places = (/0\.(0+)/.exec(code) || ['', ''])[1].length;
      if (id === 9 || id === 10 || /%/.test(stripped)) moneyStyles[i] = { percent: true };
      else if (sign || (id >= 5 && id <= 8)) moneyStyles[i] = { sign: sign ? sign[0] : '£', places: sign ? places : id >= 7 ? 2 : 0 };
      dateStyles[i] = (id >= 14 && id <= 22) || (id >= 45 && id <= 47) || (id >= 27 && id <= 36) || /[dmyhs]/i.test(stripped) && !/^[#0.,%\s]*$/.test(stripped);
    });
  }
  const sheets = [];
  for (const s of findAll(wb, 'sheet')) {
    const rid = attr(s, 'r:id') || attr(s, 'id');
    let target = rels[rid] || '';
    target = target.replace(/^\//, '').replace(/^xl\//, '');
    const xml = zipGet(zip, 'xl/' + target);
    if (!xml) continue;
    const doc = parseXml(fromUtf8(xml));
    const rows = [];
    for (const r of findAll(doc, 'row')) {
      const rn = +(attr(r, 'r') || rows.length + 1);
      const cells = [];
      let pos = 0;
      for (const c of children(r, 'c')) {
        const ref = attr(c, 'r');
        const ci = ref ? colIndex(ref) : pos;
        pos = ci + 1;
        const t = attr(c, 't');
        const v = child(c, 'v');
        let value = '';
        if (t === 's') value = strings[+textOf(v)] || '';
        else if (t === 'inlineStr') value = textOf(child(c, 'is'));
        else if (t === 'str') value = textOf(v);
        else if (t === 'b') value = textOf(v) === '1' ? 'TRUE' : 'FALSE';
        else if (t === 'e') value = '';
        else if (v) {
          const raw = textOf(v);
          const style = +(attr(c, 's') || 0);
          value = dateStyles[style] && raw !== '' && isFinite(+raw) ? excelDate(+raw, date1904) : styledNumber(raw, moneyStyles[style]);
        }
        cells[ci] = value;
      }
      for (let k = 0; k < cells.length; k++) if (cells[k] === undefined) cells[k] = '';
      while (rows.length < rn - 1) rows.push([]);
      rows[rn - 1] = cells;
    }
    sheets.push({ name: attr(s, 'name') || 'Sheet', rows, hidden: attr(s, 'state') === 'hidden' });
  }
  if (!sheets.length) notes.push('The workbook has no sheets this page could read.');
  return { sheets, notes };
}

// ---------------------------------------------------------------- lists: OpenDocument (.ods)

function readOds(zip) {
  const xml = zipGet(zip, 'content.xml');
  if (!xml) throw new Error('this does not look like an OpenDocument spreadsheet (no content.xml inside)');
  const doc = parseXml(fromUtf8(xml));
  const sheets = [];
  const cellText = (cell) => {
    const parts = [];
    for (const p of children(cell, 'text:p')) {
      let s = '';
      (function walk(n) {
        for (const c of n.c) {
          if (typeof c === 'string') s += c;
          else if (isEl(c, 'text:s')) s += ' '.repeat(+(attr(c, 'text:c') || 1));
          else if (isEl(c, 'text:tab')) s += '\t';
          else if (isEl(c, 'text:line-break')) s += '\n';
          else if (isEl(c)) walk(c);
        }
      })(p);
      parts.push(s);
    }
    return parts.join('\n');
  };
  for (const t of findAll(doc, 'table:table')) {
    const rows = [];
    for (const r of findAll(t, 'table:table-row')) {
      const cells = [];
      for (const c of r.c.filter((x) => isEl(x, 'table:table-cell') || isEl(x, 'table:covered-table-cell'))) {
        const rep = Math.min(+(attr(c, 'table:number-columns-repeated') || 1), 200);
        const type = attr(c, 'office:value-type');
        let v;
        if (type === 'date') v = (attr(c, 'office:date-value') || '').replace('T', ' ').replace(/:\d\d(\.\d+)?$/, '').replace(/ 00:00$/, '');
        else if (type === 'float' || type === 'currency' || type === 'percentage') v = cellText(c) || plainNumber(attr(c, 'office:value'));
        else v = cellText(c);
        for (let k = 0; k < rep; k++) cells.push(v);
      }
      while (cells.length && cells[cells.length - 1] === '') cells.pop();
      const rep = Math.min(+(attr(r, 'table:number-rows-repeated') || 1), cells.length ? 1000 : 1);
      for (let k = 0; k < rep; k++) rows.push(cells.slice());
    }
    while (rows.length && !rows[rows.length - 1].length) rows.pop();
    sheets.push({ name: attr(t, 'table:name') || 'Sheet', rows, hidden: false });
  }
  return { sheets, notes: [] };
}

// ---------------------------------------------------------------- lists: contacts (.vcf)

function readVcf(text) {
  const unfolded = text.replace(/\r\n/g, '\n').replace(/=\n/g, '\u0000QP\u0000').replace(/\n[ \t]/g, '').replace(/\u0000QP\u0000/g, '=\n');
  const header = ['Full name', 'Title', 'First name', 'Last name', 'Organisation', 'Email', 'Phone',
    'Address 1', 'Address 2', 'Town', 'County', 'Postcode', 'Country'];
  const rows = [header];
  let card = null;
  const unesc = (s) => s.replace(/\\n/gi, '\n').replace(/\\([,;\\])/g, '$1');
  const qp = (s) => {
    const bytes = [];
    const raw = s.replace(/=\n/g, '');
    for (let i = 0; i < raw.length; i++) {
      if (raw[i] === '=' && /^[0-9A-F]{2}$/i.test(raw.slice(i + 1, i + 3))) { bytes.push(parseInt(raw.slice(i + 1, i + 3), 16)); i += 2; }
      else bytes.push(raw.charCodeAt(i) & 255);
    }
    return decodeText(Uint8Array.from(bytes)).text;
  };
  for (const line of unfolded.split('\n')) {
    const m = /^(?:[A-Za-z0-9-]+\.)?([A-Za-z-]+)((?:;[^:]*)?):(.*)$/.exec(line);
    if (!m) continue;
    const key = m[1].toUpperCase();
    const params = m[2].toUpperCase();
    let value = /ENCODING=QUOTED-PRINTABLE/.test(params) ? qp(m[3]) : m[3];
    if (key === 'BEGIN') card = { fn: '', n: [], email: '', tel: '', org: '', adr: [], title: '' };
    else if (key === 'END' && card) {
      const name = card.fn || [card.n[3], card.n[1], card.n[2], card.n[0]].filter(Boolean).join(' ');
      rows.push([name, card.n[3] || '', card.n[1] || '', card.n[0] || '', card.org, card.email, card.tel,
        card.adr[2] || '', card.adr[1] || '', card.adr[3] || '', card.adr[4] || '', card.adr[5] || '', card.adr[6] || '']);
      card = null;
    } else if (card) {
      if (key === 'FN') card.fn = unesc(value);
      else if (key === 'N') card.n = value.split(';').map(unesc);
      else if (key === 'EMAIL' && (!card.email || /PREF/.test(params))) card.email = unesc(value);
      else if (key === 'TEL' && (!card.tel || /PREF|CELL/.test(params))) card.tel = unesc(value);
      else if (key === 'ORG') card.org = value.split(';').map(unesc).filter(Boolean).join(', ');
      else if (key === 'ADR' && (!card.adr.length || /PREF|HOME/.test(params))) {
        card.adr = value.split(';').map(unesc);
        // street lines can arrive as one field with line breaks
        if (card.adr[2] && card.adr[2].includes('\n') && !card.adr[1]) {
          const [first, ...rest] = card.adr[2].split('\n');
          card.adr[2] = first; card.adr[1] = rest.join(', ');
        }
      }
    }
  }
  return { sheets: [{ name: 'Contacts', rows, hidden: false }], notes: [] };
}

// ---------------------------------------------------------------- lists: any file

function fileExt(name) { const m = /\.([a-z0-9]+)$/i.exec(name || ''); return m ? m[1].toLowerCase() : ''; }
function isZip(b) { return b && b.length > 4 && b[0] === 0x50 && b[1] === 0x4B && (b[2] === 3 || b[2] === 5 || b[2] === 7); }

// Read a list of people from whatever the user has: a CSV or text export,
// a pasted table, an Excel or OpenDocument workbook, or phone contacts.
function readListFile(name, data) {
  const ext = fileExt(name);
  const bytes = typeof data === 'string' ? null : data;
  if (bytes && bytes.length >= 8 && bytes[0] === 0xD0 && bytes[1] === 0xCF && bytes[2] === 0x11 && bytes[3] === 0xE0) {
    throw userError(`${name} is an older Excel workbook (.xls). Open it in Excel, Numbers or LibreOffice and save it as .xlsx or CSV, then bring that in.`);
  }
  if (bytes && bytes.length >= 4 && bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46) {
    throw userError(`${name} is a PDF. A list needs to be a spreadsheet or CSV: export it from wherever it came from, or copy the table and paste it in.`);
  }
  if (bytes && isZip(bytes)) {
    let zip;
    try { zip = readZip(bytes); } catch (e) {
      if (e.code === 'encrypted') throw userError(`${name} is password-protected. Open it, remove the password (File, Info, Protect Workbook in Excel) and save a copy.`);
      throw e;
    }
    if (zipGet(zip, 'xl/workbook.xml')) return Object.assign({ format: 'Excel workbook' }, readXlsx(zip));
    if (zipGet(zip, 'content.xml')) return Object.assign({ format: 'OpenDocument spreadsheet' }, readOds(zip));
    if (zipGet(zip, 'word/document.xml')) throw userError(`${name} is a Word document, so it goes in as the letter rather than the list.`);
    throw userError(`${name} is a zip file with no spreadsheet inside.`);
  }
  const decoded = decodeText(bytes || data);
  const text = decoded.text.replace(/^\uFEFF/, '');
  if (ext === 'vcf' || /^BEGIN:VCARD/im.test(text.slice(0, 2000))) {
    return Object.assign({ format: 'contacts (vCard)', encoding: decoded.encoding }, readVcf(text));
  }
  if (!text.trim()) throw userError(`${name || 'The pasted text'} is empty.`);
  if (/^\s*</.test(text) && /<table/i.test(text)) return Object.assign({ format: 'web page table', encoding: decoded.encoding }, readHtmlTable(text));
  const delim = sniffDelimiter(text);
  const label = { '\t': 'tab-separated', ',': 'comma-separated', ';': 'semicolon-separated', '|': 'bar-separated' }[delim];
  return { format: `${label} text`, encoding: decoded.encoding, delimiter: delim, sheets: [{ name: name || 'Pasted', rows: csvRows(text, delim), hidden: false }], notes: [] };
}

function readHtmlTable(text) {
  const doc = parseXml(text.replace(/<br\s*\/?>/gi, '\n'));
  const table = findAll(doc, 'table')[0] || findAll(doc, 'TABLE')[0];
  const rows = [];
  for (const tr of findAll(table, 'tr')) {
    rows.push(tr.c.filter((c) => isEl(c, 'td') || isEl(c, 'th')).map((c) => textOf(c).replace(/\s+/g, ' ').trim()));
  }
  return { sheets: [{ name: 'Table', rows, hidden: false }], notes: [] };
}

function userError(message) { const e = new Error(message); e.user = true; return e; }

// ---------------------------------------------------------------- header row and columns

const TOTAL_ROW = /^(totals?|grand total|sum|count|total entries|number of)\b/i;
function looksNumeric(s) { return /^[\s£$€¥]*[-+]?[\d,.\s]+%?\s*$/.test(s) && /\d/.test(s); }

function pickSheet(read) {
  const visible = read.sheets.filter((s) => !s.hidden && s.rows.some((r) => r.some((c) => String(c).trim())));
  return visible[0] || read.sheets[0] || { name: 'Sheet', rows: [] };
}

// Turn raw rows into named columns and records, finding the real header row
// under any title rows and leaving out blank, repeated-header and total rows.
function buildList(rows, opts) {
  opts = opts || {};
  const notes = [];
  const indexed = rows.map((r, i) => ({ n: i + 1, cells: r.map((c) => (c == null ? '' : String(c))) }))
    .filter((r) => r.cells.some((c) => c.trim() !== ''));
  if (!indexed.length) throw userError('There are no rows in this list.');
  const width = Math.max(...indexed.slice(0, 50).map((r) => r.cells.filter((c) => c.trim()).length));
  let h = 0, bare = opts.headerRow === 0;
  if (opts.headerRow) h = Math.max(0, indexed.findIndex((r) => r.n === opts.headerRow));
  else {
    for (let k = 0; k < Math.min(indexed.length, 15); k++) {
      const filled = indexed[k].cells.filter((c) => c.trim());
      const texty = filled.filter((c) => !looksNumeric(c) && !parseDate(c, 'dmy'));
      if (filled.length >= Math.max(width === 1 ? 1 : 2, Math.ceil(width * 0.5)) && texty.length >= filled.length * 0.6) { h = k; break; }
    }
  }
  // a first row that is already somebody: name the columns from what they hold
  if (opts.headerRow === undefined || opts.headerRow === null) bare = indexed[h].cells.some((c) => validEmail(c.trim()));
  if (bare) {
    if (opts.headerRow === 0) h = 0;
    const cells = [];
    const body = indexed.slice(h);
    let named = false;
    for (let c = 0; c < Math.max(...body.map((r) => r.cells.length)); c++) {
      const values = body.map((r) => (r.cells[c] || '').trim());
      const filled = values.filter(Boolean);
      if (filled.length && filled.filter(validEmail).length > filled.length / 2) cells[c] = 'Email';
      else if (!named && readsLikeNames(values)) { cells[c] = 'Name'; named = true; } else cells[c] = '';
    }
    indexed.splice(h, 0, { n: 0, cells });
    notes.push(`There is no row of headings, so the columns were named from what is in them: ${cells.map((c, i) => c || `Column ${colLetter(i)}`).join(', ')}.`);
  } else if (h > 0) notes.push(`Started at row ${indexed[h].n}: the ${h === 1 ? 'row' : h + ' rows'} above ${h === 1 ? 'is a title' : 'are titles'}, not people.`);
  const head = indexed[h].cells;
  let lastCol = 0;
  for (const r of indexed.slice(h)) for (let c = 0; c < r.cells.length; c++) if (r.cells[c].trim()) lastCol = Math.max(lastCol, c);
  const columns = [];
  const seen = new Set();
  for (let c = 0; c <= lastCol; c++) {
    let name = (head[c] || '').replace(/\s+/g, ' ').trim();
    if (!name) {
      if (!indexed.slice(h + 1).some((r) => (r.cells[c] || '').trim())) continue;
      name = `Column ${colLetter(c)}`;
    }
    if (name === '__proto__') name = '_proto_'; // a name JavaScript keeps for itself
    const plain = name;
    for (let k = 2; seen.has(name.toLowerCase()); k++) name = `${plain} (${k})`;
    seen.add(name.toLowerCase());
    columns.push({ name, index: c });
  }
  const records = [];
  let totals = 0, repeats = 0;
  for (const r of indexed.slice(h + 1)) {
    const filled = r.cells.filter((c) => c.trim());
    if (filled.length <= 2 && filled.some((c) => TOTAL_ROW.test(c.trim()))) { totals++; notes.push(`Left out row ${r.n} ("${filled.join(' ').trim()}"): it is a totals row.`); continue; }
    if (columns.length > 1 && columns.every((col) => (r.cells[col.index] || '').trim().toLowerCase() === col.name.toLowerCase().replace(/ \(\d+\)$/, ''))) { repeats++; continue; }
    const values = {};
    for (const col of columns) values[col.name] = r.cells[col.index] || '';
    records.push({ n: r.n, values });
  }
  if (repeats) notes.push(`Left out ${repeats} repeated header ${repeats === 1 ? 'row' : 'rows'}.`);
  const blank = rows.length - indexed.length;
  if (blank > 0 && indexed.length) {
    const lastN = indexed[indexed.length - 1].n;
    const inside = rows.slice(0, lastN).filter((r) => !r.some((c) => String(c == null ? '' : c).trim())).length;
    if (inside) notes.push(`Skipped ${inside} blank ${inside === 1 ? 'row' : 'rows'}.`);
  }
  const cols = columns.map((c) => ({ name: c.name, kind: columnKind(c.name, records.map((r) => r.values[c.name])) }));
  for (const c of cols) {
    // 12/25/2026 can only be month first, so the rest of its column is too
    let dayFirst = 0, monthFirst = 0;
    for (const r of records) {
      const m = /^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})\b/.exec(r.values[c.name]);
      if (m && +m[1] > 12 && +m[2] <= 12) dayFirst++;
      if (m && +m[2] > 12 && +m[1] <= 12) monthFirst++;
    }
    if (monthFirst && !dayFirst) { c.dateOrder = 'mdy'; notes.push(`The dates in ${c.name} are written month first, so 12/05/2026 is read as 5 December.`); }
    else if (monthFirst) notes.push(`${c.name} mixes dates written day first and month first. Dates that could be either are read as day first; check them.`);
  }
  return { headerRow: indexed[h].n, columns: cols, records, notes };
}

const NAME_HEADERS = /^(full name|name|your name|first name|firstname|forename|given name|last name|lastname|surname|family name|participant|attendee|attendee name|contact name|display name|preferred name|name for .*certificate.*|certificate name|name on certificate|contact|.* (surname|forename))$/i;
function normHeader(s) { return foldAccents(String(s)).toLowerCase().replace(/[_\-.:'’()]+/g, ' ').replace(/[^\p{L}\p{M}\p{N} ]/gu, '').replace(/\s+/g, ' ').trim(); }

function columnKind(name, values) {
  const h = normHeader(name);
  const filled = values.map((v) => String(v || '').trim()).filter(Boolean);
  const share = (fn) => (filled.length ? filled.filter(fn).length / filled.length : 0);
  const emails = share((v) => /@[^\s@]+\.[^\s@]/.test(v));
  if (/e ?mail/.test(h) ? !filled.length || emails > 0.5 : emails > 0.6) return 'email'; // not "OK to email you?"
  if (NAME_HEADERS.test(h) || /\bname\b/.test(h) && !/team|company|organi[sz]ation|business|file|user ?name|event|school|college|university|course|module|society|club|department|venue|city|town|product|item|project|ticket name|pet|dog|cat|house|street|bank|brand|room|table/.test(h)) return 'name';
  if (/\b(date|time|timestamp|submitted|created|dob|birthday|born|pledged on|joined)\b/.test(h) && share((v) => !!parseDate(v, 'dmy')) > 0.6) return 'date';
  if (/\b(amount|price|fee|cost|total|paid|owed|balance|donation|gift|subs)\b/.test(h) || share((v) => /^[-\s]*[£$€]/.test(v)) > 0.6) return 'money';
  if (filled.length && share(looksNumeric) > 0.8) return 'number';
  if (/post ?code|zip/.test(h)) return 'postcode';
  return 'text';
}

// ---------------------------------------------------------------- tidying people

function foldAccents(s) {
  return String(s).replace(/[Łł]/g, (c) => (c === 'Ł' ? 'L' : 'l')).replace(/ø/g, 'o').replace(/Ø/g, 'O').replace(/æ/g, 'ae').replace(/Æ/g, 'Ae').replace(/ß/g, 'ss')
    .normalize('NFKD').replace(/[\u0300-\u036f]/g, '');
}
function tidySpaces(s) {
  return String(s).replace(/\u000B/g, '\n').split(/\r\n|\r|\n/).map((line) => line.replace(/[\t \u00A0]+/g, ' ').trim()).filter((l, i, a) => l || (i > 0 && i < a.length - 1)).join('\n').trim();
}

const PARTICLES = ['van', 'von', 'der', 'den', 'de', 'du', 'da', 'di', 'dos', 'das', 'la', 'le', 'ap', 'ter', 'ten', 'bin', 'binti', 'y'];
function titleCaseName(s) {
  const words = s.toLowerCase().split(' ');
  return words.map((w, wi) => {
    if (wi > 0 && PARTICLES.includes(w)) return w;
    if (/^(ii|iii|iv|vi|vii|viii)$/.test(w)) return w.toUpperCase();
    return w.split(/([-'’./&])/).map((part, pi, arr) => {
      if (!part || /^[-'’./&]$/.test(part)) return part;
      if (pi > 0 && /['’]/.test(arr[pi - 1]) && part.length === 1 && arr[pi - 2] && arr[pi - 2].length > 1) return part; // the s in Ada's
      let p = part[0].toUpperCase() + part.slice(1);
      if (/^Mc[a-z]{2,}/.test(p)) p = 'Mc' + p[2].toUpperCase() + p.slice(3);
      return p;
    }).join('');
  }).join(' ');
}
function needsCaseFix(s) {
  const letters = s.replace(/[^\p{L}]/gu, '');
  if (letters.length < 3) return false;
  return letters === letters.toUpperCase() || letters === letters.toLowerCase();
}

const TEST_WORDS = ['test', 'testing', 'tester', 'asdf', 'qwerty', 'dummy', 'xxx', 'abc', 'foo', 'bar', 'sample', 'example', 'aaa', 'ignore'];
function isTestName(s) {
  const words = foldAccents(s).toLowerCase().replace(/[^a-z ]/g, ' ').split(/\s+/).filter(Boolean);
  return words.length > 0 && words.every((w) => TEST_WORDS.includes(w));
}

function cleanEmail(s) {
  let v = String(s).trim();
  const m = /<([^<>]+@[^<>]+)>/.exec(v);
  if (m) v = m[1];
  v = v.replace(/^mailto:/i, '').replace(/\s+/g, '').replace(/[.,;]+$/, '');
  return v.toLowerCase();
}
function validEmail(s) { return /^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[a-z]{2,}$/i.test(s) && !/\.\./.test(s); }

const PERSON_HEADERS = /^(player|member|student|pupil|child|guest|customer|client|volunteer|speaker|judge|delegate|employee|staff|staff member|candidate|applicant|winner|teacher|parent|tenant|patient|passenger|recipient|person|people|who|names|players|members|students|guests)$/;
function readsLikeNames(values) {
  const v = values.map((x) => tidySpaces(x || '')).filter(Boolean);
  if (v.length < 2) return false;
  const ok = v.filter((x) => /^\p{Lu}[\p{L}'’.-]*(?: [\p{L}][\p{L}'’.-]*){1,4}$/u.test(x) && x.split(' ').filter((w) => /^\p{Lu}/u.test(w)).length >= 2 && x.length < 45);
  return ok.length >= v.length * 0.8 && new Set(v).size >= v.length * 0.6;
}

const BUYER = /\b(buyer|purchaser|payer|billing|booker|booked by|emergency|next of kin|referrer)\b/;
// A heading without the words that only say whose it is.
function personHeader(name) {
  const h = normHeader(name);
  return h.replace(/^(attendees?|ticket ?holders?|participants?|guests?|delegates?|contact|customers?|players?|students?|members?|child|childs|recipients?|applicants?|buyers?|purchasers?|billing) (?=(e ?mail|(first|last|full|given|family|sur|fore) ?name|surname|forename)\b)/, '');
}

// Find the columns that hold people's names and emails, by header and contents.
function roleColumns(list) {
  // "Attendee surname" is a surname; the buyer's only counts when there is no other
  const own = list.columns.filter((c) => !BUYER.test(normHeader(c.name)));
  const byName = (re) => { const hit = (c) => re.test(personHeader(c.name)); return own.find(hit) || list.columns.find(hit); };
  const first = byName(/^(first name|firstname|forename|given name|first)$/);
  const last = byName(/^(last name|lastname|surname|family name|last)$/);
  const full = byName(/^(full name|name|your name|participant|attendee|attendee name|contact name|display name|contact)$/) ||
    (first && last ? null : own.concat(list.columns).find((c) => c.kind === 'name' && c !== first && c !== last && !/certificate|preferred|nick/.test(normHeader(c.name))));
  let who = full;
  if (!who && !first) {
    // "Player", "Member", "Guest": a heading for a person, or a column that
    // simply reads like people's names
    who = byName(PERSON_HEADERS) || list.columns.find((c) => c.kind === 'text' && readsLikeNames(list.records.map((r) => r.values[c.name])));
    if (who) who.kind = 'name';
  }
  const valid = (c) => list.records.filter((r) => validEmail(cleanEmail(r.values[c.name] || ''))).length;
  const email = list.columns.filter((c) => c.kind === 'email').map((c) => ({ c, n: valid(c), mine: own.includes(c) && valid(c) > 0 })).sort((a, b) => b.mine - a.mine || b.n - a.n).map((x) => x.c)[0];
  const stamp = byName(/^(timestamp|submitted|submitted at|submission date|created|created at|completion time|start time|date submitted|order date)$/);
  return { first: first && first.name, last: last && last.name, full: who && who.name, email: email && email.name, stamp: stamp && stamp.name };
}

function personLabel(p, roles) {
  const v = {};
  for (const k of Object.keys(p.values)) v[k] = p.values[k].replace(/\s*\n\s*/g, ' ');
  if (roles.full && v[roles.full]) return v[roles.full];
  const fl = [roles.first && v[roles.first], roles.last && v[roles.last]].filter(Boolean).join(' ');
  if (fl) return fl;
  if (roles.email && v[roles.email]) return v[roles.email];
  for (const k of Object.keys(v)) if (v[k]) return v[k];
  return `Row ${p.n}`;
}

// Columns where the same person, order or team turns up on several rows,
// most likely first: the choices for "one letter for each".
function groupChoices(list) {
  const roles = roleColumns(list);
  const out = [];
  for (const c of list.columns) {
    if (c.kind === 'date' || c.kind === 'money') continue;
    const counts = Object.create(null);
    let filled = 0;
    for (const r of list.records) { const v = tidySpaces(r.values[c.name]).toLowerCase(); if (v) { filled++; counts[v] = (counts[v] || 0) + 1; } }
    const groups = Object.keys(counts).length;
    if (filled < list.records.length * 0.8 || groups < 2 || groups === filled) continue;
    const rank = c.name === roles.email ? 0 : c.name === roles.full ? 1 : /\b(id|no|number|ref|invoice|order|team)\b/.test(normHeader(c.name)) ? 2 : 3;
    out.push({ column: c.name, groups, repeats: Object.values(counts).filter((n) => n > 1).length, rank });
  }
  return out.sort((a, b) => a.rank - b.rank);
}

function stampValue(s, order) {
  const d = parseDate(s, order || 'dmy');
  return d ? Date.UTC(d.y, d.m - 1, d.d, d.H || 0, d.M || 0, d.S || 0) : null;
}

// Tidy a list for merging: spaces, name capitals, email addresses; then hold
// back test entries and double sign-ups (keeping the latest answer).
// Values typed over by the user, kept apart from the file: { row: { column: value } }.
function applyEdits(list, edits) {
  if (!edits || !Object.keys(edits).length) return list;
  return Object.assign({}, list, { records: list.records.map((r) => (edits[r.n] ? { n: r.n, values: Object.assign({}, r.values, edits[r.n]), edited: Object.keys(edits[r.n]) } : r)) });
}

function tidyPeople(list, settings) {
  settings = Object.assign({ tidyNames: true, tidyEmails: true, dropTests: true, dropDuplicates: true }, settings || {});
  const roles = roleColumns(list);
  const changes = [];
  const people = list.records.map((r, i) => {
    const values = {};
    const original = {};
    for (const col of list.columns) {
      const raw = r.values[col.name] || '';
      original[col.name] = raw;
      let v = tidySpaces(raw);
      if (v !== raw && raw.trim() !== v) changes.push({ row: r.n, column: col.name, from: raw, to: v, why: 'spaces' });
      const typed = r.edited && r.edited.includes(col.name); // the user's own wording is final
      if (!typed && settings.tidyNames && col.kind === 'name' && needsCaseFix(v)) {
        const t = titleCaseName(v);
        if (t !== v) { changes.push({ row: r.n, column: col.name, from: v, to: t, why: v === v.toUpperCase() ? 'capitals' : 'lower case' }); v = t; }
      }
      if (settings.tidyEmails && col.kind === 'email' && v) {
        const e = cleanEmail(v);
        if (e !== v) { changes.push({ row: r.n, column: col.name, from: v, to: e, why: 'email' }); v = e; }
      }
      values[col.name] = v;
    }
    return { id: i, n: r.n, values, original, held: null, heldNote: '' };
  });
  for (const p of people) p.label = personLabel(p, roles);
  if (settings.dropTests) {
    for (const p of people) {
      const name = p.label;
      const local = roles.email && p.values[roles.email] ? p.values[roles.email].split('@')[0] : '';
      if (isTestName(name) || (local && /^(test|testing|asdf|qwerty|dummy)\d*$/.test(local) && (isTestName(name) || !name || name === p.values[roles.email]))) {
        p.held = 'test';
        p.heldNote = 'looks like someone testing the form';
      }
    }
  }
  if (settings.filter && settings.filter.column && settings.filter.values) {
    // before rows are put together, so "unpaid only" means unpaid rows
    for (const p of people) {
      const v = (p.values[settings.filter.column] || '').trim();
      if (!p.held && !settings.filter.values.includes(v)) { p.held = 'filtered'; p.heldNote = `not in the chosen group (${settings.filter.column} is ${v || 'blank'})`; }
    }
  }
  if (settings.groupBy && list.columns.some((c) => c.name === settings.groupBy)) {
    // one letter per person (or invoice, or team): later rows join the first
    const heads = Object.create(null);
    for (const p of people) {
      if (p.held) continue;
      const key = (p.values[settings.groupBy] || '').toLowerCase();
      if (!key) { p.rows = [p.values]; continue; }
      const head = heads[key];
      if (!head) { heads[key] = p; p.rows = [Object.assign({}, p.values)]; continue; }
      head.rows.push(Object.assign({}, p.values));
      for (const col of list.columns) if (!head.values[col.name]) head.values[col.name] = p.values[col.name];
      p.held = 'grouped';
      p.heldNote = `goes in the same letter as row ${head.n}`;
    }
  } else if (settings.dropDuplicates) {
    const order = (list.columns.find((c) => c.name === roles.stamp) || {}).dateOrder;
    const groups = Object.create(null);
    const addresses = Object.create(null); // the addresses each name was given with
    for (const p of people) {
      if (p.held) continue;
      const email = roles.email ? p.values[roles.email] : '';
      // the same name, and the same address where there is one: two children
      // with one parent's email are two people
      const label = /^Row \d+$/.test(p.label) ? '' : foldAccents(p.label).toLowerCase().replace(/[^\p{L}\p{M}\p{N}]/gu, '');
      if (!label) continue;
      const address = validEmail(email) ? email : '';
      const known = addresses[label] = addresses[label] || [];
      if (address && !known.includes(address)) known.push(address);
      (groups[label + ' ' + address] = groups[label + ' ' + address] || []).push(p);
    }
    for (const label of Object.keys(addresses)) {
      // once with an address and once without is still one person
      const blank = groups[label + ' '], only = groups[label + ' ' + addresses[label][0]];
      if (addresses[label].length !== 1 || !blank) continue;
      only.push(...blank);
      only.sort((a, b) => a.id - b.id);
      delete groups[label + ' '];
    }
    for (const key of Object.keys(groups)) {
      const g = groups[key];
      if (g.length < 2) continue;
      let keep = g[g.length - 1];
      if (roles.stamp) {
        for (const p of g) {
          const a = stampValue(p.values[roles.stamp], order), b = stampValue(keep.values[roles.stamp], order);
          if (a !== null && (b === null || a > b)) keep = p;
        }
      }
      for (const p of g) {
        if (p === keep) continue;
        const diffs = list.columns.filter((c) => c.name !== roles.stamp && p.values[c.name] !== keep.values[c.name])
          .map((c) => `${c.name}: ${p.values[c.name] || '(blank)'} then ${keep.values[c.name] || '(blank)'}`);
        p.held = 'duplicate';
        p.heldNote = `signed up twice; row ${keep.n} is the ${roles.stamp ? 'later' : 'last'} answer` + (diffs.length ? ` (${diffs.slice(0, 2).join('; ')})` : '');
      }
    }
  }
  // people who share an address are kept, and said so
  const shared = Object.create(null);
  if (roles.email) for (const p of people) if (!p.held && validEmail(p.values[roles.email])) (shared[p.values[roles.email]] = shared[p.values[roles.email]] || []).push(p);
  const notes = Object.keys(shared).filter((k) => shared[k].length > 1).map((k) => `${shared[k].map((p) => `${p.label} (row ${p.n})`).join(' and ')} share the address ${k}. Their names differ, so each gets their own; untick one if it is the same person.`);
  return { people, roles, changes, notes };
}
