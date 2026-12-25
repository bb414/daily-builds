// ---------------------------------------------------------------- The pages: what came in
const ICONS = {
  left: '<svg viewBox="0 0 16 16"><path d="M10 3 5 8l5 5"/></svg>',
  right: '<svg viewBox="0 0 16 16"><path d="m6 3 5 5-5 5"/></svg>',
  turn: '<svg viewBox="0 0 16 16"><path d="M12.5 5.5A5 5 0 1 0 13 9"/><path d="M13 2.5v3.3H9.7"/></svg>',
  out: '<svg viewBox="0 0 16 16"><path d="m4 4 8 8M12 4l-8 8"/></svg>',
  back: '<svg viewBox="0 0 16 16"><path d="M3 8h10M8 3v10"/></svg>',
};

function renderPages(soft) {
  renderFiles();
  renderFound();
  renderStrip(soft);
  const real = S.pages.filter((p) => p.kind !== 'blank');
  $('#pagesSub').textContent = S.files.length
    ? M.describePages(S.pages) + ' from ' + (S.files.length === 1 ? 'one file' : S.files.length + ' files') + '.'
    : 'Nothing laid out yet.';
  void real;
}

function renderFiles() {
  const ul = $('#files');
  ul.textContent = '';
  S.files.forEach((rec, i) => {
    const meta = rec.kind === 'image'
      ? 'photo, ' + fmtBytes(rec.size)
      : M.plural(rec.pages.length, 'page') + ', ' + fmtBytes(rec.size) + (rec.raster ? ', printed from pictures' : '');
    const li = el('li', { class: rec.notes.some((n) => n.bad) ? 'bad' : '' }, [
      el('div', { class: 'fname', text: rec.name }),
      el('div', { class: 'fmeta', text: meta + (rec.isSample ? ', sample' : '') }),
    ]);
    rec.notes.forEach((n) => li.appendChild(el('p', { class: 'fnote' + (n.bad ? ' bad' : ''), text: n.text })));
    if (!rec.isSample) {
      li.appendChild(el('button', { type: 'button', class: 'remove', text: 'Take this file out', onclick: () => removeFile(i) }));
    }
    ul.appendChild(li);
  });
  if (S.files.length > 1) {
    // several files: one job, or one each
    const choose = (together) => { S.together = together; S.made = null; refresh(false); status(together ? 'The files are laid out together, one after another.' : 'Each file is laid out on its own; the print files are saved in a zip.'); };
    const group = el('div', { class: 'together', role: 'radiogroup', 'aria-label': 'Several files' }, [
      el('label', { class: 'check' }, [el('input', { type: 'radio', name: 'together', checked: S.together ? true : null, onchange: () => choose(true) }), el('span', { text: 'Together, as one job, in this order' })]),
      el('label', { class: 'check' }, [el('input', { type: 'radio', name: 'together', checked: S.together ? null : true, onchange: () => choose(false) }), el('span', { text: 'Each file on its own (a print file each, saved in a zip)' })]),
    ]);
    ul.appendChild(el('li', { class: 'choice' }, [el('div', { class: 'fname', text: 'Several files' }), group]));
    if (S.each) {
      S.each.forEach((e) => ul.appendChild(el('li', null, [el('div', { class: 'fname', text: e.name }), el('div', { class: 'fmeta', text: e.plan.headline })])));
    }
  }
  S.rejected.forEach((r, i) => {
    const li = el('li', { class: 'bad' }, [
      el('div', { class: 'fname', text: r.name }),
      el('div', { class: 'fmeta', text: 'not used' + (r.size ? ', ' + fmtBytes(r.size) : '') }),
      el('p', { class: 'fnote bad', text: r.why }),
    ]);
    if (r.needsPassword) {
      const input = el('input', { type: 'password', 'aria-label': 'Password for ' + r.name, autocomplete: 'off', style: 'border:1.5px solid #0f1317;padding:8px 10px;min-height:40px;margin:6px 6px 0 0' });
      const go = el('button', { type: 'button', class: 'quiet', text: 'Open it', onclick: async () => {
        const rec = await readPdfFile(r.name, r.bytes, input.value);
        if (rec.rejected) { r.why = rec.why; renderFiles(); return; }
        S.rejected.splice(i, 1);
        if (S.sample) { S.files = []; S.sample = false; }
        S.files.push(rec); queueFacts(rec); refresh(false);
      } });
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
      li.appendChild(el('div', null, [input, go]));
    }
    li.appendChild(el('button', { type: 'button', class: 'remove', text: 'Dismiss', onclick: () => { S.rejected.splice(i, 1); renderFiles(); } }));
    ul.appendChild(li);
  });
}

