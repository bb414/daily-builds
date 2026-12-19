/* ---------- Start: wiring, samples and motion ---------- */

function sampleFiles(group) {
  const all = JSON.parse($('#samples').textContent);
  return all[group].map(s => ({ name: s.name, bytes: b64ToBytes(s.data) }));
}

const SAMPLE_RULES = () => {
  const r = NU.DEFAULT_RULES();
  r.words = ['Ada Okafor'];
  return r;
};

async function addFiles(list, opts) {
  opts = opts || {};
  const files = Array.from(list || []);
  if (!files.length) return;
  if (!opts.sample && S.docs.length && S.docs.every(d => d.sample)) {
    // Your own files replace the samples, and bring back your saved choices.
    S.docs = [];
    // The sample's check result makes way too.
    if (S.checks.some(c => c.sample)) { S.checks = S.checks.filter(c => !c.sample); renderChecks(); }
    const saved = store('rules');
    S.rules = saved ? NU.parseRules(saved).rules : NU.DEFAULT_RULES();
    if (saved) toast('Using the words and choices you saved last time');
  }
  const added = [];
  for (const f of files) {
    const bytes = f.bytes instanceof Uint8Array ? f.bytes : new Uint8Array(await f.arrayBuffer());
    if (/\.json$/i.test(f.name) && bytes[0] === 0x7b) { loadRulesFile(NU.fromUtf8(bytes)); continue; }
    const d = newDoc(f.name, bytes);
    d.sample = !!opts.sample;
    S.docs.push(d);
    added.push(d);
  }
  if (!added.length) return;
  if (!opts.sample) S.cur = S.docs.indexOf(added[0]);
  S.sealed = null;
  renderShelf();
  for (const d of added) {
    await readDoc(d, () => renderShelfMeta());
    await thumbFor(d);
    renderShelf();
    if (d === curDoc()) { renderTabs(); renderPage(); renderFindList(); }
  }
  renderAll();
  if (!opts.sample) {
    const bad = added.filter(d => d.state === 'failed').length;
    const marks = added.reduce((n, d) => n + (d.state === 'ready' ? docCounts(d).total : 0), 0);
    toast(plural(added.length - bad, 'file') + ' read' + (bad ? ', ' + bad + ' could not be' : '') + '. ' + (marks ? plural(marks, 'thing') + ' to take out, highlighted below.' : 'Nothing found to take out yet: add words to take out, or draw boxes on pages and pictures.'));
  }
}

function loadRulesFile(text) {
  const res = NU.parseRules(text);
  if (!res.ok) { toast(res.notes[0]); return; }
  S.rules = res.rules;
  recomputeAll();
  saveRulesLocally();
  toast('Loaded your saved choices' + (res.notes.length ? ' (' + res.notes.join(' ') + ')' : ''));
}

