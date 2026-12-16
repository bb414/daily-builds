/* ------------------------------------------------------------------
   Reading lists: CSV and TSV however they were exported, Excel files,
   and tables pasted from a web page or a spreadsheet. Also zip files,
   which is what an .xlsx is underneath.
   ------------------------------------------------------------------ */

const CRC_TABLE = (function () {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[i] = c >>> 0;
  }
  return t;
})();
function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
/* files: [{ name, bytes }]. Stored without squeezing: the pictures inside
   are already compressed. */
function makeZip(files, when) {
  const d = when || new Date();
  const time = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  const date = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  const parts = [];
  const central = [];
  let at = 0;
  const num = (v, n) => { const b = new Uint8Array(n); for (let i = 0; i < n; i++) b[i] = (v >>> (8 * i)) & 255; return b; };
  for (const f of files) {
    const name = utf8(f.name);
    const crc = crc32(f.bytes);
    const head = [num(20, 2), num(0x800, 2), num(0, 2), num(time, 2), num(date, 2), num(crc, 4), num(f.bytes.length, 4), num(f.bytes.length, 4), num(name.length, 2), num(0, 2)];
    const local = joinBytes([num(0x04034b50, 4), ...head, name]);
    parts.push(local, f.bytes);
    central.push(joinBytes([num(0x02014b50, 4), num(20, 2), ...head, num(0, 2), num(0, 2), num(0, 2), num(0, 4), num(at, 4), name]));
    at += local.length + f.bytes.length;
  }
  const size = central.reduce((n, c) => n + c.length, 0);
  return joinBytes([...parts, ...central, num(0x06054b50, 4), num(0, 4), num(files.length, 2), num(files.length, 2), num(size, 4), num(at, 4), num(0, 2)]);
}
async function openZip(bytes) {
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && d.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error('This file is cut short or is not really a zip.');
  const out = {};
  let at = d.getUint32(end + 16, true);
  for (let i = 0; i < d.getUint16(end + 10, true); i++) {
    if (at + 46 > bytes.length || d.getUint32(at, true) !== 0x02014b50) throw new Error('This file is damaged.');
    const method = d.getUint16(at + 10, true);
    const size = d.getUint32(at + 20, true);
    const nameLen = d.getUint16(at + 28, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLen));
    const local = d.getUint32(at + 42, true);
    const from = local + 30 + d.getUint16(local + 26, true) + d.getUint16(local + 28, true);
    out[name] = { method, locked: !!(d.getUint16(at + 8, true) & 1), raw: bytes.subarray(from, from + size) };
    at += 46 + nameLen + d.getUint16(at + 30, true) + d.getUint16(at + 32, true);
  }
  return {
    names: Object.keys(out),
    read: async name => {
      const f = out[name];
      if (!f) return null;
      if (f.locked) throw new Error('This file is protected with a password.');
      if (f.method === 0) return f.raw;
      return new Uint8Array(await new Response(new Blob([f.raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
    }
  };
}

function decodeText(bytes) {
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder('utf-16le').decode(bytes.subarray(2));
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder('utf-16be').decode(bytes.subarray(2));
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes).replace(/^﻿/, ''); } catch (e) { return new TextDecoder('windows-1252').decode(bytes); }
}
function guessSeparator(text) {
  const lines = text.split(/\r?\n/).filter(l => l.trim()).slice(0, 12);
  let best = [',', 0];
  for (const sep of ['\t', ',', ';', '|']) {
    const counts = lines.map(l => splitRow(l, sep).length);
    const most = counts.slice().sort((a, b) => a - b)[counts.length >> 1] || 1;
    const same = counts.filter(c => c === most).length / (counts.length || 1);
    const score = most > 1 ? same * 10 + Math.min(most, 8) + (sep === '\t' ? 1 : 0) : 0;
    if (score > best[1]) best = [sep, score];
  }
  return best[1] ? best[0] : null;
}
function splitRow(line, sep) { return parseDelimited(line, sep)[0] || []; }
function parseDelimited(text, sep) {
  const rows = [];
  let row = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') quoted = false; else cell += c;
    } else if (c === '"' && !cell.trim()) { quoted = true; cell = ''; }
    else if (c === sep) { row.push(cell); cell = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); rows.push(row); row = []; cell = '';
    } else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}
