// ---------------------------------------------------------------- edits recorded, so a saved pile opens again exactly as it was left

function editChapters(book, op) {
  let ok = false;
  if (op.do === 'move') ok = moveChapter(book, op.i, op.by);
  else if (op.do === 'merge') ok = mergeWithNext(book, op.i);
  else if (op.do === 'split') ok = splitChapter(book, op.i);
  else if (op.do === 'drop') ok = book.chapters.length > 1 && op.i < book.chapters.length && !!dropChapter(book, op.i);
  else if (op.do === 'rename') {
    const c = book.chapters[op.i];
    if (c) {
      c.title = squash(op.title);
      // the heading at the top of the chapter says the same as the contents
      const first = topLevel(c.nodes).find((n) => n.t === 1 || (n.t === 3 && n.v.trim()));
      if (first && first.t === 1 && /^h[1-4]$/.test(first.n) && c.title) first.c = [tx(c.title)];
      c._words = undefined;
      book.toc = null; ok = true;
    }
  }
  if (ok) {
    const ops = book.ops || (book.ops = []);
    const last = ops[ops.length - 1];
    // typing a chapter name records one rename, not one per key
    if (op.do === 'rename' && last && last.do === 'rename' && last.i === op.i) last.title = op.title; else ops.push(Object.assign({}, op));
  }
  return ok;
}

const PILE_KIND = 'pocket-edition-pile';
const META_KEYS = ['title', 'authors', 'language', 'publisher', 'date', 'description', 'series', 'seriesIndex'];
// books: the pile, each with b.source = { file, part } naming its original; originals: [{ name, bytes }]
// extras: { device, when }; covers chosen by the user travel inside the saved file
function savePile(books, originals, extras) {
  extras = extras || {};
  const files = [];
  const entries = books.map((b, i) => {
    const e = { meta: {}, ops: b.ops || [], coverStyle: b.coverStyle, makeCover: !!b.makeCover, shrink: b.shrink !== false, keepLook: !!b.keepLook };
    for (const k of META_KEYS) e.meta[k] = k === 'authors' ? b.meta.authors.map((a) => ({ name: a.name, sort: a.sort })) : b.meta[k];
    if (b.bound) e.bound = b.boundFrom || [];
    else e.source = b.source || null;
    if (b.ownCover) { const path = `covers/${i + 1}.${b.ownCover.mime === 'image/png' ? 'png' : 'jpg'}`; files.push({ name: path, data: b.ownCover.bytes, store: true }); e.ownCover = { path, mime: b.ownCover.mime }; }
    return e;
  });
  const list = originals.map((o, i) => ({ name: o.name, path: `originals/${i + 1}-${safeFilePart(o.name, 60).replace(/\s+/g, '-') || 'file'}` }));
  const manifest = { kind: PILE_KIND, version: 1, saved: isoNow(extras.when), device: extras.device || 'kindle', files: list, books: entries, note: 'Open this file in Pocket edition to carry on where you left off. The originals are inside, unchanged.' };
  const zipFiles = [{ name: 'pile.json', data: JSON.stringify(manifest, null, 1) }];
  originals.forEach((o, i) => zipFiles.push({ name: list[i].path, data: o.bytes, store: true }));
  return writeZip(zipFiles.concat(files), extras.when);
}
// returns null, or { manifest, originals: [{ name, bytes }], covers: Map(path -> bytes) }
function readPile(bytes) {
  if (!(bytes[0] === 0x50 && bytes[1] === 0x4B)) return null;
  let zip;
  try { zip = readZip(bytes); } catch (e) { return null; }
  const pj = zip.entries.find((e) => e.name === 'pile.json');
  if (!pj) return null;
  let manifest;
  try { manifest = JSON.parse(decodeAs(pj.read().data, 'utf-8')); } catch (e) { return null; }
  if (!manifest || manifest.kind !== PILE_KIND) return null;
  const byName = new Map(zip.entries.map((e) => [e.name, e]));
  const originals = (manifest.files || []).map((f) => { const e = byName.get(f.path); return { name: f.name, bytes: e ? e.read().data : new Uint8Array(0) }; });
  const covers = new Map();
  for (const b of manifest.books || []) if (b.ownCover && byName.get(b.ownCover.path)) covers.set(b.ownCover.path, byName.get(b.ownCover.path).read().data);
  return { manifest, originals, covers };
}
// puts a saved book's choices back onto a freshly opened copy
function restoreBook(book, entry, covers) {
  if (!book || book.unreadable || !entry) return book;
  const m = entry.meta || {};
  const edits = {};
  for (const k of META_KEYS) if (m[k] !== undefined && k !== 'authors') edits[k] = m[k];
  applyMeta(book, edits);
  if (Array.isArray(m.authors)) { book.meta.authors = m.authors.filter((a) => a && a.name).map((a) => ({ name: squash(a.name), sort: squash(a.sort || authorSort(a.name)) })); for (const i of book.issues) if (i.code === 'no-author') i.fixed = book.meta.authors.length > 0; }
  for (const op of entry.ops || []) editChapters(book, op);
  if (entry.coverStyle !== undefined) book.coverStyle = entry.coverStyle;
  book.makeCover = !!entry.makeCover || !book.cover;
  book.shrink = entry.shrink !== false;
  if (entry.ownCover && covers && covers.get(entry.ownCover.path)) { book.ownCover = { bytes: covers.get(entry.ownCover.path), mime: entry.ownCover.mime }; book.makeCover = false; }
  for (const i of book.issues) if (/^(no-title|title-file-name|no-language|language-mismatch)$/.test(i.code)) i.fixed = true;
  return book;
}

