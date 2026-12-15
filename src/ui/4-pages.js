// The second view: every page laid out under the document it belongs to.

function paintPages() {
  const { job } = app;
  if (!job) return;
  const n = job.sections.reduce((t, s) => t + s.pages.length, 0), out = job.aside.length;
  $('pages-says').innerHTML = n ? `${Core.plural(n, 'page')} going in${out ? `, ${out} left out` : ''}. Pick pages to turn, move or leave out; drag them to a new place.` : 'Nothing here yet. Add files and their pages are laid out here.';
  const checks = new Map((app.checks || []).filter((c) => c.kind === 'item').map((c) => [`${c.from}`, c]));
  $('sections').innerHTML = job.sections.map((s, i) => {
    const it = s.item !== null ? job.items[s.item] : null, c = it ? checks.get(`${it.from}`) : null;
    return `<section class="group" data-section="${s.id}"><div class="g-head"><span class="g-no">${i + 1}</span><div><label class="sr" for="t-${s.id}">Name of document ${i + 1}</label><input type="text" class="g-name" id="t-${s.id}" data-rename="${s.id}" value="${esc(s.title)}" spellcheck="false">
      <p class="g-says ${c ? c.state : ''}">${c ? `${ICON[c.state]}${esc(c.state === 'met' ? `They asked for this: ${c.short}` : c.says)}` : Core.plural(s.pages.length, 'page')}</p></div>
      <div class="g-tools"><button type="button" class="word" data-shift="${s.id}" data-by="-1" ${i ? '' : 'disabled'} aria-label="Move ${esc(s.title)} earlier">Earlier</button><button type="button" class="word" data-shift="${s.id}" data-by="1" ${i < job.sections.length - 1 ? '' : 'disabled'} aria-label="Move ${esc(s.title)} later">Later</button>${s.pages.length > 1 ? `<details class="more"><summary>More</summary><div><button type="button" data-do="reverse" data-id="${s.id}">Put its pages in reverse order</button><button type="button" data-do="shuffle" data-id="${s.id}">Fix fronts then backs (double-sided scan)</button>${canDivide(s) ? `<button type="button" data-do="divide" data-id="${s.id}">Divide where each document starts</button>` : ''}${s.item === null ? `<button type="button" data-do="burst" data-id="${s.id}">Make each page its own document</button>` : ''}</div></details>` : ''}</div></div>
      ${hint(s)}<div class="lane" data-lane="${s.id}">${s.pages.map((p, k) => tile(p, s.id, k)).join('') || `<button type="button" class="gap" data-do="pick">${it ? (it.optional ? 'Optional. Nothing here.' : 'Still missing. Drop it here or choose a file.') : 'Empty. Move pages here.'}</button>${it ? offers(s.id) : ''}`}</div></section>`;
  }).join('') + (job.sections.length ? '<button type="button" class="word new-doc" data-do="new-section">Add an empty document to move pages into</button>' : '');
  $('tray').innerHTML = out ? `<h3>Left out</h3><p>These pages stay out of the file. Nothing is deleted.</p><div class="lane" data-lane="aside">${job.aside.map((p, k) => tile(p, 'aside', k)).join('')}</div>` : '';
  paintActions();
  watchTiles();
}

// Files waiting in the tray are offered where something is missing.
function offers(id) {
  const spare = [...new Set(app.job.aside.filter((p) => p.why === 'spare').map((p) => p.file))].slice(0, 4);
  return spare.length ? `<p class="offers">or is it ${spare.map((f) => `<button type="button" class="word" data-place="${f}" data-to="${id}">${esc(fileOf(f).name)}</button>`).join(', ')}?</p>` : '';
}

// Things worth suggesting but not worth doing unasked.
function hint(s) {
  const n = s.pages.filter((p) => p.file && !p.crop && Plan.factsOf(app.job, p).spread).length;
  return n ? `<p class="hint">${n === 1 ? 'One of these looks' : `${n} of these look`} like two book pages side by side. <button type="button" class="word" data-do="halve-all" data-id="${s.id}">Cut ${n === 1 ? 'it' : 'them'} down the middle</button></p>` : '';
}

