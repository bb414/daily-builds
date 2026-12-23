// ---------------------------------------------------------------------------
// Files in, pictures out.
// ---------------------------------------------------------------------------

function makeItem(name, bytes, lastModified, path) {
  const it = {
    id: S.nextId++, name, path: path || name, size: bytes ? bytes.length : 0, bytes,
    blob: null, url: null, rec: null, facts: null, thumbUrl: null, decodeOk: null, decodeError: '',
    out: null, status: 'reading', exclude: false, override: { quality: null, rotate: 0 },
    modified: lastModified || 0, date: '', order: S.added++, fresh: true, cannot: ''
  };
  return it;
}

// Originals are kept as the browser's own File objects (read from disk when needed), not
// in memory, so a folder of hundreds of photos does not fill the browser's memory.
function analyseItem(it) {
  it.size = it.bytes.length;
  it.rec = TL.analyseFile(it.bytes, it.name);
  if (!it.source) it.source = new Blob([it.bytes], { type: it.rec.mime });
  const pv = it.rec.preview;
  // A RAW file is drawn from the JPEG preview inside it.
  it.blob = pv ? it.source.slice(pv.offset, pv.offset + pv.length, 'image/jpeg') : it.source;
  const ex = it.rec.exif;
  it.date = (ex && (ex.dateTaken || ex.dateTime)) || '';
  if (!it.date && it.modified) {
    const d = new Date(it.modified);
    const p = n => String(n).padStart(2, '0');
    it.date = d.getFullYear() + ':' + p(d.getMonth() + 1) + ':' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }
}

// Where to frame a shaped copy: the person's choice, or the part with the most detail.
function focusFor(it, p) {
  if (it.focus) return it.focus;
  if (!p.aspect || !it.gray || it.override.rotate) return undefined;
  const key = p.aspect.join(':');
  it.autoFocus = it.autoFocus || {};
  if (!it.autoFocus[key]) it.autoFocus[key] = TL.bestCropFocus(it.gray.data, it.gray.w, it.gray.h, p.aspect);
  return it.autoFocus[key];
}

function orientedSize(it) {
  let w = it.rec.width, h = it.rec.height;
  if (it.override.rotate % 180) { const t = w; w = h; h = t; }
  return { w, h };
}

async function decodeBitmap(it, w, h) {
  const opts = { imageOrientation: 'from-image' };
  if (w && h) { opts.resizeWidth = Math.max(1, Math.round(w)); opts.resizeHeight = Math.max(1, Math.round(h)); opts.resizeQuality = 'high'; }
  try {
    return await createImageBitmap(it.blob, opts);
  } catch (e) {
    // Older engines reject the resize options; decode at full size instead.
    if (w && h) return await createImageBitmap(it.blob, { imageOrientation: 'from-image' });
    throw e;
  }
}

