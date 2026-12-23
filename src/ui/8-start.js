// Moving between views, listening, and opening on the sample.

const VIEWS = ['ask', 'pages', 'marks', 'size', 'give'];

function go(view, focus) {
  if (!VIEWS.includes(view)) return;
  if (view !== app.view && !app.saved) $('toast').classList.remove('up');
  app.view = view;
  document.body.dataset.view = view;
  for (const v of VIEWS) $(`v-${v}`).hidden = v !== view;
  for (const b of document.querySelectorAll('.divider')) if (b.dataset.go === view) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  paint();
  window.scrollTo(0, 0);
  if (focus) { const h = $(`v-${view}`).querySelector('h1, h2'); h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
}

function paint() {
  if (!app.job) return;
  const { job, result } = app, pages = job.sections.reduce((n, s) => n + s.pages.length, 0), t = result ? tally() : null;
  const bytes = result ? Math.max(...result.files.map((f) => f.bytes)) : 0, m = job.marks;
  if (!$('start-own').dataset.sure) $('start-own').textContent = app.sample ? 'Start with yours' : 'Start a new pack';
  $('start-own').hidden = !app.sample && !app.order.length && !job.ask.trim();      // nothing here to put away
  $('n-ask').textContent = t && t.all ? `${t.met} of ${t.all} met` : job.rules.length + job.items.length ? `${job.rules.length + job.items.length} things` : 'paste here';
  $('n-pages').textContent = pages ? `${pages} in${job.aside.length ? `, ${job.aside.length} out` : ''}` : 'none yet';
  $('n-marks').textContent = m.numbers.on ? (result ? `${m.numbers.start} to ${m.numbers.start + result.files.reduce((n, f) => n + f.pages, 0) - 1}` : 'on') : 'off';
  $('n-size').innerHTML = result ? `${Core.size(bytes)}${job.size.limit ? `<span class="wide"> of ${Core.size(job.size.limit)}</span>` : ''}` : 'nothing yet';
  $('n-give').textContent = app.saved ? 'saved' : behind() && t && !app.sample ? 'one moment' : t ? (t.broken.length ? `${t.broken.length} to fix` : 'ready') : app.working ? 'one moment' : 'not yet';
  for (const [v, bad] of [['size', result && !result.fits], ['give', t && t.broken.length > 0 && !behind()]]) document.querySelector(`.divider[data-go="${v}"]`).classList.toggle('is-off', Boolean(bad));
  ({ ask: () => { paintAsk(); paintStrip(); paintFiles(); }, pages: paintPages, marks: paintMarks, size: paintSize, give: paintGive })[app.view]();
  paintActions();
}

// From a phrase in their request to the document it is about.
function toItem(from) {
  const i = app.job.items.findIndex((it) => it.from === from), s = app.job.sections.find((x) => x.item === i), el = s && document.querySelector(`[data-section="${s.id}"]`);
  if (el) { el.scrollIntoView({ block: 'start' }); window.scrollBy(0, -12); }
}

function progress(p) {
  const words = { read: `Reading ${p.name}, page ${p.done} of ${p.of}`, shrink: `Squeezed ${Math.min(p.done, p.of)} of ${p.of} pictures`, draw: `Drawing page ${p.done + 1} of ${p.of}` }[p.step];
  if (p.of < 4 || app.booting) return;
  const t = $('toast'); t.textContent = words; t.classList.add('up'); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('up'), 2500);
}

function offerAsks() {
  const recent = (recall().asks || []).map((a, i) => `<button type="button" class="word" data-recent="${i}">${esc(a.length > 46 ? `${a.slice(0, 44).trimEnd()}\u2026` : a)}</button>`);
  $('presets').innerHTML = `${PRESETS.map(([name], i) => `<button type="button" class="word" data-preset="${i}">${name}</button>`).join('')}${recent.length ? `<p>Used before</p>${recent.join('')}` : ''}${Object.keys(recall()).length ? '<small>Your name, number and last few requests are remembered in this browser. <button type="button" class="word" data-do="forget">Forget them</button></small>' : ''}`;
  if (recent.length) $('presets-box').open = true;
}

