// ---------------------------------------------------------------------------
// Drawing the table.
// ---------------------------------------------------------------------------

function renderAll() {
  renderStrip();
  renderCompare();
  if (S.view === 'sheet') renderSheet();
  if (S.view === 'hidden') renderHidden();
  if (S.view === 'tray') renderTray();
  renderBar();
  renderTabs();
  setRoomStatus();
}

function batchRecords() { return S.files.filter(f => f.rec).map(f => f.rec); }

function setRoomStatus(text) {
  const n = $('room-status');
  if (text) { n.textContent = text; return; }
  const ready = S.files.filter(f => f.rec);
  if (!S.files.length) { n.textContent = 'The table is empty'; return; }
  if (ready.length < S.files.length) { n.textContent = (S.isSample ? 'Developing the sample: ' : 'Reading: ') + ready.length + ' of ' + S.files.length; return; }
  const bytes = ready.reduce((s, f) => s + f.size, 0);
  clear(n).append(el('b', { text: plural(S.files.length, S.isSample ? 'sample file' : 'file') }), ' on the table, ' + fmt(bytes));
}

function updateProgress(done, total) {
  if (done >= total) { setRoomStatus(); return; }
  setRoomStatus('Packing ' + (done + 1) + ' of ' + total + '…');
}

// ----- The film strip -----

function alikeOf(it) { return S.alike.find(g => g.ids.indexOf(it.id) >= 0) || null; }

function frameFlag(it) {
  if (!it.rec) return { text: S.isSample ? 'developing…' : 'reading…', calm: true };
  const stop = stopProblem(it);
  if (stop) return { text: 'not a photo', calm: false };
  if (it.status === 'cannot') return { text: 'can’t open here', calm: false };
  const g = alikeOf(it);
  if (it.exclude) return { text: g && g.best !== it.id ? 'left out: a less sharp look-alike' : 'left out', calm: true };
  if (g && g.best !== it.id) return { text: 'look-alike, less sharp', calm: false };
  if (it.rec.location) return { text: 'location inside', calm: false };
  if (it.rec.thumbMismatch) return { text: 'old preview inside', calm: false };
  if (it.rec.trailing && it.rec.trailing.kind === 'video') return { text: 'video clip inside', calm: false };
  if (it.rec.problems.some(p => p.code === 'truncated')) return { text: 'cut short', calm: false };
  const n = it.rec.hidden.length;
  return { text: n ? plural(n, 'hidden detail') : 'nothing hidden', calm: true };
}

function frameNode(it, idx, inSheet) {
  const flag = frameFlag(it);
  const sel = it.id === S.selected;
  const win = el('span', { class: 'frame-win' });
  if (!it.rec) {
    win.classList.add('bath');
    win.style.setProperty('--n', String(idx));
    if (it.latent) win.appendChild(el('img', { src: it.latent, alt: '' }));
  } else if (it.thumbUrl) win.appendChild(el('img', { src: it.thumbUrl, alt: '' }));
  else if (it.rec) win.appendChild(el('span', { class: 'cant', text: it.rec.kind === 'heic' ? 'HEIC' : it.rec.label }));
  const size = el('span', { class: 'frame-size' });
  if (it.rec) {
    size.append(fmt(it.size));
    if (it.out && !it.exclude) size.append(' → ', el('b', { text: it.out.lossless && it.out.size === it.size ? 'same' : fmt(it.out.size) }));
  }
  const kids = [
    el('span', { class: 'frame-no' }, [el('span', { text: String(idx + 1) + (inSheet ? '' : 'A') }), el('span', { text: it.rec ? (it.rec.kind === 'jpeg' ? 'JPG' : it.rec.kind.toUpperCase()) : '' })]),
    win,
    el('span', { class: 'frame-name', text: it.name, title: it.path }),
    size,
    el('span', { class: 'frame-flag' + (flag.calm ? ' calm' : ''), text: flag.text })
  ];
  if (inSheet && it.out && !it.exclude && it.size) {
    kids.push(el('span', { class: 'sheet-bar', 'aria-hidden': 'true' }, [el('i', { style: 'width:' + Math.max(1.5, Math.min(100, it.out.size / it.size * 100)).toFixed(1) + '%' })]));
  }
  const label = it.name + ', ' + (it.rec ? fmt(it.size) : 'reading') + (it.out && !it.exclude ? ', packs to ' + fmt(it.out.size) : '') + ', ' + flag.text;
  const btn = el('button', { class: 'frame-btn', type: 'button', 'aria-pressed': inSheet ? null : String(sel), 'aria-label': label, 'data-id': it.id }, kids);
  // The first photo still without its details is the one being worked on now.
  const next = !it.rec && S.files.find(f => !f.rec) === it;
  const up = it.rec && it.thumbUrl && !it.shown;
  if (up && !inSheet) it.shown = true;
  const li = el('li', { class: 'frame' + (it.status === 'working' ? ' working' : '') + (next ? ' next' : '') + (up ? ' up' : ''), 'data-id': it.id }, [btn]);
  return li;
}

function renderStrip() {
  const ol = $('frames');
  const keep = {};
  ol.querySelectorAll('.frame').forEach(n => { keep[n.getAttribute('data-id')] = true; });
  clear(ol);
  S.files.forEach((it, i) => {
    const li = frameNode(it, i, false);
    if (it.fresh) {
      li.classList.add('enter');
      if (it.enterFromSlot) li.classList.add('from-slot');
      li.style.setProperty('--i', String(Math.min(i, 14)));
      it.fresh = false;
    }
    ol.appendChild(li);
  });
  requestAnimationFrame(drawMarker);
}

function updateFrame(it) {
  const old = $('frames').querySelector('.frame[data-id="' + it.id + '"]');
  if (!old) { renderStrip(); return; }
  const idx = S.files.indexOf(it);
  const n = frameNode(it, idx, false);
  old.replaceWith(n);
  if (S.view === 'sheet') renderSheet();
  renderTabs();
  requestAnimationFrame(drawMarker);
}

// Hand-lettered figures for the china-marker note: rough strokes, nudged a little.
const GLYPHS = {
  '0': 'M5 1C1 1 0 13 5 13C10 13 9 1 5 1', '1': 'M3 3L6 1L6 13', '2': 'M1 4C2 0 9 0 8 5C7 8 2 10 1 13L9 13',
  '3': 'M1 2C4 0 9 1 7 6L4 7M7 6C10 8 9 13 4 13C2 13 1 12 1 11', '4': 'M7 13L7 1L1 9L9 9', '5': 'M8 1L2 1L1 6C4 5 9 5 9 9C9 13 3 14 1 12',
  '6': 'M8 2C4 0 1 4 1 9C1 13 8 14 8 9C8 6 3 6 1 9', '7': 'M1 1L9 1L4 13', '8': 'M5 7C1 6 2 1 5 1C8 1 9 6 5 7C0 8 1 13 5 13C9 13 10 8 5 7',
  '9': 'M8 5C8 1 1 1 1 5C1 8 7 9 8 5L7 13', '.': 'M4.5 12.3L5 13', 'M': 'M1 13L2 1L5 8L8 1L9 13', 'B': 'M2 1L2 13M2 1C9 0 9 7 2 7C10 7 10 14 2 13',
  'K': 'M2 1L2 13M8 1L2 8L8 13', '!': 'M5 1L5 9M5 12L5 13', '?': 'M2 3C3 0 9 0 8 4C7 6 5 6 5 9M5 12L5 13', ' ': ''
};

