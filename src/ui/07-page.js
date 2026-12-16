/* The page itself: dropping files anywhere, the gauge, and settling in. */
function takeFiles(list, where) {
  const all = Array.from(list);
  const kept = all.find(f => /\.json$/i.test(f.name));
  if (kept) openSetUp(kept);
  const files = all.filter(f => !/\.json$/i.test(f.name));
  const lists = where === 'read' ? [] : files.filter(f => /\.(csv|tsv|txt|xlsx|xlsm|xls)$/i.test(f.name));
  const rest = files.filter(f => !lists.includes(f));
  if (lists.length) {
    L.sample = false;
    $('paste').hidden = true;
    $('paste').value = '';
    lists[0].arrayBuffer().then(b => loadList(new Uint8Array(b), lists[0].name));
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
function startGauge() {
  const links = Array.from($('gauge').querySelectorAll('a'));
  const parts = links.map(a => document.querySelector(a.getAttribute('href')));
  let waiting = false;
  const move = () => {
    waiting = false;
    const mid = innerHeight * 0.45;
    let at = 0;
    parts.forEach((p, i) => { if (p.getBoundingClientRect().top <= mid) at = i; });
    const r = parts[at].getBoundingClientRect();
    const within = Math.min(1, Math.max(0, (mid - r.top) / r.height));
    links.forEach((a, i) => (i === at ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current')));
    const a = links[at];
    const b = links[Math.min(at + 1, links.length - 1)];
    const wide = getComputedStyle($('gauge')).flexDirection === 'row';
    if (wide) {
      const x = a.offsetLeft + a.offsetWidth / 2 - 17 + (b.offsetLeft - a.offsetLeft) * within;
      $('float').style.transform = 'translateX(' + x + 'px)';
    } else {
      const y = a.offsetTop + a.offsetHeight / 2 - 6 + (b.offsetTop - a.offsetTop) * within;
      $('float').style.transform = 'translateY(' + y + 'px)';
    }
  };
  const ask = () => { if (!waiting) { waiting = true; requestAnimationFrame(move); } };
  addEventListener('scroll', ask, { passive: true });
  addEventListener('resize', ask);
  move();
}
// Headings and tools slide the last few pixels into place, once.
function startSettling() {
  if (calm() || !('IntersectionObserver' in window)) return;
  const parts = document.querySelectorAll('.head h2,.head p,#how,#ruler,.twocol>*,#list-in,#read-in');
  const seen = new IntersectionObserver(list => {
    for (const e of list) if (e.isIntersecting) { e.target.classList.add('in'); seen.unobserve(e.target); setTimeout(() => e.target.classList.remove('enter', 'in'), 900); }
  }, { rootMargin: '0px 0px -6% 0px' });
  parts.forEach(p => {
    if (p.getBoundingClientRect().top < innerHeight) return;
    p.style.setProperty('--i', Array.from(p.parentNode.children).indexOf(p) % 4);
    p.classList.add('enter');
    seen.observe(p);
  });
  document.documentElement.classList.add('moves');
  // Whatever happens, nothing stays hidden.
  const all = () => parts.forEach(p => p.classList.add('in'));
  addEventListener('beforeprint', all);
  setTimeout(all, 12000);
}

startMake();
startTest();
startPrint();
startDrops();
startList();
startRead().catch(() => drawRead());
startGauge();
startSettling();
