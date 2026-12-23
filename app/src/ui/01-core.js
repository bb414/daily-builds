/* Interface: state, feeding files in, and the small helpers every sheet uses. */
'use strict';

const S = {
  files: [],
  edits: { rows: {}, added: [] },
  columns: {},
  layouts: {},
  book: null,
  sample: true,
  firstRender: true,
  view: { account: null, filter: 'all', sel: null, limit: 300, mapFile: null, mapPage: 1, mapCols: null },
  out: { accounts: null, period: 'all', from: '', to: '', preset: 'plain', iso: false, saved: null }
};

function $(id) { return document.getElementById(id); }

/* h('tag.class', {attrs}, children...) builds an element. */
function h(spec, attrs) {
  const m = /^([a-z0-9]+)?(?:\.([\w.-]+))?$/i.exec(spec);
  const node = document.createElement(m[1] || 'div');
  if (m[2]) node.className = m[2].replace(/\./g, ' ');
  const rest = Array.prototype.slice.call(arguments, 2);
  if (attrs && (typeof attrs !== 'object' || attrs instanceof Node || Array.isArray(attrs))) { rest.unshift(attrs); attrs = null; }
  if (attrs) {
    for (const k in attrs) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') node.textContent = v;
      else if (k === 'html') node.innerHTML = v;
      else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
      else node.setAttribute(k, v === true ? '' : v);
    }
  }
  const add = function (c) {
    if (c === null || c === undefined || c === false) return;
    if (Array.isArray(c)) { c.forEach(add); return; }
    node.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  };
  rest.forEach(add);
  return node;
}

function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }

const fmt = {
  money: function (p) { return p === null || p === undefined ? '' : CF.money(p); },
  date: function (iso) {
    if (!iso) return '';
    return iso.slice(8, 10) + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][+iso.slice(5, 7) - 1] + ' ' + iso.slice(2, 4);
  },
  long: function (iso) { return iso ? CF.niceDate(iso) : ''; },
  plural: function (n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); },
  words: function (n) {
    return ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'][n] || String(n);
  },
  /* A balance as statements print it: D after an overdrawn one, and for a
     card, what is owed. */
  bal: function (p, kind) {
    if (p === null || p === undefined) return '';
    if (kind === 'card') return CF.money(Math.abs(p)) + (p < 0 ? ' owed' : p > 0 ? ' in credit' : '');
    return CF.money(Math.abs(p)) + (p < 0 ? ' D' : '');
  }
};

const MARKS = {
  ok: '<svg class="tick" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8.6 6.2 12 13.5 3.6"/></svg>',
  bad: '<svg class="tick cross" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 3.5 12.5 12.5M12.5 3.5 3.5 12.5"/></svg>',
  fixed: '<svg class="tick" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8.6 6.2 12 13.5 3.6M1.5 14.5h13"/></svg>',
  none: '<svg class="tick squig" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 9c2-3 3 3 5 0s3 3 5 0 2 1 2 1"/></svg>'
};
const MARK_WORDS = { ok: 'agrees with the balance', bad: 'disagrees with the balance', fixed: 'sign corrected by the balance', none: 'nothing to check it against' };

function markFor(r) {
  const s = r.check && r.check.status;
  if (s === 'ok') return 'ok';
  if (s === 'mismatch') return 'bad';
  if (s === 'fixed') return 'fixed';
  return 'none';
}

function markCell(r) {
  const k = markFor(r);
  const byTotals = r.check && r.check.how === 'totals';
  const words = byTotals ? (k === 'ok' ? 'agrees with the statement\u2019s totals' : 'the statement\u2019s totals differ') : MARK_WORDS[k];
  return h('td.mk', { html: MARKS[k] + '<span class="sr">' + words + '</span>', title: (r.check && r.check.note) || words });
}

/* ---- reading files ------------------------------------------------------ */

function readOne(f) {
  if (f.kind === 'data') { f.st = CF.readData(f.bytes, f.name); return f.st; }
  if (S.columns[f.key]) f.st = CF.readStatement(f.bytes, f.name, { password: f.password || '', columns: S.columns[f.key] });
  else f.st = CF.readWithLayouts(f.bytes, f.name, { password: f.password || '' }, S.layouts);
  return f.st;
}

function problemEntry(name, bytes, code, message) {
  const key = CF.fileKey(bytes || new Uint8Array(0)) + '-' + S.files.length;
  return { name, key, bytes, st: { id: key, fileName: name, problem: code, message, verdict: 'problem', notes: [], rows: [] } };
}

