// ---------------------------------------------------------------------------
// Mailboxes (mbox in its mboxo, mboxrd and Takeout forms), Apple .emlx, zips

const FROM_LINE = /^From \S+ +(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* +)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* +\d{1,2} +\d{1,2}:\d{2}(?::\d{2})?(?: +[+-]\d{4}| +[A-Z]{2,5})? +\d{4}/;

// Finds where each message starts. Works on one buffer or on chunks of a very
// large file pushed in order, so a 10 GB mailbox never has to sit in memory.
class MboxScanner {
  constructor() {
    this.starts = []; this.loose = []; this.carry = new Uint8Array(0); this.carryBase = 0;
    this.prevBlank = true; this.size = 0;
  }
  push(chunk, base) {
    const data = this.carry.length ? concat([this.carry, chunk]) : chunk;
    const dataBase = this.carry.length ? this.carryBase : base;
    let ls = 0;
    for (;;) {
      const nl = data.indexOf(10, ls);
      if (nl < 0) break;
      this.line(data, ls, nl, dataBase);
      ls = nl + 1;
    }
    this.carry = data.slice(ls);
    this.carryBase = dataBase + ls;
    this.size = base + chunk.length;
  }
  line(data, ls, le, base) {
    if (data[ls] === 70 && data[ls + 1] === 114 && data[ls + 2] === 111 && data[ls + 3] === 109 && data[ls + 4] === 32) {
      if (this.prevBlank) {
        const text = latin1(data, ls, Math.min(le, ls + 240));
        if (FROM_LINE.test(text)) this.starts.push(base + ls);
        else if (/^From \S+.*\d{4}\s*$/.test(text)) this.loose.push(base + ls);
      }
    }
    const len = le - ls;
    this.prevBlank = len === 0 || (len === 1 && data[ls] === 13);
  }
  finish() {
    if (this.carry.length) { this.line(concat([this.carry, new Uint8Array([10])]), 0, this.carry.length, this.carryBase); }
    let starts = this.starts;
    // A mailbox with odd separator lines: fall back to looser ones if they explain the file better.
    if (this.loose.length > starts.length) starts = starts.concat(this.loose).sort((a, b) => a - b);
    const ranges = [];
    for (let i = 0; i < starts.length; i++) ranges.push([starts[i], i + 1 < starts.length ? starts[i + 1] : this.size]);
    return ranges;
  }
}

function looksLikeMbox(bytes) {
  const head = latin1(bytes, 0, Math.min(bytes.length, 300));
  return FROM_LINE.test(head) || /^From \S+.*\d{4}\s*\r?\n[!-9;-~]+:/.test(head);
}

// One message from a mailbox range: strip the From_ line and the blank line
// that separates it from the next, and undo ">From " quoting.
function mboxMessageBytes(bytes, start, end) {
  const nl = bytes.indexOf(10, start);
  const fromLine = latin1(bytes, start, nl < 0 ? end : nl).replace(/\r$/, '');
  let s = nl < 0 ? end : nl + 1;
  let e = end;
  if (e > s && bytes[e - 1] === 10) { e--; if (e > s && bytes[e - 1] === 13) e--; }
  const endedCleanly = end === bytes.length ? (bytes[end - 1] === 10) : true;
  let body = bytes.subarray(s, e);
  // Undo mboxrd / mboxo quoting only when it is there.
  let needs = false;
  for (let ls = 0; ls < body.length;) {
    if (body[ls] === 62) {
      let k = ls;
      while (body[k] === 62) k++;
      if (body[k] === 70 && body[k + 1] === 114 && body[k + 2] === 111 && body[k + 3] === 109 && body[k + 4] === 32) { needs = true; break; }
    }
    const nl = body.indexOf(10, ls);
    if (nl < 0) break;
    ls = nl + 1;
  }
  if (needs) {
    const out = new Uint8Array(body.length);
    let o = 0, atLine = true;
    for (let i = 0; i < body.length; i++) {
      if (atLine && body[i] === 62) {
        let k = i;
        while (body[k] === 62) k++;
        if (body[k] === 70 && body[k + 1] === 114 && body[k + 2] === 111 && body[k + 3] === 109 && body[k + 4] === 32) { atLine = false; continue; }
      }
      out[o++] = body[i];
      atLine = body[i] === 10;
    }
    body = out.subarray(0, o);
  }
  const m = /^From (\S+) +(.*)$/.exec(fromLine);
  return { bytes: body, fromLine, envelope: m ? m[1] : '', fromLineDate: m ? m[2] : '', endedCleanly };
}