function jitterPath(d, rnd, amount) {
  return d.replace(/(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)/g, (m, x, y) => (parseFloat(x) + (rnd() - 0.5) * amount).toFixed(2) + ' ' + (parseFloat(y) + (rnd() - 0.5) * amount).toFixed(2));
}

function handLettered(text, rnd) {
  let x = 0;
  const parts = [];
  for (const ch of text) {
    const g = GLYPHS[ch];
    if (g === undefined) { x += 8; continue; }
    if (g) parts.push('<path class="note" transform="translate(' + x.toFixed(1) + ' ' + ((rnd() - 0.5) * 1.2).toFixed(2) + ')" d="' + jitterPath(g, rnd, 0.9) + '"/>');
    x += ch === '.' ? 6 : ch === ' ' ? 6 : ch === '1' ? 8 : 11;
  }
  return { svg: parts.join(''), width: x };
}

function drawMarker() {
  const svg = $('marker');
  const strip = svg.parentNode;
  const heavy = S.files.filter(f => f.rec && !stopProblem(f)).sort((a, b) => b.size - a.size)[0];
  if (!heavy || S.files.length < 3) { svg.innerHTML = ''; svg.setAttribute('width', 0); svg.setAttribute('height', 0); return; }
  const li = $('frames').querySelector('.frame[data-id="' + heavy.id + '"]');
  const win = li && li.querySelector('.frame-win');
  if (!win) { svg.innerHTML = ''; return; }
  const x = li.offsetLeft + win.offsetLeft, y = li.offsetTop + win.offsetTop;
  const w = win.offsetWidth, h = win.offsetHeight;
  // Measure without the marker itself, or the strip could never get shorter again.
  svg.setAttribute('width', 0);
  svg.setAttribute('height', 0);
  svg.setAttribute('width', strip.scrollWidth);
  svg.setAttribute('height', strip.scrollHeight);
  const rnd = TL.mulberry32(heavy.size);
  const cx = x + w / 2, cy = y + h / 2, rx = w / 2 + 7, ry = h / 2 + 3;
  let d = '';
  const turns = 1.18, steps = 44;
  for (let i = 0; i <= steps; i++) {
    const t = -0.6 + (i / steps) * Math.PI * 2 * turns;
    const wob = 1 + (rnd() - 0.5) * 0.05 + (i / steps) * 0.06;
    const px = cx + Math.cos(t) * rx * wob, py = cy + Math.sin(t) * ry * wob;
    d += (i ? 'L' : 'M') + px.toFixed(1) + ' ' + py.toFixed(1);
  }
  const mb = heavy.size >= 1e7 ? Math.round(heavy.size / 1e6) : Math.round(heavy.size / 1e5) / 10;
  const note = handLettered(mb + ' MB!', rnd);
  const s = 1.05;
  const nx = x + w - note.width * s - 4, ny = y + h - 18;
  svg.innerHTML = '<path class="ring" d="' + d + '"/><g transform="translate(' + nx.toFixed(1) + ' ' + ny.toFixed(1) + ') rotate(-7) scale(' + s + ')">' + note.svg + '</g>';
  svg.setAttribute('data-for', heavy.name);
}

// ----- Compare -----

function ledeText() {
  const recs = batchRecords();
  if (!S.files.length) return 'Put your photos on the table: drop them anywhere on this page, or use the space at the top of the strip.';
  if (recs.length < S.files.length) return S.isSample ? 'The ' + S.files.length + ' sample files are being made at full size, so there is something real to pack. No need to wait: put your own on the table now.' : 'Reading your photos, one at a time.';
  const sum = packSummary();
  const b = TL.batchSummary(recs);
  const p = preset();
  const who = S.isSample ? 'The sample’s ' : 'Your ';
  const working = S.files.some(f => f.status === 'working' || f.status === 'waiting');
  const parts = [];
  const one = S.files.length === 1, what = lowerFirst(p.label);
  const weigh = one ? who + 'file weighs ' : who + plural(S.files.length, 'file') + ' weigh ';
  if (working) parts.push(weigh + fmt(b.bytes) + '; packing ' + (one ? 'it' : 'them') + ' for ' + what + '…');
  else if (!sum.items.length) parts.push(S.files.every(f => f.exclude) ? 'Everything is left out of the pack. Put a photo back in to pack it.' : one ? 'That file can’t be packed here; the reason is below. Add a photo to carry on.' : 'None of these can be packed as they are. Pick one to see why, or add more photos.');
  else parts.push(weigh + fmt(b.bytes) + ' and pack' + (one ? 's' : '') + ' to <b>' + fmt(sum.after) + '</b> for ' + what + '.');
  if (b.withLocation) parts.push(' ' + (b.withLocation === 1 ? 'One says' : words(b.withLocation).replace(/^./, c => c.toUpperCase()) + ' say') + ' where ' + (b.withLocation === 1 ? 'it was' : 'they were') + ' taken' + (S.policy.where ? ', and you have chosen to keep that.' : '; the packed copies don’t.'));
  if (S.isSample && !working) parts.push(' To pack yours, drop them anywhere or use the slot at the top of the strip.');
  return parts.join('');
}

// "57.7 MB" with the unit set small.
function bigSize(n, cls) {
  const m = fmt(n).match(/^([\d.,]+)\s*(.*)$/);
  return el('span', { class: cls }, m ? [m[1], el('small', { text: m[2] })] : [fmt(n)]);
}

// The headline: what the pack weighed, and what it weighs now.
function renderStar() {
  const n = clear($('star'));
  const ready = S.files.filter(f => f.rec).length;
  const working = S.files.some(f => f.status === 'working' || f.status === 'waiting');
  const sum = packSummary();
  n.classList.toggle('busy', working || ready < S.files.length);
  if (!S.files.length) n.append('Nothing on the table');
  else if (ready < S.files.length) n.append((S.isSample ? 'Developing ' : 'Reading ') + Math.min(ready + 1, S.files.length) + ' of ' + S.files.length);
  else if (sum.items.length) n.append(bigSize(sum.before, 'was'), el('span', { class: 'to', 'aria-hidden': 'true', text: '→' }), el('span', { class: 'sr', text: working ? ' packed so far to ' : ' packs to ' }), bigSize(sum.after, 'now'));
  else n.append(working ? 'Packing…' : 'Nothing to pack');
}

