// ---------------------------------------------------------------------------
// Header blocks, encoded words, parameters, addresses and dates

// Find where the header block ends. Returns {headerEnd, bodyStart}; headers
// run from `start` to headerEnd, the body from bodyStart.
function findHeaderEnd(bytes, start, end) {
  end = end === undefined ? bytes.length : end;
  let i = start;
  if (bytes[i] === 13 && bytes[i + 1] === 10) return { headerEnd: start, bodyStart: start + 2 };
  if (bytes[i] === 10) return { headerEnd: start, bodyStart: start + 1 };
  while (i < end) {
    if (bytes[i] === 10) {
      if (bytes[i + 1] === 10) return { headerEnd: i + 1, bodyStart: i + 2 };
      if (bytes[i + 1] === 13 && bytes[i + 2] === 10) return { headerEnd: i + 1, bodyStart: i + 3 };
    }
    i++;
  }
  return { headerEnd: end, bodyStart: end };
}

function headerTextFromBytes(bytes) {
  if (!hasHighBytes(bytes)) return latin1(bytes);
  if (isValidUtf8(bytes)) return getDecoder('utf-8').decode(bytes);
  return getDecoder('windows-1252').decode(bytes);
}

// Parse a header block into an ordered list of {name, lname, value}.
function parseHeaderText(text) {
  const lines = text.split(/\r?\n/);
  const out = [];
  for (let k = 0; k < lines.length; k++) {
    const line = lines[k];
    if (!line.length) continue;
    if ((line[0] === ' ' || line[0] === '\t') && out.length) {
      out[out.length - 1].value += line.replace(/\r$/, '');
      continue;
    }
    const colon = line.indexOf(':');
    if (colon > 0 && /^[!-9;-~]+$/.test(line.slice(0, colon).trim())) {
      const name = line.slice(0, colon).trim();
      out.push({ name, lname: name.toLowerCase(), value: line.slice(colon + 1).replace(/\r$/, '') });
    } else if (k === 0 && line.startsWith('From ')) {
      continue; // a mbox separator left at the top of a saved message
    } else if (out.length) {
      out[out.length - 1].value += ' ' + line.trim();
    }
  }
  for (const h of out) h.value = h.value.trim();
  return out;
}

function headerGet(headers, lname) {
  for (const h of headers) if (h.lname === lname) return h.value;
  return null;
}

function headerAll(headers, lname) {
  return headers.filter(h => h.lname === lname).map(h => h.value);
}

function qDecode(s) {
  const out = [];
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === '_') out.push(32);
    else if (c === '=' && i + 2 < s.length + 0 && hexVal(s.charCodeAt(i + 1)) >= 0 && hexVal(s.charCodeAt(i + 2)) >= 0) {
      out.push((hexVal(s.charCodeAt(i + 1)) << 4) | hexVal(s.charCodeAt(i + 2)));
      i += 2;
    } else out.push(s.charCodeAt(i) & 0xFF);
  }
  return new Uint8Array(out);
}

// RFC 2047 encoded words. Adjacent words in the same character set are joined
// as bytes first, because mail programs often split one character across two.
function decodeWords(s) {
  if (!s || s.indexOf('=?') < 0) return s || '';
  const re = /=\?([^?\s]+)\?([bBqQ])\?([^?\s]*)\?=/g;
  let out = '', last = 0, m, pending = null;
  const flush = () => {
    if (pending) { out += decodeText(concat(pending.bytes), pending.charset).text; pending = null; }
  };
  while ((m = re.exec(s))) {
    const between = s.slice(last, m.index);
    if (!(pending && /^[ \t\r\n]*$/.test(between))) { flush(); out += between; }
    const charset = m[1].split('*')[0];
    const bytes = m[2].toUpperCase() === 'B' ? base64Decode(m[3]).bytes : qDecode(m[3]);
    if (pending && normaliseCharset(pending.charset) === normaliseCharset(charset)) pending.bytes.push(bytes);
    else { flush(); pending = { charset, bytes: [bytes] }; }
    last = re.lastIndex;
  }
  flush();
  return out + s.slice(last);
}

function unquote(v) {
  v = v.trim();
  if (v.length >= 2 && v[0] === '"' && v[v.length - 1] === '"') v = v.slice(1, -1);
  else if (v[0] === '"') v = v.slice(1);
  return v.replace(/\\(.)/g, '$1');
}

function pctBytes(s) {
  const out = [];
  for (let i = 0; i < s.length; i++) {
    if (s[i] === '%' && hexVal(s.charCodeAt(i + 1)) >= 0 && hexVal(s.charCodeAt(i + 2)) >= 0) {
      out.push((hexVal(s.charCodeAt(i + 1)) << 4) | hexVal(s.charCodeAt(i + 2)));
      i += 2;
    } else {
      const cp = s.codePointAt(i);
      for (const x of utf8Bytes(String.fromCodePoint(cp))) out.push(x);
      if (cp > 0xFFFF) i++;
    }
  }
  return new Uint8Array(out);
}

