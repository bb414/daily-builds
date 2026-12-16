/* ------------------------------------------------------------------
   A whole list at once: one row, one code. Works out which column is
   which, checks every row before anything is printed, and names the
   files so they can be matched back to the list.
   ------------------------------------------------------------------ */

const HEADINGS = {
  link: /^(link|links|url|urls|web ?(site|page|address|link)?|website|address|href|qr|qr ?code|code|form|page|destination|target|odkaz|sign ?up)\b/i,
  title: /^(title|name|label|item|product|stall|table|room|station|stop|team|event|heading|what|session|asset|full ?name)\b/i,
  line: /^(second ?line|line|sub ?title|subtitle|caption|detail|details|note|notes|description|price|where|location|place|time|date|role|job ?title|position)\b/i,
  copies: /^(copies|qty|quantity|how many|number of|count|prints?|labels)\b/i,
  phone: /^(phone|mobile|tel|telephone|cell|number)\b/i,
  email: /^(e-?mail)\b/i,
  org: /^(org|organi[sz]ation|company|society|club|employer)\b/i
};
function guessColumns(table) {
  const { headers, rows } = table;
  const share = (i, test) => rows.length ? rows.filter(r => test(r.cells[i], r, i)).length / rows.length : 0;
  const find = (re, not) => headers.findIndex((h, i) => re.test(h.trim()) && !not.includes(i));
  const linkish = headers.map((h, i) => share(i, (c, r) => looksLikeLink(c) || !!r.links[i]));
  const best = linkish.indexOf(Math.max(...linkish));
  const out = { mode: 'link', link: -1, title: -1, line: -1, copies: -1, pattern: '', phone: -1, email: -1, org: -1 };
  if (linkish[best] >= 0.4) out.link = best;
  const used = () => [out.link, out.title, out.line, out.copies, out.phone, out.email, out.org].filter(i => i >= 0);
  out.email = find(HEADINGS.email, used());
  if (out.email < 0) out.email = headers.findIndex((h, i) => share(i, c => /^[^\s@]+@[^\s@]+\.\w+$/.test(c)) > 0.5);
  out.phone = find(HEADINGS.phone, used());
  if (out.phone >= 0 && share(out.phone, c => c.replace(/\D/g, '').length >= 7) < 0.4) out.phone = -1;
  out.copies = headers.findIndex((h, i) => !used().includes(i) && HEADINGS.copies.test(h.trim()) && share(i, c => /^(\d+(\.0+)?)?$/.test(c)) >= 0.5);
  // Contact cards have a person and an organisation. Anything else has one
  // name, which may well be a society, so words are preferred to numbers.
  const people = out.link < 0 && (out.phone >= 0 || out.email >= 0);
  if (people) out.org = find(HEADINGS.org, used());
  const named = headers.map((h, i) => i).filter(i => !used().includes(i) && (HEADINGS.title.test(headers[i].trim()) || (!people && HEADINGS.org.test(headers[i].trim()))));
  out.title = named.find(i => share(i, c => /\p{L}/u.test(c)) >= 0.5);
  if (out.title == null) out.title = named.length ? named[0] : -1;
  if (out.title < 0) out.title = headers.findIndex((h, i) => !used().includes(i) && share(i, c => /[a-z]/i.test(c) && !looksLikeLink(c)) > 0.6);
  if (out.title < 0) out.title = headers.findIndex((h, i) => !used().includes(i));
  out.line = find(HEADINGS.line, used());
  if (out.link < 0 && (out.phone >= 0 || out.email >= 0)) out.mode = 'contact';
  else if (out.link < 0) {
    // A column called Link that holds no links is a list to finish, not a
    // reason to make links up.
    out.link = headers.findIndex((h, i) => LINK_HEADING.test(h.trim()) && i !== out.title);
    if (out.link < 0) out.mode = 'pattern';
  }
  return out;
}
function fillPattern(pattern, headers, cells) {
  const missing = [];
  const unknown = [];
  const text = pattern.replace(/\{([^{}]+)\}/g, (m, name) => {
    const i = headers.findIndex(h => h.trim().toLowerCase() === name.trim().toLowerCase());
    if (i < 0) { unknown.push(name); return m; }
    if (!cells[i]) missing.push(headers[i]);
    return encodeURIComponent(cells[i]);
  });
  return { text, missing, unknown };
}
function safeName(s, fallback) {
  const t = s.normalize('NFC').replace(/[^\p{L}\p{N} ._'\u2019&+()-]+/gu, ' ').replace(/\s+/g, ' ').trim().replace(/^\.+|\.+$/g, '').slice(0, 60).trim();
  return t || fallback;
}

/* Table and column choices in; one item per row out, each with its code or
   the reason it has none. */
function buildList(table, map, opts) {
  const o = Object.assign({ level: 'M', clean: true, country: '44' }, opts || {});
  const items = [];
  const cell = (r, i) => (i >= 0 && i < r.cells.length ? r.cells[i] : '');
  const digits = String(table.rows.length).length;
  table.rows.forEach((r, k) => {
    const it = { row: r.line, title: cell(r, map.title), line: cell(r, map.line), copies: 1, problems: [], notes: [] };
    const copies = cell(r, map.copies);
    const aside = [];
    if (/^\d+(\.0+)?$/.test(copies)) {
      it.copies = Math.min(500, parseInt(copies, 10));
      if (parseInt(copies, 10) > 500) aside.push({ id: 'copies', say: 'This prints 500 copies at most, not ' + copies + '.' });
    } else if (copies !== '') aside.push({ id: 'copies', say: '“' + copies.slice(0, 20) + '” is not a number of copies, so there will be one.' });
    let p;
    if (map.mode === 'contact') {
      p = buildPayload('contact', { name: it.title, phone: cell(r, map.phone), email: cell(r, map.email), org: cell(r, map.org), title: it.line, country: o.country });
      if (!cell(r, map.phone) && !cell(r, map.email)) p.problems.push({ id: 'empty', say: 'No phone number or email address in this row.' });
    } else if (map.mode === 'pattern' && !(map.pattern || '').trim()) {
      p = { text: '', notes: [], problems: [{ id: 'no-pattern', say: 'There is no link yet. Write one that uses a column name in curly brackets, like {' + (table.headers[Math.max(0, map.title)] || 'Name') + '}.' }] };
    } else if (map.mode === 'pattern') {
      const f = fillPattern(map.pattern || '', table.headers, r.cells);
      p = inspectLink(f.text, o.clean);
      if (f.unknown.length) p.problems = [{ id: 'unknown', say: 'There is no column called ' + f.unknown.map(n => '“' + n + '”').join(' or ') + '.' }];
      else if (f.missing.length) p.problems.push({ id: 'missing', say: 'The ' + f.missing.join(' and ') + ' cell is blank.' });
    } else {
      const raw = (r.links && r.links[map.link]) || cell(r, map.link);
      if (!raw) p = { text: '', notes: [], problems: [{ id: 'empty', say: 'No link in this row.' }] };
      else if (looksLikeLink(raw) || /^https?:/i.test(raw)) p = inspectLink(raw, o.clean);
      else if (/^WIFI:|^BEGIN:/i.test(raw)) p = { text: raw, notes: [], problems: [] };
      else if (/^\+?[\d\s().-]{9,}$/.test(raw)) { p = buildPayload('phone', { number: raw, country: o.country }); p.notes.push({ id: 'as-phone', say: 'This is a phone number, so the code offers to call it.' }); }
      else if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(raw)) { p = buildPayload('email', { to: raw }); p.notes.push({ id: 'as-email', say: 'This is an email address, so the code starts an email.' }); }
      else { p = { text: raw, notes: [{ id: 'as-text', say: 'This is not a link, so phones will just show it as text.' }], problems: [] }; }
    }
    Object.assign(it, { text: p.text, notes: aside.concat(p.notes), problems: p.problems });
    it.file = String(k + 1).padStart(Math.max(2, digits), '0') + ' ' + safeName(it.title, 'code');
    if (!it.problems.length) {
      try { it.code = codeFor({ text: it.text }, { level: o.level }); } catch (e) { it.problems.push({ id: 'too-long', say: e.message }); }
    }
    items.push(it);
  });
  // The same link twice is usually a copy and paste slip.
  const seen = new Map();
  const names = new Map();
  for (const it of items) {
    if (!it.code) continue;
    if (seen.has(it.text)) {
      const first = seen.get(it.text);
      it.notes.unshift({ id: 'duplicate', say: 'Same destination as row ' + first.row + (first.title && first.title !== it.title ? ' (' + first.title + ')' : '') + '.' });
      it.twin = first.row;
    } else seen.set(it.text, it);
    const key = it.title.toLowerCase();
    if (key && names.has(key) && names.get(key).text !== it.text) it.notes.unshift({ id: 'same-name', say: 'Row ' + names.get(key).row + ' has the same name but a different destination.' });
    else if (key) names.set(key, it);
  }
  // Give every code the same number of squares, so a sheet looks even.
  const good = items.filter(i => i.code);
  const top = good.reduce((v, i) => Math.max(v, i.code.version), 1);
  if (o.even !== false) for (const it of good) if (it.code.version < top) it.code = codeFor({ text: it.text }, { level: o.level, minVersion: top });
  return { items, good: good.length, bad: items.length - good.length, version: top };
}
const QUIET_NOTES = new Set(['added-https', 'trackers-off', 'unwrapped', 'as-phone', 'as-email', 'spaces', 'number']);

function listIndex(items, ext) {
  return writeCsv([['Row', 'Title', 'Second line', 'Opens', 'File', 'Notes']].concat(items.map(it => [it.row, it.title, it.line, it.text, it.code ? it.file + '.' + ext : '', it.problems.concat(it.notes).map(n => n.say).join(' ')])));
}