// Up to seven packed photos, hung on the wall below with what each weighs now.
function renderDryline() {
  const ol = clear($('dryline'));
  const items = packSummary().items.filter(it => it.thumbUrl).sort((a, b) => (b.size - b.out.size) - (a.size - a.out.size)).slice(0, 7);
  items.forEach((it, i) => {
    const x = items.length > 1 ? i / (items.length - 1) : 0.5;
    ol.append(el('li', { style: '--sag:' + (6 + 22 * 4 * x * (1 - x)).toFixed(0) + ';--lean:' + [-1.6, 1.1, -0.7, 1.8, -1.2, 0.8, -1.9][i] }, [el('img', { src: it.thumbUrl, alt: it.name }), el('span', { text: fmt(it.out.size) })]));
  });
}

function stageLabel(id, word, size) {
  clear($(id)).append(word, el('b', { text: fmt(size) }));
}

function bgFor(it, totalW, totalH, which) {
  if (which === 'after' || !it.out || !it.out.crop) return { size: totalW + 'px ' + totalH + 'px', pos: [0, 0] };
  const cr = it.out.crop;
  const os = orientedSize(it);
  const k = totalW / cr.width;
  return { size: (os.w * k) + 'px ' + (os.h * k) + 'px', pos: [-cr.x * k, -cr.y * k] };
}

let beforePreview = { id: null, key: '', url: null };

async function beforeUrl(it) {
  if (!it.override.rotate && !it.rec.previewTurn) return it.url;
  const key = it.id + ':' + it.override.rotate;
  if (beforePreview.key === key) return beforePreview.url;
  const os = orientedSize(it);
  const s = Math.min(1, 1600 / Math.max(os.w, os.h));
  const c = await renderAt(it, { width: os.w, height: os.h, crop: null }, s);
  const blob = await canvasToBlob(c, 'image/png');
  freeCanvas(c);
  if (beforePreview.url) URL.revokeObjectURL(beforePreview.url);
  beforePreview = { id: it.id, key, url: URL.createObjectURL(blob) };
  return beforePreview.url;
}

function canFrame(it) {
  return !!(it && it.decodeOk && it.out && it.out.crop);
}

function sizeStage(w, h) {
  const stage = $('stage');
  stage.style.aspectRatio = w + ' / ' + h;
  const wrapW = stage.parentNode.clientWidth;
  const maxH = Math.max(220, window.innerHeight * (window.innerWidth < 860 ? 0.58 : 0.5));
  const displayW = Math.min(wrapW, maxH * w / h);
  stage.style.width = Math.round(displayW) + 'px';
}

function layoutStage() {
  const it = selectedItem();
  const stage = $('stage');
  if (!it) return;
  if (S.framing && canFrame(it)) { layoutFraming(it); return; }
  const w = it.out ? it.out.width : (it.rec && it.rec.width) || 3;
  const h = it.out ? it.out.height : (it.rec && it.rec.height) || 2;
  sizeStage(w, h);
  const W = stage.clientWidth, H = stage.clientHeight;
  for (const which of ['before', 'after']) {
    const layer = $('layer-' + which);
    const bg = bgFor(it, W, H, which);
    layer.style.backgroundSize = bg.size;
    layer.style.backgroundPosition = bg.pos[0] + 'px ' + bg.pos[1] + 'px';
  }
}

// Framing: the whole photo with the part that stays outlined, to drag where you want it.
function layoutFraming(it) {
  const stage = $('stage'), box = $('frame-box');
  const os = orientedSize(it);
  sizeStage(os.w, os.h);
  const layer = $('layer-before');
  layer.style.backgroundSize = stage.clientWidth + 'px ' + stage.clientHeight + 'px';
  layer.style.backgroundPosition = '0px 0px';
  placeFrameBox(it.out.crop, os);
  box.hidden = false;
  $('label-before').textContent = 'Drag the frame to choose what stays';
}

function placeFrameBox(cr, os) {
  const box = $('frame-box');
  box.style.left = (cr.x / os.w * 100) + '%';
  box.style.top = (cr.y / os.h * 100) + '%';
  box.style.width = (cr.width / os.w * 100) + '%';
  box.style.height = (cr.height / os.h * 100) + '%';
}

async function renderCompare() {
  $('lede').innerHTML = ledeText();
  const it = selectedItem();
  const stage = $('stage'), msg = $('stage-msg');
  const before = $('layer-before'), after = $('layer-after');
  renderPhotoCard(it);
  if (!it || !it.rec) {
    before.style.backgroundImage = ''; after.style.backgroundImage = '';
    msg.hidden = false; msg.classList.toggle('bath', !!it);
    if (it && it.latent) msg.style.setProperty('--latent', 'url("' + it.latent + '")'); else msg.style.removeProperty('--latent');
    clear(msg).appendChild(el('p', { text: it ? (S.isSample ? 'Developing ' : 'Reading ') + it.name + '…' : 'Nothing on the table yet. Drop photos anywhere on this page, or use the space at the top of the strip.' }));
    sizeStage(3, 2);
    stage.classList.add('msg');
    $('frame-toggle').hidden = true;
    $('stage-hint').textContent = '';
    return;
  }
  if (!it.decodeOk && !(it.out && it.out.lossless)) {
    before.style.backgroundImage = ''; after.style.backgroundImage = '';
    msg.hidden = false; msg.classList.remove('bath');
    // The stage says it short; the card beside it has the whole explanation.
    const why = cannotReason(it, true) || it.cannot || 'it cannot be shown here';
    clear(msg).appendChild(el('p', { text: it.name + ': ' + why + '.' }));
    stage.style.aspectRatio = '3 / 2';
    stage.style.width = '';
    stage.classList.add('msg');
    $('frame-toggle').hidden = true;
    $('stage-hint').textContent = '';
    $('label-before').textContent = 'Original'; $('label-after').textContent = '';
    return;
  }
  msg.hidden = true;
  stage.classList.remove('msg');
  const framing = S.framing && canFrame(it);
  stage.classList.toggle('framing', !!framing);
  $('frame-box').hidden = !framing;
  $('frame-toggle').hidden = !canFrame(it);
  $('frame-toggle').textContent = framing ? 'Done framing' : 'Choose what stays';
  $('frame-toggle').setAttribute('aria-pressed', String(framing));
  $('stage-hint').textContent = framing ? 'Drag the frame, or use the arrow keys, to choose what stays. The rest is cut away.' : 'Drag the line to compare. Hold the loupe over any part to see it closer.';
  const bu = it.decodeOk ? await beforeUrl(it) : null;
  if (it !== selectedItem()) return;
  before.style.backgroundImage = bu ? 'url("' + bu + '")' : '';
  after.style.backgroundImage = it.out ? 'url("' + it.out.url + '")' : (bu ? 'url("' + bu + '")' : '');
  stageLabel('label-before', it.out && it.out.crop ? 'Original, cut to shape ' : 'Original ', it.size);
  if (it.out) stageLabel('label-after', it.out.lossless ? 'Packed, same pixels ' : 'Packed ', it.out.size);
  else $('label-after').textContent = (it.status === 'working' || it.status === 'waiting' ? 'Packing…' : '');
  stage.style.setProperty('--split', S.split + '%');
  layoutStage();
}