async function prepareItem(it) {
  analyseItem(it);
  const stop = stopProblem(it);
  if (stop) { it.decodeOk = false; it.status = 'skip'; return; }
  if (it.rec.decode === 'no') { it.decodeOk = false; it.status = 'cannot'; return; }
  try {
    if (!it.rec.width) {
      // The header did not say how big the picture is; ask the decoder.
      const f0 = await decodeBitmap(it, 0, 0);
      it.rec.width = it.rec.storedWidth = f0.width;
      it.rec.height = it.rec.storedHeight = f0.height;
      f0.close && f0.close();
    }
    const w = it.rec.width, h = it.rec.height;
    const s = Math.min(1, 320 / Math.max(w, h));
    let bmp;
    try {
      // A RAW preview is stored as the sensor saw it, so it is drawn turned.
      bmp = it.rec.previewTurn ? await renderAt(it, { width: w, height: h, crop: null }, s) : await decodeBitmap(it, Math.max(1, w * s), Math.max(1, h * s));
    } catch (e) {
      // Browsers refuse a JPEG that stops part way; given a proper ending they show
      // what is there, with the missing part grey.
      if (it.rec.kind !== 'jpeg' || !it.rec.problems.some(p => p.code === 'truncated')) throw e;
      const fixed = TL.stripBytes(it.bytes, it.rec, S.policy);
      it.blob = new Blob([fixed.bytes], { type: 'image/jpeg' });
      it.repaired = true;
      bmp = await decodeBitmap(it, Math.max(1, w * s), Math.max(1, h * s));
      it.rec.notes.push('Repaired so it opens: given a proper ending, the part that arrived is kept and the rest shows grey. If you still have the original, copy it again.');
    }
    if (it.turn) await it.turn();
    const c = makeCanvas(bmp.width, bmp.height);
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(bmp, 0, 0);
    const sw = Math.min(bmp.width, 96), sh = Math.min(bmp.height, 96);
    const small = makeCanvas(sw, sh);
    const sc = small.getContext('2d', { willReadFrequently: true });
    sc.drawImage(bmp, 0, 0, sw, sh);
    // Flatness is judged at the picture's own pixels, from a strip in the middle.
    const strip = Math.min(bmp.width, 256);
    const mid = makeCanvas(strip, 64);
    const mc = mid.getContext('2d', { willReadFrequently: true });
    // A JPEG's own compression noise means it never reads as flat, so the costly
    // full-size decode is only spent on lossless sources.
    const full = ['jpeg', 'heic', 'avif', 'raw'].indexOf(it.rec.kind) >= 0 ? null : await decodeBitmap(it, 0, 0).catch(() => null);
    if (full) {
      mc.drawImage(full, Math.max(0, full.width / 2 - strip / 2), Math.max(0, full.height / 2 - 32), strip, 64, 0, 0, strip, 64);
      full.close && full.close();
    }
    const alpha = TL.classifyPixels(sc.getImageData(0, 0, sw, sh).data, sw, sh);
    // A small grey copy, used to frame shaped copies on the detail.
    const gs = Math.min(1, 64 / Math.max(c.width, c.height));
    const gw = Math.max(1, Math.round(c.width * gs)), gh = Math.max(1, Math.round(c.height * gs));
    const gcan = makeCanvas(gw, gh);
    const gctx = gcan.getContext('2d', { willReadFrequently: true });
    gctx.drawImage(c, 0, 0, gw, gh);
    const px = gctx.getImageData(0, 0, gw, gh).data;
    const gray = new Uint8Array(gw * gh);
    for (let i = 0; i < gray.length; i++) gray[i] = Math.round(0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2]);
    it.gray = { data: gray, w: gw, h: gh };
    freeCanvas(gcan);
    // The 9 x 8 copy behind the look-alike check.
    it.hash = TL.dhash(grayOf(c, 9, 8));
    it.sharp = null;
    const flat = TL.classifyPixels(mc.getImageData(0, 0, strip, 64).data, strip, 64);
    // A JPEG stays a JPEG: its own compression noise hides flatness, and the squashed
    // preview would make anything look flat.
    const graphic = ['jpeg', 'heic', 'avif', 'raw'].indexOf(it.rec.kind) < 0 && flat.isGraphic;
    it.facts = { hasAlpha: alpha.hasAlpha, alphaShare: alpha.alphaShare, flatShare: flat.flatShare, distinct: flat.distinct, isGraphic: graphic };
    const tb = await canvasToBlob(c, 'image/png');
    if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
    it.thumbUrl = URL.createObjectURL(tb);
    it.url = URL.createObjectURL(it.blob);
    it.decodeOk = true;
    bmp.close && bmp.close();
    freeCanvas(c); freeCanvas(small); freeCanvas(mid);
    it.status = 'waiting';
  } catch (e) {
    it.decodeOk = false;
    it.decodeError = e && e.message ? e.message : 'unknown';
    it.status = 'cannot';
  }
}

async function bytesOf(it) {
  return it.bytes || new Uint8Array(await it.source.arrayBuffer());
}

function grayOf(source, w, h) {
  const g = makeCanvas(w, h);
  const ctx = g.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source, 0, 0, w, h);
  const px = ctx.getImageData(0, 0, w, h).data;
  const out = new Uint8Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = Math.round(0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2]);
  freeCanvas(g);
  return out;
}

