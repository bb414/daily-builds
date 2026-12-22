// ---------------------------------------------------------------------------
// Outlook's own formats: compound files (.msg), TNEF (winmail.dat) and RTF

const CFB_SIG = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];
const ENDCHAIN = 0xFFFFFFFE, FREESEC = 0xFFFFFFFF;

class FormatError extends Error {
  constructor(code, detail) { super(code); this.code = code; this.detail = detail || ''; }
}

function readCfb(bytes) {
  if (!startsWithBytes(bytes, CFB_SIG)) throw new FormatError('not-cfb');
  if (bytes.length < 512) throw new FormatError('damaged-msg', 'the file is shorter than its own header');
  const shift = u16(bytes, 0x1E);
  if (shift !== 9 && shift !== 12) throw new FormatError('damaged-msg', 'the sector size is not one Outlook uses');
  const ss = 1 << shift, per = ss / 4;
  const nFat = u32(bytes, 0x2C), dirStart = u32(bytes, 0x30), cutoff = u32(bytes, 0x38) || 4096;
  const miniFatStart = u32(bytes, 0x3C), difatStart = u32(bytes, 0x44);
  const sectorCount = Math.floor((bytes.length - ss) / ss) + ((bytes.length - ss) % ss ? 1 : 0);
  let damaged = false;
  const sector = s => {
    const off = (s + 1) * ss;
    if (s >= sectorCount || off >= bytes.length) { damaged = true; return null; }
    return bytes.subarray(off, Math.min(bytes.length, off + ss));
  };
  const fatSectors = [];
  for (let k = 0; k < 109 && fatSectors.length < nFat; k++) {
    const v = u32(bytes, 0x4C + 4 * k);
    if (v === FREESEC) break;
    fatSectors.push(v);
  }
  let ds = difatStart, guard = 0;
  while (ds !== ENDCHAIN && ds !== FREESEC && fatSectors.length < nFat && guard++ < 100000) {
    const d = sector(ds);
    if (!d) break;
    for (let k = 0; k < per - 1 && fatSectors.length < nFat; k++) fatSectors.push(u32(d, 4 * k));
    ds = u32(d, ss - 4);
  }
  const fat = new Uint32Array(fatSectors.length * per).fill(FREESEC);
  fatSectors.forEach((fs, k) => {
    const d = sector(fs);
    if (!d) return;
    for (let j = 0; j < per && 4 * j + 3 < d.length; j++) fat[k * per + j] = u32(d, 4 * j);
  });
  const readChain = (start, size, table, unit, fetch) => {
    const parts = [];
    let s = start, n = 0, got = 0;
    const limit = table.length + 1;
    while (s !== ENDCHAIN && s !== FREESEC && n++ < limit && got < size) {
      const d = fetch(s);
      if (!d) { damaged = true; break; }
      parts.push(d);
      got += d.length;
      if (s >= table.length) { damaged = true; break; }
      s = table[s];
    }
    const all = concat(parts);
    return size === Infinity ? all : all.subarray(0, Math.min(size, all.length));
  };
  const dir = readChain(dirStart, Infinity, fat, ss, sector);
  if (dir.length < 128) throw new FormatError('damaged-msg', 'its list of contents is missing, usually because the file was cut short');
  const entries = [];
  for (let o = 0; o + 128 <= dir.length; o += 128) {
    const nameLen = u16(dir, o + 0x40);
    const type = dir[o + 0x42];
    entries.push({
      name: utf16le(dir.subarray(o, o + Math.max(0, Math.min(64, nameLen) - 2))), type,
      left: u32(dir, o + 0x44), right: u32(dir, o + 0x48), child: u32(dir, o + 0x4C),
      start: u32(dir, o + 0x74), size: u32(dir, o + 0x78),
    });
  }
  if (!entries.length || entries[0].type !== 5) throw new FormatError('damaged-msg', 'its root entry is missing');
  const root = entries[0];
  const miniStream = root.start === ENDCHAIN ? new Uint8Array(0) : readChain(root.start, root.size, fat, ss, sector);
  const miniFatBytes = miniFatStart === ENDCHAIN ? new Uint8Array(0) : readChain(miniFatStart, Infinity, fat, ss, sector);
  const miniFat = new Uint32Array(Math.floor(miniFatBytes.length / 4));
  for (let k = 0; k < miniFat.length; k++) miniFat[k] = u32(miniFatBytes, 4 * k);
  const miniSector = s => {
    const off = s * 64;
    if (off >= miniStream.length) { damaged = true; return null; }
    return miniStream.subarray(off, Math.min(miniStream.length, off + 64));
  };
  const streamData = e => {
    if (e.size === 0 || e.start === ENDCHAIN) return new Uint8Array(0);
    if (e.size < cutoff) return readChain(e.start, e.size, miniFat, 64, miniSector);
    return readChain(e.start, e.size, fat, ss, sector);
  };
  const seen = new Set();
  const build = id => {
    const e = entries[id];
    const node = { name: e.name, type: e.type, children: {}, data: null };
    if (e.type === 2) {
      let cache = null;
      node.data = () => (cache || (cache = streamData(e)));
    }
    const visit = cid => {
      if (cid === FREESEC || cid >= entries.length || seen.has(cid)) return;
      seen.add(cid);
      const c = entries[cid];
      visit(c.left);
      if (c.type === 1 || c.type === 2) node.children[c.name.toUpperCase()] = build(cid);
      visit(c.right);
    };
    if (e.type === 1 || e.type === 5) visit(e.child);
    return node;
  };
  seen.add(0);
  const tree = build(0);
  return { root: tree, damaged: () => damaged };
}