const WHY = { blank: 'blank', twin: 'same file twice', spare: 'not on their list', hand: 'you left it out' };
function tile(p, where, k) {
  const key = `${where}:${k}`, on = app.picked.has(key), f = p.file ? fileOf(p.file) : null;
  const name = f ? `${f.name}${f.pages.length > 1 ? `, page ${p.index + 1}` : ''}` : 'Blank page';
  return `<button type="button" class="tile ${on ? 'on' : ''}" data-tile="${key}" aria-pressed="${on}" draggable="true" title="${esc(name)}"><span class="paper" ${f ? `data-pic="${p.file}/${p.index}" data-turn="${p.turn}"${p.crop ? ` data-crop="${p.crop.join()}"` : ''}` : 'data-blank'}></span><span class="t-cap">${where === 'aside' ? `${esc(shortName(f.name, f.pages.length > 1 ? p.index + 1 : 0))}<br>${esc(WHY[p.why] || '')}` : esc(f ? shortName(f.name, f.pages.length > 1 ? p.index + 1 : 0) : 'blank')}</span></button>`;
}
const shortName = (n, page) => { const b = n.replace(/\.[^.]+$/, ''), room = page ? 13 : 18; return `${b.length > room ? `${b.slice(0, room - 1).trimEnd()}…` : b}${page ? `, p${page}` : ''}`; };

// Page pictures are drawn as they come into sight.
const watcher = 'IntersectionObserver' in window ? new IntersectionObserver((list) => { for (const e of list) if (e.isIntersecting) { watcher.unobserve(e.target); fillTile(e.target); } }, { rootMargin: '300px' }) : null;
function watchTiles() { for (const el of document.querySelectorAll('.paper[data-pic]')) if (watcher) watcher.observe(el); else fillTile(el); }
async function fillTile(el) {
  const [file, index] = el.dataset.pic.split('/'), turn = Number(el.dataset.turn), [x0, y0, x1, y1] = (el.dataset.crop || '0,0,1,1').split(',').map(Number);
  try {
    const p = await pictureOf(file, Number(index)), side = turn % 180 !== 0, pw = p.w * (x1 - x0), ph = p.h * (y1 - y0), w = side ? ph : pw, h = side ? pw : ph;
    el.style.aspectRatio = `${w} / ${h}`;
    el.innerHTML = `<span class="spin" style="width:${side ? 100 * h / w : 100}%;aspect-ratio:${pw} / ${ph};transform:translate(-50%,-50%) rotate(${turn}deg)"><img src="${p.url}" alt="" draggable="false" style="width:${100 / (x1 - x0)}%;left:${-100 * x0 / (x1 - x0)}%;top:${-100 * y0 / (y1 - y0)}%"></span>`;
  } catch (e) { el.textContent = 'cannot be drawn'; }
}

// ---- choosing pages and doing things to them ----------------------------------------------------
const at = (key) => { const [w, k] = key.split(':'), list = w === 'aside' ? app.job.aside : section(w).pages; return { list, k: Number(k), page: list[Number(k)], where: w }; };
const chosen = () => [...app.picked].map(at).filter((x) => x.page);
const inOrder = () => { const order = new Map([...app.job.sections.map((s, i) => [s.id, i]), ['aside', 999]]); return chosen().sort((a, b) => order.get(a.where) - order.get(b.where) || a.k - b.k); };