function looksLikePdf(bytes) {
  const head = CF.latin1(bytes, 0, Math.min(bytes.length, 1024));
  return head.indexOf('%PDF-') >= 0;
}

function kindByName(name, bytes) {
  const n = name.toLowerCase();
  if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4b && bytes[2] === 3 && bytes[3] === 4 && !/\.(xlsx|docx|ods|odt|pptx)$/.test(n)) return 'zip';
  if (looksLikePdf(bytes)) return 'pdf';
  if (/\.json$/.test(n) || (bytes[0] === 0x7b && CF.latin1(bytes, 0, 40).indexOf('carried-forward') > 0)) return 'work';
  if (/\.(jpe?g|png|heic|heif|webp|gif|tiff?)$/.test(n)) return 'picture';
  if (/\.(csv|tsv|ofx|qfx|qif)$/.test(n) || /OFXHEADER|<OFX>|^\s*!Type:/i.test(CF.latin1(bytes, 0, Math.min(bytes.length, 400)))) return 'data';
  if (/\.(xlsx|xls|ods|numbers)$/.test(n)) return 'sheet';
  if (/\.(docx?|odt|pages|rtf|txt)$/.test(n)) return 'document';
  return 'other';
}

const NOT_PDF = {
  picture: 'This is a photo or picture, not a PDF. Photos of statements cannot be read here: download the statement as a PDF from online banking instead, or ask the bank to email one.',
  sheet: 'This is a spreadsheet workbook. If it is a download of transactions, save it as CSV from your spreadsheet program (File, Save as, CSV) and feed that in; it will be joined on to your PDF statements.',
  document: 'This is a document, not a PDF statement. If it holds a statement, save or print it as a PDF first.',
  other: 'This is not a PDF, so it cannot be read as a statement.'
};

/* Expands zips, spots work files and pictures, then reads each PDF with a
   pause between files so the page stays responsive. */
function feed(items, opts) {
  opts = opts || {};
  const queue = [];
  const expand = function (it, depth) {
    const kind = kindByName(it.name, it.bytes);
    if (kind === 'zip' && depth >= 3) {
      queue.push({ problem: problemEntry(it.name, it.bytes, 'zip', 'This zip is inside too many other zips to open here. Unzip it on your computer and feed in what is inside.') });
      return;
    }
    if (kind === 'zip') {
      const entries = CF.unzip(it.bytes);
      let any = false;
      for (const e of entries) {
        const short = e.name.split('/').pop();
        if (!short || /^\./.test(short) || /^__MACOSX/.test(e.name)) continue;
        any = true;
        if (e.problem === 'locked') queue.push({ problem: problemEntry(short, null, 'zip-locked', 'This file is inside a password-locked zip, which cannot be opened here. Unzip it on your computer and feed in the PDF.') });
        else if (!e.data) queue.push({ problem: problemEntry(short, null, 'zip', 'This file inside ' + it.name + ' could not be unpacked (' + e.problem + ').') });
        else expand({ name: short, bytes: e.data, from: it.name }, depth + 1);
      }
      if (!any) queue.push({ problem: problemEntry(it.name, it.bytes, 'zip', 'This zip has no files in it that could be unpacked.') });
      return;
    }
    if (kind === 'work') { queue.push({ work: it }); return; }
    if (kind === 'data') { queue.push({ pdf: it, kind: 'data' }); return; }
    if (kind !== 'pdf') { queue.push({ problem: problemEntry(it.name, it.bytes, 'not-pdf', NOT_PDF[kind] || NOT_PDF.other) }); return; }
    queue.push({ pdf: it });
  };
  for (const it of items) expand(it, 0);
  if (!queue.length) return;
  if (opts.replace) {
    S.files = [];
    S.edits = { rows: {}, added: [] };
    S.columns = {};
    S.view.sel = null;
    S.view.account = null;
    S.view.mapFile = null;
    S.out.saved = null;
    S.out.accounts = null;
    Object.assign(S.out, { period: 'all', from: '', to: '' });
  }
  S.view.filter = 'all';
  S.view.month = null;
  const progress = $('feed-progress');
  let done = 0, skipped = 0;
  const total = queue.filter(function (q) { return q.pdf; }).length;
  const started = Date.now();
  S.reading = { stop: false };
  const reading = S.reading;
  const stopBtn = h('button.linkish', { type: 'button', onclick: function () { reading.stop = true; this.textContent = 'Stopping after this file\u2026'; } }, 'Stop');
  const say = function (text) {
    clear(progress);
    progress.append(text);
    if (total > 1 || Date.now() - started > 600) progress.append(' ', stopBtn);
  };
  const step = function () {
    let q = queue.shift();
    if (q && reading.stop) {
      const left = 1 + queue.filter(function (x) { return x.pdf; }).length;
      queue.length = 0;
      q = null;
      progress.textContent = 'Stopped. ' + fmt.plural(left, 'file') + ' not read; feed ' + (left === 1 ? 'it' : 'them') + ' in again to carry on.';
      refresh();
      return;
    }
    if (!q) {
      progress.textContent = total ? 'Read ' + fmt.plural(total - skipped, 'file') + ' in ' + ((Date.now() - started) / 1000).toFixed(1) + ' seconds' + (skipped ? '; ' + fmt.plural(skipped, 'copy', 'copies') + ' of files already in ' + (skipped === 1 ? 'was' : 'were') + ' skipped.' : '.') : '';
      setTimeout(function () { if (progress.textContent.indexOf('Read ') === 0) progress.textContent = ''; }, 5000);
      refresh();
      if (opts.after) opts.after();
      return;
    }
    if (q.problem) { S.files.push(q.problem); }
    else if (q.work) { openWork(q.work); }
    else {
      const key = CF.fileKey(q.pdf.bytes);
      if (S.files.some(function (f) { return f.key === key && f.bytes; })) {
        skipped++;
      } else {
        done++;
        const n = done;
        say('Reading ' + n + ' of ' + total + ': ' + q.pdf.name);
        const f = { name: q.pdf.name, key, bytes: q.pdf.bytes, password: '', kind: q.kind || 'pdf' };
        readAsync(f, function (p) { say('Reading ' + n + ' of ' + total + ': ' + q.pdf.name + ', page ' + p.page + ' of ' + p.pages); }).then(function () {
          S.files.push(f);
          setTimeout(step, 0);
        });
        return;
      }
    }
    setTimeout(step, 0);
  };
  say(total ? 'Reading 1 of ' + total + '\u2026' : '');
  setTimeout(step, 20);
}