function ownPack() {                                      // put the sample away and start clean
  clearAll();
  $('toast').classList.remove('up');
  replan('');
  const r = recall();
  if (r.fields) app.job.fields = r.fields;
  app.yourName = r.yourName || '';
  $('ask-text').value = '';
  offerAsks(); showAsk(true); $('ask-cancel').hidden = true;
  $('strip').dataset.key = '';
  go('ask');
  $('ask-text').focus();
}

function readAsk() {
  const text = $('ask-text').value.trim() || EMPTY_ASK, { job } = app, fields = job ? job.fields : {};
  if (job && app.hand) {
    const fresh = Plan.start(text, recs(), { marks: job.marks, fields, size: job.size });
    change('Read again. Your pages are where you left them.', () => { Object.assign(job, { ask: text, rules: fresh.rules, marks: fresh.marks, size: { ...fresh.size, keep: job.size.keep }, split: fresh.split, name: app.typedName ? job.name : fresh.name || job.name }); carryOver(job, fresh); });
  } else { replan(text); app.job.fields = fields; refresh(); }
  keepAsk(text);
  showAsk(false);
  // On to the next step: the files, or back to the words if the files are already here.
  const next = app.order.length || app.opening ? $('asked').querySelector('.reword') : $('brought-go');
  if (next) { next.focus({ preventScroll: true }); if (next.id && next.getBoundingClientRect().bottom > window.innerHeight - 90) next.scrollIntoView({ block: 'end' }); }
}

// A changed request, after the pages were arranged by hand. Documents it still asks for keep their
// pages as they were left, new ones are filled from the rest, and nothing turned, cut or left out
// by hand is undone. Their order changes only if the order asked for has.
function carryOver(job, fresh) {
  const old = job.sections, sheet = (p) => `${p.file}/${p.index}`, exact = (p) => `${sheet(p)}/${(p.crop || []).join()}`, was = (s) => (s.item !== null && job.items[s.item] ? job.items[s.item].label : null);
  const owner = new Map(), free = () => old.filter((s) => s.pages.length && !owner.has(s)), filled = (i) => [...owner.values()].includes(i);
  fresh.items.forEach((it, i) => { for (const s of free()) if (was(s) === it.label) owner.set(s, i); });
  fresh.items.forEach((it, i) => {                        // asked for in other words: the document that is mostly the same pages
    if (filled(i)) return;
    const want = new Set(fresh.sections.filter((s) => s.item === i).flatMap((s) => s.pages.map(sheet))), shared = (s) => s.pages.filter((p) => want.has(sheet(p))).length;
    const [best] = free().filter((s) => shared(s) * 2 >= s.pages.length && shared(s)).sort((a, b) => shared(b) - shared(a));
    if (best) for (const s of free()) if (s === best || (s.item !== null && s.item === best.item && shared(s))) owner.set(s, i);
  });
  const placed = new Set([...owner.keys()].flatMap((s) => s.pages.map(sheet))), out = new Set(job.aside.filter((p) => p.why === 'hand').map(sheet)), loose = new Map(), moved = new Set();
  for (const p of free().flatMap((s) => s.pages)) if (p.file) loose.set(sheet(p), [...(loose.get(sheet(p)) || []), p]);
  const made = fresh.sections.filter((s) => !filled(s.item)).map((s) => ({ ...s, pages: s.pages.filter((p) => !placed.has(sheet(p))).flatMap((p) => loose.get(sheet(p)) || (out.has(sheet(p)) ? [] : [p])) }));
  for (const p of made.flatMap((s) => s.pages)) moved.add(p);
  const named = (s) => { const p = s.pages.find((x) => x.file), own = was(s) || (p && fileOf(p.file) ? Plan.titleOf(fileOf(p.file)) : ''); return s.title === own ? fresh.items[owner.get(s)].label : s.title; };
  const stays = old.map((s) => (owner.has(s) ? { ...s, item: owner.get(s), title: named(s), was: s.item } : { ...s, item: null, pages: s.pages.filter((p) => !moved.has(p)), rest: true })).filter((s) => !s.rest || s.keep || s.pages.some((p) => p.file));
  const asked = fresh.items.map((_, i) => (stays.find((s) => s.item === i) || {}).was).filter((x) => x !== undefined && x !== null), steady = !fresh.items.length || (asked.length > 0 && asked.every((x, i) => !i || x >= asked[i - 1]));
  let sections;
  if (steady) {
    sections = stays;
    for (const s of made) { let k = -1; sections.forEach((x, i) => { if (x.item !== null && x.item <= s.item) k = i; }); sections.splice(k + 1, 0, s); }
  } else sections = [...fresh.items.flatMap((_, i) => [...stays, ...made].filter((s) => s.item === i)), ...stays.filter((s) => s.rest)];
  const here = new Set(sections.flatMap((s) => s.pages.map(exact))), any = new Set(sections.flatMap((s) => s.pages.map(sheet))), known = new Set(job.aside.map(sheet));
  const aside = [...job.aside.filter((p) => !here.has(exact(p))), ...fresh.aside.filter((p) => !any.has(sheet(p)) && !known.has(sheet(p)))];
  sections = sections.map(({ was: _, rest, ...s }, i) => ({ ...s, id: `s${i + 1}` }));
  Object.assign(job, { items: fresh.items, sections, aside, said: fresh.said, serial: sections.length + 1, files: recs() });
  app.picked.clear(); strays();
}

