// ---------------------------------------------------------------- what a file is, whatever its name says

const OPENABLE = /\.(epub|kepub|mobi|azw3?|prc|pdb|fb2|docx|odt|html?|xhtml|mhtml?|txt|text|md|markdown|pdf|zip|rtf|doc)$/i;
function sniffFormat(bytes, fileName) {
  const ext = ((String(fileName).toLowerCase().match(/\.([a-z0-9]+)$/) || [])[1]) || '';
  if (!bytes || !bytes.length) return 'empty';
  const zipAtEnd = !(bytes[0] === 0x50 && bytes[1] === 0x4B) && bytes.length > 22 && findSig(bytes, Math.max(0, bytes.length - 65557), 0x06054b50) >= 0 && /^(epub|kepub|docx|zip)$/.test(ext);
  if ((bytes[0] === 0x50 && bytes[1] === 0x4B) || zipAtEnd) {
    const zip = readZip(bytes);
    const names = zip.entries.map((e) => e.name.replace(/\\/g, '/'));
    const mt = zip.entries.find((e) => e.name === 'mimetype');
    const mtText = mt ? decodeAs(mt.read().data, 'utf-8').trim() : '';
    if (/epub/.test(mtText) || names.some((n) => /^META-INF\/container\.xml$/i.test(n)) || (/^(epub|kepub)$/.test(ext) && names.some((n) => /\.opf$/i.test(n)))) return 'epub';
    if (names.includes('word/document.xml') || names.some((n) => /^word\/document\d*\.xml$/.test(n))) return 'docx';
    if (/opendocument\.text/.test(mtText) || (names.includes('content.xml') && ext === 'odt')) return 'odt';
    if (/^(epub|kepub)$/.test(ext)) return 'epub';
    return 'zip';
  }
  if (bytes.length > 68 && (latin1(bytes, 60, 68) === 'BOOKMOBI' || latin1(bytes, 60, 68) === 'TEXtREAd')) return 'mobi';
  if (bytesStartWith(bytes, '%PDF') || (bytes.length > 1024 && latin1(bytes, 0, 1024).includes('%PDF-'))) return 'pdf';
  if (bytesStartWith(bytes, '{\\rtf')) return 'rtf';
  if (bytesStartWith(bytes, [0xD0, 0xCF, 0x11, 0xE0])) return 'ole';
  if (bytesStartWith(bytes, [0x1f, 0x8b])) return 'gzip';
  const head = latin1(bytes, 0, Math.min(bytes.length, 3000));
  if (/<FictionBook[\s>]/.test(head)) return 'fb2';
  if (/^MIME-Version:/im.test(head.slice(0, 1500)) && /multipart\/related/i.test(head)) return 'mhtml';
  if (/^(md|markdown)$/.test(ext)) return 'md';
  if (/<(!doctype html|html[\s>]|body[\s>]|head[\s>])/i.test(head)) return 'html';
  if (ext === 'fb2') return 'fb2';
  if (/^(txt|text)$/.test(ext) || !/[\x00-\x08\x0e-\x1a]/.test(head)) return 'txt';
  return 'unknown';
}

const FORMAT_HELP = {
  ole: 'This is an old-style Word (.doc) file, or a Word file locked with a password. Open it in Word or LibreOffice, save it as .docx without a password, and open that.',
  gzip: 'This is a compressed (.gz) file. Unpack it first, then open what is inside.',
  unknown: 'This does not look like a book, document or web page.',
  empty: 'The file is empty: 0 bytes. The download or copy probably failed.',
};

// returns an array of books (a zip can hold several)
function openFile(bytes, fileName, opts) {
  opts = opts || {};
  let fmt;
  try { fmt = sniffFormat(bytes, fileName); } catch (e) { fmt = 'unknown'; }
  const ext = ((String(fileName).toLowerCase().match(/\.([a-z0-9]+)$/) || [])[1]) || '';
  const misnamed = { epub: ['epub', 'kepub'], docx: ['docx'], odt: ['odt'], rtf: ['rtf'], mobi: ['mobi', 'azw', 'azw3', 'prc', 'pdb'], pdf: ['pdf'], fb2: ['fb2'], html: ['html', 'htm', 'xhtml'], mhtml: ['mhtml', 'mht'], txt: ['txt', 'text', ''], md: ['md', 'markdown'] };
  try {
    let books;
    if (fmt === 'epub') books = [readEpub(bytes, fileName)];
    else if (fmt === 'docx') books = [readDocx(bytes, fileName)];
    else if (fmt === 'mobi') books = [readMobi(bytes, fileName)];
    else if (fmt === 'fb2') books = [readFb2(bytes, fileName)];
    else if (fmt === 'html') books = [readHtml(bytes, fileName)];
    else if (fmt === 'mhtml') books = [readMhtml(bytes, fileName)];
    else if (fmt === 'md') books = [readMarkdown(bytes, fileName)];
    else if (fmt === 'odt') books = [readOdt(bytes, fileName)];
    else if (fmt === 'rtf') books = [readRtf(bytes, fileName)];
    else if (fmt === 'txt') books = [readText(bytes, fileName)];
    else if (fmt === 'pdf') { const b = newBook(fileName, 'pdf', bytes.length); b.needsPdf = true; books = [b]; }
    else if (fmt === 'zip') books = openZip(bytes, fileName, opts);
    else { const b = newBook(fileName, fmt, bytes.length); b.unreadable = own(FORMAT_HELP, fmt) || FORMAT_HELP.unknown; books = [b]; }
    for (const b of books) {
      if (misnamed[fmt] && ext && !misnamed[fmt].includes(ext) && !b.fromZip) addIssue(b, 'misnamed', 'note', `Named .${ext} but really ${own(FORMAT_NAMES, fmt) || fmt}`, 'It was read as what it really is.');
      if (opts.parent) { b.fromZip = opts.parent; }
      if (!b.unreadable && !b.needsPdf && !b.chapters.length) b.unreadable = 'No readable text was found inside.';
    }
    return books;
  } catch (e) {
    const b = newBook(fileName, fmt, bytes.length);
    b.unreadable = 'Something in this file could not be read (' + String(e && e.message || e).slice(0, 120) + '). If it opens elsewhere, save a fresh copy from there and try that.';
    return [b];
  }
}
function openZip(bytes, fileName, opts) {
  const zip = readZip(bytes);
  const out = [];
  const entries = zip.entries.filter((e) => !e.name.endsWith('/') && !/(^|\/)(__MACOSX|\.)/.test(e.name));
  for (const e of entries) {
    if (!OPENABLE.test(e.name)) continue;
    const r = e.read();
    if (!r.data.length) continue;
    const books = openFile(r.data, e.name.split('/').pop(), { parent: fileName });
    for (const b of books) { b.fromZip = fileName; out.push(b); }
  }
  if (!out.length) { const b = newBook(fileName, 'zip', bytes.length); b.unreadable = 'Nothing inside this zip is a book, document or web page.'; return [b]; }
  return out;
}