/* ---- reading away from the page --------------------------------------
   Statements are read in a background worker made from the model in this
   very page, so a year-long statement or a pile of them never freezes it.
   Where a worker cannot start (some embedded pages forbid them), reading
   happens here instead, one file at a time. */

const W = { worker: null, failed: false, jobs: new Map(), next: 1 };

function workerMain() {
  self.onmessage = function (e) {
    const m = e.data;
    let st;
    try {
      const opts = { password: m.password, columns: m.columns, onPage: function (n, t) { if (t > 3) self.postMessage({ id: m.id, progress: { page: n, pages: t } }); } };
      if (m.kind === 'data') st = CF.readData(m.bytes, m.name);
      else if (m.columns) st = CF.readStatement(m.bytes, m.name, opts);
      else st = CF.readWithLayouts(m.bytes, m.name, opts, m.layouts);
    } catch (err) {
      st = null;
    }
    self.postMessage({ id: m.id, st: st });
  };
}

function getWorker() {
  if (W.worker || W.failed) return W.worker;
  try {
    const script = Array.prototype.find.call(document.scripts, function (s) { return s.textContent.indexOf('MODEL START') >= 0; });
    const src = script.textContent + '\n;(' + workerMain.toString() + ')();';
    const url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
    W.worker = new Worker(url);
    W.worker.onmessage = function (e) {
      const job = W.jobs.get(e.data.id);
      if (!job) return;
      if (e.data.progress) { job.progress(e.data.progress); return; }
      W.jobs.delete(e.data.id);
      job.done(e.data.st);
    };
    W.worker.onerror = function (e) {
      if (e && e.preventDefault) e.preventDefault();
      W.failed = true;
      W.worker = null;
      for (const job of W.jobs.values()) job.done(undefined);
      W.jobs.clear();
    };
  } catch (e) {
    W.failed = true;
    W.worker = null;
  }
  return W.worker;
}

function readAsync(f, progress) {
  return new Promise(function (resolve) {
    const here = function () {
      try { readOne(f); } catch (e) { f.st = problemEntry(f.name, f.bytes, 'damaged', 'Something in this file stopped it being read. It may be damaged.').st; }
      resolve(f);
    };
    const w = getWorker();
    if (!w) { setTimeout(here, 0); return; }
    const id = W.next++;
    W.jobs.set(id, {
      progress: progress || function () {},
      done: function (st) {
        if (st === undefined) { here(); return; }
        f.st = st || problemEntry(f.name, f.bytes, 'damaged', 'Something in this file stopped it being read. It may be damaged.').st;
        resolve(f);
      }
    });
    w.postMessage({ id, bytes: f.bytes, name: f.name, password: f.password || '', columns: S.columns[f.key] || null, layouts: S.layouts, kind: f.kind });
  });
}

