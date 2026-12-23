/* Starting up: the samples are read before the first paint settles, files can
   be dropped anywhere, and the printer's keys wind the paper
   from sheet to sheet (unless motion is turned down). */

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
    feed(sampleItems(window.CF_SAMPLES.awkward), { after: function () { showSheet('sheet-in', { focus: true }); } });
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
  let reopened = [], was = null;
  window.addEventListener('beforeprint', function () {
    // and every month of the account, not only the page of rows in view
    was = { month: S.view.month, limit: S.view.limit };
    S.view.month = 'all'; S.view.limit = Infinity;
    renderRows();
    reopened = Array.prototype.filter.call(document.querySelectorAll('details.stmt-more'), function (d) { return !d.open; });
    reopened.forEach(function (d) { d.open = true; });
  });
  window.addEventListener('afterprint', function () { reopened.forEach(function (d) { d.open = false; }); reopened = []; if (was) { Object.assign(S.view, was); was = null; renderRows(); } });

  // every link to a sheet winds the paper to it; the browser's Back does too
  document.addEventListener('click', function (e) {
    const link = e.target.closest && e.target.closest('a[href^="#sheet-"]');
    if (!link || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    showSheet(link.getAttribute('href').slice(1), { focus: !link.closest('.panel-keys') });
  });
  const fromHash = function () { showSheet(location.hash.slice(1) || 'sheet-open', { fromHash: true, still: true }); };
  window.addEventListener('popstate', fromHash);
  if (location.hash) fromHash();

  if ('ResizeObserver' in window) new ResizeObserver(drawWires).observe($('turn'));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(drawWires);
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