// --- MAPI properties -------------------------------------------------------

const PT = { SHORT: 0x2, LONG: 0x3, FLOAT: 0x4, DOUBLE: 0x5, CURRENCY: 0x6, APPTIME: 0x7, ERROR: 0xA, BOOLEAN: 0xB,
  OBJECT: 0xD, I8: 0x14, STRING8: 0x1E, UNICODE: 0x1F, SYSTIME: 0x40, CLSID: 0x48, BINARY: 0x102 };

function filetimeMs(lo, hi) {
  const v = hi * 4294967296 + lo;
  if (!v) return null;
  return Math.round(v / 10000 - 11644473600000);
}

function msgProps(storage, kind) {
  const props = {};
  const ps = storage.children['__PROPERTIES_VERSION1.0'];
  const headerLen = kind === 'top' ? 32 : kind === 'embedded' ? 24 : 8;
  if (ps && ps.data) {
    const d = ps.data();
    for (let o = headerLen; o + 16 <= d.length; o += 16) {
      const tag = u32(d, o), type = tag & 0xFFFF, id = tag >>> 16;
      if (type === PT.LONG || type === PT.ERROR) props[id] = { type, value: i32(d, o + 8) };
      else if (type === PT.SHORT) props[id] = { type, value: u16(d, o + 8) };
      else if (type === PT.BOOLEAN) props[id] = { type, value: !!u16(d, o + 8) };
      else if (type === PT.SYSTIME) props[id] = { type, value: filetimeMs(u32(d, o + 8), u32(d, o + 12)) };
      else if (type === PT.I8) props[id] = { type, value: u64(d, o + 8) };
    }
  }
  for (const key in storage.children) {
    const m = /^__SUBSTG1\.0_([0-9A-F]{4})([0-9A-F]{4})$/.exec(key);
    if (!m) continue;
    const id = parseInt(m[1], 16), type = parseInt(m[2], 16);
    const node = storage.children[key];
    if (type === PT.OBJECT) { props[id] = { type, storage: node.type === 1 ? node : null, raw: node.data ? node.data() : null }; continue; }
    if (!node.data) continue;
    if (props[id] && props[id].type === PT.UNICODE && type === PT.STRING8) continue;
    props[id] = { type, raw: node.data() };
  }
  return props;
}

function propString(props, id, cp) {
  const p = props[id];
  if (!p || !p.raw) return '';
  if (p.type === PT.UNICODE) return utf16le(p.raw);
  if (p.type === PT.STRING8) return decodeCodepage(p.raw, cp);
  return '';
}

function propValue(props, id) { return props[id] ? props[id].value : undefined; }
function propBytes(props, id) { return props[id] && props[id].raw ? props[id].raw : null; }

function isExchangeDn(a) { return /^\/o=/i.test(a || ''); }

