// ---------------------------------------------------------------------------
// Wiring: inputs, the split and the loupe, motion, start-up.
// ---------------------------------------------------------------------------

function wireStrip() {
  $('frames').addEventListener('click', e => {
    const b = e.target.closest('.frame-btn');
    if (b) selectItem(parseInt(b.getAttribute('data-id'), 10));
  });
  $('frames').addEventListener('keydown', e => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const btns = Array.from($('frames').querySelectorAll('.frame-btn'));
    const i = btns.indexOf(document.activeElement);
    if (i < 0) return;
    const j = Math.max(0, Math.min(btns.length - 1, i + (e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : -1)));
    btns[j].focus();
    selectItem(parseInt(btns[j].getAttribute('data-id'), 10));
    e.preventDefault();
  });
  $('sheet').addEventListener('click', e => {
    const b = e.target.closest('.frame-btn');
    if (!b) return;
    selectItem(parseInt(b.getAttribute('data-id'), 10));
    showView('compare');
  });
  // While someone is choosing files, the sample waits for them, not the other way round.
  ['file-input', 'folder-input'].forEach(id => {
    $(id).addEventListener('click', () => holdSample(true));
    $(id).addEventListener('cancel', () => holdSample(false));
  });
  // Not every browser says when a chooser is cancelled, so coming back to the page counts too.
  window.addEventListener('focus', () => setTimeout(() => holdSample(false), 1500));
  ['pointerdown', 'keydown'].forEach(ev => document.addEventListener(ev, () => holdSample(false), true));
  $('file-input').addEventListener('change', e => { addFiles(e.target.files, false); e.target.value = ''; });
  $('folder-input').addEventListener('change', e => {
    const imgs = Array.from(e.target.files).filter(f => /\.(jpe?g|png|webp|gif|heic|heif|avif|bmp|tiff?|dng|cr2|cr3|nef|arw|orf|rw2|raf)$/i.test(f.name) || /^image\//.test(f.type));
    addFiles(imgs, false);
    e.target.value = '';
  });
}

function wireDrop() {
  const veil = $('drop-veil');
  let depth = 0;
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0;
  window.addEventListener('dragenter', e => { if (!hasFiles(e)) return; depth++; veil.hidden = false; holdSample(true); e.preventDefault(); });
  window.addEventListener('dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  window.addEventListener('dragleave', e => { if (!hasFiles(e)) return; depth = Math.max(0, depth - 1); if (!depth) { veil.hidden = true; holdSample(false); } });
  window.addEventListener('drop', async e => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0; veil.hidden = true;
    const files = await filesFromDrop(e.dataTransfer);
    addFiles(files, true);
  });
  document.addEventListener('paste', e => {
    const items = Array.from((e.clipboardData && e.clipboardData.items) || []).filter(i => i.kind === 'file');
    if (!items.length) return;
    const files = items.map((i, n) => {
      const f = i.getAsFile();
      if (!f) return null;
      if (f.name && f.name !== 'image.png') return f;
      return new File([f], 'pasted-' + (n + 1) + '.' + (f.type.split('/')[1] || 'png'), { type: f.type, lastModified: Date.now() });
    }).filter(Boolean);
    if (files.length) { e.preventDefault(); addFiles(files, false); }
  });
}

// Folders dropped on the page are walked so their photos come in too.
async function filesFromDrop(dt) {
  const entries = Array.from(dt.items || []).map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length || !entries.some(en => en.isDirectory)) return Array.from(dt.files || []);
  const out = [];
  const walk = async (entry, path) => {
    if (entry.isFile) {
      await new Promise(res => entry.file(f => {
        if (/^image\//.test(f.type) || /\.(heic|heif|avif|dng|cr2|cr3|nef|arw|orf|rw2|raf)$/i.test(f.name)) {
          try { Object.defineProperty(f, 'webkitRelativePath', { value: path + f.name }); } catch (e) { /* read-only in some engines */ }
          out.push(f);
        }
        res();
      }, () => res()));
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      let batch;
      do {
        batch = await new Promise(res => reader.readEntries(res, () => res([])));
        for (const en of batch) await walk(en, path + entry.name + '/');
      } while (batch.length);
    }
  };
  for (const en of entries) await walk(en, '');
  return out;
}

