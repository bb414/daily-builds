/* MODEL START */
/*
 * What moved: the model. Pure functions with no page or network access, so the
 * same code runs in the browser and in Node.js (tests, and the agreement check
 * against the Python companion). Money is held in whole pence (minor units) so
 * sums are exact; dates are ISO strings (YYYY-MM-DD) so they compare as text.
 */
const WM = (function () {
  'use strict';

  const VERSION = 1;
  const DAY = 86400000;

  /* ------------------------------------------------------------ text */

  function stripAccents(s) {
    return String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }
  function clean(s) {
    return s == null ? '' : String(s).replace(/[\u00a0\u2007\u202f]/g, ' ').replace(/\s+/g, ' ').trim();
  }
  function normHeader(h) {
    let s = stripAccents(clean(h)).toLowerCase().replace(/&/g, ' and ');
    s = s.replace(/^(deal|opportunity|opp)\s*[-:]\s*/, '');
    s = s.replace(/[^a-z0-9]+/g, ' ').trim();
    const m = /^(deal|opportunity|opp) (.+)$/.exec(s);
    if (m) s = m[2];
    return s;
  }
  const COMPANY_TAIL = /\b(ltd|limited|plc|llp|llc|inc|incorporated|co|company|group|gmbh|sa|bv|pte|pty)\b\.?/g;
  /* Names and companies compared loosely. Remembered, because large exports ask for the same names many times. */
  const normCache = new Map();
  function normKey(s) {
    const k = s == null ? '' : String(s);
    let v = normCache.get(k);
    if (v === undefined) {
      v = stripAccents(clean(k)).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, ' ')
        .replace(COMPANY_TAIL, ' ').replace(/\s+/g, ' ').trim();
      if (normCache.size > 200000) normCache.clear();
      normCache.set(k, v);
    }
    return v;
  }
  function bigrams(s) {
    const t = s.replace(/ /g, '');
    const out = [];
    for (let i = 0; i < t.length - 1; i++) out.push(t.slice(i, i + 2));
    return out;
  }
  /* Dice coefficient on character pairs: 1 for the same text, 0 for nothing shared. */
  function similarity(a, b) {
    a = normKey(a); b = normKey(b);
    if (!a && !b) return 1;
    if (a === b) return 1;
    const x = bigrams(a), y = bigrams(b);
    if (!x.length || !y.length) return 0;
    const counts = new Map();
    for (const g of x) counts.set(g, (counts.get(g) || 0) + 1);
    let both = 0;
    for (const g of y) {
      const c = counts.get(g) || 0;
      if (c > 0) { both++; counts.set(g, c - 1); }
    }
    return (2 * both) / (x.length + y.length);
  }
  function roundHalfUp(x) { return Math.floor(x + 0.5); }
  /* Plain character-code order (UTF-16 units, as JavaScript compares text), which the Python companion copies. */
  function cmpText(a, b) { return a < b ? -1 : a > b ? 1 : 0; }

  /* ------------------------------------------------------------ CSV */

  function stripBom(text) { return text.charCodeAt(0) === 0xfeff ? text.slice(1) : text; }

  function sniffDelimiter(text) {
    const lines = [];
    let cur = '', q = false;
    for (let i = 0; i < text.length && lines.length < 40; i++) {
      const c = text[i];
      if (c === '"') q = !q;
      if (!q && (c === '\n' || c === '\r')) { if (cur.trim()) lines.push(cur); cur = ''; } else cur += c;
    }
    if (cur.trim() && lines.length < 40) lines.push(cur);
    let best = ',', bestScore = -1;
    for (const d of [',', ';', '\t', '|']) {
      const counts = lines.map(l => {
        let n = 0, inq = false;
        for (const c of l) { if (c === '"') inq = !inq; else if (c === d && !inq) n++; }
        return n;
      });
      const withAny = counts.filter(n => n > 0);
      if (!withAny.length) continue;
      const max = Math.max.apply(null, withAny);
      const modeLike = withAny.filter(n => n === max).length;
      const score = modeLike * 10 + withAny.length + max / 100;
      if (score > bestScore) { bestScore = score; best = d; }
    }
    return best;
  }

  function parseCSV(text, delim) {
    text = stripBom(String(text || ''));
    const d = delim || sniffDelimiter(text);
    const rows = [];
    let row = [], field = '', i = 0, q = false;
    while (i < text.length) {
      const c = text[i];
      if (q) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
          q = false; i++; continue;
        }
        field += c; i++; continue;
      }
      if (c === '"' && field.trim() === '') { q = true; field = ''; i++; continue; }
      if (c === d) { row.push(field); field = ''; i++; continue; }
      if (c === '\r' || c === '\n') {
        row.push(field); rows.push(row); row = []; field = '';
        if (c === '\r' && text[i + 1] === '\n') i++;
        i++; continue;
      }
      field += c; i++;
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); }
    return { rows, delimiter: d };
  }

  function csvCell(v) {
    const s = v == null ? '' : String(v);
    return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(rows) { return rows.map(r => r.map(csvCell).join(',')).join('\r\n') + '\r\n'; }

  /* ------------------------------------------------------------ XLSX (read) */

  function u16(b, o) { return b[o] | (b[o + 1] << 8); }
  function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }

  /* Reads the entries of a zip file. inflateRaw(bytes) must return bytes (sync or a promise). */
  async function unzip(bytes, inflateRaw) {
    let eocd = -1;
    for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
      if (u32(bytes, i) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw new Error('This is not a readable .xlsx file (no zip directory found).');
    const count = u16(bytes, eocd + 10);
    let p = u32(bytes, eocd + 16);
    const files = {};
    const dec = new TextDecoder('utf-8');
    for (let n = 0; n < count; n++) {
      if (u32(bytes, p) !== 0x02014b50) break;
      const method = u16(bytes, p + 10), csize = u32(bytes, p + 20);
      const nlen = u16(bytes, p + 28), xlen = u16(bytes, p + 30), clen = u16(bytes, p + 32);
      const local = u32(bytes, p + 42);
      const name = dec.decode(bytes.subarray(p + 46, p + 46 + nlen));
      const lnlen = u16(bytes, local + 26), lxlen = u16(bytes, local + 28);
      const start = local + 30 + lnlen + lxlen;
      const data = bytes.subarray(start, start + csize);
      files[name] = { method, data };
      p += 46 + nlen + xlen + clen;
    }
    const out = {};
    for (const name of Object.keys(files)) {
      if (!/\.xml$|\.rels$/.test(name)) continue;
      const f = files[name];
      const raw = f.method === 0 ? f.data : await inflateRaw(f.data);
      out[name] = dec.decode(raw);
    }
    return out;
  }
  function safeCodePoint(n) { return n >= 0 && n <= 0x10ffff ? String.fromCodePoint(n) : '\ufffd'; }
  function xmlDecode(s) {
    return s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'")
      .replace(/&#(\d+);/g, (m, n) => safeCodePoint(+n)).replace(/&#x([0-9a-f]+);/gi, (m, n) => safeCodePoint(parseInt(n, 16)))
      .replace(/&amp;/g, '&');
  }
  function colIndex(ref) {
    const m = /^([A-Z]+)/.exec(ref);
    let n = 0;
    for (const c of m[1]) n = n * 26 + (c.charCodeAt(0) - 64);
    return n - 1;
  }
  /* Returns [{name, rows}] for each sheet with anything in it. Dates stay as Excel serial numbers. */
  async function readXlsx(bytes, inflateRaw) {
    const x = await unzip(bytes, inflateRaw);
    const shared = [];
    const sst = x['xl/sharedStrings.xml'] || '';
    const siRe = /<si>([\s\S]*?)<\/si>/g;
    let m;
    while ((m = siRe.exec(sst))) {
      let t = '';
      const body = m[1].replace(/<rPh\b[\s\S]*?<\/rPh>/g, '');
      const tRe = /<t[^>]*>([\s\S]*?)<\/t>/g;
      let tm;
      while ((tm = tRe.exec(body))) t += tm[1];
      shared.push(xmlDecode(t));
    }
    const wb = x['xl/workbook.xml'] || '';
    const rels = x['xl/_rels/workbook.xml.rels'] || '';
    const target = {};
    const relRe = /<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"/g;
    while ((m = relRe.exec(rels))) target[m[1]] = m[2].replace(/^\/?xl\//, '').replace(/^\//, '');
    const relRe2 = /<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"/g;
    while ((m = relRe2.exec(rels))) target[m[2]] = m[1].replace(/^\/?xl\//, '').replace(/^\//, '');
    const sheets = [];
    const shRe = /<sheet\b[^>]*?name="([^"]*)"[^>]*?r:id="([^"]+)"/g;
    while ((m = shRe.exec(wb))) sheets.push({ name: xmlDecode(m[1]), path: 'xl/' + (target[m[2]] || '') });
    if (!sheets.length) Object.keys(x).filter(k => /^xl\/worksheets\/sheet\d+\.xml$/.test(k)).sort()
      .forEach((k, i) => sheets.push({ name: 'Sheet' + (i + 1), path: k }));
    const out = [];
    for (const sh of sheets) {
      const xml = x[sh.path];
      if (!xml) continue;
      const rows = [];
      const rowRe = /<row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/row>)/g;
      let rm;
      while ((rm = rowRe.exec(xml))) {
        const rAttr = /\br="(\d+)"/.exec(rm[1]);
        const r = rAttr ? +rAttr[1] - 1 : rows.length;
        const cells = [];
        const cRe = /<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g;
        let cm, ci = 0;
        while ((cm = cRe.exec(rm[2] || ''))) {
          const attrs = cm[1];
          const refM = /r="([A-Z]+\d+)"/.exec(attrs);
          const idx = refM ? colIndex(refM[1]) : ci;
          ci = idx + 1;
          const tM = /t="([^"]+)"/.exec(attrs);
          const type = tM ? tM[1] : 'n';
          const body = cm[2] || '';
          let v = '';
          const vM = /<v>([\s\S]*?)<\/v>/.exec(body);
          if (type === 's') v = vM ? (shared[+vM[1]] || '') : '';
          else if (type === 'inlineStr') {
            const t = []; const tr = /<t[^>]*>([\s\S]*?)<\/t>/g; let q;
            while ((q = tr.exec(body))) t.push(q[1]);
            v = xmlDecode(t.join(''));
          } else if (type === 'b') v = vM && vM[1] === '1' ? 'TRUE' : 'FALSE';
          else v = vM ? xmlDecode(vM[1]) : '';
          cells[idx] = v;
        }
        for (let k = 0; k < cells.length; k++) if (cells[k] == null) cells[k] = '';
        while (rows.length < r) rows.push([]);
        rows[r] = cells;
      }
      if (rows.some(rw => rw.some(c => String(c).trim() !== ''))) out.push({ name: sh.name, rows });
    }
    return out;
  }

  /* ------------------------------------------------------------ dates */

  const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function isoOf(y, m, d) {
    if (!(y >= 1900 && y <= 2200 && m >= 1 && m <= 12 && d >= 1 && d <= 31)) return null;
    const t = new Date(Date.UTC(y, m - 1, d));
    if (t.getUTCMonth() !== m - 1) return null;
    return y + '-' + pad(m) + '-' + pad(d);
  }
  function monthNum(s) { return MONTHS[String(s).toLowerCase().slice(0, 4)] || MONTHS[String(s).toLowerCase().slice(0, 3)] || 0; }
  function year4(y) { y = +y; return y < 100 ? 2000 + y : y; }
  const NUMERIC_DATE = /^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{4}|\d{2})(?:[ ,T]+\d{1,2}[:.]\d{2}.*)?$/;

  function parseDate(raw, order) {
    let s = clean(raw);
    if (!s) return null;
    s = s.replace(/^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+/i, '');
    let m = /^(\d{4})[\/.\-](\d{1,2})[\/.\-](\d{1,2})(?:[ T].*)?$/.exec(s);
    if (m) return isoOf(+m[1], +m[2], +m[3]);
    m = /^(\d{4})(\d{2})(\d{2})$/.exec(s);
    if (m) return isoOf(+m[1], +m[2], +m[3]);
    m = NUMERIC_DATE.exec(s);
    if (m) {
      const a = +m[1], b = +m[2], y = year4(m[3]);
      if (order === 'mdy') return isoOf(y, a, b);
      return isoOf(y, b, a);
    }
    m = /^(\d{1,2})(?:st|nd|rd|th)?[\s\-]+([A-Za-z]{3,9})\.?,?[\s\-]+(\d{4}|\d{2})\b/.exec(s);
    if (m && monthNum(m[2])) return isoOf(year4(m[3]), monthNum(m[2]), +m[1]);
    m = /^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b/.exec(s);
    if (m && monthNum(m[1])) return isoOf(+m[3], monthNum(m[1]), +m[2]);
    m = /^(\d{5})(?:\.\d+)?$/.exec(s);
    if (m && +m[1] > 20000 && +m[1] < 80000) {
      const t = new Date(Date.UTC(1899, 11, 30) + (+m[1]) * DAY);
      return isoOf(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
    }
    return null;
  }
  /* Day-first (UK) unless the values prove otherwise. */
  function guessDateOrder(values) {
    let dayFirst = 0, monthFirst = 0, ambiguous = 0;
    for (const v of values) {
      const m = NUMERIC_DATE.exec(clean(v));
      if (!m) continue;
      const a = +m[1], b = +m[2];
      if (a > 12 && b <= 12) dayFirst++;
      else if (b > 12 && a <= 12) monthFirst++;
      else if (a !== b) ambiguous++;
    }
    if (monthFirst > dayFirst) return { order: 'mdy', sure: dayFirst === 0, ambiguous };
    return { order: 'dmy', sure: monthFirst === 0 && (dayFirst > 0 || ambiguous === 0), ambiguous };
  }
  function daysBetween(a, b) {
    if (!a || !b) return null;
    const pa = a.split('-'), pb = b.split('-');
    return Math.round((Date.UTC(+pb[0], +pb[1] - 1, +pb[2]) - Date.UTC(+pa[0], +pa[1] - 1, +pa[2])) / DAY);
  }
  function addDays(iso, n) {
    const p = iso.split('-');
    const t = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]) + n * DAY);
    return isoOf(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
  }
  const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function fmtDate(iso, withYear) {
    if (!iso) return 'no date';
    const p = iso.split('-');
    return (+p[2]) + ' ' + MONTH_NAMES[+p[1] - 1].slice(0, 3) + (withYear === false ? '' : ' ' + p[0]);
  }
  function weekday(iso) {
    const p = iso.split('-');
    return ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).getUTCDay()];
  }

  /* ------------------------------------------------------------ amounts */

  const CURRENCY_MARKS = [
    [/US\$|\bUSD\b/i, 'USD'], [/(^|[^A-Za-z])CA?\$|\bCAD\b/i, 'CAD'], [/HK\$|\bHKD\b/i, 'HKD'], [/NZ\$|\bNZD\b/i, 'NZD'],
    [/(^|[^A-Za-z])S\$|\bSGD\b/i, 'SGD'], [/(^|[^A-Za-z])A\$|\bAUD\b/i, 'AUD'], [/£|\bGBP\b/i, 'GBP'], [/€|\bEUR\b/i, 'EUR'],
    [/¥|\bJPY\b/i, 'JPY'], [/\bCHF\b/i, 'CHF'], [/zł|\bPLN\b/i, 'PLN'], [/Kč|\bCZK\b/i, 'CZK'], [/\$/, 'USD'],
  ];
  function detectCurrency(s) {
    for (const [re, code] of CURRENCY_MARKS) if (re.test(s)) return code;
    const m = /\b([A-Z]{3})\b/.exec(s);
    return m ? m[1] : null;
  }
  function normCurrency(s) {
    const t = clean(s);
    if (!t) return null;
    if (/^[A-Za-z]{3}$/.test(t)) return t.toUpperCase();
    return detectCurrency(t);
  }
  function detectDecimalComma(values) {
    let comma = 0, dot = 0;
    for (const v of values) {
      const s = clean(v);
      if (/\d\.\d{3},\d{1,2}\D*$/.test(s) || /^\D*\d{1,3},\d{1,2}\D*$/.test(s) || /\d,\d{1,2}\s*\D*$/.test(s) && !/\d,\d{3}/.test(s)) comma++;
      else if (/\d,\d{3}\.\d{1,2}\D*$/.test(s) || /\d\.\d{1,2}\D*$/.test(s)) dot++;
    }
    const withDigits = values.filter(v => /\d/.test(clean(v))).length;
    return comma > dot && (comma >= 2 || comma === withDigits);
  }
  /* Returns {value, currency} or {empty: true} or {error}. */
  function parseAmount(raw, decimalComma) {
    let s = clean(raw);
    if (!s || /^(-|–|n\/?a|none|tbc|tbd|\?|null)$/i.test(s)) return { empty: true };
    const currency = detectCurrency(s);
    let neg = false;
    if (/^\(.*\)$/.test(s)) { neg = true; s = s.slice(1, -1); }
    s = s.replace(/S\$|US\$|A\$|CA?\$|HK\$|NZ\$|zł|Kč|[£€$¥]|\b[A-Za-z]{3}\b(?=[\s\d\-(]|$)/g, ' ').trim();
    if (/^-/.test(s) || /-$/.test(s)) { neg = true; s = s.replace(/^-|-$/g, '').trim(); }
    let mult = 1;
    const sm = /^([\d.,'\s]+)\s*(k|m|mn|bn)$/i.exec(s);
    if (sm) { s = sm[1]; mult = { k: 1e3, m: 1e6, mn: 1e6, bn: 1e9 }[sm[2].toLowerCase()]; }
    s = s.replace(/[\s']/g, '');
    if (!/^[\d.,]+$/.test(s) || !/\d/.test(s)) return { error: 'not an amount' };
    const lastComma = s.lastIndexOf(','), lastDot = s.lastIndexOf('.');
    if (lastComma >= 0 && lastDot >= 0) {
      if (lastComma > lastDot) {
        if ((s.match(/,/g) || []).length > 1) return { error: 'not an amount' };
        s = s.replace(/\./g, '').replace(',', '.');
      }
      else s = s.replace(/,/g, '');
    } else if (lastComma >= 0) {
      const thousands = /^\d{1,3}(,\d{3})+$/.test(s);
      if ((decimalComma || /,\d{1,2}$/.test(s)) && !(thousands && !decimalComma) && (s.match(/,/g) || []).length === 1) s = s.replace(',', '.');
      else s = s.replace(/,/g, '');
    } else if (lastDot >= 0) {
      const dots = (s.match(/\./g) || []).length;
      if (dots > 1 || (decimalComma && /^\d{1,3}(\.\d{3})+$/.test(s))) s = s.replace(/\./g, '');
    }
    const v = parseFloat(s);
    if (!isFinite(v)) return { error: 'not an amount' };
    return { value: (neg ? -v : v) * mult, currency };
  }
  function parseProb(raw, scale) {
    const s = clean(raw).replace('%', '');
    if (!s) return null;
    const v = parseFloat(s.replace(',', '.'));
    if (!isFinite(v)) return null;
    const p = scale === 'fraction' ? v : v / 100;
    return Math.max(0, Math.min(1, p));
  }

  /* ------------------------------------------------------------ columns */

  /* Normalised header names for each field. "~" marks a weaker, second-choice name. */
  const FIELDS = {
    name: ['name', 'title', 'deal name', 'opportunity name', 'topic', 'deal', 'opportunity', '~item', '~project', '~subject'],
    id: ['id', 'record id', 'deal id', 'opportunity id', '18 digit opportunity id', 'case safe id', '~row id', '~item id', '~reference', '~ref'],
    stage: ['stage', 'stage name', 'deal stage', 'sales stage', 'pipeline stage', 'phase', '~status', '~sales status', '~progress'],
    amount: ['amount', 'value', 'deal value', 'amount converted', 'opportunity amount', 'total contract value', 'tcv', 'acv',
      'annual contract value', 'contract value', 'est revenue', 'estimated revenue', 'est value', 'estimated value',
      'sponsorship value', 'package value', '~price', '~total', '~revenue', '~total amount', '~fee', '~budget'],
    close: ['close date', 'expected close date', 'closing date', 'est close date', 'estimated close date', 'expected close',
      'target close date', 'expected by', 'close', 'decision date', '~target date', '~due date', '~expected date', '~deadline'],
    owner: ['owner', 'owner name', 'deal owner', 'opportunity owner', 'assigned to', 'sales rep', 'rep', 'account manager',
      'salesperson', 'owned by', 'responsible', 'account owner', '~lead', '~person', '~committee lead', '~who'],
    account: ['account name', 'account', 'company', 'associated company', 'organization', 'organisation', 'organization name',
      'organisation name', 'customer', 'client', 'potential customer', 'company name', 'sponsor', 'associated company primary'],
    status: ['status', 'deal status', 'state', 'outcome', 'result', 'status reason', 'is won', 'won'],
    currency: ['currency', 'amount currency', 'currency code', 'opportunity currency', 'deal currency', 'deal currency code', 'currency iso code'],
    created: ['create date', 'created date', 'created', 'deal created', 'created on', 'date created', 'date added', 'created at', '~opened', '~added'],
    lastActivity: ['last activity date', 'last activity', 'last contacted', 'last contact', 'last touch', 'last engagement date',
      'last activity at', 'last contact date', '~last meeting'],
    modified: ['last modified date', 'last modified', 'modified', 'updated', 'update time', 'last updated', 'modified on', 'updated at'],
    nextStep: ['next step', 'next steps', 'next action', 'next activity subject', 'next activity', 'next step description', '~actions', '~to do'],
    nextDate: ['next activity date', 'next step date', 'next action date', 'follow up date', 'next activity due', 'next contact date'],
    prob: ['probability', 'deal probability', 'win probability', 'likelihood', 'win chance', 'probability percent', '~confidence', '~chance'],
    forecast: ['forecast category', 'forecast category name', 'forecast', 'forecast type', 'hubspot forecast category'],
    stageSince: ['date entered current stage', 'last stage change date', 'stage change time', 'stage changed', 'stage since',
      'last stage change', 'days in stage', 'stage duration', 'age in stage', 'stage age', 'time in stage'],
    lossReason: ['closed lost reason', 'lost reason', 'loss reason', 'reason lost', 'reason for loss', '~reason'],
    pushCount: ['push count', 'close date pushed', 'times pushed', 'close date push count'],
    pipeline: ['pipeline', 'pipeline name', '~type', '~opportunity type', '~deal type', '~record type', '~business type'],
    ownerEmail: ['owner email', 'rep email', 'deal owner email', 'opportunity owner email'],
  };
  const FIELD_ORDER = ['name', 'id', 'stage', 'amount', 'close', 'owner', 'account', 'status', 'currency', 'created',
    'lastActivity', 'nextStep', 'nextDate', 'prob', 'forecast', 'stageSince', 'lossReason', 'pushCount', 'pipeline', 'modified', 'ownerEmail'];
  const FIELD_LABEL = {
    name: 'Deal name', id: 'Deal ID', stage: 'Stage', amount: 'Amount', close: 'Close date', owner: 'Owner', account: 'Company',
    status: 'Won/lost status', currency: 'Currency', created: 'Created', lastActivity: 'Last activity', nextStep: 'Next step',
    nextDate: 'Next step date', prob: 'Probability', forecast: 'Forecast category', stageSince: 'In stage since',
    lossReason: 'Loss reason', pushCount: 'Push count', pipeline: 'Pipeline', modified: 'Last modified', ownerEmail: 'Owner email',
  };
  const NEVER_MAP = ['expected revenue', 'expected amount', 'weighted amount', 'weighted value', 'amount weighted', 'forecast amount'];

  function wordsIn(h, syn) {
    return (' ' + h + ' ').indexOf(' ' + syn + ' ') >= 0;
  }
  function mapColumns(headers) {
    const norm = headers.map(normHeader);
    const cands = [];
    norm.forEach((h, i) => {
      if (!h || NEVER_MAP.indexOf(h) >= 0) return;
      FIELD_ORDER.forEach((f, fi) => {
        let best = 0;
        for (const raw of FIELDS[f]) {
          const weak = raw[0] === '~';
          const syn = weak ? raw.slice(1) : raw;
          let sc = 0;
          if (h === syn) sc = weak ? 2.5 : 3;
          else if (syn.length >= 4 && wordsIn(h, syn) && h.split(' ').length <= syn.split(' ').length + 2) sc = weak ? 1.5 : 2;
          if (sc > best) best = sc;
        }
        if (best > 0) cands.push({ sc: best, fi, i, f });
      });
    });
    cands.sort((a, b) => b.sc - a.sc || a.fi - b.fi || a.i - b.i);
    const mapping = {}, used = {};
    for (const c of cands) {
      if (mapping[c.f] != null || used[c.i]) continue;
      mapping[c.f] = c.i; used[c.i] = true;
    }
    return mapping;
  }
  function headerScore(row) {
    if (isTargetsTable(row.map(clean))) return 3;
    const m = mapColumns(row.map(clean));
    const keys = Object.keys(m);
    const core = ['name', 'stage', 'amount', 'close', 'id', 'account'].filter(k => m[k] != null).length;
    return core >= 1 ? keys.length + core : 0;
  }
  function detectLayout(headers) {
    const h = headers.map(x => clean(x).toLowerCase());
    const has = s => h.indexOf(s) >= 0;
    if (h.filter(x => /^deal - /.test(x)).length >= 3) return 'Pipedrive-style deals export';
    if (has('deal name') && has('closing date')) return 'Zoho-style deals export';
    if (has('deal name') && (has('deal stage') || has('record id'))) return 'HubSpot-style deals export';
    if (has('opportunity name') || has('opportunity owner')) return 'Salesforce-style opportunity report';
    if (has('topic') && h.some(x => /est\.? close date/.test(x))) return 'Dynamics-style opportunities export';
    if (has('item') && has('status')) return 'Board export (monday.com style)';
    return 'Spreadsheet tracker';
  }
  const FOOTER = /^(grand\s+|report\s+)?totals?(\s*[(:]|\s*$|\s+\d|\s+records)|^sub-?totals?(\s*[(:]|\s*$|\s+\d)|^count(\s*:|\s*$)|^confidential|^copyright|^generated (by|on|at)|^filtered by|^\(c\)|^©|^sum(\s*:|\s*$)/i;

  /* Finds the header row, skipping report titles and notes above it. */
  function findHeader(rows) {
    let best = -1, bestScore = 0;
    for (let i = 0; i < Math.min(rows.length, 30); i++) {
      const nonEmpty = rows[i].filter(c => clean(c) !== '').length;
      if (nonEmpty < 2) continue;
      const sc = headerScore(rows[i]);
      if (sc > bestScore) { bestScore = sc; best = i; }
    }
    if (best < 0) best = rows.findIndex(r => r.some(c => clean(c) !== ''));
    return best;
  }

  function isTargetsTable(headers) {
    const n = headers.map(normHeader);
    const hasOwner = n.some(h => /^(owner|rep|sales rep|name|person|salesperson|owner name|team member)$/.test(h));
    const hasTarget = n.some(h => /\b(target|quota|goal|budget)\b/.test(h));
    const m = mapColumns(headers);
    return hasOwner && hasTarget && m.stage == null && m.close == null;
  }

  /* ------------------------------------------------------------ reading a file */

  /* The date in a file name. Day and month the right way round: as the file's own dates are written, unless one part is over 12. */
  function snapshotDateFromName(name, order) {
    let m = /(20\d{2})[-_.]?([01]\d)[-_.]?([0-3]\d)/.exec(name);
    if (m) { const d = isoOf(+m[1], +m[2], +m[3]); if (d) return d; }
    m = /([0-3]?\d)[-_.]([0-3]?\d)[-_.](20\d{2})/.exec(name);
    if (m) {
      const a = +m[1], b = +m[2];
      const monthFirst = a <= 12 && (b > 12 || (order === 'mdy' && b <= 12));
      const d = monthFirst ? isoOf(+m[3], a, b) : isoOf(+m[3], b, a);
      if (d) return d;
    }
    m = /([0-3]?\d)[\s_-]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_-]?(20\d{2})/i.exec(name);
    if (m) { const d = isoOf(+m[3], monthNum(m[2]), +m[1]); if (d) return d; }
    return null;
  }

  /*
   * Reads one table into a snapshot of deals.
   * file: {name, text?, rows?, date?, lastModified?, mapping?: {field: header}, order?: 'dmy'|'mdy'}
   */
  function readTable(file) {
    const rows = file.rows ? file.rows.map(r => r.map(c => (c == null ? '' : String(c)))) : parseCSV(file.text || '').rows;
    const notes = [], skipped = [];
    const h = findHeader(rows);
    if (h < 0 || !rows.length) {
      return { name: file.name, kind: 'empty', headers: [], deals: [], skipped: [], notes: ['The file is empty.'], rowsRead: 0 };
    }
    const headers = rows[h].map(clean);
    const preamble = rows.slice(0, h).map(r => r.map(clean).filter(Boolean).join(' ')).filter(Boolean);
    if (isTargetsTable(headers)) return readTargets(file, headers, rows.slice(h + 1), h);
    const auto = mapColumns(headers);
    const mapping = {};
    for (const f of FIELD_ORDER) {
      if (file.mapping && Object.prototype.hasOwnProperty.call(file.mapping, f)) {
        const want = file.mapping[f];
        const idx = want == null || want === '' ? -1 : headers.indexOf(want);
        if (idx >= 0) mapping[f] = idx;
      } else if (auto[f] != null) mapping[f] = auto[f];
    }
    const layout = detectLayout(headers);
    const body = rows.slice(h + 1);
    const col = (r, f) => (mapping[f] == null ? '' : clean(r[mapping[f]]));
    // Date order from every date-like column together: one export uses one format.
    const dateVals = [];
    for (const r of body) for (const f of ['close', 'created', 'lastActivity', 'modified', 'nextDate', 'stageSince']) { const v = col(r, f); if (v) dateVals.push(v); }
    for (const p of preamble) { const m = /(\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4})/.exec(p); if (m) dateVals.push(m[1]); }
    const guess = guessDateOrder(dateVals);
    const order = file.order || guess.order;
    if (!file.order && guess.ambiguous > 0 && !guess.sure) notes.push('Dates such as 03/04 could be read either way; read day first (UK). Change this in the file settings if the export is American.');
    if (order === 'mdy') notes.push('Dates read month first (US style), because some had a month above 12 in the second place.');
    const closeVals = body.map(r => col(r, 'close')).filter(Boolean);
    const isoCount = closeVals.filter(v => /^\d{4}-\d{2}-\d{2}/.test(v)).length;
    const dateStyle = closeVals.length && isoCount * 2 >= closeVals.length ? 'iso' : order;
    const amountVals = body.map(r => col(r, 'amount')).filter(Boolean);
    const decimalComma = detectDecimalComma(amountVals);
    if (decimalComma) notes.push('Amounts use a decimal comma (12.500,00 means twelve thousand five hundred).');
    const probVals = body.map(r => col(r, 'prob')).filter(Boolean).map(v => parseFloat(v.replace('%', '').replace(',', '.'))).filter(isFinite);
    const probScale = probVals.length && probVals.every(v => v <= 1) && body.some(r => !/%/.test(col(r, 'prob'))) ? 'fraction' : 'percent';
    const grouped = body.some(r => { const f = clean(r.find(c => clean(c) !== '') || ''); return FOOTER.test(f) && /^sub/i.test(f); });
    const nameFromAccount = mapping.name == null && mapping.account != null;
    if (nameFromAccount) notes.push('No deal name column, so each deal is named after its company.');
    const missing = [];
    if (mapping.name == null && mapping.id == null && mapping.account == null) missing.push('deal name');
    if (mapping.amount == null) missing.push('amount');
    if (mapping.close == null) missing.push('close date');
    if (mapping.stage == null && mapping.status == null) missing.push('stage');
    const deals = [];
    const seenId = Object.create(null);
    let lastOwner = '', blank = 0;
    body.forEach((r, k) => {
      const line = h + k + 2; // 1-based row number as a spreadsheet would show it
      const nonEmpty = r.filter(c => clean(c) !== '');
      if (!nonEmpty.length) { blank++; return; }
      const first = clean(nonEmpty[0]);
      if (FOOTER.test(first)) { skipped.push({ line, reason: 'Totals or footer row', text: first.slice(0, 60) }); return; }
      if (nonEmpty.length === 1 && r.length > 2 && !(mapping.name != null && clean(r[mapping.name]))) {
        skipped.push({ line, reason: 'A note or group heading, not a deal', text: first.slice(0, 60) }); return;
      }
      const id = col(r, 'id');
      const name = col(r, 'name') || (nameFromAccount ? col(r, 'account') : '') || (id ? 'Deal ' + id : '');
      if (!name) { skipped.push({ line, reason: 'No deal name or ID', text: nonEmpty.join(' | ').slice(0, 60) }); return; }
      if (id) {
        if (seenId[id]) { skipped.push({ line, reason: 'Same ID as row ' + seenId[id] + ' (a repeated row)', text: name.slice(0, 60) }); return; }
        seenId[id] = line;
      }
      let owner = col(r, 'owner');
      if (!owner && grouped && lastOwner) owner = lastOwner;
      if (owner) lastOwner = owner;
      const amt = parseAmount(col(r, 'amount'), decimalComma);
      const problems = [];
      if (amt.error) problems.push('amount "' + col(r, 'amount') + '" is not a number');
      const closeRaw = col(r, 'close');
      const close = parseDate(closeRaw, order);
      if (closeRaw && !close) problems.push('close date "' + closeRaw + '" is not a date');
      const stageSinceRaw = col(r, 'stageSince');
      let stageSince = null, stageDays = null;
      if (stageSinceRaw) {
        if (/^\d+(\.\d+)?$/.test(stageSinceRaw) && +stageSinceRaw < 5000) stageDays = Math.round(+stageSinceRaw);
        else stageSince = parseDate(stageSinceRaw, order);
      }
      const pushRaw = col(r, 'pushCount');
      deals.push({
        line, id, name, account: col(r, 'account'), owner, stage: col(r, 'stage'), statusRaw: col(r, 'status'),
        amount: amt.value == null ? null : amt.value, currency: normCurrency(col(r, 'currency')) || amt.currency || null,
        close, created: parseDate(col(r, 'created'), order), lastActivity: parseDate(col(r, 'lastActivity'), order),
        modified: parseDate(col(r, 'modified'), order), nextStep: col(r, 'nextStep'), nextDate: parseDate(col(r, 'nextDate'), order),
        crmProb: parseProb(col(r, 'prob'), probScale), forecastRaw: col(r, 'forecast'), lossReason: col(r, 'lossReason'),
        pipeline: col(r, 'pipeline'), ownerEmail: col(r, 'ownerEmail'), stageSince, stageDays,
        pushCount: /^\d+$/.test(pushRaw) ? +pushRaw : null, problems,
      });
    });
    if (blank) notes.push(blank + ' blank row' + (blank === 1 ? '' : 's') + ' ignored.');
    if (grouped) notes.push('Grouped report: subtotal rows skipped and owners carried down to the rows below them.');
    // Snapshot date
    let date = file.date || null, dateSource = file.date ? 'set by you' : '';
    if (!date) { date = snapshotDateFromName(file.name || '', order); if (date) dateSource = 'from the file name'; }
    if (!date) {
      for (const p of preamble) {
        const m = /(?:as of|as at|generated|exported|run on|report date|date)\s*:?\s*(.+)$/i.exec(p);
        if (m) { const d = parseDate(m[1].replace(/\s+\d{1,2}[:.]\d{2}.*$/, ''), order); if (d) { date = d; dateSource = 'from the report heading'; break; } }
      }
    }
    if (!date && file.lastModified) { date = file.lastModified; dateSource = 'from when the file was saved'; }
    if (!date) {
      let latest = null;
      for (const d of deals) for (const k of ['lastActivity', 'modified', 'created']) if (d[k] && (!latest || d[k] > latest)) latest = d[k];
      if (latest) { date = latest; dateSource = 'from the latest activity in the file'; }
    }
    return {
      name: file.name, kind: 'snapshot', layout, headers, mapping, auto, deals, skipped, notes, missing, preamble,
      date, dateSource: date ? dateSource : 'no date found', order, dateStyle, decimalComma, rowsRead: body.length,
    };
  }

  function readTargets(file, headers, body, h) {
    const n = headers.map(normHeader);
    const oi = n.findIndex(h => /^(owner|rep|sales rep|name|person|salesperson|owner name|team member)$/.test(h));
    const ti = n.findIndex(h => /\b(target|quota|goal|budget)\b/.test(h));
    const targets = Object.create(null), skipped = [];
    const dc = detectDecimalComma(body.map(r => clean(r[ti])));
    body.forEach((r, k) => {
      const o = clean(r[oi]), t = parseAmount(clean(r[ti]), dc);
      if (!o && t.empty) return;
      if (!o || t.value == null) { skipped.push({ line: h + k + 2, reason: 'Needs an owner and a target', text: r.join(' ').slice(0, 60) }); return; }
      targets[o] = t.value;
    });
    return { name: file.name, kind: 'targets', headers, targets, skipped, notes: [], deals: [], rowsRead: body.length };
  }

  /* ------------------------------------------------------------ owners */

  function ownerKey(s) {
    let t = clean(s);
    if (!t) return '';
    const em = /^([^@\s]+)@/.exec(t);
    if (em) t = em[1].replace(/[._\-]+/g, ' ');
    const comma = /^([^,]+),\s*([^,]+)$/.exec(t);
    if (comma) t = comma[2] + ' ' + comma[1];
    return stripAccents(t).toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
  }

  /* ------------------------------------------------------------ stages */

  const WON_RE = /\b(closed\s*-?\s*won|closedwon|won|signed)\b|^(agreed|confirmed|paid|purchased|invoiced|booked|sold|completed?|committed|yes)$/i;
  const LOST_RE = /\b(closed\s*-?\s*lost|closedlost|lost|dead|declined|disqualified|cancell?ed|rejected|withdrawn|abandoned|unqualified)\b|^(no decision|not interested|no go|no|refused|passed)$/i;
  const STAGE_HINTS = [
    [/lead|new|prospect|identified|target|research|to contact|not contacted|cold|idea|backlog/i, 1, 0.05],
    [/contact|reached|outreach|emailed|attempt|replied|engaged|no reply|awaiting|introduc|first call/i, 2, 0.1],
    [/qualif|discovery|appointment|meeting|call booked|scheduled|interest|needs|scoping/i, 3, 0.2],
    [/demo|presentation|solution|value prop|analysis|pitch|perception|decision makers|evaluation|trial|pilot/i, 4, 0.35],
    [/proposal|quote|pricing|price|offer|pack sent|sponsorship pack/i, 5, 0.5],
    [/negotiat|review|contract|legal|procurement|terms|bought.?in|shortlist|verbal|commit|in principle|paperwork|approval/i, 6, 0.75],
  ];
  const TEMPLATE_PROB = Object.assign(Object.create(null), {
    'appointment scheduled': 0.2, 'qualified to buy': 0.4, 'presentation scheduled': 0.6, 'decision maker bought in': 0.8, 'contract sent': 0.9,
    'prospecting': 0.1, 'qualification': 0.1, 'needs analysis': 0.2, 'value proposition': 0.5, 'id decision makers': 0.6,
    'perception analysis': 0.7, 'proposal price quote': 0.75, 'negotiation review': 0.9,
  });
  function stageKind(name) {
    if (LOST_RE.test(name)) return 'lost';
    if (WON_RE.test(name)) return 'won';
    return 'open';
  }
  function stageHint(name) {
    if (/^(to contact|not contacted|not started|to do|new|lead|leads|idea|ideas|backlog|prospect|prospects)$/i.test(clean(name))) return { rank: 1, prob: 0.05 };
    let rank = 0, prob = null;
    for (const [re, r, p] of STAGE_HINTS) if (re.test(name) && r >= rank) { rank = r; prob = p; }
    return { rank, prob };
  }
  function median(xs) {
    if (!xs.length) return null;
    const s = xs.slice().sort((a, b) => a - b);
    const m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }
  /*
   * The stage table: one row per stage name found, with its kind (open, won or
   * lost), its place in the pipeline and its probability. Anything saved in
   * `saved` (the user's own choices) wins over the guesses.
   */
  /* The key a deal's stage is filed under: its stage, else its status, as written. */
  function stageKeyOf(d) {
    const nm = d.stage || d.statusRaw || '';
    return normKey(nm) || nm.toLowerCase();
  }
  function buildStages(snaps, saved) {
    const map = new Map();
    let seq = 0;
    for (const s of snaps) for (const d of s.deals) {
      const nm = d.stage || (d.statusRaw ? d.statusRaw : '');
      if (!nm) continue;
      const k = stageKeyOf(d);
      if (!map.has(k)) map.set(k, { key: k, name: nm, first: seq++, probs: [], count: 0 });
      const e = map.get(k);
      e.count++;
      if (d.crmProb != null && !d.statusRaw) e.probs.push(d.crmProb);
      else if (d.crmProb != null && statusFromRaw(d.statusRaw) === 'open') e.probs.push(d.crmProb);
    }
    const savedBy = Object.create(null);
    (saved || []).forEach((s, i) => { savedBy[normKey(s.name) || s.name.toLowerCase()] = Object.assign({ i }, s); });
    const list = [];
    for (const e of map.values()) {
      const sv = savedBy[e.key];
      const kind = sv && sv.kind ? sv.kind : stageKind(e.name);
      const crm = median(e.probs);
      const tmpl = TEMPLATE_PROB[normKey(e.name)];
      const hint = stageHint(e.name);
      let prob = kind === 'won' ? 1 : kind === 'lost' ? 0 : (crm != null ? crm : tmpl != null ? tmpl : hint.prob != null ? hint.prob : null);
      const pos = kind === 'won' ? 2 : kind === 'lost' ? 3 : (crm != null ? crm : tmpl != null ? tmpl : hint.rank ? hint.rank / 7 : null);
      list.push({ key: e.key, name: e.name, kind, prob, auto: prob, pos, first: e.first, count: e.count, saved: sv, probSource: crm != null ? 'crm' : tmpl != null ? 'template' : hint.prob != null ? 'wording' : 'spread' });
    }
    // The guessed order first: by position in the pipeline, then by first appearance.
    list.sort((a, b) => {
      const pa = a.pos == null ? 0.5 : a.pos, pb = b.pos == null ? 0.5 : b.pos;
      return pa - pb || a.first - b.first;
    });
    // Saved stages keep their saved order; a new stage follows the saved stage it came after in the guess.
    if (list.some(x => x.saved)) {
      const savedList = list.filter(x => x.saved).sort((a, b) => a.saved.i - b.saved.i);
      const lead = [], after = new Map();
      let anchor = null;
      for (const x of list) {
        if (x.saved) { anchor = x; continue; }
        if (!anchor) lead.push(x);
        else { if (!after.has(anchor)) after.set(anchor, []); after.get(anchor).push(x); }
      }
      const ordered = lead.slice();
      for (const x of savedList) ordered.push.apply(ordered, [x].concat(after.get(x) || []));
      list.length = 0;
      list.push.apply(list, ordered);
    }
    const open = list.filter(s => s.kind === 'open');
    open.forEach((s, i) => {
      if (s.prob == null) s.prob = s.auto = Math.round((0.1 + 0.7 * (open.length > 1 ? i / (open.length - 1) : 0.5)) * 20) / 20;
    });
    list.forEach((s, i) => {
      s.order = i;
      if (s.saved && s.saved.prob != null && s.kind === 'open') s.prob = s.saved.prob;
      delete s.saved; delete s.pos;
    });
    return list;
  }
  function statusFromRaw(raw) {
    const s = clean(raw).toLowerCase();
    if (!s) return null;
    if (/^(true|yes|1)$/.test(s)) return 'won';
    if (/^(false|no|0)$/.test(s)) return null;
    if (/deleted|merged|removed/.test(s)) return 'deleted';
    if (LOST_RE.test(s)) return 'lost';
    if (WON_RE.test(s)) return 'won';
    if (/open|active|in progress|ongoing|live|pending/.test(s)) return 'open';
    return null;
  }

  /* ------------------------------------------------------------ settings */

  function defaultSettings() {
    return {
      base: null, rates: {}, fyStart: 1, window: { mode: 'quarter', start: null, end: null },
      staleDays: 21, stuckDays: 30, commitAt: 0.8, bestAt: 0.5, from: null, to: null,
      stages: [], targets: {}, ownerAliases: {}, ownerEmails: {}, fuzzy: 0.75,
    };
  }

  function addMonths(iso, n) {
    const p = iso.split('-');
    let y = +p[0], m = +p[1] + n;
    while (m > 12) { m -= 12; y++; }
    while (m < 1) { m += 12; y--; }
    return isoOf(y, m, 1);
  }
  function quarterOf(iso, fyStart) {
    const p = iso.split('-');
    const y = +p[0], m = +p[1];
    const off = (m - fyStart + 12) % 12;
    const q = Math.floor(off / 3);
    let sm = fyStart + q * 3, sy = y;
    if (m < fyStart) sy = y - 1;
    if (sm > 12) { sm -= 12; sy += 1; }
    const start = isoOf(sy, sm, 1);
    let em = sm + 3, ey = sy;
    if (em > 12) { em -= 12; ey += 1; }
    const end = addDays(isoOf(ey, em, 1), -1);
    const fyY = m >= fyStart ? y : y - 1;
    const label = fyStart === 1 ? 'Q' + (q + 1) + ' ' + y : 'Q' + (q + 1) + ' ' + fyY + '-' + String((fyY + 1) % 100).padStart(2, '0');
    return { start, end, label };
  }
  function windowFor(settings, ref) {
    const w = settings.window || { mode: 'quarter' };
    const fy = settings.fyStart || 1;
    const span = (s, e) => MONTH_NAMES[+s.split('-')[1] - 1].slice(0, 3) + ' to ' + MONTH_NAMES[+e.split('-')[1] - 1].slice(0, 3) + ' ' + e.split('-')[0];
    if (w.mode === 'all') return { mode: 'all', start: '0000-01-01', end: '9999-12-31', label: 'all open deals', short: 'All open', span: 'any close date' };
    if (w.mode === 'custom' && w.start && w.end) {
      return { mode: 'custom', start: w.start, end: w.end, label: fmtDate(w.start) + ' to ' + fmtDate(w.end), short: 'Window', span: fmtDate(w.start) + ' to ' + fmtDate(w.end) };
    }
    if (w.mode === 'month') {
      const p = ref.split('-');
      const start = isoOf(+p[0], +p[1], 1);
      const end = addDays(+p[1] === 12 ? isoOf(+p[0] + 1, 1, 1) : isoOf(+p[0], +p[1] + 1, 1), -1);
      const label = MONTH_NAMES[+p[1] - 1] + ' ' + p[0];
      return { mode: 'month', start, end, label, short: MONTH_NAMES[+p[1] - 1], span: label };
    }
    let q = quarterOf(ref, fy);
    if (w.mode === 'next-quarter') q = quarterOf(addDays(q.end, 1), fy);
    if (w.mode === 'half' || w.mode === 'year') {
      const p = ref.split('-');
      const y = +p[0], m = +p[1];
      const off = (m - fy + 12) % 12;
      const fyYear = m >= fy ? y : y - 1;
      const months = w.mode === 'half' ? 6 : 12;
      const startOff = w.mode === 'half' ? Math.floor(off / 6) * 6 : 0;
      const start = addMonths(isoOf(fyYear, fy, 1), startOff);
      const end = addDays(addMonths(start, months), -1);
      const yl = fy === 1 ? String(fyYear) : fyYear + '-' + String((fyYear + 1) % 100).padStart(2, '0');
      const label = (w.mode === 'half' ? (startOff === 0 ? 'H1 ' : 'H2 ') : 'FY ') + yl;
      return { mode: w.mode, start, end, label, short: label, span: span(start, end) };
    }
    return { mode: w.mode === 'next-quarter' ? 'next-quarter' : 'quarter', start: q.start, end: q.end, label: q.label, short: q.label.split(' ')[0], span: span(q.start, q.end) };
  }

  /* ------------------------------------------------------------ resolving deals */

  function dealKey(d) {
    return d.id ? 'id:' + d.id : 'nm:' + normKey(d.name) + '|' + normKey(d.account);
  }
  function forecastFromRaw(raw) {
    const s = clean(raw).toLowerCase();
    if (!s) return null;
    if (/omit|not forecast|exclude|none/.test(s)) return 'omitted';
    if (/commit/.test(s)) return 'commit';
    if (/best/.test(s)) return 'best';
    if (/pipeline|upside|open|probable/.test(s)) return 'pipeline';
    if (/closed|won/.test(s)) return 'closed';
    return null;
  }
  /* Adds status, stage order, probability, value in pence (base currency) and forecast category. */
  function resolveSnapshot(snap, ctx) {
    const byStage = ctx.stageBy;
    const out = [];
    for (const d0 of snap.deals) {
      const d = Object.assign({}, d0);
      d.stageKey = stageKeyOf(d);
      const st = byStage[d.stageKey];
      const fromStatus = statusFromRaw(d.statusRaw);
      if (fromStatus === 'deleted') continue;
      d.status = fromStatus || (st ? st.kind : 'open');
      d.stageName = st ? st.name : (d.stage || 'No stage');
      d.stageOrder = st ? st.openIndex : -1;
      d.prob = d.status === 'won' ? 1 : d.status === 'lost' ? 0 : (st && st.kind === 'open' ? st.prob : (st ? 0.5 : 0.1));
      const ok = ownerKey(d.owner);
      d.ownerName = ok ? (ctx.ownerAlias[ok] || ctx.ownerDisplay[ok] || d.owner) : 'No owner';
      const cur = d.currency || ctx.base;
      d.cur = cur;
      if (d.amount == null) { d.pence = 0; d.unpriced = false; d.noAmount = true; }
      else {
        const rate = cur === ctx.base ? 1 : ctx.rates[cur];
        if (rate == null || !(rate > 0)) { d.pence = 0; d.unpriced = true; }
        else { d.pence = roundHalfUp(d.amount * rate * 100); d.unpriced = false; }
        d.noAmount = d.amount === 0;
      }
      const fc = forecastFromRaw(d.forecastRaw);
      d.fcSource = fc ? 'crm' : 'stage';
      d.fc = d.status === 'won' ? 'closed' : d.status === 'lost' ? 'lost' : fc && fc !== 'closed' ? fc : (d.prob >= ctx.commitAt ? 'commit' : d.prob >= ctx.bestAt ? 'best' : 'pipeline');
      d.key = dealKey(d);
      out.push(d);
    }
    return out;
  }

  /* ------------------------------------------------------------ matching */

  /*
   * Pairs the deals of two snapshots. IDs first (when both files carry the
   * same kind of ID), then the same name and company, then a close name at
   * the same company. Deterministic: ties go to the earlier row.
   */
  function matchDeals(A, B, fuzzy) {
    const pairs = [];
    const usedA = new Array(A.length).fill(false), usedB = new Array(B.length).fill(false);
    const idsA = A.filter(d => d.id), idsB = B.filter(d => d.id);
    let useIds = false;
    if (idsA.length && idsB.length) {
      const setA = new Set(idsA.map(d => d.id));
      const common = idsB.filter(d => setA.has(d.id)).length;
      useIds = common >= Math.max(1, Math.min(idsA.length, idsB.length) * 0.3);
    }
    if (useIds) {
      const byId = new Map();
      B.forEach((d, j) => { if (d.id && !byId.has(d.id)) byId.set(d.id, j); });
      A.forEach((d, i) => {
        if (!d.id || !byId.has(d.id)) return;
        const j = byId.get(d.id);
        if (usedB[j]) return;
        usedA[i] = usedB[j] = true;
        pairs.push({ a: d, b: B[j], how: 'id' });
      });
    }
    const nk = d => normKey(d.name) + '|' + normKey(d.account);
    const byName = new Map();
    B.forEach((d, j) => { if (usedB[j]) return; const k = nk(d); if (!byName.has(k)) byName.set(k, []); byName.get(k).push(j); });
    const idSetA = new Set(idsA.map(d => d.id));
    A.forEach((d, i) => {
      if (usedA[i]) return;
      const list = byName.get(nk(d));
      if (!list) return;
      // With IDs on both sides, a name match may not take a deal whose ID belongs to another deal.
      const j = list.find(x => !usedB[x] && !(useIds && B[x].id && idSetA.has(B[x].id)));
      if (j == null) return;
      usedA[i] = usedB[j] = true;
      pairs.push({ a: d, b: B[j], how: 'name' });
    });
    const cand = [];
    const openB = new Map(); // company -> unmatched B rows, in order
    B.forEach((e, j) => {
      if (usedB[j]) return;
      const k = normKey(e.account);
      if (!openB.has(k)) openB.set(k, []);
      openB.get(k).push(j);
    });
    A.forEach((d, i) => {
      if (usedA[i]) return;
      for (const j of openB.get(normKey(d.account)) || []) {
        const e = B[j];
        if (useIds && d.id && e.id) continue;
        const s = similarity(d.name, e.name);
        if (s >= fuzzy) cand.push({ s, i, j });
      }
    });
    cand.sort((x, y) => y.s - x.s || x.i - y.i || x.j - y.j);
    for (const c of cand) {
      if (usedA[c.i] || usedB[c.j]) continue;
      usedA[c.i] = usedB[c.j] = true;
      pairs.push({ a: A[c.i], b: B[c.j], how: 'similar name' });
    }
    A.forEach((d, i) => { if (!usedA[i]) pairs.push({ a: d, b: null, how: '' }); });
    B.forEach((d, j) => { if (!usedB[j]) pairs.push({ a: null, b: d, how: '' }); });
    return pairs;
  }

  /* ------------------------------------------------------------ compare */

  const FLOW_ORDER = ['new', 'pulled', 'back', 'increased', 'decreased', 'pushed', 'won', 'lost', 'gone'];
  const FLOW_LABEL = {
    new: 'New', pulled: 'Pulled in', back: 'Back in', increased: 'Increased', decreased: 'Decreased',
    pushed: 'Pushed out', won: 'Won', lost: 'Lost', gone: 'Gone', kept: 'No change', outside: 'Outside',
  };
  const FLOW_SIGN = { new: 1, pulled: 1, back: 1, increased: 1, decreased: -1, pushed: -1, won: -1, lost: -1, gone: -1 };

  function inWindow(d, w) {
    return !!(d && d.status === 'open' && (w.mode === 'all' || (d.close && d.close >= w.start && d.close <= w.end)));
  }

  function describeMove(p, w) {
    const a = p.a, b = p.b;
    switch (p.flow) {
      case 'new': return (b.created && p.since && b.created >= p.since ? 'New this week' : 'New to the export') + ', at ' + b.stageName;
      case 'pulled': return 'Close date brought forward from ' + fmtDate(a.close) + ' to ' + fmtDate(b.close);
      case 'back': return a.status !== 'open' ? 'Reopened (was ' + a.status + ')' : (a.close ? 'Close date moved from ' + fmtDate(a.close) + ' to ' + fmtDate(b.close) : 'Close date set to ' + fmtDate(b.close));
      case 'increased': case 'decreased': return 'Value changed';
      case 'pushed': return 'Close date moved from ' + fmtDate(a.close) + ' to ' + fmtDate(b.close);
      case 'won': return 'Won' + (b.close ? ' on ' + fmtDate(b.close) : '');
      case 'lost': return 'Lost' + (b.lossReason ? ': ' + b.lossReason : '');
      case 'gone': return !b ? 'No longer in the export' : (b.close ? 'Close date moved before the window, to ' + fmtDate(b.close) : 'Close date removed');
      default: return '';
    }
  }

  function compare(A, B, w, opts) {
    const pairs = matchDeals(A.deals, B.deals, opts.fuzzy == null ? 0.75 : opts.fuzzy);
    const bridge = { start: 0, end: 0 };
    FLOW_ORDER.forEach(f => { bridge[f] = 0; });
    const counts = {};
    FLOW_ORDER.forEach(f => { counts[f] = 0; });
    const rows = [];
    for (const p of pairs) {
      const a = p.a, b = p.b;
      const ain = inWindow(a, w), bin = inWindow(b, w);
      const va = a ? a.pence : 0, vb = b ? b.pence : 0;
      let flow = 'outside', delta = 0;
      if (ain && bin) { delta = vb - va; flow = delta > 0 ? 'increased' : delta < 0 ? 'decreased' : 'kept'; }
      else if (ain) {
        delta = -va;
        if (!b) flow = 'gone';
        else if (b.status === 'won') flow = 'won';
        else if (b.status === 'lost') flow = 'lost';
        else if (b.close && b.close > w.end) flow = 'pushed';
        else flow = 'gone';
      } else if (bin) {
        delta = vb;
        if (!a) flow = 'new';
        else if (a.status !== 'open') flow = 'back';
        else if (a.close && a.close > w.end) flow = 'pulled';
        else flow = 'back';
      }
      if (ain) bridge.start += va;
      if (bin) bridge.end += vb;
      if (FLOW_SIGN[flow]) { bridge[flow] += Math.abs(delta); counts[flow]++; }
      p.flow = flow; p.delta = delta; p.ain = ain; p.bin = bin; p.since = A.date;
      const d = b || a;
      const changes = [];
      if (a && b) {
        if (a.stageName !== b.stageName) changes.push('stage');
        if (a.pence !== b.pence) changes.push('amount');
        if (a.close !== b.close) changes.push('close');
        if (a.ownerName !== b.ownerName) changes.push('owner');
        if (a.status !== b.status) changes.push('status');
      }
      p.changes = changes;
      p.key = d.key;
      p.owner = d.ownerName;
      p.text = describeMove(p, w);
      rows.push(p);
    }
    let check = bridge.start;
    FLOW_ORDER.forEach(f => { check += FLOW_SIGN[f] * bridge[f]; });
    bridge.balanced = check === bridge.end;
    const slips = [], pulls = [], stageMoves = [], wonList = [], lostList = [], created = [], valueChanges = [], ownerChanges = [];
    for (const p of rows) {
      const a = p.a, b = p.b;
      if (a && b && a.status === 'open' && b.status === 'open' && a.close && b.close && a.close !== b.close) {
        const days = daysBetween(a.close, b.close);
        if (days > 0) slips.push({ p, days, out: a.close <= w.end && b.close > w.end && a.close >= w.start });
        else pulls.push({ p, days: -days });
      }
      if (a && b && a.status === 'open' && b.status === 'open' && a.stageOrder >= 0 && b.stageOrder >= 0 && a.stageOrder !== b.stageOrder) {
        stageMoves.push({ p, steps: b.stageOrder - a.stageOrder });
      }
      if (b && b.status === 'won' && (!a || a.status !== 'won')) wonList.push(p);
      if (b && b.status === 'lost' && (!a || a.status !== 'lost')) lostList.push(p);
      if (!a && b) created.push(p);
      if (a && b && a.pence !== b.pence && b.status === 'open') valueChanges.push(p);
      if (a && b && a.ownerName !== b.ownerName) ownerChanges.push(p);
    }
    const sortRows = list => list.sort((x, y) => {
      const px = x.p || x, py = y.p || y;
      const vx = (px.b || px.a).pence, vy = (py.b || py.a).pence;
      return vy - vx || cmpText((px.b || px.a).name, (py.b || py.a).name);
    });
    [slips, pulls, stageMoves, wonList, lostList, created, valueChanges, ownerChanges].forEach(sortRows);
    return { pairs: rows, bridge, counts, slips, pulls, stageMoves, won: wonList, lost: lostList, created, valueChanges, ownerChanges, days: daysBetween(A.date, B.date) };
  }

  /* ------------------------------------------------------------ history */

  /* Threads deals through every snapshot up to `upto`, oldest first, and counts pushes and time in stage. */
  function history(resolved, upto, fuzzy) {
    const list = resolved.filter(s => s.date && s.date <= upto);
    const thread = new Map(); // deal object -> thread id
    const series = new Map(); // thread id -> [{date, d}]
    list.forEach((s, i) => {
      if (i === 0) {
        s.deals.forEach((d, j) => { const t = 't0:' + j; thread.set(d, t); series.set(t, [{ date: s.date, d }]); });
        return;
      }
      const prev = list[i - 1];
      const pairs = matchDeals(prev.deals, s.deals, fuzzy);
      let n = 0;
      for (const p of pairs) {
        if (!p.b) continue;
        let t = p.a ? thread.get(p.a) : null;
        if (!t) { t = 't' + i + ':' + (n++); series.set(t, []); }
        thread.set(p.b, t);
        series.get(t).push({ date: s.date, d: p.b });
      }
    });
    const info = new Map();
    const last = list[list.length - 1];
    if (!last) return info;
    for (const d of last.deals) {
      const ser = series.get(thread.get(d)) || [{ date: last.date, d }];
      let pushes = 0, firstPush = null, firstClose = null;
      for (let k = 1; k < ser.length; k++) {
        const x = ser[k - 1].d, y = ser[k].d;
        if (x.status === 'open' && y.status === 'open' && x.close && y.close && y.close > x.close) {
          pushes++;
          if (!firstPush) { firstPush = ser[k].date; firstClose = x.close; }
        }
      }
      let since = ser[ser.length - 1].date, k = ser.length - 1;
      while (k > 0 && ser[k - 1].d.stageName === d.stageName && ser[k - 1].d.status === d.status) { k--; since = ser[k].date; }
      const sinceKnown = k > 0; // the stage changed inside the files we have
      if (d.stageSince) { since = d.stageSince < since || !sinceKnown ? d.stageSince : since; }
      else if (d.stageDays != null) since = addDays(last.date, -d.stageDays);
      const fromColumn = !!(d.stageSince || d.stageDays != null);
      info.set(d, {
        pushes: Math.max(pushes, d.pushCount || 0), firstPush, firstClose, seen: ser.length, firstSeen: ser[0].date,
        stageSince: since, stageExact: sinceKnown || fromColumn,
      });
    }
    return info;
  }

  /* ------------------------------------------------------------ checks */

  const SEVERITY = { high: 0, medium: 1, low: 2 };
  const CHECKS = {
    overdue: 'Close date has passed', 'no-close': 'No close date', 'no-amount': 'No amount', unpriced: 'No exchange rate',
    'no-owner': 'No owner', quiet: 'Gone quiet', 'no-next-step': 'No next step', 'pushed-again': 'Pushed again and again',
    backwards: 'Went backwards', jumped: 'Skipped stages', stuck: 'Stuck in stage', 'big-change': 'Big change in value',
    'prob-mismatch': 'Probability out of line', 'far-out': 'Close date far away', duplicate: 'Possible duplicate',
    'commit-risk': 'Commit at risk', gone: 'Disappeared', 'won-future': 'Won with a future date', 'lost-no-reason': 'Lost with no reason',
    reopened: 'Reopened', 'late-new': 'New but already late stage', 'past-next-step': 'Next step date has passed',
    'not-updated': 'Agreed but not in the CRM',
  };

  function money(p, cur) {
    const sym = { GBP: '£', EUR: '€', USD: '$', SGD: 'S$', AUD: 'A$', CAD: 'C$', HKD: 'HK$', NZD: 'NZ$', JPY: '¥' }[cur || 'GBP'];
    const v = roundHalfUp(p / 100);
    const s = Math.abs(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (v < 0 ? '-' : '') + (sym != null ? sym + s : s + ' ' + cur);
  }

  function runChecks(B, cmp, hist, w, settings, ctx) {
    const issues = [];
    const add = (code, sev, d, text, question) => {
      issues.push({ id: code + '@' + d.key, code, title: CHECKS[code], severity: sev, key: d.key, deal: d, owner: d.ownerName, text, question });
    };
    const date = B.date;
    const cur = ctx.base;
    const hasNext = B.mapping && B.mapping.nextStep != null;
    const hasActivity = B.mapping && B.mapping.lastActivity != null;
    const hasLoss = B.mapping && B.mapping.lossReason != null;
    const hasProbCol = B.mapping && B.mapping.prob != null;
    const pairOf = new Map();
    for (const p of cmp.pairs) if (p.b) pairOf.set(p.b, p);
    const open = B.deals.filter(d => d.status === 'open');
    const nearWindow = d => d.close && (inWindow(d, w) || daysBetween(date, d.close) <= 30);
    for (const d of open) {
      const p = pairOf.get(d) || {};
      const h = hist.get(d) || { pushes: 0 };
      const reasonsCommit = [];
      if (!d.close) add('no-close', 'high', d, 'No close date, so it is missing from every forecast.', 'When do you expect this to close?');
      else if (d.close < date) {
        const n = daysBetween(d.close, date);
        add('overdue', nearWindow(d) ? 'high' : 'medium', d, 'Close date ' + fmtDate(d.close) + ' passed ' + n + ' day' + (n === 1 ? '' : 's') + ' ago.', 'Is this still live, and what date will it really close?');
        reasonsCommit.push('its close date has passed');
      }
      if (d.amount == null || d.amount === 0) add('no-amount', 'medium', d, d.amount == null ? 'No amount, so it counts as nothing.' : 'Amount is zero.', 'What is it worth? A rough figure is better than none.');
      if (d.unpriced) add('unpriced', 'medium', d, 'Amount is in ' + d.cur + ' and no exchange rate is set, so it is left out of every total.', '');
      if (d.ownerName === 'No owner') add('no-owner', 'medium', d, 'Nobody owns this deal.', 'Who is looking after this one?');
      if (hasActivity) {
        const last = d.lastActivity || d.created;
        const n = last ? daysBetween(last, date) : null;
        if (n == null || n > settings.staleDays) {
          add('quiet', d.fc === 'commit' ? 'high' : 'medium', d, n == null ? 'No activity has ever been logged.' : 'Nothing logged for ' + n + ' days (last on ' + fmtDate(last) + ').', 'When did you last speak to them, and what is the next step?');
          reasonsCommit.push(n == null ? 'no activity logged' : 'nothing logged for ' + n + ' days');
        }
      }
      if (hasNext && !d.nextStep) add('no-next-step', d.prob >= settings.bestAt ? 'medium' : 'low', d, 'No next step recorded.', 'What is the next step, and when?');
      if (d.nextDate && d.nextDate < date) add('past-next-step', 'low', d, 'The next step was due on ' + fmtDate(d.nextDate) + '.', 'Did it happen? What is the next step now?');
      if (h.pushes >= 2) {
        add('pushed-again', h.pushes >= 3 ? 'high' : 'medium', d, 'Close date pushed ' + h.pushes + ' times' + (h.firstClose ? ', from ' + fmtDate(h.firstClose) + ' to ' + fmtDate(d.close) : '') + '.', 'What has changed with the buyer, and what would make this date hold?');
        reasonsCommit.push('pushed ' + h.pushes + ' times');
      }
      if (p.a && p.a.status === 'open' && p.a.stageOrder >= 0 && d.stageOrder >= 0) {
        const steps = d.stageOrder - p.a.stageOrder;
        if (steps < 0) add('backwards', 'medium', d, 'Moved back from ' + p.a.stageName + ' to ' + d.stageName + '.', 'What happened to move it back?');
        if (steps >= 2) add('jumped', 'low', d, 'Moved ' + steps + ' stages in one go, from ' + p.a.stageName + ' to ' + d.stageName + '.', 'Did it really skip the stages in between?');
      }
      if (h.stageSince) {
        const n = daysBetween(h.stageSince, date);
        if (n >= settings.stuckDays) add('stuck', 'medium', d, 'In ' + d.stageName + ' ' + (h.stageExact ? 'since ' : 'since at least ') + fmtDate(h.stageSince) + ' (' + n + ' days).', 'What is stopping it moving to the next stage?');
      }
      if (p.a && p.a.pence > 0 && d.pence > 0 && Math.abs(d.pence - p.a.pence) / p.a.pence >= 0.3) {
        add('big-change', 'medium', d, 'Value moved from ' + money(p.a.pence, cur) + ' to ' + money(d.pence, cur) + '.', 'What changed the value?');
      }
      if (hasProbCol && d.crmProb != null) {
        const sp = (ctx.stageBy[d.stageKey] || {}).prob;
        if (sp != null && Math.abs(d.crmProb - sp) >= 0.25) add('prob-mismatch', 'low', d, 'The CRM says ' + roundHalfUp(d.crmProb * 100) + '% but ' + d.stageName + ' usually means ' + roundHalfUp(sp * 100) + '%.', 'Which is right, the stage or the probability?');
      }
      if (d.close && daysBetween(date, d.close) > 365) add('far-out', 'low', d, 'Close date is ' + fmtDate(d.close) + ', over a year away.', 'Is this a real opportunity, or should it be parked?');
      if (d.fc === 'commit') {
        if (d.prob < settings.commitAt && d.fcSource === 'crm') reasonsCommit.push('its stage (' + d.stageName + ') is early for commit');
        if (reasonsCommit.length && inWindow(d, w)) add('commit-risk', 'high', d, 'In commit for ' + w.label + ', but ' + reasonsCommit.join(' and ') + '.', 'Is this really going to close in ' + w.label + '?');
      }
      if (!p.a && d.prob >= settings.bestAt && cmp.days != null && d.created && d.created >= addDays(date, -14)) add('late-new', 'low', d, 'Created on ' + fmtDate(d.created) + ' and already at ' + d.stageName + '.', 'Was this worked outside the CRM until now?');
      if (p.a && p.a.status !== 'open') add('reopened', 'low', d, 'Was ' + p.a.status + ' last time, now open again at ' + d.stageName + '.', 'Why was it reopened?');
    }
    // Possible duplicates among open deals: same company, very similar name.
    const seenAt = new Map(); // company -> open deals seen so far, in order
    for (const d of open) {
      const ak = normKey(d.account);
      const seen = seenAt.get(ak) || [];
      for (const e of seen) {
        if (similarity(e.name, d.name) >= 0.85) {
          add('duplicate', 'medium', d, 'Looks like the same deal as "' + e.name + '" (' + e.ownerName + ', ' + money(e.pence, cur) + ').', 'Are these the same opportunity? If so, merge them.');
          break;
        }
      }
      seen.push(d);
      seenAt.set(ak, seen);
    }
    for (const d of B.deals) {
      if (d.status === 'won' && d.close && d.close > date) add('won-future', 'low', d, 'Marked won but the close date is ' + fmtDate(d.close) + '.', 'Should the close date be the day it was won?');
    }
    if (hasLoss) for (const p of cmp.lost) if (!p.b.lossReason) add('lost-no-reason', 'low', p.b, 'Lost this week with no reason recorded.', 'Why was it lost? It helps the win and loss review.');
    for (const p of cmp.pairs) {
      if (p.a && !p.b && p.a.status === 'open') {
        const d = p.a;
        issues.push({ id: 'gone@' + d.key, code: 'gone', title: CHECKS.gone, severity: p.ain ? 'high' : 'medium', key: d.key, deal: d, owner: d.ownerName,
          text: 'Was open at ' + d.stageName + ' (' + money(d.pence, cur) + ') and is not in the latest export.', question: 'Was it deleted, merged or filtered out of the export?' });
      }
    }
    issues.sort((x, y) => SEVERITY[x.severity] - SEVERITY[y.severity] || y.deal.pence - x.deal.pence || cmpText(x.deal.name, y.deal.name) || cmpText(x.code, y.code));
    return issues;
  }

  /* ------------------------------------------------------------ forecast */

  function forecast(S, w, targets) {
    const owners = Object.create(null);
    const blank = () => ({ won: 0, commit: 0, best: 0, pipeline: 0, omitted: 0, weighted: 0, open: 0, openCount: 0, wonCount: 0, target: null });
    const get = o => (owners[o] = owners[o] || blank());
    for (const d of S.deals) {
      const o = get(d.ownerName);
      if (d.status === 'won' && (w.mode === 'all' || (d.close && d.close >= w.start && d.close <= w.end))) { o.won += d.pence; o.wonCount++; }
      if (inWindow(d, w)) {
        o.open += d.pence; o.openCount++;
        o[d.fc] += d.pence;
        if (d.fc !== 'omitted') o.weighted += roundHalfUp(d.pence * d.prob);
      }
    }
    const tKeys = Object.keys(targets || {});
    for (const t of tKeys) if (t !== '_team') get(t).target = targets[t];
    for (const name of Object.keys(owners)) {
      const o = owners[name];
      if (!o.open && !o.won && o.target == null) { delete owners[name]; continue; }
      finish(o);
    }
    const total = blank();
    for (const o of Object.values(owners)) for (const k of ['won', 'commit', 'best', 'pipeline', 'omitted', 'weighted', 'open', 'openCount', 'wonCount']) total[k] += o[k];
    const ownTargets = Object.values(owners).filter(o => o.target != null);
    total.target = targets && targets._team != null ? targets._team : ownTargets.length ? ownTargets.reduce((s, o) => s + o.target, 0) : null;
    finish(total);
    return { owners, total };
    function finish(o) {
      o.commitForecast = o.won + o.commit;
      o.bestForecast = o.won + o.commit + o.best;
      o.weightedForecast = o.won + o.weighted;
      if (o.target != null) {
        const tp = roundHalfUp(o.target * 100);
        o.targetPence = tp;
        o.gap = Math.max(0, tp - o.won);
        o.coverage = o.gap > 0 ? o.open / o.gap : null;
      }
    }
  }

  /* ------------------------------------------------------------ people */

  /*
   * Suggests which owner names are the same person written another way:
   * "P Natarajan" or "Priya N" or plain "Priya" for "Priya Natarajan", when only
   * one full name fits. Names the user asked to keep apart are left alone.
   */
  function ownerMerges(keys, display, keep) {
    const full = keys.filter(k => { const w = k.split(' '); return w.length >= 2 && w[0].length >= 2 && w[w.length - 1].length >= 2; });
    const out = [];
    for (const k of keys) {
      if (full.indexOf(k) >= 0 || (keep && keep.indexOf(k) >= 0)) continue;
      const w = k.split(' ');
      let hits = [], how = '';
      if (w.length === 2 && w[0].length === 1) {
        hits = full.filter(f => { const x = f.split(' '); return x[x.length - 1] === w[1] && x[0][0] === w[0]; }); how = 'initial and surname';
      } else if (w.length === 2 && w[1].length === 1) {
        hits = full.filter(f => { const x = f.split(' '); return x[0] === w[0] && x[x.length - 1][0] === w[1]; }); how = 'first name and initial';
      } else if (w.length === 1 && w[0].length >= 2) {
        hits = full.filter(f => f.split(' ')[0] === w[0]); how = 'first name only';
      }
      if (hits.length === 1) out.push({ key: k, from: display[k], to: display[hits[0]], toKey: hits[0], how });
    }
    return out;
  }

  /* ------------------------------------------------------------ agreed last time */

  /* A typed date that is a real day, as ISO: ISO first, then the usual UK forms (29/01/2027, 29 Jan 2027). */
  function validIso(v) {
    const t = String(v == null ? '' : v).trim();
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t);
    if (m) return isoOf(+m[1], +m[2], +m[3]);
    return t ? parseDate(t, 'dmy') : null;
  }

  /*
   * What the review agreed for each deal last time, checked against this week's
   * export: did the new close date, stage, amount and next step reach the CRM?
   * Only entries agreed before this export's date are checked.
   */
  function promises(B, agreed, ctx) {
    const out = [];
    const byKey = new Map();
    for (const d of B.deals) if (!byKey.has(d.key)) byKey.set(d.key, d);
    for (const key of Object.keys(agreed || {}).sort(cmpText)) {
      const ag = agreed[key];
      if (!ag || !ag.on || !B.date || ag.on >= B.date) continue;
      const d = byKey.get(key);
      const item = { key, on: ag.on, name: (d && d.name) || ag.name || key, owner: (d && d.ownerName) || ag.owner || 'No owner', deal: d || null, fields: [], status: '' };
      if (!d) { item.status = 'gone'; out.push(item); continue; }
      if (d.status !== 'open') { item.status = 'closed'; out.push(item); continue; }
      const close = validIso(ag.close);
      const amount = ag.amount == null || ag.amount === '' ? null : +ag.amount;
      if (close) item.fields.push({ field: 'close', want: close, now: d.close || '', done: d.close === close });
      if (ag.stage) item.fields.push({ field: 'stage', want: String(ag.stage), now: d.stageName, done: normKey(d.stageName) === normKey(ag.stage) });
      if (amount != null && isFinite(amount)) item.fields.push({ field: 'amount', want: amount, now: d.amount, done: d.amount != null && Math.abs(d.amount - amount) < 0.005 });
      if (ag.nextStep) {
        const now = normKey(d.nextStep), want = normKey(ag.nextStep);
        const changed = !!(ag.was && ag.was.nextStep != null && now !== normKey(ag.was.nextStep));
        item.fields.push({ field: 'nextStep', want: String(ag.nextStep), now: d.nextStep, done: !!now && (now.indexOf(want) >= 0 || changed) });
      }
      const done = item.fields.filter(f => f.done).length;
      item.status = !item.fields.length ? 'noted' : done === item.fields.length ? 'kept' : done ? 'partly' : 'not yet';
      out.push(item);
    }
    const rank = { 'not yet': 0, partly: 1, gone: 2, kept: 3, closed: 4, noted: 5 };
    out.sort((a, b) => rank[a.status] - rank[b.status] || cmpText(a.owner, b.owner) || cmpText(a.name, b.name));
    void ctx;
    return out;
  }
  const PROMISE_FIELD = { close: 'close date', stage: 'stage', amount: 'amount', nextStep: 'next step' };
  function promiseText(item, cur) {
    if (item.deal && item.deal.cur) cur = item.deal.cur;
    const miss = item.fields.filter(f => !f.done).map(f => {
      if (f.field === 'close') return 'close date ' + fmtDate(f.want) + ' (the CRM says ' + (f.now ? fmtDate(f.now) : 'no date') + ')';
      if (f.field === 'amount') return 'amount ' + money(roundHalfUp(f.want * 100), cur) + ' (the CRM says ' + (f.now == null ? 'none' : money(roundHalfUp(f.now * 100), cur)) + ')';
      if (f.field === 'stage') return 'stage ' + f.want + ' (the CRM says ' + f.now + ')';
      return 'next step "' + f.want + '"';
    });
    return 'Agreed on ' + fmtDate(item.on) + ': ' + miss.join('; ') + '.';
  }

  /* ------------------------------------------------------------ week by week */

  /*
   * Every pair of consecutive exports up to B, with the same window: the bridge
   * each week, and for each person how the deals they said would close by the
   * next export actually ended (closed, pushed, or left with a past date).
   */
  function weekByWeek(dated, upto, w, fuzzy) {
    const list = dated.filter(s => s.date && s.date <= upto);
    const weeks = [];
    const people = Object.create(null);
    const get = o => (people[o] = people[o] || { due: 0, dueValue: 0, closed: 0, won: 0, lost: 0, pushed: 0, overdue: 0, gone: 0 });
    for (let i = 1; i < list.length; i++) {
      const A = list[i - 1], B = list[i];
      if (A.date === B.date) continue;
      const c = compare(A, B, w, { fuzzy });
      const f = forecast(B, w, Object.create(null)).total;
      weeks.push({ from: A.date, to: B.date, bridge: c.bridge, counts: c.counts, won: f.won, commit: f.commit, best: f.best, weightedForecast: f.weightedForecast });
      for (const p of c.pairs) {
        const a = p.a, b = p.b;
        // Each promised date is counted once: in the week it fell due.
        if (!a || a.status !== 'open' || !a.close || a.close < A.date || a.close > B.date) continue;
        const o = get(a.ownerName);
        o.due++; o.dueValue += a.pence;
        if (!b) o.gone++;
        else if (b.status === 'won') { o.closed++; o.won++; }
        else if (b.status === 'lost') { o.closed++; o.lost++; }
        else if (b.close && b.close > a.close) o.pushed++;
        else o.overdue++;
      }
    }
    const names = Object.keys(people).sort(cmpText);
    const total = { due: 0, dueValue: 0, closed: 0, won: 0, lost: 0, pushed: 0, overdue: 0, gone: 0 };
    for (const n of names) for (const k of Object.keys(total)) total[k] += people[n][k];
    const rate = o => (o.due ? o.closed / o.due : null);
    return { weeks, people: names.map(n => Object.assign({ name: n, hitRate: rate(people[n]) }, people[n])), total: Object.assign({ hitRate: rate(total) }, total) };
  }

  /* ------------------------------------------------------------ whole analysis */

  function analyse(project) {
    const settings = Object.assign(defaultSettings(), project.settings || {});
    const tables = (project.files || []).map(f => (f.table && f.table.kind ? f.table : readTable(f)));
    const allSnaps = tables.filter(t => t.kind === 'snapshot' && t.deals.length);
    // Pipelines (HubSpot pipelines, Salesforce record types): every one unless the user picks some.
    const pipeCount = new Map();
    for (const s of allSnaps) for (const d of s.deals) if (d.pipeline) pipeCount.set(d.pipeline, (pipeCount.get(d.pipeline) || 0) + 1);
    const chosen = settings.pipelines && settings.pipelines.length ? settings.pipelines : null;
    const pipelines = [...pipeCount.keys()].sort(cmpText).map(n => ({ name: n, deals: pipeCount.get(n), on: !chosen || chosen.indexOf(n) >= 0 }));
    const pipes = chosen ? new Set(chosen) : null;
    const snaps = pipes ? allSnaps.map(s => Object.assign({}, s, { deals: s.deals.filter(d => !d.pipeline || pipes.has(d.pipeline)) })).filter(s => s.deals.length) : allSnaps;
    const targets = Object.assign(Object.create(null), settings.targets);
    for (const t of tables) if (t.kind === 'targets') for (const k of Object.keys(t.targets)) if (targets[k] == null) targets[k] = t.targets[k];
    const warnings = [];
    if (!allSnaps.length) return { ok: false, tables, warnings: ['Add at least one CRM export to start.'], settings };
    if (!snaps.length) return { ok: false, tables, warnings: ['No deals are left in the pipelines chosen. Tick at least one pipeline under Exports.'], settings, pipelines };
    // Base currency: the user's choice, else the most common one written in the files, else GBP.
    const curCount = Object.create(null);
    for (const s of snaps) for (const d of s.deals) if (d.currency) curCount[d.currency] = (curCount[d.currency] || 0) + 1;
    const base = settings.base || Object.keys(curCount).sort((a, b) => curCount[b] - curCount[a] || cmpText(a, b))[0] || 'GBP';
    const currencies = Object.keys(curCount).filter(c => c !== base).sort();
    const stages = buildStages(snaps, settings.stages);
    const stageBy = Object.create(null);
    let oi = 0;
    for (const s of stages) { s.openIndex = s.kind === 'open' ? oi++ : -1; stageBy[s.key] = s; }
    // Owners: one display name per person, however each file writes it.
    const ownerDisplay = Object.create(null), ownerAlias = Object.create(null);
    const sortedSnaps = snaps.slice().sort((a, b) => cmpText(a.date || '', b.date || '') || cmpText(a.name, b.name));
    for (const s of sortedSnaps) for (const d of s.deals) {
      const k = ownerKey(d.owner);
      if (k && !ownerDisplay[k] && !/@/.test(d.owner)) ownerDisplay[k] = d.owner;
    }
    for (const s of sortedSnaps) for (const d of s.deals) { const k = ownerKey(d.owner); if (k && !ownerDisplay[k]) ownerDisplay[k] = d.owner; }
    const keep = (settings.ownerKeep || []).map(ownerKey);
    const merges = ownerMerges(Object.keys(ownerDisplay).sort(cmpText), ownerDisplay, keep);
    for (const m of merges) ownerAlias[m.key] = m.to;
    for (const raw of Object.keys(settings.ownerAliases || {})) ownerAlias[ownerKey(raw)] = settings.ownerAliases[raw];
    const tgt = Object.create(null);
    for (const k of Object.keys(targets)) {
      if (k === '_team') { tgt._team = targets[k]; continue; }
      const ok = ownerKey(k);
      tgt[ownerAlias[ok] || ownerDisplay[ok] || k] = targets[k];
    }
    const ctx = { base, rates: settings.rates || {}, stageBy, ownerDisplay, ownerAlias, commitAt: settings.commitAt, bestAt: settings.bestAt };
    const resolved = sortedSnaps.map(s => Object.assign({}, s, { deals: resolveSnapshot(s, ctx) }));
    const undated = resolved.filter(s => !s.date);
    if (undated.length) warnings.push(undated.map(s => s.name).join(', ') + ': no date found. Set the date each export was taken.');
    const dated = resolved.filter(s => s.date);
    const byName = n => dated.find(s => s.name === n);
    let B = (settings.to && byName(settings.to)) || dated[dated.length - 1] || resolved[resolved.length - 1];
    let A = (settings.from && byName(settings.from)) || dated.filter(s => s !== B && (!B.date || s.date <= B.date)).pop() || null;
    if (A && B && A.date && B.date && A.date > B.date) { const t = A; A = B; B = t; }
    const sameDay = A && B && A.date === B.date;
    if (sameDay) warnings.push(A.name + ' and ' + B.name + ' have the same date. Check the dates, or the comparison shows no time passing.');
    const gap = A && B && A.date && B.date ? daysBetween(A.date, B.date) : 0;
    if (gap > 45) warnings.push(A.name + ' (' + fmtDate(A.date) + ') and ' + B.name + ' (' + fmtDate(B.date) + ') are ' + gap + ' days apart. If they are a week apart, check the dates each export was taken.');
    const w = windowFor(settings, B.date || new Date().toISOString().slice(0, 10));
    const empty = { deals: [], date: null, name: '' };
    const cmp = compare(A || empty, B, w, { fuzzy: settings.fuzzy });
    const hist = history(dated, B.date || '9999', settings.fuzzy);
    const histB = new Map();
    for (const d of B.deals) {
      const found = hist.get(d);
      histB.set(d, found || { pushes: d.pushCount || 0, stageSince: d.stageSince || (d.stageDays != null && B.date ? addDays(B.date, -d.stageDays) : null), stageExact: !!(d.stageSince || d.stageDays != null) });
    }
    const issues = runChecks(B, cmp, histB, w, settings, ctx);
    const kept = promises(B, project.agreed || {}, ctx);
    for (const it of kept) {
      if ((it.status === 'not yet' || it.status === 'partly') && it.deal) {
        issues.push({ id: 'not-updated@' + it.key, code: 'not-updated', title: CHECKS['not-updated'], severity: 'medium', key: it.key, deal: it.deal, owner: it.deal.ownerName,
          text: promiseText(it, base), question: 'Can the CRM be updated to match what was agreed?' });
      }
    }
    issues.sort((x, y) => SEVERITY[x.severity] - SEVERITY[y.severity] || y.deal.pence - x.deal.pence || cmpText(x.deal.name, y.deal.name) || cmpText(x.code, y.code));
    const weekly = weekByWeek(dated, B.date || '9999', w, settings.fuzzy);
    const fB = forecast(B, w, tgt);
    const fA = A ? forecast(A, w, tgt) : null;
    const unpriced = B.deals.filter(d => d.unpriced).length;
    if (unpriced) warnings.push(unpriced + ' deal' + (unpriced === 1 ? ' is' : 's are') + ' in another currency with no exchange rate, so ' + (unpriced === 1 ? 'it is' : 'they are') + ' left out of the totals.');
    const owners = [...new Set(B.deals.map(d => d.ownerName).concat(A ? A.deals.map(d => d.ownerName) : []))].sort(cmpText);
    return {
      ok: true, version: VERSION, tables, snapshots: resolved, A, B, window: w, base, currencies, stages, cmp, hist: histB,
      issues, forecastA: fA, forecastB: fB, warnings, owners, settings, targets: tgt, promises: kept, weekly, merges, pipelines,
    };
  }

  /* ------------------------------------------------------------ words */

  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }

  /* The one-sentence answer: what happened to the window's pipeline since last time. */
  function headline(r) {
    if (!r.ok || !r.A) return null;
    const b = r.cmp.bridge, cur = r.base;
    const outs = ['pushed', 'won', 'lost', 'gone', 'decreased'].map(f => ({ f, v: b[f] })).filter(x => x.v > 0).sort((x, y) => y.v - x.v);
    const ins = ['new', 'pulled', 'back', 'increased'].map(f => ({ f, v: b[f] })).filter(x => x.v > 0).sort((x, y) => y.v - x.v);
    const verb = { pushed: 'pushed out', won: 'won', lost: 'lost', gone: 'gone from the export or re-dated', decreased: 'cut from deal values', new: 'new', pulled: 'pulled in', back: 'back in', increased: 'added to deal values' };
    return {
      from: r.A.date, to: r.B.date, start: b.start, end: b.end, change: b.end - b.start,
      biggestOut: outs[0] ? { flow: outs[0].f, value: outs[0].v, words: verb[outs[0].f] } : null,
      biggestIn: ins[0] ? { flow: ins[0].f, value: ins[0].v, words: verb[ins[0].f] } : null,
      text: 'Since ' + weekday(r.A.date) + ' ' + fmtDate(r.A.date, false) + ', ' + r.window.label + ' pipeline went from ' + money(b.start, cur) + ' to ' + money(b.end, cur) +
        (outs[0] ? ': ' + money(outs[0].v, cur) + ' ' + verb[outs[0].f] : '') + (outs[1] ? ', ' + money(outs[1].v, cur) + ' ' + verb[outs[1].f] : '') +
        (ins[0] ? ' and ' + money(ins[0].v, cur) + ' ' + verb[ins[0].f] : '') + '.',
    };
  }

  /* ------------------------------------------------------------ exports */

  /* Pence as a plain decimal string, by integer arithmetic so every language agrees. */
  function pounds(p) {
    const a = Math.abs(p);
    return (p < 0 ? '-' : '') + Math.floor(a / 100) + '.' + String(a % 100).padStart(2, '0');
  }
  function ratio2(x) { return (roundHalfUp(x * 100) / 100).toFixed(2); }

  function movementsCSV(r) {
    const out = [['Deal', 'Company', 'Owner', 'Movement', 'Value before', 'Value after', 'Change to window pipeline', 'Stage before', 'Stage after', 'Close date before', 'Close date after', 'What happened', 'Matched by', 'Deal ID']];
    const order = FLOW_ORDER.concat(['kept', 'outside']);
    const rows = r.cmp.pairs.filter(p => p.flow !== 'outside' || (p.changes && p.changes.length) || !p.a || !p.b)
      .slice().sort((x, y) => order.indexOf(x.flow) - order.indexOf(y.flow) || Math.abs(y.delta) - Math.abs(x.delta) || cmpText((x.b || x.a).name, (y.b || y.a).name));
    for (const p of rows) {
      const d = p.b || p.a;
      out.push([d.name, d.account, p.owner, FLOW_LABEL[p.flow], p.a ? pounds(p.a.pence) : '', p.b ? pounds(p.b.pence) : '', pounds(p.delta),
        p.a ? p.a.stageName : '', p.b ? p.b.stageName : '', p.a ? p.a.close || '' : '', p.b ? p.b.close || '' : '', p.text || (p.changes.length ? 'Changed: ' + p.changes.join(', ') : ''), p.how, d.id || '']);
    }
    return toCSV(out);
  }
  function issuesCSV(r, review) {
    const out = [['Severity', 'Check', 'Deal', 'Company', 'Owner', 'Value', 'What we found', 'Question for the owner', 'Status', 'Deal ID']];
    for (const i of r.issues) out.push([i.severity, i.title, i.deal.name, i.deal.account, i.owner, pounds(i.deal.pence), i.text, i.question, (review && review[i.id]) || 'open', i.deal.id || '']);
    return toCSV(out);
  }
  function forecastCSV(r) {
    const f = r.forecastB;
    const out = [['Owner', 'Target', 'Won', 'Commit', 'Best case', 'Pipeline', 'Omitted from the forecast', 'Weighted open deals', 'Won plus commit', 'Won plus commit plus best case', 'Won plus weighted', 'Gap to target', 'Coverage of gap (open pipeline / gap)']];
    const line = (name, o) => [name, o.targetPence == null ? '' : pounds(o.targetPence), pounds(o.won), pounds(o.commit), pounds(o.best), pounds(o.pipeline), pounds(o.omitted), pounds(o.weighted),
      pounds(o.commitForecast), pounds(o.bestForecast), pounds(o.weightedForecast), o.gap == null ? '' : pounds(o.gap), o.coverage == null ? '' : ratio2(o.coverage)];
    for (const name of Object.keys(f.owners).sort(cmpText)) out.push(line(name, f.owners[name]));
    out.push(line('Total', f.total));
    return toCSV(out);
  }
  function dealsCSV(S) {
    const out = [['Deal ID', 'Deal', 'Company', 'Owner', 'Stage', 'Status', 'Amount', 'Currency', 'Value in base currency', 'Close date', 'Created', 'Last activity', 'Next step', 'Probability', 'Forecast category']];
    for (const d of S.deals) out.push([d.id, d.name, d.account, d.ownerName, d.stageName, d.status, d.amount == null ? '' : d.amount, d.cur, pounds(d.pence), d.close || '', d.created || '', d.lastActivity || '', d.nextStep, roundHalfUp(d.prob * 100) + '%', d.fc]);
    return toCSV(out);
  }

  /* What to talk about with one owner: their issues plus the moves that cost the window. */
  function ownerAgenda(r, owner, review) {
    const items = new Map();
    const push = (d, line, q, sev) => {
      const k = d.key;
      if (!items.has(k)) items.set(k, { deal: d, lines: [], questions: [], sev: 9 });
      const it = items.get(k);
      if (line && it.lines.indexOf(line) < 0) it.lines.push(line);
      if (q && it.questions.indexOf(q) < 0 && !(/next step/.test(q) && it.questions.some(x => /next step/.test(x)))) it.questions.push(q);
      it.sev = Math.min(it.sev, sev);
    };
    for (const p of r.cmp.pairs) {
      if (p.owner !== owner) continue;
      const d = p.b || p.a;
      if (p.flow === 'pushed') push(d, p.text + ' (out of ' + r.window.label + ').', 'What moved the date, and is ' + fmtDate(p.b.close) + ' realistic?', 0);
      if (p.flow === 'decreased') push(d, 'Value down from ' + money(p.a.pence, r.base) + ' to ' + money(p.b.pence, r.base) + '.', 'What changed the value?', 1);
      if (p.flow === 'lost') push(d, p.text + '.', '', 2);
      if (p.flow === 'won') push(d, 'Won: ' + money(p.b.pence, r.base) + '.', '', 3);
    }
    for (const i of r.issues) {
      if (i.owner !== owner) continue;
      const st = review && review[i.id];
      if (st) continue;
      push(i.deal, i.text, i.question, SEVERITY[i.severity]);
    }
    return [...items.values()].sort((a, b) => a.sev - b.sev || b.deal.pence - a.deal.pence || cmpText(a.deal.name, b.deal.name));
  }

  function ownerMessage(r, owner, review) {
    const items = ownerAgenda(r, owner, review);
    const f = r.forecastB.owners[owner];
    const first = owner.split(' ')[0];
    const lines = ['Hi ' + first + ',', '', 'Ahead of the pipeline review, a few deals to look at from the ' + fmtDate(r.B.date) + ' export.'];
    if (f) {
      lines.push('');
      lines.push(r.window.label + ' so far: ' + money(f.won, r.base) + ' won, ' + money(f.commit, r.base) + ' in commit, ' + money(f.best, r.base) + ' best case' +
        (f.target != null ? ', against a target of ' + money(f.targetPence, r.base) : '') + '.');
    }
    if (!items.length) { lines.push('', 'Nothing to chase this week. Thank you.'); return lines.join('\n'); }
    lines.push('');
    items.forEach((it, n) => {
      const d = it.deal;
      lines.push((n + 1) + '. ' + d.name + ' (' + money(d.pence, r.base) + ', ' + d.stageName + (d.close ? ', closing ' + fmtDate(d.close) : '') + ')');
      for (const l of it.lines) lines.push('   ' + l);
      for (const q of it.questions) lines.push('   > ' + q);
    });
    lines.push('', 'If the CRM is out of date on any of these, could you update it before the meeting?', '', 'Thanks');
    return lines.join('\n');
  }

  function encodeHeaderUtf8(s) {
    return /^[\x20-\x7e]*$/.test(s) ? s : '=?UTF-8?B?' + b64(utf8Bytes(s)) + '?=';
  }
  function utf8Bytes(s) {
    return typeof TextEncoder !== 'undefined' ? new TextEncoder().encode(s) : Buffer.from(s, 'utf-8');
  }
  function b64(bytes) {
    const tbl = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    let out = '';
    for (let i = 0; i < bytes.length; i += 3) {
      const n = (bytes[i] << 16) | ((bytes[i + 1] || 0) << 8) | (bytes[i + 2] || 0);
      out += tbl[(n >> 18) & 63] + tbl[(n >> 12) & 63] + (i + 1 < bytes.length ? tbl[(n >> 6) & 63] : '=') + (i + 2 < bytes.length ? tbl[n & 63] : '=');
    }
    return out;
  }
  /* An unsent email draft (.eml) Outlook and Apple Mail open ready to send. */
  function emlDraft(to, subject, body) {
    const b = b64(utf8Bytes(body.replace(/\n/g, '\r\n'))).replace(/(.{76})/g, '$1\r\n');
    return ['X-Unsent: 1', 'To: ' + (to || ''), 'Subject: ' + encodeHeaderUtf8(subject), 'MIME-Version: 1.0',
      'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: base64', '', b, ''].join('\r\n');
  }

  function summaryMarkdown(r, review) {
    const b = r.cmp.bridge, cur = r.base, f = r.forecastB.total;
    const L = [];
    L.push('*Pipeline review: ' + r.window.label + ', ' + fmtDate(r.A ? r.A.date : r.B.date) + ' to ' + fmtDate(r.B.date) + '*');
    L.push('');
    const h = headline(r);
    if (h) L.push(h.text);
    L.push('');
    L.push('*What moved*');
    L.push('- Start: ' + money(b.start, cur));
    for (const k of FLOW_ORDER) if (b[k]) L.push('- ' + FLOW_LABEL[k] + ': ' + (FLOW_SIGN[k] > 0 ? '+' : '-') + money(b[k], cur) + ' (' + plural(r.cmp.counts[k], 'deal') + ')');
    L.push('- End: ' + money(b.end, cur));
    L.push('');
    L.push('*Forecast*');
    L.push('- Won so far: ' + money(f.won, cur));
    L.push('- Won plus commit: ' + money(f.commitForecast, cur));
    L.push('- Won plus commit plus best case: ' + money(f.bestForecast, cur));
    L.push('- Weighted: ' + money(f.weightedForecast, cur));
    if (f.target != null) L.push('- Target: ' + money(f.targetPence, cur) + ', gap ' + money(f.gap, cur) + (f.coverage != null ? ', open pipeline covers it ' + (roundHalfUp(f.coverage * 10) / 10).toFixed(1) + ' times' : ''));
    const open = r.issues.filter(i => !(review && review[i.id]));
    const high = open.filter(i => i.severity === 'high');
    L.push('');
    L.push('*To sort out*: ' + plural(open.length, 'check') + ' open, ' + high.length + ' high');
    const shown = new Set();
    for (const i of high) {
      if (shown.has(i.key) || shown.size >= 8) continue;
      shown.add(i.key);
      L.push('- ' + i.deal.name + ' (' + i.owner + '): ' + i.text);
    }
    return L.join('\n') + '\n';
  }

  /* A file to bring agreed changes back into the CRM, using the export's own column names. */
  /* An ISO date written the way an export writes its dates: ISO, day first or month first. */
  function exportDate(iso, style) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    if (!m || !style || style === 'iso') return iso;
    return style === 'mdy' ? m[2] + '/' + m[3] + '/' + m[1] : m[3] + '/' + m[2] + '/' + m[1];
  }
  function crmUpdateCSV(r, agreed) {
    const B = r.B;
    const hdr = f => (B.mapping[f] != null ? B.headers[B.mapping[f]] : FIELD_LABEL[f]);
    const fields = ['close', 'stage', 'amount', 'nextStep'];
    const current = d => agreed[d.key] && !(agreed[d.key].on && B.date && agreed[d.key].on < B.date);
    const used = fields.filter(f => B.deals.some(d => current(d) && agreed[d.key][f] != null && agreed[d.key][f] !== ''));
    const idCol = B.mapping.id != null ? hdr('id') : null;
    const head = (idCol ? [idCol] : []).concat([hdr('name')]).concat(used.map(hdr)).concat(['Note from review']);
    const out = [head];
    for (const d of B.deals) {
      const a = agreed[d.key];
      if (!a || (a.on && B.date && a.on < B.date)) continue;
      const any = used.some(f => a[f] != null && a[f] !== '') || a.note;
      if (!any) continue;
      out.push((idCol ? [d.id] : []).concat([d.name]).concat(used.map(f => (a[f] == null ? '' : f === 'close' ? exportDate(validIso(a[f]) || String(a[f]), B.dateStyle) : String(a[f])))).concat([a.note || '']));
    }
    return { csv: toCSV(out), rows: out.length - 1 };
  }

  /*
   * A calendar (.ics) of the dates to watch: every open commit and best-case
   * deal in the window on its close date (or the date agreed in the review),
   * as all-day events with the owner and value in the title.
   */
  function icsEscape(t) { return String(t).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n'); }
  /* Folds a calendar line at 75 bytes of UTF-8, never inside a character (RFC 5545). */
  function icsFold(line) {
    const out = [];
    let cur = '', bytes = 0;
    for (const ch of line) {
      const cp = ch.codePointAt(0);
      const n = cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
      if (bytes + n > 75) { out.push(cur); cur = ' '; bytes = 1; }
      cur += ch; bytes += n;
    }
    out.push(cur);
    return out.join('\r\n');
  }
  /* A short fingerprint of a deal key (32-bit FNV-1a over UTF-16 units), so similar keys get different event IDs. */
  function fnv1a(t) {
    let h = 0x811c9dc5;
    for (let i = 0; i < t.length; i++) { h ^= t.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return h.toString(16).padStart(8, '0');
  }
  function followUpsICS(r, agreed, stamp) {
    const B = r.B, w = r.window;
    const L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//What moved//Pipeline review//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', icsFold('X-WR-CALNAME:' + icsEscape('Dates to watch, ' + w.label))];
    let n = 0;
    for (const d of B.deals) {
      if (d.status !== 'open') continue;
      const ag = (agreed || {})[d.key];
      const agClose = ag ? validIso(ag.close) : null;
      const date = agClose || d.close;
      if (!date || !(d.fc === 'commit' || d.fc === 'best' || agClose)) continue;
      if (B.date && date < B.date) continue; // already past: the deal checks cover it
      if (w.mode !== 'all' && (date < w.start || date > w.end) && !agClose) continue;
      const day = date.replace(/-/g, ''), next = addDays(date, 1).replace(/-/g, '');
      L.push('BEGIN:VEVENT', 'UID:' + d.key.replace(/[^A-Za-z0-9]+/g, '-').slice(0, 40) + '-' + fnv1a(d.key) + '@what-moved', 'DTSTAMP:' + (stamp || '20260101T000000Z'),
        'DTSTART;VALUE=DATE:' + day, 'DTEND;VALUE=DATE:' + next,
        icsFold('SUMMARY:' + icsEscape('Due to close: ' + d.name + ' (' + d.ownerName + ', ' + money(d.pence, r.base) + ')')),
        icsFold('DESCRIPTION:' + icsEscape(d.stageName + ', ' + (d.fc === 'commit' ? 'commit' : d.fc === 'best' ? 'best case' : 'agreed in review') + (agClose ? '. Date agreed in the review on ' + fmtDate(validIso(ag.on) || B.date) + '.' : '.') + (d.nextStep ? ' Next step: ' + d.nextStep : ''))),
        'TRANSP:TRANSPARENT', 'END:VEVENT');
      n++;
    }
    L.push('END:VCALENDAR');
    return { ics: L.join('\r\n') + '\r\n', events: n };
  }

  function projectJSON(project) {
    return JSON.stringify({
      app: 'what-moved', version: VERSION, saved: project.saved || null,
      files: (project.files || []).map(f => ({ name: f.name, text: f.text != null ? f.text : undefined, rows: f.text == null ? f.rows : undefined, date: f.date || undefined, lastModified: f.lastModified || undefined, mapping: f.mapping || undefined, order: f.order || undefined })),
      settings: project.settings || {}, review: project.review || {}, reviewDate: project.reviewDate || undefined, agreed: project.agreed || {},
    });
  }
  function readProject(text) {
    let p;
    try { p = JSON.parse(text); } catch (e) { throw new Error('This file is not a What moved project (it is not valid JSON).'); }
    if (!p || p.app !== 'what-moved') throw new Error('This file is not a What moved project.');
    if (!Array.isArray(p.files)) throw new Error('The project has no files in it.');
    return { files: p.files, settings: p.settings || {}, review: p.review || {}, reviewDate: p.reviewDate || undefined, agreed: p.agreed || {} };
  }

  /* A stage-probability file written by the Python companion's history command. */
  function readRatesFile(text) {
    let p;
    try { p = JSON.parse(text); } catch (e) { return null; }
    if (!p || p.app !== 'what-moved' || p.kind !== 'stage-rates' || !Array.isArray(p.stages)) return null;
    return p.stages.filter(s => s && s.name && typeof s.winRate === 'number').map(s => ({ name: s.name, prob: Math.max(0, Math.min(1, s.winRate)), deals: s.deals || 0 }));
  }

  const TEMPLATE = toCSV([
    ['Deal ID', 'Deal name', 'Company', 'Owner', 'Stage', 'Amount', 'Currency', 'Close date', 'Created', 'Last activity', 'Next step', 'Forecast category'],
    ['D-1001', 'Example Ltd - annual licence', 'Example Ltd', 'Your Name', 'Proposal', '12500', 'GBP', '19/12/2026', '02/10/2026', '03/12/2026', 'Send revised quote', ''],
    ['D-1002', 'Sample Co - training day', 'Sample Co', 'Your Name', 'Closed won', '4000', 'GBP', '01/12/2026', '15/09/2026', '01/12/2026', '', ''],
  ]);
  const TARGETS_TEMPLATE = toCSV([['Owner', 'Target'], ['Your Name', '50000']]);

  return {
    VERSION, clean, normHeader, normKey, similarity, parseCSV, sniffDelimiter, toCSV, readXlsx, unzip, parseDate, guessDateOrder,
    daysBetween, addDays, fmtDate, weekday, parseAmount, detectDecimalComma, parseProb, mapColumns, detectLayout, findHeader,
    readTable, snapshotDateFromName, ownerKey, buildStages, stageKind, statusFromRaw, defaultSettings, quarterOf, windowFor,
    resolveSnapshot, matchDeals, compare, history, runChecks, forecast, analyse, headline, money, pounds, plural,
    movementsCSV, issuesCSV, forecastCSV, dealsCSV, ownerAgenda, ownerMessage, emlDraft, summaryMarkdown, crmUpdateCSV,
    projectJSON, readProject, readRatesFile, promises, promiseText, weekByWeek, ownerMerges, followUpsICS, stageKeyOf, validIso, fnv1a, icsFold, exportDate, FIELDS, FIELD_ORDER, FIELD_LABEL, FLOW_ORDER, FLOW_LABEL, FLOW_SIGN, CHECKS,
    TEMPLATE, TARGETS_TEMPLATE, roundHalfUp, inWindow,
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = WM;
/* MODEL END */
