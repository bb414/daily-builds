// --- wiring: buttons, keyboard, drag and drop, and the first draw ---------------------------

(function boot() {
  $$('#tabs [role=tab]').forEach(function (tab, i, all) {
    tab.addEventListener('click', function () { show(tab.getAttribute('data-view')); });
    tab.addEventListener('keydown', function (ev) {
      let j = null;
      if (ev.key === 'ArrowRight') j = (i + 1) % all.length;
      if (ev.key === 'ArrowLeft') j = (i - 1 + all.length) % all.length;
      if (ev.key === 'Home') j = 0;
      if (ev.key === 'End') j = all.length - 1;
      if (j != null) { ev.preventDefault(); all[j].focus(); show(all[j].getAttribute('data-view'), { keepScroll: true }); }
    });
  });
  const input = $('#file-input');
  $('#open-btn').addEventListener('click', function () { input.click(); });
  input.addEventListener('change', function () { readFiles(input.files); input.value = ''; });
  const panel = $('#paste-panel'), pbtn = $('#paste-btn');
  pbtn.addEventListener('click', function () {
    const open = panel.hidden;
    panel.hidden = !open;
    pbtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) { anim(panel, [{ opacity: 0, transform: 'scaleY(0.92)' }, { opacity: 1, transform: 'none' }], { duration: 200, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' }); $('#paste-text').focus(); }
  });
  $('#paste-cancel').addEventListener('click', function () { panel.hidden = true; pbtn.setAttribute('aria-expanded', 'false'); pbtn.focus(); });
  panel.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') { panel.hidden = true; pbtn.setAttribute('aria-expanded', 'false'); pbtn.focus(); } });
  $('#paste-go').addEventListener('click', function () { const t = $('#paste-text').value; panel.hidden = true; pbtn.setAttribute('aria-expanded', 'false'); addPasted(t); $('#paste-text').value = ''; });
  $('#set-rest').addEventListener('change', function () { app.state.settings.restHours = +this.value; rebuild(false); });
  $('#set-region').addEventListener('change', function () { app.state.settings.region = this.value; rebuild(false); });
  $('#set-tz').addEventListener('change', function () { app.state.settings.tz = this.value; rebuild(false); toast('Times are now read and written in ' + this.value + '.'); });
  $('#save-project').addEventListener('click', function () {
    download(fileBase() + '.pencilled.json', M.session.toProject(app.state), 'application/json');
    toast('Saved the project. Open it here next time to carry on, with your fixes and what you sent.');
  });
  // drop anywhere
  const drop = $('#drop');
  let depth = 0;
  window.addEventListener('dragenter', function (ev) { if (ev.dataTransfer && Array.prototype.indexOf.call(ev.dataTransfer.types || [], 'Files') >= 0) { depth++; drop.hidden = false; } });
  window.addEventListener('dragleave', function () { depth = Math.max(0, depth - 1); if (!depth) drop.hidden = true; });
  window.addEventListener('dragover', function (ev) { ev.preventDefault(); });
  window.addEventListener('drop', function (ev) {
    ev.preventDefault(); depth = 0; drop.hidden = true;
    if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) readFiles(ev.dataTransfer.files, app.view === 'changes' ? 'previous' : null);
  });
  // pasting straight onto the page (not into a field) reads it too
  window.addEventListener('paste', function (ev) {
    const t = ev.target;
    if (t && (t.tagName === 'TEXTAREA' || t.tagName === 'INPUT')) return;
    const text = ev.clipboardData && ev.clipboardData.getData('text/plain');
    if (text && text.trim().split('\n').length >= 2) { ev.preventDefault(); addPasted(text); }
  });
  let rt = null;
  window.addEventListener('resize', function () { clearTimeout(rt); rt = setTimeout(function () { if (app.view === 'sheet') { const s = currentSource(); drawLifted(s, s ? app.built.per[s.id] : null); drawMarks(s, s ? app.built.per[s.id] : null, false); } }, 120); });
  const paper = $('#paper');
  paper.addEventListener('scroll', function () { const s = currentSource(); drawMarks(s, s ? app.built.per[s.id] : null, false); });
  loadPack('rota');
  placeSwipe($('#tab-sheet'), false);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { const s = currentSource(); drawMarks(s, s ? app.built.per[s.id] : null, false); });
})();