async function readWorkbook(bytes) {
  const zip = await openZip(bytes);
  const text = async n => { const b = await zip.read(n); return b ? new TextDecoder().decode(b) : ''; };
  const unescape = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&#(\d+);/g, (m, d) => String.fromCodePoint(+d)).replace(/&#x([0-9a-f]+);/gi, (m, h) => String.fromCodePoint(parseInt(h, 16))).replace(/&amp;/g, '&');
  const runs = x => Array.from(x.replace(/<rPh[\s\S]*?<\/rPh>/g, '').matchAll(/<t(?:\s[^>]*)?>([\s\S]*?)<\/t>/g), m => unescape(m[1])).join('');
  const shared = Array.from((await text('xl/sharedStrings.xml')).matchAll(/<si(?:\s[^>]*)?>([\s\S]*?)<\/si>/g), m => runs(m[1]));
  const book = await text('xl/workbook.xml');
  if (!book) throw new Error('This is a zip file, but not an Excel workbook.');
  const rels = {};
  for (const m of (await text('xl/_rels/workbook.xml.rels')).matchAll(/<Relationship\s([^>]*)\/?>/g)) {
    const id = /\bId="([^"]*)"/.exec(m[1]);
    const to = /\bTarget="([^"]*)"/.exec(m[1]);
    if (id && to) rels[id[1]] = to[1].startsWith('/') ? to[1].slice(1) : 'xl/' + to[1];
  }
  const formats = cellFormats(await text('xl/styles.xml'));
  const since1904 = /date1904="(1|true)"/i.test(book);
  const sheets = [];
  for (const m of book.matchAll(/<sheet\s([^>]*)\/?>/g)) {
    const name = unescape((/\bname="([^"]*)"/.exec(m[1]) || [])[1] || 'Sheet');
    if (/state="(very)?hidden"/i.test(m[1])) continue;
    const path = rels[(/r:id="([^"]*)"/.exec(m[1]) || [])[1]];
    const xml = path ? await text(path) : '';
    // A cell can show one thing and link to another; keep the links.
    const links = {};
    const relPath = path && path.replace(/([^/]+)$/, '_rels/$1.rels');
    const targets = {};
    if (relPath && /<hyperlink\s/.test(xml)) for (const r of (await text(relPath)).matchAll(/<Relationship\s([^>]*)\/?>/g)) targets[(/\bId="([^"]*)"/.exec(r[1]) || [])[1]] = unescape((/\bTarget="([^"]*)"/.exec(r[1]) || [])[1] || '');
    for (const h of xml.matchAll(/<hyperlink\s([^>]*)\/?>/g)) { const ref = /\bref="([A-Z]+\d+)/.exec(h[1]); const id = /r:id="([^"]*)"/.exec(h[1]); if (ref && id && targets[id[1]]) links[ref[1]] = targets[id[1]]; }
    const rows = [];
    let unworked = 0;
    for (const r of xml.matchAll(/<row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/row>)/g)) {
      const row = [];
      for (const c of (r[2] || '').matchAll(/<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
        const ref = (/\br="([A-Z]+)(\d+)"/.exec(c[1]) || []);
        const col = ref[1] ? Array.from(ref[1]).reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1 : row.length;
        const type = (/\bt="([^"]*)"/.exec(c[1]) || [])[1];
        const v = (/<v>([\s\S]*?)<\/v>/.exec(c[2] || '') || [])[1];
        let value = type === 's' ? shared[+v] || '' : type === 'inlineStr' ? runs(c[2] || '') : v == null ? '' : unescape(v);
        if (v == null && /<f\b/.test(c[2] || '')) unworked++;
        if ((!type || type === 'n') && value !== '') value = shownNumber(value, formats[+(/\bs="(\d+)"/.exec(c[1]) || [])[1] || 0], since1904);
        const link = links[ref[1] + ref[2]];
        row[col] = link && !looksLikeLink(value.trim()) ? { text: value, link } : value;
      }
      const cells = Array.from(row, x => x || '');
      cells.line = +(/\br="(\d+)"/.exec(r[1]) || [])[1] || rows.length + 1;
      rows.push(cells);
    }
    if (rows.some(r => r.length)) sheets.push({ name, rows, unworked });
  }
  if (!sheets.length) throw new Error('The workbook has no rows in it.');
  return sheets;
}