function wireStage() {
  const stage = $('stage'), split = $('split'), loupe = $('loupe');
  let dragging = false;
  const setSplit = v => {
    S.split = Math.max(0, Math.min(100, v));
    stage.style.setProperty('--split', S.split + '%');
    split.setAttribute('aria-valuenow', String(Math.round(S.split)));
    split.setAttribute('aria-valuetext', Math.round(S.split) + '% original on the left');
  };
  const fromEvent = e => {
    const r = stage.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height, r };
  };
  split.addEventListener('pointerdown', e => { dragging = true; split.setPointerCapture(e.pointerId); loupe.classList.remove('on'); e.preventDefault(); });
  split.addEventListener('pointermove', e => { if (!dragging) return; setSplit(fromEvent(e).x * 100); });
  split.addEventListener('pointerup', () => { dragging = false; });
  split.addEventListener('pointercancel', () => { dragging = false; });
  split.addEventListener('keydown', e => {
    const step = e.shiftKey ? 10 : 2;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') { setSplit(S.split - step); e.preventDefault(); }
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') { setSplit(S.split + step); e.preventDefault(); }
    if (e.key === 'Home') { setSplit(0); e.preventDefault(); }
    if (e.key === 'End') { setSplit(100); e.preventDefault(); }
  });
  let held = false;
  const showLoupe = e => {
    const it = selectedItem();
    if (!S.loupe || dragging || S.framing || !it || !it.out || !it.decodeOk) { loupe.classList.remove('on'); return; }
    const p = fromEvent(e);
    if (p.x < 0 || p.x > 1 || p.y < 0 || p.y > 1) { loupe.classList.remove('on'); return; }
    const L = S.loupeLevel;
    const R = loupe.offsetWidth / 2 || 95;
    const W = it.out.width * L, H = it.out.height * L;
    const px = p.x * p.r.width, py = p.y * p.r.height;
    loupe.style.left = (px - R) + 'px';
    loupe.style.top = (py - R) + 'px';
    const ox = R - p.x * W, oy = R - p.y * H;
    for (const which of ['before', 'after']) {
      const layer = $('loupe-' + which);
      const bg = bgFor(it, W, H, which);
      layer.style.backgroundImage = $('layer-' + which).style.backgroundImage;
      layer.style.backgroundSize = bg.size;
      layer.style.backgroundPosition = (ox + bg.pos[0]) + 'px ' + (oy + bg.pos[1]) + 'px';
    }
    const splitPx = S.split / 100 * p.r.width;
    const cut = Math.max(0, Math.min(2 * R, splitPx - (px - R)));
    $('loupe-after').style.clipPath = 'inset(0 0 0 ' + cut + 'px)';
    $('loupe-zoom').textContent = L + ':1 of the packed size';
    loupe.classList.add('on');
  };
  stage.addEventListener('pointermove', e => { if (e.pointerType === 'mouse' || held) showLoupe(e); });
  stage.addEventListener('pointerdown', e => { if (e.target.closest('#split')) return; held = true; stage.setPointerCapture(e.pointerId); showLoupe(e); });
  stage.addEventListener('pointerup', e => { held = false; if (e.pointerType !== 'mouse') loupe.classList.remove('on'); });
  stage.addEventListener('pointercancel', () => { held = false; loupe.classList.remove('on'); });
  stage.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') loupe.classList.remove('on'); });
  $('loupe-toggle').addEventListener('click', () => {
    S.loupe = !S.loupe;
    $('loupe-toggle').setAttribute('aria-pressed', String(S.loupe));
    $('loupe-toggle').textContent = S.loupe ? 'Loupe on' : 'Loupe off';
    if (!S.loupe) loupe.classList.remove('on');
  });
  $('loupe-level').addEventListener('change', e => { S.loupeLevel = parseInt(e.target.value, 10) || 2; });
  setSplit(S.split);
  wireFraming(stage);
  let rt = 0;
  window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { layoutStage(); drawMarker(); }, 80); });
}