const DO = {
  pick: () => $('picker').click(),
  own: (b) => {
    if (!app.sample && app.order.length && !b.dataset.sure) { b.dataset.sure = 1; b.textContent = 'Clear this pack and start again?'; setTimeout(() => { delete b.dataset.sure; b.textContent = 'Start a new pack'; }, 5000); return; }
    delete b.dataset.sure; if (b.id === 'start-own') b.textContent = 'Start a new pack';
    ownPack();
  },
  'see-bad': () => { $('went-in').open = true; const row = document.querySelector('.file.is-bad'); if (row) { row.scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' }); const i = row.querySelector('input'); if (i) i.focus({ preventScroll: true }); } },
  forget: () => { try { localStorage.removeItem('one-pdf-please'); } catch (e) { /* nothing was kept */ } app.forgot = true; app.yourName = ''; app.job.fields = {}; offerAsks(); toast('Forgotten, and nothing more is kept until you next open this page.'); refresh(); },
  undo,
  save: () => {
    // From the first view, with blanks still in the file name they asked for: fill those in on the way.
    if (app.view === 'ask' && !app.sample && !timer && app.result && app.result.missing.length) {
      go('give');
      const blank = [...document.querySelectorAll('#give-form input[name^="field-"]')].find((i) => !i.value.trim());
      if (blank) { blank.focus(); toast('This goes in the file name they asked for. Fill it in, then save.'); return; }
    }
    saveAll();
  },
  'say-what': () => { const s = document.querySelector('.brought select.ask-me'); if (s) { s.scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' }); s.focus({ preventScroll: true }); } },
  unsave: () => { app.saved = null; paint(); },
  'edit-ask': () => { offerAsks(); $('ask-text').value = app.job.ask; $('ask-cancel').hidden = false; showAsk(true); },
  reverse: (b) => change('Pages put in reverse order.', () => { section(b.dataset.id).pages.reverse(); }),
  shuffle: (b) => shuffle(b.dataset.id),
  divide: (b) => divideHere(b.dataset.id),
  'halve-all': (b) => halve(section(b.dataset.id).pages.filter((p) => p.file && !p.crop && Plan.factsOf(app.job, p).spread)),
  next: nextPack,
  'as-email': asEmail,
  burst: (b) => change('Each page is its own document now.', (job) => { const i = job.sections.findIndex((s) => s.id === b.dataset.id), s = job.sections[i]; job.sections.splice(i, 1, ...s.pages.map((p, k) => ({ id: `s${job.serial++}`, title: `${s.title}, page ${k + 1}`, item: null, pages: [p] }))); }),
  'new-section': () => change('Empty document added at the end.', (job) => { job.sections.push({ id: `s${job.serial++}`, title: 'New document', item: null, pages: [], keep: true }); }),
  'lens-move': () => { const spots = SPOTS_TO_SEE, i = spots.findIndex(([x, y]) => x === cmp.x && y === cmp.y); [cmp.x, cmp.y] = spots[(i + 1) % spots.length]; paintSize(); },
  'copy-note': async () => { const t = $('note'); try { await navigator.clipboard.writeText(t.value); } catch (e) { t.select(); document.execCommand('copy'); } toast('Note copied. Paste it into your email.'); },
  'as-pictures': asPictures,
  'as-text': asText,
  'as-index': async () => { if (!await upToDate()) return; save(`${app.result.files[0].name.replace(/\.pdf$/, '')} contents.csv`, Core.utf8(Give.index(app.job, sets())), 'text/csv'); toast('List saved as a CSV.'); },
  'keep-pack': () => { save(`${Plan.fileName(app.job.name, app.job.fields, app.today).name.replace(/\.pdf$/, '')} (unfinished pack).zip`, packFile(), 'application/zip'); app.kept = app.made; toast('Pack saved. Drop that zip on this page to carry on.'); },
  'fresh-note': () => { freshNote(); paintGive(); },
};

function listen() {
  let anchor = null;
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button, [data-tile]');
    for (const d of document.querySelectorAll('details.more[open]')) if (!d.contains(e.target)) d.open = false;
    if (!b) return;
    const d = b.dataset, menu = b.closest('details.more');
    if (menu) { menu.open = false; menu.querySelector('summary').focus({ preventScroll: true }); }
    if (d.place) { moveTo(app.job.aside.filter((p) => p.file === d.place && p.why === 'spare').sort((x, y) => x.index - y.index), d.to, -1); }
    else if (d.go) { go(d.go, true); if (d.item) toItem(Number(d.item)); }
    else if (d.do && DO[d.do]) DO[d.do](b);
    else if (d.act) act(d.act);
    else if (d.remove) removeFile(d.remove);
    else if (d.shift) shiftSection(d.shift, Number(d.by));
    else if (d.cmp) { cmp.pic = Number(d.cmp); paintSize(); }
    else if (d.awkward) addAwkward(Number(d.awkward));
    else if (d.recent) { $('ask-text').value = (recall().asks || [])[Number(d.recent)] || ''; $('ask-text').focus(); }
    else if (d.preset) { $('ask-text').value = PRESETS[Number(d.preset)][1]; $('ask-text').focus(); }
    else if (d.tile) {
      const all = [...document.querySelectorAll('[data-tile]')], i = all.indexOf(b);
      if (e.shiftKey && anchor !== null) for (let k = Math.min(anchor, i); k <= Math.max(anchor, i); k++) app.picked.add(all[k].dataset.tile);
      else { if (app.picked.has(d.tile)) app.picked.delete(d.tile); else app.picked.add(d.tile); anchor = i; }
      for (const t of all) { const on = app.picked.has(t.dataset.tile); t.classList.toggle('on', on); t.setAttribute('aria-pressed', on); }
      paintActions();
    }
  });
  document.addEventListener('dblclick', (e) => { const t = e.target.closest('[data-tile]'); if (t) look(at(t.dataset.tile).page); });
  $('strip').addEventListener('click', (e) => { const s = e.target.closest('[data-final]'); if (s) look(null, Number(s.dataset.final)); });
  $('strip').addEventListener('scroll', () => { $('string').style.transform = `translateX(${-$('strip').scrollLeft}px)`; }, { passive: true });
  document.addEventListener('change', (e) => {
    const el = e.target;
    if (el.id === 'picker') { const list = [...el.files]; el.value = ''; if (list.length) addFiles(list); }
    else if (el.dataset.what) sayWhat(el.dataset.what, el.value);
    else if (el.id === 'move-to') { if (el.value) act('move', el.value); }
    else if (el.dataset.rename) change('', () => { section(el.dataset.rename).title = el.value.trim() || 'Untitled'; }, { quiet: true });
    else if (el.closest('#marks-form')) marksChanged(el);
    else if (el.closest('#size-form')) sizeChanged(el);
    else if (el.name === 'split') giveChanged(el);
    else if (el.closest('#give-form')) { giveChanged(el); }
  });
  document.addEventListener('input', (e) => { if (e.target.closest('#give-form') && e.target.type === 'text') giveChanged(e.target); if (e.target.id === 'note') { app.note = e.target.value; app.ownNote = true; $('note-own').hidden = false; } });
  document.addEventListener('submit', async (e) => {
    const id = e.target.dataset.unlock;
    e.preventDefault();
    if (!id) return;
    const f = app.files.get(id), pw = e.target.querySelector('input').value;
    await openOne(id, f.rec.name, f.bytes, pw);
    if (fileOf(id).problem) { paintFiles(); const i = $(`pw-${id}`); if (i) i.focus(); return; }
    placeNew([id]); refresh();
    const home = homesOf(id), next = $(`is-${id}`);
    toast(`${esc(f.rec.name)} is unlocked${home.length ? ` and goes in as ${esc(home.map((s) => s.title).join(', '))}` : ', but nothing in it says what it is'}.`);
    if (next) next.focus({ preventScroll: true });
  });
  $('ask-read').addEventListener('click', readAsk);
  $('ask-cancel').addEventListener('click', () => showAsk(false));
  $('ask-text').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) readAsk(); });
  $('proof-back').addEventListener('click', () => { app.proof -= app.proofStep; paintProof(); });
  $('proof-on').addEventListener('click', () => { app.proof += app.proofStep; paintProof(); });
  $('zoom-close').addEventListener('click', () => $('zoom').close());
  $('zoom').addEventListener('click', (e) => { if (e.target === $('zoom')) $('zoom').close(); });
  document.addEventListener('keydown', (e) => {
    const typing = /^(?:INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'checkbox' && e.target.type !== 'radio';
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !typing) { e.preventDefault(); undo(); return; }
    if (e.key === 'Escape') { const open = document.querySelector('details.more[open]'); if (open) { open.open = false; open.querySelector('summary').focus(); return; } }
    if (typing) return;
    if (e.target.id === 'lens' && /^Arrow(?:Left|Right)$/.test(e.key)) { e.preventDefault(); setSplit(cmp.split + (e.key === 'ArrowLeft' ? -4 : 4)); return; }
    if (app.view !== 'pages' || !app.picked.size) return;
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); act('out'); }
    if (e.key === 'Escape') act('none');
    if (e.key === 'r') act(e.shiftKey ? 'left' : 'right');
    if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); act('back'); }
    if (e.altKey && e.key === 'ArrowRight') { e.preventDefault(); act('on'); }
  });
  const slide = (e) => { const r = $('lens').getBoundingClientRect(); setSplit((e.clientX - r.left) / r.width * 100); };
  document.addEventListener('pointerdown', (e) => { const l = e.target.closest('#lens'); if (!l) return; l.setPointerCapture(e.pointerId); slide(e); const stop = () => { l.removeEventListener('pointermove', slide); l.removeEventListener('pointerup', stop); l.removeEventListener('pointercancel', stop); }; l.addEventListener('pointermove', slide); l.addEventListener('pointerup', stop); l.addEventListener('pointercancel', stop); });
  // Files can be dropped anywhere.
  let depth = 0;
  const carries = (e) => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  document.addEventListener('dragenter', (e) => { if (carries(e)) { depth++; $('dropping').classList.add('on'); } });
  document.addEventListener('dragleave', (e) => { if (carries(e) && --depth <= 0) { depth = 0; $('dropping').classList.remove('on'); } });
  document.addEventListener('dragover', (e) => { if (carries(e)) e.preventDefault(); });
  document.addEventListener('drop', async (e) => { if (!carries(e)) return; e.preventDefault(); depth = 0; $('dropping').classList.remove('on'); addFiles(await dropped(e.dataTransfer)); });
  let wide = window.innerWidth;
  window.addEventListener('beforeunload', (e) => { if (!app.sample && app.order.length && !app.saved && app.kept !== app.made) e.preventDefault(); });
  window.addEventListener('resize', () => { if (window.innerWidth === wide) return; wide = window.innerWidth; drawString(); tuck(); if (app.view === 'marks') paintProof(); if (app.view === 'size') { cmp.key = ''; paintSize(); } });
}