function removeFile(i) {
  S.files.splice(i, 1);
  // page ids carry the file's position, so the page order starts afresh
  S.order = null; S.turns = {}; S.leftOut = [];
  Object.keys(renderCache).forEach(() => {});
  if (!S.files.length) { loadSample(S.job); return; }
  refresh(false);
}

function pageLink(n) {
  return el('button', { type: 'button', class: 'pg', text: String(n), onclick: () => showPage(n - 1) });
}
function withPageLinks(text, pages) {
  // turn "page 9" or "pages 4 and 7" into buttons that find the page in the strip
  const frag = document.createDocumentFragment();
  if (!pages || !pages.length) { frag.appendChild(document.createTextNode(text)); return frag; }
  const re = /\b(\d{1,4})\b/g;
  let last = 0; let m;
  const wanted = new Set(pages.map(String));
  while ((m = re.exec(text))) {
    const before = text.slice(Math.max(0, m.index - 7), m.index).toLowerCase();
    if (!wanted.has(m[1]) || !/(page|pages|, |and )\s*$/.test(before)) continue;
    frag.appendChild(document.createTextNode(text.slice(last, m.index)));
    frag.appendChild(pageLink(Number(m[1])));
    last = m.index + m[1].length;
  }
  frag.appendChild(document.createTextNode(text.slice(last)));
  return frag;
}

function renderFound() {
  const ul = $('#found');
  ul.textContent = '';
  const plan = S.plan;
  const items = [];
  if (plan) plan.warnings.forEach((w) => items.push({ cls: w.level, text: w.text, pages: w.pages }));
  S.baseDecisions.forEach((d) => items.push({ cls: 'decided', text: d.text }));
  if (plan) plan.decisions.forEach((d) => items.push({ cls: 'decided', text: d.text, pages: d.pages }));
  items.forEach((it, i) => {
    const li = el('li', { class: it.cls, style: '--i:' + i });
    if (it.cls === 'fix' || it.cls === 'look') li.appendChild(el('span', { class: 'sr-only', text: it.cls === 'fix' ? 'Needs fixing: ' : 'Worth a look: ', style: 'position:absolute;left:-9999px' }));
    li.appendChild(withPageLinks(it.text, it.pages));
    ul.appendChild(li);
  });
}

function showPage(index) {
  const item = $$('#strip .pg-item')[index];
  if (!item) return;
  item.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' });
  item.classList.add('lit');
  setTimeout(() => item.classList.remove('lit'), 1800);
  const btn = item.querySelector('.thumb');
  if (btn) btn.focus({ preventScroll: true });
}

// A page drawn the way round it will be read, cut to the part that prints.
async function drawPageThumb(canvas, page, cssH) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const shown = M.shownSize(page);
  const h = cssH * dpr; const w = h * (shown.w / shown.h);
  const scale = h / shown.h;
  const tiny = { sheet: { w: shown.w, h: shown.h }, job: 'thumb' };
  const fit = M.fitPage(page, [0, 0, shown.w, shown.h], { fit: 'fit' });
  const side = { items: [{ page: 0, m: fit.m, md: fit.md, scale: fit.scale, placed: [0, 0, shown.w, shown.h], clip: null }], marks: [] };
  canvas.style.width = Math.round(w / dpr) + 'px';
  canvas.style.height = Math.round(h / dpr) + 'px';
  await drawSide(canvas, tiny, side, w / dpr, { pages: [page] });
  void scale;
}