const LINK_HEADING = /^(links?|urls?|href|web ?(site|page|address|link)|website|sign ?up|odkaz)\b/i;
function isLinked(c) { return !!c && typeof c === 'object'; }

// Excel keeps dates, prices and percentages as bare numbers and says in the
// cell's format how to show them. Returns how, for each style in the book.
function cellFormats(xml) {
  const custom = {};
  for (const m of xml.matchAll(/<numFmt\s([^>]*)\/?>/g)) custom[(/numFmtId="(\d+)"/.exec(m[1]) || [])[1]] = ((/formatCode="([^"]*)"/.exec(m[1]) || [])[1] || '').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
  const block = (/<cellXfs[^>]*>([\s\S]*?)<\/cellXfs>/.exec(xml) || [])[1] || '';
  return Array.from(block.matchAll(/<xf\b([^>]*)>/g), m => {
    const id = +(/numFmtId="(\d+)"/.exec(m[1]) || [])[1];
    if ((id >= 14 && id <= 17)) return { date: true };
    if ((id >= 18 && id <= 21) || (id >= 45 && id <= 47)) return { time: true };
    if (id === 22) return { date: true, time: true };
    if (id === 9 || id === 10) return { percent: true, places: id === 10 ? 2 : 0 };
    const code = (custom[id] || '').split(';')[0];
    if (!code || /^(general|standard)$/i.test(code)) return null;
    const bare = code.replace(/"[^"]*"|\\.|\[[^\]]*\]/g, '').toLowerCase();
    const places = (/\.(0+)/.exec(bare) || ['', ''])[1].length;
    if (/[#0]/.test(bare)) {
      if (bare.includes('%')) return { percent: true, places };
      const money = /[£€$¥]|K\u010d|z\u0142/.exec(code.replace(/\[\$([^\]-]*)[^\]]*\]/g, '$1'));
      return money ? { money: money[0], places, after: code.search(/[£€$¥]|K\u010d|z\u0142/) > code.search(/[#0]/) } : null;
    }
    const time = /[hs]/.test(bare);
    const date = /[dy]/.test(bare) || (/m/.test(bare) && !time);
    return time || date ? { date, time } : null;
  });
}
function shownNumber(value, how, since1904) {
  const n = Number(value);
  if (!isFinite(n)) return value;
  if (how && (how.date || how.time) && n >= 0 && n < 2958466) {
    const minutes = Math.round(n * 1440);
    const d = new Date(Date.UTC(1899, 11, 30) + (minutes + (since1904 ? 1462 * 1440 : 0)) * 60000);
    const pad = v => String(v).padStart(2, '0');
    const day = d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
    const clock = pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes());
    return how.date && how.time ? day + ', ' + clock : how.date ? day : clock;
  }
  const neat = (v, places) => { const [whole, part] = v.toFixed(places).split('.'); return whole.replace(/\B(?=(\d{3})+$)/g, ',') + (part ? '.' + part : ''); };
  if (how && how.percent) return neat(n * 100, how.places) + '%';
  if (how && how.money) return how.after ? neat(n, how.places) + ' ' + how.money : (n < 0 ? '-' : '') + how.money + neat(Math.abs(n), how.places);
  return /^-?\d+\.\d{9,}$/.test(value) ? String(+n.toPrecision(12)) : value;
}

/* Any list in, one table out: { headers, rows, notes, sheet }. */
async function readTable(source, name) {
  const notes = [];
  let rows;
  let sheet = null;
  if (typeof source !== 'string') {
    const b = source;
    if (b[0] === 0x50 && b[1] === 0x4b) {
      const sheets = await readWorkbook(b);
      sheets.sort((a, c) => c.rows.length - a.rows.length);
      rows = sheets[0].rows;
      sheet = sheets[0].name;
      if (sheets[0].unworked) notes.push(sheets[0].unworked === 1 ? 'One cell holds a formula that was never worked out, so it is blank here. Open the file in Excel, save it and try again.' : sheets[0].unworked + ' cells hold formulas that were never worked out, so they are blank here. Open the file in Excel, save it and try again.');
      if (sheets.length > 1) notes.push('Read the sheet “' + sheet + '”, the longest of ' + sheets.length + '.');
    } else if (b[0] === 0xd0 && b[1] === 0xcf) throw new Error('This is an old .xls file or one with a password. Save it as .xlsx or .csv and try again.');
    else if (b[0] === 0x25 && b[1] === 0x50) throw new Error('This is a PDF, not a list. To check the codes on it, drop it under Read one.');
    else source = decodeText(b);
  }
  if (!rows) {
    const text = source.replace(/^﻿/, '');
    const first = /^sep=(.)\r?\n/i.exec(text);
    const sep = first ? first[1] : guessSeparator(text);
    rows = parseDelimited(first ? text.slice(first[0].length) : text, sep);
  }
  const flat = c => (isLinked(c) ? c.text : String(c == null ? '' : c)).trim();
  const numbered = rows.map((r, i) => ({ r, line: r.line || i + 1 })).filter(x => x.r.some(c => flat(c)));
  // Excel leaves blank rows out of the file, so count the gaps instead.
  const blank = sheet == null ? rows.length - numbered.length : numbered.length && numbered[numbered.length - 1].line - numbered[0].line + 1 - numbered.length;
  if (!numbered.length) throw new Error('There is nothing in ' + (name ? '“' + name + '”' : 'that list') + ' to read.');
  // A total at the bottom is not something to make a code for.
  const sums = [];
  while (numbered.length > 2 && numbered[numbered.length - 1].r.some(c => /^((grand|sub)[ -]?)?totals?:?$/i.test(flat(c)))) sums.push(numbered.pop());
  if (sums.length) notes.push('Passed over the total at the bottom.');
  // Titles above the real headings have fewer cells than the rows below.
  const width = r => r.filter(c => flat(c)).length;
  const typical = numbered.map(x => width(x.r)).sort((a, b) => a - b)[numbered.length >> 1];
  let top = 0;
  while (top < numbered.length - 1 && top < 8 && width(numbered[top].r) < Math.min(typical, 2)) top++;
  if (top) notes.push('Skipped ' + top + (top === 1 ? ' line' : ' lines') + ' above the headings.');
  const body = numbered.slice(top);
  const cells = body[0].r.map(flat);
  const isHead = body.length > 1 && cells.every(c => !looksLikeLink(c) || /^(link|url|web|website)$/i.test(c)) && cells.some(c => /\p{L}/u.test(c)) && !cells.some(c => /^\+?[\d\s().-]{9,}$/.test(c));
  const cols = Math.max(...body.map(x => x.r.length));
  const headers = [];
  for (let i = 0; i < cols; i++) {
    let h = isHead ? cells[i] || '' : '';
    if (!h) h = 'Column ' + (i + 1);
    let k = 2;
    const base = h;
    while (headers.includes(h)) h = base + ' ' + k++;
    headers.push(h);
  }
  const data = body.slice(isHead ? 1 : 0).map(x => ({ line: x.line, cells: headers.map((_, i) => flat(x.r[i])), links: x.r.map(c => (isLinked(c) ? c.link : null)) }));
  // Columns nobody filled in are noise.
  const keep = headers.map((h, i) => data.some(r => r.cells[i] || r.links[i]) || LINK_HEADING.test(h));
  if (blank) notes.push('Passed over ' + blank + ' blank ' + (blank === 1 ? 'row' : 'rows') + '.');
  return {
    headers: headers.filter((_, i) => keep[i]),
    rows: data.map(r => ({ line: r.line, cells: r.cells.filter((_, i) => keep[i]), links: headers.map((_, i) => r.links[i] || null).filter((_, i) => keep[i]) })),
    notes, sheet, headed: isHead
  };
}
function writeCsv(rows) {
  return '﻿' + rows.map(r => r.map(c => { const s = String(c == null ? '' : c); return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }).join(',')).join('\r\n') + '\r\n';
}