function readMbox(bytes, name) {
  const sc = new MboxScanner();
  sc.push(bytes, 0);
  const ranges = sc.finish();
  const messages = [];
  ranges.forEach((r, i) => {
    const one = mboxMessageBytes(bytes, r[0], r[1]);
    const msg = messageFromMime(one.bytes, { format: 'mbox', fromLineDate: one.fromLineDate });
    msg.source = { file: name, index: i, offset: r[0] };
    if (!one.endedCleanly && !msg.flags.cutShort) { msg.flags.cutShort = true; addNote(msg, 'cut-short'); }
    messages.push(msg);
  });
  return messages;
}

function readEmlx(bytes, name) {
  const nl = bytes.indexOf(10);
  const n = parseInt(latin1(bytes, 0, nl < 0 ? 0 : nl).trim(), 10);
  const start = nl + 1;
  const end = isNaN(n) ? bytes.length : Math.min(bytes.length, start + n);
  const msg = messageFromMime(bytes.subarray(start, end), { format: 'emlx' });
  const plist = latin1(bytes, end, Math.min(bytes.length, end + 4096));
  const m = /<key>flags<\/key>\s*<integer>(\d+)<\/integer>/.exec(plist);
  if (m && (Number(m[1]) % 4) >= 2) { msg.flags.deleted = true; addNote(msg, 'deleted'); }
  if (/\.partial\.emlx$/i.test(name || '')) addNote(msg, 'emlx-partial');
  return msg;
}

// ---------------------------------------------------------------------------
// Zip archives

// The zip format's own default for names: IBM code page 437 (which browsers do not decode).
const CP437_HIGH = '\u00C7\u00FC\u00E9\u00E2\u00E4\u00E0\u00E5\u00E7\u00EA\u00EB\u00E8\u00EF\u00EE\u00EC\u00C4\u00C5' +
  '\u00C9\u00E6\u00C6\u00F4\u00F6\u00F2\u00FB\u00F9\u00FF\u00D6\u00DC\u00A2\u00A3\u00A5\u20A7\u0192' +
  '\u00E1\u00ED\u00F3\u00FA\u00F1\u00D1\u00AA\u00BA\u00BF\u2310\u00AC\u00BD\u00BC\u00A1\u00AB\u00BB' +
  '\u2591\u2592\u2593\u2502\u2524\u2561\u2562\u2556\u2555\u2563\u2551\u2557\u255D\u255C\u255B\u2510' +
  '\u2514\u2534\u252C\u251C\u2500\u253C\u255E\u255F\u255A\u2554\u2569\u2566\u2560\u2550\u256C\u2567' +
  '\u2568\u2564\u2565\u2559\u2558\u2552\u2553\u256B\u256A\u2518\u250C\u2588\u2584\u258C\u2590\u2580' +
  '\u03B1\u00DF\u0393\u03C0\u03A3\u03C3\u00B5\u03C4\u03A6\u0398\u03A9\u03B4\u221E\u03C6\u03B5\u2229' +
  '\u2261\u00B1\u2265\u2264\u2320\u2321\u00F7\u2248\u00B0\u2219\u00B7\u221A\u207F\u00B2\u25A0\u00A0';

function cp437(bytes) {
  let s = '';
  for (const b of bytes) s += b < 128 ? String.fromCharCode(b) : CP437_HIGH[b - 128];
  return s;
}

// Where a zip's central directory is, read from its last bytes alone (tail
// starts at tailStart in the file), so a 20 GB Takeout zip is never loaded whole.
function zipEndInfo(tail, tailStart) {
  tailStart = tailStart || 0;
  const min = Math.max(0, tail.length - 65557);
  let eocd = -1;
  for (let i = tail.length - 22; i >= min; i--) {
    if (tail[i] === 0x50 && tail[i + 1] === 0x4B && tail[i + 2] === 5 && tail[i + 3] === 6) { eocd = i; break; }
  }
  if (eocd < 0) return { error: 'no-directory' };
  let count = u16(tail, eocd + 10), cdSize = u32(tail, eocd + 12), cdOffset = u32(tail, eocd + 16);
  if (count === 0xFFFF || cdOffset === 0xFFFFFFFF) {
    const loc = eocd - 20;
    if (loc >= 0 && u32(tail, loc) === 0x07064B50) {
      const rec = u64(tail, loc + 8), r = rec - tailStart;
      if (r < 0 || r + 56 > tail.length) return { zip64At: rec, error: null };
      if (u32(tail, r) === 0x06064B50) { count = u64(tail, r + 32); cdSize = u64(tail, r + 40); cdOffset = u64(tail, r + 48); }
    }
  }
  return { count, cdSize, cdOffset, error: null };
}

function zip64EndInfo(rec) {
  if (rec.length < 56 || u32(rec, 0) !== 0x06064B50) return { error: 'no-directory' };
  return { count: u64(rec, 32), cdSize: u64(rec, 40), cdOffset: u64(rec, 48), error: null };
}