function paintActions() {
  const bar = $('actions'), n = chosen().length, inView = app.view === 'pages', held = bar.contains(document.activeElement) ? document.activeElement.dataset.act || document.activeElement.id : '';
  bar.hidden = !(n && inView);
  document.body.classList.toggle('has-actions', Boolean(n && inView));
  if (bar.hidden) return;
  const onlyOut = chosen().every((x) => x.where === 'aside');
  bar.innerHTML = `<span class="count">${Core.plural(n, 'page')}</span>${onlyOut ? '' : '<button type="button" data-act="left">Turn left</button><button type="button" data-act="right">Turn right</button><button type="button" data-act="back" class="roomy">Earlier</button><button type="button" data-act="on" class="roomy">Later</button>'}
    <label class="sr" for="move-to">Move to</label><select id="move-to"><option value="">${onlyOut ? 'Put back in' : 'Move to'}</option>${app.job.sections.map((s, i) => `<option value="${s.id}">${i + 1}. ${esc(s.title)}</option>`).join('')}<option value="new">A new document</option></select>
    ${onlyOut ? '' : '<button type="button" data-act="out">Leave out</button>'}<details class="more up"><summary>More</summary><div>${n === 1 ? '<button type="button" data-act="look">Look closely</button>' : ''}${onlyOut ? '' : '<button type="button" data-act="back" class="tight">Move earlier</button><button type="button" data-act="on" class="tight">Move later</button><button type="button" data-act="halve">Cut down the middle into two</button><button type="button" data-act="trim">Trim the empty edges</button><button type="button" data-act="uncut">Undo any cutting</button><button type="button" data-act="twice">Put in twice</button><button type="button" data-act="blank">Add a blank page after</button><button type="button" data-act="split">Start a new document here</button>'}</div></details><button type="button" data-act="none" aria-label="Let go of these pages">Done</button>`;
  if (held) { const b = [...bar.querySelectorAll('[data-act], #move-to')].find((x) => (x.dataset.act === held || x.id === held) && x.offsetWidth) || bar.querySelector('summary'); b.focus({ preventScroll: true }); }
}
// After something is done to pages, the keyboard carries on from where they were.
function land(where, k) {
  const all = document.querySelectorAll(`[data-lane="${where}"] [data-tile]`), el = all[Math.min(k, all.length - 1)] || document.querySelector('[data-tile]');
  if (el) el.focus({ preventScroll: true });
}

function act(what, value) {
  const picks = inOrder(), n = picks.length, pages = picks.map((x) => x.page);
  const home = picks[0] && [picks[0].where, picks[0].k];
  if (what === 'none') { app.picked.clear(); paintPages(); if (home) land(...home); return; }
  if (!n) return;
  if (what === 'look') { app.looked = home; look(pages[0]); return; }
  if (what === 'left' || what === 'right') { const by = what === 'left' ? 270 : 90; change(`${Core.plural(n, 'page')} turned ${what}.`, () => pages.forEach((p) => { p.turn = ((p.turn || 0) + by) % 360; }), { quiet: true }); return; }
  if (what === 'out') { lift(picks); change(`${Core.plural(n, 'page')} left out.`, (job) => { for (const s of job.sections) s.pages = s.pages.filter((p) => !pages.includes(p)); job.aside.push(...pages.filter((p) => p.file !== null).map((p) => ({ ...p, why: 'hand' }))); }); land(...home); return; }
  if (what === 'back' || what === 'on') {
    const { list, where } = picks[0];
    if (picks.some((x) => x.where !== where)) { toast('Choose pages from one document to move them along.'); return; }
    const first = picks[0].k, last = picks[n - 1].k;
    if ((what === 'back' && !first) || (what === 'on' && last === list.length - 1)) return;
    change('', () => { const rest = list.filter((p) => !pages.includes(p)), to = what === 'back' ? Math.max(0, first - 1) : Math.min(rest.length, first + 1); rest.splice(to, 0, ...pages); list.splice(0, list.length, ...rest); app.picked = new Set(pages.map((p) => `${where}:${list.indexOf(p)}`)); }, { quiet: true });
    return;
  }
  if (what === 'twice') { change(`${Core.plural(n, 'page')} put in twice.`, () => { for (const x of picks.slice().reverse()) if (x.where !== 'aside') x.list.splice(x.k + 1, 0, { ...x.page }); app.picked.clear(); }); land(...home); return; }
  if (what === 'blank') { change('Blank page added.', () => { const x = picks[n - 1]; x.list.splice(x.k + 1, 0, { file: null, index: 0, turn: 0 }); app.picked.clear(); }); land(home[0], picks[n - 1].k + 1); return; }
  if (what === 'halve') { halve(pages); land(...home); return; }
  if (what === 'trim') {
    const can = pages.filter((p) => p.file && inkOf(p));
    if (!can.length) { toast('Trimming works on scans and photos of paper. These pages are typed, so there are no edges to take off.'); return; }
    change(`${Core.plural(can.length, 'page')} trimmed to what is on the paper.`, () => can.forEach((p) => { p.crop = inkOf(p).slice(); })); return;
  }
  if (what === 'uncut') { change('Back to whole pages.', () => pages.forEach((p) => { delete p.crop; }), { quiet: true }); return; }
  if (what === 'split') { const x = picks[0]; splitAt(x.where, x.k); return; }
  if (what === 'move' && value) { moveTo(pages, value, -1); const to = value === 'new' ? app.job.sections[app.job.sections.length - 1] : section(value); if (to) land(to.id, to.pages.length - n); }
}
const lift = () => { app.picked.clear(); };
const inkOf = (p) => Plan.factsOf(app.job, p).ink;