async function dropped(dt) {                              // a dropped folder gives up everything in it
  const entries = [...dt.items].map((i) => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null));
  if (!entries.some((x) => x && x.isDirectory)) return [...dt.files];
  const out = [];
  const walk = async (e) => {
    if (e.isFile) { const f = await new Promise((y, n) => { e.file(y, n); }); if (!/^(?:\.|Thumbs\.db|desktop\.ini)/.test(f.name)) out.push(f); return; }
    const r = e.createReader();
    for (;;) { const some = await new Promise((y, n) => { r.readEntries(y, n); }); if (!some.length) break; for (const x of some) await walk(x); }
  };
  for (const e of entries) if (e) await walk(e);
  return out.sort((a, b) => Plan.natural(a.name, b.name));
}

const SAMPLE = JSON.parse($('b-sample').textContent);
const sampleBytes = (f) => { const s = atob(f.data), b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); return b; };
async function addAwkward(i) {
  const f = SAMPLE.awkward[i];
  app.keepSample = true;
  await addFiles([{ name: f.name, bytes: sampleBytes(f) }]);
  app.keepSample = false; $('went-in').open = true;
  go('ask');
  const row = $('files').lastElementChild; if (row) row.scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' });
}

// Arriving: the pages are dealt and strung, then rows further down slide in as they are reached.
function arrive() {
  if (calm.matches) return;
  document.documentElement.classList.add('js');
  settleSoon();
  const strung = $('strung');
  strung.classList.add('deal');
  setTimeout(() => strung.classList.remove('deal'), 1500);
  if (!('IntersectionObserver' in window)) return;
  const seen = new IntersectionObserver((list) => { for (const e of list) if (e.isIntersecting) { e.target.classList.add('arrive'); seen.unobserve(e.target); } }, { rootMargin: '0px 0px -40px' });
  for (const el of document.querySelectorAll('.file, .colophon p')) if (el.getBoundingClientRect().top > window.innerHeight) seen.observe(el);
}

async function boot() {
  if (window.innerWidth <= 720) $('went-in').open = false;   // the short list says enough on a phone
  arrive();
  listen(); wireDragging();
  app.booting = true;
  app.sampleAsk = SAMPLE.ask;
  const old = { fields: { ...SAMPLE.fields } };
  app.job = Plan.start(SAMPLE.ask, [], old);
  for (const f of SAMPLE.files) { await openOne(`f${app.serial++}`, f.name, sampleBytes(f)); if (!app.sample) { app.booting = false; return; } }
  app.job = Plan.start(SAMPLE.ask, recs(), old);
  app.job.files = recs();
  await build();
  app.booting = false;
  if (!app.sample) return;
  document.body.classList.add('is-ready');
}
boot();