let stripKey = '';
function renderStrip(soft) {
  const ol = $('#strip');
  const key = S.pages.map((p) => p.id + '@' + p.rotate).join(',') + '|' + S.files.map((r) => r.id).join(',');
  const flagged = new Set();
  if (S.plan) S.plan.warnings.forEach((w) => { if (w.level !== 'note') (w.pages || []).forEach((n) => flagged.add(n - 1)); });
  if (soft && key === stripKey) {
    $$('.pg-item', ol).forEach((li, i) => li.classList.toggle('flag', flagged.has(i)));
    return;
  }
  const fresh = key !== stripKey;
  stripKey = key;
  ol.textContent = '';
  // in a batch each file keeps its own order, so the strip only shows the first one
  const editable = !S.each;
  ol.classList.toggle('fixed', !editable);
  $('#strip').previousElementSibling.textContent = editable ? 'Drag a page to move it, or use its arrows. Everything below follows this order.'
    : 'Each file keeps its own page order when laid out on its own. These are the pages of ' + (S.each && S.each[0] ? S.each[0].name : 'the first file') + '; choose "Together" to reorder pages.';
  $('#addBlank').disabled = !editable;
  const n = S.pages.length;
  S.pages.forEach((page, i) => {
    const shown = M.shownSize(page);
    const label = page.kind === 'blank' ? 'blank page added' : (M.nameSize(shown.w, shown.h) + (page.half !== null && page.half !== undefined ? (page.half === 0 ? ', left half' : ', right half') : ''));
    const thumb = el('button', { type: 'button', class: 'thumb', 'aria-label': 'Page ' + (i + 1) + ', ' + label + '. Drag to move.' });
    if (page.kind === 'blank') thumb.appendChild(el('div', { class: 'ph' }));
    else {
      const c = el('canvas', { 'aria-hidden': 'true' });
      thumb.appendChild(c);
      drawPageThumb(c, page, 118);
    }
    const tools = el('div', { class: 'pg-tools' }, [
      el('button', { type: 'button', html: ICONS.left, 'aria-label': 'Move page ' + (i + 1) + ' earlier', disabled: i === 0 ? true : null, onclick: () => movePage(i, i - 1) }),
      page.kind === 'blank' ? null : el('button', { type: 'button', html: ICONS.turn, 'aria-label': 'Turn page ' + (i + 1) + ' a quarter turn', onclick: () => turnPage(page.id) }),
      el('button', { type: 'button', html: ICONS.out, 'aria-label': (page.kind === 'blank' ? 'Remove this blank page' : 'Leave page ' + (i + 1) + ' out'), onclick: () => leaveOut(i) }),
      el('button', { type: 'button', html: ICONS.right, 'aria-label': 'Move page ' + (i + 1) + ' later', disabled: i === n - 1 ? true : null, onclick: () => movePage(i, i + 1) }),
    ]);
    const li = el('li', { class: 'pg-item' + (page.kind === 'blank' ? ' blank' : '') + (flagged.has(i) ? ' flag' : '') + (fresh && !reduceMotion ? ' enter' : ''), style: '--i:' + Math.min(i, 30), 'data-index': i }, [
      thumb,
      el('span', { class: 'num', text: String(i + 1) }),
      el('span', { class: 'meta', text: label }),
      tools,
    ]);
    if (editable) attachDrag(li, thumb, i); else tools.hidden = true;
    ol.appendChild(li);
  });
  // pages left out can be put back
  const lo = $('#leftOut'); const lol = $('#leftOutList');
  lol.textContent = '';
  lo.hidden = !S.leftOut.length;
  S.leftOut.forEach((id) => {
    const page = (S.allPages || []).find((p) => p.id === id);
    if (!page) return;
    const c = el('canvas', { 'aria-hidden': 'true' });
    drawPageThumb(c, page, 84);
    lol.appendChild(el('li', { class: 'pg-item' }, [
      el('div', { class: 'thumb', style: 'height:86px' }, [c]),
      el('span', { class: 'meta', text: page.name + ' p' + (page.index + 1) }),
      el('div', { class: 'pg-tools' }, [el('button', { type: 'button', html: ICONS.back, 'aria-label': 'Put page ' + (page.index + 1) + ' of ' + page.name + ' back', onclick: () => putBack(id) })]),
    ]));
  });
  $('#resetOrder').disabled = !S.order && !S.leftOut.length && !Object.keys(S.turns).length;
}