function messageFromMsgStorage(storage, kind, ctx) {
  ctx = ctx || { depth: 0 };
  const props = msgProps(storage, kind);
  const cp = propValue(props, 0x3FFD) || propValue(props, 0x3FDE) || ctx.codepage || 1252;
  const S = id => propString(props, id, cp);
  const msg = newMessage('msg');
  const cls = S(0x001A) || 'IPM.Note';
  msg.messageClass = cls;
  const transport = S(0x007D);
  if (transport && /\n?[A-Za-z-]+:/.test(transport)) {
    fillFromHeaders(msg, parseHeaderText(transport), {});
    msg.notes = msg.notes.filter(n => n.code !== 'no-date');
  }
  if (!msg.subject) msg.subject = S(0x0037).replace(/\s+/g, ' ').trim();
  if (!msg.from) {
    const name = S(0x0C1A) || S(0x0042);
    let address = S(0x5D01) || S(0x5D02);
    if (!address && (S(0x0C1E) || 'SMTP').toUpperCase() === 'SMTP') address = S(0x0C1F);
    if (!address && (S(0x0064) || '').toUpperCase() === 'SMTP') address = S(0x0065);
    if (isExchangeDn(address)) address = '';
    if (name || address) msg.from = { name: name === address ? '' : name, address };
  }
  const recips = [];
  for (const key of Object.keys(storage.children).sort()) {
    if (!key.startsWith('__RECIP_VERSION1.0_#')) continue;
    const rp = msgProps(storage.children[key], 'recip');
    const R = id => propString(rp, id, cp);
    let address = R(0x39FE) || R(0x3003);
    if (isExchangeDn(address)) address = R(0x39FE);
    const name = R(0x3001);
    recips.push({ type: propValue(rp, 0x0C15) || 1, a: { name: name === address ? '' : name, address } });
  }
  if (!msg.to.length && !msg.cc.length) {
    msg.to = recips.filter(r => r.type === 1).map(r => r.a);
    msg.cc = recips.filter(r => r.type === 2).map(r => r.a);
    if (!recips.length) {
      const split = s => s.split(';').map(x => x.trim()).filter(Boolean).map(n => ({ name: n, address: '' }));
      msg.to = split(S(0x0E04)); msg.cc = split(S(0x0E03));
    }
  }
  if (!msg.bcc.length) msg.bcc = recips.filter(r => r.type === 3).map(r => r.a);
  if (msg.dateMs === null) {
    const t = propValue(props, 0x0039) || propValue(props, 0x0E06) || propValue(props, 0x3007);
    if (t) { msg.dateMs = t; msg.dateOffset = 0; msg.notes = msg.notes.filter(n => n.code !== 'no-date'); }
    else addNote(msg, 'no-date');
  }
  if (!msg.messageId && S(0x1035)) msg.messageId = cleanId(S(0x1035));
  // Bodies
  let text = S(0x1000);
  let html = '';
  const hp = props[0x1013];
  if (hp && hp.raw) html = hp.type === PT.UNICODE ? utf16le(hp.raw) : decodeCodepage(hp.raw, propValue(props, 0x3FDE) || cp);
  const rtfRaw = propBytes(props, 0x1009);
  if (rtfRaw && (!html || !text)) {
    try {
      const conv = rtfConvert(decompressRtf(rtfRaw));
      if (conv.mode === 'html' && !html) { html = conv.html; addNote(msg, 'html-from-rtf'); }
      else if (!text && !html) { text = conv.text; addNote(msg, 'rtf-body'); }
    } catch (e) { /* the plain text, if any, still stands */ }
  }
  msg.text = (text || '').replace(/\r\n?/g, '\n').replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim();
  msg.html = html;
  if (!msg.text && html) { msg.text = htmlToText(html); msg.bodyFrom = 'html'; }
  // Attachments
  let n = 0;
  for (const key of Object.keys(storage.children).sort()) {
    if (!key.startsWith('__ATTACH_VERSION1.0_#')) continue;
    n++;
    const ast = storage.children[key];
    const ap = msgProps(ast, 'attach');
    const A = id => propString(ap, id, cp);
    const method = propValue(ap, 0x3705) || 1;
    let name = A(0x3707) || A(0x3704) || A(0x3001);
    const cid = A(0x3712).replace(/[<>\s]/g, '');
    const hidden = !!propValue(ap, 0x7FFE);
    if (method === 5) {
      const obj = ap[0x3701];
      if (obj && obj.storage) {
        if (ctx.depth >= MAX_DEPTH) { addNote(msg, 'nested-limit'); continue; }
        const nested = messageFromMsgStorage(obj.storage, 'embedded', { codepage: cp, depth: ctx.depth + 1 });
        const nm = (name || nested.subject || 'Attached message').replace(/\.msg$/i, '');
        const data = exportEml(nested);
        msg.attachments.push(makeAttachment(/\.eml$/i.test(nm) ? nm : nm + '.eml', 'message/rfc822', data, { nested }));
      }
      continue;
    }
    if (method === 6) { addNote(msg, 'ole-object'); continue; }
    if (method === 2 || method === 3 || method === 4 || method === 7) { addNote(msg, 'by-reference', A(0x370D) || A(0x3708)); continue; }
    const data = propBytes(ap, 0x3701) || new Uint8Array(0);
    if (!name) name = cid ? cid.split('@')[0] : 'attachment-' + n;
    const type = (A(0x370E) || typeForName(name)).toLowerCase();
    msg.attachments.push(makeAttachment(name, type, data, { cid, inline: !!cid && (hidden || html.indexOf('cid:' + cid) >= 0) }));
  }
  // Message classes that are not plain notes
  if (/^IPM\.Schedule\.Meeting|^IPM\.Appointment/i.test(cls)) { msg.kind = 'meeting'; addNote(msg, 'meeting'); }
  else if (/^IPM\.(Contact|Task|StickyNote|Activity|DistList)/i.test(cls)) { msg.kind = 'item'; addNote(msg, 'not-a-message'); }
  if (/rpmsg/i.test(cls) || msg.attachments.some(a => /\.rpmsg$/i.test(a.name))) addNote(msg, 'rights-protected');
  if (/^IPM\.Note\.SMIME/i.test(cls)) {
    const p7 = msg.attachments.find(a => /smime\.p7m$/i.test(a.name) || /multipart\/signed/i.test(a.type));
    if (/MultipartSigned/i.test(cls) && p7) {
      const inner = messageFromMime(p7.data, { format: 'msg' });
      msg.text = inner.text; msg.html = inner.html; msg.attachments = inner.attachments;
      msg.flags.signed = true; addNote(msg, 'signed');
    } else { msg.flags.encrypted = true; addNote(msg, 'encrypted'); }
  }
  return msg;
}