// The entries of a central directory starting at `at` in bytes.
function centralDirectory(bytes, at, count) {
  const entries = [];
  let p = at;
  for (let k = 0; k < count && p + 46 <= bytes.length; k++) {
    if (u32(bytes, p) !== 0x02014B50) break;
    const flags = u16(bytes, p + 8), method = u16(bytes, p + 10);
    let csize = u32(bytes, p + 20), usize = u32(bytes, p + 24);
    const nlen = u16(bytes, p + 28), xlen = u16(bytes, p + 30), clen = u16(bytes, p + 32);
    let offset = u32(bytes, p + 42);
    const nameBytes = bytes.subarray(p + 46, p + 46 + nlen);
    const name = (flags & 0x800) || isValidUtf8(nameBytes) ? getDecoder('utf-8').decode(nameBytes) : cp437(nameBytes);
    let x = p + 46 + nlen;
    const xend = x + xlen;
    while (x + 4 <= xend) {
      const id = u16(bytes, x), sz = u16(bytes, x + 2);
      if (id === 1) {
        let q = x + 4;
        if (usize === 0xFFFFFFFF) { usize = u64(bytes, q); q += 8; }
        if (csize === 0xFFFFFFFF) { csize = u64(bytes, q); q += 8; }
        if (offset === 0xFFFFFFFF) { offset = u64(bytes, q); q += 8; }
      }
      x += 4 + sz;
    }
    entries.push({ name, method, csize, usize, offset, encrypted: !!(flags & 1), dir: /\/$/.test(name) });
    p = xend + clen;
  }
  return entries;
}

function listZip(bytes) {
  const info = zipEndInfo(bytes, 0);
  if (info.error || info.zip64At !== undefined) return { entries: [], error: 'no-directory' };
  return { entries: centralDirectory(bytes, info.cdOffset, info.count), error: null };
}

// Where an entry's data starts, from the 30-byte local header at entry.offset.
function localDataStart(head, offset) {
  if (head.length < 30 || u32(head, 0) !== 0x04034B50) return -1;
  return offset + 30 + u16(head, 26) + u16(head, 28);
}

async function streamToBytes(stream) {
  const reader = stream.getReader();
  const chunks = [];
  for (;;) {
    const r = await reader.read();
    if (r.done) break;
    chunks.push(r.value);
  }
  return concat(chunks);
}