function wireFraming(stage) {
  const box = $('frame-box');
  let drag = null, keyTimer = 0;
  const clampMove = (it, cr, x, y) => {
    const os = orientedSize(it);
    return { x: Math.max(0, Math.min(os.w - cr.width, x)), y: Math.max(0, Math.min(os.h - cr.height, y)) };
  };
  const commit = (it, cr, at) => {
    const os = orientedSize(it);
    it.focus = { x: (at.x + cr.width / 2) / os.w, y: (at.y + cr.height / 2) / os.h };
    runOne(it);
  };
  $('frame-toggle').addEventListener('click', () => {
    S.framing = !S.framing;
    $('loupe').classList.remove('on');
    renderCompare();
    if (S.framing) box.focus({ preventScroll: true });
  });
  box.addEventListener('pointerdown', e => {
    const it = selectedItem();
    if (!canFrame(it)) return;
    drag = { x: e.clientX, y: e.clientY, cr: Object.assign({}, it.out.crop), at: { x: it.out.crop.x, y: it.out.crop.y } };
    box.setPointerCapture(e.pointerId);
    e.preventDefault();
    e.stopPropagation();
  });
  box.addEventListener('pointermove', e => {
    if (!drag) return;
    const it = selectedItem(), os = orientedSize(it), r = stage.getBoundingClientRect();
    drag.at = clampMove(it, drag.cr, drag.cr.x + (e.clientX - drag.x) / r.width * os.w, drag.cr.y + (e.clientY - drag.y) / r.height * os.h);
    placeFrameBox(Object.assign({}, drag.cr, drag.at), os);
  });
  const end = () => {
    if (!drag) return;
    const it = selectedItem(), d = drag;
    drag = null;
    if (d.at.x !== d.cr.x || d.at.y !== d.cr.y) commit(it, d.cr, d.at);
  };
  box.addEventListener('pointerup', end);
  box.addEventListener('pointercancel', end);
  box.addEventListener('keydown', e => {
    const it = selectedItem();
    if (!canFrame(it)) return;
    const k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!k) { if (e.key === 'Escape' || e.key === 'Enter') { S.framing = false; renderCompare(); $('frame-toggle').focus(); } return; }
    e.preventDefault();
    const os = orientedSize(it), cr = it.out.crop;
    const step = (e.shiftKey ? 0.1 : 0.02);
    const at = clampMove(it, cr, cr.x + k[0] * step * os.w, cr.y + k[1] * step * os.h);
    it.out.crop = Object.assign({}, cr, at);
    placeFrameBox(it.out.crop, os);
    clearTimeout(keyTimer);
    keyTimer = setTimeout(() => commit(it, cr, at), 300);
  });
}

function wireTabs() {
  const tabs = Array.from(document.querySelectorAll('.views [role="tab"]'));
  tabs.forEach(t => t.addEventListener('click', () => showView(t.getAttribute('data-view'))));
  document.querySelector('.views').addEventListener('keydown', e => {
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let j = -1;
    if (e.key === 'ArrowRight') j = (i + 1) % tabs.length;
    if (e.key === 'ArrowLeft') j = (i + tabs.length - 1) % tabs.length;
    if (e.key === 'Home') j = 0;
    if (e.key === 'End') j = tabs.length - 1;
    if (j < 0) return;
    e.preventDefault();
    tabs[j].focus();
    showView(tabs[j].getAttribute('data-view'));
  });
}

function wireTray() {
  $('bar-preset').addEventListener('change', e => setPreset(e.target.value));
  $('bar-pack').addEventListener('click', () => packZip());
  $('pack-zip').addEventListener('click', () => packZip());
  $('pack-each').addEventListener('click', () => packEach());
  $('save-csv').addEventListener('click', saveCsv);
  $('save-settings').addEventListener('click', saveSettingsFile);
  $('open-settings').addEventListener('change', async e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    const r = TL.settingsFromJson(await f.text());
    const note = $('done');
    if (!r.ok) { S.lastPack = null; clear(note).append(el('p', { text: r.error })); note.hidden = false; return; }
    applySettings(r.settings);
    saveSettingsLocally();
    scheduleRun(0);
    renderTray();
    clear(note).append(el('p', { text: 'Settings opened from ' + f.name + '.' }));
    note.hidden = false;
  });
  const custom = () => {
    const base = TL.resolvePreset(S.preset, {});
    const c = {};
    const long = parseInt($('c-long').value, 10);
    if (!isNaN(long) && long !== (base.longEdge || base.width || 0)) { c.longEdge = Math.max(0, long); if (base.width) { c.width = 0; c.height = 0; c.longEdge = long; } }
    const q = parseInt($('c-quality').value, 10) / 100;
    if (Math.abs(q - (base.quality || 0.85)) > 0.004) c.quality = q;
    const lim = parseFloat($('c-limit').value);
    if (!isNaN(lim) && lim !== (base.limitMB || 0)) c.limitMB = Math.max(0, lim);
    const f = $('c-format').value;
    if (f !== base.format) c.format = f;
    const shape = TL.ASPECTS.find(a => a.id === $('c-aspect').value);
    if (shape && shape.id !== TL.aspectId(base.aspect)) c.aspect = shape.ratio ? shape.ratio.slice() : null;
    S.custom = c;
    saveSettingsLocally();
    syncAdjust();
    scheduleRun(250);
  };
  ['c-long', 'c-limit', 'c-format', 'c-aspect'].forEach(id => $(id).addEventListener('change', custom));
  $('c-quality').addEventListener('input', () => { $('c-q-out').textContent = $('c-quality').value; });
  $('c-quality').addEventListener('change', custom);
  $('c-reset').addEventListener('click', () => { S.custom = {}; saveSettingsLocally(); syncAdjust(); scheduleRun(0); });
  const tokens = [['{name}', 'old name'], ['{date}', 'date taken'], ['{time}', 'time'], ['{n}', 'number'], ['{camera}', 'camera'], ['{w}x{h}', 'size']];
  tokens.forEach(t => $('tokens').append(el('button', { type: 'button', text: t[1], title: 'Insert ' + t[0], onclick: () => {
    const inp = $('n-pattern');
    const s = inp.selectionStart === null ? inp.value.length : inp.selectionStart;
    const e2 = inp.selectionEnd === null ? s : inp.selectionEnd;
    // A space between parts, so {date} and {n} do not run together.
    const add = (s > 0 && !/\s$/.test(inp.value.slice(0, s)) ? ' ' : '') + t[0];
    inp.value = inp.value.slice(0, s) + add + inp.value.slice(e2);
    inp.focus();
    inp.setSelectionRange(s + add.length, s + add.length);
    namingChanged();
  } })));
  const namingChanged = () => {
    // An empty pattern means the old names; the field itself is left as typed.
    S.naming = { pattern: $('n-pattern').value, order: $('n-order').value, lower: $('n-lower').checked, spaces: $('n-hyphen').checked ? 'hyphen' : 'keep' };
    saveSettingsLocally();
    renderNameList();
  };
  $('n-pattern').addEventListener('input', namingChanged);
  $('n-order').addEventListener('change', namingChanged);
  $('n-lower').addEventListener('change', namingChanged);
  $('n-hyphen').addEventListener('change', namingChanged);
  $('sheet-sort').addEventListener('change', e => { S.sort = e.target.value; renderSheet(); });
  const wholeChanged = () => {
    const before = S.whole.mode;
    const r = document.querySelector('input[name="whole"]:checked');
    const mb = parseFloat($('w-mb').value);
    S.whole = { mode: r ? r.value : 'none', mb: mb > 0 && mb <= 1000 ? mb : TL.EMAIL_MB };
    saveSettingsLocally();
    if (S.whole.mode === 'shrink' || before === 'shrink') scheduleRun(0);
    renderTray();
    renderBar();
  };
  document.querySelectorAll('input[name="whole"]').forEach(r => r.addEventListener('change', wholeChanged));
  $('w-mb').addEventListener('change', wholeChanged);
  $('clear-table').addEventListener('click', () => (!S.files.length && S.cleared ? putBack() : clearTable(false)));
}