// "Camera settings" becomes "camera settings" mid-sentence, but "GPS position" stays.
function lowerFirst(s) { return /^[A-Z][a-z]/.test(s) ? s[0].toLowerCase() + s.slice(1) : s; }

function photoFacts(it) {
  const dl = el('dl', { class: 'facts' });
  const add = (k, v) => { dl.append(el('dt', { text: k }), el('dd', { text: v })); };
  const r = it.rec;
  if (r.width) add('Pixels', r.width + ' × ' + r.height + (it.out ? '  →  ' + it.out.width + ' × ' + it.out.height : ''));
  if (it.out) {
    const fmtName = it.out.lossless ? 'unchanged (' + (r.kind === 'jpeg' ? 'JPEG' : r.kind.toUpperCase()) + ')' : it.out.format.toUpperCase() + (it.out.quality ? ', quality ' + Math.round(it.out.quality * 100) : '');
    add('Saved as', fmtName);
    const p = preset();
    if (p.maxBytes) add('Limit', (it.out.size <= p.maxBytes ? 'fits under ' : 'still over ') + fmt(p.maxBytes));
  } else if (r.quality) add('Saved at', 'quality ' + r.quality);
  if (it.date && r.exif && r.exif.dateTaken) add('Taken', TL.plainDate(r.exif.dateTaken));
  return dl;
}

function renderPhotoCard(it) {
  const card = clear($('photo-card'));
  if (!it || !it.rec) return;
  const r = it.rec;
  card.append(el('h3', { text: it.name }), el('p', { class: 'kind', text: r.label + (it.path !== it.name ? ' from ' + it.path.replace(/\/[^/]*$/, '/') : '') }));
  if (it.out && !it.exclude) {
    const w = el('div', { class: 'weigh' }, [el('span', { class: 'from', text: fmt(it.size) }), el('span', { class: 'arrow', text: '→' }), el('span', { class: 'to', text: fmt(it.out.size) })]);
    card.append(w);
    const saved = it.out.lossless
      ? (it.size - it.out.size > 0 ? fmt(it.size - it.out.size) + ' of hidden details removed, picture untouched' : 'Picture untouched')
      : pct(it.out.size, it.size) + '% lighter';
    card.append(el('p', { class: 'saved-line', text: saved }));
  } else if (it.exclude) {
    card.append(el('p', { class: 'saved-line', text: 'Left out of the pack.' }));
  }
  card.append(photoFacts(it));
  if (it.out && it.out.reason) card.append(el('p', { class: 'reason', text: it.out.reason }));
  if (it.out && it.out.crop) {
    const a = TL.ASPECTS.find(x => x.id === TL.aspectId(preset().aspect));
    card.append(el('p', { class: 'reason', text: 'Cut to ' + (a ? a.label.split(',')[0] : 'shape') + (it.focus ? ', framed where you put it.' : ', framed on the part with the most detail.') }));
  }
  const probs = r.problems.filter(p => p.level !== 'stop' || !it.out);
  probs.forEach(p => card.append(el('p', { class: 'problem' + (p.level === 'warn' ? ' warn' : p.level === 'info' ? ' info' : ''), text: p.text })));
  if (it.cannot && !probs.some(p => p.text === it.cannot)) card.append(el('p', { class: 'problem', text: it.cannot }));
  if (it.out && it.out.verify && !it.out.verify.ok) card.append(el('p', { class: 'problem', text: 'Not packed: reading the copy back found ' + it.out.verify.left.map(h => lowerFirst(h.label)).join(', ') + ' still inside, which you chose to remove.' }));
  const notes = (it.out ? it.out.notes || [] : []).concat(r.notes);
  notes.forEach(n => card.append(el('p', { class: 'problem info', text: n })));

  // Hidden inside
  const by = TL.hiddenByGroup(r);
  const groups = TL.GROUPS.filter(g => by[g.id] && by[g.id].length);
  const hb = el('div', { class: 'card-block' });
  if (groups.length) {
    hb.append(el('h4', { text: 'Hidden inside' }));
    const ul = el('ul', { class: 'carries' });
    groups.forEach(g => {
      const kept = g.canKeep && S.policy[g.id];
      ul.append(el('li', { class: kept ? 'kept' : '', text: g.short + ': ' + by[g.id].map(h => lowerFirst(h.label)).slice(0, 3).join(', ') + (by[g.id].length > 3 ? ' and more' : '') + (kept ? ' (kept)' : '') }));
    });
    hb.append(ul, el('button', { class: 'btn-quiet', type: 'button', text: 'See every hidden detail', onclick: () => showView('hidden') }));
  } else {
    hb.append(el('h4', { text: 'Hidden inside' }), el('p', { class: 'bop-none', text: 'Nothing: no location, names or device details.' }));
  }
  card.append(hb);

  // This photo's own settings
  if (it.rec && !stopProblem(it) && it.decodeOk) {
    const ctl = el('div', { class: 'card-block' });
    ctl.append(el('h4', { text: 'Just this photo' }));
    const lossy = it.out && !it.out.lossless && it.out.format !== 'png';
    if (lossy) {
      const p = preset();
      const qv = Math.round((it.override.quality || p.quality || 0.85) * 100);
      const out = el('span', { text: qv + (it.override.quality ? '' : ' (preset)') });
      const range = el('input', { type: 'range', min: '40', max: '100', step: '1', value: String(qv), 'aria-label': 'Quality for this photo' });
      range.addEventListener('input', () => { out.textContent = range.value; });
      range.addEventListener('change', () => { it.override.quality = parseInt(range.value, 10) / 100; runOne(it); });
      ctl.append(el('div', { class: 'q-row' }, [el('span', { text: 'Quality' }), out, range]));
      if (p.maxBytes) ctl.append(el('p', { class: 'reason', text: 'With a size limit, this is the highest quality tried; it goes lower only as far as needed.' }));
    }
    const row = el('div', { class: 'card-row' });
    if (!(it.out && it.out.lossless)) {
      row.append(
        el('button', { class: 'btn-line', type: 'button', text: 'Turn left', onclick: () => { it.override.rotate = (it.override.rotate + 270) % 360; it.focus = null; runOne(it); } }),
        el('button', { class: 'btn-line', type: 'button', text: 'Turn right', onclick: () => { it.override.rotate = (it.override.rotate + 90) % 360; it.focus = null; runOne(it); } })
      );
    }
    const cb = el('input', { type: 'checkbox', id: 'leave-out' });
    cb.checked = it.exclude;
    cb.addEventListener('change', () => { it.exclude = cb.checked; renderAll(); });
    row.append(el('label', { class: 'btn-quiet', for: 'leave-out' }, [cb, ' Leave out of the pack']));
    ctl.append(row);
    if (it.out && !it.exclude) {
      const row2 = el('div', { class: 'card-row' });
      row2.append(el('button', { class: 'btn-quiet', type: 'button', text: 'Download just this one', onclick: () => downloadOne(it) }));
      if (S.support.clipboard) row2.append(el('button', { class: 'btn-quiet', type: 'button', text: 'Copy it', onclick: e => copyOne(it, e.target) }));
      ctl.append(row2);
    }
    card.append(ctl);
  }
}