async function inflateRaw(bytes) {
  return streamToBytes(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw')));
}

async function deflateRaw(bytes) {
  return streamToBytes(new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate-raw')));
}

async function zipEntryData(bytes, entry) {
  if (entry.encrypted) throw new Error('locked-zip');
  const p = entry.offset;
  if (u32(bytes, p) !== 0x04034B50) throw new Error('damaged-zip');
  const start = p + 30 + u16(bytes, p + 26) + u16(bytes, p + 28);
  const data = bytes.subarray(start, start + entry.csize);
  if (entry.method === 0) return data;
  if (entry.method === 8) return inflateRaw(data);
  throw new Error('zip-method');
}

function dosDateTime(ms) {
  const d = new Date(ms || Date.UTC(2026, 0, 1));
  const year = Math.max(1980, d.getUTCFullYear());
  return {
    time: (d.getUTCHours() << 11) | (d.getUTCMinutes() << 5) | (d.getUTCSeconds() >> 1),
    date: ((year - 1980) << 9) | ((d.getUTCMonth() + 1) << 5) | d.getUTCDate(),
  };
}

// A zip written one file at a time: add() returns the bytes for that file at
// once (so the page can hand them to a Blob and let go of them) and finish()
// returns the directory. Switches to ZIP64 when sizes or counts need it.
const le16 = v => [v & 0xFF, (v >> 8) & 0xFF];
const le32 = v => [v & 0xFF, (v >>> 8) & 0xFF, (v >>> 16) & 0xFF, (v >>> 24) & 0xFF];
const le64 = v => le32(v >>> 0).concat(le32(Math.floor(v / 4294967296)));

class ZipWriter {
  constructor(opts) {
    opts = opts || {};
    this.canDeflate = opts.deflate !== false && typeof CompressionStream !== 'undefined';
    this.central = [];
    this.offset = 0;
    this.count = 0;
  }
  async add(path, data, ms) {
    const name = utf8Bytes(path);
    const crc = crc32(data);
    let body = data, method = 0;
    if (this.canDeflate && data.length > 64 && !/\.(zip|png|jpe?g|gif|webp|mp[34]|docx|xlsx|pptx|gz)$/i.test(path)) {
      const z = await deflateRaw(data);
      if (z.length < data.length) { body = z; method = 8; }
    }
    const dt = dosDateTime(ms);
    const offset = this.offset;
    const big = offset > 0xFFFFFFF0 || body.length > 0xFFFFFFF0 || data.length > 0xFFFFFFF0;
    const extraLocal = big ? [1, 0, 16, 0].concat(le64(data.length), le64(body.length)) : [];
    const local = new Uint8Array([].concat(le32(0x04034B50), le16(big ? 45 : 20), le16(0x800), le16(method), le16(dt.time), le16(dt.date),
      le32(crc), le32(big ? 0xFFFFFFFF : body.length), le32(big ? 0xFFFFFFFF : data.length), le16(name.length), le16(extraLocal.length)));
    const extraCentral = big ? [1, 0, 24, 0].concat(le64(data.length), le64(body.length), le64(offset)) : [];
    this.central.push(concat([new Uint8Array([].concat(le32(0x02014B50), le16(big ? 45 : 20), le16(big ? 45 : 20), le16(0x800), le16(method),
      le16(dt.time), le16(dt.date), le32(crc), le32(big ? 0xFFFFFFFF : body.length), le32(big ? 0xFFFFFFFF : data.length),
      le16(name.length), le16(extraCentral.length), le16(0), le16(0), le16(0), le32(0), le32(big ? 0xFFFFFFFF : offset))), name, new Uint8Array(extraCentral)]));
    this.offset += local.length + name.length + extraLocal.length + body.length;
    this.count++;
    return [local, name, new Uint8Array(extraLocal), body];
  }
  finish() {
    const cd = concat(this.central);
    const n = this.count, offset = this.offset;
    const zip64 = n > 0xFFFE || offset > 0xFFFFFFF0;
    const out = [cd];
    if (zip64) {
      const rec = offset + cd.length;
      out.push(new Uint8Array([].concat(le32(0x06064B50), le64(44), le16(45), le16(45), le32(0), le32(0), le64(n), le64(n), le64(cd.length), le64(offset))));
      out.push(new Uint8Array([].concat(le32(0x07064B50), le32(0), le64(rec), le32(1))));
    }
    out.push(new Uint8Array([].concat(le32(0x06054B50), le16(0), le16(0), le16(zip64 ? 0xFFFF : n), le16(zip64 ? 0xFFFF : n),
      le32(cd.length), le32(zip64 ? 0xFFFFFFFF : offset), le16(0))));
    return out;
  }
  // A file too big to hold, written as it is read and stored as it is. The
  // caller keeps the bytes more() returns; end() gives the header, which goes
  // in front of them, once the size and checksum are known. No data
  // descriptor, so every unzip tool reads it.
  start(path, ms) {
    const name = utf8Bytes(path);
    this.cur = { name, dt: dosDateTime(ms), offset: this.offset, crc: 0, size: 0 };
    this.offset += 30 + name.length + 20;
  }
  more(bytes) {
    const c = this.cur;
    c.crc = crc32(bytes, c.crc);
    c.size += bytes.length;
    this.offset += bytes.length;
    return bytes;
  }
  end() {
    const c = this.cur;
    this.cur = null;
    const local = new Uint8Array([].concat(le32(0x04034B50), le16(45), le16(0x800), le16(0), le16(c.dt.time), le16(c.dt.date),
      le32(c.crc), le32(0xFFFFFFFF), le32(0xFFFFFFFF), le16(c.name.length), le16(20)));
    const extraLocal = new Uint8Array([1, 0, 16, 0].concat(le64(c.size), le64(c.size)));
    const extra = [1, 0, 24, 0].concat(le64(c.size), le64(c.size), le64(c.offset));
    this.central.push(concat([new Uint8Array([].concat(le32(0x02014B50), le16(45), le16(45), le16(0x800), le16(0),
      le16(c.dt.time), le16(c.dt.date), le32(c.crc), le32(0xFFFFFFFF), le32(0xFFFFFFFF), le16(c.name.length), le16(extra.length),
      le16(0), le16(0), le16(0), le32(0), le32(0xFFFFFFFF))), c.name, new Uint8Array(extra)]));
    this.count++;
    return [local, c.name, extraLocal];
  }
  get size() { return this.offset; }
}

// Write a whole zip. files: [{path, data, ms}]. Returns an array of byte chunks.
async function writeZip(files, opts) {
  opts = opts || {};
  const z = new ZipWriter(opts);
  let chunks = [];
  for (let i = 0; i < files.length; i++) {
    if (opts.onProgress) opts.onProgress(i, files.length);
    chunks = chunks.concat(await z.add(files[i].path, files[i].data, files[i].ms));
  }
  return chunks.concat(z.finish());
}