function wireMotion() {
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  S.motion = !reduce;
  if (reduce) return;
  document.documentElement.classList.add('motion');
  // The prints on the line sway with the page and settle when it stops.
  let lastY = window.scrollY, still = 0;
  window.addEventListener('scroll', () => {
    const dy = window.scrollY - lastY;
    lastY = window.scrollY;
    $('dryline').style.setProperty('--sway', String(Math.max(-7, Math.min(7, dy / 6)).toFixed(1)));
    clearTimeout(still);
    still = setTimeout(() => $('dryline').style.setProperty('--sway', '0'), 90);
  }, { passive: true });
  const below = $('below');
  if (!('IntersectionObserver' in window)) return;
  const r = below.getBoundingClientRect();
  if (r.top < window.innerHeight) return;
  below.classList.add('reveal-ready');
  const io = new IntersectionObserver(entries => {
    if (entries.some(en => en.isIntersecting)) { below.classList.add('revealed'); io.disconnect(); }
  }, { threshold: 0.15 });
  io.observe(below);
}

async function start() {
  $('foot-version').textContent = 'Version ' + TL.version + '.';
  if (window.innerWidth < 861) document.querySelectorAll('.below-col').forEach(d => { d.open = false; });
  wireMotion();
  restoreSettings();
  S.supported = detectSupport();
  wireStrip();
  wireDrop();
  wireStage();
  wireTabs();
  wireTray();
  renderBar();
  showView('compare');
  await S.supported;
  // Photos put down before the page had finished opening are not swept away by the sample.
  if (S.isSample) await loadSample();
}

// Used by tools/make_samples.py to save the sample, smaller, into the repository.
async function sampleFiles(scale) {
  let embedded = {};
  try { embedded = JSON.parse($('embedded-samples').textContent || '{}'); } catch (e) { embedded = {}; }
  const out = [];
  for (const r of TL.sampleRecipes()) {
    const bytes = await buildSampleFile(scaleRecipe(r, scale), embedded);
    out.push({ name: r.name, b64: bytesToBase64(bytes) });
  }
  return out;
}

function bytesToBase64(b) {
  let s = '';
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  return btoa(s);
}

window.TravelLightApp = { state: S, addFiles, loadSample, showView, selectItem, setPreset, packSummary, results, sampleFiles };
start();
})();