// ---------------------------------------------------------------- an email to your Kindle, ready to send from your own mail program

function encodeHeader(s) { return /^[\x20-\x7e]*$/.test(s) ? s : '=?UTF-8?B?' + b64encode(utf8Encode(s)) + '?='; }
function wrap76(s) { return s.replace(/.{1,76}/g, '$&\r\n'); }
// opts: { to, from, subject, text, files: [{ name, bytes, mime }], when }
function emlDraft(opts) {
  const when = opts.when || new Date();
  const boundary = '=_pocket_edition_' + hex8(fnv((opts.files || []).map((f) => f.name).join('|') + isoNow(when)));
  const lines = [];
  lines.push('X-Unsent: 1');
  lines.push('To: ' + (opts.to || ''));
  if (opts.from) lines.push('From: ' + opts.from);
  lines.push('Subject: ' + encodeHeader(opts.subject || 'Books for my Kindle'));
  lines.push('Date: ' + when.toUTCString().replace('GMT', '+0000'));
  lines.push('MIME-Version: 1.0');
  lines.push(`Content-Type: multipart/mixed; boundary="${boundary}"`);
  lines.push('');
  lines.push('This is a message with attachments.');
  lines.push('--' + boundary);
  lines.push('Content-Type: text/plain; charset=utf-8');
  lines.push('Content-Transfer-Encoding: base64');
  lines.push('');
  let out = lines.join('\r\n') + '\r\n' + wrap76(b64encode(utf8Encode(opts.text || '')));
  for (const f of opts.files || []) {
    const ascii = f.name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\x20-\x7e]/g, '_').replace(/"/g, "'");
    const star = encodeURIComponent(f.name).replace(/['()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
    out += '--' + boundary + '\r\n'
      + `Content-Type: ${f.mime || 'application/epub+zip'}; name="${ascii}"\r\n`
      + `Content-Disposition: attachment; filename="${ascii}"; filename*=UTF-8''${star}\r\n`
      + 'Content-Transfer-Encoding: base64\r\n\r\n'
      + wrap76(b64encode(f.bytes));
  }
  out += '--' + boundary + '--\r\n';
  return out;
}
