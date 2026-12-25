// ---------------------------------------------------------------- the way round the job, and motion
function renderRail() {
  const plan = S.plan;
  $('#railPages').textContent = S.pages.filter((p) => p.kind !== 'blank').length + ' in';
  $('#railSheets').textContent = plan ? M.plural(plan.counts.paperSheets, 'sheet') : 'none';
  $('#railPrinter').textContent = S.made ? 'saved' : 'to do';
}

function watchSections() {
  const links = $$('#rail a');
  if (!('IntersectionObserver' in window)) return;
  const seen = new IntersectionObserver((entries) => {
    entries.forEach((en) => {
      if (en.isIntersecting) {
        links.forEach((a) => a.classList.toggle('here', a.dataset.step === en.target.id));
      }
    });
  }, { rootMargin: '-45% 0px -50% 0px' });
  $$('.leaf').forEach((leaf) => seen.observe(leaf));
  const top = new IntersectionObserver((entries) => {
    entries.forEach((en) => { if (en.isIntersecting) links.forEach((a) => a.classList.remove('here')); });
  }, { rootMargin: '-40% 0px -55% 0px' });
  top.observe($('#top'));
  if (reduceMotion) return;
  // sheets unfold on their hinge as they arrive (they are only tilted, never hidden)
  const leaves = $$('.leaf');
  const unfold = new IntersectionObserver((entries) => {
    entries.forEach((en) => {
      if (en.isIntersecting) { en.target.classList.add('in'); en.target.classList.remove('pre'); unfold.unobserve(en.target); }
    });
  }, { rootMargin: '0px 0px -12% 0px' });
  leaves.forEach((leaf) => {
    const r = leaf.getBoundingClientRect();
    if (r.top > window.innerHeight) { leaf.classList.add('pre'); unfold.observe(leaf); }
  });
}

// the sheets under the top one drift at slightly different speeds as the page scrolls
function parallax() {
  if (reduceMotion) return;
  const mid = $('#stack .mid'); const far = $('#stack .far');
  let ticking = false;
  const apply = () => {
    ticking = false;
    const y = Math.min(window.scrollY, 700);
    mid.style.translate = '0 ' + (y * 0.035).toFixed(1) + 'px';
    far.style.translate = '0 ' + (y * 0.075).toFixed(1) + 'px';
  };
  window.addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(apply); } }, { passive: true });
}

// ---------------------------------------------------------------- start
function bind() {
  $('#pick').addEventListener('change', (e) => { addFiles(e.target.files); e.target.value = ''; });
  $$('#jobs input').forEach((r) => r.addEventListener('change', () => { if (r.checked) setJob(r.value); }));
  $('#turnOver').addEventListener('click', () => setHeroFace(S.heroFace === 'front' ? 'back' : 'front'));
  $('#awkward').addEventListener('change', (e) => { if (e.target.value) loadAwkward(e.target.value); e.target.value = ''; });
  $('#addBlank').addEventListener('click', addBlankAtEnd);
  $('#backToSample').addEventListener('click', () => { S.files = []; S.rejected = []; loadSample(S.job); status(''); });
  $('#resetOrder').addEventListener('click', resetOrder);
  $('#showNums').addEventListener('change', () => renderProofs(drawToken));
  $('#make').addEventListener('click', makePrintFile);
  $('#testSheet').addEventListener('click', makeTestSheet);
  $('#saveJob').addEventListener('click', saveJob);
  $('#openJob').addEventListener('change', (e) => { if (e.target.files[0]) openJobFile(e.target.files[0]); e.target.value = ''; });
  $('#manual').addEventListener('change', (e) => { S.printing.manual = e.target.checked; S.made = null; renderPrinter(); renderRail(); });
  $('#reverseBacks').addEventListener('change', (e) => { S.printing.reverseBacks = e.target.checked; S.made = null; renderPrinter(); });
  $('#turnBacks').addEventListener('change', (e) => { S.printing.turnBacks = e.target.checked; S.made = null; renderPrinter(); });
  $('#viewerClose').addEventListener('click', closeViewer);
  $('#viewerPrev').addEventListener('click', () => stepViewer(-1));
  $('#viewerNext').addEventListener('click', () => stepViewer(1));
  $('#viewerFace').addEventListener('click', () => {
    const side = S.plan.sides[viewerSide];
    const other = S.plan.sides.findIndex((s, i) => i !== viewerSide && s.sheet === side.sheet && s.part === side.part);
    if (other >= 0) { viewerSide = other; drawViewer(); }
  });
  $('#viewer').addEventListener('click', (e) => { if (e.target.id === 'viewer') closeViewer(); });
  document.addEventListener('keydown', (e) => {
    if ($('#viewer').hidden) return;
    if (e.key === 'Escape') closeViewer();
    if (e.key === 'ArrowRight') stepViewer(1);
    if (e.key === 'ArrowLeft') stepViewer(-1);
    if (e.key === 'Tab') {
      const f = $$('#viewer button:not([hidden])');
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });
  // drop files anywhere on the page
  let depth = 0;
  document.addEventListener('dragenter', (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0) { depth += 1; document.body.classList.add('dragging'); } });
  document.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) document.body.classList.remove('dragging'); });
  document.addEventListener('dragover', (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0) e.preventDefault(); });
  document.addEventListener('drop', (e) => {
    if (!e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault();
    depth = 0; document.body.classList.remove('dragging');
    addFiles(e.dataTransfer.files);
  });
  let resizeTimer = null;
  let lastWidth = window.innerWidth;
  window.addEventListener('resize', () => {
    if (Math.abs(window.innerWidth - lastWidth) < 40) return;
    lastWidth = window.innerWidth;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => refresh(true), 250);
  });
  const sel = $('#awkward');
  const labels = {
    'programme-saved-as-spreads.pdf': 'a programme saved as spreads',
    'handbook-locked.pdf': 'a PDF locked against changes',
    'quiz-flyer-with-bleed.pdf': 'a flyer with bleed and crop marks',
    'scanned-letter-sideways.pdf': 'a scan stored sideways',
    'phone-photo-sideways.jpg': 'a phone photo taken on its side',
    'programme-cut-short.pdf': 'a download that stopped part way',
    'not-really-a.pdf': 'a web page saved as .pdf',
  };
  samplesData().awkward.forEach((a) => sel.appendChild(el('option', { value: a.name, text: labels[a.name] || a.name })));
}

async function start() {
  if (!reduceMotion) document.documentElement.classList.add('motion');
  drawThumbprint();
  bind();
  watchSections();
  parallax();
  renderRail();
  try {
    await loadSample('booklet');
  } catch (e) {
    status('The PDF tools could not start in this browser: ' + (e && e.message ? e.message : e), true);
  }
}
start();