function downloadOne(it) {
  const sum = packList();
  const i = sum.items.indexOf(it);
  download(it.out.blob, i >= 0 ? sum.names[i].file : it.name);
}

async function copyOne(it, btn) {
  try {
    let blob = it.out.blob;
    if (blob.type !== 'image/png') {
      const bmp = await createImageBitmap(blob);
      const c = makeCanvas(bmp.width, bmp.height);
      c.getContext('2d').drawImage(bmp, 0, 0);
      blob = await canvasToBlob(c, 'image/png');
      freeCanvas(c);
    }
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    btn.textContent = 'Copied: paste it into a message';
  } catch (e) {
    btn.textContent = 'This browser blocked copying here';
  }
}

// ----- Contact sheet -----

function renderSheet() {
  $('clear-table').textContent = !S.files.length && S.cleared ? 'Put ' + (S.cleared.files.length === 1 ? 'it' : 'them') + ' back' : 'Clear the table';
  $('clear-table').hidden = !S.files.length && !S.cleared;
  const ol = clear($('sheet'));
  const recs = batchRecords();
  const sum = packSummary();
  const cannot = S.files.filter(f => f.rec && (stopProblem(f) || f.status === 'cannot'));
  $('sheet-sub').textContent = S.files.length
    ? plural(S.files.length, 'file') + ', ' + fmt(recs.reduce((s, r) => s + r.size, 0)) + '. ' + (sum.items.length ? plural(sum.items.length, 'photo') + ' ready to pack, ' + fmt(sum.after) + ' in all. ' : '') + (cannot.length ? words(cannot.length).replace(/^./, c => c.toUpperCase()) + ' need' + (cannot.length === 1 ? 's' : '') + ' you: ' + cannot.map(f => f.name).join(', ') + '.' : '')
    : 'Nothing on the table yet.';
  const order = S.files.slice();
  const rank = it => (stopProblem(it) ? 0 : it.status === 'cannot' ? 1 : it.rec && it.rec.problems.some(p => p.level === 'warn') ? 2 : it.rec && it.rec.location ? 3 : 4);
  if (S.sort === 'problems') order.sort((a, b) => rank(a) - rank(b) || a.order - b.order);
  else if (S.sort === 'size') order.sort((a, b) => b.size - a.size);
  else if (S.sort === 'name') order.sort((a, b) => a.name.localeCompare(b.name));
  else if (S.sort === 'taken') order.sort((a, b) => (a.date || '9').localeCompare(b.date || '9') || a.order - b.order);
  order.forEach(it => {
    const li = frameNode(it, S.files.indexOf(it), true);
    ol.appendChild(li);
  });
  renderAlike();
}

function renderAlike() {
  const box = clear($('alike'));
  const groups = S.alike.filter(g => g.ids.every(id => itemById(id)));
  box.hidden = !groups.length;
  if (!groups.length) return;
  const extra = groups.reduce((n, g) => n + g.ids.length - 1, 0);
  const allOut = groups.every(g => g.ids.every(id => id === g.best || itemById(id).exclude));
  const shots = groups.reduce((n, g) => n + g.ids.length, 0);
  box.append(el('h3', { text: groups.length === 1 ? (shots === 2 ? 'Two shots of the same moment' : plural(shots, 'shot') + ' of the same moment') : plural(groups.length, 'set') + ' of near-identical shots' }));
  groups.forEach(g => {
    const row = el('div', { class: 'alike-row' });
    g.ids.forEach(id => {
      const it = itemById(id);
      const best = id === g.best;
      row.append(el('button', { type: 'button', class: 'alike-shot' + (best ? ' best' : '') + (it.exclude ? ' out' : ''), 'aria-label': it.name + (best ? ', the sharpest' : ', less sharp') + (it.exclude ? ', left out' : ''), onclick: () => { selectItem(id); showView('compare'); } }, [
        el('img', { src: it.thumbUrl || '', alt: '' }),
        el('span', { class: 'alike-name', text: it.name }),
        el('span', { class: 'alike-tag', text: best ? 'sharpest' : (it.exclude ? 'left out' : 'less sharp') })
      ]));
    });
    box.append(row);
  });
  const act = el('button', { class: 'btn-line', type: 'button', text: allOut ? 'Put them back in' : 'Leave out the ' + (extra === 1 ? 'less sharp one' : extra + ' less sharp ones'), onclick: () => {
    groups.forEach(g => g.ids.forEach(id => { if (id !== g.best) itemById(id).exclude = !allOut; }));
    renderAll();
  } });
  box.append(el('p', { class: 'reason', text: 'Found by comparing a tiny copy of each photo; sharpness is measured on the edges at 1024 pixels across. Nothing is left out until you say so.' }), act);
}

// ----- Hidden details -----

function placesSvg(places) {
  const svg = $('places-svg');
  const W = 320, H = 112, x0 = 26, x1 = 298, base = 72;
  const lg = d => Math.log10(Math.max(10, d));
  const lo = 1, hi = Math.max(3, Math.ceil(lg(Math.max.apply(null, places.map(p => p.fromFirst).concat([1000])))));
  const X = d => x0 + (lg(d) - lo) / (hi - lo) * (x1 - x0);
  let s = '<line x1="' + x0 + '" y1="' + base + '" x2="' + x1 + '" y2="' + base + '" stroke="#15202a" stroke-width="1.2"/>';
  for (let e = lo; e <= hi; e++) {
    const x = X(Math.pow(10, e));
    const lab = e < 3 ? Math.pow(10, e) + ' m' : Math.pow(10, e - 3) + ' km';
    s += '<line x1="' + x.toFixed(1) + '" y1="' + (base - 4) + '" x2="' + x.toFixed(1) + '" y2="' + (base + 4) + '" stroke="#15202a"/>';
    s += '<text x="' + x.toFixed(1) + '" y="' + (base + 20) + '" text-anchor="middle">' + lab + '</text>';
  }
  const placed = [];
  places.forEach((p, i) => {
    const x = i === 0 ? x0 : X(p.fromFirst);
    const r = 5 + Math.sqrt(p.count) * 4;
    let y = base - r - 1;
    while (placed.some(q => Math.abs(q.x - x) < q.r + r && Math.abs(q.y - y) < q.r + r)) y -= 2 * r + 2;
    placed.push({ x, y, r });
    s += '<circle cx="' + x.toFixed(1) + '" cy="' + y + '" r="' + r.toFixed(1) + '" fill="' + (i === 0 ? '#c41e3a' : 'rgba(196,30,58,0.55)') + '" stroke="#fff" stroke-width="1.5"/>';
    s += '<text x="' + x.toFixed(1) + '" y="' + (y - r - 4) + '" text-anchor="middle">' + p.count + '</text>';
  });

  svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
  svg.innerHTML = s;
}

