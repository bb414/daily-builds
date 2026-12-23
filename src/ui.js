/* Dotted line: the interface. Reads files, drives the five steps and
   hands the real work to the model (DL) above. */
(function () {
  'use strict';

  var pdfjsLib = window.pdfjsLib, PDFLib = window.PDFLib;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  // Phones and tablets: no dragging files in, and no mouse to click with.
  var TOUCH = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);

  // ------------------------------------------------------------------
  // pdf.js: start its worker from the text built into this page
  // ------------------------------------------------------------------
  // One worker serves every document, so closing a document never stops it.
  var pdfWorker = null;
  (function startPdfjs() {
    var src = $('#lib-pdfjs-worker').textContent;
    try {
      var url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
      pdfWorker = new pdfjsLib.PDFWorker({ port: new Worker(url), verbosity: 0 });
    } catch (e) {
      // No workers allowed here: run pdf.js on the page itself (slower, same result).
      var s = document.createElement('script');
      s.textContent = src;
      document.head.appendChild(s);
      pdfjsLib.GlobalWorkerOptions.workerSrc = 'about:blank';
    }
  })();

  function openPdf(bytes, password) {
    return pdfjsLib.getDocument({ data: bytes.slice(), password: password || undefined, verbosity: 0, isEvalSupported: false, worker: pdfWorker || undefined }).promise;
  }

  // ------------------------------------------------------------------
  // State
  // ------------------------------------------------------------------
  var INKS = [{ hex: '#1f2f9e', name: 'Royal blue' }, { hex: '#17213f', name: 'Blue-black' }, { hex: '#141416', name: 'Black' }];
  var TYPE_FONTS = {
    flowing: { family: 'Herr Von Muellerhoff', label: 'Flowing', scale: 1.2 },
    formal: { family: 'Mrs Saint Delafield', label: 'Formal', scale: 1.15 },
    hand: { family: 'Caveat', label: 'Handwritten', scale: 0.9 }
  };
  var KIND_LABEL = { signature: 'Signature', initials: 'Initials', date: 'Date', name: 'Name', text: 'Text', tick: 'Tick', unknown: 'Sign here?' };
  var FLAG_LABEL = { signature: 'SIGN', initials: 'INITIAL', date: 'DATE', name: 'NAME', text: 'FILL IN', unknown: 'SIGN?', tick: 'TICK?' };

  var S = {
    docs: [], view: 'docs', cur: { doc: null, page: null }, fit: 'page', kit: null, kitIsSample: true,
    padMode: { signature: 'draw', initials: 'draw' }, photo: {},
    settings: { saveMode: 'append', flattenForms: true, embedRecord: true, recordPage: false, pattern: '{name}-signed', dpi: 150 },
    outputs: {}, outputsStale: true, adding: null, selected: null, ownFiles: false,
    check: { a: null, b: null, result: null, page: 0 }, heroFacts: {}
  };
  var seq = 0;
  var SAMPLES = JSON.parse($('#samples').textContent);
  function sampleBytes(name) { return DL.fromBase64(SAMPLES[name]); }

  // ------------------------------------------------------------------
  // Small helpers
  // ------------------------------------------------------------------
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
  function tick() { return new Promise(function (r) { setTimeout(r, 0); }); }
  function store(key, value) { try { if (value == null) localStorage.removeItem(key); else localStorage.setItem(key, value); return true; } catch (e) { return false; } }
  function recall(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }

  var toastTimer = null;
  function toast(msg, ms) {
    var t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); }, ms || 3600);
  }

  function download(bytes, name, type) {
    var blob = new Blob([bytes], { type: type || 'application/octet-stream' });
    var url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () { return legacyCopy(text); });
    }
    return Promise.resolve(legacyCopy(text));
  }
  function legacyCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    if (!ok) throw new Error('copy');
  }

  function readFile(file) {
    return new Promise(function (resolve, reject) {
      var r = new FileReader();
      r.onload = function () { resolve(new Uint8Array(r.result)); };
      r.onerror = function () { reject(r.error); };
      r.readAsArrayBuffer(file);
    });
  }

  function canvasPng(canvas) { return DL.fromBase64(canvas.toDataURL('image/png')); }
  function loadImage(src) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () { resolve(img); };
      img.onerror = function () { reject(new Error('image')); };
      img.src = src;
    });
  }
  function bytesToDataUrl(bytes, type) { return 'data:' + type + ';base64,' + DL.toBase64(bytes); }

  // ------------------------------------------------------------------
  // Drawing pages
  // ------------------------------------------------------------------
  async function renderPageCanvas(doc, index, scale, canvas) {
    var page = await doc.pdf.getPage(index + 1);
    var vp = page.getViewport({ scale: scale, rotation: page.rotate });
    canvas = canvas || document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(vp.width));
    canvas.height = Math.max(1, Math.round(vp.height));
    var ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    await page.render({ canvasContext: ctx, viewport: vp }).promise;
    return canvas;
  }

  var thumbQueue = Promise.resolve();
  function thumb(doc, index) {
    var pg = doc.pages[index];
    if (pg.thumb) return Promise.resolve(pg.thumb);
    if (pg.thumbP) return pg.thumbP;
    pg.thumbP = thumbQueue = thumbQueue.then(async function () {
      if (!doc.pdf) return null;
      try {
        var c = await renderPageCanvas(doc, index, 200 / pg.W);
        pg.thumb = c.toDataURL('image/jpeg', 0.82);
      } catch (e) { pg.thumb = null; }
      return pg.thumb;
    });
    return pg.thumbP;
  }

  // ------------------------------------------------------------------
  // Reading documents
  // ------------------------------------------------------------------
  function explainNotPdf(kind, name) {
    var map = {
      empty: 'This file is empty (0 bytes). If it came from an email or a download, try saving it again.',
      jpeg: 'This is a photo (JPEG), not a PDF. To use it as your signature, open step 2 and choose Photo.',
      png: 'This is a picture (PNG), not a PDF. To use it as your signature, open step 2 and choose Photo.',
      webp: 'This is a picture (WebP), not a PDF.',
      heic: 'This is an iPhone photo (HEIC). Browsers cannot read HEIC; on the phone, share it as JPEG or set Camera to Most Compatible.',
      zip: 'This is a zip archive. Unzip it and drop the PDFs inside.',
      json: 'This looks like a data file rather than a PDF.',
      gif: 'This is a GIF picture, not a PDF.',
      svg: 'This is a drawing (SVG), not a PDF.'
    };
    if (/\.docx?$/i.test(name)) return 'This is a Word document. In Word, choose File, Save As (or Export), PDF, then drop the PDF here.';
    if (/\.pages$/i.test(name)) return 'This is a Pages document. In Pages, choose File, Export To, PDF.';
    return map[kind] || 'This file is not a PDF, so it cannot be signed here.';
  }

  async function addDoc(name, bytes, opts) {
    opts = opts || {};
    var doc = { id: 'd' + (++seq), name: name, bytes: bytes, size: bytes.length, status: 'reading', issues: [], pages: [],
      spots: [], marks: [], roles: [], role: null, sample: !!opts.sample, fresh: !opts.sample, progress: 0, restore: opts.restore || null };
    S.docs.push(doc);
    if (!S.cur.doc) S.cur.doc = doc.id;
    renderDocs();
    var kind = DL.sniff(bytes);
    if (kind === 'json' && !opts.sample) {
      S.docs.splice(S.docs.indexOf(doc), 1);
      renderDocs();
      var parsed = null;
      try { parsed = JSON.parse(new TextDecoder().decode(bytes)); } catch (e) { parsed = null; }
      if (parsed && parsed.format === 'dotted-line-project') await openProject(parsed, name);
      else openKitBytes(bytes, name);
      return null;
    }
    if (kind !== 'pdf') {
      doc.status = 'error';
      doc.issues.push({ level: 'stop', text: explainNotPdf(kind, name) });
      renderDocs(); updateStatus();
      return doc;
    }
    doc.sha = DL.sha256(bytes);
    doc.meta = DL.inspectPdfBytes(bytes);
    var dupe = S.docs.filter(function (d) { return d !== doc && d.sha === doc.sha; })[0];
    if (dupe) {
      S.docs.splice(S.docs.indexOf(doc), 1);
      toast('"' + name + '" is the same file as "' + dupe.name + '", so it was not added twice.');
      renderDocs();
      return dupe;
    }
    await openDoc(doc);
    return doc;
  }

  async function openDoc(doc) {
    doc.status = 'reading';
    renderDocs();
    try {
      doc.pdf = await openPdf(doc.work || doc.bytes, doc.password);
    } catch (e) {
      if (e && e.name === 'PasswordException') {
        doc.status = 'password';
        doc.pwWrong = e.code === 2;
        renderDocs(); updateStatus();
        return;
      }
      if (!doc.repair) {
        var fixed = DL.repairPdf(doc.bytes);
        if (fixed) { doc.repair = fixed; doc.work = fixed.bytes; return openDoc(doc); }
      }
      doc.status = 'error';
      doc.issues.push({ level: 'stop', text: 'This PDF could not be read, even after trying to repair it' + (e && e.message ? ' (' + e.message + ')' : '') + '. Ask the sender for a fresh copy.' });
      renderDocs(); updateStatus();
      return;
    }
    var signedFields = DL.signedFieldNames(doc.bytes);
    doc.record = DL.readRecord(doc.bytes);
    // A file that has been signed or saved over before may already have ink in its places.
    doc.pages = [];
    var n = doc.pdf.numPages, failed = [], unchecked = [];
    for (var i = 0; i < n; i++) {
      try {
        var pgRead = await readPage(doc, i, signedFields, n);
        pgRead.spots = DL.findSpots(pgRead, i);
        if (pgRead.ink) markInked(pgRead);
        else if (pgRead.spots.length) unchecked.push(i);
        delete pgRead.ink;
        doc.pages.push(pgRead);
      } catch (e) {
        failed.push(i + 1);
        doc.pages.push({ W: 595, H: 842, g: DL.pageGeom([0, 0, 595, 842], 0), items: [], fields: [], lines: [], hasText: false, broken: true, spots: [] });
      }
      doc.progress = (i + 1) / n;
      if (i % 4 === 3) { renderDocProgress(doc); await tick(); }
    }
    // Someone has filled in this copy already, so look for drawn signatures and initials on the other pages too.
    var signedBefore = !!doc.record || doc.meta.revisions > 1 || doc.meta.signatures.length > 0 || signedFields.length > 0;
    if (unchecked.length && (signedBefore || doc.pages.some(function (p) { return p.spots && p.spots.some(function (s) { return s.prefilled; }); }))) {
      for (var u = 0; u < unchecked.length; u++) {
        var up = doc.pages[unchecked[u]], uc = await renderPageCanvas(doc, unchecked[u], 2);
        up.ink = { grey: greyOf(uc), w: uc.width, h: uc.height, scale: 2 };
        uc.width = uc.height = 1;
        markInked(up);
        delete up.ink;
        if (u % 4 === 3) await tick();
      }
    }
    doc.issues = DL.describeIssues(doc.meta, { needsPassword: !!doc.password });
    if (doc.repair) doc.issues = doc.issues.filter(function (i) { return !/ends early|index of contents/.test(i.text); });
    if (doc.repair) doc.issues.push({ level: 'warn', text: 'It was damaged (' + (doc.meta.problems.indexOf('truncated') >= 0 ? 'cut off before the end' : 'its index was broken') + '), so it was rebuilt from the ' + doc.repair.objects + ' parts that survived. Check every page looks complete before signing.' });
    if (failed.length) doc.issues.push({ level: 'warn', text: 'Page' + (failed.length > 1 ? 's ' : ' ') + DL.rangeText(failed) + ' could not be read and will be left as they are.' });
    var scanned = doc.pages.filter(function (p) { return !p.hasText && !p.broken; }).length;
    if (scanned) doc.issues.push({ level: 'ok', text: (scanned === doc.pages.length ? 'It is a scan with no text layer, ' : plural(scanned, 'page') + (scanned === 1 ? ' is a scan, ' : ' are scans, ')) + 'so places to sign were found from the lines drawn on the page. Check them.' });
    doc.route = doc.meta.encrypted ? 'pictures' : 'edit';
    if (doc.meta.encrypted) doc.issues.push({ level: 'ok', text: 'The signed copy will be rebuilt from pictures of the pages, because a locked file cannot be edited. Text in it will not be selectable, and it will not need the password.' });
    if (doc.pages.length > 1 && doc.pages.some(function (p) { return p.g.rotate; })) {
      var rot = doc.pages.map(function (p, k) { return p.g.rotate ? k + 1 : null; }).filter(Boolean);
      doc.issues.push({ level: 'ok', text: 'Page' + (rot.length > 1 ? 's ' : ' ') + DL.rangeText(rot) + ' ' + (rot.length > 1 ? 'are' : 'is') + ' stored turned on its side; marks are placed the way you see it.' });
    }
    doc.spots = [];
    doc.pages.forEach(function (p) { doc.spots = doc.spots.concat(p.spots); delete p.spots; });
    var filledBefore = doc.spots.filter(function (s) { return s.prefilled; }).length;
    if (doc.record) {
      var chain = DL.recordChain(doc.record), latest = chain[0];
      doc.issues.push({ level: 'warn', text: 'It was already signed with Dotted line by ' + listNames(DL.signersOf(doc.record)) + (latest.signedAt ? ', most recently on ' + String(latest.signedAt).slice(0, 10) : '') + '.' +
        (filledBefore ? ' The ' + plural(filledBefore, 'place') + ' already filled in ' + (filledBefore === 1 ? 'is' : 'are') + ' left alone.' : '') });
    } else if (filledBefore) {
      doc.issues.push({ level: 'ok', text: plural(filledBefore, 'place') + (filledBefore === 1 ? ' is' : ' are') + ' already filled in, so ' + (filledBefore === 1 ? 'it is' : 'they are') + ' left alone. ' + (TOUCH ? 'Tap' : 'Click') + ' one in step 3 to fill it anyway.' });
    }
    doc.roles = DL.rolesIn(doc.spots);
    doc.role = guessDocRole(doc);
    doc.marks = DL.marksForSpots(doc.spots, doc.role, S.kit || {});
    doc.fp = DL.formFingerprint(doc.pages, doc.name);
    var hit = S.kit && !doc.restore ? DL.bestTemplate(doc.fp, S.kit.templates) : null;
    if (doc.restore) {
      var known = doc.roles.some(function (r) { return r.role === doc.restore.role; });
      doc.role = known ? doc.restore.role : doc.role;
      doc.marks = doc.restore.marks.filter(function (m) { return doc.pages[m.page]; }).map(function (m) {
        return DL.newMark(m.kind, m.page, m, m.text ? { text: m.text } : null);
      });
      doc.roleChosen = true;
      (doc.restore.skipped || []).forEach(function (id) { doc.spots.forEach(function (sp) { if (sp.id === id) sp.skip = true; }); });
      doc.issues.push({ level: 'ok', text: 'Reopened from your saved session with ' + plural(doc.marks.length, 'mark') + ' where you left them.' });
      delete doc.restore;
    } else if (hit) {
      doc.marks = DL.applyTemplate(hit.template, doc.pages);
      if (hit.template.role && doc.roles.some(function (r) { return r.role === hit.template.role; })) doc.role = hit.template.role;
      doc.template = { id: hit.template.id, label: hit.template.label, why: hit.why };
      doc.issues.push({ level: 'ok', text: 'This looks like your saved form \u201c' + hit.template.label + '\u201d (' + hit.why + '), so your marks went where you put them last time.' });
    }
    doc.status = 'ready';
    S.outputsStale = true;
    renderDocs(); updateStatus();
    if (S.view === 'place' && S.cur.doc === doc.id) renderPlace();
  }

  async function readPage(doc, i, signedFields, total) {
    var page = await doc.pdf.getPage(i + 1);
    var g = DL.pageGeom(page.view, page.rotate);
    var tc = await page.getTextContent();
    var items = tc.items.filter(function (it) { return it.str && it.str.trim(); }).map(function (it) {
      var p = DL.userToDisplay(it.transform[4], it.transform[5], g);
      return { str: it.str, x: p[0], base: p[1], size: Math.hypot(it.transform[2], it.transform[3]) || 10, w: it.width };
    });
    var ann = [];
    try { ann = await page.getAnnotations(); } catch (e) { ann = []; }
    var fields = ann.filter(function (a) { return a.fieldType; }).map(function (a) {
      return { type: a.fieldType, name: a.fieldName, box: DL.userRectToDisplay(a.rect, g), signed: signedFields.indexOf(a.fieldName) >= 0, checkBox: !!a.checkBox,
        filled: a.fieldType === 'Tx' && typeof a.fieldValue === 'string' && a.fieldValue.trim() !== '' };
    });
    var hasText = items.length > 3;
    var lines = [];
    // Look for drawn lines on scans, and on short documents' pages that ask for a signature.
    if (!hasText || (total <= 40 && /sign|initial|date/i.test(items.map(function (x) { return x.str; }).join(' ')))) {
      var scale = 2;
      var c = await renderPageCanvas(doc, i, scale);
      var data = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      var grey = new Uint8Array(c.width * c.height);
      for (var k = 0; k < grey.length; k++) grey[k] = (data[k * 4] * 299 + data[k * 4 + 1] * 587 + data[k * 4 + 2] * 114) / 1000;
      lines = DL.detectLines(grey, c.width, c.height, scale);
      var ink = { grey: grey, w: c.width, h: c.height, scale: scale };
      c.width = c.height = 1;
    }
    return { g: g, W: g.W, H: g.H, items: items, fields: fields, lines: lines, hasText: hasText, ink: ink || null };
  }

  /** Places with ink already in them (a signature drawn or pasted in, handwriting on a scan) are left alone. */
  function markInked(p) {
    p.spots.forEach(function (s) {
      if (s.prefilled || s.kind === 'tick' || s.field) return;
      if (DL.inkInSpot(p.ink.grey, p.ink.w, p.ink.h, p.ink.scale, s, p.items) > 0.012) s.prefilled = 'ink';
    });
  }

  function listNames(names) {
    names = names.filter(Boolean);
    if (!names.length) return 'someone unnamed';
    return names.length === 1 ? names[0] : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
  }

  async function addFiles(files) {
    files = Array.prototype.slice.call(files || []);
    if (!files.length) return;
    var pdfish = files.filter(function (f) { return !/\.json$/i.test(f.name) && f.type !== 'application/json'; });
    if (pdfish.length && !S.ownFiles) {
      // The first of your own files clears the samples away.
      S.ownFiles = true;
      S.docs = S.docs.filter(function (d) { return !d.sample; });
      S.cur.doc = null;
      S.outputs = {};
      if (S.kitIsSample) useEmptyKit();
      resetCheck();
      $('#top-note').textContent = 'Your files stay on this device.';
    }
    showView('docs', { scroll: 'force' });
    for (var i = 0; i < files.length; i++) {
      var f = files[i];
      try {
        var bytes = await readFile(f);
        await addDoc(f.name, bytes);
      } catch (e) {
        toast('"' + f.name + '" could not be read: ' + (e && e.message || 'unknown problem'));
      }
    }
    var first = S.docs.filter(function (d) { return d.status === 'ready'; })[0];
    if (first && !S.cur.doc) S.cur.doc = first.id;
    renderDocs(); updateStatus();
  }

  // ------------------------------------------------------------------
  // The signing kit
  // ------------------------------------------------------------------
  function useEmptyKit() {
    var old = S.kit || {};
    S.kit = { format: 'dotted-line-kit', version: 1, name: '', initials: '', position: '', dateFormat: old.dateFormat || 'dd/mm/yyyy', ink: old.ink || INKS[0].hex, signature: null, initialsMark: null, templates: [] };
    S.kitIsSample = false;
    S.padMode = { signature: 'draw', initials: 'draw' };
    renderKit();
  }

  function kitChanged(opts) {
    S.kitVersion = (S.kitVersion || 0) + 1;
    S.kitIsSample = false;
    S.outputsStale = true;
    artCache = {};
    if (recall('dotted-line-remember') === 'yes') store('dotted-line-kit', JSON.stringify(S.kit));
    if (S.kit && S.kit.name !== S.lastName) { S.lastName = S.kit.name; if (!S.editing) reguessRolesSoon(); }
    if (!opts || !opts.quiet) renderKit();
    updateStatus();
    if (S.view === 'place') renderStage();
  }

  var reguessRolesSoon = debounce(reguessRoles, 700);

  function openKitBytes(bytes, name) {
    var obj;
    try { obj = JSON.parse(new TextDecoder().decode(bytes)); } catch (e) { toast('"' + name + '" is not a signing kit: it could not be read as JSON.'); return; }
    var res = DL.validateKit(obj);
    if (!res.kit) { toast(res.problems[0]); return; }
    S.kit = res.kit;
    S.padMode.signature = res.kit.signature ? modeOf(res.kit.signature) : 'draw';
    S.padMode.initials = res.kit.initialsMark ? modeOf(res.kit.initialsMark) : 'draw';
    kitChanged();
    toast('Opened the kit for ' + (S.kit.name || 'an unnamed signer') + (res.problems.length ? '. ' + res.problems.join(' ') : '.'));
  }
  function modeOf(art) { return art.type === 'drawn' ? 'draw' : art.type === 'typed' ? 'type' : 'photo'; }

  async function saveKit() {
    if (!S.kit || (!S.kit.signature && !S.kit.name)) { toast('There is nothing in your kit to save yet.'); return; }
    // Typed marks also carry a picture, so the Python companion can use them without the fonts.
    var out = JSON.parse(JSON.stringify(S.kit));
    for (var k of ['signature', 'initialsMark']) {
      var art = out[k];
      if (art && art.type === 'typed') {
        var pic = await artPicture(art, S.kit.ink);
        art.png = pic.url; art.w = pic.w; art.h = pic.h;
      }
    }
    var name = 'signing-kit' + (S.kit.name ? '-' + S.kit.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') : '') + '.json';
    download(DL.utf8Bytes(JSON.stringify(out, null, 1)), name, 'application/json');
    toast('Saved ' + name + '. Keep it somewhere private: it holds your signature. Drop it on step 1 or 2 to use it again.', 5200);
  }

  async function openProject(obj, name) {
    var res = DL.readProject(obj);
    if (!res.docs.length) { toast(res.problems[0] || '"' + name + '" holds no documents.'); return; }
    if (!S.ownFiles || S.docs.some(function (d) { return d.sample; })) {
      S.ownFiles = true;
      S.docs = S.docs.filter(function (d) { return !d.sample; });
      S.outputs = {};
      S.cur.doc = null;
      $('#top-note').textContent = 'Your files stay on this device.';
    }
    if (res.kit) { S.kit = res.kit; S.kitIsSample = false; S.padMode.signature = res.kit.signature ? modeOf(res.kit.signature) : 'draw'; S.padMode.initials = res.kit.initialsMark ? modeOf(res.kit.initialsMark) : 'draw'; artCache = {}; }
    else if (S.kitIsSample) useEmptyKit();
    if (res.settings) Object.keys(S.settings).forEach(function (k) { if (res.settings[k] != null && typeof res.settings[k] === typeof S.settings[k]) S.settings[k] = res.settings[k]; });
    for (var i = 0; i < res.docs.length; i++) await addDoc(res.docs[i].name, res.docs[i].bytes, { restore: { role: res.docs[i].role, marks: res.docs[i].marks, skipped: res.docs[i].skipped } });
    toast('Reopened ' + plural(res.docs.length, 'document') + ' from ' + name + (res.problems.length ? '. ' + res.problems.join(' ') : '.'), 5200);
    updateStatus();
  }

  function saveProject() {
    var docs = S.docs.filter(function (d) { return d.status === 'ready' || d.status === 'password'; });
    if (!docs.length) { toast('There are no documents to save yet.'); return; }
    var proj = DL.makeProject(docs, S.kitIsSample ? null : S.kit, S.settings, new Date());
    var name = 'signing-session-' + DL.formatDate(new Date(), 'yyyy-mm-dd') + '.json';
    download(DL.utf8Bytes(JSON.stringify(proj)), name, 'application/json');
    toast('Saved ' + name + ' with ' + plural(docs.length, 'document') + (S.kitIsSample ? '' : ' and your kit') + '. It holds the documents themselves, so keep it private. Drop it here to carry on.', 6000);
  }

  function rememberForm(doc, label) {
    var tpl = DL.makeTemplate(doc.pages, doc.name, doc.marks, doc.role, label, new Date());
    S.kit.templates = (S.kit.templates || []).filter(function (t) {
      return !(t.fp.stem === tpl.fp.stem && JSON.stringify(t.fp.sizes) === JSON.stringify(tpl.fp.sizes)) && t.label !== tpl.label;
    });
    S.kit.templates.push(tpl);
    doc.template = { id: tpl.id, label: tpl.label, why: 'saved just now' };
    kitChanged({ quiet: true });
    toast('Saved \u201c' + tpl.label + '\u201d. Next time a form like this arrives, your ' + plural(tpl.marks.length, 'mark') + ' go straight onto it.' + (S.kitIsSample ? '' : ' Save your kit to keep it.'), 5600);
  }

  // Artwork as pictures, for the page preview and the PDF.
  var artCache = {};
  async function typedPicture(text, fontKey, ink) {
    var f = TYPE_FONTS[fontKey] || TYPE_FONTS.flowing, px = Math.round(110 * f.scale);
    var font = px + 'px "' + f.family + '"';
    try { await document.fonts.load(font, text); } catch (e) { /* fall back to whatever is there */ }
    var c = document.createElement('canvas'), ctx = c.getContext('2d');
    ctx.font = font;
    var w = Math.ceil(ctx.measureText(text).width + px * 0.8), h = Math.ceil(px * 1.9);
    c.width = Math.max(10, w); c.height = h;
    ctx.font = font; ctx.fillStyle = ink; ctx.textBaseline = 'alphabetic';
    ctx.fillText(text, px * 0.4, px * 1.25);
    return trimCanvas(c);
  }

  function trimCanvas(c) {
    var ctx = c.getContext('2d'), d = ctx.getImageData(0, 0, c.width, c.height).data;
    var minX = c.width, minY = c.height, maxX = -1, maxY = -1;
    for (var y = 0; y < c.height; y++) for (var x = 0; x < c.width; x++) {
      if (d[(y * c.width + x) * 4 + 3] > 8) { if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y; }
    }
    if (maxX < 0) return c;
    var m = 6, out = document.createElement('canvas');
    out.width = maxX - minX + 1 + 2 * m; out.height = maxY - minY + 1 + 2 * m;
    out.getContext('2d').drawImage(c, minX - m, minY - m, out.width, out.height, 0, 0, out.width, out.height);
    return out;
  }

  async function tintedPicture(png, ink) {
    var img = await loadImage(png), c = document.createElement('canvas');
    c.width = img.naturalWidth; c.height = img.naturalHeight;
    var ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0);
    ctx.globalCompositeOperation = 'source-in';
    ctx.fillStyle = ink;
    ctx.fillRect(0, 0, c.width, c.height);
    return c;
  }

  function textPicture(text, size, ink) {
    var px = Math.max(24, Math.round(size * 5)), font = px + 'px Helvetica, Arial, "Liberation Sans", sans-serif';
    var c = document.createElement('canvas'), ctx = c.getContext('2d');
    ctx.font = font;
    c.width = Math.ceil(ctx.measureText(text).width + 4); c.height = Math.ceil(px * 1.3);
    ctx.font = font; ctx.fillStyle = ink; ctx.textBaseline = 'alphabetic';
    ctx.fillText(text, 2, Math.round(px * 1.02));
    return c;
  }

  /** A data URL picture of typed or photo artwork, cached by its look. */
  async function artPicture(art, ink) {
    var key = art.type + '|' + (art.text || '') + '|' + (art.font || '') + '|' + (art.png ? art.png.length + art.png.slice(-24) : '') + '|' + ink;
    if (artCache[key]) return artCache[key];
    var c = art.type === 'typed' ? await typedPicture(art.text, art.font, ink) : await tintedPicture(art.png, ink);
    artCache[key] = { url: c.toDataURL('image/png'), w: c.width, h: c.height };
    return artCache[key];
  }

  var pdfHelpers = {
    imageFor: async function (mark, art, kit) {
      if (art.type === 'text') return canvasPng(textPicture(art.text, art.size || 11, art.colour || kit.ink));
      var pic = await artPicture(art, kit.ink);
      return DL.fromBase64(pic.url);
    }
  };

  /** The art for a mark: its own person's signature or initials. */
  function artFor(kind, who) {
    if (!S.kit) return null;
    return DL.artOf(DL.personOf(S.kit, who), kind);
  }

  /** The person whose details and marks step 2 is showing: you, or someone in kit.others. */
  function curPerson() {
    if (S.editing) { var p = (S.kit.others || []).filter(function (o) { return o.id === S.editing; })[0]; if (p) return p; S.editing = null; }
    return S.kit;
  }

  function peopleOptions(selected) {
    return '<option value=""' + (!selected ? ' selected' : '') + '>' + (S.kit.name ? esc(S.kit.name) + ' (you)' : 'You') + '</option>' + (S.kit.others || []).map(function (o) {
      return '<option value="' + esc(o.id) + '"' + (selected === o.id ? ' selected' : '') + '>' + esc(o.name) + '</option>';
    }).join('');
  }

  var SAMPLE_DOCS = ['tenancy-agreement.pdf', 'sponsorship-agreement.pdf', 'kit-loan-form-scan.pdf'];

  // ------------------------------------------------------------------
  // Step 1: documents
  // ------------------------------------------------------------------
  function docVerdict(doc) {
    if (doc.status === 'reading') return '<span class="reading">Reading&hellip;</span><div class="bar"><i style="width:' + Math.round(doc.progress * 100) + '%"></i></div>';
    if (doc.status === 'password') return '<span class="tag warn">Needs its password.</span> It is locked so it cannot be opened without one.';
    if (doc.status === 'error') return '<span class="tag stop">Cannot be signed here.</span>';
    var prog = DL.progress(doc.spots, doc.marks, doc.role);
    var unknown = doc.spots.filter(function (s) { return s.kind === 'unknown'; }).length;
    var ticks = doc.spots.filter(function (s) { return s.kind === 'tick'; }).length;
    var parts = [];
    var before = doc.spots.filter(function (s) { return s.prefilled; }).length;
    if (prog.needed) parts.push('<span class="tag ok">' + plural(prog.needed, 'place') + ' to sign, initial or date' + (doc.role ? ' as the ' + esc(doc.role.toLowerCase()) : '') + '.</span>');
    else if (before) parts.push('<span class="tag ok">Every place' + (doc.role ? ' for the ' + esc(doc.role.toLowerCase()) : '') + ' is already filled in.</span> Nothing is left for you to sign' + (doc.roles.length > 1 ? ' unless you sign as another role (step 3)' : '') + '.');
    else if (unknown) parts.push('<span class="tag warn">' + plural(unknown, 'possible place') + ' to sign: choose what goes on each.</span>');
    else parts.push('<span class="tag warn">No places to sign were found.</span> Add your marks by hand in step 3.');
    if (prog.needed && unknown) parts.push(plural(unknown, 'more line') + ' might be ' + (unknown === 1 ? 'one' : 'some') + ' too.');
    if (ticks) parts.push(plural(ticks, 'tick box', 'tick boxes') + ' left for you to decide.');
    return parts.join(' ');
  }

  function renderDocProgress(doc) {
    var el = $('[data-doc="' + doc.id + '"] .bar i');
    if (el) el.style.width = Math.round(doc.progress * 100) + '%';
  }

  function renderDocs() {
    var list = $('#doc-list');
    var ready = S.docs.filter(function (d) { return d.status === 'ready'; });
    var pages = ready.reduce(function (n, d) { return n + d.pages.length; }, 0);
    var places = ready.reduce(function (n, d) { return n + DL.progress(d.spots, d.marks, d.role).needed; }, 0);
    var lead = $('#docs-lead');
    if (!S.docs.length) lead.innerHTML = 'Nothing here yet. ' + (TOUCH ? 'Choose' : 'Drop') + ' the PDFs you need to sign.';
    else if (!S.ownFiles) lead.innerHTML = 'Three invented documents, already filled in.';
    else if (S.docs.length === 1) lead.innerHTML = '';
    else lead.innerHTML = '<b>' + plural(S.docs.length, 'document') + '</b>, ' + plural(pages, 'page') + ', <b>' + plural(places, 'place') + '</b> for you to sign, initial or date.' +
      (S.docs.some(function (d) { return d.status !== 'ready' && d.status !== 'reading'; }) ? ' Some files need attention below.' : '');
    $('#docs-title').textContent = !S.ownFiles ? 'Or see it done on a sample first' : S.docs.length === 1 ? 'Your document' : 'Your documents';
    $('.tray-main').innerHTML = S.docs.length ? '<b>' + (TOUCH ? 'Add' : 'Drop') + ' another PDF</b>' + (TOUCH ? '' : ' here or <span class="u">choose files</span>') : TOUCH ? '<b>Choose PDFs</b> to sign' : '<b>Drop PDFs here</b> or <span class="u">choose files</span>';
    $('#restore-samples').hidden = SAMPLE_DOCS.every(function (n) { return S.docs.some(function (d) { return d.name === n; }); });
    var openWord = S.ownFiles ? (S.kit && S.kit.signature ? 'Check the places' : 'See the places') : 'See it signed';
    list.innerHTML = '';
    S.docs.forEach(function (doc, idx) {
      var row = document.createElement('article');
      row.className = 'doc' + (doc.fresh ? ' fresh' : '');
      row.setAttribute('data-doc', doc.id);
      var p0 = doc.pages[0];
      var land = p0 && p0.W > p0.H;
      var facts = [DL.humanBytes(doc.size)];
      if (doc.pages.length) facts.unshift(plural(doc.pages.length, 'page'));
      var roles = doc.roles.length > 1 ? '<p class="roles-found">Places for: ' + doc.roles.map(function (r) { return esc(r.role) + ' (' + r.count + ')'; }).join(', ') + '. Signing as <b>' + esc(doc.role || 'anyone') + '</b>; change this in step 3.</p>' : '';
      var issues = doc.issues.length ? '<ul class="issues">' + doc.issues.map(function (i) { return '<li class="' + i.level + '">' + esc(i.text) + '</li>'; }).join('') + '</ul>' : '';
      var pw = doc.status === 'password' ? '<form class="pw" data-pw="' + doc.id + '"><label class="sr" for="pw-' + doc.id + '">Password for ' + esc(doc.name) + '</label><input id="pw-' + doc.id + '" type="password" autocomplete="off" placeholder="Password"><button class="btn small" type="submit">Open</button>' + (doc.pwWrong ? '<span class="tag stop">That password did not work.</span>' : '') + '</form>' : '';
      row.innerHTML = '<div class="sheet' + (land ? ' landscape' : '') + '">' + (p0 && p0.thumb ? '<img alt="" src="' + p0.thumb + '">' : '') + '</div>' +
        '<div><h3 class="doc-name">' + esc(doc.name) + '</h3><p class="doc-facts">' + facts.join(' &middot; ') + '</p>' +
        '<p class="doc-verdict">' + docVerdict(doc) + '</p>' + roles + issues + pw + '</div>' +
        '<div class="doc-actions">' + (doc.status === 'ready' ? '<button type="button" class="btn ' + (idx === 0 ? 'ink' : '') + '" data-open="' + doc.id + '" aria-label="' + openWord + ': ' + esc(doc.name) + '">' + openWord + '</button>' : '') +
        '<button type="button" class="link quiet" data-remove="' + doc.id + '" aria-label="Remove ' + esc(doc.name) + '">Remove</button></div>';
      list.appendChild(row);
      if (doc.fresh && !REDUCED) {
        row.animate([{ opacity: 0, transform: 'translateY(-18px) scale(0.98)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'cubic-bezier(0.2,0.7,0.2,1)', delay: Math.min(idx, 6) * 40, fill: 'backwards' });
      }
      doc.fresh = false;
      if (doc.status === 'ready' && p0 && !p0.thumb) thumb(doc, 0).then(function (url) { if (url) { var img = $('[data-doc="' + doc.id + '"] .sheet'); if (img) img.innerHTML = '<img alt="" src="' + url + '">'; } });
    });
  }

  // ------------------------------------------------------------------
  // Step 2: your marks
  // ------------------------------------------------------------------
  function renderKit() {
    var k = S.kit || {}, person = curPerson();
    // With other people in the kit, whose marks these are comes first; until then it is a quiet line under your details.
    var people = $('#people'), grid = $('#marks-grid'), several = !!(k.others || []).length;
    if (several && people.parentNode !== grid.parentNode) grid.parentNode.insertBefore(people, grid);
    else if (!several && people.parentNode === grid.parentNode) $('#details').appendChild(people);
    people.innerHTML = '<div class="seg people-seg"' + (several ? '' : ' hidden') + ' role="radiogroup" aria-label="Whose marks">' + [{ id: '', name: k.name ? k.name + ' (you)' : 'You' }].concat(k.others || []).map(function (o) {
      return '<button type="button" role="radio" aria-checked="' + ((o.id || null) === (S.editing || null)) + '" data-person="' + esc(o.id) + '">' + esc(o.name) + '</button>';
    }).join('') + '</div><button type="button" class="link" data-act="add-person">Add someone who signs with you</button>' +
      (S.editing ? ' <span class="sep">&middot;</span> <button type="button" class="link" data-act="remove-person">Remove ' + esc(person.name) + '</button>' : '');
    $('#k-name').value = person.name || '';
    $('#k-name').previousElementSibling.textContent = S.editing ? 'Name' : 'Your name';
    $('#k-initials').value = person.initials || '';
    $('#k-position').value = person.position || '';
    $('#details h3').textContent = S.editing ? person.name + '\u2019s details' : 'Your details';
    var now = new Date();
    $('#k-date').innerHTML = Object.keys(DL.DATE_FORMATS).map(function (f) {
      return '<option value="' + f + '"' + (k.dateFormat === f ? ' selected' : '') + '>' + DL.formatDate(now, f) + '</option>';
    }).join('');
    $('#k-ink').innerHTML = INKS.map(function (ink) {
      return '<button type="button" class="ink-chip" role="radio" aria-checked="' + (k.ink === ink.hex) + '" data-ink="' + ink.hex + '"><i style="background:' + ink.hex + '"></i>' + ink.name + '</button>';
    }).join('');
    $('#k-ink').setAttribute('role', 'radiogroup');
    $('#k-ink').setAttribute('aria-label', 'Ink colour');
    $('#k-remember').checked = recall('dotted-line-remember') === 'yes';
    $('#marks-lead').innerHTML = S.kitIsSample ? 'This one belongs to Alex Morgan, the invented sample signer. Draw over it to make your own.'
      : signatureLead();
    ['signature', 'initials'].forEach(renderPad);
    var list = (k.templates || []);
    $('#forms-list').parentNode.open = !!list.length;
    $('#forms-list').innerHTML = list.length ? list.map(function (t) {
      return '<li><span><b>' + esc(t.label) + '</b><span class="note"> ' + plural(t.marks.length, 'mark') + ' on ' + plural(t.fp.pages, 'page') + (t.role ? ', as the ' + esc(t.role.toLowerCase()) : '') + (t.created ? ', saved ' + esc(t.created) : '') + '</span></span><button type="button" class="btn ghost small" data-forget="' + esc(t.id) + '">Forget</button></li>';
    }).join('') : '<li class="note">None yet. In step 3, <b>Remember this form</b> saves where your marks go, so the next copy of the same form is placed for you.</li>';
  }

  function renderPad(which) {
    var block = $('.pad-block[data-art="' + which + '"]');
    var mode = S.padMode[which];
    $('.seg', block).innerHTML = ['draw', 'type', 'photo'].map(function (m) {
      return '<button type="button" role="radio" aria-checked="' + (m === mode) + '" data-mode="' + m + '">' + { draw: 'Draw', type: 'Type', photo: 'Photo' }[m] + '</button>';
    }).join('');
    var body = $('.pad-body', block);
    if (mode === 'draw') drawPad(which, body);
    else if (mode === 'type') typePad(which, body);
    else photoPad(which, body);
  }

  function setArt(which, art) {
    var person = curPerson();
    if (which === 'signature') person.signature = art; else person.initialsMark = art;
  }
  function getArt(which) { var person = curPerson(); return which === 'signature' ? person.signature : person.initialsMark; }

  function drawPad(which, body) {
    var cls = which === 'signature' ? 'sig' : 'ini';
    body.innerHTML = '<div class="paper-pad ' + cls + '"><canvas aria-label="Draw your ' + which + ' here with a mouse, finger or pen"></canvas><div class="baseline"></div><div class="hint">' + (which === 'signature' ? 'Sign here' : 'Initials here') + '</div></div>' +
      '<div class="pad-tools"><button type="button" class="btn small" data-pad="undo">Undo stroke</button><button type="button" class="btn small" data-pad="clear">Clear</button><span class="grow"></span><span class="note" data-pad-note></span></div>';
    var canvas = $('canvas', body), pad = $('.paper-pad', body);
    var art = getArt(which);
    var strokes = art && art.type === 'drawn' ? art.strokes.map(function (s) { return s.slice(); }) : [];
    var fromKit = !!(art && art.type === 'drawn');
    var current = null, start = 0;
    function size() {
      var r = pad.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(10, Math.round(r.width * dpr)); canvas.height = Math.max(10, Math.round(r.height * dpr));
      paint();
    }
    function paint() {
      var ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      var all = strokes.concat(current ? [current] : []);
      if (!all.length) return;
      // Strokes are kept in a 600 by 200 box, whatever size the pad is on screen.
      var segs = scaled(all, { w: canvas.width });
      ctx.strokeStyle = S.kit.ink; ctx.lineCap = 'round';
      segs.forEach(function (s) { ctx.lineWidth = s.w; ctx.beginPath(); ctx.moveTo(s.x1, s.y1); ctx.lineTo(s.x2, s.y2); ctx.stroke(); });
    }
    function scaled(all, box) {
      var k = box.w / 600, out = [];
      all.forEach(function (s) { DL.strokeSegments(s, (getArt(which) && getArt(which).width) || 5).forEach(function (g) { out.push({ x1: g.x1 * k, y1: g.y1 * k, x2: g.x2 * k, y2: g.y2 * k, w: g.w * k }); }); });
      return out;
    }
    function pt(e) {
      var r = canvas.getBoundingClientRect();
      return [DL.round((e.clientX - r.left) / r.width * 600, 1), DL.round((e.clientY - r.top) / r.height * 200, 1), Math.round(e.timeStamp - start), e.pointerType === 'pen' ? DL.round(e.pressure, 2) : undefined].filter(function (v) { return v !== undefined; });
    }
    canvas.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      if (fromKit) { strokes = []; fromKit = false; }
      canvas.setPointerCapture(e.pointerId);
      start = start || e.timeStamp;
      current = [pt(e)];
      pad.classList.add('inked');
      paint();
    });
    canvas.addEventListener('pointermove', function (e) {
      if (!current) return;
      var evs = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
      evs.forEach(function (ev) { current.push(pt(ev)); });
      paint();
    });
    function end() {
      if (!current) return;
      if (current.length > 1 || strokes.length) strokes.push(current);
      current = null;
      commit();
    }
    canvas.addEventListener('pointerup', end);
    canvas.addEventListener('pointercancel', end);
    function commit() {
      setArt(which, strokes.length ? { type: 'drawn', strokes: strokes.map(function (s) { return s.slice(); }), width: 5 } : null);
      $('[data-pad-note]', body).textContent = strokes.length ? plural(strokes.length, 'stroke') : '';
      pad.classList.toggle('inked', !!strokes.length);
      paint();
      kitChanged({ quiet: true });
      renderKitLead();
    }
    $('[data-pad="undo"]', body).addEventListener('click', function () { if (fromKit) { strokes = []; fromKit = false; } else strokes.pop(); commit(); });
    $('[data-pad="clear"]', body).addEventListener('click', function () { strokes = []; fromKit = false; commit(); });
    $('[data-pad-note]', body).textContent = strokes.length ? (fromKit ? 'Draw to replace it.' : plural(strokes.length, 'stroke')) : '';
    pad.classList.toggle('inked', !!strokes.length);
    requestAnimationFrame(size);
    if (window.ResizeObserver) new ResizeObserver(function () { size(); }).observe(pad);
  }

  function signatureLead() {
    return S.kit.signature ? 'Done. It is already on every place that needs it.' : (TOUCH ? 'Draw it with your finger, type it, or use a photo of it on paper.' : 'Draw it, type it, or use a photo of it on paper.');
  }

  function renderKitLead() {
    $('#marks-lead').innerHTML = signatureLead();
  }

  function typePad(which, body) {
    var art = getArt(which);
    var person = curPerson();
    var text = art && art.type === 'typed' ? art.text : which === 'signature' ? (person.name || '') : (person.initials || DL.initialsOf(person.name));
    var font = art && art.type === 'typed' ? art.font : 'flowing';
    body.innerHTML = '<label class="field"><span>Type your ' + (which === 'signature' ? 'name as you sign it' : 'initials') + '</span><input type="text" data-typed value="' + esc(text) + '" maxlength="60"></label>' +
      '<div class="typed-choices" role="radiogroup" aria-label="Handwriting style">' + Object.keys(TYPE_FONTS).map(function (k) {
        var f = TYPE_FONTS[k];
        return '<button type="button" class="typed-choice" role="radio" aria-checked="' + (k === font) + '" data-font="' + k + '" aria-label="' + f.label + '" style="font-family:\'' + f.family + '\';color:' + S.kit.ink + '">' + esc(text || f.label) + '</button>';
      }).join('') + '</div>';
    var input = $('[data-typed]', body);
    function apply() {
      var t = input.value.trim();
      $$('.typed-choice', body).forEach(function (b) { b.textContent = t || TYPE_FONTS[b.getAttribute('data-font')].label; });
      setArt(which, t ? { type: 'typed', text: t, font: font } : null);
      kitChanged({ quiet: true });
      renderKitLead();
    }
    input.addEventListener('input', apply);
    $$('.typed-choice', body).forEach(function (b) {
      b.addEventListener('click', function () {
        font = b.getAttribute('data-font');
        $$('.typed-choice', body).forEach(function (x) { x.setAttribute('aria-checked', String(x === b)); });
        apply();
      });
    });
    if (text && !(art && art.type === 'typed')) apply();
  }

  function photoPad(which, body) {
    var st = S.photo[which] = S.photo[which] || { strength: 0.5, turn: 0 };
    var art = getArt(which);
    body.innerHTML = '<div class="pad-tools" style="margin-top:0;margin-bottom:12px"><button type="button" class="btn small" data-photo="pick">Choose a photo</button>' +
      (which === 'signature' ? '<button type="button" class="link" data-photo="sample">Try the sample photo</button>' : '') + '</div>' +
      '<div class="photo-pair"><figure><div class="ph" data-ph="before">' + (st.src ? '<img alt="Your photo" src="' + st.src + '">' : '<span class="note">Sign on plain paper, photograph it close up in good light.</span>') + '</div><figcaption data-ph-cap>' + (st.caption || 'Before: your photo') + '</figcaption></figure>' +
      '<figure><div class="ph paper" data-ph="after">' + (art && art.type === 'image' ? '<img alt="The ink lifted from your photo" src="' + art.png + '">' : '') + '</div><figcaption>After: ink only, paper removed</figcaption></figure></div>' +
      '<div class="pad-tools photo-tools"' + (st.src || art && art.type === 'image' ? '' : ' hidden') + '><label class="range">Ink strength <input type="range" min="0" max="1" step="0.05" value="' + st.strength + '" data-photo="strength" aria-label="Ink strength"></label>' +
      '<button type="button" class="btn small" data-photo="left" aria-label="Turn a quarter left">Turn left</button><button type="button" class="btn small" data-photo="right" aria-label="Turn a quarter right">Turn right</button></div>' +
      '<ul class="warnings" data-ph-warn></ul>';
    $('[data-photo="pick"]', body).addEventListener('click', function () { S.photoTarget = which; $('#file-photo').click(); });
    var sampleBtn = $('[data-photo="sample"]', body);
    if (sampleBtn) sampleBtn.addEventListener('click', function () { loadPhoto(which, sampleBytes('signature-photo.jpg'), 'signature-photo.jpg'); });
    $('[data-photo="strength"]', body).addEventListener('input', function (e) { st.strength = +e.target.value; liftPhoto(which); });
    $('[data-photo="left"]', body).addEventListener('click', function () { st.turn = (st.turn + 270) % 360; liftPhoto(which); });
    $('[data-photo="right"]', body).addEventListener('click', function () { st.turn = (st.turn + 90) % 360; liftPhoto(which); });
    if (st.warn) showPhotoWarnings(which, st.warn);
  }

  async function loadPhoto(which, bytes, name) {
    var kind = DL.sniff(bytes);
    if (kind === 'heic') { toast('iPhone HEIC photos cannot be read by browsers. Share the photo as JPEG, or set the camera to Most Compatible.', 6000); return; }
    if (['jpeg', 'png', 'webp', 'gif'].indexOf(kind) < 0) { toast('"' + name + '" is not a photo this page can read (JPEG, PNG or WebP).'); return; }
    var st = S.photo[which] = S.photo[which] || { strength: 0.5, turn: 0 };
    var orient = kind === 'jpeg' ? DL.jpegOrientation(bytes) : 1;
    st.src = bytesToDataUrl(bytes, 'image/' + (kind === 'jpeg' ? 'jpeg' : kind));
    st.turn = 0;
    st.caption = 'Before: ' + name + (orient > 1 ? ' (stored ' + DL.ORIENTATION_WORDS[orient] + '; turned upright from its photo tag)' : '');
    S.padMode[which] = 'photo';
    renderPad(which);
    await liftPhoto(which);
  }

  async function liftPhoto(which) {
    var st = S.photo[which];
    if (!st || !st.src) return;
    var img = await loadImage(st.src);
    // Browsers already turn photos upright from their EXIF tag; st.turn is any extra turn asked for.
    var maxSide = 1400, k = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    var w = Math.round(img.naturalWidth * k), h = Math.round(img.naturalHeight * k);
    var side = st.turn % 180 !== 0;
    var c = document.createElement('canvas');
    c.width = side ? h : w; c.height = side ? w : h;
    var ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.translate(c.width / 2, c.height / 2); ctx.rotate(st.turn * Math.PI / 180);
    ctx.drawImage(img, -w / 2, -h / 2, w, h);
    var data = ctx.getImageData(0, 0, c.width, c.height).data;
    var res = DL.liftInk(data, c.width, c.height, { strength: st.strength });
    st.warn = DL.inkWarnings(res, c.width, c.height);
    if (!res.found) { setArt(which, null); showPhotoWarnings(which, st.warn); kitChanged({ quiet: true }); return; }
    var out = document.createElement('canvas');
    out.width = res.w; out.height = res.h;
    var octx = out.getContext('2d'), od = octx.createImageData(res.w, res.h), rgb = DL.hexToRgb01(S.kit.ink);
    for (var i = 0; i < res.alpha.length; i++) {
      od.data[i * 4] = rgb[0] * 255; od.data[i * 4 + 1] = rgb[1] * 255; od.data[i * 4 + 2] = rgb[2] * 255; od.data[i * 4 + 3] = res.alpha[i];
    }
    octx.putImageData(od, 0, 0);
    var png = out.toDataURL('image/png');
    setArt(which, { type: 'image', png: png, w: res.w, h: res.h, source: 'photo' });
    var block = $('.pad-block[data-art="' + which + '"]');
    var after = $('[data-ph="after"]', block);
    if (after) after.innerHTML = '<img alt="The ink lifted from your photo" src="' + png + '">';
    var before = $('[data-ph="before"]', block);
    if (before) { before.innerHTML = ''; c.style.maxWidth = '100%'; c.style.maxHeight = '100%'; before.appendChild(c); }
    showPhotoWarnings(which, st.warn);
    kitChanged({ quiet: true });
    renderKitLead();
  }

  function showPhotoWarnings(which, warn) {
    var ul = $('.pad-block[data-art="' + which + '"] [data-ph-warn]');
    if (ul) ul.innerHTML = (warn || []).map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('');
  }

  // ------------------------------------------------------------------
  // Step 3: place
  // ------------------------------------------------------------------
  function curDoc() {
    var d = S.docs.filter(function (x) { return x.id === S.cur.doc && x.status === 'ready'; })[0];
    if (!d) { d = S.docs.filter(function (x) { return x.status === 'ready'; })[0]; if (d) { S.cur.doc = d.id; S.cur.page = null; } }
    return d || null;
  }

  function renderPlace() {
    var doc = curDoc(), bar = $('#place-bar');
    S.selected = null;
    if (!doc) {
      $('#place-lead').textContent = 'There is nothing to place marks on yet. Bring in a PDF in step 1.';
      bar.innerHTML = ''; $('#whose').hidden = true; ['#place-more', '#page-nav', '#page-list', '#stage-help'].forEach(function (q) { $(q).innerHTML = ''; }); $('#thumbs').innerHTML = ''; $('#stage').innerHTML = ''; $('#palette').innerHTML = '';
      return;
    }
    if (S.cur.page == null || S.cur.page >= doc.pages.length) S.cur.page = startPage(doc);
    var ready = S.docs.filter(function (d) { return d.status === 'ready'; });
    var docSel = ready.length > 1 ? '<label class="field"><span>Document</span><select id="pick-doc">' + ready.map(function (d) {
      var p = DL.progress(d.spots, d.marks, d.role);
      return '<option value="' + d.id + '"' + (d.id === doc.id ? ' selected' : '') + '>' + esc(d.name) + (p.left ? ' (' + p.left + ' left)' : p.needed ? ' (done)' : '') + '</option>';
    }).join('') + '</select></label>' : '';
    var roleSel = doc.roles.length ? '<label class="field"><span>You are signing as</span><select id="pick-role">' + doc.roles.map(function (r) {
      return '<option value="' + esc(r.role) + '"' + (r.role === doc.role ? ' selected' : '') + '>' + esc(r.role) + ' (' + plural(DL.progress(doc.spots, [], r.role).needed, 'place') + ')</option>';
    }).join('') + '<option value=""' + (!doc.role ? ' selected' : '') + '>Everyone (fill every place)</option></select></label>' : '';
    var others = (S.kit.others || []);
    var assignSel = doc.roles.filter(function (r) { return r.role !== doc.role; }).map(function (r) {
      if (!others.length) return '';
      var cur = doc.assign && doc.assign[r.role];
      return '<label class="field"><span>' + esc(r.role) + ' signs here as</span><select data-assign="' + esc(r.role) + '"><option value="">Nobody here: leave for them</option>' + others.map(function (o) {
        return '<option value="' + esc(o.id) + '"' + (cur === o.id ? ' selected' : '') + '>' + esc(o.name) + '</option>';
      }).join('') + '</select></label>';
    }).join('');
    var moreOpen = S.moreOpen ? ' open' : '';
    var more = $('#place-more');
    bar.innerHTML = '<div class="progress" id="progress"></div>' + docSel + roleSel;
    more.innerHTML = '<details class="more-opts"' + moreOpen + '><summary>More for this document</summary><div class="more-in">' + assignSel +
      '<div class="place-actions"><button type="button" class="btn small" data-act="fill">Fill my places again</button><button type="button" class="btn small" data-act="initial-all">Initial every page</button><button type="button" class="btn small" data-act="remember" aria-expanded="false">' + (doc.template ? 'Update saved form' : 'Remember this form') + '</button><button type="button" class="btn small ghost" data-act="clear-marks">Clear all marks</button></div></div></details>';
    $('.more-opts', more).addEventListener('toggle', function (e) { S.moreOpen = e.target.open; });
    var pd = $('#pick-doc');
    if (pd) pd.addEventListener('change', function () { S.cur.doc = pd.value; S.cur.page = null; renderPlace(); });
    var pr = $('#pick-role');
    if (pr) pr.addEventListener('change', function () { changeRole(doc, pr.value || null); });
    $$('[data-assign]', more).forEach(function (sel) {
      sel.addEventListener('change', function () {
        doc.assign = doc.assign || {};
        var r = sel.getAttribute('data-assign');
        if (sel.value) doc.assign[r] = sel.value; else delete doc.assign[r];
        var keep = doc.marks.filter(function (m) { return !m.spot && !m.auto; });
        doc.marks = keep.concat(DL.marksForPeople(doc.spots, doc.role, S.kit, doc.assign));
        S.outputsStale = true;
        renderPlace(); updateStatus();
        toast(sel.value ? DL.personOf(S.kit, sel.value).name + ' now signs as the ' + r.toLowerCase() + ' here.' : 'The ' + r.toLowerCase() + '\u2019s places are left for them.');
      });
    });
    $('#palette').innerHTML = '<span class="label">Add</span>' + ['signature', 'initials', 'date', 'name', 'text', 'tick'].map(function (k) {
      return '<button type="button" class="tool" data-tool="' + k + '" aria-pressed="' + (S.adding === k) + '">' + KIND_LABEL[k] + '</button>';
    }).join('') + '<span class="grow"></span>';
    setAdding(S.adding);
    renderThumbs(doc);
    renderStage();
    renderProgress(doc);
  }

  /** The page to open on: the first with a place still to fill, else where the signature is. */
  function startPage(doc) {
    var p = DL.progress(doc.spots, doc.marks, doc.role);
    if (p.pagesLeft.length) return p.pagesLeft[0];
    var sig = doc.marks.filter(function (m) { return m.kind === 'signature'; })[0];
    if (sig) return sig.page;
    var maybe = doc.spots.filter(function (s) { return s.kind === 'unknown'; })[0];
    return maybe ? maybe.page : 0;
  }

  function rolesFor(doc) {
    return [doc.role].concat(Object.keys(doc.assign || {}).filter(function (r) { return doc.assign[r] && r !== doc.role; }));
  }

  /** Whose places are yours: the role printed by your name, but never one whose places are all filled in already. */
  function guessDocRole(doc) {
    var texts = doc.pages.map(function (p) { return DL.textLines(p.items).map(function (l) { return l.text; }); });
    var open = function (r) { return doc.spots.some(function (s) { return s.role === r && !s.prefilled && !s.skip && s.kind !== 'unknown' && s.kind !== 'tick'; }); };
    var role = DL.guessRole(texts, S.kit && S.kit.name, doc.roles);
    if (role && !open(role)) {
      var other = doc.roles.filter(function (r) { return open(r.role) && !/^(witness|office)$/i.test(r.role); })[0];
      if (other) role = other.role;
    }
    return role;
  }

  /** Your name arrived after the documents (typed in step 2, or a kit opened): look again at whose places are yours. */
  function reguessRoles() {
    var changed = [];
    S.docs.forEach(function (doc) {
      if (doc.status !== 'ready' || doc.roleChosen || doc.template || !doc.roles.length) return;
      var role = guessDocRole(doc);
      if (role === doc.role) return;
      clearWhose(doc);
      doc.role = role;
      if (doc.assign && role) delete doc.assign[role];
      var manual = doc.marks.filter(function (m) { return !m.spot && !m.auto; });
      doc.marks = manual.concat(DL.marksForPeople(doc.spots, role, S.kit || {}, doc.assign));
      changed.push(doc.name + ' (as the ' + String(role).toLowerCase() + ')');
    });
    if (changed.length) { S.outputsStale = true; toast('Your name is printed by another role, so these now fill that role\u2019s places: ' + changed.join(', ') + '.', 5200); }
  }

  /** Which set of lines is yours is an answer about one role: forget it when the role changes. */
  function clearWhose(doc) {
    if (!doc.whose) return;
    sharedLines(doc).forEach(function (q) { if (doc.whose[q.page] != null) q.sets.forEach(function (set) { set.spots.forEach(function (s) { delete s.skip; }); }); });
    delete doc.whose;
  }

  function changeRole(doc, role) {
    if (role !== doc.role) clearWhose(doc);
    doc.role = role;
    doc.roleChosen = true;
    if (doc.assign && role) delete doc.assign[role];
    var manual = doc.marks.filter(function (m) { return !m.spot && !m.auto; });
    doc.marks = manual.concat(DL.marksForPeople(doc.spots, role, S.kit || {}, doc.assign));
    S.outputsStale = true;
    renderPlace(); updateStatus();
    toast(role ? 'Now signing as the ' + role.toLowerCase() + ': ' + plural(DL.progress(doc.spots, doc.marks, role).needed, 'place') + ' for you.' : 'Filling every place in the document.');
  }

  /**
   * Joint tenants, two parents, a couple: the same role with a signature line each on one page. Every set of lines
   * was filled with your name, so ask which one is yours. Returns [{page, sets: [{label, spots}]}].
   */
  function sharedLines(doc) {
    if (doc.template) return [];
    var out = [];
    doc.pages.forEach(function (pg, i) {
      var mine = doc.spots.filter(function (s) {
        return s.page === i && (!s.role || !doc.role || s.role === doc.role) && ['signature', 'date', 'name', 'text'].indexOf(s.kind) >= 0 && !s.prefilled;
      });
      // With "Everyone" chosen, only lines for the same role can be shared.
      var sigs = mine.filter(function (s) { return s.kind === 'signature'; });
      if (sigs.length < 2 || !doc.role && doc.roles.length > 1) return;
      sigs.sort(function (a, b) { return a.y - b.y || a.x - b.x; });
      var sets, columns = Math.abs(sigs[0].y - sigs[1].y) < 8;
      if (columns) {
        sets = sigs.map(function (s) { return { spots: [], sig: s, x: s.x }; });
        mine.forEach(function (s) {
          sets.slice().sort(function (a, b) { return Math.abs(a.sig.x - s.x) + Math.abs(a.sig.y - s.y) / 4 - Math.abs(b.sig.x - s.x) - Math.abs(b.sig.y - s.y) / 4; })[0].spots.push(s);
        });
      } else {
        // Down the page: a new set starts when a kind of line comes round again.
        sets = [];
        mine.sort(function (a, b) { return Math.abs(a.y + a.h - b.y - b.h) < 6 ? a.x - b.x : a.y + a.h - b.y - b.h; }).forEach(function (s) {
          var set = sets[sets.length - 1];
          if (!set || set.spots.some(function (x) { return x.kind === s.kind; })) sets.push(set = { spots: [] });
          set.spots.push(s);
          if (s.kind === 'signature') set.sig = s;
        });
        sets = sets.filter(function (set) { return set.sig; });
      }
      if (sets.length < 2) return;
      var above = 0;
      sets.forEach(function (set, k) {
        var top = Math.min.apply(null, set.spots.map(function (s) { return s.y; })), next = sets[k + 1];
        var items = columns ? pg.items.filter(function (it) { return it.x > set.sig.x - 90 && (!next || next.sig.x < set.sig.x || it.x < next.sig.x - 60); }) : pg.items;
        var own = String(set.sig.label || '').replace(/[_.:\s]+$/, '').trim();
        var head = DL.textLines(items).filter(function (l) {
          return l.base > above && l.base <= top + 4 && l.base > top - 70 && !/_{3}|\.{4}|\u2026/.test(l.text) && /[a-z]{3}/i.test(l.text) && l.text.length < 60;
        }).pop();
        set.label = /\d/.test(own) && own.length < 40 ? own : head ? head.text.replace(/[\s:]+$/, '').replace(/^signed\s+(by|for)\s+(and on behalf of\s+)?(the\s+)?(?=\w)/i, '') : '';
        set.label = set.label.charAt(0).toUpperCase() + set.label.slice(1);
        if (!columns) above = Math.max.apply(null, set.spots.map(function (s) { return s.y + s.h; }));
      });
      sets.forEach(function (set, k) {
        if (!set.label || sets.some(function (o) { return o !== set && o.label === set.label; })) set.name = 'The ' + (['first', 'second', 'third', 'fourth'][k] || (k + 1) + 'th') + ' set';
      });
      sets.forEach(function (set) { set.label = set.name || set.label; });
      out.push({ page: i, sets: sets });
    });
    return out;
  }

  /** The first page still filled with your signature more than once, if you have not said that is right. */
  function openQuestion(doc) {
    return sharedLines(doc).filter(function (q) {
      if (doc.whose && doc.whose[q.page] != null) return false;
      return q.sets.filter(function (set) {
        return doc.marks.some(function (m) { return m.kind === 'signature' && !m.who && m.page === q.page && DL.overlap(m, set.sig) > 0.4; });
      }).length > 1;
    })[0] || null;
  }

  function renderWhose(doc) {
    var box = $('#whose'), q = openQuestion(doc);
    var said = !q && doc.whose ? sharedLines(doc).filter(function (x) { return doc.whose[x.page] != null; })[0] : null;
    var html = '';
    if (q) {
      html = '<p class="whose-q"><b>' + (doc.role ? plural(q.sets.length, 'person', 'people') + ' can sign as the ' + esc(doc.role.toLowerCase()) : 'There are ' + q.sets.length + ' signature lines') + ' on page ' + (q.page + 1) + '.</b> Which lines are yours?</p><div class="whose-a">' +
        q.sets.map(function (set, k) { return '<button type="button" class="btn small" data-whose="' + k + '" data-whose-page="' + q.page + '">' + esc(set.label) + '</button>'; }).join('') +
        '<button type="button" class="btn small ghost" data-whose="all" data-whose-page="' + q.page + '">' + (q.sets.length === 2 ? 'Both are mine' : 'All are mine') + '</button></div>';
    } else if (said) {
      var k = doc.whose[said.page];
      html = '<p class="whose-q">Page ' + (said.page + 1) + ': ' + (k === 'all' ? 'every set of lines is yours.' : 'your lines are <b>' + esc(said.sets[k].label) + '</b>. The rest are left empty.') + ' <button type="button" class="link" data-whose="ask" data-whose-page="' + said.page + '">Change</button></p>';
    }
    box.hidden = !html;
    box.classList.toggle('ask', !!q);
    if (box.innerHTML !== html) box.innerHTML = html;
  }

  /** One set of lines is yours: empty the others and leave them for whoever they belong to. */
  function chooseLines(doc, page, pick) {
    var q = sharedLines(doc).filter(function (x) { return x.page === page; })[0]; if (!q) return;
    doc.whose = doc.whose || {};
    if (pick === 'ask') delete doc.whose[page]; else doc.whose[page] = pick === 'all' ? 'all' : +pick;
    q.sets.forEach(function (set, k) {
      var yours = pick === 'all' || pick === 'ask' || k === +pick;
      set.spots.forEach(function (s) {
        var on = function (m) { return m.page === s.page && DL.overlap(m, s) > 0.4; };
        if (yours) {
          delete s.skip;
          if (!doc.marks.some(on)) doc.marks = doc.marks.concat(DL.marksForSpots([s], doc.role, S.kit || {}));
        } else {
          s.skip = true;
          doc.marks = doc.marks.filter(function (m) { return !on(m); });
        }
      });
    });
    S.selected = null; S.outputsStale = true;
    if (S.cur.page !== page) S.cur.page = page;
    renderStage(); renderProgress(doc); updateStatus();
    var focus = $('#whose button'); if (focus) focus.focus({ preventScroll: true });
  }

  function renderProgress(doc) {
    var roles = rolesFor(doc), p = DL.progress(doc.spots, doc.marks, roles), el = $('#progress');
    if (!el) return;
    var mine = doc.spots.filter(function (s) { return (!s.role || !doc.role || roles.indexOf(s.role) >= 0) && s.kind !== 'unknown' && s.kind !== 'tick'; });
    var dots = mine.slice(0, 40).map(function (s) {
      var on = doc.marks.some(function (m) { return m.page === s.page && DL.overlap(m, s) > 0.4; });
      return '<i class="' + (on ? 'on' : '') + '" title="Page ' + (s.page + 1) + ': ' + KIND_LABEL[s.kind] + '"></i>';
    }).join('');
    renderWhose(doc);
    var asking = !!openQuestion(doc), maybe = doc.spots.filter(function (s) { return s.kind === 'unknown' && !doc.marks.some(function (m) { return m.page === s.page && DL.overlap(m, s) > 0.4; }); });
    var maybeOn = DL.rangeText(maybe.map(function (s) { return s.page + 1; }).filter(function (v, i, a) { return a.indexOf(v) === i; }));
    var head = p.needed ? (p.left ? p.done + ' of ' + p.needed + ' places filled' : 'All ' + p.needed + ' places filled') : plural(doc.marks.length, 'mark') + ' placed';
    var before = doc.spots.filter(function (s) { return s.prefilled; }).length, block = kitBlock();
    var sub = p.left ? p.left + ' left on ' + (p.pagesLeft.length === 1 ? 'page ' : 'pages ') + DL.rangeText(p.pagesLeft.map(function (x) { return x + 1; }))
      : p.needed ? (block || (asking ? 'Say which lines are yours first.' : 'Ready to save.')) : maybe.length ? plural(maybe.length, 'possible place') + ' on ' + (/\D/.test(maybeOn) ? 'pages ' : 'page ') + maybeOn + '.' : doc.marks.length ? 'Ready to save when you are.' : before ? 'Every place here is already filled in.' : 'No signing places were found; add marks with the buttons below.';
    if (!p.needed && !doc.marks.length && before) head = plural(before, 'place') + ' already filled in';
    el.innerHTML = '<span class="big">' + head + '</span><span class="dots" aria-hidden="true">' + dots + '</span><span class="small">' + sub + '</span>' +
      (p.left ? '<button type="button" class="btn ink small fill-now" data-act="fill">Fill the ' + plural(p.left, 'place') + ' left</button>' : '');
    $('#place-lead').innerHTML = '<b>' + esc(doc.name) + '</b>: ' + (doc.template ? 'marks placed from your saved form \u201c' + esc(doc.template.label) + '\u201d. ' : '') + (p.left ? (TOUCH ? 'Tap' : 'Click') + ' a dashed box to fill it.' : asking ? 'Your marks are in every set of lines.' : p.needed ? 'Everything of yours is in.' + (doc.roles.length > 1 && doc.role ? ' Grey boxes are left for the other side.' : '') : (TOUCH ? 'Tap' : 'Click') + (maybe.length ? ' a dashed box to say what goes there, or add a mark anywhere.' : ' a button below, then the page, to add a mark.')) + (doc.route === 'pictures' ? ' This file is locked, so the signed copy is made from pictures of its pages.' : '');
    $$('.thumb', $('#thumbs')).forEach(function (t, i) {
      var left = doc.spots.filter(function (s) { return s.page === i && (!s.role || !doc.role || roles.indexOf(s.role) >= 0) && s.kind !== 'unknown' && s.kind !== 'tick' && !doc.marks.some(function (m) { return m.page === i && DL.overlap(m, s) > 0.4; }); }).length;
      var marks = doc.marks.filter(function (m) { return m.page === i; }).length;
      $('.cap', t).innerHTML = '<span>' + (i + 1) + '</span>' + (left ? '<span class="left">' + left + ' to do</span>' : marks ? '<span class="ok">' + plural(marks, 'mark') + '</span>' : '');
    });
  }

  function renderThumbs(doc) {
    var box = $('#thumbs');
    box.innerHTML = doc.pages.map(function (p, i) {
      return '<button type="button" class="thumb" data-page="' + i + '" aria-current="' + (i === S.cur.page) + '" aria-label="Page ' + (i + 1) + '"><div class="sheet' + (p.W > p.H ? ' landscape' : '') + '" style="aspect-ratio:' + (p.W / p.H).toFixed(4) + ';margin-top:0">' + (p.thumb ? '<img alt="" src="' + p.thumb + '">' : '') + '</div><div class="cap"></div></button>';
    }).join('');
    var io = window.IntersectionObserver ? new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        io.unobserve(en.target);
        var i = +en.target.getAttribute('data-page');
        thumb(doc, i).then(function (url) { var sh = $('.sheet', en.target); if (url && sh && !sh.firstChild) sh.innerHTML = '<img alt="" src="' + url + '">'; });
      });
    }, { root: null, rootMargin: '200px' }) : null;
    $$('.thumb', box).forEach(function (t) { if (io) io.observe(t); else thumb(doc, +t.getAttribute('data-page')); });
  }

  /** A zoomed page opens on its first place of yours, not on its top left corner. */
  function zoomTo(stage, doc, pg, width, seen) {
    var s = doc.marks.concat(doc.spots).filter(function (x) { return x.page === S.cur.page && (!x.role || x.role === doc.role); })[0];
    if (!s) return;
    stage.scrollLeft = Math.max(0, s.x / pg.W * width - seen * 0.3);
    window.scrollTo(0, Math.max(0, stage.getBoundingClientRect().top + window.scrollY + s.y / pg.W * width - window.innerHeight * 0.45));
  }

  var stageToken = 0;
  async function renderStage() {
    var doc = curDoc(), stage = $('#stage');
    if (!doc) return;
    var pg = doc.pages[S.cur.page], token = ++stageToken;
    var page = $('.page', stage);
    if (!page || page.getAttribute('data-key').indexOf(doc.id + ':' + S.cur.page + ':') !== 0 || S.relayout) {
      S.relayout = false;
      // The page sits right next to its list of places: size it from the row, less the list beside it.
      var row = stage.closest('.stage-row'), avail = row && row.clientWidth ? row.clientWidth - (window.innerWidth > 900 ? 278 : 0) : stage.clientWidth;
      var width = Math.min(860, avail || 600), dpr = Math.min(2, window.devicePixelRatio || 1);
      // On a phone the page fits the screen, or is drawn at twice the size and slides under your thumb.
      var phone = window.innerWidth <= 640, zoomed = S.fit === 'width';
      if (phone && zoomed) width = width * 2;
      stage.classList.toggle('zoomed', phone && zoomed);
      if (!zoomed && !phone) width = Math.max(320, Math.min(width, (window.innerHeight - 110) * pg.W / pg.H));
      stage.innerHTML = '<div class="page" data-key="' + doc.id + ':' + S.cur.page + ':' + Math.round(width) + '" style="aspect-ratio:' + (pg.W / pg.H).toFixed(5) + ';width:' + Math.round(width) + 'px;max-width:' + (phone && zoomed ? 'none' : '100%') + '" tabindex="-1"><canvas aria-hidden="true"></canvas><div class="overlay" style="position:absolute;inset:0"></div></div><p class="page-note"></p>';
      page = $('.page', stage);
      if (phone && zoomed) zoomTo(stage, doc, pg, width, avail);
      var canvas = $('canvas', page);
      if (pg.thumb) { var ctx0 = canvas.getContext('2d'); var im = await loadImage(pg.thumb); if (token !== stageToken) return; canvas.width = im.naturalWidth; canvas.height = im.naturalHeight; ctx0.drawImage(im, 0, 0); }
      renderOverlay(doc);
      try {
        var off = await renderPageCanvas(doc, S.cur.page, width * dpr / pg.W);
        if (token !== stageToken) return;
        canvas.width = off.width; canvas.height = off.height;
        canvas.getContext('2d').drawImage(off, 0, 0);
      } catch (e) {
        $('.page-note', stage).textContent = 'This page could not be drawn, but marks can still be placed on it.';
      }
    } else {
      renderOverlay(doc);
    }
    var note = [];
    if (pg.g.rotate) note.push('This page is stored turned ' + pg.g.rotate + ' degrees; it is shown the way it reads.');
    if (!pg.hasText) note.push('This page is a picture (a scan), so places were found from drawn lines.');
    $('.page-note', stage).textContent = note.join(' ');
    $$('.thumb').forEach(function (t) { t.setAttribute('aria-current', String(+t.getAttribute('data-page') === S.cur.page)); });
  }

  function pct(v, total) { return (v / total * 100).toFixed(3) + '%'; }

  function markInner(m) {
    var ink = S.kit ? S.kit.ink : '#1f2f9e';
    if (m.kind === 'signature' || m.kind === 'initials') {
      var art = artFor(m.kind, m.who);
      if (!art) return null;
      if (art.type === 'drawn') {
        var segs = DL.fitStrokes(art.strokes, { x: 0, y: 0, w: m.w, h: m.h }, art.width || 5);
        return '<svg viewBox="0 0 ' + m.w + ' ' + m.h + '" preserveAspectRatio="none">' + segs.map(function (s) {
          return '<line x1="' + s.x1.toFixed(2) + '" y1="' + s.y1.toFixed(2) + '" x2="' + s.x2.toFixed(2) + '" y2="' + s.y2.toFixed(2) + '" stroke-width="' + s.w.toFixed(2) + '"/>';
        }).join('') + '</svg>';
      }
      return { art: art };
    }
    if (m.kind === 'tick') {
      return '<svg viewBox="0 0 ' + m.w + ' ' + m.h + '">' + DL.tickSegments({ x: 0, y: 0, w: m.w, h: m.h }).map(function (s) {
        return '<line x1="' + s.x1 + '" y1="' + s.y1 + '" x2="' + s.x2 + '" y2="' + s.y2 + '" stroke-width="' + s.w + '"/>';
      }).join('') + '</svg>';
    }
    if (m.kind === 'date' && m.parts && !m.text) {
      // A date blank split by slashes: day, month and year each go between them, as on the signed copy.
      var font = ' font-family="Helvetica, Arial, \'Liberation Sans\', sans-serif" fill="' + ink + '"';
      return '<svg viewBox="0 0 ' + m.w + ' ' + m.h + '" preserveAspectRatio="none">' + DL.datePieces(m, S.kit || {}, S.signDate).map(function (pc) {
        return '<text x="' + (pc.x - m.x).toFixed(2) + '" y="' + (pc.base - m.y).toFixed(2) + '" font-size="' + pc.size + '"' + font + '>' + esc(pc.text) + '</text>';
      }).join('') + '</svg>';
    }
    var text = DL.markText(m, S.kit || {}, S.signDate);
    if (!text) return null;
    var size = DL.fitTextSize(text, m), base = m.h - Math.max(1.5, (m.h - size * 0.72) / 2) - size * 0.05;
    return '<svg viewBox="0 0 ' + m.w + ' ' + m.h + '" preserveAspectRatio="xMinYMid meet"><text x="0" y="' + base.toFixed(2) + '" font-size="' + size + '" font-family="Helvetica, Arial, \'Liberation Sans\', sans-serif" fill="' + ink + '">' + esc(text) + '</text></svg>';
  }

  function renderOverlay(doc) {
    var page = $('#stage .page'); if (!page) return;
    var ov = $('.overlay', page), pg = doc.pages[S.cur.page], ink = S.kit ? S.kit.ink : '#1f2f9e';
    ov.innerHTML = '';
    $$('.mark-pop', page).forEach(function (p) { if (!p.classList.contains('remember-pop')) p.remove(); });
    page.classList.toggle('adding', !!S.adding);
    doc.spots.filter(function (s) { return s.page === S.cur.page; }).forEach(function (s, n) {
      var filled = doc.marks.some(function (m) { return m.page === s.page && DL.overlap(m, s) > 0.4; });
      var other = s.role && doc.role && rolesFor(doc).indexOf(s.role) < 0;
      var quiet = !filled && (s.prefilled || s.skip);
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'spot' + (filled ? ' done' : '') + (other ? ' other' : '') + (quiet ? ' quiet' : '') + (s.kind === 'tick' || s.kind === 'unknown' ? ' maybe' : '');
      b.style.left = pct(s.x, pg.W); b.style.top = pct(s.y, pg.H); b.style.width = pct(s.w, pg.W); b.style.height = pct(s.h, pg.H);
      b.setAttribute('data-spot', s.id);
      var label = (other ? s.role + ': ' : '') + KIND_LABEL[s.kind];
      var state = s.prefilled ? ', already filled in' : s.skip ? ', left empty' : '';
      b.setAttribute('aria-label', label + ' place on page ' + (s.page + 1) + state + (s.confidence === 'possible' ? ' (possible)' : ''));
      var flagText = quiet ? '' : other ? (s.w >= 90 ? s.role.toUpperCase() : '') : FLAG_LABEL[s.kind];
      // A callout label: the place's number (as in the list beside the page) and what goes there.
      b.innerHTML = '<span class="flag" data-n="' + (n + 1) + '">' + esc(flagText) + '</span>';
      b.title = label + (s.prefilled ? ': already filled in, so left alone. ' + (TOUCH ? 'Tap' : 'Click') + ' to fill it anyway' : s.skip ? ': you chose to leave it empty. ' + (TOUCH ? 'Tap' : 'Click') + ' to fill it after all' : s.why ? ': found from ' + s.why : '') + (s.kind === 'tick' ? '. Tick boxes are never ticked for you.' : '');
      ov.appendChild(b);
    });
    doc.marks.filter(function (m) { return m.page === S.cur.page; }).forEach(function (m) {
      var el = document.createElement('div');
      el.className = 'mark' + (S.selected === m.id ? ' sel' : '');
      el.setAttribute('data-mark', m.id);
      el.setAttribute('data-kind', KIND_LABEL[m.kind]);
      el.setAttribute('tabindex', '0');
      el.setAttribute('role', 'button');
      el.setAttribute('aria-label', KIND_LABEL[m.kind] + ' on page ' + (m.page + 1) + '. Arrow keys move it, Delete removes it.');
      el.style.left = pct(m.x, pg.W); el.style.top = pct(m.y, pg.H); el.style.width = pct(m.w, pg.W); el.style.height = pct(m.h, pg.H);
      el.style.color = ink; el.style.stroke = ink;
      var inner = markInner(m);
      if (!inner) el.classList.add('placeholder');
      else if (typeof inner === 'string') el.innerHTML = inner;
      else {
        artPicture(inner.art, ink).then(function (pic) { el.innerHTML = '<img alt="" src="' + pic.url + '" style="object-fit:contain">' + el.innerHTML; });
      }
      var grip = document.createElement('span');
      grip.className = 'grip'; grip.setAttribute('aria-hidden', 'true');
      el.appendChild(grip);
      $$('line', el).forEach(function (l) { l.setAttribute('stroke', ink); l.setAttribute('stroke-linecap', 'round'); });
      ov.appendChild(el);
    });
    if (S.selected) showMarkPop(doc);
    renderPageList(doc);
  }

  /** Beside the page: every place on it, whose it is and whether it is filled. Picking one fills or selects it. */
  function renderPageList(doc) {
    var box = $('#page-list'); if (!box) return;
    var i = S.cur.page, roles = rolesFor(doc);
    var spots = doc.spots.filter(function (s) { return s.page === i; });
    var extra = doc.marks.filter(function (m) { return m.page === i && !spots.some(function (s) { return DL.overlap(m, s) > 0.4; }); });
    var rows = spots.map(function (s, n) {
      var mark = doc.marks.filter(function (m) { return m.page === i && DL.overlap(m, s) > 0.4; })[0];
      var theirs = s.role && doc.role && roles.indexOf(s.role) < 0;
      var whose = mark && mark.who ? DL.personOf(S.kit, mark.who).name : theirs ? 'the ' + s.role.toLowerCase() : s.prefilled ? 'someone' : s.kind === 'tick' || s.kind === 'unknown' ? 'you decide' : 'you';
      var state = mark ? 'done' : s.prefilled ? 'before' : s.skip ? 'skipped' : theirs ? 'theirs' : s.kind === 'tick' || s.kind === 'unknown' ? 'maybe' : 'todo';
      var word = { done: 'Filled', before: 'Already filled', skipped: 'Left empty', theirs: 'Left for them', maybe: 'Optional', todo: 'To fill' }[state];
      return '<li class="' + state + '"><button type="button" data-list-spot="' + s.id + '"' + (mark ? ' data-list-mark="' + mark.id + '"' : '') + '><span class="n" aria-hidden="true">' + (n + 1) + '</span><span class="k">' + KIND_LABEL[s.kind] + '</span><span class="w">' + esc(whose) + '</span><span class="st">' + word + '</span></button></li>';
    }).concat(extra.map(function (m) {
      return '<li class="done"><button type="button" data-list-mark="' + m.id + '"><span class="n" aria-hidden="true">+</span><span class="k">' + KIND_LABEL[m.kind] + '</span><span class="w">added by you</span><span class="st">Filled</span></button></li>';
    }));
    box.innerHTML = '<h3>On this page</h3>' + (rows.length ? '<ul>' + rows.join('') + '</ul>' : '<p class="note">No places found on this page. Add a mark with the buttons above if it needs one.</p>');
    var phone = window.innerWidth <= 640, zoomed = S.fit === 'width';
    $('#page-nav').innerHTML = '<div class="turn"><button type="button" class="btn small" data-step-page="-1"' + (i === 0 ? ' disabled' : '') + ' aria-label="Previous page"><i class="arr back" aria-hidden="true"></i></button><span class="where">Page <b>' + (i + 1) + '</b> of ' + doc.pages.length + '</span><button type="button" class="btn small" data-step-page="1"' + (i >= doc.pages.length - 1 ? ' disabled' : '') + ' aria-label="Next page"><i class="arr" aria-hidden="true"></i></button></div>' +
      '<div class="seg fit" role="radiogroup" aria-label="Page size"><button type="button" role="radio" data-fit="page" aria-checked="' + !zoomed + '">' + (phone ? 'Fit' : 'Whole page') + '</button><button type="button" role="radio" data-fit="width" aria-checked="' + zoomed + '">' + (phone ? 'Zoom in' : 'Full width') + '</button></div>';
  }

  function findMark(doc, id) { return doc.marks.filter(function (m) { return m.id === id; })[0]; }

  /** Tapping a place: fill it, or ask what goes there when that is not known. */
  function fillSpot(doc, s, el) {
    if (s.kind === 'unknown') { if (el) openSpotMenu(doc, s, el); return; }
    var already = doc.marks.filter(function (m) { return m.page === s.page && DL.overlap(m, s) > 0.4; })[0];
    if (already) { S.selected = already.id; renderOverlay(doc); var ae = $('[data-mark="' + already.id + '"]'); if (ae) ae.focus({ preventScroll: true }); return; }
    var wasFilled = !!s.prefilled;
    delete s.skip;
    placeMark(doc, s.kind, s.page, 0, 0, s);
    if (wasFilled) toast('That place already had writing in it, so your mark now sits on top. Remove it if that was a mistake.', 4200);
  }

  function placeMark(doc, kind, page, x, y, fromSpot) {
    var pg = doc.pages[page], d = DL.DEFAULT_SIZE[kind];
    var w = d.w, h = d.h;
    if (kind === 'signature' || kind === 'initials') { var a = DL.markAspect(artFor(kind, fromSpot && fromSpot.role && doc.assign && doc.assign[fromSpot.role])); w = Math.min(kind === 'signature' ? 170 : 60, h * a); }
    var box = fromSpot ? { x: fromSpot.x, y: fromSpot.y, w: fromSpot.w, h: fromSpot.h } : { x: DL.clamp(x - w / 2, 0, pg.W - w), y: DL.clamp(y - h / 2, 0, pg.H - h), w: w, h: h };
    var m = DL.newMark(kind, page, box, fromSpot ? { spot: fromSpot.id } : null);
    var assigned = fromSpot && fromSpot.role && doc.assign && doc.assign[fromSpot.role];
    if (assigned && fromSpot.role !== doc.role) m.who = assigned;
    if (kind === 'text' && S.kit && S.kit.position && fromSpot) m.text = S.kit.position;
    doc.marks.push(m);
    S.selected = m.id;
    S.outputsStale = true;
    renderOverlay(doc); renderProgress(doc); updateStatus();
    var el = $('[data-mark="' + m.id + '"]');
    if (el && !REDUCED) el.animate([{ opacity: 0, transform: 'scale(0.9)' }, { opacity: 1, transform: 'none' }], { duration: 180, easing: 'cubic-bezier(0.2,0.7,0.2,1)' });
    if (el) el.focus({ preventScroll: true });
    if (kind === 'text' && !m.text) editMarkText(doc, m);
    return m;
  }

  function showMarkPop(doc) {
    $$('#stage .mark-pop').forEach(function (p) { p.remove(); });
    var m = findMark(doc, S.selected); if (!m || m.page !== S.cur.page) return;
    var page = $('#stage .page'), pg = doc.pages[m.page];
    var pop = document.createElement('div');
    pop.className = 'mark-pop';
    var btns = [];
    if (m.kind === 'date' || m.kind === 'name' || m.kind === 'text') btns.push('<button type="button" data-pop="edit">Edit text</button>');
    if (m.kind === 'initials' || m.kind === 'date' || m.kind === 'name') btns.push('<button type="button" data-pop="every">Same place on every page</button>');
    if ((S.kit.others || []).length && (m.kind === 'signature' || m.kind === 'initials' || m.kind === 'name')) {
      btns.unshift('<label class="sr" for="mark-who">Whose mark</label><select id="mark-who" class="who">' + peopleOptions(m.who) + '</select>');
    }
    var from = m.spot && doc.spots.filter(function (x) { return x.id === m.spot; })[0];
    btns.push('<button type="button" data-pop="dup">Duplicate</button>', '<button type="button" class="danger" data-pop="del">Remove</button>');
    if (from && from.kind !== 'tick') btns.push('<button type="button" data-pop="skip">Leave empty: not mine</button>');
    btns.push('<button type="button" class="done-btn" data-pop="close">Done</button>');
    pop.innerHTML = '<p class="pop-t">' + KIND_LABEL[m.kind] + '</p>' + btns.join('') + (from && from.why ? '<p class="why">Found from ' + esc(from.why) + '.</p>' : '');
    page.appendChild(pop);
    // Keep it on the page: under the mark if it fits, else above it; slide left rather than spill off the edge.
    var pw = page.clientWidth, ph = page.clientHeight, popW = pop.offsetWidth, popH = pop.offsetHeight;
    var under = (m.y + m.h) / pg.H * ph + 12, over = m.y / pg.H * ph - popH - 10;
    pop.style.top = (under + popH <= ph || over < 0 ? under : over) + 'px';
    pop.style.left = Math.max(4, Math.min(m.x / pg.W * pw, pw - popW - 4)) + 'px';
    // On a phone the choices open as a sheet at the foot of the screen: keep the mark in view above it.
    if (window.innerWidth <= 640) {
      var hidden = $('[data-mark="' + m.id + '"]').getBoundingClientRect().bottom - (window.innerHeight - popH - 24);
      if (hidden > 0) window.scrollBy(0, hidden);
    }
    pop.addEventListener('pointerdown', function (e) { e.stopPropagation(); });
    var whoSel = $('#mark-who', pop);
    if (whoSel) whoSel.addEventListener('change', function () { if (whoSel.value) m.who = whoSel.value; else delete m.who; S.outputsStale = true; renderOverlay(doc); });
    pop.addEventListener('click', function (e) {
      var act = e.target.getAttribute('data-pop'); if (!act) return;
      if (act === 'close') { S.selected = null; renderOverlay(doc); return; }
      if (act === 'del') removeMark(doc, m);
      if (act === 'skip') {
        from.skip = true;
        removeMark(doc, m);
        toast('Left empty. It no longer counts as one of your places; ' + (TOUCH ? 'tap' : 'click') + ' it to fill it after all.');
        var se = $('[data-spot="' + from.id + '"]'); if (se) se.focus({ preventScroll: true });
      }
      if (act === 'dup') { var c = DL.newMark(m.kind, m.page, { x: Math.min(pg.W - m.w, m.x + 12), y: Math.min(pg.H - m.h, m.y + 12), w: m.w, h: m.h }, m.text ? { text: m.text } : null); doc.marks.push(c); S.selected = c.id; renderOverlay(doc); renderProgress(doc); }
      if (act === 'every') {
        var n = 0;
        doc.pages.forEach(function (p, i) {
          if (i === m.page) return;
          if (doc.marks.some(function (x) { return x.page === i && x.kind === m.kind && Math.abs(x.y - m.y) < 40; })) return;
          doc.marks.push(DL.newMark(m.kind, i, { x: Math.min(p.W - m.w, m.x), y: Math.min(p.H - m.h, m.y), w: m.w, h: m.h }, m.text ? { text: m.text, auto: true } : { auto: true }));
          n++;
        });
        S.outputsStale = true;
        renderProgress(doc); renderThumbsCaps(doc); updateStatus();
        toast(n ? 'Added the same ' + KIND_LABEL[m.kind].toLowerCase() + ' to ' + plural(n, 'more page') + '.' : 'Every page already has one there.');
      }
      if (act === 'edit') editMarkText(doc, m);
    });
  }

  function renderThumbsCaps(doc) { renderProgress(doc); }

  function editMarkText(doc, m) {
    var pop = $('.mark-pop'); if (!pop) { S.selected = m.id; showMarkPop(doc); pop = $('.mark-pop'); }
    var current = DL.markText(m, S.kit || {}, S.signDate);
    pop.classList.add('editing');
    pop.innerHTML = '<form class="mark-edit"><label class="sr" for="mark-text">Text for this mark</label><input id="mark-text" value="' + esc(current) + '" maxlength="120"><button type="submit">Done</button></form>';
    var input = $('input', pop);
    input.focus(); input.select();
    $('form', pop).addEventListener('submit', function (e) {
      e.preventDefault();
      var v = input.value.trim();
      if (m.kind === 'date' && v === DL.formatDate(S.signDate || new Date(), S.kit.dateFormat)) delete m.text; else m.text = v;
      if (m.kind === 'text' && !v) { removeMark(doc, m); return; }
      S.outputsStale = true;
      renderOverlay(doc);
    });
  }

  function removeMark(doc, m) {
    doc.marks.splice(doc.marks.indexOf(m), 1);
    S.selected = null;
    S.outputsStale = true;
    $$('.mark-pop').forEach(function (p) { p.remove(); });
    renderOverlay(doc); renderProgress(doc); updateStatus();
  }

  // Dragging and resizing marks; clicking spots; placing new marks.
  (function stageEvents() {
    var stage = $('#stage'), drag = null;
    stage.addEventListener('pointerdown', function (e) {
      var doc = curDoc(); if (!doc) return;
      var page = $('.page', stage); if (!page || !page.contains(e.target)) return;
      var markEl = e.target.closest('.mark');
      var rect = page.getBoundingClientRect(), pg = doc.pages[S.cur.page], k = pg.W / rect.width;
      if (markEl) {
        var m = findMark(doc, markEl.getAttribute('data-mark'));
        if (!m) return;
        e.preventDefault();
        if (S.selected !== m.id) { S.selected = m.id; $$('.mark.sel').forEach(function (x) { x.classList.remove('sel'); }); markEl.classList.add('sel'); }
        // Keyboard moves (arrows, Delete) work straight after a click or tap.
        markEl.focus({ preventScroll: true });
        $$('.mark-pop').forEach(function (p) { p.remove(); });
        drag = { m: m, el: markEl, resize: e.target.classList.contains('grip'), sx: e.clientX, sy: e.clientY, ox: m.x, oy: m.y, ow: m.w, oh: m.h, k: k, pg: pg, moved: false };
        markEl.setPointerCapture(e.pointerId);
        return;
      }
      if (e.target.closest('.spot') || e.target.closest('.mark-pop') || e.target.closest('.spot-menu')) return;
      if (S.adding) {
        var x = (e.clientX - rect.left) * k, y = (e.clientY - rect.top) * k;
        placeMark(doc, S.adding, S.cur.page, x, y);
        setAdding(null);
        return;
      }
      if (S.selected) { S.selected = null; renderOverlay(doc); }
      closeSpotMenu();
    });
    stage.addEventListener('pointermove', function (e) {
      if (!drag) return;
      var dx = (e.clientX - drag.sx) * drag.k, dy = (e.clientY - drag.sy) * drag.k, m = drag.m, pg = drag.pg;
      if (Math.abs(dx) + Math.abs(dy) > 1) drag.moved = true;
      if (drag.resize) {
        var nw = DL.clamp(drag.ow + dx, 10, pg.W - m.x);
        var nh = (m.kind === 'signature' || m.kind === 'initials') ? nw * drag.oh / drag.ow : DL.clamp(drag.oh + dy, 8, pg.H - m.y);
        m.w = DL.round(nw, 2); m.h = DL.round(Math.min(nh, pg.H - m.y), 2);
        drag.el.style.width = pct(m.w, pg.W); drag.el.style.height = pct(m.h, pg.H);
      } else {
        m.x = DL.round(DL.clamp(drag.ox + dx, 0, pg.W - m.w), 2); m.y = DL.round(DL.clamp(drag.oy + dy, 0, pg.H - m.h), 2);
        drag.el.style.left = pct(m.x, pg.W); drag.el.style.top = pct(m.y, pg.H);
      }
    });
    function endDrag() {
      if (!drag) return;
      var doc = curDoc(), d = drag;
      drag = null;
      if (d.moved) { S.outputsStale = true; delete d.m.size; }
      renderOverlay(doc); renderProgress(doc); updateStatus();
      var again = $('[data-mark="' + d.m.id + '"]'); if (again) again.focus({ preventScroll: true });
    }
    stage.addEventListener('pointerup', endDrag);
    stage.addEventListener('pointercancel', endDrag);
    stage.addEventListener('click', function (e) {
      var sp = e.target.closest('.spot'); if (!sp) return;
      var doc = curDoc(), s = doc.spots.filter(function (x) { return x.id === sp.getAttribute('data-spot'); })[0];
      if (!s) return;
      // Boxes on lines printed close together overlap: a tap means the line just under it.
      var pgEl = $('.page', stage).getBoundingClientRect(), kk = doc.pages[S.cur.page].W / pgEl.width, tx = (e.clientX - pgEl.left) * kk, ty = (e.clientY - pgEl.top) * kk;
      if (e.detail) {
        var under = doc.spots.filter(function (x) {
          return x.page === S.cur.page && tx >= x.x && tx <= x.x + x.w && ty >= x.y && ty <= x.y + x.h && $('.spot[data-spot="' + x.id + '"]:not(.done)', stage);
        }).sort(function (p, q) { return p.y + p.h - q.y - q.h; })[0];
        if (under && under !== s) { s = under; sp = $('[data-spot="' + s.id + '"]', stage); }
      }
      fillSpot(doc, s, sp);
    });
    stage.addEventListener('keydown', function (e) {
      var doc = curDoc(); if (!doc || !S.selected) return;
      if (e.target.closest('.mark-pop') || e.target.tagName === 'INPUT') return;
      var m = findMark(doc, S.selected); if (!m) return;
      var pg = doc.pages[m.page], step = e.shiftKey ? 10 : 1, handled = true;
      if (e.key === 'ArrowLeft') m.x = DL.clamp(m.x - step, 0, pg.W - m.w);
      else if (e.key === 'ArrowRight') m.x = DL.clamp(m.x + step, 0, pg.W - m.w);
      else if (e.key === 'ArrowUp') m.y = DL.clamp(m.y - step, 0, pg.H - m.h);
      else if (e.key === 'ArrowDown') m.y = DL.clamp(m.y + step, 0, pg.H - m.h);
      else if (e.key === '+' || e.key === '=') { m.w *= 1.08; m.h *= 1.08; }
      else if (e.key === '-') { m.w /= 1.08; m.h /= 1.08; }
      else if (e.key === 'Delete' || e.key === 'Backspace') { removeMark(doc, m); return; }
      else if (e.key === 'Escape') { S.selected = null; renderOverlay(doc); return; }
      else handled = false;
      if (handled) {
        e.preventDefault();
        S.outputsStale = true;
        renderOverlay(doc);
        var el = $('[data-mark="' + m.id + '"]'); if (el) el.focus({ preventScroll: true });
      }
    });
    stage.addEventListener('focusin', function (e) {
      var el = e.target.closest && e.target.closest('.mark');
      if (!el) return;
      var doc = curDoc();
      if (S.selected !== el.getAttribute('data-mark')) { S.selected = el.getAttribute('data-mark'); $$('.mark.sel').forEach(function (x) { x.classList.remove('sel'); }); el.classList.add('sel'); showMarkPop(doc); }
    });
  })();

  function openSpotMenu(doc, s, el) {
    closeSpotMenu();
    var menu = document.createElement('div'), page = $('#stage .page'), pg = doc.pages[s.page];
    menu.className = 'spot-menu';
    menu.setAttribute('role', 'menu');
    menu.innerHTML = '<p class="note" style="padding:4px 10px">What goes on this line?</p>' + ['signature', 'initials', 'date', 'name', 'text'].map(function (k) {
      return '<button type="button" role="menuitem" data-k="' + k + '">' + KIND_LABEL[k] + '</button>';
    }).join('') + '<button type="button" role="menuitem" data-k="ignore">Nothing: not a place to sign</button>';
    menu.style.left = pct(s.x, pg.W);
    menu.style.top = 'calc(' + pct(s.y + s.h, pg.H) + ' + 6px)';
    page.appendChild(menu);
    el.classList.add('asking');
    $('button', menu).focus({ preventScroll: true });
    if (window.innerWidth <= 640) {
      // The choices are a sheet at the foot of the screen: keep the line they are about in view above it.
      var low = el.getBoundingClientRect().bottom - (window.innerHeight - menu.offsetHeight - 40);
      if (low > 0) window.scrollBy(0, low);
    }
    menu.addEventListener('click', function (e) {
      var k = e.target.getAttribute('data-k'); if (!k) return;
      closeSpotMenu();
      if (k === 'ignore') { doc.spots.splice(doc.spots.indexOf(s), 1); renderOverlay(doc); renderProgress(doc); return; }
      s.kind = k;
      var size = DL.DEFAULT_SIZE[k];
      if (k !== 'signature') { s.y = s.y + s.h - size.h - 2; s.h = size.h; s.w = Math.min(s.w, Math.max(size.w, s.w)); }
      placeMark(doc, k, s.page, 0, 0, s);
    });
    menu.addEventListener('keydown', function (e) { if (e.key === 'Escape') { closeSpotMenu(); el.focus(); } });
  }
  function closeSpotMenu() { $$('.spot-menu').forEach(function (m) { m.remove(); }); $$('.spot.asking').forEach(function (m) { m.classList.remove('asking'); }); }

  /** A small form that opens out of the button, for naming a remembered form. */
  function openRemember(btn) {
    var doc = curDoc(); if (!doc) return;
    var old = $('.remember-pop'); if (old) { old.remove(); btn.setAttribute('aria-expanded', 'false'); return; }
    if (!doc.marks.length) { toast('Place your marks first; then the form can be remembered with them.'); return; }
    var first = DL.textLines(doc.pages[0].items)[0];
    var guess = doc.template ? doc.template.label : first && first.text.length < 60 ? first.text : doc.name.replace(/\.pdf$/i, '');
    var pop = document.createElement('form');
    pop.className = 'remember-pop mark-pop';
    pop.innerHTML = '<label class="sr" for="remember-name">Name for this form</label><input id="remember-name" maxlength="80" value="' + esc(guess) + '"><button type="submit">Save</button>';
    btn.parentNode.appendChild(pop);
    pop.style.left = btn.offsetLeft + 'px'; pop.style.top = btn.offsetTop + btn.offsetHeight + 8 + 'px';
    btn.setAttribute('aria-expanded', 'true');
    var input = $('input', pop); input.focus(); input.select();
    pop.addEventListener('submit', function (e) {
      e.preventDefault();
      rememberForm(doc, input.value.trim() || guess);
      pop.remove(); btn.setAttribute('aria-expanded', 'false');
      btn.textContent = 'Update saved form';
    });
    pop.addEventListener('keydown', function (e) { if (e.key === 'Escape') { pop.remove(); btn.setAttribute('aria-expanded', 'false'); btn.focus(); } });
  }

  function setAdding(kind) {
    S.adding = kind;
    $$('.tool').forEach(function (t) { t.setAttribute('aria-pressed', String(t.getAttribute('data-tool') === kind)); });
    var page = $('#stage .page'); if (page) page.classList.toggle('adding', !!kind);
    $('#stage-help').classList.toggle('now', !!kind);
    $('#stage-help').textContent = kind ? (TOUCH ? 'Tap the page where the ' + KIND_LABEL[kind].toLowerCase() + ' should go.' : 'Click on the page where the ' + KIND_LABEL[kind].toLowerCase() + ' should go. Press Escape to cancel.')
      : TOUCH ? 'Tap a mark to move, resize or remove it.' : 'Drag a mark to move it, drag its corner to resize. With a mark selected: arrow keys nudge it, Delete removes it.';
  }

  // ------------------------------------------------------------------
  // Step 4: save
  // ------------------------------------------------------------------
  function kitBlock() {
    var docs = S.docs.filter(function (d) { return d.status === 'ready'; });
    var needsSig = docs.some(function (d) { return d.marks.some(function (m) { return m.kind === 'signature'; }); });
    if (S.kitIsSample && docs.some(function (d) { return !d.sample; })) return 'You are still using the sample signer’s signature. Make your own in step 2 first.';
    if (needsSig && (!S.kit || !S.kit.signature) && docs.some(function (d) { return d.marks.some(function (m) { return m.kind === 'signature' && !m.who; }); })) return 'There is no signature in your kit yet. Draw, type or photograph it in step 2.';
    var lacking = null;
    docs.forEach(function (d) { d.marks.forEach(function (m) { if (m.who && m.kind === 'signature' && !DL.personOf(S.kit, m.who).signature) lacking = DL.personOf(S.kit, m.who).name; }); });
    if (lacking) return lacking + ' has places to sign but no signature yet. Add it in step 2.';
    return null;
  }

  function renderSettings() {
    var s = S.settings;
    $('#settings-in').innerHTML =
      '<div class="opt" role="radiogroup" aria-label="How to save"><span class="h">How to save</span>' +
      '<label class="radio"><input type="radio" name="mode" value="append"' + (s.saveMode === 'append' ? ' checked' : '') + '><span>Add to the end of the original <em class="note">(recommended)</em><br><span class="note">The original bytes stay untouched inside the signed copy, so anyone can prove nothing else was changed.</span></span></label>' +
      '<label class="radio"><input type="radio" name="mode" value="rewrite"' + (s.saveMode === 'rewrite' ? ' checked' : '') + '><span>Write a new, tidy file<br><span class="note">Sometimes smaller. Use it if a website rejects the first kind.</span></span></label></div>' +
      '<div class="opt"><span class="h">Inside the file</span>' +
      '<label class="radio"><input type="checkbox" data-set="flattenForms"' + (s.flattenForms ? ' checked' : '') + '><span>Flatten form fields<br><span class="note">Fixes the boxes you filled so they cannot be edited afterwards; empty boxes for the other side stay fillable. Skipped when the file is already digitally signed.</span></span></label>' +
      '<label class="radio"><input type="checkbox" data-set="embedRecord"' + (s.embedRecord ? ' checked' : '') + '><span>Keep a signing record in the file<br><span class="note">Who signed, when, where each mark is and the original’s fingerprint. Invisible on the page.</span></span></label>' +
      '<label class="radio"><input type="checkbox" data-set="recordPage"' + (s.recordPage ? ' checked' : '') + '><span>Add a signing record page at the end</span></label></div>' +
      '<div class="opt"><span class="h">File names</span><label class="field"><span class="sr">File name pattern</span><select data-set="pattern">' +
      [['{name}-signed', 'tenancy-agreement-signed.pdf'], ['{name} signed {date}', 'tenancy-agreement signed ' + DL.formatDate(new Date(), 'yyyy-mm-dd') + '.pdf'], ['Signed {name}', 'Signed tenancy-agreement.pdf']].map(function (p) {
        return '<option value="' + p[0] + '"' + (s.pattern === p[0] ? ' selected' : '') + '>' + p[1] + '</option>';
      }).join('') + '</select></label>' +
      '<span class="h" style="margin-top:8px">Locked files</span><label class="field"><span class="sr">Picture sharpness for locked files</span><select data-set="dpi"><option value="150"' + (s.dpi === 150 ? ' selected' : '') + '>Standard pictures (150 dpi, smaller)</option><option value="220"' + (s.dpi === 220 ? ' selected' : '') + '>Sharp pictures (220 dpi, larger)</option></select></label></div>';
  }

  var building = null;
  async function buildOutputs() {
    if (building) return building;
    building = (async function () {
      S.signDate = S.signDate || new Date();
      var when = new Date();
      for (var i = 0; i < S.docs.length; i++) {
        var doc = S.docs[i];
        if (doc.status !== 'ready') continue;
        if (!doc.marks.length) { delete S.outputs[doc.id]; continue; }
        var key = JSON.stringify([doc.marks, S.settings, S.kitVersion || 0, S.kitIsSample]);
        var prev = S.outputs[doc.id];
        if (prev && prev.key === key && !prev.error) continue;
        renderOutputBusy(doc);
        try {
          S.outputs[doc.id] = await signOne(doc, when, key);
        } catch (e) {
          S.outputs[doc.id] = { key: key, error: e && e.message === 'encrypted' ? 'This file is locked; reopen it with its password.' : 'Signing failed: ' + (e && e.message || e) };
        }
        await tick();
      }
      S.outputsStale = false;
    })();
    try { await building; } finally { building = null; }
  }

  async function signOne(doc, when, key) {
    var plan = {
      doc: { name: doc.name, sha256: doc.sha, size: doc.size, pageCount: doc.pages.length },
      geoms: doc.pages.map(function (p) { return p.g; }), marks: doc.marks, kit: S.kit, when: S.signDate,
      settings: { saveMode: doc.repair ? 'rewrite' : S.settings.saveMode, flattenForms: S.settings.flattenForms, embedRecord: S.settings.embedRecord, recordPage: S.settings.recordPage }
    };
    var res;
    if (doc.route === 'pictures') {
      var pics = [], scale = S.settings.dpi / 72;
      for (var i = 0; i < doc.pages.length; i++) {
        var c = await renderPageCanvas(doc, i, scale);
        pics.push({ jpeg: DL.fromBase64(c.toDataURL('image/jpeg', 0.86)), W: doc.pages[i].W, H: doc.pages[i].H });
        c.width = c.height = 1;
        await tick();
      }
      res = await DL.signFromPictures(PDFLib, pics, plan, pdfHelpers);
    } else {
      res = await DL.signPdf(PDFLib, doc.work || doc.bytes, plan, pdfHelpers);
    }
    // Open the result again to prove it reads, and draw its busiest page.
    var check = { opens: false, pages: 0 };
    var busiest = 0, counts = {};
    doc.marks.forEach(function (m) { counts[m.page] = (counts[m.page] || 0) + 1; if (counts[m.page] > (counts[busiest] || 0)) busiest = m.page; });
    try {
      var reopened = await openPdf(res.bytes);
      check.opens = true; check.pages = reopened.numPages;
      var pg = await reopened.getPage(busiest + 1);
      var vp = pg.getViewport({ scale: 200 / doc.pages[busiest].W, rotation: pg.rotate });
      var cv = document.createElement('canvas'); cv.width = Math.round(vp.width); cv.height = Math.round(vp.height);
      var ctx = cv.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
      await pg.render({ canvasContext: ctx, viewport: vp }).promise;
      check.after = cv.toDataURL('image/jpeg', 0.85);
      await reopened.destroy();
    } catch (e) { check.error = e && e.message; }
    var before = await thumb(doc, busiest);
    return {
      key: key, bytes: res.bytes, name: DL.outputName(doc.name, S.settings.pattern, when), saveMode: res.saveMode, notes: res.notes,
      record: res.record, prefix: DL.startsWithBytes(res.bytes, doc.bytes), sha: DL.sha256(res.bytes), check: check,
      busiest: busiest, before: before, landscape: doc.pages[busiest].W > doc.pages[busiest].H
    };
  }

  function renderOutputBusy(doc) {
    var el = $('[data-out="' + doc.id + '"] .out-facts');
    if (el) el.innerHTML = '<span>Signing&hellip;</span>';
  }

  async function renderSave() {
    renderSettings();
    $('#view-save h2').textContent = S.docs.filter(function (d) { return d.status === 'ready'; }).length > 1 ? 'Save your signed copies' : 'Save your signed copy';
    var block = kitBlock(), docs = S.docs.filter(function (d) { return d.status === 'ready'; });
    var main = $('#save-main'), outs = $('#outputs');
    if (!docs.length) { $('#save-lead').textContent = 'Nothing to save yet: bring in a PDF in step 1.'; main.innerHTML = ''; outs.innerHTML = ''; return; }
    if (block) {
      $('#save-lead').textContent = block;
      main.innerHTML = '<button type="button" class="btn primary big" data-goto="marks">Make your signature</button>';
      outs.innerHTML = '';
      return;
    }
    var left = docs.reduce(function (n, d) { return n + DL.progress(d.spots, d.marks, d.role).left; }, 0);
    $('#save-lead').innerHTML = left ? '<b>' + plural(left, 'place') + ' still to fill.</b> You can save anyway, or go back to step 3.' : 'Made, then opened again to check it reads.';
    main.innerHTML = '<div><p class="sum">Preparing ' + plural(docs.length, 'signed copy', 'signed copies') + '&hellip;</p></div>';
    if (!outs.children.length || S.outputsStale) outs.innerHTML = docs.map(function (d) { return '<article class="out" data-out="' + d.id + '"><div></div><div><h3 class="out-name">' + esc(d.name) + '</h3><p class="out-facts"><span>Waiting&hellip;</span></p></div></article>'; }).join('');
    await buildOutputs();
    if (S.view !== 'save') return;
    var ok = docs.filter(function (d) { return d.marks.length && S.outputs[d.id] && !S.outputs[d.id].error; });
    var total = ok.reduce(function (n, d) { return n + S.outputs[d.id].bytes.length; }, 0);
    main.innerHTML = '<div><p class="sum">' + plural(ok.length, 'signed copy', 'signed copies') + ' ready</p><p class="sum-sub">' + DL.humanBytes(total) + ' in all. Nothing has left this device.</p></div>' +
      (ok.length > 1 ? '<button type="button" class="btn primary big" data-act="zip">Download all (.zip)</button>' : ok.length ? '<button type="button" class="btn primary big" data-dl="' + ok[0].id + '">Download the signed copy</button>' : '');
    outs.innerHTML = docs.map(function (d) { return outputHtml(d, S.outputs[d.id]); }).join('');
    // Changed since it was downloaded: say so rather than showing the old "Saved".
    if (S.lastDone && S.lastDone.key === madeKey()) showDone(S.lastDone, true);
    else { S.lastDone = null; var oldNote = $('.done-note'); if (oldNote) oldNote.remove(); updateStatus(); }
  }

  function outputHtml(doc, out) {
    if (!doc.marks.length) return '<article class="out" data-out="' + doc.id + '"><div></div><div><h3 class="out-name">' + esc(doc.name) + '</h3><ul class="checks"><li class="warn">Nothing has been placed on this one yet, so there is no signed copy.</li></ul><div class="out-actions"><button type="button" class="btn small" data-goto-doc="' + doc.id + '">Place marks on it</button></div></div></article>';
    if (!out) return '';
    if (out.error) return '<article class="out" data-out="' + doc.id + '"><div></div><div><h3 class="out-name">' + esc(doc.name) + '</h3><ul class="checks"><li class="stop">' + esc(out.error) + '</li></ul></div></article>';
    var added = out.bytes.length - doc.size;
    var markPages = DL.describeMarks(doc.marks);
    var checks = [];
    checks.push(out.check.opens ? 'Opens correctly: ' + plural(out.check.pages, 'page') + (S.settings.recordPage ? ' (with the record page)' : '') : 'Could not be opened again (' + esc(out.check.error) + ')');
    if (doc.marks.length) checks.push(markPages.join('; '));
    if (out.saveMode === 'append') checks.push(out.prefix ? 'Your original is kept byte for byte inside the signed copy' : 'Added to the original');
    if (out.saveMode === 'picture') checks.push('Made from pictures of the pages (the original is locked)');
    var notes = (out.notes || []).map(function (n) { return '<li class="warn">' + esc(n) + '</li>'; }).join('');
    var left = DL.progress(doc.spots, doc.marks, doc.role).left;
    if (left) notes = '<li class="warn">' + plural(left, 'place') + ' for you still empty</li>' + notes;
    var twice = openQuestion(doc);
    if (twice) notes = '<li class="warn"><b>Your signature is on ' + twice.sets.length + ' lines on page ' + (twice.page + 1) + '.</b> If one is for someone else, choose Change something and say which are yours</li>' + notes;
    if (doc.meta.signatures.length) notes += '<li class="warn">The existing digital signature will show as &ldquo;changed after signing&rdquo; in PDF readers. That is expected when you add your own signature.</li>';
    return '<article class="out" data-out="' + doc.id + '"><div class="ba"><figure><div class="sheet' + (out.landscape ? ' landscape' : '') + '">' + (out.before ? '<img alt="Page ' + (out.busiest + 1) + ' before signing" src="' + out.before + '">' : '') + '</div><figcaption>Before</figcaption></figure>' +
      '<figure><div class="sheet' + (out.landscape ? ' landscape' : '') + '">' + (out.check.after ? '<img alt="Page ' + (out.busiest + 1) + ' of the signed copy" src="' + out.check.after + '">' : '') + '</div><figcaption>After, page ' + (out.busiest + 1) + '</figcaption></figure></div>' +
      '<div><h3 class="out-name">' + esc(out.name) + '</h3><p class="out-facts"><span><b>' + DL.humanBytes(out.bytes.length) + '</b> (' + (added >= 0 ? '+' : '') + DL.humanBytes(Math.abs(added)).replace(/^/, added < 0 ? '-' : '') + ')</span><span>from ' + esc(doc.name) + '</span></p>' +
      '<ul class="checks">' + checks.map(function (c) { return '<li>' + esc(c) + '</li>'; }).join('') + notes + '</ul>' +
      '<details class="fp"><summary>Fingerprints</summary><p><span>Original</span> ' + doc.sha + '</p><p><span>Signed copy</span> ' + out.sha + '</p></details>' +
      '<div class="out-actions"><button type="button" class="btn ink" data-dl="' + doc.id + '" aria-label="Download ' + esc(out.name) + '">Download</button><button type="button" class="btn ghost small" data-goto-doc="' + doc.id + '">Change something</button></div></div></article>';
  }

  /** What the signed copies hold now, to tell whether the ones downloaded are still the latest. */
  function madeKey() { return S.docs.map(function (d) { return S.outputs[d.id] ? S.outputs[d.id].sha : ''; }).join(' '); }

  function showDone(info, quiet) {
    S.lastDone = info;
    info.key = madeKey();
    var outs = $('#outputs'), old = $('.done-note'); if (old) old.remove();
    var el = document.createElement('div');
    el.className = 'done-note';
    el.setAttribute('role', 'status');
    el.innerHTML = '<svg class="stamp' + (quiet ? '' : ' go') + '" viewBox="0 0 46 46" aria-hidden="true"><circle cx="23" cy="23" r="21" fill="none" stroke="var(--ink-hi)" stroke-width="2.5" stroke-dasharray="2 4"/><path d="M13 24l7 7 14-16" fill="none" stroke="var(--ink-hi)" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
      '<div><p class="h">Saved ' + esc(info.what) + '</p><p>Check it in your downloads, then send it back the way it was asked for (usually by email). When the countersigned copy returns, compare it in step 5.</p></div>';
    outs.parentNode.insertBefore(el, outs);
  }

  async function downloadOne(id) {
    var doc = S.docs.filter(function (d) { return d.id === id; })[0], out = S.outputs[id];
    if (!doc || !out || out.error) return;
    if (S.outputsStale) { await buildOutputs(); out = S.outputs[id]; }
    download(out.bytes, out.name, 'application/pdf');
    toast('Saved ' + out.name + ' (' + DL.humanBytes(out.bytes.length) + ').');
    showDone({ what: out.name });
    updateStatus();
  }

  async function downloadZip() {
    if (S.outputsStale) await buildOutputs();
    var files = S.docs.filter(function (d) { return d.marks.length && S.outputs[d.id] && !S.outputs[d.id].error; }).map(function (d) { return { name: S.outputs[d.id].name, bytes: S.outputs[d.id].bytes }; });
    if (!files.length) return;
    var name = 'signed-copies-' + DL.formatDate(new Date(), 'yyyy-mm-dd') + '.zip';
    download(DL.makeZip(files), name, 'application/zip');
    toast('Saved ' + name + ' with ' + plural(files.length, 'signed copy', 'signed copies') + '.');
    showDone({ what: name + ' (' + plural(files.length, 'signed copy', 'signed copies') + ')' });
  }

  // ------------------------------------------------------------------
  // Step 5: check a copy
  // ------------------------------------------------------------------
  async function readSide(name, bytes, password) {
    var side = { name: name, bytes: bytes, size: bytes.length, kind: DL.sniff(bytes) };
    if (side.kind !== 'pdf') { side.error = explainNotPdf(side.kind, name); return side; }
    side.meta = DL.inspectPdfBytes(bytes);
    // A file you have already unlocked in step 1 opens here with the same password.
    var sha = side.meta.encrypted ? DL.sha256(bytes) : '', known = sha && S.docs.filter(function (d) { return d.sha === sha && d.password; })[0];
    try { side.pdf = await openPdf(bytes, password || (known && known.password)); }
    catch (e) {
      if (e && e.name === 'PasswordException') { side.error = 'This copy is locked with a password. Open it in step 1 with its password, then choose it here again.'; return side; }
      var fixed = DL.repairPdf(bytes);
      if (!fixed) { side.error = 'This file could not be read.'; return side; }
      side.pdf = await openPdf(fixed.bytes); side.repaired = true;
    }
    side.pages = [];
    var rec = DL.readRecord(bytes);
    for (var i = 0; i < side.pdf.numPages; i++) {
      var pg = await readPage({ pdf: side.pdf }, i, DL.signedFieldNames(bytes), side.pdf.numPages), places = recordPlaces(rec, i, 1);
      // A scan, or a page saved as a picture, with only typed names and dates on top is still a picture.
      if (places.length && pg.hasText) {
        var printed = pg.items.filter(function (it) {
          return !places.some(function (m) { return it.x >= m.x - 4 && it.x <= m.x + m.w + 4 && it.base >= m.y - 4 && it.base <= m.y + m.h + 4; });
        });
        if (!printed.length) { pg.hasText = false; pg.items = []; }
      }
      side.pages.push(pg);
    }
    side.spots = [];
    side.pages.forEach(function (p, k) { side.spots = side.spots.concat(DL.findSpots(p, k)); });
    side.hasText = side.pages.some(function (p) { return p.hasText; });
    return side;
  }

  function greyOf(canvas) {
    var d = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data, g = new Uint8Array(canvas.width * canvas.height);
    for (var k = 0; k < g.length; k++) g[k] = (d[k * 4] * 299 + d[k * 4 + 1] * 587 + d[k * 4 + 2] * 114) / 1000;
    return g;
  }

  /** Compare two pages that both have text: word by word and pixel by pixel. */
  async function compareTyped(a, b, i, j, entry, shares) {
    var pa = a.pages[i], pb = b.pages[j], scale = 1.2;
    var ca = await renderPageCanvas({ pdf: a.pdf }, i, scale);
    var cb = await renderPageCanvas({ pdf: b.pdf }, j, scale * pa.W / pb.W);
    var w = Math.min(ca.width, cb.width), h = Math.min(ca.height, cb.height);
    var da = ca.getContext('2d').getImageData(0, 0, w, h).data, db = cb.getContext('2d').getImageData(0, 0, w, h).data;
    var diff = DL.diffMask(da, db, w, h);
    var regions = DL.changeRegions(diff.mask, w, h, 6, 8).map(function (r) { return { x: r.x / scale, y: r.y / scale, w: r.w / scale, h: r.h / scale, pixels: r.pixels }; });
    entry.remade = diff.changed / (w * h) > 0.08;
    entry.regions = entry.remade ? [] : regions;
    var ratio = pa.W / pb.W;
    var itemsB = pb.items.map(function (it) { return { str: it.str, x: it.x * ratio, base: it.base * ratio, size: it.size * ratio, w: it.w * ratio }; });
    var ops = DL.diffWords(DL.wordsOf(pa.items), DL.wordsOf(itemsB));
    entry.textChanges = DL.groupChanges(ops);
    shares.push(DL.sameShare(ops));
    ca.width = cb.width = 1;
  }

  /** Compare pages when either is a scan: line the scan up, then compare ink for ink. */
  async function compareScanned(a, b, i, j, entry) {
    var pa = a.pages[i], pb = b.pages[j], scale = 2;
    var ca = await renderPageCanvas({ pdf: a.pdf }, i, scale);
    var cb = await renderPageCanvas({ pdf: b.pdf }, j, scale * pa.W / pb.W);
    var ma = DL.inkMask(greyOf(ca), ca.width, ca.height, 140), mb = DL.inkMask(greyOf(cb), cb.width, cb.height, 140);
    var t = DL.alignScan(ma, ca.width, ca.height, mb, cb.width, cb.height);
    entry.textChanges = [];
    entry.regions = []; entry.missing = [];
    if (!t || t.overlap < 0.55) { entry.unaligned = true; ca.width = cb.width = 1; return; }
    var d = DL.scanDifferences(ma, ca.width, ca.height, mb, cb.width, cb.height, t, { minPixels: 110, grow: 3 });
    var pt = function (r) { return { x: r.x / scale, y: r.y / scale, w: r.w / scale, h: r.h / scale, pixels: r.pixels }; };
    entry.regions = d.added.map(pt);
    entry.missing = d.missing.map(pt);
    entry.scan = { turn: DL.round(t.angB - t.angA, 1), size: Math.round(100 / t.scale), overlap: t.overlap };
    entry.map = { t: t, sa: scale, sb: scale * pa.W / pb.W };
    ca.width = cb.width = 1;
  }

  async function runCheck() {
    var a = S.check.a, b = S.check.b;
    renderSlots();
    if (!a || !b || a.error || b.error) { renderVerdict(); return; }
    var res = { pages: [], pagesA: a.pages.length, pagesB: b.pages.length };
    var prefix = DL.startsWithBytes(b.bytes, a.bytes);
    if (prefix) res.prefix = { updates: Math.max(1, (DL.latin1(b.bytes.subarray(a.bytes.length)).match(/%%EOF/g) || []).length) };
    res.record = DL.readRecord(b.bytes);
    res.bothText = a.hasText && b.hasText;
    // Pair the pages by their wording first, so an added page does not throw off the rest.
    var pairs = DL.alignPages(a.pages.map(function (p) { return DL.pageWords(p.items); }), b.pages.map(function (p) { return DL.pageWords(p.items); }));
    res.extraPages = pairs.filter(function (p) { return p.a == null; }).map(function (p) { return p.b; });
    res.missingPages = pairs.filter(function (p) { return p.b == null; }).map(function (p) { return p.a; });
    var shares = [];
    for (var k = 0; k < pairs.length; k++) {
      var pr = pairs[k];
      if (pr.a == null || pr.b == null) continue;
      var pa = a.pages[pr.a], pb = b.pages[pr.b];
      var entry = { index: pr.a, bIndex: pr.b, spots: a.spots.filter(function (s) { return s.page === pr.a; }).concat(recordPlaces(res.record, pr.b, pa.W / pb.W)), W: pa.W, H: pa.H };
      if (pa.hasText && pb.hasText) await compareTyped(a, b, pr.a, pr.b, entry, shares);
      else await compareScanned(a, b, pr.a, pr.b, entry);
      res.pages.push(entry);
      await tick();
    }
    var share = shares.length ? shares.reduce(function (x, y) { return x + y; }, 0) / shares.length : 1;
    if (share < 0.5) res.different = Math.max(0.01, share);
    res.verdict = DL.checkVerdict(res);
    res.remade = res.pages.filter(function (p) { return p.remade; }).map(function (p) { return p.index + 1; });
    res.scanned = res.pages.filter(function (p) { return p.scan; });
    res.unaligned = res.pages.filter(function (p) { return p.unaligned; }).map(function (p) { return p.index + 1; });
    S.check.result = res;
    var hot = res.verdict.flagged.filter(function (f) { return f.kind !== 'new-page'; })[0];
    S.check.page = hot ? hot.page : res.pages.length ? res.pages[0].index : 0;
    renderVerdict();
    updateStatus();
  }

  /**
   * Marks a Dotted line record says were put on a page (by you or the other
   * signers) also count as signing places, as long as each is mark-sized:
   * the record is written by whoever signed, so it cannot excuse a whole paragraph.
   */
  function recordPlaces(rec, pageB, ratio) {
    var out = [];
    DL.recordChain(rec).forEach(function (r) {
      (r.marks || []).forEach(function (m) {
        var b = m.box || [];
        if (m.page - 1 !== pageB || b.length !== 4 || !(b[2] > 0 && b[3] > 0) || b[2] > 260 || b[3] > 90) return;
        out.push({ x: b[0] * ratio, y: b[1] * ratio, w: b[2] * ratio, h: b[3] * ratio, kind: m.kind, fromRecord: true });
      });
    });
    return out;
  }

  function resetCheck() {
    ['a', 'b'].forEach(function (w) { if (S.check[w] && S.check[w].pdf) S.check[w].pdf.destroy(); S.check[w] = null; });
    S.check.result = null;
    S.check.page = 0;
  }

  /** Signed copies made in step 4, offered for checking without hunting for the files. */
  function renderCheckOffers() {
    var box = $('#check-offers'); if (!box) return;
    // Only copies that match the marks as they are now: after a change, step 4 makes them again.
    var made = S.outputsStale ? [] : S.docs.filter(function (d) { return d.status === 'ready' && d.marks.length && S.outputs[d.id] && !S.outputs[d.id].error && S.outputs[d.id].bytes; });
    box.hidden = !made.length;
    box.innerHTML = made.length ? '<p class="h">Or use what you just signed</p>' + made.map(function (d) {
      var out = S.outputs[d.id];
      return '<span class="offer"><b>' + esc(out.name) + '</b><button type="button" class="link" data-check-out="' + d.id + '" data-as="pair">compare with the original</button><button type="button" class="link" data-check-out="' + d.id + '" data-as="sent">use as what you sent</button></span>';
    }).join('') : '';
  }

  async function checkOutput(id, as) {
    var doc = S.docs.filter(function (d) { return d.id === id; })[0], out = S.outputs[id];
    if (!doc || !out || !out.bytes) return;
    if (as === 'pair') {
      resetCheck();
      $('#verdict').innerHTML = '<p class="note">Comparing the two copies page by page&hellip;</p>';
      $('#check-body').innerHTML = '';
      S.check.a = await readSide(doc.name, doc.work || doc.bytes, doc.password);
      S.check.b = await readSide(out.name, out.bytes);
      await runCheck();
    } else {
      if (S.check.b && S.check.b.pdf) S.check.b.pdf.destroy();
      S.check.b = null;
      await setCheckSide('a', out.name, out.bytes);
      toast('Now add the copy that comes back as the second file.');
    }
  }

  function sideSlot(el, side, label, hint) {
    el.classList.toggle('filled', !!side);
    el.innerHTML = side ? '<div class="sheet">' + (side.thumb ? '<img alt="" src="' + side.thumb + '">' : '') + '</div><div><p class="k">' + label + '</p><p class="v">' + esc(side.name) + '</p><p class="f">' + (side.error ? esc(side.error) : plural(side.pages.length, 'page') + ' &middot; ' + DL.humanBytes(side.size) + ' &middot; ' + (TOUCH ? 'tap' : 'click') + ' to change') + '</p></div>'
      : '<svg viewBox="0 0 64 48" width="56" aria-hidden="true"><path d="M10 6h34l12 12v26H10z" fill="none" stroke="var(--stitch)" stroke-width="2.5" stroke-dasharray="4 4"/></svg><div><p class="k">' + label + '</p><p class="v">' + hint + '</p></div>';
  }

  function renderSlots() {
    renderCheckOffers();
    sideSlot($('#slot-a'), S.check.a, 'What you sent or signed', TOUCH ? 'Choose the PDF' : 'Drop the PDF or choose it');
    sideSlot($('#slot-b'), S.check.b, 'What came back', TOUCH ? 'Choose the returned copy' : 'Drop the returned copy or choose it');
    [['a', '#slot-a'], ['b', '#slot-b']].forEach(function (p) {
      var side = S.check[p[0]];
      if (side && side.pdf && !side.thumb) {
        renderPageCanvas({ pdf: side.pdf }, 0, 100 / side.pages[0].W).then(function (c) { side.thumb = c.toDataURL('image/jpeg', 0.8); var sh = $(p[1] + ' .sheet'); if (sh) sh.innerHTML = '<img alt="" src="' + side.thumb + '">'; });
      }
    });
  }

  function checkSummaryText() {
    var r = S.check.result; if (!r) return '';
    var lines = ['Dotted line check, ' + DL.formatDate(new Date(), 'd mmmm yyyy'), 'Sent: ' + S.check.a.name + ' (SHA-256 ' + DL.sha256(S.check.a.bytes) + ')', 'Came back: ' + S.check.b.name + ' (SHA-256 ' + DL.sha256(S.check.b.bytes) + ')', '', r.verdict.headline];
    r.verdict.points.forEach(function (p) { lines.push('- ' + p); });
    lines.push('');
    var flagged = r.verdict.flagged;
    if (flagged.length) {
      lines.push('Changes to look at:');
      flagged.forEach(function (f) {
        if (f.kind === 'text') lines.push('- Page ' + (f.page + 1) + ': ' + (f.change.type === 'changed' ? '"' + f.change.before + '" became "' + f.change.after + '"' : f.change.type === 'added' ? 'added "' + f.change.after + '"' : 'removed "' + f.change.before + '"') + (f.change.lead || f.change.tail ? ' (in "...' + [f.change.lead, f.change.after || f.change.before, f.change.tail].filter(Boolean).join(' ') + '...")' : ''));
        else if (f.kind === 'new-page') lines.push('- Page ' + (f.page + 1) + ' of the copy is not in the original');
        else if (f.kind === 'lost-page') lines.push('- Page ' + (f.page + 1) + ' of the original is not in the copy');
        else if (f.kind === 'missing') lines.push('- Page ' + (f.page + 1) + ': ink from the original is missing (wording changed or covered)');
        else if (f.kind === 'added-ink') lines.push('- Page ' + (f.page + 1) + ': ink added outside the signing places (read it: it may be changed wording)');
        else lines.push('- Page ' + (f.page + 1) + ': something added outside the signing places');
      });
    }
    lines.push('- ' + plural(r.verdict.filled, 'change') + ' inside the signing places (signatures, initials, dates, names).');
    if (r.remade.length) lines.push('- Page' + (r.remade.length > 1 ? 's ' : ' ') + DL.rangeText(r.remade) + ' look re-made rather than signed on top, so only the wording was compared.');
    return lines.join('\n');
  }

  function renderVerdict() {
    var box = $('#verdict'), body = $('#check-body'), r = S.check.result, a = S.check.a, b = S.check.b;
    if (!a || !b || a.error || b.error || !r) {
      box.innerHTML = (a && a.error) || (b && b.error) ? '<div class="verdict-box alert"><div class="rule"></div><div><p class="lvl">Cannot compare</p><p class="h">' + esc((a && a.error) || b.error) + '</p></div></div>' : '';
      body.innerHTML = '';
      return;
    }
    var v = r.verdict, lvl = { ok: 'Matches', look: 'Look closer', alert: 'Changed' }[v.level];
    var points = v.points.slice();
    if (r.record) points.push('It carries a Dotted line signing record: ' + DL.recordChain(r.record).reverse().map(function (x, i) {
      return (i ? 'then ' : '') + 'signed by ' + listNames([x.signer].concat(x.alsoSignedBy || [])) + (x.signedAt ? ' on ' + String(x.signedAt).slice(0, 10) : '');
    }).join(', ') + '. Its marks count as signing places.');
    if (b.meta.signatures.length) points.push('It also carries a certificate-based digital signature' + (b.meta.signatures[0].name ? ' from ' + b.meta.signatures[0].name : '') + '; open it in a PDF reader that checks certificates to confirm it.');
    if (r.scanned.length) {
      var sc = r.scanned[0].scan;
      points.push((b.hasText ? 'Your original is a scan' : 'The copy that came back is a scan') + ', so it was lined up with ' + (b.hasText ? 'the copy' : 'your original') + ' (turned ' + Math.abs(sc.turn) + ' degrees, ' + sc.size + '% of the size) and compared ink for ink. Ink in the signing places counts as filled in.');
    }
    if (r.unaligned.length) points.push('Page' + (r.unaligned.length > 1 ? 's ' : ' ') + DL.rangeText(r.unaligned) + ' could not be lined up with the original, so compare ' + (r.unaligned.length > 1 ? 'them' : 'it') + ' by eye below.');
    if (r.remade.length) points.push('Page' + (r.remade.length > 1 ? 's ' : ' ') + DL.rangeText(r.remade) + ' look re-made rather than signed on top, so only the wording was compared there.');
    if (v.filled) points.push(plural(v.filled, 'change') + (v.filled === 1 ? ' sits' : ' sit') + ' inside the signing places, as expected.');
    box.innerHTML = '<div class="verdict-box ' + v.level + '"><div class="rule"></div><div><p class="lvl">' + lvl + '</p><p class="h">' + esc(v.headline) + '</p><ul>' + points.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul>' +
      '<div class="verdict-actions"><button type="button" class="btn" data-act="copy-check">Copy the summary</button><button type="button" class="btn ghost" data-act="report-check">Download the report (.txt)</button></div></div></div>';
    var rows = v.flagged.map(function (f) {
      if (f.kind === 'text') {
        var c = f.change;
        var core = c.type === 'changed' ? '<del>' + esc(c.before) + '</del> <ins>' + esc(c.after) + '</ins>' : c.type === 'added' ? '<ins>' + esc(c.after) + '</ins>' : '<del>' + esc(c.before) + '</del>';
        var what = '<span class="ctx">' + (c.lead ? '&hellip;' + esc(c.lead) + ' ' : '') + '</span>' + core + '<span class="ctx">' + (c.tail ? ' ' + esc(c.tail) + '&hellip;' : '') + '</span>';
        return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>' + what + '</span><span class="kind">Wording</span></li>';
      }
      if (f.kind === 'new-page') return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>This page of the copy is not in your original</span><span class="kind">Page added</span></li>';
      if (f.kind === 'lost-page') return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>This page of your original is not in the copy</span><span class="kind">Page missing</span></li>';
      if (f.kind === 'missing') return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>Ink from your original is missing here: wording may have been changed or covered</span><span class="kind">Missing</span></li>';
      if (f.kind === 'added-ink') return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>Ink added outside the signing places: read it, it may be changed wording</span><span class="kind">Added</span></li>';
      return '<li><span class="pg">Page ' + (f.page + 1) + '</span><span>Something drawn outside the signing places</span><span class="kind">Added</span></li>';
    }).join('');
    var hot = {};
    v.flagged.forEach(function (f) { hot[f.page] = true; });
    body.innerHTML = '<div class="changes"><h3>' + (v.flagged.length ? 'What changed outside the signing places' : 'Nothing changed outside the signing places') + '</h3>' + (rows ? '<ul class="change-list">' + rows + '</ul>' : '') + '</div>' +
      '<div class="pair-head"><h3>Page ' + (S.check.page + 1) + ' side by side</h3><div class="pager" aria-label="Pages">' + r.pages.map(function (p) {
        return '<button type="button" data-cpage="' + p.index + '" aria-current="' + (p.index === S.check.page) + '" class="' + (hot[p.index] ? 'hot' : '') + '" aria-label="Page ' + (p.index + 1) + (hot[p.index] ? ', changed' : '') + '">' + (p.index + 1) + '</button>';
      }).join('') + '</div></div><div class="pair"><figure><figcaption>What you sent</figcaption><div class="page" data-side="a"><canvas></canvas></div></figure><figure><figcaption>What came back, changes marked</figcaption><div class="page" data-side="b"><canvas></canvas><div class="overlay" style="position:absolute;inset:0"></div></div></figure></div>';
    drawPair();
  }

  async function drawPair() {
    var r = S.check.result, p = r.pages.filter(function (x) { return x.index === S.check.page; })[0];
    if (!p) return;
    var wrap = $('.pair figure'), width = wrap ? wrap.clientWidth : 400, dpr = Math.min(2, window.devicePixelRatio || 1);
    var sides = [['a', S.check.a, p.index], ['b', S.check.b, p.bIndex]];
    for (var k = 0; k < sides.length; k++) {
      var el = $('.page[data-side="' + sides[k][0] + '"]'); if (!el) return;
      var pg = sides[k][1].pages[sides[k][2]];
      el.style.aspectRatio = (pg.W / pg.H).toFixed(5);
      var c = await renderPageCanvas({ pdf: sides[k][1].pdf }, sides[k][2], width * dpr / pg.W);
      var cv = $('canvas', el); cv.width = c.width; cv.height = c.height; cv.getContext('2d').drawImage(c, 0, 0);
    }
    var ov = $('.page[data-side="b"] .overlay'); if (!ov) return;
    var boxes = [], pb = S.check.b.pages[p.bIndex];
    r.verdict.flagged.filter(function (f) { return f.page === p.index && f.kind !== 'new-page' && f.kind !== 'lost-page'; }).forEach(function (f) { boxes.push({ b: f.kind === 'text' ? f.change.box : f.region, cls: 'hl' }); });
    p.regions.forEach(function (rg) { if (DL.inSpots(rg, p.spots)) boxes.push({ b: rg, cls: 'hl fine' }); });
    ov.innerHTML = boxes.map(function (x) {
      var bx = toCopy(p, x.b), pad = 3;
      return '<div class="' + x.cls + '" style="left:' + pct(bx.x - pad, pb.W) + ';top:' + pct(bx.y - pad, pb.H) + ';width:' + pct(bx.w + 2 * pad, pb.W) + ';height:' + pct(bx.h + 2 * pad, pb.H) + '"></div>';
    }).join('');
  }

  /** A box on the original's page, moved onto the copy's page (which may be a turned, resized scan). */
  function toCopy(p, box) {
    if (!p.map) return box;
    var m = p.map, xs = [], ys = [];
    [[box.x, box.y], [box.x + box.w, box.y], [box.x, box.y + box.h], [box.x + box.w, box.y + box.h]].forEach(function (c) {
      var q = DL.mapAtoB(m.t, c[0] * m.sa, c[1] * m.sa);
      xs.push(q[0] / m.sb); ys.push(q[1] / m.sb);
    });
    var x0 = Math.min.apply(null, xs), y0 = Math.min.apply(null, ys);
    return { x: x0, y: y0, w: Math.max.apply(null, xs) - x0, h: Math.max.apply(null, ys) - y0 };
  }

  async function setCheckSide(which, name, bytes) {
    var slot = $(which === 'a' ? '#slot-a' : '#slot-b');
    slot.innerHTML = '<p class="note">Reading ' + esc(name) + '&hellip;</p>';
    $('#verdict').innerHTML = '<p class="note">Comparing the two copies page by page&hellip;</p>';
    $('#check-body').innerHTML = '';
    if (S.check[which] && S.check[which].pdf) S.check[which].pdf.destroy();
    S.check[which] = await readSide(name, bytes);
    S.check.result = null;
    await runCheck();
  }

  // ------------------------------------------------------------------
  // Steps, status and navigation
  // ------------------------------------------------------------------
  function updateStatus() {
    var ready = S.docs.filter(function (d) { return d.status === 'ready'; });
    var pages = ready.reduce(function (n, d) { return n + d.pages.length; }, 0);
    var attention = S.docs.filter(function (d) { return d.status === 'password' || d.status === 'error'; }).length;
    var st = function (k, html, cls) { var el = $('[data-status="' + k + '"]'); el.innerHTML = html; el.className = 's' + (cls ? ' ' + cls : ''); };
    st('docs', S.docs.length ? (attention ? attention + ' to fix, ' + plural(S.docs.length, 'file') : plural(S.docs.length, 'PDF') + ', ' + plural(pages, 'page')) : 'Nothing yet', attention ? 'alert' : '');
    var k = S.kit || {};
    var more = (k.others || []).length;
    st('marks', S.kitIsSample ? 'Sample signer' + (more ? ' + ' + more : '') : k.signature ? (k.name ? esc(k.name) : 'Signature ready') + (more ? ' + ' + more : '') : 'Make your signature', !S.kitIsSample && k.signature ? 'done' : !S.kitIsSample ? 'alert' : '');
    var needed = 0, left = 0;
    ready.forEach(function (d) { var p = DL.progress(d.spots, d.marks, d.role); needed += p.needed; left += p.left; });
    var filledBefore = ready.some(function (d) { return d.spots.some(function (s) { return s.prefilled; }); });
    st('place', needed ? (left ? left + ' of ' + needed + ' places left' : 'All ' + needed + ' places filled') : ready.length ? (filledBefore ? 'Already filled in' : 'Add marks by hand') : '&nbsp;', needed && !left ? 'done' : left ? 'alert' : '');
    var outs = ready.filter(function (d) { return d.marks.length && S.outputs[d.id] && !S.outputs[d.id].error; }).length;
    var toMake = ready.filter(function (d) { return d.marks.length; }).length;
    st('save', kitBlock() ? 'Needs your signature' : outs && !S.outputsStale ? plural(outs, 'copy', 'copies') + ' ready' : toMake ? plural(toMake, 'copy', 'copies') + ' to make' : '&nbsp;', S.lastDone ? 'done' : '');
    var r = S.check.result;
    if (r) {
      var f = r.verdict.flagged.filter(function (x) { return x.kind === 'text'; })[0];
      var g = r.verdict.flagged[0];
      st('check', r.verdict.level === 'alert' ? (f ? 'Changed on page ' + (f.page + 1) : g && g.kind !== 'new-page' && g.kind !== 'lost-page' ? 'Look at page ' + (g.page + 1) : 'Pages changed') : r.verdict.level === 'look' ? 'Look at ' + plural(r.verdict.flagged.length, 'mark') : 'Matches', r.verdict.level === 'alert' ? 'alert' : r.verdict.level === 'ok' ? 'done' : '');
    } else st('check', S.check.a || S.check.b ? 'Add both copies' : 'Compare two PDFs');
    renderNext();
  }

  /** The first screen is one big drop target. It steps aside once you are working on something. */
  function syncOverview() {
    var on = S.view === 'docs' && !S.ownFiles, hero = $('#hero');
    if (!on && hero.contains(document.activeElement)) $('.step[data-view="' + S.view + '"]').focus({ preventScroll: true });
    document.body.classList.toggle('overview', on);
    return on;
  }

  /** One button at the foot of the screen, always naming the next step. */
  function renderNext() {
    var box = $('#next'), go = $('#next-go'), say = '', word = '', to = '', ready = S.docs.filter(function (d) { return d.status === 'ready'; });
    var signed = !!(S.kit && (S.kit.signature || S.kitIsSample)), needed = 0, left = 0;
    ready.forEach(function (d) { var p = DL.progress(d.spots, d.marks, rolesFor(d)); needed += p.needed; left += p.left; });
    syncOverview();
    var block = kitBlock();
    if (S.view === 'docs' && S.ownFiles && ready.length) {
      say = needed ? plural(needed, 'place') + ' found for you' : 'Ready when you are';
      if (signed) { word = 'Check the places'; to = 'place'; } else { word = 'Make your signature'; to = 'marks'; }
    } else if (S.view === 'marks') {
      if (!ready.length) { say = signed ? 'Signature ready' : ''; word = 'Add your PDF'; to = 'docs'; }
      else { say = signed ? (S.kitIsSample ? 'Sample signature' : 'Signature ready') : 'Sign in the box to carry on'; word = 'See it on the page'; to = 'place'; }
    } else if (S.view === 'place' && ready.length) {
      if (block) { say = 'No signature yet'; word = 'Make your signature'; to = 'marks'; }
      else { var here = curDoc(), hereLeft = here ? DL.progress(here.spots, here.marks, rolesFor(here)).left : 0;
        say = here && openQuestion(here) ? 'Which lines are yours?' : here && !here.marks.length && here.spots.some(function (s) { return !s.prefilled; }) ? 'Nothing on this file yet' : left ? plural(left, 'place') + (hereLeft ? ' left to fill' : ' left in another file') : needed ? 'All ' + needed + ' filled' : ''; word = ready.length > 1 ? 'Save them' : 'Save it'; to = 'save'; }
    }
    box.hidden = !word;
    document.body.classList.toggle('has-next', !!word);
    if (!word) return;
    if ($('#next-say').textContent !== say) $('#next-say').textContent = say;
    if (go.textContent !== word) go.textContent = word;
    go.setAttribute('data-goto', to);
    go.disabled = S.view === 'marks' && !signed && ready.length > 0;
  }

  function showView(v, opts) {
    var prev = S.view;
    S.signDate = new Date();   // dates written today, even if the page was opened yesterday
    S.view = v;
    $$('.step').forEach(function (t) { t.setAttribute('aria-selected', String(t.getAttribute('data-view') === v)); t.setAttribute('tabindex', t.getAttribute('data-view') === v ? '0' : '-1'); });
    var tabRow = $('.steps-in'), cur = $('.step[data-view="' + v + '"]');
    if (tabRow.scrollWidth > tabRow.clientWidth + 1) tabRow.scrollTo({ left: Math.max(0, cur.offsetLeft - 16), behavior: REDUCED ? 'auto' : 'smooth' });
    $$('.view').forEach(function (el) { el.hidden = el.id !== 'view-' + v; });
    var overview = syncOverview();
    setAdding(null);
    if (v === 'docs') renderDocs();
    if (v === 'marks') renderKit();
    if (v === 'place') renderPlace();
    if (v === 'save') renderSave();
    if (v === 'check') { renderSlots(); renderVerdict(); }
    var el = $('#view-' + v);
    if (prev !== v && !REDUCED) el.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 220, easing: 'cubic-bezier(0.2,0.7,0.2,1)' });
    if (opts && opts.scroll) {
      var top = overview ? 0 : $('.top').offsetHeight;
      if (window.scrollY > top || opts.scroll === 'force') window.scrollTo({ top: top, behavior: REDUCED ? 'auto' : 'smooth' });
    }
    updateStatus();
  }

  // ------------------------------------------------------------------
  // Wiring
  // ------------------------------------------------------------------
  function dropZone(el, onFiles) {
    el.addEventListener('dragover', function (e) { e.preventDefault(); el.classList.add('over'); });
    el.addEventListener('dragleave', function () { el.classList.remove('over'); });
    el.addEventListener('drop', function (e) { e.preventDefault(); e.stopPropagation(); el.classList.remove('over'); document.body.classList.remove('over'); onFiles(e.dataTransfer.files); });
  }

  function wire() {
    $$('.step').forEach(function (t) {
      t.addEventListener('click', function () { showView(t.getAttribute('data-view'), { scroll: 'force' }); });
      t.addEventListener('keydown', function (e) {
        var tabs = $$('.step'), i = tabs.indexOf(t);
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          var n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
          n.focus(); showView(n.getAttribute('data-view'));
        }
      });
    });
    var tray = $('#drop-docs');
    $('#hero-drop').addEventListener('click', function (e) { if (!e.target.closest('button')) $('#file-docs').click(); });
    $('.brand').addEventListener('click', function (e) { e.preventDefault(); showView('docs', { scroll: 'force' }); });
    tray.addEventListener('click', function () { $('#file-docs').click(); });
    tray.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#file-docs').click(); } });
    dropZone(tray, addFiles);
    dropZone(document.body, function (files) { if (S.view === 'check') return; addFiles(files); });
    $('#file-docs').addEventListener('change', function (e) { addFiles(e.target.files); e.target.value = ''; });
    $('#file-kit').addEventListener('change', async function (e) { var f = e.target.files[0]; if (f) openKitBytes(await readFile(f), f.name); e.target.value = ''; });
    $('#file-photo').addEventListener('change', async function (e) { var f = e.target.files[0]; if (f) loadPhoto(S.photoTarget || 'signature', await readFile(f), f.name); e.target.value = ''; });
    $('#file-check').addEventListener('change', async function (e) { var f = e.target.files[0]; if (f) await setCheckSide(S.checkTarget, f.name, await readFile(f)); e.target.value = ''; });
    ['a', 'b'].forEach(function (w) {
      var slot = $('#slot-' + w);
      var pick = function () { S.checkTarget = w; $('#file-check').click(); };
      slot.addEventListener('click', pick);
      slot.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
      dropZone(slot, async function (files) { if (files[0]) setCheckSide(w, files[0].name, await readFile(files[0])); });
    });

    document.addEventListener('click', function (e) {
      var t = e.target.closest('[data-whose],[data-act],[data-open],[data-remove],[data-goto],[data-dl],[data-goto-doc],[data-tool],[data-page],[data-cpage],[data-ink],[data-mode],[data-fit],[data-forget],[data-person],[data-list-spot],[data-list-mark],[data-step-page],[data-check-out]');
      if (!t) return;
      var act = t.getAttribute('data-act');
      if (act === 'pick-docs') { $('#file-docs').click(); }
      else if (act === 'goto-check') showView('check', { scroll: 'force' });
      else if (act === 'open-kit') $('#file-kit').click();
      else if (act === 'save-kit') saveKit();
      else if (act === 'awkward') loadAwkward();
      else if (act === 'restore-samples') restoreSamples();
      else if (act === 'fill') { var d = curDoc(); if (d) { var before = d.marks.length; changeRole(d, d.role); toast('Filled ' + plural(Math.max(0, d.marks.length - before), 'more place') + '.'); } }
      else if (act === 'initial-all') {
        var doc = curDoc(); if (!doc) return;
        var add = DL.initialsEveryPage(doc.pages, doc.marks, 'bottom-right');
        doc.marks = doc.marks.concat(add); S.outputsStale = true; renderOverlay(doc); renderProgress(doc); updateStatus();
        toast(add.length ? 'Added initials to ' + plural(add.length, 'page') + ' that had none, in the bottom right corner.' : 'Every page already has your initials.');
      } else if (act === 'clear-marks') {
        var dc = curDoc(); if (!dc) return;
        var gone = dc.marks; dc.marks = []; S.outputsStale = true; renderOverlay(dc); renderProgress(dc); updateStatus();
        toast('Removed ' + plural(gone.length, 'mark') + '. Use Fill my places to put them back.');
      } else if (act === 'zip') downloadZip();
      else if (act === 'save-project') saveProject();
      else if (act === 'add-person') {
        S.kit.others = S.kit.others || [];
        var id = 'p' + Date.now().toString(36);
        S.kit.others.push({ id: id, name: 'Someone else', initials: 'SE', position: '', signature: null, initialsMark: null });
        S.editing = id; S.padMode = { signature: 'draw', initials: 'draw' };
        kitChanged();
        $('#k-name').focus(); $('#k-name').select();
      } else if (act === 'remove-person') {
        var gone = curPerson();
        S.kit.others = S.kit.others.filter(function (o) { return o !== gone; });
        S.docs.forEach(function (d) { d.marks.forEach(function (m) { if (m.who === gone.id) delete m.who; }); Object.keys(d.assign || {}).forEach(function (r) { if (d.assign[r] === gone.id) delete d.assign[r]; }); });
        S.editing = null; kitChanged();
        toast(gone.name + ' was removed. Any marks that were theirs are yours again.');
      }
      else if (act === 'remember') openRemember(t);
      else if (act === 'copy-check') copyText(checkSummaryText()).then(function () { toast('Copied the summary, ready to paste into an email.'); }, function () { toast('Copying was blocked here; use Download the report instead.'); });
      else if (act === 'scan-pair') loadCheckPair('kit-loan-form-scan.pdf', 'returned-kit-loan-form-scan.pdf');
      else if (act === 'typed-pair') loadCheckPair('tenancy-agreement.pdf', 'returned-tenancy-agreement.pdf');
      else if (act === 'report-check') { download(DL.utf8Bytes(checkSummaryText() + '\n'), 'check-' + S.check.b.name.replace(/\.pdf$/i, '') + '.txt', 'text/plain'); toast('Saved the report.'); }
      if (t.hasAttribute('data-whose')) { var dw = curDoc(); if (dw) chooseLines(dw, +t.getAttribute('data-whose-page'), t.getAttribute('data-whose')); }
      if (t.hasAttribute('data-open')) { S.cur.doc = t.getAttribute('data-open'); S.cur.page = null; showView('place', { scroll: true }); }
      if (t.hasAttribute('data-remove')) { var id = t.getAttribute('data-remove'); S.docs.forEach(function (x) { if (x.id === id && x.pdf) x.pdf.destroy(); }); S.docs = S.docs.filter(function (x) { return x.id !== id; }); delete S.outputs[id]; if (S.cur.doc === id) S.cur.doc = null; renderDocs(); updateStatus(); }
      if (t.hasAttribute('data-goto')) showView(t.getAttribute('data-goto'), { scroll: true });
      if (t.hasAttribute('data-dl')) downloadOne(t.getAttribute('data-dl'));
      if (t.hasAttribute('data-goto-doc')) { S.cur.doc = t.getAttribute('data-goto-doc'); S.cur.page = null; showView('place', { scroll: true }); }
      if (t.hasAttribute('data-person')) {
        S.editing = t.getAttribute('data-person') || null;
        var cp = curPerson();
        S.padMode = { signature: cp.signature ? modeOf(cp.signature) : 'draw', initials: cp.initialsMark ? modeOf(cp.initialsMark) : 'draw' };
        S.photo = {};
        renderKit();
      }
      if (t.hasAttribute('data-forget')) { var fid = t.getAttribute('data-forget'); S.kit.templates = (S.kit.templates || []).filter(function (x) { return x.id !== fid; }); kitChanged(); toast('Forgotten. Marks will no longer be placed from that form automatically.'); }
      if (t.hasAttribute('data-list-spot') || t.hasAttribute('data-list-mark')) {
        var ld = curDoc(), mid = t.getAttribute('data-list-mark');
        if (mid) { S.selected = mid; renderOverlay(ld); var me = $('[data-mark="' + mid + '"]'); if (me) me.focus({ preventScroll: false }); }
        else {
          var ls = ld.spots.filter(function (x) { return x.id === t.getAttribute('data-list-spot'); })[0];
          if (ls) fillSpot(ld, ls, $('[data-spot="' + ls.id + '"]'));
        }
      }
      if (t.hasAttribute('data-step-page')) { var pd2 = curDoc(); S.cur.page = DL.clamp(S.cur.page + (+t.getAttribute('data-step-page')), 0, pd2.pages.length - 1); S.selected = null; renderStage(); renderPageList(pd2); var turn = $('[data-step-page="' + t.getAttribute('data-step-page') + '"]'); if (turn && !turn.disabled) turn.focus({ preventScroll: true }); }
      if (t.hasAttribute('data-fit')) { S.fit = t.getAttribute('data-fit'); S.relayout = true; var fit = S.fit; $$('[data-fit]').forEach(function (b) { b.setAttribute('aria-checked', String(b === t)); }); renderStage(); var fb = $('[data-fit="' + fit + '"]'); if (fb) fb.focus({ preventScroll: true }); }
      if (t.hasAttribute('data-tool')) setAdding(S.adding === t.getAttribute('data-tool') ? null : t.getAttribute('data-tool'));
      if (t.hasAttribute('data-page') && t.closest('#thumbs')) { S.cur.page = +t.getAttribute('data-page'); S.selected = null; renderStage(); }
      if (t.hasAttribute('data-check-out')) checkOutput(t.getAttribute('data-check-out'), t.getAttribute('data-as'));
      if (t.hasAttribute('data-cpage')) { S.check.page = +t.getAttribute('data-cpage'); renderVerdict(); }
      if (t.hasAttribute('data-ink')) { S.kit.ink = t.getAttribute('data-ink'); kitChanged(); }
      if (t.hasAttribute('data-mode')) { var blk = t.closest('.pad-block'); var which = blk.getAttribute('data-art'); S.padMode[which] = t.getAttribute('data-mode'); renderPad(which); }
    });
    document.addEventListener('submit', function (e) {
      var f = e.target.closest('[data-pw]'); if (!f) return;
      e.preventDefault();
      var doc = S.docs.filter(function (d) { return d.id === f.getAttribute('data-pw'); })[0];
      doc.password = $('input', f).value;
      doc.issues = [];
      openDoc(doc).then(function () {
        // Straight back to typing after a wrong password; on to the opened document after the right one.
        var row = $('[data-doc="' + doc.id + '"]'), to = row && (doc.status === 'password' ? $('.pw input', row) : $('[data-open]', row));
        if (to) to.focus({ preventScroll: doc.status !== 'password' });
      });
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && S.adding) setAdding(null); });
    $('#k-name').addEventListener('input', function (e) {
      var person = curPerson(), oldInit = DL.initialsOf(person.name);
      person.name = e.target.value;
      if (!person.initials || person.initials === oldInit) { person.initials = DL.initialsOf(person.name); $('#k-initials').value = person.initials; }
      var chip = $('[data-person="' + (S.editing || '') + '"]');
      if (chip) chip.textContent = S.editing ? person.name || 'Someone' : person.name ? person.name + ' (you)' : 'You';
      kitChanged({ quiet: true });
    });
    $('#k-initials').addEventListener('input', function (e) { curPerson().initials = e.target.value; kitChanged({ quiet: true }); });
    $('#k-position').addEventListener('input', function (e) { curPerson().position = e.target.value; kitChanged({ quiet: true }); });
    $('#k-date').addEventListener('change', function (e) { S.kit.dateFormat = e.target.value; kitChanged({ quiet: true }); });
    $('#k-remember').addEventListener('change', function (e) {
      var ok = store('dotted-line-remember', e.target.checked ? 'yes' : null) && store('dotted-line-kit', e.target.checked ? JSON.stringify(S.kit) : null);
      toast(ok ? (e.target.checked ? 'Your kit will be remembered in this browser only.' : 'Forgotten: your kit is no longer kept in this browser.') : 'This browser is not letting the page store anything here; save the kit as a file instead.');
      if (!ok) e.target.checked = false;
    });
    $('#settings').addEventListener('change', function (e) {
      var t = e.target;
      if (t.name === 'mode') S.settings.saveMode = t.value;
      var k = t.getAttribute('data-set');
      if (k) S.settings[k] = t.type === 'checkbox' ? t.checked : k === 'dpi' ? +t.value : t.value;
      S.outputsStale = true;
      renderSave();
    });
    // Signed but not downloaded: the browser asks before the tab closes, because nothing is kept.
    window.addEventListener('beforeunload', function (e) {
      if (S.ownFiles && !S.lastDone && S.kit && S.kit.signature && S.docs.some(function (d) { return d.marks.length; })) e.preventDefault();
    });
    window.addEventListener('resize', debounce(function () { if (S.view === 'place') { S.relayout = true; renderStage(); } if (S.view === 'check' && S.check.result) drawPair(); }, 250));
  }

  function debounce(fn, ms) { var t; return function () { clearTimeout(t); t = setTimeout(fn, ms); }; }

  async function loadCheckPair(a, b) {
    $('#verdict').innerHTML = '<p class="note">Comparing the two copies page by page&hellip;</p>';
    $('#check-body').innerHTML = '';
    S.check.a = await readSide(a, sampleBytes(a));
    S.check.b = await readSide(b, sampleBytes(b));
    S.check.result = null;
    await runCheck();
  }

  async function loadAwkward() {
    showView('docs');
    for (var i = 0, names = ['offer-acceptance.pdf', 'membership-form.pdf', 'damaged-letter.pdf', 'locked-agreement.pdf']; i < names.length; i++) {
      if (S.docs.some(function (d) { return d.name === names[i]; })) continue;
      await addDoc(names[i], sampleBytes(names[i]), { sample: true });
    }
    S.docs.forEach(function (d) { if (d.name === 'locked-agreement.pdf' && d.status === 'password') d.hint = true; });
    toast('Added four awkward samples. The locked one’s password is "sample".', 5200);
  }

  async function restoreSamples() {
    S.ownFiles = false;
    $('#top-note').textContent = 'Works offline. Nothing is uploaded.';
    for (var i = 0, names = SAMPLE_DOCS; i < names.length; i++) {
      if (S.docs.some(function (d) { return d.name === names[i]; })) continue;
      await addDoc(names[i], sampleBytes(names[i]), { sample: true });
    }
    syncOverview(); renderDocs(); updateStatus();
  }

  // ------------------------------------------------------------------
  // Motion: the figure's callout lines draw in once (in CSS); sections
  // below the first screen ease in as they are reached
  // ------------------------------------------------------------------
  function motion() {
    if (REDUCED) return;
    document.documentElement.classList.add('js-motion');
    var ticking = false, pending = [];
    // The desk under the first screen: paper, sheets and pen drift apart a little as you scroll.
    var drop = $('#hero-drop'), hero = $('#hero');
    function apply() {
      ticking = false;
      if (document.body.classList.contains('overview')) hero.style.setProperty('--p', Math.min(1, window.scrollY / Math.max(1, drop.offsetHeight)).toFixed(3));
      // Anything scrolled past without being seen (a jump to the bottom) shows at once.
      pending = pending.filter(function (el) {
        if (el.getBoundingClientRect().top < window.innerHeight) { el.classList.add('in'); return false; }
        return true;
      });
    }
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(apply); } }, { passive: true });
    if (window.IntersectionObserver) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } });
      }, { rootMargin: '0px 0px -8% 0px' });
      // Only things below the first screen wait to ease in; nothing above it is hidden.
      $$('.view-head, .doc-list, .foot-in').forEach(function (el, i) {
        if (el.getBoundingClientRect().top > window.innerHeight) { el.classList.add('enter'); el.style.setProperty('--d', (i % 3) * 40 + 'ms'); io.observe(el); pending.push(el); }
      });
    }
  }

  // ------------------------------------------------------------------
  // Start: load the samples and work them through
  // ------------------------------------------------------------------
  async function boot() {
    if (TOUCH) { $('#hero-verb').textContent = 'Add your PDF.'; $('#drop-or').textContent = 'from your phone or tablet'; }
    wire();
    motion();
    var remembered = recall('dotted-line-remember') === 'yes' ? recall('dotted-line-kit') : null;
    var sampleKit = DL.validateKit(JSON.parse(new TextDecoder().decode(sampleBytes('sample-kit.json')))).kit;
    S.kit = sampleKit;
    S.kitIsSample = true;
    S.signDate = new Date();
    showView('docs');
    if (remembered) {
      try { var rk = DL.validateKit(JSON.parse(remembered)); if (rk.kit && rk.kit.signature) { S.rememberedKit = rk.kit; } } catch (e) { /* ignore a bad stored kit */ }
    }
    await restoreSamples();
    renderDocs();
    S.check.a = await readSide('tenancy-agreement.pdf', sampleBytes('tenancy-agreement.pdf'));
    S.check.b = await readSide('returned-tenancy-agreement.pdf', sampleBytes('returned-tenancy-agreement.pdf'));
    await runCheck();
    heroFacts();
    if (S.rememberedKit) {
      S.kit = S.rememberedKit; S.kitIsSample = false;
      S.padMode.signature = modeOf(S.kit.signature);
      if (S.kit.initialsMark) S.padMode.initials = modeOf(S.kit.initialsMark);
      toast('Welcome back: your remembered kit is loaded.');
    }
    updateStatus();
    document.documentElement.setAttribute('data-ready', 'yes');
  }

  function heroFacts() {
    var t = S.docs.filter(function (d) { return d.name === 'tenancy-agreement.pdf' && d.status === 'ready'; })[0];
    var r = S.check.result;
    if (!t || !r) return;
    var p = DL.progress(t.spots, t.marks, t.role);
    var f = r.verdict.flagged.filter(function (x) { return x.kind === 'text' && x.change.type === 'changed'; })[0];
    var html = 'In the sample tenancy agreement it found all <b>' + p.needed + '</b> places the ' + esc((t.role || 'signer').toLowerCase()) + ' signs, initials and dates across ' + t.pages.length + ' pages';
    html += f ? ', then caught the ' + (/£/.test(f.change.after) ? 'rent' : 'wording') + ' changed from <b class="flag-text">' + esc(f.change.before) + '</b> to <b class="flag-text">' + esc(f.change.after) + '</b> in the copy that came back.' : '.';
    $('#hero-detail').innerHTML = html;
    // The figure's key and drawing quote the same worked example.
    var facts = { pages: String(t.pages.length), before: f && f.change.before, after: f && f.change.after };
    $$('[data-fact]').forEach(function (el) { var v = facts[el.getAttribute('data-fact')]; if (v) el.textContent = v; });
    if (f) $$('#fig-after-1, #fig-after-2').forEach(function (el) { el.textContent = f.change.after; });
    S.heroFacts = { places: p.needed, pages: t.pages.length, before: f && f.change.before, after: f && f.change.after };
  }

  window.DottedLine = { state: S, showView: showView, addFiles: addFiles, buildOutputs: buildOutputs };
  boot().catch(function (e) {
    document.documentElement.setAttribute('data-ready', 'error');
    toast('Something went wrong while starting: ' + (e && e.message || e), 8000);
    if (window.console) console.error(e);
  });
})();