function readMsg(bytes) {
  const cfb = readCfb(bytes);
  if (!cfb.root.children['__PROPERTIES_VERSION1.0']) throw new FormatError('not-msg');
  const msg = messageFromMsgStorage(cfb.root, 'top', { depth: 0 });
  if (cfb.damaged()) addNote(msg, 'cut-short');
  return msg;
}

// --- TNEF -----------------------------------------------------------------

function mapiPropsFromBytes(d, cp) {
  const props = {};
  if (d.length < 4) return props;
  const count = u32(d, 0);
  let p = 4;
  const fixedSize = { 0x2: 4, 0x3: 4, 0x4: 4, 0xA: 4, 0xB: 4, 0x5: 8, 0x6: 8, 0x7: 8, 0x14: 8, 0x40: 8, 0x48: 16 };
  for (let k = 0; k < count && p + 4 <= d.length; k++) {
    const type = u16(d, p), id = u16(d, p + 2);
    p += 4;
    if (id >= 0x8000) {
      p += 16;
      const kind = u32(d, p); p += 4;
      if (kind === 0) p += 4; else { const nl = u32(d, p); p += 4 + nl + ((4 - (nl % 4)) % 4); }
    }
    const multi = (type & 0x1000) !== 0, base = type & 0x0FFF;
    if (fixedSize[base]) {
      const cnt = multi ? u32(d, p) : 1;
      if (multi) p += 4;
      const first = p;
      p += fixedSize[base] * cnt;
      if (base === PT.LONG) props[id] = { type: base, value: i32(d, first) };
      else if (base === PT.BOOLEAN || base === PT.SHORT) props[id] = { type: base, value: base === PT.BOOLEAN ? !!u16(d, first) : u16(d, first) };
      else if (base === PT.SYSTIME) props[id] = { type: base, value: filetimeMs(u32(d, first), u32(d, first + 4)) };
      continue;
    }
    if (base === PT.STRING8 || base === PT.UNICODE || base === PT.BINARY || base === PT.OBJECT) {
      const cnt = u32(d, p); p += 4;
      for (let j = 0; j < cnt && p + 4 <= d.length; j++) {
        const len = u32(d, p); p += 4;
        const raw = d.subarray(p, Math.min(d.length, p + len));
        p += len + ((4 - (len % 4)) % 4);
        if (j === 0) props[id] = { type: base, raw };
      }
      continue;
    }
    break; // a type we cannot size: stop rather than misread the rest
  }
  return props;
}