// Content-Type and Content-Disposition: the main value and its parameters,
// including RFC 2231 continuations and character sets.
function parseParams(value) {
  const parts = [];
  let cur = '', q = false;
  for (let i = 0; i < (value || '').length; i++) {
    const ch = value[i];
    if (q && ch === '\\') { cur += ch + (value[i + 1] || ''); i++; continue; }
    if (ch === '"') q = !q;
    if (ch === ';' && !q) { parts.push(cur); cur = ''; } else cur += ch;
  }
  parts.push(cur);
  const main = (parts.shift() || '').trim().toLowerCase().replace(/\s+/g, '');
  const plain = Object.create(null), star = Object.create(null), cont = Object.create(null);
  for (const p of parts) {
    const eq = p.indexOf('=');
    if (eq < 0) continue;
    const k = p.slice(0, eq).trim().toLowerCase();
    let v = p.slice(eq + 1).trim();
    const quoted = v[0] === '"';
    if (quoted) v = unquote(v);
    const m = /^([^*]+)\*(\d+)(\*?)$/.exec(k);
    if (m) {
      (cont[m[1]] = cont[m[1]] || Object.create(null))[+m[2]] = { v, enc: !!m[3] };
    } else if (k.endsWith('*')) {
      const bits = v.split("'");
      if (bits.length >= 3) star[k.slice(0, -1)] = decodeText(pctBytes(bits.slice(2).join("'")), bits[0] || 'utf-8').text;
      else star[k.slice(0, -1)] = decodeText(pctBytes(v), 'utf-8').text;
    } else if (!(k in plain)) {
      plain[k] = decodeWords(v);
    }
  }
  const params = Object.assign(Object.create(null), plain, star);
  for (const name in cont) {
    const pieces = cont[name];
    const idxs = Object.keys(pieces).map(Number).sort((a, b) => a - b);
    let charset = 'utf-8';
    const bytes = [];
    idxs.forEach((n, j) => {
      let { v, enc: isEnc } = pieces[n];
      if (isEnc) {
        if (j === 0) {
          const bits = v.split("'");
          if (bits.length >= 3) { charset = bits[0] || 'utf-8'; v = bits.slice(2).join("'"); }
        }
        bytes.push(pctBytes(v));
      } else {
        bytes.push(utf8Bytes(v));
      }
    });
    params[name] = decodeWords(decodeText(concat(bytes), charset).text);
  }
  return { value: main, params };
}

// Address lists: "Name" <a@b>, a@b (Name), groups, undisclosed-recipients:;
function parseAddressList(value) {
  const out = [];
  if (!value) return out;
  let cur = '', q = false, angle = 0, comment = 0;
  const finish = () => {
    const one = parseMailbox(cur);
    if (one) out.push(one);
    cur = '';
  };
  for (let i = 0; i < value.length; i++) {
    const ch = value[i];
    if (q) {
      cur += ch;
      if (ch === '\\') { cur += value[i + 1] || ''; i++; } else if (ch === '"') q = false;
      continue;
    }
    if (comment) {
      cur += ch;
      if (ch === '(') comment++; else if (ch === ')') comment--;
      continue;
    }
    if (ch === '"') { q = true; cur += ch; continue; }
    if (ch === '(') { comment = 1; cur += ch; continue; }
    if (ch === '<') angle++;
    if (ch === '>') angle = Math.max(0, angle - 1);
    if (!angle && ch === ',') { finish(); continue; }
    if (!angle && ch === ';') { finish(); continue; }
    if (!angle && ch === ':' && cur.indexOf('@') < 0) { cur = ''; continue; } // group name
    cur += ch;
  }
  finish();
  return out;
}

function parseMailbox(s) {
  s = s.trim();
  if (!s) return null;
  const comments = [];
  let bare = '';
  let q = false, depth = 0, cbuf = '';
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (depth) {
      if (ch === '(') depth++;
      if (ch === ')') { depth--; if (!depth) { comments.push(cbuf); cbuf = ''; continue; } }
      cbuf += ch;
      continue;
    }
    if (!q && ch === '(') { depth = 1; continue; }
    if (q && ch === '\\') { bare += ch + (s[i + 1] || ''); i++; continue; }
    if (ch === '"') q = !q;
    bare += ch;
  }
  const lt = bare.lastIndexOf('<');
  let name = '', address = '';
  if (lt >= 0) {
    const gt = bare.indexOf('>', lt);
    address = bare.slice(lt + 1, gt < 0 ? undefined : gt).trim();
    address = address.replace(/^(@[^:]+:)/, '');
    name = unquote(bare.slice(0, lt).trim());
  } else {
    address = bare.replace(/"/g, '').trim();
    name = comments.join(' ').trim();
  }
  if (!address && !name) return null;
  if (address.indexOf('@') < 0 && lt < 0) { name = unquote(bare.trim()); address = ''; }
  name = decodeWords(name).replace(/\s+/g, ' ').trim();
  if (name === address) name = '';
  return { name, address };
}