function distanceText(m) { return m < 1000 ? Math.round(m / 10) * 10 + ' m' : (m < 10000 ? (m / 1000).toFixed(1) : Math.round(m / 1000)) + ' km'; }

function renderHidden() {
  const recs = batchRecords();
  const b = TL.batchSummary(recs);
  const sumN = $('hidden-sum');
  const lines = [];
  if (!recs.length) lines.push('Nothing on the table yet.');
  else {
    if (b.withLocation) {
      const pl = b.places;
      let t = '<b>' + b.withLocation + ' of ' + recs.length + '</b> say where they were taken';
      if (pl.length) {
        const first = pl[0];
        t += ': ' + (first.count > 1 ? first.count + ' within ' + Math.max(5, first.spread) + ' m of one spot' : 'one spot');
        pl.slice(1).forEach(p => { t += ', ' + (p.count > 1 ? p.count : 'one') + ' ' + distanceText(p.fromFirst) + ' away'; });
      }
      lines.push(t + '.');
    } else lines.push('None of them carries a GPS position.');
    b.serials.forEach(s => { if (s.files.length > 1) lines.push(words(s.files.length).replace(/^./, c => c.toUpperCase()) + ' carry the same camera serial number (' + s.serial + '), which ties them to one camera.'); });
    const tagged = recs.filter(r => r.hidden.some(h => h.key === 'tagged' || h.key === 'owner' || h.key === 'artist' || h.key === 'creator'));
    if (tagged.length) lines.push(words(tagged.length).replace(/^./, c => c.toUpperCase()) + (tagged.length === 1 ? ' carries' : ' carry') + ' people\u2019s names: an author, the camera\u2019s owner or people tagged in ' + (tagged.length === 1 ? 'it' : 'them') + '.');
    if (b.thumbMismatch) lines.push(words(b.thumbMismatch).replace(/^./, c => c.toUpperCase()) + ' still carr' + (b.thumbMismatch === 1 ? 'ies' : 'y') + ' a preview from before it was cropped.');
    const vids = recs.filter(r => r.trailing && r.trailing.kind === 'video');
    if (vids.length) lines.push(words(vids.length).replace(/^./, c => c.toUpperCase()) + ' hide' + (vids.length === 1 ? 's' : '') + ' a video clip.');
    lines.push('Everything below is removed from the packed copies unless you keep it.');
  }
  sumN.innerHTML = lines.join(' ');
  const fig = $('places');
  if (b.places.length) {
    fig.hidden = false;
    placesSvg(b.places);
    $('places-cap').textContent = 'Each circle is a place where photos were taken, set out by its distance from the busiest one (the circle on the left; distances on a log scale). The number above it is how many photos.';
  } else fig.hidden = true;

  const pol = clear($('policy'));
  TL.GROUPS.forEach(g => {
    const count = recs.filter(r => r.hidden.some(h => h.group === g.id)).length;
    const why = {
      where: 'GPS position to a few metres, height, the direction the camera faced, place names.',
      people: 'Author and copyright lines, people tagged by name, contact details.',
      serials: 'Camera and lens serial numbers, the owner’s name set in the camera, IDs that link edits to originals.',
      device: 'Make and model, lens, software, exposure settings.',
      when: 'The date and time it was taken, to the second.',
      pictures: 'Small previews (sometimes from before a crop), video clips of motion photos, depth maps.',
      extra: 'Edit history, captions, comments, image generator prompts, maker notes.'
    }[g.id];
    const row = el('div', { class: 'policy-row' }, [
      el('span', { class: 'g-name', text: g.label }),
      el('span', { class: 'g-count ' + (count ? 'some' : 'none'), text: count ? count + ' of ' + recs.length : 'none' }),
      el('span', { class: 'g-why', text: why })
    ]);
    if (g.canKeep) {
      const sw = el('span', { class: 'switch', role: 'group', 'aria-label': g.label });
      const mk = (keep, text) => el('button', { type: 'button', 'aria-pressed': String(!!S.policy[g.id] === keep), text, onclick: () => { if (!!S.policy[g.id] === keep) return; S.policy[g.id] = keep; saveSettingsLocally(); scheduleRun(0); renderHidden(); } });
      sw.append(mk(false, 'Remove'), mk(true, 'Keep'));
      row.append(sw);
    } else row.append(el('span', { class: 'always', text: 'Always removed' }));
    pol.append(row);
  });
  renderBackOfPrint();
}

function renderBackOfPrint() {
  const box = clear($('back-of-print'));
  const it = selectedItem();
  if (!it || !it.rec) return;
  const sel = el('select', { 'aria-label': 'Photo to look at' });
  S.files.forEach(f => { const o = el('option', { value: f.id, text: f.name + (f.rec && f.rec.hidden.length ? ' (' + f.rec.hidden.length + ')' : '') }); if (f.id === it.id) o.selected = true; sel.append(o); });
  sel.addEventListener('change', () => selectItem(parseInt(sel.value, 10)));
  box.append(el('div', { class: 'bop-head' }, [el('h3', { class: 'view-title', text: 'Inside one photo' }), sel]));
  const list = el('div', { class: 'bop-list' });
  const by = TL.hiddenByGroup(it.rec);
  let any = false;
  TL.GROUPS.forEach(g => {
    const items = by[g.id];
    if (!items || !items.length) return;
    any = true;
    const kept = g.canKeep && S.policy[g.id];
    const dl = el('dl');
    items.forEach(h => dl.append(el('dt', { text: h.label }), el('dd', {}, [h.value, h.why ? el('small', { text: h.why }) : null])));
    list.append(el('section', { class: 'bop-group' }, [el('h4', {}, [g.label, el('small', { text: kept ? 'kept' : 'removed' })]), dl]));
  });
  if (any && window.innerWidth < 861) {
    // On a phone the long list folds away behind its count.
    const all = el('details', { class: 'bop-all' }, [el('summary', { text: 'See all ' + it.rec.hidden.length + ' in ' + it.name })]);
    while (list.firstChild) all.append(list.firstChild);
    list.append(all);
  }
  if (!any) list.append(el('p', { class: 'bop-none', text: stopProblem(it) ? stopProblem(it).text : 'Nothing hidden in this file.' }));
  box.append(list);
  const ex = it.rec.exif;
  if (ex && ex.thumbnail && it.source) {
    const tu = URL.createObjectURL(it.source.slice(ex.thumbnail.offset, ex.thumbnail.offset + ex.thumbnail.length, 'image/jpeg'));
    const fig = el('div', {}, [
      el('div', { class: 'preview-pair' }, [
        el('figure', {}, [el('img', { src: it.thumbUrl || '', alt: 'The photo as it looks' }), el('figcaption', { text: 'The photo' })]),
        el('figure', {}, [el('img', { src: tu, alt: 'The small preview stored inside the file' }), el('figcaption', { text: 'The preview hidden inside it' })])
      ]),
      it.rec.thumbMismatch ? el('p', { class: 'preview-note', text: 'These do not match: the preview was saved before the photo was cropped, so it still shows the part that was cut away.' }) : el('p', { class: 'reason', text: 'A small copy kept for quick previews. It is removed from the packed copy.' })
    ]);
    box.append(fig);
  }
}