function openWork(it) {
  const w = CF.readWorkFile(CF.utf8Decode(it.bytes));
  if (!w) { S.files.push(problemEntry(it.name, it.bytes, 'not-work', 'This is not a Carried forward work file, so it could not be reopened.')); return; }
  S.edits = w.edits;
  S.columns = w.columns;
  Object.assign(S.layouts, w.layouts || {});
  store('layouts', S.layouts);
  if (w.settings && w.settings.out) Object.assign(S.out, w.settings.out, { saved: null });
  for (const f of w.files) {
    if (!f.bytes) continue;
    const key = CF.fileKey(f.bytes);
    if (S.files.some(function (g) { return g.key === key; })) continue;
    const g = { name: f.name, key, bytes: f.bytes, password: '', kind: kindByName(f.name, f.bytes) === 'data' ? 'data' : 'pdf' };
    readOne(g);
    S.files.push(g);
  }
}

/* ---- one sheet at a time ------------------------------------------------
   The paper stays in the printer; each key winds it on to another sheet. */

const SHEETS = ['sheet-open', 'sheet-in', 'sheet-rows', 'sheet-map', 'sheet-out'];

function showSheet(id, opts) {
  if (SHEETS.indexOf(id) < 0) return;
  opts = opts || {};
  SHEETS.forEach(function (x) { $(x).hidden = x !== id; });
  document.querySelectorAll('.panel-keys a').forEach(function (k) {
    const on = k.getAttribute('href') === '#' + id;
    k.classList.toggle('here', on);
    if (on) k.setAttribute('aria-current', 'page'); else k.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);
  const paper = $('paper');
  paper.classList.remove('feeding');
  if (motionOk() && !opts.still) { void paper.offsetWidth; paper.classList.add('feeding'); }
  if (id === 'sheet-open') drawWires();
  if (!opts.fromHash) { try { history.pushState(null, '', '#' + id); } catch (e) { /* some embedded pages forbid it */ } }
  if (opts.focus) { const head = $(id).querySelector('h1, h2'); head.setAttribute('tabindex', '-1'); head.focus({ preventScroll: true }); }
}

/* Drawing a sheet again must not drop the keyboard: the control that was in
   use is found again by its id. */
function keepFocus(draw) {
  const id = document.activeElement && document.activeElement.id;
  draw();
  const again = id && $(id);
  if (again && again !== document.activeElement) again.focus({ preventScroll: true });
}

function filesFromInput(list, replace) {
  const arr = Array.prototype.slice.call(list || []);
  if (!arr.length) return;
  Promise.all(arr.map(function (file) {
    return file.arrayBuffer().then(function (buf) { return { name: file.name, bytes: new Uint8Array(buf) }; });
  })).then(function (items) {
    const wasSample = S.sample;
    S.sample = false;
    feed(items, { replace: wasSample || replace, after: function () { showSheet('sheet-in', { focus: true }); } });
  });
}

function retryWithPassword(f, pw) {
  f.password = pw;
  readOne(f);
  refresh();
  const again = $('pw-' + f.key);
  if (again) again.focus();
  else $('h-in').focus({ preventScroll: true });
}

function removeFile(key) {
  S.files = S.files.filter(function (f) { return f.key !== key; });
  refresh();
  $('h-in').focus({ preventScroll: true });
}

/* Rebuilds the book from the statements and the person's corrections. */
function refresh() {
  const had = S.book ? S.book.accounts.map(function (a) { return a.key; }) : [];
  S.out.saved = null; // a receipt for the rows as they were would mislead
  S.book = CF.makeBook(S.files.map(function (f) { return f.st; }), S.edits);
  // an account that has just arrived is saved with the rest unless it is unticked
  if (S.out.accounts) S.book.accounts.forEach(function (a) { if (had.indexOf(a.key) < 0 && S.out.accounts.indexOf(a.key) < 0) S.out.accounts.push(a.key); });
  if (S.view.account && !S.book.accounts.some(function (a) { return a.key === S.view.account; })) S.view.account = null;
  if (!S.view.account && S.book.accounts.length) S.view.account = S.book.accounts[0].key;
  renderAll();
}

function motionOk() {
  return !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
}

function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1500);
}

function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem('carried-forward:' + key) || 'null');
    localStorage.setItem('carried-forward:' + key, JSON.stringify(value));
  } catch (e) { return null; }
  return value;
}