// Two book pages on one sheet become two pages, left then right as they are read.
function halve(pages) {
  change(`${Core.plural(pages.filter((p) => p.file).length, 'page')} cut down the middle.`, (job) => {
    for (const s of job.sections) s.pages = s.pages.flatMap((p) => {
      if (!pages.includes(p) || !p.file) return [p];
      const [a, b, c, d] = p.crop || [0, 0, 1, 1], t = p.turn || 0, x = (a + c) / 2, y = (b + d) / 2;
      const [one, two] = t % 180 ? [[a, b, c, y], [a, y, c, d]] : [[a, b, x, d], [x, b, c, d]];
      return (t === 180 || t === 90 ? [two, one] : [one, two]).map((crop) => ({ ...p, crop }));
    });
    app.picked.clear();
  });
}

// A long file divided by what is written on its pages: bookmarks, headings, "page 1 of 3".
function divideHere(id) {
  const s = section(id), f = fileOf(s.pages[0].file), at = Ask.starts(f, app.job.items);
  change(`Divided into ${at.length} documents. Check the names.`, (job) => {
    const i = job.sections.indexOf(s), titles = new Map(f.outline.map((o) => [o.page, o.title]));
    const runs = at.map((from, k) => ({ from, pages: s.pages.filter((p) => p.file === f.id && p.index >= from && (k === at.length - 1 || p.index < at[k + 1])) })).filter((r) => r.pages.length);
    const line = (n) => (f.pages[n].words || '').split('\n').map((x) => x.trim()).find((x) => x.length > 3 && x.length < 60);
    const rest = s.pages.filter((p) => p.file !== f.id);
    runs[0].pages.push(...rest);
    job.sections.splice(i, 1, ...runs.map((r, k) => ({ id: k ? `s${job.serial++}` : s.id, title: titles.get(r.from) || line(r.from) || `${s.title}, part ${k + 1}`, item: k ? null : s.item, pages: r.pages })));
  });
}
const canDivide = (s) => { const p = s.pages.find((x) => x.file); if (!p) return false; const f = fileOf(p.file); return f.pages.length > 1 && s.pages.filter((x) => x.file === f.id).length > 1 && Ask.starts(f, app.job.items).length > 1; };

function splitAt(where, k) {
  if (!k) { toast('This page already starts a document.'); return; }
  change('Split into two documents. Give the new one a name.', (job) => {
    const i = job.sections.findIndex((s) => s.id === where), s = job.sections[i], pages = s.pages.splice(k);
    job.sections.splice(i + 1, 0, { id: `s${job.serial++}`, title: `${s.title}, part 2`, item: null, pages });
    app.picked.clear();
  });
}

function moveTo(pages, where, index) {
  change(`${Core.plural(pages.length, 'page')} moved.`, (job) => {
    let target = where === 'new' ? null : where;
    if (where === 'new') { const s = { id: `s${job.serial++}`, title: 'New document', item: null, pages: [] }; job.sections.push(s); target = s.id; }
    const list = target === 'aside' ? job.aside : job.sections.find((s) => s.id === target).pages;
    const before = index >= 0 ? list.slice(0, index).filter((p) => !pages.includes(p)).length : -1;
    for (const l of [job.aside, ...job.sections.map((s) => s.pages)]) for (const p of pages) { const i = l.indexOf(p); if (i >= 0) l.splice(i, 1); }
    const clean = pages.map((p) => (target === 'aside' ? { ...p, why: 'hand' } : { file: p.file, index: p.index, turn: p.turn || 0, ...(p.crop ? { crop: p.crop } : {}) }));
    list.splice(before >= 0 ? before : list.length, 0, ...clean);
    job.sections = job.sections.filter((s) => s.pages.length || s.item !== null || s.keep);
    app.picked.clear();
  });
}