function tnefString(data, cp) {
  let end = data.length;
  while (end > 0 && data[end - 1] === 0) end--;
  return decodeCodepage(data.subarray(0, end), cp);
}

function readTnef(bytes, depth) {
  depth = depth || 0;
  const out = { attachments: [], text: '', html: '', subject: '', from: null, dateMs: null, notes: [], error: null, messageClass: '', messageId: '' };
  if (bytes.length < 6 || u32(bytes, 0) !== 0x223E9F78) { out.error = 'not-tnef'; return out; }
  let p = 6, cp = 1252, cur = null;
  const raw = [];
  let msgProps = {};
  while (p + 9 <= bytes.length) {
    const level = bytes[p], id = u32(bytes, p + 1), len = u32(bytes, p + 5);
    const data = bytes.subarray(p + 9, Math.min(bytes.length, p + 9 + len));
    if (p + 9 + len > bytes.length) out.cutShort = true;
    p += 9 + len + 2;
    if (id === 0x00069007 && data.length >= 4) cp = u32(data, 0) || 1252;
    else if (id === 0x00078008) out.messageClass = tnefString(data, cp);
    else if (id === 0x00018004) out.subject = tnefString(data, cp);
    else if (id === 0x00038005 && data.length >= 12) {
      out.dateMs = Date.UTC(u16(data, 0), u16(data, 2) - 1, u16(data, 4), u16(data, 6), u16(data, 8), u16(data, 10));
    } else if (id === 0x0002800C) out.text = tnefString(data, cp);
    else if (id === 0x00069003) raw.push(data);
    else if (id === 0x00069002 && level === 2) { cur = { title: '', data: null, props: {} }; out.attachments.push(cur); }
    else if (id === 0x00018010 && cur) cur.title = tnefString(data, cp);
    else if (id === 0x0006800F && cur) cur.data = data;
    else if (id === 0x00069005 && cur) cur.props = mapiPropsFromBytes(data, cp);
  }
  for (const r of raw) msgProps = Object.assign(msgProps, mapiPropsFromBytes(r, cp));
  const S = id => propString(msgProps, id, cp);
  if (S(0x0037)) out.subject = S(0x0037);
  const fname = S(0x0C1A) || S(0x0042), faddr = S(0x5D01) || S(0x0C1F) || S(0x0065);
  if (fname || faddr) out.from = { name: fname, address: isExchangeDn(faddr) ? '' : faddr };
  if (propValue(msgProps, 0x0039)) out.dateMs = propValue(msgProps, 0x0039);
  out.messageId = S(0x1035) ? cleanId(S(0x1035)) : '';
  if (S(0x1000)) out.text = S(0x1000);
  const hp = msgProps[0x1013];
  if (hp && hp.raw) out.html = hp.type === PT.UNICODE ? utf16le(hp.raw) : decodeCodepage(hp.raw, propValue(msgProps, 0x3FDE) || cp);
  const rtfRaw = propBytes(msgProps, 0x1009);
  if (rtfRaw && !out.html) {
    try {
      const conv = rtfConvert(decompressRtf(rtfRaw));
      if (conv.mode === 'html') { out.html = conv.html; out.notes.push(note('html-from-rtf')); }
      else if (conv.text) { out.text = conv.text; out.notes.push(note('rtf-body')); }
    } catch (e) { /* keep attBody */ }
  }
  out.text = out.text.replace(/\r\n?/g, '\n').trim();
  if (!out.text && out.html) out.text = htmlToText(out.html);
  out.attachments = out.attachments.map((a, i) => {
    const A = id => propString(a.props, id, cp);
    let name = A(0x3707) || a.title || A(0x3704) || 'attachment-' + (i + 1);
    const obj = a.props[0x3701];
    if (obj && obj.type === PT.OBJECT && obj.raw && obj.raw.length > 16 && depth < MAX_DEPTH) {
      const inner = readTnef(obj.raw.subarray(16), depth + 1);
      const nested = tnefToMessage(inner);
      return makeAttachment((name || nested.subject || 'Attached message') + '.eml', 'message/rfc822', exportEml(nested), { nested });
    }
    const data = a.data || propBytes(a.props, 0x3701) || new Uint8Array(0);
    const type = (A(0x370E) || typeForName(name)).toLowerCase();
    return makeAttachment(name, type, data, { cid: A(0x3712).replace(/[<>\s]/g, '') });
  });
  return out;
}

