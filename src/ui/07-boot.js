// ---------------------------------------------------------------- title block, lede, motion, start-up

function renderTitleBlock() {
  $('#tb-project').textContent = S.sampleName + (S.sample ? ' (sample)' : '');
  const st = $('#tb-status');
  st.replaceChildren();
  if (!S.plan || !S.plan.templates.length) { st.textContent = S.list ? 'Next: your letter' : 'Next: your list'; return; }
  const c = S.plan.counts;
  const left = S.plan.proof.filter((p) => !S.checked.has(p.id)).length;
  st.append(h('b', String(c.included)), ' ready', c.held > c.grouped ? `, ${c.held - c.grouped} held back` : '',
    c.errors ? h('span.warn', `, ${plural(c.errors, 'gap')} to fill`) : left ? `, ${words(left)} to proofread` : ', proofs checked');
}

function renderLede() {
  const p = $('#lede-result');
  $('.start-btn[for=pick-any]').textContent = S.sample ? 'Start with your own letter and list' : 'Bring in another file';
  if (!S.plan || !S.plan.templates.length) { p.textContent = S.list ? `${S.listFile.name} is in. Now it needs a letter.` : 'Your letter is in. Now it needs a list of people.'; return; }
  const c = S.plan.counts;
  const docs = S.plan.templates.filter((t) => t.kind !== 'email' && !(t.kind === 'docx' && t.hasNext));
  const first = docs[0];
  const what = first ? `${c.included} ${pluralLabel(first, c.included)}` : `${plural(c.emails, 'email draft')}`;
  if (S.sample) {
    p.replaceChildren('On the invented sample, a case competition’s sign-up sheet, it made ', h('b', what), c.held === 2 && c.heldTests && c.heldDuplicates ? ' and held back the two rows that would have gone wrong: a test entry and a double sign-up.' : ` and left out ${plural(c.held, 'row')}.`);
  } else {
    p.replaceChildren(`From ${S.listFile ? S.listFile.name : 'your list'}: `, h('b', `${plural(c.included, 'person', 'people')} ready`), c.held > c.grouped ? `, ${words(c.held - c.grouped)} held back on sheet A2.` : '.', c.errors ? ` ${plural(c.errors, 'gap')} still to fill on sheet A1.` : '');
  }
}

function setupScrollSpy() {
  if (!('IntersectionObserver' in window)) return;
  const links = $$('.tb-sheets a');
  const seen = new Map();
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) seen.set(en.target.id, en.intersectionRatio);
    let best = null, ratio = 0;
    for (const [id, r] of seen) if (r > ratio) { ratio = r; best = id; }
    links.forEach((a) => a.setAttribute('aria-current', a.dataset.sheet === best ? 'true' : 'false'));
  }, { threshold: [0, 0.1, 0.25, 0.5, 0.75] });
  $$('.sheet').forEach((s) => io.observe(s));
}

// Section entrances: the heading is drawn in from the left and the inner
// frame settles, once, as each sheet reaches the screen. Content is never
// hidden; without JavaScript or with reduced motion nothing moves.
function setupMotion() {
  if (REDUCED || !('IntersectionObserver' in window)) { $$('.sheet').forEach((s) => s.classList.add('seen')); return; }
  document.documentElement.classList.add('anim');
  const sheets = $$('.sheet');
  const vh = window.innerHeight;
  for (const s of sheets) if (s.getBoundingClientRect().top > vh * 0.85) s.classList.add('pre');
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      en.target.classList.remove('pre');
      if (!en.target.classList.contains('seen')) {
        en.target.classList.add('seen');
        if (en.target.id === 'a1') { calloutsDrawn = false; drawCallouts(); }
        if (en.target.id === 'a3') renderA3({ fan: true });
      }
      io.unobserve(en.target);
    }
  }, { threshold: 0.12 });
  sheets.forEach((s) => io.observe(s));
  window.addEventListener('beforeprint', () => sheets.forEach((s) => s.classList.remove('pre')));
}

// The greeting flicks through the first names in the list, slowing as it
// lands back on the field itself. Any key, click or scroll stops it at once.
function riffle() {
  const chip = $('#riffle');
  if (REDUCED || !S.plan) return;
  const names = includedEntries().map((e) => e.values[M.fieldKey('First name')] || M.firstWord(e.person.label)).filter(Boolean).slice(0, 9);
  if (names.length < 3) return;
  const delays = [70, 60, 60, 65, 75, 90, 110, 135, 160];
  let i = 0, timer = null;
  const stop = () => { clearTimeout(timer); chip.textContent = '«First name»'; chip.classList.remove('named'); ['keydown', 'pointerdown', 'wheel', 'touchstart'].forEach((ev) => window.removeEventListener(ev, stop)); };
  ['keydown', 'pointerdown', 'wheel', 'touchstart'].forEach((ev) => window.addEventListener(ev, stop, { passive: true }));
  const next = () => {
    if (i >= names.length) { stop(); return; }
    chip.textContent = names[i];
    chip.classList.add('named');
    timer = setTimeout(next, delays[i++]);
  };
  timer = setTimeout(next, 250);
}

async function boot() {
  try {
    const [reg, bold] = await Promise.all([lib('archivo'), lib('archivo-bold')]);
    S.metrics.archivo = M.fontMetrics(reg);
    S.metrics['archivo-bold'] = M.fontMetrics(bold);
  } catch (e) {
    console.warn('Fonts for PDFs could not be unpacked:', e.message);
  }
  const savedOutputs = recall('outputs');
  if (savedOutputs) Object.assign(S.outputs, savedOutputs);
  await loadSample();
  for (const k of ['pattern', 'layout', 'emailFrom']) { const v = recall(k); if (v) S.settings[k] = v; }
  setupDrop();
  recompute({ fresh: false });
  setupScrollSpy();
  setupMotion();
  riffle();
  let rt;
  window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { drawCallouts(); markHeldRows(); }, 150); });
  $('#schedule-wrap').addEventListener('scroll', () => { clearTimeout(rt); rt = setTimeout(markHeldRows, 100); }, { passive: true });
  document.body.dataset.ready = 'true';
}

boot().catch((e) => {
  console.error(e);
  const box = h('div.error-box', { role: 'alert' }, h('b', 'The page could not start. '), e.message || String(e));
  $('.lede').append(box);
});