// Finds near-identical shots and, only for those, measures how sharp each is (at 1024
// pixels across, where a shaky shot shows), so the sharpest can be kept.
async function findLookAlikes() {
  const pool = S.files.filter(f => f.hash && f.decodeOk);
  const groups = TL.lookAlikeGroups(pool.map(f => ({ hash: f.hash })));
  for (const g of groups) {
    for (const i of g) {
      const it = pool[i];
      if (it.turn) await it.turn();
      if (it.sharp !== null && it.sharp !== undefined) continue;
      try {
        const os = orientedSize(it);
        const s = Math.min(1, 1024 / Math.max(os.w, os.h));
        const c = await renderAt(it, { width: os.w, height: os.h, crop: null }, s);
        it.sharp = TL.sharpness(grayOf(c, c.width, c.height), c.width, c.height);
        freeCanvas(c);
      } catch (e) { it.sharp = 0; }
    }
  }
  // Photos cleared from the table meanwhile no longer count.
  if (pool.some(f => S.files.indexOf(f) < 0)) return;
  S.alike = groups.map(g => {
    const items = g.map(i => pool[i]);
    const best = TL.sharpestOf(items.map((x, k) => k), items.map(x => ({ sharpness: x.sharp, size: x.size })));
    return { ids: items.map(x => x.id), best: items[best].id };
  });
}

function cannotReason(it, short) {
  const p = it.rec && it.rec.problems.find(x => x.level === 'stop' || x.level === 'decode');
  if (p) return short && p.short ? p.short : p.text;
  if (it.decodeOk === false) return 'This browser could not open the picture (' + (it.rec ? it.rec.label : 'file') + '). The file may be damaged, or saved in a format this browser lacks.';
  return '';
}

async function encodeCanvas(canvas, format, quality, background) {
  let c = canvas;
  if (format === 'jpeg' && background) {
    c = makeCanvas(canvas.width, canvas.height);
    const x = c.getContext('2d');
    x.fillStyle = background; x.fillRect(0, 0, c.width, c.height);
    x.drawImage(canvas, 0, 0);
  }
  const blob = await canvasToBlob(c, 'image/' + format, format === 'png' ? undefined : quality);
  if (c !== canvas) freeCanvas(c);
  if (blob.type !== 'image/' + format) throw new Error('This browser cannot save ' + format.toUpperCase() + '.');
  return blob;
}

// Draws the picture at a given size, with any crop and extra turn applied.
async function renderAt(it, plan, scale) {
  const ow = Math.max(1, Math.round(plan.width * scale)), oh = Math.max(1, Math.round(plan.height * scale));
  const rot = (((it.override.rotate + (it.rec.previewTurn || 0)) % 360) + 360) % 360;
  const c = makeCanvas(ow, oh);
  const ctx = c.getContext('2d');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  if (!plan.crop && !rot) {
    const bmp = await decodeBitmap(it, ow, oh);
    ctx.drawImage(bmp, 0, 0, ow, oh);
    bmp.close && bmp.close();
    return c;
  }
  const bmp = await decodeBitmap(it, 0, 0);
  ctx.save();
  if (rot) {
    ctx.translate(ow / 2, oh / 2);
    ctx.rotate(rot * Math.PI / 180);
    const swap = rot % 180 !== 0;
    const dw = swap ? oh : ow, dh = swap ? ow : oh;
    if (plan.crop) {
      // Crop is planned in the turned frame; map it back to the source.
      const cr = plan.crop;
      const sw = bmp.width, sh = bmp.height;
      let sx = cr.x, sy = cr.y, w = cr.width, h = cr.height;
      if (rot === 90) { sx = cr.y; sy = sh - cr.x - cr.width; w = cr.height; h = cr.width; }
      else if (rot === 270) { sx = sw - cr.y - cr.height; sy = cr.x; w = cr.height; h = cr.width; }
      else if (rot === 180) { sx = sw - cr.x - cr.width; sy = sh - cr.y - cr.height; }
      ctx.drawImage(bmp, sx, sy, w, h, -dw / 2, -dh / 2, dw, dh);
    } else {
      ctx.drawImage(bmp, -dw / 2, -dh / 2, dw, dh);
    }
  } else {
    const cr = plan.crop;
    ctx.drawImage(bmp, cr.x, cr.y, cr.width, cr.height, 0, 0, ow, oh);
  }
  ctx.restore();
  bmp.close && bmp.close();
  return c;
}