function tnefToMessage(t) {
  const msg = newMessage('tnef');
  msg.subject = t.subject;
  msg.from = t.from;
  msg.dateMs = t.dateMs;
  if (t.dateMs === null) addNote(msg, 'no-date');
  msg.messageId = t.messageId;
  msg.text = t.text; msg.html = t.html;
  if (!t.text && t.html) msg.bodyFrom = 'html';
  msg.attachments = t.attachments;
  for (const n of t.notes) addNote(msg, n.code);
  if (t.cutShort) { msg.flags.cutShort = true; addNote(msg, 'cut-short'); }
  msg.messageClass = t.messageClass;
  return msg;
}

// --- Compressed RTF (MS-OXRTFCP) and RTF to text or HTML --------------------

const RTF_PREBUF = '{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern \\fscript \\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par \\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx';

function decompressRtf(bytes) {
  if (bytes.length < 16) throw new FormatError('rtf-short');
  const compSize = u32(bytes, 0), rawSize = u32(bytes, 4), type = u32(bytes, 8);
  if (type === 0x414C454D) return bytes.subarray(16, 16 + rawSize);
  if (type !== 0x75465A4C) throw new FormatError('rtf-unknown');
  const dict = new Uint8Array(4096);
  for (let i = 0; i < RTF_PREBUF.length; i++) dict[i] = RTF_PREBUF.charCodeAt(i);
  let wp = RTF_PREBUF.length;
  let out = new Uint8Array(Math.max(64, rawSize + 32));
  let o = 0;
  const put = b => {
    if (o >= out.length) { const n = new Uint8Array(out.length * 2); n.set(out); out = n; }
    out[o++] = b; dict[wp] = b; wp = (wp + 1) & 4095;
  };
  const end = Math.min(bytes.length, compSize + 4);
  let i = 16;
  outer: while (i < end) {
    const ctrl = bytes[i++];
    for (let bit = 0; bit < 8 && i < end; bit++) {
      if (ctrl & (1 << bit)) {
        if (i + 1 >= end) break outer;
        const v = (bytes[i] << 8) | bytes[i + 1];
        i += 2;
        const off = v >> 4, len = (v & 15) + 2;
        if (off === wp) break outer;
        for (let k = 0; k < len; k++) put(dict[(off + k) & 4095]);
      } else put(bytes[i++]);
    }
  }
  return out.subarray(0, Math.min(o, rawSize || o));
}

const RTF_SKIP = new Set(['fonttbl', 'colortbl', 'stylesheet', 'info', 'pict', 'object', 'header', 'footer', 'headerl', 'headerr',
  'headerf', 'footerl', 'footerr', 'footerf', 'listtable', 'listoverridetable', 'rsidtbl', 'generator', 'xmlnstbl', 'themedata',
  'colorschememapping', 'latentstyles', 'datastore', 'revtbl', 'filetbl', 'fldinst', 'mmathPr', 'pgdsctbl', 'operator', 'author',
  'title', 'company', 'nonshppict', 'shppict', 'blipuid', 'userprops', 'docvar', 'wgrffmtfilter', 'mhtmltag']);
const RTF_CHARS = { emdash: '\u2014', endash: '\u2013', lquote: '\u2018', rquote: '\u2019', ldblquote: '\u201C', rdblquote: '\u201D', bullet: '\u2022', emspace: ' ', enspace: ' ' };

