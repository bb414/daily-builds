/* ------------------------------------------------------------------
   What goes in the code: links, Wi-Fi, contacts, events, messages and
   payments, each written the way phones expect, and read back again.
   Every builder returns { text, notes, problems }. Problems stop the
   code being made; notes are worth knowing before it goes to print.
   ------------------------------------------------------------------ */

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const KINDS = ['link', 'wifi', 'contact', 'event', 'pay', 'message', 'email', 'phone', 'text'];

// Services that stand between the code and the page. If the service stops,
// or the account lapses, the printed code stops with it.
const MIDDLEMEN = ['bit.ly', 'tinyurl.com', 't.co', 'ow.ly', 'buff.ly', 'is.gd', 'v.gd', 'cutt.ly', 'rebrand.ly', 'rb.gy', 'shorturl.at', 'tiny.cc', 'goo.gl', 'bl.ink', 'short.io', 't.ly', 'qrco.de', 'q-r.to', 'qrcodes.pro', 'l.ead.me', 'me-qr.com', 'qr.page', 'flow.page', 'scan.page', 'qrs.ly', 'lnk.bio'];
const TRACKERS = /^(utm_[a-z_]+|fbclid|gclid|gbraid|wbraid|dclid|msclkid|yclid|igsh|igshid|mc_cid|mc_eid|_ga|_gl|_hsenc|_hsmi|mkt_tok|vero_id|twclid|ttclid|li_fat_id|oly_anon_id|oly_enc_id|__s|s_cid|trk|trkInfo|si)$/;

function tidyText(s) { return String(s == null ? '' : s).replace(/[​‎‏﻿]/g, '').replace(/ /g, ' ').trim(); }