function currentOrder() { return S.pages.map((p) => p.id); }
function movePage(from, to) {
  if (to < 0 || to >= S.pages.length || from === to) return;
  const order = currentOrder();
  const [id] = order.splice(from, 1);
  order.splice(to, 0, id);
  S.order = order;
  refresh(false);
  requestAnimationFrame(() => { const b = $$('#strip .pg-item')[to]; if (b) b.querySelector('.thumb').focus({ preventScroll: true }); });
  status('Page moved to position ' + (to + 1) + '.');
}
function turnPage(id) {
  S.turns[id] = ((S.turns[id] || 0) + 90) % 360;
  if (!S.turns[id]) delete S.turns[id];
  refresh(false);
}
function leaveOut(i) {
  const order = currentOrder();
  const [id] = order.splice(i, 1);
  if (!/^blank/.test(id)) S.leftOut.push(id);
  S.order = order;
  refresh(false);
  status(/^blank/.test(id) ? 'Blank page removed.' : 'Page left out. It is kept under "Left out" if you want it back.');
}
function putBack(id) {
  S.leftOut = S.leftOut.filter((x) => x !== id);
  const order = currentOrder();
  const page = S.allPages.find((p) => p.id === id);
  // back where it came from, after the nearest earlier page from the same file
  let at = order.length;
  for (let k = 0; k < order.length; k += 1) {
    const p = S.allPages.find((q) => q.id === order[k]);
    if (p && page && p.file === page.file && p.index > page.index) { at = k; break; }
  }
  order.splice(at, 0, id);
  S.order = order;
  refresh(false);
}
let blankSeq = 0;
function addBlankAtEnd() {
  const order = currentOrder();
  blankSeq += 1;
  order.push('blank-x' + blankSeq);
  S.order = order;
  refresh(false);
  status('A blank page was added at the end. Drag it to where it should go.');
}
function resetOrder() { S.order = null; S.turns = {}; S.leftOut = []; refresh(false); status('Pages put back as they came.'); }

// dragging pages around the strip, with a mouse, pen or finger
function attachDrag(li, handle, index) {
  let start = null; let dragging = false; let target = -1;
  const clear = () => $$('#strip .pg-item.target').forEach((x) => x.classList.remove('target'));
  handle.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    start = { x: e.clientX, y: e.clientY };
    handle.setPointerCapture(e.pointerId);
  });
  handle.addEventListener('pointermove', (e) => {
    if (!start) return;
    if (!dragging && Math.hypot(e.clientX - start.x, e.clientY - start.y) < 7) return;
    dragging = true;
    li.classList.add('dragging');
    const under = document.elementFromPoint(e.clientX, e.clientY);
    const over = under && under.closest('#strip .pg-item');
    clear();
    target = -1;
    if (over) {
      const r = over.getBoundingClientRect();
      let t = Number(over.dataset.index);
      if (e.clientX > r.left + r.width / 2) t += 1;
      target = t;
      const mark = $$('#strip .pg-item')[Math.min(t, S.pages.length - 1)];
      if (mark) mark.classList.add('target');
    }
  });
  const end = () => {
    if (dragging && target >= 0) {
      const to = target > index ? target - 1 : target;
      if (to !== index) movePage(index, to);
    }
    start = null; dragging = false; target = -1;
    li.classList.remove('dragging');
    clear();
  };
  handle.addEventListener('pointerup', end);
  handle.addEventListener('pointercancel', end);
  handle.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' && (e.altKey || e.shiftKey)) { e.preventDefault(); movePage(index, index - 1); }
    if (e.key === 'ArrowRight' && (e.altKey || e.shiftKey)) { e.preventDefault(); movePage(index, index + 1); }
  });
}
