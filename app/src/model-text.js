/* ---------- Text, validators and finders ---------- */

const VERSION = 1;

// Character widths of Helvetica in thousandths of an em (Adobe's published
// metrics for the standard 14 fonts), used to share a run of text's measured
// width out between its letters.
const HELV = (() => {
  const w = {};
  const s = ' !"#$%&\'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~';
  const v = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015,
    667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
    278, 278, 278, 469, 556, 333,
    556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
    334, 260, 334, 584];
  for (let i = 0; i < s.length; i++) w[s[i]] = v[i];
  return w;
})();

function charWidth(ch) {
  if (HELV[ch] != null) return HELV[ch];
  if (/\s/.test(ch)) return 278;
  if (ch === '£' || ch === '€') return 556;
  if (/[A-ZÀ-Þ]/.test(ch)) return 667;
  return 556;
}

function digitsOnly(s) { return String(s).replace(/\D+/g, ''); }

function luhnValid(num) {
  const d = digitsOnly(num);
  if (d.length < 12 || d.length > 19) return false;
  let sum = 0;
  for (let i = 0; i < d.length; i++) {
    let n = d.charCodeAt(d.length - 1 - i) - 48;
    if (i % 2 === 1) { n *= 2; if (n > 9) n -= 9; }
    sum += n;
  }
  return sum % 10 === 0;
}

const IBAN_LENGTHS = { AD: 24, AT: 20, BE: 16, BG: 22, CH: 21, CY: 28, CZ: 24, DE: 22, DK: 18, EE: 20, ES: 24, FI: 18, FR: 27, GB: 22, GI: 23, GR: 27, HR: 21, HU: 28, IE: 22, IS: 26, IT: 27, LI: 21, LT: 20, LU: 20, LV: 21, MC: 27, MT: 31, NL: 18, NO: 15, PL: 28, PT: 25, RO: 24, SE: 24, SI: 19, SK: 24, SM: 27 };

function ibanValid(raw) {
  const s = String(raw).replace(/\s+/g, '').toUpperCase();
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]+$/.test(s)) return false;
  const want = IBAN_LENGTHS[s.slice(0, 2)];
  if (want ? s.length !== want : (s.length < 15 || s.length > 34)) return false;
  const moved = s.slice(4) + s.slice(0, 4);
  let rem = 0;
  for (const ch of moved) {
    const v = /[A-Z]/.test(ch) ? String(ch.charCodeAt(0) - 55) : ch;
    for (const dch of v) rem = (rem * 10 + (dch.charCodeAt(0) - 48)) % 97;
  }
  return rem === 1;
}

function nhsValid(raw) {
  const d = digitsOnly(raw);
  if (d.length !== 10) return false;
  let sum = 0;
  for (let i = 0; i < 9; i++) sum += (d.charCodeAt(i) - 48) * (10 - i);
  let check = 11 - (sum % 11);
  if (check === 11) check = 0;
  if (check === 10) return false;
  return check === d.charCodeAt(9) - 48;
}

function niValid(raw) {
  const s = String(raw).replace(/\s+/g, '').toUpperCase();
  if (!/^[A-Z]{2}\d{6}[A-D]$/.test(s)) return false;
  const a = s[0], b = s[1];
  if ('DFIQUV'.includes(a) || 'DFIOQUV'.includes(b)) return false;
  if (['BG', 'GB', 'KN', 'NK', 'NT', 'TN', 'ZZ'].includes(s.slice(0, 2))) return false;
  return true;
}

const MONTHS = 'jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december';
const DATE_SRC = '(?:\\d{1,2}[\\/.\\-]\\d{1,2}[\\/.\\-]\\d{2,4}|\\d{4}-\\d{2}-\\d{2}|\\d{1,2}(?:st|nd|rd|th)?\\s+(?:' + MONTHS + ')\\.?,?\\s+\\d{2,4}|(?:' + MONTHS + ')\\.?\\s+\\d{1,2}(?:st|nd|rd|th)?,?\\s+\\d{4})';