/* ---- links ---- */
// Links copied out of Outlook, Gmail or Facebook arrive wrapped in another.
function unwrapLink(u) {
  const inner = { 'safelinks.protection.outlook.com': 'url', 'www.google.com': 'q', 'www.google.co.uk': 'q', 'l.facebook.com': 'u', 'lm.facebook.com': 'u', 'l.instagram.com': 'u', 'www.youtube.com': 'q', 'urldefense.com': null };
  for (const host of Object.keys(inner)) {
    if (!inner[host] || !(u.hostname === host || u.hostname.endsWith('.' + host))) continue;
    if (host.startsWith('www.google') && u.pathname !== '/url') continue;
    if (host === 'www.youtube.com' && u.pathname !== '/redirect') continue;
    const v = u.searchParams.get(inner[host]);
    if (v && /^https?:/i.test(v)) { try { return new URL(v) && v; } catch (e) { /* the inner link is broken */ } }
  }
  return null;
}
function withoutTrackers(link) {
  const m = /^([^?#]*)\?([^#]*)(#.*)?$/.exec(link);
  if (!m) return link;
  const keep = m[2].split('&').filter(p => p && !TRACKERS.test(decodeURIComponentSafe(p.split('=')[0])));
  return m[1] + (keep.length ? '?' + keep.join('&') : '') + (m[3] || '');
}
function decodeURIComponentSafe(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }
function looksLikeLink(s) {
  return /^[a-z][a-z0-9+.-]*:/i.test(s) ? /^(https?|mailto|tel|sms|geo|ftp|intent|market|whatsapp|facetime|webcal):/i.test(s)
    : /^(www\.)?([a-z0-9¡-￿](?:[a-z0-9¡-￿-]*[a-z0-9¡-￿])?\.)+[a-z¡-￿]{2,}(:\d+)?([/?#]\S*)?$/i.test(s);
}
// Takes off quotes and brackets round a link, but not one that belongs to it,
// as in /wiki/Bath_(city).
function bareLink(s) {
  s = s.replace(/^[<"'(]+/, '');
  const extra = () => (s.match(/\)/g) || []).length > (s.match(/\(/g) || []).length;
  while (/[>"']$/.test(s) || (s.endsWith(')') && extra())) s = s.slice(0, -1);
  return s;
}
/* Tidies a link and says what it found. `clean` drops tracking. */
function inspectLink(raw, clean) {
  const notes = [];
  const problems = [];
  let s = bareLink(tidyText(raw));
  if (!s) return { text: '', notes, problems: [{ id: 'empty', say: 'Type or paste the link.' }] };
  if (/\s/.test(s)) {
    s = s.replace(/[\r\n]+\s*/g, '').replace(/\s+/g, '%20');
    notes.push({ id: 'spaces', say: 'The link had spaces in it. They are closed up where a line had broken and written as %20 elsewhere.' });
  }
  if (!/^[a-z][a-z0-9+.-]*:/i.test(s) || /^[a-z0-9.-]+\.[a-z]{2,}:\d/i.test(s)) {
    if (!looksLikeLink(s)) {
      problems.push({ id: 'not-link', say: '“' + tidyText(raw).slice(0, 60) + '” does not look like a web address. Choose “show some words” above if you want the code to show text.' });
      return { text: s, notes: [], problems };
    }
    s = 'https://' + s;
    notes.push({ id: 'added-https', say: 'Added https:// so phones open it as a page.' });
  }
  let u;
  try { u = new URL(s); } catch (e) {
    problems.push({ id: 'not-link', say: 'That address is not complete, so a phone could not open it.' });
    return { text: s, notes, problems };
  }
  if (!/^https?:$/.test(u.protocol)) return { text: s, notes, problems };
  const inner = unwrapLink(u);
  if (inner) {
    notes.push({ id: 'unwrapped', say: 'This was a copy of the link wrapped by ' + u.hostname.replace(/^.*\.(?=safelinks)/, '') + '. The code goes straight to ' + new URL(inner).hostname + '.' });
    s = inner;
    u = new URL(s);
  }
  const bare = withoutTrackers(s);
  if (bare !== s) {
    if (clean) {
      notes.push({ id: 'trackers-off', say: 'Left out ' + (s.length - bare.length) + ' characters of tracking, which makes the code simpler.', full: s });
      s = bare;
    } else notes.push({ id: 'trackers', say: 'The link carries ' + (s.length - bare.length) + ' characters of tracking.', bare });
    u = new URL(s);
  }
  const host = u.hostname.replace(/^www\./, '');
  const path = u.pathname;
  if (u.protocol === 'http:') notes.push({ id: 'http', say: 'This is an http link. Most sites now use https, and some phones warn people before opening http.' });
  if (MIDDLEMEN.includes(host)) notes.push({ id: 'middleman', say: host + ' forwards people to the real page. If that service or account stops, every printed copy stops too. Use the full address if you can.' });
  if ((host === 'docs.google.com' || host === 'drive.google.com') && /\/forms\/.*\/edit/.test(path)) problems.push({ id: 'edit-link', say: 'This is the editing link for your Google Form, so people would be asked to sign in or see nothing. In Forms, choose Send, then copy the link that ends in viewform.' });
  else if (host === 'docs.google.com' && /\/(document|spreadsheets|presentation)\/.*\/edit/.test(path)) notes.push({ id: 'edit-view', say: 'This opens the Google file in editing mode. Check that sharing is set to “Anyone with the link”, or people will be asked to sign in.' });
  else if (/(^|\.)forms\.(office|microsoft|cloud\.microsoft)/.test(host) && /design/i.test(path)) problems.push({ id: 'edit-link', say: 'This is the editing page for your Microsoft Form. In Forms, choose Collect responses and copy that link instead.' });
  else if (/(^|\.)canva\.com$/.test(host) && /\/design\/.*\/edit/.test(path)) problems.push({ id: 'edit-link', say: 'This is the editing link for your Canva design. Choose Share, then a public view link.' });
  if (/^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host) || host.endsWith('.local')) problems.push({ id: 'private', say: host + ' only works on your own network, so nobody else’s phone can open it.' });
  if (host === 'chat.whatsapp.com') notes.push({ id: 'group', say: 'Anyone who scans this can ask to join the WhatsApp group, including people who photograph the poster.' });
  return { text: s, notes, problems };
}

/* ---- Wi-Fi ---- */
function wifiEscape(s) { return s.replace(/([;,":\\])/g, '\\$1'); }
function buildWifi(f) {
  const notes = [];
  const problems = [];
  const ssid = String(f.ssid || '').replace(/[\r\n]/g, '');
  const pass = String(f.password || '').replace(/[\r\n]/g, '');
  const sec = f.security === 'nopass' || f.security === 'WEP' ? f.security : 'WPA';
  if (!ssid.trim()) problems.push({ id: 'empty', say: 'Type the network name, exactly as phones show it.' });
  if (utf8(ssid).length > 32) problems.push({ id: 'ssid-long', say: 'Network names are at most 32 characters, so this is not one a router could use.' });
  if (ssid !== ssid.trim() || pass !== pass.trim()) notes.push({ id: 'edge-space', say: 'There is a space at the start or end. Wi-Fi treats that as part of the name or password, so take it out unless you meant it.' });
  if (sec === 'WPA' && ssid.trim()) {
    if (!pass) problems.push({ id: 'no-pass', say: 'Type the password, or choose “No password” for an open network.' });
    else if (pass.length < 8) problems.push({ id: 'short-pass', say: 'Wi-Fi passwords are at least 8 characters. This one is ' + pass.length + ', so something is missing.' });
    else if (pass.length > 64) problems.push({ id: 'long-pass', say: 'Wi-Fi passwords are at most 63 characters.' });
  }
  if (pass && sec !== 'nopass') notes.push({ id: 'secret', say: 'Anyone who can photograph this code has the password. Use a guest network for a public wall.' });
  const text = 'WIFI:T:' + sec + ';S:' + wifiEscape(ssid) + ';' + (sec === 'nopass' ? '' : 'P:' + wifiEscape(pass) + ';') + (f.hidden ? 'H:true;' : '') + ';';
  return { text, notes, problems };
}

/* ---- phone numbers ---- */
function phoneNumber(raw, country) {
  let s = tidyText(raw).replace(/^tel:/i, '');
  if (!s) return { text: '', ok: false };
  const plus = /^\s*(\+|00)/.test(s);
  const code = country || '44';
  let guessed = false;
  s = s.replace(/\(0\)/g, '').replace(/[^\d]/g, '');
  if (plus) s = s.replace(/^00/, '');
  else if (s.startsWith('0')) s = code + s.replace(/^0+/, '');
  else if (s.startsWith(code) && s.length >= code.length + 9) { /* the country code is there, just without its plus */ }
  else if (s.length >= 7) { s = code + s; guessed = true; }
  else return { text: s, ok: s.length >= 3, guessed };
  return { text: '+' + s, ok: s.length >= 8 && s.length <= 15, guessed };
}
// What will really be dialled, so a wrong guess is easy to spot.
function phoneNote(p, country) {
  if (!p.ok || !p.text.startsWith('+')) return [];
  if (p.guessed) return [{ id: 'country', say: 'This goes to ' + p.text + '. There was no country code, so +' + (country || '44') + ' was added. If that is wrong, type the number with a + and its own code.' }];
  return [{ id: 'number', say: 'This goes to ' + p.text + '.' }];
}

/* ---- contacts (vCard 3.0) ---- */
function cardEscape(s) { return s.replace(/([;,\\])/g, '\\$1').replace(/\r?\n/g, '\\n'); }
function buildContact(f) {
  const notes = [];
  const problems = [];
  const name = tidyText(f.name);
  if (!name && !tidyText(f.org)) problems.push({ id: 'empty', say: 'Give a name or an organisation, or phones will save a blank contact.' });
  const parts = name.split(/\s+/);
  const last = parts.length > 1 ? parts.pop() : '';
  const out = ['BEGIN:VCARD', 'VERSION:3.0', 'N:' + cardEscape(last) + ';' + cardEscape(parts.join(' ')) + ';;;', 'FN:' + cardEscape(name || tidyText(f.org))];
  const add = (key, v) => { const t = tidyText(v); if (t) out.push(key + ':' + cardEscape(t)); };
  add('ORG', f.org);
  add('TITLE', f.title);
  for (const [key, v] of [['TEL;TYPE=CELL', f.phone], ['TEL;TYPE=WORK', f.workPhone]]) {
    if (!tidyText(v)) continue;
    const p = phoneNumber(v, f.country);
    if (!p.ok) problems.push({ id: 'phone', say: '“' + tidyText(v) + '” is not a complete phone number.' });
    if (p.guessed) notes.push(...phoneNote(p, f.country));
    out.push(key + ':' + p.text);
  }
  if (tidyText(f.email)) {
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(tidyText(f.email))) problems.push({ id: 'email', say: '“' + tidyText(f.email) + '” is not a complete email address.' });
    add('EMAIL', f.email);
  }
  if (tidyText(f.url)) out.push('URL:' + inspectLink(f.url, true).text);
  if (tidyText(f.address)) out.push('ADR:;;' + cardEscape(tidyText(f.address)) + ';;;;');
  add('NOTE', f.note);
  out.push('END:VCARD');
  return { text: out.join('\n'), notes, problems };
}

/* ---- events (iCalendar) ---- */
function stamp(date, time) {
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date || '');
  if (!d) return null;
  const dt = new Date(Date.UTC(+d[1], d[2] - 1, +d[3]));
  if (dt.getUTCMonth() !== d[2] - 1) return null;
  const t = /^(\d{1,2}):(\d{2})/.exec(time || '');
  return d[1] + d[2] + d[3] + (t ? 'T' + t[1].padStart(2, '0') + t[2] + '00' : '');
}
function nextDay(date) {
  const d = new Date(date + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}
function buildEvent(f) {
  const notes = [];
  const problems = [];
  const title = tidyText(f.title);
  if (!title) problems.push({ id: 'empty', say: 'Give the event a name.' });
  const from = stamp(f.date, f.start);
  if (!from) problems.push({ id: 'date', say: 'Choose the date.' });
  const endDate = f.endDate || f.date;
  if (from && !stamp(endDate)) problems.push({ id: 'end-date', say: 'The last day is not a real date.' });
  let to = null;
  if (problems.some(p => p.id === 'end-date')) { /* nothing sensible to write */ } else if (from && f.start) {
    to = f.end ? stamp(endDate, f.end) : null;
    if (to && to <= from) {
      if (!f.endDate || f.endDate === f.date) { to = stamp(nextDay(f.date), f.end); notes.push({ id: 'overnight', say: 'It ends earlier in the day than it starts, so it is set to finish the next morning.' }); }
      else problems.push({ id: 'order', say: 'It ends before it starts.' });
    }
  } else if (from && endDate < f.date) problems.push({ id: 'order', say: 'It ends before it starts.' });
  else if (from) to = stamp(nextDay(endDate));
  const out = ['BEGIN:VEVENT', 'SUMMARY:' + cardEscape(title), from && ('DTSTART' + (f.start ? '' : ';VALUE=DATE') + ':' + from), to && ('DTEND' + (f.start ? '' : ';VALUE=DATE') + ':' + to)];
  if (tidyText(f.place)) out.push('LOCATION:' + cardEscape(tidyText(f.place)));
  if (tidyText(f.notes)) out.push('DESCRIPTION:' + cardEscape(tidyText(f.notes)));
  out.push('END:VEVENT');
  return { text: out.filter(Boolean).join('\n'), notes, problems };
}

/* ---- messages, email, calls ---- */
function buildMessage(f) {
  const p = phoneNumber(f.number, f.country);
  const problems = p.text ? (p.ok ? [] : [{ id: 'phone', say: 'That is not a complete phone number.' }]) : [{ id: 'empty', say: 'Type the number the message should go to.' }];
  const body = tidyText(f.body);
  const notes = phoneNote(p, f.country);
  if (f.app === 'sms') return { text: 'SMSTO:' + p.text + ':' + body, notes, problems };
  return { text: 'https://wa.me/' + p.text.replace('+', '') + (body ? '?text=' + encodeURIComponent(body) : ''), notes, problems };
}
function buildEmail(f) {
  const to = tidyText(f.to);
  const problems = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to) ? [] : [{ id: to ? 'email' : 'empty', say: to ? 'That is not a complete email address.' : 'Type the address it should go to.' }];
  const q = [['subject', f.subject], ['body', f.body]].filter(([, v]) => tidyText(v)).map(([k, v]) => k + '=' + encodeURIComponent(tidyText(v)));
  return { text: 'mailto:' + to + (q.length ? '?' + q.join('&') : ''), notes: [], problems };
}
function buildPhone(f) {
  const p = phoneNumber(f.number, f.country);
  return { text: 'tel:' + p.text, notes: phoneNote(p, f.country), problems: p.ok ? [] : [{ id: p.text ? 'phone' : 'empty', say: p.text ? 'That is not a complete phone number.' : 'Type the number to call.' }] };
}

/* ---- payments ---- */
function ibanOk(s) {
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/.test(s)) return false;
  const moved = s.slice(4) + s.slice(0, 4);
  let r = 0;
  for (const ch of moved) for (const d of String(parseInt(ch, 36))) r = (r * 10 + +d) % 97;
  return r === 1;
}
function czechIban(s) {
  const m = /^(?:(\d{1,6})-)?(\d{2,10})\/(\d{4})$/.exec(s.replace(/\s/g, ''));
  if (!m) return null;
  const weights = [6, 3, 7, 9, 10, 5, 8, 4, 2, 1];
  const ok = d => d.padStart(10, '0').split('').reduce((t, c, i) => t + +c * weights[i], 0) % 11 === 0;
  if (!ok(m[2]) || !ok(m[1] || '0')) return { bad: true };
  const body = m[3] + (m[1] || '').padStart(6, '0') + m[2].padStart(10, '0');
  let r = 0;
  for (const c of body + '123500') r = (r * 10 + +c) % 97;
  return { iban: 'CZ' + String(98 - r).padStart(2, '0') + body };
}
function amountOf(raw) {
  const said = tidyText(raw).replace(/[.,]\s*[-\u2013]+$/, '');
  if (!said) return { blank: true };
  let s = said.replace(/[^\d.,]/g, '');
  if (!/\d/.test(s) || /[-\u2212]/.test(said)) return { bad: true };
  // 1,234.56 and 1.234,56 and 1234,5 all mean what they look like. Anything
  // with more than two decimals is not an amount of money.
  const last = Math.max(s.lastIndexOf('.'), s.lastIndexOf(','));
  const after = last < 0 ? 0 : s.length - last - 1;
  if (last >= 0 && after <= 2) s = s.slice(0, last).replace(/[.,]/g, '') + '.' + s.slice(last + 1);
  else if (last >= 0 && (after !== 3 || /^0*[.,]/.test(s))) return { bad: true };
  else s = s.replace(/[.,]/g, '');
  const n = Number(s);
  return n > 0 && isFinite(n) ? { value: n, text: n.toFixed(2) } : { bad: true };
}
function plainCapitals(s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase(); }
function crc16(s) {
  let c = 0xffff;
  for (const b of utf8(s)) {
    c ^= b << 8;
    for (let i = 0; i < 8; i++) c = (c & 0x8000 ? (c << 1) ^ 0x1021 : c << 1) & 0xffff;
  }
  return c.toString(16).toUpperCase().padStart(4, '0');
}
function tlv(id, v) { return id + String(utf8(v).length).padStart(2, '0') + v; }
function buildPay(f) {
  const notes = [];
  const problems = [];
  const name = tidyText(f.name);
  const ref = tidyText(f.reference);
  const amount = amountOf(f.amount);
  if (amount.bad) problems.push({ id: 'amount', say: 'That is not an amount of money above zero.' });
  if (amount.blank) notes.push({ id: 'open-amount', say: 'No amount given, so the person paying types it in.' });
  const scheme = ['sepa', 'cz', 'paynow'].includes(f.scheme) ? f.scheme : 'sepa';
  const account = tidyText(f.account).toUpperCase().replace(/[\s.]/g, '');
  if (!account) problems.push({ id: 'empty', say: scheme === 'paynow' ? 'Type the UEN or mobile number the money should go to.' : 'Type the account the money should go to.' });
  if (scheme === 'sepa') {
    if (account && !ibanOk(account)) problems.push({ id: 'iban', say: 'That IBAN does not add up. One character is probably wrong.' });
    if (account && /^GB/.test(account)) notes.push({ id: 'gb', say: 'UK banking apps do not read this kind of code. It is for people paying in euros from European banks.' });
    if (!name) problems.push({ id: 'name', say: 'European banks need the name of the account holder.' });
    if (amount.value > 999999999.99) problems.push({ id: 'amount', say: 'That is more than this kind of payment allows.' });
    if (ref.length > 140) problems.push({ id: 'ref', say: 'The message can be at most 140 characters.' });
    const text = ['BCD', '002', '1', 'SCT', tidyText(f.bic).toUpperCase(), name.slice(0, 70), account, amount.text ? 'EUR' + amount.text : '', '', '', ref].join('\n').replace(/\n+$/, '');
    return { text, notes, problems, rules: { level: 'M', boost: false, maxVersion: 13 } };
  }
  if (scheme === 'cz') {
    let iban = account;
    const own = czechIban(account);
    if (own && own.iban) iban = own.iban;
    if (account && ((own && own.bad) || !ibanOk(iban))) problems.push({ id: 'iban', say: 'That account number does not add up. Check it against a statement.' });
    const vs = tidyText(f.symbol).replace(/\s/g, '');
    if (vs && !/^\d{1,10}$/.test(vs)) problems.push({ id: 'vs', say: 'The variable symbol is up to 10 digits.' });
    const clean = s => plainCapitals(s).replace(/%/g, '%25').replace(/\*/g, '%2A').replace(/\s+/g, ' ');
    if (ref.length > 60) notes.push({ id: 'ref-cut', say: 'Banks show the first 60 characters of the message.' });
    const bits = ['SPD', '1.0', 'ACC:' + iban, amount.text && 'AM:' + amount.text, 'CC:CZK', name && 'RN:' + clean(name.slice(0, 35)), ref && 'MSG:' + clean(ref.slice(0, 60)), vs && 'X-VS:' + vs].filter(Boolean);
    return { text: bits.join('*') + '*', notes, problems, rules: { level: 'M', boost: false } };
  }
  let proxy = account.replace(/[^A-Z0-9+]/g, '');
  let type = '2';
  if (/^(\+?65)?[89]\d{7}$/.test(proxy)) { type = '0'; proxy = '+65' + proxy.slice(-8); }
  else if (account && !/^(\d{8}[A-Z]|\d{9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z])[A-Z0-9]{0,3}$/.test(proxy)) problems.push({ id: 'uen', say: 'That is neither a UEN (such as 201812345K) nor a Singapore mobile number.' });
  const expiry = stamp(f.expiry);
  const inner = tlv('00', 'SG.PAYNOW') + tlv('01', type) + tlv('02', proxy) + tlv('03', amount.text ? '0' : '1') + (expiry ? tlv('04', expiry) : '');
  let body = tlv('00', '01') + tlv('01', amount.text ? '12' : '11') + tlv('26', inner) + tlv('52', '0000') + tlv('53', '702') + (amount.text ? tlv('54', amount.text) : '') + tlv('58', 'SG') + tlv('59', plainName(name, 25) || 'NA') + tlv('60', 'Singapore');
  if (ref) {
    if (ref.length > 25) notes.push({ id: 'ref-cut', say: 'PayNow keeps the first 25 characters of the reference.' });
    body += tlv('62', tlv('01', plainName(ref, 25)));
  }
  body += '6304';
  return { text: body + crc16(body), notes, problems, rules: { level: 'M' } };
}
function plainName(s, n) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^\x20-\x7e]/g, '').slice(0, n).trim(); }

/* One way in for every kind. */
function buildPayload(kind, fields) {
  const f = fields || {};
  if (kind === 'link') return inspectLink(f.url, f.clean !== false);
  if (kind === 'wifi') return buildWifi(f);
  if (kind === 'contact') return buildContact(f);
  if (kind === 'event') return buildEvent(f);
  if (kind === 'message') return buildMessage(f);
  if (kind === 'email') return buildEmail(f);
  if (kind === 'phone') return buildPhone(f);
  if (kind === 'pay') return buildPay(f);
  const text = String(f.text || '').replace(/\r\n/g, '\n').trim();
  return { text, notes: text.length > 300 ? [{ id: 'long', say: 'That is a lot of text for one code. A link to a page would be easier to scan.' }] : [], problems: text ? [] : [{ id: 'empty', say: 'Type the words the code should show.' }] };
}

/* ---- reading it back: what will a phone do with this? ---- */
function unfoldFields(text) {
  const out = [];
  for (const line of text.replace(/\r\n[ \t]/g, '').split(/\r?\n/)) {
    const m = /^([A-Za-z-]+)((?:;[^:]*)?):(.*)$/.exec(line);
    if (m) out.push({ key: m[1].toUpperCase(), opts: m[2].toUpperCase(), value: m[3].replace(/\\([;,:n\\])/gi, (e, c) => (/n/i.test(c) ? '\n' : c)), raw: m[3] });
  }
  return out;
}
function splitEscaped(s) {
  const out = [''];
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '\\' && i + 1 < s.length) out[out.length - 1] += s[++i];
    else if (s[i] === ';') out.push('');
    else out[out.length - 1] += s[i];
  }
  return out;
}
function readStamp(v) {
  const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?/.exec(v || '');
  if (!m) return v || '';
  return +m[3] + ' ' + (MONTHS[m[2] - 1] || m[2]) + ' ' + m[1] + (m[4] ? ' at ' + m[4] + ':' + m[5] : '') + (/Z$/.test(v) ? ' UTC' : '');
}
function readTlv(s) {
  const out = {};
  for (let i = 0; i + 4 <= s.length;) {
    const id = s.slice(i, i + 2);
    const len = parseInt(s.slice(i + 2, i + 4), 10);
    if (!/^\d\d$/.test(id) || isNaN(len) || i + 4 + len > s.length) return null;
    out[id] = s.slice(i + 4, i + 4 + len);
    i += 4 + len;
  }
  return out;
}
function explain(text) {
  const t = String(text);
  const lines = [];
  const add = (label, value) => { if (value) lines.push([label, value]); };
  const done = (kind, does, extra) => Object.assign({ kind, does, lines, notes: [] }, extra || {});
  if (/^https?:\/\//i.test(t)) {
    let u;
    try { u = new URL(t); } catch (e) { return done('text', 'Shows text that looks like a link, but the address is not complete.'); }
    const look = inspectLink(t, false);
    add('Address', t);
    if (u.hostname === 'wa.me') return done('message', 'Opens WhatsApp with a message ready to send.', { notes: [] });
    return done('link', 'Opens ' + u.hostname.replace(/^www\./, '') + ' in the browser.', { notes: look.notes.concat(look.problems).filter(n => n.id !== 'trackers' || n.bare) });
  }
  if (/^WIFI:/i.test(t)) {
    const f = {};
    for (const part of splitRaw(t.slice(5))) { const m = /^([A-Z0-9]+):([\s\S]*)$/i.exec(part); if (m) f[m[1].toUpperCase()] = splitEscaped(m[2])[0]; }
    add('Network', f.S); add('Password', f.P); add('Security', f.T === 'nopass' || !f.T ? 'None' : f.T);
    return done('wifi', 'Joins the Wi-Fi network “' + (f.S || '') + '”.', { fields: { ssid: f.S || '', password: f.P || '', security: f.T === 'nopass' ? 'nopass' : f.T === 'WEP' ? 'WEP' : 'WPA', hidden: /^true$/i.test(f.H || '') } });
  }
  if (/^BEGIN:VCARD/i.test(t)) {
    const f = unfoldFields(t);
    const get = k => (f.find(x => x.key === k) || {}).value;
    add('Name', get('FN')); add('Organisation', (get('ORG') || '').replace(/;+$/, '')); add('Role', get('TITLE'));
    for (const x of f) if (x.key === 'TEL') add(/WORK/.test(x.opts) ? 'Work phone' : 'Phone', x.value);
    add('Email', get('EMAIL')); add('Website', get('URL')); add('Address', (get('ADR') || '').split(';').filter(Boolean).join(', ')); add('Note', get('NOTE'));
    return done('contact', 'Offers to save ' + (get('FN') || 'a contact') + ' to contacts.');
  }
  if (/^MECARD:/i.test(t)) {
    for (const part of splitRaw(t.slice(7))) { const m = /^([A-Z]+):([\s\S]*)$/i.exec(part); if (m) add({ N: 'Name', TEL: 'Phone', EMAIL: 'Email', URL: 'Website', ADR: 'Address', ORG: 'Organisation', NOTE: 'Note' }[m[1].toUpperCase()] || m[1], splitEscaped(m[2])[0]); }
    return done('contact', 'Offers to save a contact.');
  }
  if (/BEGIN:VEVENT/i.test(t)) {
    const f = unfoldFields(t);
    const get = k => (f.find(x => x.key === k) || {}).value;
    add('Event', get('SUMMARY')); add('Starts', readStamp(get('DTSTART')));
    add('Ends', readStamp(get('DTEND'))); add('Place', get('LOCATION')); add('Notes', get('DESCRIPTION'));
    return done('event', 'Offers to add “' + (get('SUMMARY') || 'an event') + '” to the calendar.');
  }
  if (/^mailto:/i.test(t)) {
    const [to, q] = t.slice(7).split('?');
    add('To', decodeURIComponentSafe(to));
    for (const p of (q || '').split('&')) { const [k, v] = p.split('='); if (v) add({ subject: 'Subject', body: 'Message' }[k.toLowerCase()] || k, decodeURIComponentSafe(v)); }
    return done('email', 'Starts an email to ' + decodeURIComponentSafe(to) + '.');
  }
  if (/^tel:/i.test(t)) { add('Number', t.slice(4)); return done('phone', 'Offers to call ' + t.slice(4) + '.'); }
  if (/^(smsto|sms):/i.test(t)) {
    const m = /^smsto:([^:]*):?([\s\S]*)$/i.exec(t) || /^sms:([^?]*)(?:\?body=([\s\S]*))?$/i.exec(t) || [];
    add('Number', m[1]); add('Message', /^sms:/i.test(t) ? decodeURIComponentSafe(m[2] || '') : m[2]);
    return done('message', 'Starts a text message to ' + (m[1] || 'a number') + '.');
  }
  if (/^geo:/i.test(t)) { add('Place', t.slice(4)); return done('place', 'Opens a map.'); }
  if (/^BCD\r?\n00[12]/.test(t)) {
    const l = t.split(/\r?\n/);
    add('Pay', l[5]); add('IBAN', l[6]); add('Amount', (l[7] || '').replace(/^EUR/, '€')); add('Message', l[10] || l[9]);
    return done('pay', 'Fills in a bank transfer in euros to ' + (l[5] || 'an account') + '.', { notes: ibanOk(l[6] || '') ? [] : [{ id: 'iban', say: 'The IBAN in this code does not add up.' }] });
  }
  if (/^SPD\*/.test(t)) {
    const f = {};
    for (const p of t.split('*').slice(2)) { const i = p.indexOf(':'); if (i > 0) f[p.slice(0, i)] = decodeURIComponentSafe(p.slice(i + 1)); }
    add('Account', f.ACC); add('Amount', f.AM && f.AM + ' ' + (f.CC || 'CZK')); add('Name', f.RN); add('Variable symbol', f['X-VS']); add('Message', f.MSG); add('Due', f.DT && readStamp(f.DT));
    return done('pay', 'Fills in a Czech bank payment.', { notes: ibanOk((f.ACC || '').split('+')[0]) ? [] : [{ id: 'iban', say: 'The account in this code does not add up.' }] });
  }
  if (/^000201/.test(t) && /6304[0-9A-F]{4}$/i.test(t)) {
    const f = readTlv(t) || {};
    const ok = crc16(t.slice(0, -4)) === t.slice(-4).toUpperCase();
    const slot = Object.keys(f).find(k => k >= '26' && k <= '51' && /SG\.PAYNOW/i.test(f[k]));
    const pn = slot ? readTlv(f[slot]) || {} : {};
    add('Pay to', f['59']); add(pn['01'] === '0' ? 'Mobile' : 'UEN', pn['02']); add('Amount', f['54'] && (f['53'] === '702' ? 'S$' : '') + f['54']); add('Reference', (readTlv(f['62'] || '') || {})['01']); add('Valid until', pn['04'] && readStamp(pn['04']));
    return done('pay', slot ? 'Fills in a PayNow payment in Singapore.' : 'Fills in a payment in a banking app (merchant-presented format).', { notes: ok ? [] : [{ id: 'crc', say: 'The checksum at the end is wrong, so banking apps will refuse it.' }] });
  }
  add('Text', t);
  if (looksLikeLink(t)) return done('text', 'Shows “' + t.slice(0, 60) + '” as text. Some phones will not open it, because https:// is missing.', { notes: [{ id: 'bare-link', say: 'Add https:// so every phone opens it as a page.' }] });
  return done('text', 'Shows ' + (t.length > 60 ? 'a piece of text.' : '“' + t + '”.'));
}
// Splits on unescaped semicolons but keeps the escapes for later.
function splitRaw(s) {
  const out = [''];
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '\\' && i + 1 < s.length) { out[out.length - 1] += s[i] + s[i + 1]; i++; }
    else if (s[i] === ';') out.push('');
    else out[out.length - 1] += s[i];
  }
  return out.filter(Boolean);
}

/* Payload in, code out, with each payment scheme's own rules respected. */
function codeFor(payload, opts) {
  const o = Object.assign({}, opts, payload.rules || {});
  const c = makeCode(payload.text, o);
  if (o.maxVersion && c.version > o.maxVersion) {
    const e = new Error('That is more than this kind of payment code may hold. Shorten the message.');
    e.code = 'too-long';
    throw e;
  }
  return c;
}