function wireDrop(zone, input, onFiles) {
  input.addEventListener('change', () => { onFiles(input.files); input.value = ''; });
  const target = zone;
  ['dragenter', 'dragover'].forEach(ev => target.addEventListener(ev, e => { e.preventDefault(); zone.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(ev => target.addEventListener(ev, e => { e.preventDefault(); zone.classList.remove('over'); }));
  target.addEventListener('drop', e => { if (e.dataTransfer && e.dataTransfer.files.length) onFiles(e.dataTransfer.files); });
}

/* --- Drawing boxes on a page or picture --- */
function svgPoint(svg, ev) {
  const pt = svg.createSVGPoint();
  pt.x = ev.clientX; pt.y = ev.clientY;
  const m = svg.getScreenCTM();
  return m ? pt.matrixTransform(m.inverse()) : { x: 0, y: 0 };
}

function viewToUser(x, y) {
  if (!S.view) return [x, y];
  return S.view.convertToPdfPoint(x, y);
}

function wireDesk() {
  const svg = $('#markLayer');
  let drag = null;
  svg.addEventListener('pointerdown', ev => {
    const d = curDoc();
    if (!d || d.state !== 'ready') return;
    const t = ev.target;
    if (!S.drawing) {
      if (t.dataset && t.dataset.key) { toggleFind(d, t.dataset.key); return; }
      if (t.dataset && t.dataset.box) { S.sel = S.sel === t.dataset.box ? null : t.dataset.box; drawMarks(); showBoxTools(); return; }
      return;
    }
    ev.preventDefault();
    const p = svgPoint(svg, ev);
    const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    r.setAttribute('class', 'drag');
    svg.append(r);
    drag = { x: p.x, y: p.y, el: r };
    svg.setPointerCapture(ev.pointerId);
  });
  svg.addEventListener('pointermove', ev => {
    if (!drag) return;
    const p = svgPoint(svg, ev);
    drag.el.setAttribute('x', Math.min(drag.x, p.x)); drag.el.setAttribute('y', Math.min(drag.y, p.y));
    drag.el.setAttribute('width', Math.abs(p.x - drag.x)); drag.el.setAttribute('height', Math.abs(p.y - drag.y));
  });
  const end = ev => {
    if (!drag) return;
    const p = svgPoint(svg, ev);
    const d = curDoc();
    const x0 = Math.min(drag.x, p.x), x1 = Math.max(drag.x, p.x), y0 = Math.min(drag.y, p.y), y1 = Math.max(drag.y, p.y);
    drag.el.remove();
    drag = null;
    if (x1 - x0 < 3 || y1 - y0 < 3) return;
    const a = viewToUser(x0, y0), b = viewToUser(x1, y1);
    const box = { id: 'b' + (++S.seq), page: S.page, rect: [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])], source: 'drawn' };
    d.boxes.push(box);
    S.sel = box.id; S.sealed = null;
    afterMarksChanged();
    showBoxTools();
  };
  svg.addEventListener('pointerup', end);
  svg.addEventListener('pointercancel', () => { if (drag) { drag.el.remove(); drag = null; } });
  $('#readView').addEventListener('click', ev => {
    const m = ev.target.closest('mark');
    if (m && m.dataset.key) toggleFind(curDoc(), m.dataset.key);
  });
  $('#readView').addEventListener('keydown', ev => {
    const m = ev.target.closest && ev.target.closest('mark');
    if (m && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); toggleFind(curDoc(), m.dataset.key); const again = $('mark[data-key="' + CSS.escape(m.dataset.key) + '"]'); if (again) again.focus(); }
  });
  $('#drawToggle').addEventListener('click', () => {
    S.drawing = !S.drawing;
    $('#drawToggle').setAttribute('aria-pressed', String(S.drawing));
    $('#sheet').classList.toggle('drawing', S.drawing);
    $('#viewerHelp').textContent = S.drawing ? 'Drawing: drag over the page to cover anything. Press Escape or the button again to stop.' : 'Click a highlight to keep it readable. Use Draw a box for anything it did not find.';
  });
  $('#prevPage').addEventListener('click', () => { S.page = Math.max(0, S.page - 1); S.sel = null; renderPage(); });
  $('#nextPage').addEventListener('click', () => { const d = curDoc(); S.page = Math.min((d.numPages || 1) - 1, S.page + 1); S.sel = null; renderPage(); });
  $('#modeReview').addEventListener('click', () => setMode('review'));
  $('#modeSealed').addEventListener('click', () => setMode('sealed'));
  $('#boxDelete').addEventListener('click', () => { const d = curDoc(); const b = allBoxes(d).find(x => x.id === S.sel); if (b) deleteBox(d, b); });
  $('#boxEveryPage').addEventListener('click', () => {
    const d = curDoc();
    const b = allBoxes(d).find(x => x.id === S.sel);
    if (!b || d.kind !== 'pdf') { toast('That works on PDFs with more than one page.'); return; }
    const p = d.pages[b.page];
    const v = toViewRect(p.view, b.rect);
    S.rules.templates.push({ x: v[0] / p.w, y: v[1] / p.h, w: (v[2] - v[0]) / p.w, h: (v[3] - v[1]) / p.h, pages: 'all', file: d.name, label: '' });
    d.boxes = d.boxes.filter(x => x.id !== b.id);
    S.sel = null;
    computeFinds(d);
    afterMarksChanged();
    $('#boxTools').hidden = true;
    toast('The same box now covers that place on all ' + d.numPages + ' pages');
    saveRulesLocally();
  });
  document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && S.drawing) { S.drawing = false; $('#drawToggle').setAttribute('aria-pressed', 'false'); $('#sheet').classList.remove('drawing'); $('#viewerHelp').textContent = 'Click a highlight to keep it readable. Use Draw a box for anything it did not find.'; }
    if ((ev.key === 'Delete' || ev.key === 'Backspace') && S.sel && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) { $('#boxDelete').click(); }
  });
}

function showBoxTools() {
  const d = curDoc();
  const b = d && allBoxes(d).find(x => x.id === S.sel);
  $('#boxTools').hidden = !b;
  if (b) {
    $('#boxToolsLabel').textContent = b.source === 'template' ? 'A box on every page' : (b.source === 'marked' ? 'Marked for redaction in another program' : 'The box you drew');
    $('#boxEveryPage').hidden = d.kind !== 'pdf' || d.numPages < 2 || b.source === 'template';
  }
}

function setMode(m) {
  S.mode = m;
  $('#modeReview').classList.toggle('on', m === 'review'); $('#modeReview').setAttribute('aria-pressed', String(m === 'review'));
  $('#modeSealed').classList.toggle('on', m === 'sealed'); $('#modeSealed').setAttribute('aria-pressed', String(m === 'sealed'));
  drawMarks();
  const d = curDoc();
  if (d && (d.kind === 'docx' || d.kind === 'xlsx')) renderReadView(d);
}

