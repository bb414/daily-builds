/* The page itself: dropping files anywhere, the gauge, and settling in. */
function takeFiles(list, where) {
  const all = Array.from(list);
  const kept = all.find(f => /\.json$/i.test(f.name));
  if (kept) openSetUp(kept);
  const files = all.filter(f => !/\.json$/i.test(f.name));
  const lists = where === 'read' ? [] : files.filter(f => /\.(csv|tsv|txt|xlsx|xlsm|xls)$/i.test(f.name));
  const rest = files.filter(f => !lists.includes(f));
  if (lists.length) {
    $('paste').hidden = true;
    $('paste').value = '';
    lists[0].arrayBuffer().then(b => loadList(new Uint8Array(b), lists[0].name, true));
    $('list').scrollIntoView();
  }
  if (rest.length) {
    $('read').scrollIntoView();
    readFiles(rest);
  }
}
function startDrops() {
  let depth = 0;
  const veil = $('dropveil');
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
  addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; veil.hidden = false; } });
  addEventListener('dragleave', e => { if (hasFiles(e) && --depth <= 0) { depth = 0; veil.hidden = true; } });
  addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener('drop', e => {
    depth = 0;
    veil.hidden = true;
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (e.dataTransfer.files.length) takeFiles(e.dataTransfer.files);
  });
  addEventListener('paste', e => {
    const files = e.clipboardData && Array.from(e.clipboardData.files || []);
    if (files && files.length && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) { e.preventDefault(); takeFiles(files); }
  });
}
// The red float slides along the lane rope to the part you are in.
function startGauge() {
  const links = Array.from($('gauge').querySelectorAll('a'));
  const parts = links.map(a => document.querySelector(a.getAttribute('href')));
  let waiting = false;
  const move = () => {
    waiting = false;
    const mid = innerHeight * 0.45;
    let at = 0;
    parts.forEach((p, i) => { if (p.getBoundingClientRect().top <= mid) at = i; });
    links.forEach((a, i) => (i === at ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current')));
    const a = links[at];
    $('float').style.transform = 'translateX(' + (a.offsetLeft + a.offsetWidth / 2 - 24) + 'px)';
    if (!calm()) $('sun').style.transform = 'translateY(' + Math.min(scrollY, 1200) * 0.28 + 'px)';
  };
  const ask = () => { if (!waiting) { waiting = true; requestAnimationFrame(move); } };
  addEventListener('scroll', ask, { passive: true });
  addEventListener('resize', ask);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(ask);
  move();
}
// On a phone the longer workings start folded, a press away.
function startFolds() {
  if (NARROW()) for (const id of ['wear', 'list-more']) $(id).open = false;
  // The knocked code is drawn to the width it has, so draw it when it shows.
  $('wear').addEventListener('toggle', () => { if ($('wear').open && $('knock-code') && S.code) drawKnocked($('knock-code')); });
}

startFolds();
startMake();
startTest();
startPrint();
startDrops();
startList();
startRead().catch(() => drawRead());
startGauge();