// edits from the Title page; every field optional
function applyMeta(book, edits) {
  const m = book.meta;
  if (edits.title !== undefined) m.title = squash(edits.title);
  if (edits.authors !== undefined) {
    const names = Array.isArray(edits.authors) ? edits.authors : splitAuthors(edits.authors);
    m.authors = names.filter(Boolean).map((n) => (typeof n === 'string' ? { name: squash(n), sort: authorSort(n) } : n));
    if (m.authors.length) book.issues = book.issues.filter((i) => i.code !== 'no-author');
  }
  for (const k of ['language', 'publisher', 'date', 'description', 'series', 'seriesIndex']) if (edits[k] !== undefined) m[k] = squash(edits[k]);
  if (edits.title !== undefined) { for (const i of book.issues) if ((i.code === 'no-title' || i.code === 'title-file-name') && m.title) i.fixed = true; }
  return book;
}

// one line for the top of the page: what happened to this book
function headline(book) {
  if (book.unreadable) return { verdict: book.locked ? 'Locked' : 'Cannot be made', line: book.unreadable };
  const stops = book.issues.filter((i) => i.level === 'stop');
  const shows = book.issues.filter((i) => i.level === 'shows' && i.fixed !== false);
  const st = bookStats(book);
  if (book.format === 'epub' && stops.length) return { verdict: `${plural(stops.length + shows.length, 'fault')} mended`, line: `Send to Kindle and Apple Books would have turned this EPUB away. ${plural(stops.length + shows.length, 'fault')} mended; it now opens.` };
  if (book.format === 'epub') return { verdict: shows.length ? `${plural(shows.length, 'fault')} mended` : 'Opens cleanly', line: shows.length ? `It opened, but ${shows.map((s) => s.title.toLowerCase()).join(', ')}. Mended.` : 'Nothing was wrong with this one; it is tidied and ready.' };
  const from = own(FORMAT_NAMES, book.format) || book.format;
  return { verdict: `${plural(st.chapters, 'chapter')}`, line: `${from} turned into an e-book: ${plural(st.chapters, 'chapter')}, ${st.words.toLocaleString('en-GB')} words, about ${plural(st.minutes, 'minute')} of reading.` };
}

function pileSummary(books) {
  const usable = books.filter((b) => !b.unreadable && !b.needsPdf);
  const mended = usable.reduce((s, b) => s + b.issues.filter((i) => i.level !== 'note' && i.fixed !== false).length, 0);
  const needs = usable.reduce((s, b) => s + b.issues.filter((i) => i.level !== 'note' && i.fixed === false).length, 0);
  return { files: books.length, ready: usable.length, mended, needs, cannot: books.filter((b) => b.unreadable).length };
}

const API = {
  // reading
  openFile, sniffFormat, readEpub, readDocx, readOdt, readRtf, readMobi, readFb2, readHtml, readMhtml, readMarkdown, readText, readZip, readZipEntry, readPdfPages, joinLineText,
  // editing
  applyMeta, editChapters, savePile, readPile, restoreBook, emlDraft, moveChapter, dropChapter, mergeWithNext, splitChapter, bindBooks, buildToc, smartQuotes, authorSort, niceCase, splitAuthors,
  // writing
  buildEpub, picturePlan, pictureList, PICTURE_PRESETS, bookToText, mendReport, pileCsv, sendPlan, writeZip, outputName, koboSpans,
  // looking
  headline, pileSummary, bookStats, chapterWords, guessLanguage, decodeUnknown, sniffImage, serialize, parseMarkup, sanitizeNodes, cleanCss, textOf, nodesText, squash, plural, sizeText,
  // low level, for tests and the page
  inflateRaw, deflateRaw, crc32, gunzip, b64encode, b64decode, utf8Encode, decodeAs, palmdocDecompress, trimTrailing, stableUuid, el, tx, walk, find, findAll,
  LEVELS, FORMAT_NAMES, LANG_NAMES, DEVICES, QUOTES, BASE_CSS, OPENABLE,
};