function formatAddress(a) {
  if (!a) return '';
  if (a.name && a.address) return a.name + ' <' + a.address + '>';
  return a.name || a.address || '';
}

const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
const ZONES = {
  ut: 0, utc: 0, gmt: 0, z: 0, est: -300, edt: -240, cst: -360, cdt: -300, mst: -420, mdt: -360,
  pst: -480, pdt: -420, bst: 60, cet: 60, cest: 120, met: 60, mest: 120, eet: 120, eest: 180,
};

function zoneMinutes(z) {
  if (!z) return null;
  const m = /^([+-])(\d{2}):?(\d{2})$/.exec(z);
  if (m) {
    const v = (+m[2]) * 60 + (+m[3]);
    return m[1] === '-' ? -v : v;
  }
  const k = z.toLowerCase();
  return k in ZONES ? ZONES[k] : null;
}

function fullYear(y) {
  y = +y;
  if (y < 50) return 2000 + y;
  if (y < 1000) return 1900 + y;
  return y;
}

// Returns {ms, offset (minutes east of UTC), guessed} or null.
function parseDate(str) {
  if (!str) return null;
  const s = String(str).replace(/\([^)]*\)/g, ' ').replace(/\s+/g, ' ').trim();
  let y, mo, d, h, mi, sec, zone, guessed = false, m;
  if ((m = /(\d{1,2})[ -]([A-Za-z]{3})[A-Za-z]*\.?[ -](\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*([+-]\d{2}:?\d{2}|[A-Za-z]{1,5})?/.exec(s))) {
    [, d, mo, y, h, mi, sec, zone] = m;
  } else if ((m = /([A-Za-z]{3})[A-Za-z]* +(\d{1,2}) +(\d{1,2}):(\d{2})(?::(\d{2}))? +(?:([+-]\d{4}|[A-Z]{2,5}) +)?(\d{4})/.exec(s))) {
    [, mo, d, h, mi, sec, zone, y] = m; guessed = !zone;
  } else if ((m = /([A-Za-z]{3})[A-Za-z]*\.? (\d{1,2}),? (\d{4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\s*([+-]\d{2}:?\d{2}|[A-Za-z]{1,5})?/.exec(s))) {
    [, mo, d, y, h, mi, sec, zone] = m; guessed = true;
  } else if ((m = /(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?/.exec(s))) {
    [, y, mo, d, h, mi, sec, zone] = m; mo = +mo - 1; guessed = true;
  } else return null;
  const month = typeof mo === 'string' ? MONTHS[mo.toLowerCase()] : mo;
  if (month === undefined) return null;
  let offset = zoneMinutes(zone);
  if (offset === null) { offset = 0; guessed = true; }
  const ms = Date.UTC(fullYear(y), month, +d, +h, +mi, +(sec || 0)) - offset * 60000;
  if (isNaN(ms) || +d < 1 || +d > 31 || +h > 23 || +mi > 59) return null;
  if (new Date(ms + offset * 60000).getUTCDate() !== +d) return null; // 31 February and the like
  return { ms, offset, guessed };
}

function pad2(n) { return String(n).padStart(2, '0'); }

// The date as the sender's clock showed it: {date:'2026-11-12', time:'10:42', zone:'+0000'}
function localParts(ms, offset) {
  const t = new Date(ms + offset * 60000);
  const sign = offset < 0 ? '-' : '+';
  const a = Math.abs(offset);
  return {
    date: t.getUTCFullYear() + '-' + pad2(t.getUTCMonth() + 1) + '-' + pad2(t.getUTCDate()),
    time: pad2(t.getUTCHours()) + ':' + pad2(t.getUTCMinutes()),
    seconds: pad2(t.getUTCSeconds()),
    zone: sign + pad2(Math.floor(a / 60)) + pad2(a % 60),
  };
}

const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function rfc2822Date(ms, offset) {
  const t = new Date(ms + offset * 60000);
  const p = localParts(ms, offset);
  return DAY_NAMES[t.getUTCDay()] + ', ' + t.getUTCDate() + ' ' + MONTH_NAMES[t.getUTCMonth()] + ' ' +
    t.getUTCFullYear() + ' ' + p.time + ':' + p.seconds + ' ' + p.zone;
}

function isoUtc(ms) {
  return new Date(ms).toISOString().replace('.000Z', 'Z');
}
