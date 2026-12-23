// ---------------------------------------------------------------------------
// Views, keyboard, motion and start-up

const VIEWS = { read: 'tab-read', encl: 'tab-encl', keep: 'tab-keep', in: 'tab-in' };
let current = 'read';

function updateCounts() {
  $('#n-read').textContent = S.uniq.length ? S.uniq.length.toLocaleString('en-GB') : '';
  let files = 0;
  const seen = new Set();
  for (const i of S.uniq) for (const a of CC.visibleAttachments(S.msgs[i])) { const k = a.size + ':' + a.name; if (!seen.has(k)) { seen.add(k); files++; } }
  $('#n-encl').textContent = files ? String(files) : '';
  const kept = S.uniq.filter(i => S.keep.has(S.msgs[i]._key)).length;
  $('#n-keep').textContent = kept ? kept + ' marked' : '';
  $('#n-in').textContent = S.files.length ? plural(S.files.length, 'file') : '';
}

function renderAll() {
  renderScene();
  updateCounts();
  renderChips();
  renderList();
  renderSheet(true);
  renderEncl(true);
  if (current === 'encl') renderEnclView();
  if (current === 'keep') renderKeepView();
  if (current === 'in') renderInView();
}

function showView(name) {
  current = name;
  for (const v in VIEWS) {
    const tab = $('#' + VIEWS[v]);
    const on = v === name;
    tab.setAttribute('aria-selected', on ? 'true' : 'false');
    tab.tabIndex = on ? 0 : -1;
    $('#view-' + v).hidden = !on;
  }
  if (name === 'encl') renderEnclView();
  if (name === 'keep') renderKeepView();
  if (name === 'in') renderInView();
  if (name === 'read') { renderSheet(false); renderEncl(false); }
  observeShifts();
}

// Choosing a view brings its top up under the tabs, which stay in reach while you scroll.
function toViewTop() {
  const top = Math.round($('#main').getBoundingClientRect().top + window.scrollY - $('.tabs').offsetHeight);
  if (Math.abs(window.scrollY - top) > 2) window.scrollTo({ top, behavior: reduced() ? 'auto' : 'smooth' });
}

function wireTabs() {
  const names = Object.keys(VIEWS);
  names.forEach((v, k) => {
    const tab = $('#' + VIEWS[v]);
    tab.addEventListener('click', () => { hideToast(); showView(v); toViewTop(); });
    tab.addEventListener('keydown', e => {
      let to = null;
      if (e.key === 'ArrowRight') to = names[(k + 1) % names.length];
      if (e.key === 'ArrowLeft') to = names[(k + names.length - 1) % names.length];
      if (e.key === 'Home') to = names[0];
      if (e.key === 'End') to = names[names.length - 1];
      if (to) { e.preventDefault(); showView(to); toViewTop(); $('#' + VIEWS[to]).focus({ preventScroll: true }); }
    });
  });
}

function wireKeys() {
  let qTimer = null;
  $('#q').addEventListener('input', e => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => { S.query = e.target.value; S.listLimit = 150; renderList(); }, 120);
  });
  $('#folder-sel').addEventListener('change', e => { S.chip = e.target.value || 'all'; S.listLimit = 150; renderChips(); renderList(); });
  $('#mlist').addEventListener('keydown', e => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const rows = $$('#mlist .mrow');
    const at = rows.indexOf(document.activeElement);
    if (at < 0) return;
    e.preventDefault();
    const next = rows[Math.max(0, Math.min(rows.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))];
    next.focus();
    selectMsg(+next.dataset.i);
    const again = $$('#mlist .mrow').find(r => +r.dataset.i === +next.dataset.i);
    if (again) again.focus();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeLook();
    if (e.key === '/' && current === 'read' && !/input|textarea|select/i.test(document.activeElement.tagName)) { e.preventDefault(); $('#q').focus(); }
  });
  // Turning a phone or resizing across the breakpoint refolds the choices; a "Kept" slip stays where it is.
  let wasPhone = onPhone(), turnTimer = null;
  window.matchMedia('(max-width: 860px)').addEventListener('change', () => {
    clearTimeout(turnTimer);
    turnTimer = setTimeout(() => {
      if (onPhone() === wasPhone) return;
      wasPhone = onPhone();
      const done = $('#done-box .done');
      if (current === 'keep') { renderKeepView(); if (done && $('#done-box')) $('#done-box').append(done); }
      if (current === 'encl') renderEnclView();
    }, 150);
  });
  $('#toast').addEventListener('click', hideToast);
  // Tabbing past the preview comes back to its buttons rather than leaving them behind.
  $('#look-end').addEventListener('focus', () => $('#look-save').focus());
  $('#look-close').addEventListener('click', closeLook);
  $('#look-save').addEventListener('click', () => { if ($('#look')._att) saveAtt($('#look')._att); });
  $('#look').addEventListener('click', e => { if (e.target.id === 'look') closeLook(); });
  $('#rail-toggle').addEventListener('click', () => {
    const rail = $('.rail');
    const open = !rail.classList.contains('open');
    rail.classList.toggle('open', open);
    $('#rail-toggle').setAttribute('aria-expanded', open ? 'true' : 'false');
  });
}

// Sections below the fold drift in sideways as they arrive. Nothing is ever
// hidden: they are fully visible, only nudged, so print and screenshots are whole.
let shiftObserver = null;
function observeShifts() {
  if (reduced() || !('IntersectionObserver' in window)) return;
  if (!shiftObserver) {
    shiftObserver = new IntersectionObserver(entries => {
      for (const en of entries) {
        if (en.isIntersecting) { en.target.classList.add('settled'); shiftObserver.unobserve(en.target); }
      }
    }, { rootMargin: '0px 0px -40px 0px' });
  }
  const vh = window.innerHeight || 800;
  $$('.view:not([hidden]) .slip, .view:not([hidden]) .choice, .view:not([hidden]) .files tr').forEach(el => {
    if (el.dataset.shift) return;
    el.dataset.shift = '1';
    if (el.getBoundingClientRect().top > vh) { el.classList.add('nudged'); shiftObserver.observe(el); }
  });
}

function selectOpening() {
  const first = S.msgs.findIndex(m => m._file === 0);
  if (first >= 0) S.sel = S.uniq.indexOf(first) >= 0 ? first : copiesOf(first)[0];
  renderAll();
}

async function init() {
  if (!reduced()) document.documentElement.classList.add('js-anim');
  wireTabs();
  wireIntake();
  wireKeys();
  await loadSamples(false);
  selectOpening();
}

init();
})();