// Each kind of detail the finders can look for. `on` is the default for a new
// document; the purposes below switch kinds on and off for a particular job.
const KINDS = [
  { id: 'word', label: 'Your own words to hide', short: 'Your words', reason: 'Listed' },
  { id: 'covered', label: 'Already blacked out, but still in the file', short: 'Under a box', reason: 'Covered' },
  { id: 'txn', label: 'What payments on a statement were for', short: 'Payment description', reason: 'Payment' },
  { id: 'email', label: 'Email addresses', short: 'Email', reason: 'Email' },
  { id: 'iban', label: 'IBANs (checked with the bank formula)', short: 'IBAN', reason: 'IBAN' },
  { id: 'card', label: 'Card numbers (checked with the card formula)', short: 'Card number', reason: 'Card' },
  { id: 'cardend', label: 'Last four digits of a card or account', short: 'Ending digits', reason: 'Card' },
  { id: 'sortcode', label: 'Sort codes', short: 'Sort code', reason: 'Bank' },
  { id: 'account', label: 'Bank account numbers', short: 'Account number', reason: 'Bank' },
  { id: 'ni', label: 'National Insurance numbers', short: 'NI number', reason: 'NI' },
  { id: 'nhs', label: 'NHS numbers (checked with the NHS formula)', short: 'NHS number', reason: 'NHS' },
  { id: 'dob', label: 'Dates of birth', short: 'Date of birth', reason: 'DOB' },
  { id: 'phone', label: 'Phone numbers', short: 'Phone', reason: 'Phone' },
  { id: 'ref', label: 'Numbers with a label (customer, policy, employee, student, passport...)', short: 'Reference', reason: 'Ref' },
  { id: 'postcode', label: 'Postcodes', short: 'Postcode', reason: 'Address' },
  { id: 'address', label: 'Address lines above a postcode', short: 'Address', reason: 'Address' },
  { id: 'name', label: 'Names after Mr, Ms, Dr, Dear or Name:', short: 'Name', reason: 'Name' },
  { id: 'money', label: 'Amounts of money', short: 'Amount', reason: 'Amount' },
  { id: 'date', label: 'Every date', short: 'Date', reason: 'Date' },
  { id: 'url', label: 'Web addresses', short: 'Link', reason: 'Link' },
  { id: 'ip', label: 'IP addresses', short: 'IP address', reason: 'IP' }
];
const KIND_BY_ID = Object.assign(Object.create(null), Object.fromEntries(KINDS.map(k => [k.id, k])));
const PRIORITY = KINDS.map(k => k.id);

// What the document is for decides what must stay readable. A letting agent
// needs your name and address to match the tenancy; a public post needs none.
const PURPOSES = [
  {
    id: 'landlord', label: 'Proof of income, funds or address (a landlord, letting agent or visa office)',
    short: 'Proof for a landlord or agent',
    kinds: ['word', 'email', 'iban', 'card', 'cardend', 'sortcode', 'account', 'ni', 'nhs', 'dob', 'phone', 'ref'],
    statement: 'spending',
    note: 'Your name, address, dates and amounts stay readable, because that is what they are checking. Account numbers and what you spent money on are hidden.'
  },
  {
    id: 'official', label: 'One detail for an employer, university or council',
    short: 'For an employer or university',
    kinds: ['word', 'email', 'iban', 'card', 'cardend', 'sortcode', 'account', 'nhs', 'dob', 'phone', 'ref'],
    statement: 'all',
    note: 'Keeps your name and NI number readable for payroll and admissions checks; hides bank details and every transaction description.'
  },
  {
    id: 'public', label: 'Sharing with people you do not know (a forum, a group chat, a complaint)',
    short: 'Sharing widely',
    kinds: ['word', 'email', 'iban', 'card', 'cardend', 'sortcode', 'account', 'ni', 'nhs', 'dob', 'phone', 'ref', 'postcode', 'address', 'name', 'url', 'ip'],
    statement: 'all',
    note: 'Hides everything that could identify you or anyone named, including addresses and names.'
  },
  {
    id: 'anonymise', label: 'Anonymising for coursework, a case study or research',
    short: 'Anonymising',
    kinds: ['word', 'email', 'iban', 'card', 'cardend', 'sortcode', 'account', 'ni', 'nhs', 'dob', 'phone', 'ref', 'postcode', 'address', 'name', 'date', 'url', 'ip'],
    statement: 'none',
    note: 'Hides people, places, contact details and dates so a reader cannot work out who is involved.'
  }
];
const PURPOSE_BY_ID = Object.assign(Object.create(null), Object.fromEntries(PURPOSES.map(p => [p.id, p])));

function kindsForPurpose(id) {
  const p = PURPOSE_BY_ID[id] || PURPOSES[0];
  const on = {};
  for (const k of KINDS) on[k.id] = p.kinds.includes(k.id);
  return on;
}

function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

function before(text, i, n) { return text.slice(Math.max(0, i - n), i); }
function after(text, i, n) { return text.slice(i, Math.min(text.length, i + n)); }

function trimMatch(text, start, end) {
  while (end > start && /[\s,.;:)\-]/.test(text[end - 1])) end--;
  while (start < end && /[\s(]/.test(text[start])) start++;
  return [start, end];
}