function escHtml(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

// Turn RTF into text, or unwrap the HTML Outlook keeps inside RTF (MS-OXRTFEX).
function rtfConvert(bytes) {
  const s = latin1(bytes);
  const head = s.slice(0, 4000);
  const mode = /\\fromhtml1?/.test(head) ? 'html' : /\\fromtext/.test(head) ? 'text' : 'rtf';
  const cpm = /\\ansicpg(\d+)/.exec(head);
  const cp = cpm ? +cpm[1] : 1252;
  let st = { skip: false, tag: false, htmlrtf: false, uc: 1, star: false };
  const stack = [];
  const out = [];
  let pending = [];
  let ucSkip = 0;
  const visible = () => !st.skip && (mode === 'html' ? (st.tag || !st.htmlrtf) : mode === 'text' ? !st.htmlrtf : true);
  const flush = () => {
    if (!pending.length) return;
    const text = decodeCodepage(new Uint8Array(pending), cp);
    pending = [];
    out.push(mode === 'html' && !st.tag ? escHtml(text) : text);
  };
  const emit = str => { if (visible()) { flush(); out.push(mode === 'html' && !st.tag ? escHtml(str) : str); } };
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (c === '{') { flush(); stack.push(st); st = Object.assign({}, st, { star: false }); i++; continue; }
    if (c === '}') { flush(); st = stack.pop() || st; ucSkip = 0; i++; continue; }
    if (c === '\r' || c === '\n') { i++; continue; }
    if (c !== '\\') {
      if (ucSkip > 0) { ucSkip--; i++; continue; }
      if (visible()) pending.push(c.charCodeAt(0));
      i++;
      continue;
    }
    const n = s[i + 1];
    if (n === undefined) break;
    if (n === "'") {
      const b = parseInt(s.substr(i + 2, 2), 16);
      i += 4;
      if (ucSkip > 0) { ucSkip--; continue; }
      if (!isNaN(b) && visible()) pending.push(b);
      continue;
    }
    if (n === '*') { st.star = true; i += 2; continue; }
    if (n === '\\' || n === '{' || n === '}') { if (ucSkip > 0) ucSkip--; else emit(n); i += 2; continue; }
    if (n === '~') { emit('\u00A0'); i += 2; continue; }
    if (n === '_') { emit('-'); i += 2; continue; }
    if (n === '-') { i += 2; continue; }
    if (n === '\r' || n === '\n') { emit('\n'); i += 2; continue; }
    if (!/[a-zA-Z]/.test(n)) { i += 2; continue; }
    let j = i + 1;
    while (j < s.length && /[a-zA-Z]/.test(s[j])) j++;
    const word = s.slice(i + 1, j);
    let k = j;
    if (s[k] === '-' || /[0-9]/.test(s[k] || '')) { k++; while (k < s.length && /[0-9]/.test(s[k])) k++; }
    const param = k > j ? parseInt(s.slice(j, k), 10) : null;
    if (s[k] === ' ') k++;
    i = k;
    if (st.star) {
      st.star = false;
      if (word === 'htmltag' && mode === 'html') { flush(); st.tag = true; continue; }
      flush(); st.skip = true; continue;
    }
    if (RTF_SKIP.has(word)) { flush(); st.skip = true; continue; }
    switch (word) {
      case 'par': case 'line': emit('\n'); break;
      case 'tab': case 'cell': emit('\t'); break;
      case 'row': emit('\n'); break;
      case 'u': {
        const code = param < 0 ? param + 65536 : param;
        emit(String.fromCharCode(code));
        ucSkip = st.uc;
        break;
      }
      case 'uc': st.uc = param === null ? 1 : param; break;
      case 'htmlrtf': flush(); st.htmlrtf = param !== 0; break;
      case 'bin': i += Math.max(0, param || 0); break;
      default:
        if (Object.prototype.hasOwnProperty.call(RTF_CHARS, word)) emit(RTF_CHARS[word]);
    }
  }
  flush();
  const result = out.join('');
  if (mode === 'html') return { mode, html: result, text: '' };
  return { mode, html: '', text: result.replace(/\r\n?/g, '\n').replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim() };
}