// ----- Out tray -----

function renderPresets() {
  const box = clear($('presets'));
  const sum = packSummary();
  TL.PRESETS.forEach(p => {
    const input = el('input', { type: 'radio', name: 'preset', value: p.id });
    input.checked = S.preset === p.id;
    input.addEventListener('change', () => setPreset(p.id));
    const est = S.preset === p.id && sum.items.length && !S.files.some(f => f.status === 'working' || f.status === 'waiting') ? fmt(sum.after) + ' in all' : '';
    box.append(el('label', { class: 'preset' }, [input, el('b', { text: p.label }), el('span', { class: 'p-est', text: est }), el('span', { class: 'p-note', text: p.note })]));
  });
}

function setPreset(id) {
  S.preset = id;
  S.custom = {};
  saveSettingsLocally();
  syncAdjust();
  scheduleRun(0);
  renderBar();
  if (S.view === 'tray') renderTray();
}

function syncAdjust() {
  const base = TL.resolvePreset(S.preset, {});
  const p = preset();
  $('c-long').value = p.longEdge !== undefined ? p.longEdge : (p.width || 0);
  $('c-long').placeholder = String(base.longEdge || base.width || 0);
  $('c-quality').value = Math.round((p.quality || 0.85) * 100);
  $('c-q-out').textContent = Math.round((p.quality || 0.85) * 100) + (S.custom.quality ? '' : ' (preset)');
  $('c-limit').value = p.limitMB || 0;
  $('c-format').value = p.format === 'keep' ? 'jpeg' : p.format;
  const sel = $('c-aspect');
  if (!sel.options.length) TL.ASPECTS.forEach(a => sel.append(el('option', { value: a.id, text: a.label })));
  sel.value = TL.aspectId(p.aspect);
  const lossless = !!base.lossless;
  ['c-long', 'c-quality', 'c-limit', 'c-format', 'c-aspect'].forEach(id => { $(id).disabled = lossless; });
}

function renderNames() {
  // Never rewrite the pattern while it is being typed in.
  if (document.activeElement !== $('n-pattern')) $('n-pattern').value = S.naming.pattern;
  $('n-order').value = S.naming.order;
  $('n-lower').checked = !!S.naming.lower;
  $('n-hyphen').checked = S.naming.spaces === 'hyphen';
  renderNameList();
}

function renderNameList() {
  const list = clear($('name-list'));
  const sum = packList();
  if (sum.unknown.length) list.append(el('li', { class: 'name-warn', text: 'Not a part this tool knows, so it is left out: ' + sum.unknown.join(' ') + '. Use the buttons above.' }));
  sum.items.forEach((it, i) => list.append(el('li', {}, [el('span', { class: 'old', text: it.name }), el('span', { class: 'arrow', text: '→' }), el('span', { class: 'new', text: sum.names[i].file })])));
  // A phone's own file names often carry the date and time: say so when the date is being removed.
  if (!S.policy.when && /\{name\}/.test(S.naming.pattern || '{name}') && sum.names.some(n => /(19|20)\d\d[-_]?[01]\d[-_]?[0-3]\d[-_ ]?[0-2]\d[-_.]?[0-5]\d/.test(n.base))) {
    list.prepend(el('li', { class: 'name-warn', text: 'Some names still show when the photo was taken (from the phone\u2019s own file name). To hide it, use a pattern such as photo {n}.' }));
  }
}

function emailNote(after) {
  if (after <= TL.EMAIL_MB * 1e6) return 'Small enough to attach to one email.';
  return 'Too big for one email: most services stop at 20 to 25 MB and sending adds about a third. Choose to shrink or split it under \u201CIf the whole pack is too big\u201D, or send it as a link.';
}

function wholeLines(sum) {
  const mb = S.whole.mb, limit = mb * 1e6;
  const total = sum.after + sum.items.length * TL.ZIP_ENTRY_BYTES;
  if (S.whole.mode === 'shrink') {
    if (S.wholeFit && !S.wholeFit.fits) return [S.wholeFit.reason + ' Try splitting it instead.'];
    return [total <= limit ? 'Fits in one go: ' + fmt(total) + ' of ' + mb + ' MB.' : 'Fitting it into ' + mb + ' MB\u2026'];
  }
  if (S.whole.mode === 'split') {
    const parts = TL.splitParts(sum.items.map(it => it.out.size), limit);
    const over = parts.filter(p => p.over).length;
    return [(parts.length === 1 ? 'One zip of ' + fmt(parts[0].bytes) + ', under ' + mb + ' MB.' : plural(parts.length, 'zip') + ', one per email: ' + parts.map(p => fmt(p.bytes)).join(', ') + '.') + (over ? ' ' + plural(over, 'photo') + ' alone ' + (over === 1 ? 'is' : 'are') + ' over ' + mb + ' MB; shrink ' + (over === 1 ? 'it' : 'them') + ' first.' : '')];
  }
  return [emailNote(sum.after)];
}

function renderWhole() {
  document.querySelectorAll('input[name="whole"]').forEach(r => { r.checked = r.value === S.whole.mode; });
  $('w-mb').value = S.whole.mb;
  $('whole-note').textContent = {
    none: 'Each photo is packed on its own terms; the zip is as big as they come to.',
    shrink: 'Photos that can shrink share the room, in proportion to their size; the result is one zip under the limit.',
    split: 'Nothing is shrunk further; the photos are shared out into zips that each fit one email or upload.'
  }[S.whole.mode] + ' 14 MB is what reliably fits one email.';
}