function allMatches(re, text, fn) {
  re.lastIndex = 0;
  let m;
  while ((m = re.exec(text))) {
    fn(m);
    if (m[0].length === 0) re.lastIndex++;
  }
}

// Ways a listed name might appear: "Mira Okafor", "Okafor, Mira", "M. Okafor",
// "M Okafor", "MIRA OKAFOR", and the surname or first name on its own.
function wordVariants(entry) {
  const e = String(entry || '').trim().replace(/\s+/g, ' ');
  if (!e) return [];
  const out = [{ text: e, whole: true }];
  const parts = e.split(' ');
  const looksLikeName = parts.length >= 2 && parts.length <= 3 && parts.every(p => /^[A-Z][a-z'’\-]+$/.test(p));
  if (looksLikeName) {
    const first = parts[0], last = parts[parts.length - 1];
    out.push({ text: last + ', ' + first, whole: true });
    out.push({ text: first[0] + '. ' + last, whole: true });
    out.push({ text: first[0] + ' ' + last, whole: true });
    out.push({ text: first[0] + '.' + last, whole: true });
  }
  return out;
}

function findWords(text, words, keep) {
  const out = [];
  for (const entry of words || []) {
    for (const v of wordVariants(entry)) {
      const src = v.text.split(' ').map(escapeRe).join('[\\s\\u00a0]+');
      const re = new RegExp((v.whole ? '(?<![A-Za-z0-9])' : '') + src + (v.whole ? "(?![A-Za-z0-9])" : ''), v.caseSensitive ? 'g' : 'gi');
      allMatches(re, text, m => {
        out.push({ kind: 'word', start: m.index, end: m.index + m[0].length, why: v.part ? 'The ' + v.part + ' of "' + entry + '"' : (v.text === entry ? 'On your list' : 'Another way of writing "' + entry + '"') });
      });
    }
  }
  return out;
}

function findEmails(text) {
  const out = [];
  allMatches(/[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}/g, text, m => {
    out.push({ kind: 'email', start: m.index, end: m.index + m[0].length, why: 'An email address' });
  });
  return out;
}

function findPhones(text) {
  const out = [];
  allMatches(/(?<![\d+\w])(?:(?:\+|00)44[\s\-]?(?:\(0\)[\s\-]?)?|\(?0)(?:\d[\s\-)]?){8,10}\d(?![\d])/g, text, m => {
    let [s, e] = trimMatch(text, m.index, m.index + m[0].length);
    const raw = text.slice(s, e);
    let d = digitsOnly(raw);
    if (d.startsWith('0044')) d = d.slice(4); else if (d.startsWith('44') && /^\s*(\+|00)/.test(raw)) d = d.slice(2);
    if (d.startsWith('0')) d = d.slice(1);
    if (d.length < 9 || d.length > 10) return;
    if (!/^[1237]/.test(d)) return;
    if (/[\n]/.test(raw)) return;
    out.push({ kind: 'phone', start: s, end: e, why: 'A UK phone number' });
  });
  allMatches(/(?<![\d\w+])\+(?!44)[1-9]\d{0,2}(?:[\s\-]?\(?\d{1,4}\)?){2,5}(?![\d])/g, text, m => {
    const d = digitsOnly(m[0]);
    if (d.length < 8 || d.length > 15 || /\n/.test(m[0])) return;
    out.push({ kind: 'phone', start: m.index, end: m.index + m[0].length, why: 'An international phone number' });
  });
  return out;
}

const POSTCODE_RE = /(?<![A-Za-z0-9])(?:GIR ?0AA|[A-PR-UWYZ](?:[A-HK-Y]?\d[A-Z\d]?|\d[A-HJKPSTUW]?) ?\d[ABD-HJLNP-UW-Z]{2})(?![A-Za-z0-9])/g;

function findPostcodes(text) {
  const out = [];
  allMatches(POSTCODE_RE, text, m => out.push({ kind: 'postcode', start: m.index, end: m.index + m[0].length, why: 'A UK postcode' }));
  return out;
}

// The longest end part of some text that reads as an address line, so
// "She lives at 14 Larch Row, Hove" gives "14 Larch Row, Hove".
function addressTail(t) {
  const words = [];
  allMatches(/\S+/g, t, m => words.push(m.index));
  for (const k of words) {
    const cand = t.slice(k).replace(/,?\s*$/, '');
    if (cand && looksLikeAddressLine(cand)) return t.slice(k);
  }
  return '';
}

function lineBounds(text, i) {
  const s = text.lastIndexOf('\n', i - 1) + 1;
  let e = text.indexOf('\n', i);
  if (e < 0) e = text.length;
  return [s, e];
}

function looksLikeAddressLine(line) {
  const t = line.trim();
  if (!t || t.length > 48) return false;
  if (/[@:]|£|\d+\.\d{2}/.test(t)) return false;
  if (/^(dear|to|from|re|date|page|statement|account|sort|tel|phone|email)\b/i.test(t)) return false;
  if (/^\d+[a-z]?\s+\S/i.test(t) || /^(flat|apartment|apt|unit|room)\s/i.test(t)) return true;
  const words = t.replace(/,/g, ' ').split(/\s+/).filter(Boolean);
  if (words.length > 6) return false;
  return words.every(w => /^[A-Z][A-Za-z'’\-]*$|^[A-Z]{2,}$|^&$|^(?:upon|on|the|of|in|by|under)$/.test(w));
}

// An address is usually the lines just above a postcode, or the part of the
// same line before it ("14 Larch Row, Brighton BN1 4QT").
function findAddresses(text, page) {
  if (page && page.lines && page.boxes) return findAddressesOnPage(text, page);
  const out = [];
  allMatches(POSTCODE_RE, text, m => {
    const [ls, le] = lineBounds(text, m.index);
    const tail = addressTail(text.slice(ls, m.index));
    if (/\S/.test(tail)) {
      const s = m.index - tail.length;
      out.push({ kind: 'address', start: s, end: m.index + m[0].length, why: 'The address with this postcode' });
    } else {
      out.push({ kind: 'address', start: m.index, end: m.index + m[0].length, why: 'The postcode of an address' });
    }
    let cur = ls;
    for (let k = 0; k < 4 && cur > 0; k++) {
      const [ps, pe] = lineBounds(text, cur - 1);
      const line = text.slice(ps, pe);
      if (!looksLikeAddressLine(line)) break;
      if (/^(mr|mrs|ms|miss|mx|dr|prof)\b/i.test(line.trim())) break;
      const off = line.length - line.trimStart().length;
      const [a, b] = trimMatch(text, ps + off, pe);
      if (b > a) out.push({ kind: 'address', start: a, end: b, why: 'A line of the address above ' + m[0] });
      cur = ps;
    }
    void le;
  });
  return out;
}

// On a laid-out page the lines of an address sit directly above the postcode,
// starting at the same left edge, even when another block shares those lines.
function findAddressesOnPage(text, page) {
  const out = [];
  const chunksOf = L => {
    const t = text.slice(L.start, L.end);
    const res = [];
    allMatches(/\S+(?: {1,2}\S+)*/g, t, m => {
      const s = L.start + m.index;
      let x = null;
      for (let i = s; i < s + m[0].length && x == null; i++) if (page.boxes[i]) x = page.boxes[i][0];
      res.push({ s, e: s + m[0].length, t: m[0], x });
    });
    return res;
  };
  allMatches(POSTCODE_RE, text, m => {
    const li = page.lines.findIndex(L => m.index >= L.start && m.index < L.end);
    if (li < 0) return;
    const chunk = chunksOf(page.lines[li]).find(c => m.index >= c.s && m.index < c.e);
    if (!chunk || chunk.x == null) return;
    const tail = addressTail(text.slice(chunk.s, m.index));
    if (/\S/.test(tail)) out.push({ kind: 'address', start: m.index - tail.length, end: m.index + m[0].length, why: 'The address with this postcode' });
    else out.push({ kind: 'address', start: m.index, end: m.index + m[0].length, why: 'The postcode of an address' });
    let y = page.lines[li].y, size = page.lines[li].size || 10, x0 = chunk.x;
    for (let step = 0; step < 4; step++) {
      let best = null;
      for (let k = li - 1; k >= 0; k--) {
        const L = page.lines[k];
        if (L.y <= y) continue;
        if (L.y - y > size * 2.3) break;
        const c = chunksOf(L).find(c => c.x != null && Math.abs(c.x - x0) < Math.max(4, size * 0.6));
        if (c) { best = { c, L }; break; }
      }
      if (!best || !looksLikeAddressLine(best.c.t) || /^(mr|mrs|ms|miss|mx|dr|prof)\b/i.test(best.c.t.trim())) break;
      out.push({ kind: 'address', start: best.c.s, end: best.c.e, why: 'A line of the address above ' + m[0] });
      y = best.L.y;
    }
  });
  return out;
}

function findSortCodes(text) {
  const out = [];
  allMatches(/(?<![\d\-\/.])\d{2}[\- ]\d{2}[\- ]\d{2}(?![\d\-\/.])/g, text, m => {
    const pre = before(text, m.index, 36);
    const post = after(text, m.index + m[0].length, 40);
    if (/sort\s*code|s\/c\b|\bsort\b/i.test(pre) || /^\D{0,25}\b\d{8}\b/.test(post)) {
      out.push({ kind: 'sortcode', start: m.index, end: m.index + m[0].length, why: /sort/i.test(pre) ? 'Labelled as a sort code' : 'Six digits followed by an account number' });
    }
  });
  allMatches(/(sort\s*code|s\/c)\s*(?:no\.?|number)?\s*[:#]?\s*(\d{6})(?!\d)/gi, text, m => {
    const s = m.index + m[0].length - 6;
    out.push({ kind: 'sortcode', start: s, end: s + 6, why: 'Labelled as a sort code' });
  });
  return out;
}

function findAccounts(text) {
  const out = [];
  allMatches(/(?<![\d\-\/.,£])(\d{8}|\d{4} \d{4})(?![\d\/]|[.,]\d)/g, text, m => {
    const pre = before(text, m.index, 44);
    const nearLabel = /(account|acc(?:t)?\.?\s*(?:no|number)|a\/c)\b[^\n]{0,30}$/i.test(pre);
    const afterSort = /\d{2}[\- ]\d{2}[\- ]\d{2}\D{0,22}$/.test(pre);
    if (nearLabel || afterSort) out.push({ kind: 'account', start: m.index, end: m.index + m[0].length, why: nearLabel ? 'Labelled as an account number' : 'Eight digits after a sort code' });
  });
  return out;
}

function findCards(text) {
  const out = [];
  allMatches(/(?<![\d\-])(?:\d[ \-]?){12,18}\d(?![\d])/g, text, m => {
    const d = digitsOnly(m[0]);
    if (d.length < 13 || !/^[2-6]/.test(d) || !luhnValid(d)) return;
    if (/\n/.test(m[0])) return;
    out.push({ kind: 'card', start: m.index, end: m.index + m[0].length, why: 'Passes the card number check (Luhn)' });
  });
  allMatches(/(?:[*xX•·]{4}[ \-]?){1,3}[*xX•·]{0,4}[ \-]?\d{4}(?!\d)/g, text, m => {
    out.push({ kind: 'cardend', start: m.index, end: m.index + m[0].length, why: 'The end of a card number' });
  });
  allMatches(/\b(card|ending)\s*(?:no\.?|number)?\s*(?:ending\s*(?:in)?)?\s*[:#]?\s*(\d{4})(?!\d)/gi, text, m => {
    if (!/ending/i.test(m[0])) return;
    const s = m.index + m[0].length - 4;
    out.push({ kind: 'cardend', start: s, end: s + 4, why: 'The end of a card number' });
  });
  return out;
}

function findIbans(text) {
  const out = [];
  allMatches(/(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}(?![A-Z0-9])/g, text, m => {
    let s = m[0];
    // Trim trailing words that ran into the match until the number checks out.
    while (s.length > 15 && !ibanValid(s)) s = s.slice(0, -1).replace(/ $/, '');
    if (ibanValid(s)) out.push({ kind: 'iban', start: m.index, end: m.index + s.length, why: 'Passes the IBAN check digits' });
  });
  return out;
}

function findNi(text) {
  const out = [];
  allMatches(/(?<![A-Za-z0-9])[A-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D](?![A-Za-z0-9])/g, text, m => {
    if (niValid(m[0])) out.push({ kind: 'ni', start: m.index, end: m.index + m[0].length, why: 'In the National Insurance number format' });
  });
  return out;
}

function findNhs(text) {
  const out = [];
  allMatches(/(?<![\d])\d{3}[ \-]?\d{3}[ \-]?\d{4}(?![\d])/g, text, m => {
    if (!nhsValid(m[0])) return;
    if (!/NHS/i.test(before(text, m.index, 40))) return;
    out.push({ kind: 'nhs', start: m.index, end: m.index + m[0].length, why: 'Labelled NHS and passes the NHS check digit' });
  });
  return out;
}

function findDob(text) {
  const out = [];
  const re = new RegExp('(date\\s+of\\s+birth|d\\.?\\s?o\\.?\\s?b\\.?|born(?:\\s+on)?|birth\\s*date)\\s*[:\\-]?\\s*(?:(?:is|was)\\s+)?(' + DATE_SRC + ')', 'gi');
  allMatches(re, text, m => {
    const s = m.index + m[0].length - m[2].length;
    out.push({ kind: 'dob', start: s, end: m.index + m[0].length, why: 'A date next to "' + m[1].trim() + '"' });
  });
  return out;
}

const REF_LABELS = 'customer|membership|member|policy|reference|ref|employee|employer|payroll|staff|student|candidate|application|applicant|passport|driving\\s+licen[cs]e|licence|utr|unique\\s+taxpayer\\s+reference|tax\\s+reference|paye\\s+reference|works|personnel|patient|claim|tenant|tenancy|roll|registration|matriculation|booking|loan|mortgage|agreement|contract|case';

function findRefs(text) {
  const out = [];
  const re = new RegExp('\\b(' + REF_LABELS + ')\\s*(?:number|no\\.?|num|id|ref(?:erence)?|code)?\\s*[:#.]?\\s*(?:is\\s+)?([A-Z0-9](?:[A-Z0-9\\/\\-]|(?<=\\d) (?=\\d)){3,24})(?![A-Za-z0-9])', 'gi');
  allMatches(re, text, m => {
    const v = m[2];
    if (!/\d/.test(v)) return;
    if (/^\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}$/.test(v)) return;
    if (/^(19|20)\d{2}$/.test(v)) return;
    const s = m.index + m[0].length - v.length;
    out.push({ kind: 'ref', start: s, end: s + v.length, why: 'A number labelled "' + m[1].replace(/\s+/g, ' ') + '"' });
  });
  return out;
}

const NOT_NAME = /^(Account|Statement|Page|Number|No|Date|Ref|Reference|Address|Tel|Telephone|Phone|Mobile|Email|Sort|Card|Balance|Continued|Customer|Payslip|Employee|Tenant|Re|Subject|From|To|Dear)$/;

function trimName(s) {
  const parts = s.split(/(\s+)/);
  while (parts.length > 2 && NOT_NAME.test(parts[parts.length - 1])) parts.splice(-2, 2);
  return parts.join('');
}

function findNames(text) {
  const out = [];
  const NAME = "[A-Z][a-z'’\\-]+(?:[ \\-][A-Z][a-z'’\\-]+){0,2}";
  allMatches(new RegExp('\\b(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\\.?[ \\t]+(?:[A-Z]\\.?[ \\t]+)?' + NAME, 'g'), text, m => {
    const t = trimName(m[0]);
    if (/^(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?$/.test(t.trim())) return;
    out.push({ kind: 'name', start: m.index, end: m.index + t.length, why: 'A name after a title' });
  });
  allMatches(new RegExp('\\bDear\\s+(' + NAME + ')', 'g'), text, m => {
    if (/^(Sir|Madam|Sirs|All|Team|Colleague)/.test(m[1])) return;
    const t = trimName(m[1]);
    const s = m.index + m[0].length - m[1].length;
    out.push({ kind: 'name', start: s, end: s + t.length, why: 'The person a letter is addressed to' });
  });
  allMatches(new RegExp('\\b(?:Name|Full name|Employee|Employee name|Account name|Account holder|Tenant|Signed by)\\s*:\\s*((?:Mr|Mrs|Ms|Miss|Dr)\\.?\\s+)?(' + NAME + ')', 'g'), text, m => {
    const t = trimName(m[2]);
    const s = m.index + m[0].length - m[2].length;
    out.push({ kind: 'name', start: s, end: s + t.length, why: 'Labelled as a name' });
  });
  return out;
}

function findMoney(text) {
  const out = [];
  allMatches(/(?:[£$€]\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?|(?<![\d.,])\d{1,3}(?:,\d{3})*\.\d{2}(?![\d]))/g, text, m => {
    out.push({ kind: 'money', start: m.index, end: m.index + m[0].length, why: 'An amount of money' });
  });
  return out;
}

function findDates(text) {
  const out = [];
  allMatches(new RegExp('(?<![\\d])' + DATE_SRC + '(?![\\d])', 'gi'), text, m => {
    out.push({ kind: 'date', start: m.index, end: m.index + m[0].length, why: 'A date' });
  });
  allMatches(new RegExp('(?<![\\d])\\d{1,2}\\s+(?:' + MONTHS + ')\\b(?!\\s+\\d)', 'gi'), text, m => {
    out.push({ kind: 'date', start: m.index, end: m.index + m[0].length, why: 'A date' });
  });
  return out;
}

function findUrls(text) {
  const out = [];
  allMatches(/\bhttps?:\/\/[^\s<>"')]+|\bwww\.[^\s<>"')]+/gi, text, m => {
    const [s, e] = trimMatch(text, m.index, m.index + m[0].length);
    out.push({ kind: 'url', start: s, end: e, why: 'A web address' });
  });
  return out;
}

function findIps(text) {
  const out = [];
  allMatches(/(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])/g, text, m => {
    out.push({ kind: 'ip', start: m.index, end: m.index + m[0].length, why: 'An IP address' });
  });
  return out;
}

const FINDERS = {
  email: findEmails, phone: findPhones, postcode: findPostcodes, address: findAddresses,
  sortcode: findSortCodes, account: findAccounts, card: findCards, cardend: findCards, iban: findIbans,
  ni: findNi, nhs: findNhs, dob: findDob, ref: findRefs, name: findNames, money: findMoney,
  date: findDates, url: findUrls, ip: findIps
};

function normaliseForKeep(s) { return String(s).toLowerCase().replace(/\s+/g, ' ').trim(); }

// Run every switched-on finder over one block of text. Returns finds sorted by
// position, with exact duplicates and finds inside a higher-priority find removed.
function findAll(text, opts) {
  opts = opts || {};
  const on = opts.kinds || kindsForPurpose('landlord');
  let raw = [];
  if (on.word !== false) raw = raw.concat(findWords(text, opts.words || []));
  const done = new Set();
  for (const k of KINDS) {
    if (k.id === 'word' || !on[k.id]) continue;
    const fn = FINDERS[k.id];
    if (!fn || done.has(fn)) continue;
    done.add(fn);
    raw = raw.concat(fn(text, opts.page).filter(f => on[f.kind]));
  }
  const keep = (opts.keep || []).map(normaliseForKeep).filter(Boolean);
  raw = raw.filter(f => f.end > f.start);
  raw.forEach(f => { f.text = text.slice(f.start, f.end); });
  if (keep.length) raw = raw.filter(f => !keep.some(k => normaliseForKeep(f.text) === k || (k.length > 3 && normaliseForKeep(f.text).includes(k) && f.kind !== 'word')));
  raw.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start) || PRIORITY.indexOf(a.kind) - PRIORITY.indexOf(b.kind));
  const out = [];
  for (const f of raw) {
    const dup = out.find(g => g.start <= f.start && g.end >= f.end && (PRIORITY.indexOf(g.kind) <= PRIORITY.indexOf(f.kind) || (g.start < f.start || g.end > f.end)));
    if (dup) continue;
    out.push(f);
  }
  return out;
}

/* ---------- Statement lines ---------- */

const MONEY_TOKEN = /^-?[£$€]?\d{1,3}(?:,\d{3})*\.\d{2}(?:\s?(?:CR|DR|Cr|Dr))?-?$/;
const ROW_DATE = new RegExp('^\\s*(\\d{1,2}[\\/.\\-]\\d{1,2}(?:[\\/.\\-]\\d{2,4})?|\\d{4}-\\d{2}-\\d{2}|\\d{1,2}\\s+(?:' + MONTHS + ')\\.?(?:\\s+\\d{2,4})?)(?=\\s)', 'i');

function parseMoney(s) {
  const neg = /^-|-$|DR$/i.test(s.trim());
  const v = parseFloat(s.replace(/[^\d.]/g, ''));
  return neg ? -v : v;
}

function splitTokens(line) {
  const toks = [];
  allMatches(/\S+/g, line, m => toks.push({ s: m.index, e: m.index + m[0].length, t: m[0] }));
  // Join "1,234.56 CR" and "£ 12.00" into one token.
  for (let i = 0; i < toks.length - 1; i++) {
    if (/^(CR|DR)$/i.test(toks[i + 1].t) && MONEY_TOKEN.test(toks[i].t)) {
      toks[i] = { s: toks[i].s, e: toks[i + 1].e, t: line.slice(toks[i].s, toks[i + 1].e) };
      toks.splice(i + 1, 1);
    } else if (/^[£$€]$/.test(toks[i].t) && /^\d/.test(toks[i + 1].t)) {
      toks[i] = { s: toks[i].s, e: toks[i + 1].e, t: line.slice(toks[i].s, toks[i + 1].e) };
      toks.splice(i + 1, 1);
    }
  }
  return toks;
}

// Find transaction lines in a statement: a date first, one to three amounts
// last, the description in between. Whether each is money in or out is read
// from the column it sits under, or from how the running balance moved.
function findStatementRows(text, columnOf) {
  const lines = [];
  let pos = 0;
  for (const l of text.split('\n')) { lines.push({ s: pos, t: l }); pos += l.length + 1; }
  const rows = [];
  let header = null;
  lines.forEach((ln, i) => {
    if (/\b(paid\s+in|money\s+in|credits?|paid\s+out|money\s+out|debits?|withdrawals?|deposits?)\b/i.test(ln.t) && /balance|description|details/i.test(ln.t)) header = { line: i };
    const dm = ROW_DATE.exec(ln.t);
    if (!dm) return;
    const toks = splitTokens(ln.t);
    const amounts = [];
    for (let k = toks.length - 1; k >= 0 && amounts.length < 3; k--) {
      if (MONEY_TOKEN.test(toks[k].t)) amounts.unshift(toks[k]); else break;
    }
    if (!amounts.length) return;
    const ds = dm[0].length;
    let descS = ds, descE = amounts[0].s;
    while (descS < descE && /\s/.test(ln.t[descS])) descS++;
    while (descE > descS && /\s/.test(ln.t[descE - 1])) descE--;
    if (descE <= descS) return;
    rows.push({
      line: i, date: dm[1], dateStart: ln.s + dm.index, dateEnd: ln.s + dm[0].length,
      start: ln.s + descS, end: ln.s + descE, description: ln.t.slice(descS, descE),
      amounts: amounts.map(a => ({ start: ln.s + a.s, end: ln.s + a.e, text: a.t, value: parseMoney(a.t), column: columnOf ? columnOf(ln.s + a.s, ln.s + a.e) : null })),
      extra: []
    });
  });
  // Lines that continue a description belong to the row above: no date of
  // their own, and at most the amounts that did not fit on the first line
  // (often the balance), which are added to the row.
  for (let r = 0; r < rows.length; r++) {
    const next = r + 1 < rows.length ? rows[r + 1].line : Math.min(lines.length, rows[r].line + 3);
    for (let i = rows[r].line + 1; i < next && i <= rows[r].line + 2; i++) {
      const raw = lines[i].t;
      if (!raw.trim() || ROW_DATE.test(raw)) break;
      const toks = splitTokens(raw);
      const tail = [];
      for (let k = toks.length - 1; k >= 0 && tail.length < 2; k--) { if (MONEY_TOKEN.test(toks[k].t)) tail.unshift(toks[k]); else break; }
      const textEnd = tail.length ? tail[0].s : raw.length;
      const t = raw.slice(0, textEnd).trim();
      if (!t || t.length > 60 || /balance|page|continued|total|brought forward|carried forward/i.test(t)) break;
      const off = raw.length - raw.trimStart().length;
      rows[r].extra.push({ start: lines[i].s + off, end: lines[i].s + off + t.length, text: t });
      for (const a of tail) rows[r].amounts.push({ start: lines[i].s + a.s, end: lines[i].s + a.e, text: a.t, value: parseMoney(a.t), column: columnOf ? columnOf(lines[i].s + a.s, lines[i].s + a.e) : null });
    }
  }
  // Direction: the column it sits in, else the change in the running balance.
  let prevBal = null;
  for (const row of rows) {
    const a = row.amounts;
    let dir = '?', amount = null, balance = null;
    const cols = a.map(x => x.column);
    if (cols.some(c => c)) {
      const tx = a.find(x => x.column === 'in' || x.column === 'out');
      const bal = a.find(x => x.column === 'balance');
      if (tx) { dir = tx.column; amount = Math.abs(tx.value); }
      if (bal) balance = bal.value;
    } else if (a.length >= 2) {
      amount = Math.abs(a[a.length - 2].value);
      balance = a[a.length - 1].value;
      if (prevBal != null) {
        if (Math.abs(prevBal + amount - balance) < 0.005) dir = 'in';
        else if (Math.abs(prevBal - amount - balance) < 0.005) dir = 'out';
      }
    } else {
      amount = Math.abs(a[0].value);
      dir = /CR/i.test(a[0].text) || /^\+/.test(a[0].text) ? 'in' : (a[0].value < 0 || /DR/i.test(a[0].text) ? 'out' : '?');
    }
    if (dir === '?' && /\b(salary|wages|payroll|refund|interest paid|transfer from|from\b|dividend|student loan|maintenance)/i.test(row.description)) dir = 'in';
    if (balance != null) prevBal = balance;
    row.direction = dir; row.amount = amount; row.balance = balance;
  }
  return { rows, header };
}

// Which rows to black out, under each statement rule.
function statementRowsToHide(rows, rule, keepWords, picks) {
  const keep = (keepWords || []).map(normaliseForKeep).filter(Boolean);
  return rows.filter((r, i) => {
    if (picks && picks[i] != null) return !!picks[i];
    if (keep.some(k => normaliseForKeep(r.description).includes(k))) return false;
    if (rule === 'all') return true;
    if (rule === 'spending') return r.direction !== 'in';
    return false;
  });
}
