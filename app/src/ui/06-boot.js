/* Starting up: the samples are read before the first paint settles, files can
   be dropped anywhere, the panel follows the sheet in view, and the paper
   feeds in as each sheet arrives (unless motion is turned down). */

function sampleItems(list) {
  return list.map(function (s) { return { name: s.name, bytes: CF.unbase64(s.data) }; });
}

function boot() {
  const layouts = store('layouts');
  if (layouts && typeof layouts === 'object') S.layouts = layouts;
  const remembered = store('format');
  if (remembered && FORMATS.some(function (f) { return f.id === remembered; })) S.out.preset = remembered;
  if (motionOk()) document.body.classList.add('motion');
  // the samples: read at once so the first screen shows real results
  const items = sampleItems(window.CF_SAMPLES.main);
  for (const it of items) {
    const f = { name: it.name, key: CF.fileKey(it.bytes), bytes: it.bytes, password: '' };
    readOne(f);
    S.files.push(f);
  }
  refresh();

  const n = window.CF_SAMPLES.awkward.length;
  const words = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen', 'Twenty'];
  $('awkward-count').textContent = (words[n] || String(n)) + ' more';
  const input = $('file-input');
  $('feed-button').addEventListener('click', function () { input.click(); });
  input.addEventListener('change', function () { filesFromInput(input.files); input.value = ''; });
  $('awkward-button').addEventListener('click', function () {
    S.sample = true;
    feed(sampleItems(window.CF_SAMPLES.awkward), { after: function () { $('sheet-in').scrollIntoView({ behavior: motionOk() ? 'smooth' : 'auto', block: 'start' }); } });
  });

  let depth = 0;
  const hasFiles = function (e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0; };
  document.addEventListener('dragenter', function (e) { if (!hasFiles(e)) return; depth++; document.body.classList.add('is-dragging'); });
  document.addEventListener('dragleave', function () { depth = Math.max(0, depth - 1); if (!depth) document.body.classList.remove('is-dragging'); });
  document.addEventListener('dragover', function (e) { if (hasFiles(e)) e.preventDefault(); });
  document.addEventListener('drop', function (e) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    document.body.classList.remove('is-dragging');
    filesFromInput(e.dataTransfer.files);
  });

  // the printed check report shows every note, folded or not
  let reopened = [];
  window.addEventListener('beforeprint', function () {
    reopened = Array.prototype.filter.call(document.querySelectorAll('details.stmt-more'), function (d) { return !d.open; });
    reopened.forEach(function (d) { d.open = true; });
  });
  window.addEventListener('afterprint', function () { reopened.forEach(function (d) { d.open = false; }); reopened = []; });

  // the panel lights the key for the sheet in view
  const keys = document.querySelectorAll('.panel-keys a');
  if ('IntersectionObserver' in window) {
    const seen = new Map();
    const io = new IntersectionObserver(function (entries) {
      for (const en of entries) seen.set(en.target.id, en.isIntersecting ? en.intersectionRatio : 0);
      let best = null, bestR = 0;
      for (const [id, r] of seen) if (r > bestR) { bestR = r; best = id; }
      keys.forEach(function (k) { k.classList.toggle('here', best && k.getAttribute('href') === '#' + best); });
    }, { threshold: [0, 0.15, 0.4, 0.7] });
    ['sheet-in', 'sheet-rows', 'sheet-map', 'sheet-out'].forEach(function (id) { io.observe($(id)); });

    if (motionOk()) {
      const feedIo = new IntersectionObserver(function (entries) {
        for (const en of entries) {
          if (en.isIntersecting) { en.target.classList.add('feeding'); feedIo.unobserve(en.target); }
        }
      }, { threshold: 0.08 });
      document.querySelectorAll('.sheet:not(.sheet-open), .perf').forEach(function (n) {
        const r = n.getBoundingClientRect();
        if (r.top > window.innerHeight) feedIo.observe(n);
      });
    }
  }
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