function shiftSection(id, by) {
  change('', (job) => { const i = job.sections.findIndex((s) => s.id === id), [s] = job.sections.splice(i, 1); job.sections.splice(i + by, 0, s); }, { quiet: true });
  const b = document.querySelector(`[data-shift="${id}"][data-by="${by}"]`);
  if (b) b.focus();
}

// A single-sided scanner does all the fronts, then (turned over) all the backs in reverse.
function shuffle(id) {
  const s = section(id), half = Math.ceil(s.pages.length / 2);
  change('Fronts and backs shuffled together. If the backs run the wrong way, use More, then reverse, and try again.', () => {
    const fronts = s.pages.slice(0, half), backs = s.pages.slice(half).reverse(), out = [];
    fronts.forEach((f, i) => { out.push(f); if (backs[i]) out.push(backs[i]); });
    s.pages = out;
  });
}

let looking = 0;
async function look(p, finalIndex) {
  const d = $('zoom'), mine = ++looking;
  $('zoom-page').innerHTML = '<p>Drawing the page</p>';
  $('zoom-name').textContent = p && p.file ? `${fileOf(p.file).name}, page ${p.index + 1}` : `Page ${finalIndex + app.job.marks.numbers.start} of the finished file`;
  if (!d.open) d.showModal();
  let pdf, n, turn = 0;
  if (p && p.file) { pdf = await app.files.get(p.file).pdf; n = p.index + 1; turn = p.turn || 0; }
  else if (p) { $('zoom-page').innerHTML = '<p>A blank page.</p>'; return; } else { const [f, i] = whichFinal(finalIndex); pdf = await finalPdf(f); n = i + 1; }
  const c = await drawPage(pdf, n, { width: Math.min(980, window.innerWidth - 40), turn, crop: p ? p.crop : null });
  if (mine === looking) $('zoom-page').replaceChildren(c);
}
function whichFinal(i) { for (let f = 0; f < app.finals.length; f++) { const n = app.finals[f].report.pages; if (i < n) return [f, i]; i -= n; } return [0, 0]; }

// ---- dragging -----------------------------------------------------------------------------------
let dragged = null;
function wireDragging() {
  const marker = document.createElement('span');
  marker.className = 'drop-line';
  document.addEventListener('dragstart', (e) => {
    const t = e.target.closest && e.target.closest('[data-tile]');
    if (!t) return;
    const key = t.dataset.tile;
    if (!app.picked.has(key)) { app.picked.clear(); app.picked.add(key); for (const x of document.querySelectorAll('.tile.on')) x.classList.remove('on'); t.classList.add('on'); }
    dragged = inOrder().map((x) => x.page);
    e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', 'pages');
    document.body.classList.add('dragging');
  });
  document.addEventListener('dragover', (e) => {
    if (!dragged) return;
    const lane = e.target.closest && e.target.closest('[data-lane]');
    if (!lane) { marker.remove(); return; }
    e.preventDefault();
    const tiles = [...lane.querySelectorAll('.tile')], next = tiles.find((t) => { const r = t.getBoundingClientRect(); return e.clientY < r.bottom && e.clientX < r.left + r.width / 2; });
    if (next) lane.insertBefore(marker, next); else lane.append(marker);
  });
  document.addEventListener('drop', (e) => {
    if (!dragged) return;
    const lane = e.target.closest && e.target.closest('[data-lane]');
    if (!lane || !marker.parentNode) return;
    e.preventDefault();
    const k = [...lane.children].filter((c) => c.classList.contains('tile') || c === marker).indexOf(marker), pages = dragged;
    marker.remove(); dragged = null;
    moveTo(pages, lane.dataset.lane, k);
  });
  document.addEventListener('dragend', () => { marker.remove(); dragged = null; document.body.classList.remove('dragging'); paintActions(); });
}
