// Handing things over: zip files in both directions, the covering note, the list of what is where.

const Zip = (() => {
  let table = null;
  function crc(bytes) {
    if (!table) { table = new Uint32Array(256); for (let i = 0; i < 256; i++) { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1; table[i] = c >>> 0; } }
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) c = table[(c ^ bytes[i]) & 255] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }

  function make(files, when = new Date()) {               // files: [{ name, bytes }], stored as they are
    const parts = [], dir = [];
    const time = (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1), date = ((when.getFullYear() - 1980) << 9) | ((when.getMonth() + 1) << 5) | when.getDate();
    let off = 0;
    for (const f of files) {
      const name = Core.utf8(f.name), c = crc(f.bytes), small = /\.(?:json|csv|txt)$/.test(f.name), body = small ? fflate.deflateSync(f.bytes) : f.bytes;
      const h = new DataView(new ArrayBuffer(30));
      const fields = [[4, 20], [6, 0x800], [8, small ? 8 : 0], [10, time], [12, date]];
      h.setUint32(0, 0x04034b50, true);
      fields.forEach(([p, v]) => h.setUint16(p, v, true));
      h.setUint32(14, c, true); h.setUint32(18, body.length, true); h.setUint32(22, f.bytes.length, true); h.setUint16(26, name.length, true);
      const d = new DataView(new ArrayBuffer(46));
      d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true);
      fields.forEach(([p, v]) => d.setUint16(p + 2, v, true));
      d.setUint32(16, c, true); d.setUint32(20, body.length, true); d.setUint32(24, f.bytes.length, true); d.setUint16(28, name.length, true); d.setUint32(42, off, true);
      parts.push(new Uint8Array(h.buffer), name, body);
      dir.push(new Uint8Array(d.buffer), name);
      off += 30 + name.length + body.length;
    }
    const cd = Core.concat(dir), e = new DataView(new ArrayBuffer(22));
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, cd.length, true); e.setUint32(16, off, true);
    return Core.concat([...parts, cd, new Uint8Array(e.buffer)]);
  }

  function list(b) {
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength), out = [];
    let end = -1;
    for (let p = b.length - 22; p >= Math.max(0, b.length - 66000); p--) if (v.getUint32(p, true) === 0x06054b50) { end = p; break; }
    if (end < 0) return out;
    let p = v.getUint32(end + 16, true);
    for (let i = 0; i < v.getUint16(end + 10, true) && p + 46 <= b.length; i++) {
      if (v.getUint32(p, true) !== 0x02014b50) break;
      const n = v.getUint16(p + 28, true), raw = b.subarray(p + 46, p + 46 + n);
      out.push({ name: new TextDecoder().decode(raw), method: v.getUint16(p + 10, true), locked: Boolean(v.getUint16(p + 8, true) & 1), packed: v.getUint32(p + 20, true), size: v.getUint32(p + 24, true), off: v.getUint32(p + 42, true) });
      p += 46 + n + v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
    }
    return out;
  }

  function read(b, entry) {
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength), p = entry.off;
    const from = p + 30 + v.getUint16(p + 26, true) + v.getUint16(p + 28, true), raw = b.subarray(from, from + entry.packed);
    if (entry.locked) throw new PdfProblem('locked', 'This zip has a password. Unzip it first, then add the files inside.');
    if (entry.method === 0) return raw.slice();
    if (entry.method !== 8) throw new PdfProblem('format', 'This zip uses a kind of compression it cannot read. Unzip it first, then add the files inside.');
    return fflate.inflateSync(raw, { out: new Uint8Array(entry.size) });
  }

  return { make, list, read };
})();

const Give = (() => {
  const cell = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const csv = (rows) => `﻿${rows.map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;

  // What is where, for your own records. sets: one { name, pages, start } for each finished file.
  function index(job, sets) {
    const many = sets.length > 1, rows = [[...(many ? ['Saved in'] : []), 'Page', 'Document', 'From file', 'Page in that file', 'Turned']];
    const name = (id) => (job.files.find((f) => f.id === id) || {}).name || '', title = (id) => (job.sections.find((s) => s.id === id) || {}).title || '';
    for (const { name: file, pages, start } of sets) pages.forEach((p, i) => rows.push([...(many ? [file] : []), start + i, p.kind === 'contents' ? 'Contents' : title(p.section), p.kind === 'page' ? name(p.file) : `(${{ contents: 'contents page', title: 'title sheet', blank: 'blank page' }[p.kind]})`, p.kind === 'page' ? p.index + 1 : '', p.kind === 'page' && p.turn ? `${p.turn} degrees` : '']));
    return csv(rows);
  }

  // A covering note that says what is attached and where to find each thing.
  function note(job, result, found) {
    const f = result.files, many = f.length > 1, pages = f.reduce((n, x) => n + x.pages, 0);
    const lines = ['Hello,', '', many ? `Please find attached the documents you asked for, as ${f.length} PDFs:` : `Please find attached the documents you asked for, as one PDF (${f[0].name}, ${Core.plural(pages, 'page')}, ${Core.size(f[0].bytes)}):`, ''];
    if (many) f.forEach((x, i) => lines.push(`${i + 1}. ${x.name} (${Core.plural(x.pages, 'page')})`));
    else job.sections.filter((s) => s.pages.length && found[s.id]).forEach((s, i) => lines.push(`${i + 1}. ${s.title}, ${Core.range(...found[s.id])}`));
    const missing = job.items.filter((it, i) => !it.optional && !job.sections.some((s) => s.item === i && s.pages.length));
    if (missing.length) lines.push('', `Still to come: ${Core.listOf(missing.map((m) => m.label))}.`);
    lines.push('', 'Please let me know if anything is missing or hard to read.', '', 'Kind regards,', [job.fields.firstname, job.fields.surname].filter(Boolean).join(' '));
    return lines.join('\n').trimEnd();
  }

  // An email draft with the PDF already attached, in the format Outlook, Apple Mail and Thunderbird open.
  function email({ to, subject, body, files, boundary }) {
    const b64 = (bytes) => { let out = ''; for (let i = 0; i < bytes.length; i += 57 * 600) out += btoa(Core.str(bytes, i, Math.min(bytes.length, i + 57 * 600))).replace(/.{76}/g, '$&\r\n').trimEnd() + '\r\n'; return out; };
    const head = (s) => (/^[\x20-\x7e]*$/.test(s) ? s : `=?UTF-8?B?${btoa(Core.str(Core.utf8(s)))}?=`), plain = (s) => s.replace(/[\r\n]+/g, ' ');
    const parts = [`X-Unsent: 1\r\n${to ? `To: ${plain(to)}\r\n` : ''}Subject: ${head(plain(subject))}\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary="${boundary}"\r\n\r\n--${boundary}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n${b64(Core.utf8(body.replace(/\n/g, '\r\n')))}`];
    for (const f of files) {                              // names outside plain Latin letters need spelling out
      const latin = /^[\x20-\x7e]*$/.test(f.name) ? f.name.replace(/["\\]/g, '') : 'attachment.pdf', full = latin === f.name ? '' : `; filename*=UTF-8''${encodeURIComponent(f.name)}`;
      parts.push(`--${boundary}\r\nContent-Type: application/pdf; name="${latin}"\r\nContent-Transfer-Encoding: base64\r\nContent-Disposition: attachment; filename="${latin}"${full}\r\n\r\n${b64(f.bytes)}`);
    }
    return Core.bin(`${parts.join('')}--${boundary}--\r\n`);
  }

  return { csv, index, note, email };
})();