function renderTray() {
  renderPresets();
  renderWhole();
  syncAdjust();
  renderNames();
  const slip = clear($('slip'));
  const sum = packSummary();
  const working = S.files.some(f => f.status === 'working' || f.status === 'waiting');
  const left = S.files.filter(f => f.rec && !packable(f));
  slip.append(el('h3', { text: working ? 'Packing…' : plural(sum.items.length, 'photo') + ' ready' }));
  if (sum.items.length) {
    slip.append(el('p', { class: 'big' }, [fmt(sum.after), el('small', { text: '  from ' + fmt(sum.before) })]));
    const max = Math.max(sum.before, 1);
    const bar = (cls, label, v) => el('div', { class: 'w-row ' + cls }, [el('span', { text: label }), el('span', { class: 'w-bar', role: 'img', 'aria-label': label + ' ' + fmt(v) }, [el('i', { style: 'width:' + Math.max(0.6, v / max * 100).toFixed(1) + '%' })]), el('span', { class: 'w-val', text: fmt(v) })]);
    slip.append(el('div', { class: 'weights' }, [bar('w-before', 'As they are', sum.before), bar('w-after', 'Packed', sum.after)]));
  }
  const ul = el('ul');
  const p = preset();
  if (sum.items.length) wholeLines(sum).forEach(t => ul.append(el('li', { text: t })));
  if (p.maxBytes) {
    const over = sum.items.filter(it => it.out.size > p.maxBytes);
    ul.append(el('li', { text: over.length ? over.length + ' still over ' + fmt(p.maxBytes) + ': ' + over.map(i => i.name).join(', ') : 'Every photo is under ' + fmt(p.maxBytes) + '.' }));
  }
  if (sum.items.length) ul.append(el('li', { text: sum.checked === sum.items.length ? 'Every packed copy was read back: none carries what you chose to remove.' : (sum.items.length - sum.checked) + ' packed cop' + (sum.items.length - sum.checked === 1 ? 'y still carries' : 'ies still carry') + ' hidden details; see Compare.' }));
  left.forEach(f => ul.append(el('li', { text: f.name + ': ' + (f.exclude ? 'left out by you.' : (cannotReason(f, true) || f.cannot || 'not packed') + '.') })));
  slip.append(ul);
  $('pack-zip').disabled = !sum.items.length || working;
  $('pack-each').disabled = !sum.items.length || working;
  const nParts = S.whole.mode === 'split' && sum.items.length ? TL.splitParts(sum.items.map(it => it.out.size), S.whole.mb * 1e6).length : 1;
  $('pack-zip').textContent = working ? 'Packing…' : 'Pack ' + plural(sum.items.length, 'photo') + (nParts > 1 ? ' into ' + nParts + ' zips' : ' as one zip');
  renderDone(false);
}

function renderDone(fresh) {
  const box = $('done');
  const lp = S.lastPack;
  if (!lp) { box.hidden = true; return; }
  clear(box);
  box.hidden = false;
  box.classList.toggle('fresh', !!fresh);
  const tick = '<svg class="tick" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12.5l5 5L20 6"/></svg>';
  const h = el('h3');
  h.innerHTML = tick;
  h.append(lp.kind === 'zip' ? (lp.zips && lp.zips.length > 1 ? 'Packed into ' + lp.zips.length + ' zips' : 'Packed: ' + lp.name) : 'Downloaded ' + plural(lp.count, 'photo') + ' one by one');
  box.append(h);
  const many = lp.zips && lp.zips.length > 1;
  if (many) {
    // Links too, in case the browser held back the second and later downloads.
    box.append(el('ul', {}, lp.zips.map(z => el('li', {}, [el('a', { href: z.url || (z.url = URL.createObjectURL(z.blob)), download: z.name, text: z.name }), ': ' + plural(z.count, 'photo') + ', ' + fmt(z.size) + (z.over ? ' (over the limit on its own)' : '')]))));
  }
  box.append(
    el('p', { text: plural(lp.count, 'photo') + ', ' + fmt(lp.after) + ' in all (from ' + fmt(lp.before) + ')' + (lp.kind === 'zip' ? (many ? ', in ' + lp.zips.length + ' zips' : ', in a zip of ' + fmt(lp.size)) : '') + '. ' + (lp.checked === lp.count ? 'Each one was read back before packing: nothing you chose to remove is left.' : '') }),
    el('p', { text: lp.kind === 'zip' ? (many ? 'Attach one zip to each email, in order. They are in your Downloads folder; if your browser asked whether to allow several downloads, allow it, or use the links above.' : 'Attach the zip to an email as it is, or open it (double-click) to upload the photos one at a time. It is in your Downloads folder.') : 'They are in your Downloads folder, named as listed on the left. If your browser asked whether to allow several downloads, allow it.' }));
  if (fresh) { showView('tray'); box.focus({ preventScroll: false }); }
}

function renderBar() {
  // The headline and the line of prints keep up with each photo as it is packed.
  renderStar();
  renderDryline();
  const sel = $('bar-preset');
  if (!sel.options.length) TL.PRESETS.forEach(p => sel.append(el('option', { value: p.id, text: p.label })));
  sel.value = S.preset;
  const sum = packSummary();
  const n = $('tray-sum');
  const working = S.files.some(f => f.status === 'working' || f.status === 'waiting');
  const left = S.files.filter(f => f.rec && !packable(f) && !f.exclude).length;
  clear(n);
  const reading = S.files.filter(f => !f.rec).length;
  if (!S.files.length) n.append('Nothing to pack yet.');
  else if (reading) n.append((S.isSample ? 'Developing the sample: ' : 'Reading your photos: ') + (S.files.length - reading) + ' of ' + S.files.length + ' ready…');
  else if (sum.items.length) {
    n.append(el('b', { text: plural(sum.items.length, 'photo') }), ': ' + fmt(sum.before) + ' → ', el('span', { class: 'to', text: fmt(sum.after) }));
    if (working) n.append(' so far…');
    if (left && !working) n.append(' · ' + left + ' can’t be packed here');
    if (S.whole.mode === 'split' && !working) {
      const parts = TL.splitParts(sum.items.map(it => it.out.size), S.whole.mb * 1e6).length;
      if (parts > 1) n.append(' · in ' + parts + ' zips');
    }
  } else n.append(working ? 'Packing…' : 'Nothing that can be packed.');
  const b = $('bar-pack');
  b.disabled = !sum.items.length || working;
  b.disabled = b.disabled || reading > 0;
  b.textContent = working || reading ? 'Packing…' : sum.items.length ? 'Pack ' + plural(sum.items.length, 'photo') : 'Nothing to pack';
}

function renderTabs() {
  const recs = batchRecords();
  $('tab-sheet-n').textContent = S.files.length ? String(S.files.length) : '';
  const carrying = recs.filter(r => r.hidden.some(h => !(TL.GROUPS.find(g => g.id === h.group).canKeep && S.policy[h.group]))).length;
  const hn = $('tab-hidden-n');
  hn.textContent = carrying ? String(carrying) : '';
  hn.className = 'tab-n' + (recs.some(r => r.location) ? ' alert' : '');
  const sum = packSummary();
  $('tab-tray-n').textContent = sum.items.length && !S.files.some(f => f.status === 'working' || f.status === 'waiting') ? fmt(sum.after) : '';
}

function showView(v) {
  if (v !== S.view) $('desk').scrollTop = 0;
  S.view = v;
  document.querySelectorAll('.views [role="tab"]').forEach(t => {
    const on = t.getAttribute('data-view') === v;
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll('.view').forEach(p => {
    const on = p.id === 'view-' + v;
    if (on && p.hidden) {
      p.hidden = false;
      p.classList.remove('entering');
      void p.offsetWidth;
      p.classList.add('entering');
    } else if (!on) p.hidden = true;
  });
  if (v === 'sheet') renderSheet();
  if (v === 'hidden') renderHidden();
  if (v === 'tray') renderTray();
  if (v === 'compare') renderCompare();
}

function selectItem(id) {
  S.selected = id;
  document.querySelectorAll('#frames .frame-btn').forEach(b => b.setAttribute('aria-pressed', String(parseInt(b.getAttribute('data-id'), 10) === id)));
  renderCompare();
  if (S.view === 'hidden') renderBackOfPrint();
}