/* --- Motion: chapters arrive, the contents follow you, the sheet drifts --- */
function wireMotion() {
  const links = $$('.contents a');
  const chapters = ['lede', 'sending', 'saying', 'hiding', 'sealing', 'checking'].map(id => document.getElementById(id));
  if ('IntersectionObserver' in window) {
    const here = new IntersectionObserver(entries => {
      for (const e of entries) if (e.isIntersecting) links.forEach(a => a.classList.toggle('here', a.dataset.ch === e.target.id));
    }, { rootMargin: '-35% 0px -60% 0px' });
    chapters.forEach(c => here.observe(c));
    if (!REDUCED()) {
      document.documentElement.classList.add('js');
      const arrive = new IntersectionObserver(entries => {
        for (const e of entries) if (e.isIntersecting) { e.target.classList.remove('pending'); e.target.classList.add('arrived'); arrive.unobserve(e.target); }
      }, { rootMargin: '0px 0px -12% 0px' });
      chapters.slice(1).forEach(c => {
        const r = c.getBoundingClientRect();
        if (r.top > window.innerHeight) { c.classList.add('pending'); arrive.observe(c); }
      });
    }
  }
  if (!REDUCED()) {
    // The opening sheet drifts a little slower than the page as you scroll.
    const sheet = $('#xraySheet');
    sheet.classList.add('para');
    let ticking = false;
    window.addEventListener('scroll', () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        const y = Math.min(window.scrollY, 900);
        sheet.style.transform = 'rotate(' + (-0.6 + y * 0.0004) + 'deg) translateY(' + (y * 0.06) + 'px)';
        ticking = false;
      });
    }, { passive: true });
  }
}

function wireForms() {
  $('#wordForm').addEventListener('submit', ev => {
    ev.preventDefault();
    const v = $('#wordInput').value.trim();
    if (!v) return;
    if (!S.rules.words.includes(v)) S.rules.words.push(v);
    $('#wordInput').value = '';
    recomputeAll();
    saveRulesLocally();
    const n = S.docs.reduce((s, d) => s + d.finds.filter(f => f.kind === 'word').length, 0);
    toast('"' + v + '" added. Found ' + plural(n, 'match', 'matches') + ' for your words across the files.');
  });
  $('#keepInput').addEventListener('change', ev => { S.rules.keep = ev.target.value.split('\n').map(s => s.trim()).filter(Boolean); recomputeAll(); saveRulesLocally(); });
  $('#optLabels').addEventListener('change', ev => { S.rules.style.label = ev.target.checked; S.sealed = null; drawMarks(); renderSealSummary(); saveRulesLocally(); });
  $('#optWhite').addEventListener('change', ev => { S.rules.style.fill = ev.target.checked ? 'white' : 'black'; S.sealed = null; renderSealSummary(); saveRulesLocally(); });
  $('#optFlattenAll').addEventListener('change', ev => { S.rules.extras.flattenAll = ev.target.checked; S.sealed = null; renderSealSummary(); saveRulesLocally(); });
  $('#optPng').addEventListener('change', ev => { S.rules.quality.format = ev.target.checked ? 'png' : 'jpeg'; S.sealed = null; renderSealSummary(); saveRulesLocally(); });
  $('#sealBtn').addEventListener('click', sealAll);
  $('#rulesInput').addEventListener('change', async ev => { const f = ev.target.files[0]; if (f) loadRulesFile(await f.text()); ev.target.value = ''; });
  $('#loadAwkward').addEventListener('click', () => { addFiles(sampleFiles('awkward'), { sample: true }); toast('Added the awkward samples. The locked payslip\'s password is "sample".'); });
  wireDrop($('#ledeSlot'), $('#ledeInput'), files => { addFiles(files); document.getElementById('sending').scrollIntoView({ behavior: REDUCED() ? 'auto' : 'smooth' }); });
  wireDrop($('#sending'), $('#addInput'), files => addFiles(files));
  wireDrop($('#checking'), $('#checkInput'), files => addChecks(files));
  let resizeTimer = null;
  window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { renderPage(); if (S.checks[S.checks.length - 1]) drawLede(S.ledeCheck); }, 200); });
}

async function start() {
  wireDesk();
  wireForms();
  wireMotion();
  S.rules = SAMPLE_RULES();
  renderAll();
  try {
    await libs();
  } catch (e) {
    $('#ledeFact').textContent = e.message;
    return;
  }
  // The check sample first, so the opening figure fills in quickly.
  const [chk] = sampleFiles('check');
  const c = await checkFile(chk.name, chk.bytes);
  c.sample = true;
  S.ledeCheck = c;
  S.checks = [c];
  renderChecks();
  await drawLede(c);
  await addFiles(sampleFiles('start'), { sample: true });
  // The screenshot comes with the boxes Mira drew over her account details.
  const shot = S.docs.find(d => d.kind === 'png');
  if (shot) {
    shot.boxes.push({ id: 'b' + (++S.seq), page: 0, rect: [40, 330, 760, 420], source: 'drawn' });
    shot.boxes.push({ id: 'b' + (++S.seq), page: 0, rect: [40, 790, 1040, 880], source: 'drawn' });
  }
  S.cur = 0;
  renderAll();
  renderStatus();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