function withKeptDetails(bytes, src, it, format) {
  const spec = TL.keptExifSpec(src, it.rec, S.policy, false);
  if (!spec) return bytes;
  if (format === 'jpeg') return TL.assembleJpeg(bytes, { exif: spec });
  if (format === 'png') return TL.assemblePng(bytes, { exif: spec });
  if (format === 'webp') return TL.assembleWebp(bytes, { exif: spec, alpha: it.facts && it.facts.hasAlpha });
  return bytes;
}

function setOut(it, bytes, info) {
  if (it.out && it.out.url) URL.revokeObjectURL(it.out.url);
  const mime = { jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', gif: 'image/gif' }[info.format] || it.rec.mime;
  const blob = new Blob([bytes], { type: mime });
  // Read back before it is kept: nothing the person chose to remove may be left.
  const verify = TL.verifyOutput(bytes, it.name, S.policy);
  it.out = Object.assign({ blob, url: URL.createObjectURL(blob), size: bytes.length, verify }, info);
  it.status = 'done';
}

async function processItem(it, gen) {
  const p = preset();
  // Fitting the whole pack in one email can ask a photo to be smaller than its preset.
  if (it.budgetMax) p.maxBytes = p.maxBytes ? Math.min(p.maxBytes, it.budgetMax) : it.budgetMax;
  if (!it.rec) return;
  if (stopProblem(it)) { it.status = 'skip'; it.out = null; return; }
  const choice = TL.chooseFormat(it.rec, p, it.facts || {}, S.support);
  const src = await bytesOf(it);
  if (choice.formats[0] === 'keep') {
    const res = TL.stripBytes(src, it.rec, S.policy);
    if (gen !== S.gen) return;
    if (!res.bytes) { it.status = 'cannot'; it.cannot = res.notes[0] || cannotReason(it); it.out = null; return; }
    setOut(it, res.bytes, {
      format: it.rec.kind === 'jpeg' ? 'jpeg' : it.rec.kind, width: it.rec.width, height: it.rec.height,
      quality: null, lossless: true, reason: choice.reason, notes: res.notes,
      fits: !p.maxBytes || res.bytes.length <= p.maxBytes, scale: 1
    });
    return;
  }
  if (!it.decodeOk) { it.status = 'cannot'; it.cannot = cannotReason(it); it.out = null; return; }
  const os = orientedSize(it);
  const plan = TL.planSize(os.w, os.h, p, focusFor(it, p));
  const q = it.override.quality || p.quality || 0.85;
  // Anything see-through becomes white in a JPEG (canvases would make it black).
  const bg = it.rec.hasAlpha || (it.facts && it.facts.hasAlpha) ? '#ffffff' : null;
  const cache = {};
  const encode = format => async (quality, scale) => {
    const key = scale.toFixed(4);
    if (!cache[key]) cache[key] = await renderAt(it, plan, scale);
    const blob = await encodeCanvas(cache[key], format, quality, bg);
    return { size: blob.size, blob, width: cache[key].width, height: cache[key].height };
  };
  let best = null, reason = choice.reason;
  try {
    for (const f of choice.formats) {
      const r = await TL.fitToBytes(encode(f), { quality: q, maxBytes: p.maxBytes, lossless: f === 'png', minQuality: Math.min(q, 0.55) });
      if (gen !== S.gen) { Object.values(cache).forEach(freeCanvas); return; }
      const cand = { format: f, fit: r };
      if (!best) best = cand;
      else if (choice.formats[0] === 'png' && best.format === 'png' && f === 'jpeg') {
        // Keep PNG for screenshots unless it is more than twice the size, or misses the limit.
        if (!best.fit.fits || best.fit.result.size > cand.fit.result.size * 2.2) {
          best = cand;
          reason ='Looks like a screenshot or artwork, but as PNG it would be much bigger, so it is saved as a high-quality JPEG.';
        }
      } else if (choice.formats[0] === 'webp' && best.format === 'webp' && !best.fit.fits && cand.fit.fits) {
        best = cand;
      }
      if (best.fit.fits && choice.formats[0] !== 'png') break;
    }
  } catch (e) {
    Object.values(cache).forEach(freeCanvas);
    it.status = 'cannot'; it.cannot = 'The browser could not save this picture: ' + e.message; it.out = null;
    return;
  }
  Object.values(cache).forEach(freeCanvas);
  if (gen !== S.gen) return;
  const r = best.fit.result;
  let bytes = await blobToBytes(r.blob);
  bytes = withKeptDetails(bytes, src, it, best.format);
  // Never hand back a heavier copy: if re-saving did not make it clearly smaller, keep
  // the original pixels and just remove the hidden details.
  if (it.rec.canStrip && TL.formatFits(it.rec.kind, p) && !plan.crop && !it.override.rotate && bytes.length >= it.size * 0.95) {
    const res = TL.stripBytes(src, it.rec, S.policy);
    if (res.bytes && (!p.maxBytes || res.bytes.length <= p.maxBytes)) {
      setOut(it, res.bytes, {
        format: it.rec.kind, width: it.rec.width, height: it.rec.height, quality: null, lossless: true,
        reason: 'Already compact: re-saving made it ' + (bytes.length > it.size ? 'bigger' : 'barely smaller') + ', so the original pixels are kept and only the hidden details are removed.',
        notes: res.notes, fits: true, scale: 1
      });
      return;
    }
  }
  const notes = [];
  if (!best.fit.fits) notes.push('Even at the lowest sensible quality this photo is over the limit, so it was also made smaller.');
  if (it.budgetMax) notes.push('Squeezed a little more so the whole pack fits in ' + S.whole.mb + ' MB.');
  if (best.fit.scale < 1) notes.push('Made smaller than the preset (' + r.width + ' × ' + r.height + ') to fit under ' + fmt(p.maxBytes) + '.');
  setOut(it, bytes, {
    format: best.format, width: r.width, height: r.height, quality: best.format === 'png' ? null : best.fit.quality,
    lossless: false, reason, notes, fits: best.fit.fits, scale: best.fit.scale, tries: best.fit.tries, crop: plan.crop
  });
}

let runTimer = 0;
function scheduleRun(delay) {
  clearTimeout(runTimer);
  S.gen++;
  S.running = false;
  runTimer = setTimeout(runQueue, delay === undefined ? 120 : delay);
}

// Re-packs one photo after a change to just that photo, without redoing the batch.
async function runOne(it) {
  if (S.running) { scheduleRun(0); return; }
  const gen = S.gen;
  it.status = 'working';
  updateFrame(it);
  try { await processItem(it, gen); } catch (e) { it.status = 'cannot'; it.cannot = e.message; }
  if (gen !== S.gen) return;
  updateFrame(it);
  if (it === selectedItem()) renderCompare();
  renderBar();
  renderTabs();
  if (S.view === 'tray') renderTray();
}

async function runQueue() {
  const gen = S.gen;
  S.running = true;
  const sel = selectedItem();
  const order = S.files.slice().sort((a, b) => (a === sel ? -1 : b === sel ? 1 : a.order - b.order));
  const todo = order.filter(it => it.rec && !stopProblem(it));
  todo.forEach(it => { it.budgetMax = null; if (it.status !== 'cannot' || it.decodeOk) it.status = 'waiting'; });
  renderStrip();
  let n = 0;
  for (const it of todo) {
    if (it.turn) try { await it.turn(); } catch (e) { return; }
    if (gen !== S.gen) return;
    it.status = 'working';
    updateFrame(it);
    updateProgress(n, todo.length);
    await nextFrame();
    try { await processItem(it, gen); } catch (e) { it.status = 'cannot'; it.cannot = e.message; }
    if (gen !== S.gen) return;
    n++;
    updateFrame(it);
    if (it === selectedItem()) renderCompare();
    renderBar();
  }
  if (gen !== S.gen) return;
  if (S.whole.mode === 'shrink') await fitWhole(gen);
  if (gen !== S.gen) return;
  S.running = false;
  updateProgress(todo.length, todo.length);
  renderAll();
}

// Shares the total among the photos that can still shrink and packs those again, a
// few rounds at most, until the whole pack fits.
async function fitWhole(gen) {
  const total = S.whole.mb * 1e6;
  S.wholeFit = null;
  for (let round = 0; round < 3; round++) {
    const items = S.files.filter(packable);
    const share = TL.shareBudget(items.map(it => ({ size: it.out.size, fixed: !!it.out.lossless })), total);
    if (share.fits) { S.wholeFit = { fits: true }; return; }
    if (!share.factor) { S.wholeFit = { fits: false, reason: 'The photos that cannot shrink (animations and same-pixel copies) already take more than ' + S.whole.mb + ' MB.' }; return; }
    let n = 0;
    const todo = items.filter((it, i) => share.targets[i] !== null);
    for (const it of items) {
      const t = share.targets[items.indexOf(it)];
      if (t === null) continue;
      it.budgetMax = it.budgetMax ? Math.min(it.budgetMax, t) : t;
      it.status = 'working';
      updateFrame(it);
      setRoomStatus('Fitting the pack into ' + S.whole.mb + ' MB: ' + (++n) + ' of ' + todo.length + '\u2026');
      await nextFrame();
      try { await processItem(it, gen); } catch (e) { it.status = 'cannot'; it.cannot = e.message; }
      if (gen !== S.gen) return;
      updateFrame(it);
      renderBar();
    }
  }
  const sum = S.files.filter(packable).reduce((s, it) => s + it.out.size + TL.ZIP_ENTRY_BYTES, 0);
  S.wholeFit = { fits: sum <= total, reason: sum <= total ? '' : 'Even made smaller, the photos come to ' + fmt(sum) + '.' };
}

// Adding the person's own files.
async function addFiles(list, fromDrop) {
  let files = Array.from(list || []).filter(f => f && f.size !== undefined);
  holdSample(false);
  if (!files.length) return;
  if (S.isSample || S.cleared) { S.isSample = false; clearTable(true); }
  await S.supported;
  // The same file added twice (same name, size and date) is not laid out again.
  const seen = new Set(S.files.map(f => f.name + '|' + f.size + '|' + f.modified));
  const before = files.length;
  files = files.filter(f => { const k = f.name + '|' + f.size + '|' + f.lastModified; if (seen.has(k)) return false; seen.add(k); return true; });
  if (files.length < before) setRoomStatus(plural(before - files.length, 'file') + ' already on the table, not added again');
  if (!files.length) return;
  const items = files.map(f => makeItem(f.name, null, f.lastModified, f.webkitRelativePath || f.name));
  items.forEach(it => { it.enterFromSlot = !fromDrop; S.files.push(it); });
  if (!S.selected) S.selected = items[0].id;
  renderStrip();
  renderCompare();
  renderBar();
  setRoomStatus();
  for (let i = 0; i < files.length; i++) {
    const it = items[i];
    try {
      it.source = files[i];
      it.bytes = new Uint8Array(await files[i].arrayBuffer());
      await prepareItem(it);
    } catch (e) {
      it.bytes = it.bytes || new Uint8Array(0);
      if (!it.rec) analyseItem(it);
      it.status = 'cannot'; it.cannot = 'The file could not be read: ' + e.message;
    }
    it.bytes = null;
    updateFrame(it);
  }
  if (S.files.indexOf(items[0]) < 0) return;
  const first = items.find(it => !stopProblem(it)) || items[0];
  S.selected = first.id;
  setRoomStatus();
  await findLookAlikes();
  scheduleRun(0);
  renderAll();
}

// Cleared by hand, the photos are kept to one side until something new is put down, so a
// slip can be put right.
function putBack() {
  const was = S.cleared;
  S.cleared = null;
  if (was.isSample && was.files.some(f => !f.rec)) { loadSample(); return; }
  S.files = was.files; S.alike = was.alike; S.selected = was.selected; S.isSample = was.isSample;
  scheduleRun(0);
  renderAll();
}

function clearTable(quiet) {
  if (!quiet) {
    if (!S.files.length) return;
    S.cleared = { files: S.files, alike: S.alike, selected: S.selected, isSample: S.isSample };
    S.files = []; S.alike = []; S.selected = null; S.lastPack = null; S.isSample = false;
    clearTimeout(runTimer);
    S.gen++;
    S.running = false;
    renderAll();
    setRoomStatus();
    return;
  }
  const gone = S.files.concat(S.cleared ? S.cleared.files : []);
  S.cleared = null;
  for (const it of gone) {
    if (it.url) URL.revokeObjectURL(it.url);
    if (it.thumbUrl) URL.revokeObjectURL(it.thumbUrl);
    if (it.out && it.out.url) URL.revokeObjectURL(it.out.url);
  }
  S.files = [];
  S.alike = [];
  S.selected = null;
  S.lastPack = null;
  S.gen++;
}

// While the full-size sample is painted, each frame shows the same scene painted small, as
// a print does part way through the developer. It is never read, measured or packed.
async function layLatents(recipes, items) {
  for (let i = 0; i < recipes.length; i++) {
    if (!S.isSample) return false;
    const r = recipes[i];
    if (r.kind === 'embedded' || !r.w) continue;
    try {
      const small = paintRecipe(scaleRecipe(r, 200 / Math.max(r.w, r.h)));
      items[i].latent = small.full.toDataURL('image/jpeg', 0.7);
      if (small.full !== small.canvas) { items[i].latent = small.canvas.toDataURL('image/jpeg', 0.7); freeCanvas(small.full); }
      freeCanvas(small.canvas);
      updateFrame(items[i]);
      if (i === 0) renderCompare();
    } catch (e) { /* the frame keeps its plain developer bath */ }
    await nextFrame();
    try { await sampleTurn(); } catch (e) { return false; }
  }
  return S.isSample;
}

// The sample only ever uses time nobody else wants. It pauses while a file chooser is open
// or something is being dragged over the page, and gives up between steps once the
// person's own photos arrive, so those never wait in a queue behind it.
let sampleHeld = false, sampleGo = null;
function holdSample(on) {
  sampleHeld = on;
  if (!on && sampleGo) { sampleGo(); sampleGo = null; }
}
async function sampleTurn() {
  while (sampleHeld && S.isSample) await new Promise(r => { sampleGo = r; });
  if (!S.isSample) throw new Error('sample put away');
}

async function loadSample() {
  try { await developSample(); } catch (e) { if (S.isSample) throw e; }
}

async function developSample() {
  clearTable(true);
  S.isSample = true;
  S.sampleReady = false;
  let embedded = {};
  try { embedded = JSON.parse($('embedded-samples').textContent || '{}'); } catch (e) { embedded = {}; }
  const recipes = TL.sampleRecipes().filter(r => r.kind !== 'webp' || S.support.webp);
  const items = recipes.map(r => makeItem(r.name, null, 0));
  items.forEach(it => S.files.push(it));
  S.selected = items[0].id;
  renderStrip();
  renderCompare();
  renderBar();
  setRoomStatus();
  if (!(await layLatents(recipes, items))) return;
  try { await document.fonts.load('600 40px "Barlow Condensed"'); await document.fonts.load('700 40px "Barlow Condensed"'); } catch (e) { /* fonts are optional for painting */ }
  for (let i = 0; i < recipes.length; i++) {
    await sampleTurn();
    const it = items[i];
    it.turn = sampleTurn;
    try {
      it.bytes = await buildSampleFile(recipes[i], embedded, sampleTurn);
    } catch (e) {
      it.bytes = new Uint8Array(0);
    }
    await sampleTurn();
    await prepareItem(it);
    await sampleTurn();
    it.bytes = null;
    updateFrame(it);
    if (it === selectedItem()) renderCompare();
    renderBar();
    setRoomStatus();
    await nextFrame();
  }
  await findLookAlikes();
  await sampleTurn();
  S.sampleReady = true;
  scheduleRun(0);
}

// Packing.
function packList() {
  const items = S.files.filter(packable);
  const naming = TL.planNames(items.map(it => ({
    name: it.name, date: it.date, width: it.out.width, height: it.out.height,
    camera: it.rec.exif ? [it.rec.exif.make, it.rec.exif.model].filter(Boolean).join(' ').replace(/^(\S+) \1 /, '$1 ') : '',
    ext: TL.OUT_EXT[it.out.format] || it.rec.ext
  })), S.naming.pattern || '{name}', { order: S.naming.order === 'added' ? 'added' : S.naming.order, lower: S.naming.lower, spaces: S.naming.spaces });
  // In numbering order, so the list, the zip and the parts all run 01, 02, 03.
  const idx = items.map((it, i) => i).sort((a, b) => naming.names[a].order - naming.names[b].order);
  return { items: idx.map(i => items[i]), names: idx.map(i => naming.names[i]), unknown: naming.unknownTokens };
}

function packSummary() {
  const list = packList();
  const before = list.items.reduce((s, it) => s + it.size, 0);
  const after = list.items.reduce((s, it) => s + it.out.size, 0);
  const checked = list.items.filter(it => it.out.verify && it.out.verify.ok).length;
  return Object.assign(list, { before, after, checked });
}

function results() {
  const list = packList();
  const byId = {};
  list.items.forEach((it, i) => { byId[it.id] = list.names[i]; });
  return S.files.map(it => ({
    name: it.name, outName: byId[it.id] ? byId[it.id].file : '', label: it.rec ? it.rec.label : '',
    size: it.size, outSize: it.out && !it.exclude ? it.out.size : '', width: it.rec ? it.rec.width : 0, height: it.rec ? it.rec.height : 0,
    outWidth: it.out && !it.exclude ? it.out.width : 0, outHeight: it.out && !it.exclude ? it.out.height : 0,
    outFormat: it.out && !it.exclude ? (it.out.lossless ? 'same pixels' : it.out.format.toUpperCase()) : (it.exclude ? 'left out' : 'not packed'),
    outQuality: it.out && !it.exclude ? it.out.quality : null,
    location: it.rec && it.rec.location,
    removed: it.out && !it.exclude ? removedList(it) : [],
    notes: (it.out && !it.exclude ? (it.out.notes || []) : [it.exclude ? 'Left out of the pack.' : (it.cannot || cannotReason(it))]).filter(Boolean)
  }));
}

function removedList(it) {
  const by = TL.hiddenByGroup(it.rec);
  const out = [];
  for (const g of TL.GROUPS) {
    if (!by[g.id] || !by[g.id].length) continue;
    if (g.canKeep && S.policy[g.id]) continue;
    out.push(g.short);
  }
  return out;
}

async function packZip() {
  const sum = packSummary();
  if (!sum.items.length) return;
  const stamp = today();
  const bytes = await Promise.all(sum.items.map(it => blobToBytes(it.out.blob)));
  const entries = sum.items.map((it, i) => ({ name: sum.names[i].file, bytes: bytes[i] }));
  const base = 'travel-light-' + stampText(stamp) + '-' + String(stamp.h).padStart(2, '0') + String(stamp.mi).padStart(2, '0');
  const groups = S.whole.mode === 'split' ? TL.splitParts(entries.map(e => e.bytes.length), S.whole.mb * 1e6) : [{ indexes: entries.map((e, i) => i) }];
  const zips = [];
  for (let g = 0; g < groups.length; g++) {
    const zip = TL.makeZip(groups[g].indexes.map(i => entries[i]), stamp);
    const name = groups.length > 1 ? base + '-part-' + (g + 1) + '-of-' + groups.length + '.zip' : base + '.zip';
    const blob = new Blob([zip], { type: 'application/zip' });
    download(blob, name);
    zips.push({ name, size: zip.length, count: groups[g].indexes.length, over: !!groups[g].over, blob });
    if (g + 1 < groups.length) await wait(400);
  }
  S.lastPack = { kind: 'zip', name: zips[0].name, zips, size: zips.reduce((s, z) => s + z.size, 0), count: entries.length, before: sum.before, after: sum.after, checked: sum.checked, at: Date.now() };
  renderDone(true);
}

async function packEach() {
  const sum = packSummary();
  if (!sum.items.length) return;
  for (let i = 0; i < sum.items.length; i++) {
    download(sum.items[i].out.blob, sum.names[i].file);
    await wait(350);
  }
  S.lastPack = { kind: 'each', count: sum.items.length, before: sum.before, after: sum.after, checked: sum.checked, at: Date.now() };
  renderDone(true);
}

function saveCsv() {
  const csv = TL.toCsv(TL.reportRows(results()));
  download(new Blob([csv], { type: 'text/csv;charset=utf-8' }), 'travel-light-record-' + stampText(today()) + '.csv');
}

function saveSettingsFile() {
  const json = TL.settingsToJson({ preset: S.preset, custom: S.custom, policy: S.policy, naming: S.naming, whole: S.whole });
  download(new Blob([json], { type: 'application/json' }), 'travel-light-settings.json');
}
