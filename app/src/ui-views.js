/* ---------- Views ---------- */

const GROUP_ORDER = ['covered', 'word', 'iban', 'card', 'cardend', 'sortcode', 'account', 'ni', 'nhs', 'dob', 'ref', 'email', 'phone', 'name', 'address', 'postcode', 'txn', 'money', 'date', 'url', 'ip'];

function kindShort(k) { return (NU.KIND_BY_ID[k] || { short: k }).short; }

function recomputeAll() {
  for (const d of S.docs) computeFinds(d);
  S.sealed = null;
  renderAll();
}

function renderAll() { keepFocus(drawAll); }

function drawAll() {
  renderPurposes();
  renderShelf();
  renderTabs();
  renderPage();
  renderWords();
  renderStatement();
  renderFindList();
  renderKinds();
  renderExtras();
  renderSealSummary();
  renderStatus();
}

/* --- Who it is for --- */
function renderPurposes() {
  const box = $('#purposes');
  if (!box.children.length || box.dataset.p !== S.rules.purpose) {
    box.querySelectorAll('.purpose').forEach(x => x.remove());
    for (const p of NU.PURPOSES) {
      const id = 'pur-' + p.id;
      box.append(h('label', { class: 'purpose', for: id, title: p.label },
        h('input', { type: 'radio', name: 'purpose', id, value: p.id, checked: S.rules.purpose === p.id, onchange: () => {
          S.rules.purpose = p.id;
          S.rules.kinds = NU.kindsForPurpose(p.id);
          S.rules.statement = p.statement;
          forgetKeptRows();
          recomputeAll();
          saveRulesLocally();
        } }),
        h('span', null, p.short)));
    }
    box.dataset.p = S.rules.purpose;
  }
  const p = NU.PURPOSE_BY_ID[S.rules.purpose];
  $('#purposeNote').textContent = p ? p.note : '';
}

/* --- The files --- */
function docMeta(d) {
  if (d.state === 'reading') return [h('span', null, 'Reading' + (d.progress ? ' ' + Math.round(d.progress * 100) + '%' : '') + '...')];
  if (d.state === 'locked' || d.state === 'failed') return [];
  const c = docCounts(d);
  const bits = [];
  const what = d.kind === 'pdf' ? plural(d.numPages, 'page') : (d.kind === 'docx' ? 'Word document' : (d.kind === 'xlsx' ? 'Excel workbook' : 'picture, ' + d.w + ' by ' + d.h));
  bits.push(h('span', null, what + ', ' + fmtBytes(d.size)));
  bits.push(h('span', { class: 'n' }, c.total ? c.total + ' to take out' : 'nothing marked yet'));
  const risky = (d.inventory || []).filter(i => i.risk === 'high').length;
  if (risky) bits.push(h('span', { class: 'warn' }, plural(risky, 'hidden risk')));
  return bits;
}

async function thumbFor(d) {
  if (d.thumb !== undefined) return d.thumb;
  d.thumb = null;
  try {
    if (d.kind === 'pdf' && d.pdf) {
      const page = await d.pdf.getPage(1);
      const v = page.getViewport({ scale: 1 });
      const c = document.createElement('canvas');
      await renderToCanvas(page, 300 / v.width, c, true);
      d.thumb = c.toDataURL('image/jpeg', 0.8);
    } else if ((d.kind === 'docx' || d.kind === 'xlsx') && d.state === 'ready') {
      // A small page of the document's own words, so it is recognisable.
      const c = document.createElement('canvas');
      c.width = 300; c.height = 200;
      const x = c.getContext('2d');
      x.fillStyle = '#fff'; x.fillRect(0, 0, 300, 200);
      x.fillStyle = '#3b4480'; x.font = '9px sans-serif';
      let y = 18;
      if (d.kind === 'docx') {
        const words = (d.readParts && d.readParts[0] ? d.readParts[0].paras : []).filter(t => t.trim());
        for (const para of words) {
          let line = '';
          for (const w of para.split(/\s+/)) {
            if (x.measureText(line + ' ' + w).width > 270) { x.fillText(line, 16, y); y += 11; line = w; if (y > 195) break; }
            else line = line ? line + ' ' + w : w;
          }
          if (y > 195) break;
          x.fillText(line, 16, y); y += 15;
        }
      } else if (d.book && d.book.sheets[0]) {
        const sh = d.book.sheets[0];
        x.strokeStyle = '#d7d9ee';
        for (let r = 0; r < 14; r++) { x.beginPath(); x.moveTo(8, 8 + r * 14); x.lineTo(292, 8 + r * 14); x.stroke(); }
        for (let col = 0; col < 5; col++) { x.beginPath(); x.moveTo(8 + col * 57, 8); x.lineTo(8 + col * 57, 190); x.stroke(); }
        for (const cell of sh.cells) if (cell.row <= 13 && cell.col <= 5 && cell.text) x.fillText(cell.text.slice(0, 11), 11 + (cell.col - 1) * 57, 18 + (cell.row - 1) * 14);
      }
      d.thumb = c.toDataURL('image/png');
    } else if (d.img) {
      const c = document.createElement('canvas');
      const s = 300 / d.w;
      c.width = 300; c.height = Math.round(d.h * s);
      c.getContext('2d').drawImage(d.img, 0, 0, c.width, c.height);
      d.thumb = c.toDataURL('image/jpeg', 0.8);
    }
  } catch (e) { d.thumb = null; }
  return d.thumb;
}

function renderShelf() {
  const shelf = $('#shelf');
  const keep = new Map($$('.file', shelf).map(li => [li.dataset.id, li]));
  shelf.textContent = '';
  S.docs.forEach((d, i) => {
    const li = h('li', { class: 'file' + (i === S.cur ? ' current' : '') + (keep.has(d.id) ? '' : ' arrive'), dataset: { id: d.id } });
    if (!keep.has(d.id)) li.style.animationDelay = Math.min(i, 6) * 45 + 'ms';
    const sheet = h('button', { type: 'button', class: 'file-sheet', 'aria-label': 'Open ' + d.name + ' on the desk', onclick: () => { selectDoc(i); document.getElementById('saying').scrollIntoView({ behavior: REDUCED() ? 'auto' : 'smooth' }); } });
    if (d.thumb) sheet.append(h('img', { src: d.thumb, alt: '' }));
    else sheet.append(h('span', { class: 'doc-ico', 'aria-hidden': 'true' }, d.kind === 'docx' ? 'W' : (d.kind === 'xlsx' ? 'X' : (d.kind === 'pdf' ? 'PDF' : '?'))));
    li.append(sheet, h('div', { class: 'file-name' }, d.name), h('div', { class: 'file-meta' }, ...docMeta(d)));
    if (d.state === 'locked') {
      const inp = h('input', { type: 'password', 'aria-label': 'Password for ' + d.name, autocomplete: 'off' });
      li.append(h('div', { class: 'file-problem' }, d.problem),
        h('form', { class: 'pw-form', onsubmit: async ev => { ev.preventDefault(); d.password = inp.value; d.state = 'reading'; d.problem = ''; renderShelf(); await readDoc(d, () => renderShelf()); await thumbFor(d); renderAll(); } }, inp, h('button', { type: 'submit', class: 'small-btn' }, 'Open')));
    } else if (d.state === 'failed') {
      li.append(h('div', { class: 'file-problem' }, d.problem));
    } else if (d.notes && d.notes.length) {
      li.append(h('div', { class: 'file-meta' }, d.notes[0]));
    }
    li.append(h('button', { type: 'button', class: 'file-x', 'aria-label': 'Remove ' + d.name, title: 'Remove', onclick: () => removeDoc(d) }, '\u00d7'));
    shelf.append(li);
  });
  if (!S.docs.length) shelf.append(h('li', { class: 'fempty' }, 'No files yet. Put in the documents you are about to send.'));
  $('#sampleNote').hidden = !S.docs.some(d => d.sample);
}

function removeDoc(d) {
  const i = S.docs.indexOf(d);
  if (i < 0) return;
  S.docs.splice(i, 1);
  if (S.cur >= S.docs.length) S.cur = Math.max(0, S.docs.length - 1);
  S.page = 0; S.sel = null; S.sealed = null;
  renderAll();
}

function selectDoc(i) {
  S.cur = i; S.page = 0; S.sel = null;
  keepFocus(() => { renderShelf(); renderTabs(); renderPage(); renderStatement(); renderFindList(); });
}

/* --- The desk --- */
function renderTabs() {
  const tabs = $('#docTabs');
  tabs.textContent = '';
  S.docs.forEach((d, i) => {
    if (d.state !== 'ready') return;
    const c = docCounts(d);
    tabs.append(h('button', { type: 'button', role: 'tab', class: 'doc-tab', 'aria-selected': String(i === S.cur), title: d.name, onclick: () => selectDoc(i) }, d.name, h('span', { class: 'n', 'aria-label': c.total + ' to take out' }, String(c.total))));
  });
}

function viewerHelp(d) {
  const zoom = window.matchMedia && window.matchMedia('(pointer: coarse)').matches ? ' Pinch to zoom in.' : '';
  if (S.drawing) return 'Drag over anything that should go. Press Draw a box again when you have finished.' + zoom;
  if (d.kind !== 'pdf') return 'Press Draw a box, then drag over anything to take out: account numbers, names, faces.' + zoom;
  const p = d.pages[S.page];
  return (p && !p.text.text.trim() ? 'No words on this page to search (it is a picture), so draw boxes over anything that should go.' : 'Press a highlight to keep it readable, and press it again to take it out after all. Use Draw a box for anything it did not find.') + zoom;
}

let renderToken = 0;
async function renderPage() {
  const token = ++renderToken;
  const d = curDoc();
  const canvas = $('#pageCanvas'), svg = $('#markLayer'), read = $('#readView'), sheet = $('#sheet');
  const help = $('#viewerHelp');
  $('#boxTools').hidden = !S.sel;
  const ready = d && d.state === 'ready';
  $('#pager').hidden = !ready || d.kind !== 'pdf';
  $('#drawToggle').hidden = !ready || d.kind === 'docx' || d.kind === 'xlsx';
  if (!ready) {
    canvas.hidden = true; svg.style.display = 'none'; read.hidden = false;
    read.textContent = '';
    read.append(h('p', null, S.docs.length ? 'Pick a file that opened to see it here.' : 'Put in a file above and it appears here with everything to take out highlighted.'));
    help.textContent = '';
    return;
  }
  if (d.kind === 'docx' || d.kind === 'xlsx') {
    canvas.hidden = true; svg.style.display = 'none'; read.hidden = false;
    renderReadView(d);
    help.textContent = d.kind === 'docx' ? 'Word documents are shown as their words, without the layout. Press a highlight to keep it.' : 'Workbooks are shown sheet by sheet. Press a highlight to keep it.';
    return;
  }
  read.hidden = true; canvas.hidden = false; svg.style.display = '';
  const avail = Math.max(260, $('#sheetWrap').clientWidth - 40);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  if (d.kind === 'pdf') {
    S.page = Math.max(0, Math.min(S.page, d.numPages - 1));
    $('#pageLabel').textContent = 'Page ' + (S.page + 1) + ' of ' + d.numPages;
    $('#prevPage').disabled = S.page === 0;
    $('#nextPage').disabled = S.page >= d.numPages - 1;
    const p = d.pages[S.page];
    let page;
    try { page = await d.pdf.getPage(S.page + 1); } catch (e) { return; }
    if (token !== renderToken) return;
    const v1 = page.getViewport({ scale: 1 });
    const scale = Math.min(1.7, avail / v1.width);
    const off = document.createElement('canvas');
    const { view } = await renderToCanvas(page, scale * dpr, off, true);
    if (token !== renderToken) return;
    canvas.width = off.width; canvas.height = off.height;
    canvas.getContext('2d').drawImage(off, 0, 0);
    canvas.style.width = Math.round(view.width / dpr) + 'px';
    S.view = page.getViewport({ scale });
    svg.setAttribute('viewBox', '0 0 ' + S.view.width + ' ' + S.view.height);
    sheet.style.width = Math.round(S.view.width) + 'px';
    help.textContent = viewerHelp(d);
  } else {
    const scale = Math.min(1, avail / d.w, 900 / d.h);
    canvas.width = Math.round(d.w * scale * dpr); canvas.height = Math.round(d.h * scale * dpr);
    canvas.getContext('2d').drawImage(d.img, 0, 0, canvas.width, canvas.height);
    canvas.style.width = Math.round(d.w * scale) + 'px';
    S.view = null;
    svg.setAttribute('viewBox', '0 0 ' + d.w + ' ' + d.h);
    sheet.style.width = Math.round(d.w * scale) + 'px';
    help.textContent = viewerHelp(d);
  }
  drawMarks();
}

function rectToView(r) {
  if (!S.view) return [Math.min(r[0], r[2]), Math.min(r[1], r[3]), Math.max(r[0], r[2]), Math.max(r[1], r[3])];
  return toViewRect(S.view, r);
}

function drawMarks() {
  const d = curDoc();
  const svg = $('#markLayer');
  svg.textContent = '';
  svg.classList.toggle('sealed', S.mode === 'sealed');
  if (!d || d.state !== 'ready' || d.kind === 'docx' || d.kind === 'xlsx') return;
  const NS = 'http://www.w3.org/2000/svg';
  const add = (r, cls, data, title) => {
    const v = rectToView(r);
    const el = document.createElementNS(NS, 'rect');
    el.setAttribute('x', v[0]); el.setAttribute('y', v[1]); el.setAttribute('width', Math.max(1, v[2] - v[0])); el.setAttribute('height', Math.max(1, v[3] - v[1]));
    el.setAttribute('class', cls);
    for (const [k, val] of Object.entries(data)) el.dataset[k] = val;
    if (title) { const t = document.createElementNS(NS, 'title'); t.textContent = title; el.append(t); }
    svg.append(el);
    return el;
  };
  for (const f of d.finds) {
    if ((f.page || 0) !== S.page) continue;
    const off = d.off.has(f.key);
    for (const r of f.rects) add(r, 'm' + (off ? ' off' : '') + (f.kind === 'covered' ? ' found-under' : ''), { key: f.key }, kindShort(f.kind) + ': ' + f.why + (off ? ' (kept)' : ''));
  }
  for (const b of allBoxes(d)) {
    if (b.page !== S.page) continue;
    add(b.rect, 'm drawn' + (S.sel === b.id ? ' sel' : ''), { box: b.id }, b.source === 'marked' ? 'Marked for redaction in another program' : (b.source === 'template' ? 'A box on every page' : 'A box you drew'));
  }
  if (S.mode === 'sealed' && S.rules.style.label) {
    // Show labels as they will be written.
    for (const f of activeFinds(d)) {
      if ((f.page || 0) !== S.page) continue;
      const v = rectToView(f.rects[0]);
      const t = document.createElementNS(NS, 'text');
      t.setAttribute('x', v[0] + 2); t.setAttribute('y', v[3] - 2); t.setAttribute('class', 'lbl');
      t.textContent = '[' + kindShort(f.kind) + ']';
      svg.append(t);
    }
  }
}

function markedText(text, finds, d) {
  const frag = document.createDocumentFragment();
  let pos = 0;
  for (const f of finds.slice().sort((a, b) => a.start - b.start)) {
    if (f.start < pos) continue;
    frag.append(text.slice(pos, f.start));
    const off = d.off.has(f.key);
    frag.append(h('mark', { class: off ? 'off' : '', title: kindShort(f.kind) + ': ' + f.why + (off ? ' (kept)' : ''), dataset: { key: f.key }, tabindex: '0', role: 'button', 'aria-pressed': String(!off), 'aria-label': (off ? 'Kept: ' : 'Taking out: ') + f.text.slice(f.start, f.end) }, text.slice(f.start, f.end)));
    pos = f.end;
  }
  frag.append(text.slice(pos));
  return frag;
}

// A workbook is shown sheet by sheet as a small grid of its first rows.
function renderSheets(d) {
  const read = $('#readView');
  const byCell = new Map();
  for (const f of d.finds) { const k = f.sheet + '|' + f.ref; if (!byCell.has(k)) byCell.set(k, []); byCell.get(k).push(f); }
  (d.book ? d.book.sheets : []).forEach((sh, si) => {
    read.append(h('div', { class: 'part-label' }, sh.name + (sh.state !== 'visible' ? ' (hidden sheet' + (S.rules.extras.hidden ? ', will be emptied)' : ')') : '')));
    const maxRow = Math.min(40, sh.cells.reduce((m, c) => Math.max(m, c.row), 0));
    const maxCol = Math.min(10, sh.cells.reduce((m, c) => Math.max(m, c.col), 0));
    if (!maxRow) { read.append(h('p', { class: 'hint' }, 'Empty.')); return; }
    const grid = new Map(sh.cells.map(c => [c.row + ':' + c.col, c]));
    const table = h('table', { class: 'xgrid' });
    for (let r = 1; r <= maxRow; r++) {
      const tr = h('tr', null, h('th', { scope: 'row' }, String(r)));
      for (let c = 1; c <= maxCol; c++) {
        const cell = grid.get(r + ':' + c);
        const td = h('td', { class: cell && cell.hidden ? 'hid' : '' });
        if (cell && cell.text) td.append(markedText(cell.type === 'n' || !cell.type ? cell.text : cell.text, byCell.get(si + '|' + cell.ref) || [], d));
        else if (cell && cell.f) td.append(h('span', { class: 'hint' }, '=' + cell.f));
        tr.append(td);
      }
      table.append(tr);
    }
    read.append(h('div', { class: 'xgrid-wrap' }, table));
  });
}

function renderReadView(d) {
  const read = $('#readView');
  read.textContent = '';
  read.classList.toggle('sealed', S.mode === 'sealed');
  if (d.kind === 'xlsx') { renderSheets(d); return; }
  const byPara = new Map();
  for (const f of d.finds) {
    const k = f.part + '|' + f.para;
    if (!byPara.has(k)) byPara.set(k, []);
    byPara.get(k).push(f);
  }
  for (const part of d.readParts || []) {
    if (part.label !== 'Body') read.append(h('div', { class: 'part-label' }, part.label));
    part.paras.forEach((text, pi) => {
      const finds = (byPara.get(part.name + '|' + pi) || []).slice().sort((a, b) => a.start - b.start);
      const p = h('p');
      let pos = 0;
      for (const f of finds) {
        if (f.start < pos) continue;
        p.append(text.slice(pos, f.start));
        const off = d.off.has(f.key);
        p.append(h('mark', { class: off ? 'off' : '', title: kindShort(f.kind) + ': ' + f.why + (off ? ' (kept)' : ''), dataset: { key: f.key }, tabindex: '0', role: 'button', 'aria-pressed': String(!off), 'aria-label': (off ? 'Kept: ' : 'Taking out: ') + f.text }, text.slice(f.start, f.end)));
        pos = f.end;
      }
      p.append(text.slice(pos));
      if (text.trim() || finds.length) read.append(p);
    });
  }
}

// Payment lines you chose to keep go back to the rule when the rule changes.
function forgetKeptRows() {
  for (const d of S.docs) for (const k of [...d.off]) if (k.startsWith('row|')) d.off.delete(k);
}

function toggleFind(d, key) {
  if (d.off.has(key)) d.off.delete(key); else d.off.add(key);
  S.sealed = null;
  afterMarksChanged();
}

function afterMarksChanged() {
  // Keep keyboard focus where it was, even though the list is redrawn.
  keepFocus(redrawMarks);
}

function redrawMarks() {
  drawMarks();
  const d = curDoc();
  if (d && (d.kind === 'docx' || d.kind === 'xlsx')) renderReadView(d);
  renderTabs(); renderFindList(); renderShelfMeta(); renderSealSummary(); renderStatus(); renderStatement();
}

function renderShelfMeta() {
  S.docs.forEach(d => {
    const li = $('.file[data-id="' + d.id + '"]');
    if (!li) return;
    const meta = $('.file-meta', li);
    if (meta) { meta.textContent = ''; meta.append(...docMeta(d)); }
  });
}

/* --- Words, statement lines, what it looks for --- */
function renderWords() {
  const chips = $('#wordChips');
  chips.textContent = '';
  for (const w of S.rules.words) {
    chips.append(h('span', { class: 'chip' }, w, h('button', { type: 'button', 'aria-label': 'Stop taking out ' + w, onclick: () => { S.rules.words = S.rules.words.filter(x => x !== w); recomputeAll(); saveRulesLocally(); } }, '\u00d7')));
  }
}

function renderStatement() {
  const box = $('#statementBox');
  const cd = curDoc();
  const rows = cd && cd.rows && cd.rows.length ? S.docs.flatMap(d => (d.rows || []).map(r => Object.assign({}, r, { hide: r.hide && !d.off.has(r.key) }))) : [];
  box.hidden = !rows.length;
  if (!rows.length) return;
  const out = rows.filter(r => r.direction !== 'in').length, inn = rows.filter(r => r.direction === 'in').length;
  const hidden = rows.filter(r => r.hide).length;
  $('#statementHint').textContent = 'Found ' + plural(rows.length, 'payment line') + ' on statements (' + out + ' out, ' + inn + ' in). ' + (hidden ? plural(hidden, 'description') + ' will be blacked out; dates and amounts stay readable.' : 'All descriptions stay readable.');
  const row = $('#statementRule');
  row.textContent = '';
  for (const [v, label] of [['none', 'Hide none'], ['spending', 'Hide spending'], ['all', 'Hide all']]) {
    row.append(h('button', { type: 'button', role: 'radio', class: 'seg', 'aria-checked': String(S.rules.statement === v), onclick: () => { S.rules.statement = v; forgetKeptRows(); recomputeAll(); saveRulesLocally(); } }, label));
  }
}

function renderKinds() {
  const list = $('#kindList');
  if (list.children.length) {
    $$('input', list).forEach(i => { i.checked = !!S.rules.kinds[i.value]; });
  } else {
    for (const k of NU.KINDS) {
      if (k.id === 'word' || k.id === 'covered' || k.id === 'txn') continue;
      list.append(h('label', { class: 'check' }, h('input', { type: 'checkbox', value: k.id, checked: !!S.rules.kinds[k.id], onchange: ev => { S.rules.kinds[k.id] = ev.target.checked; recomputeAll(); saveRulesLocally(); } }), k.label));
    }
  }
  const keep = $('#keepInput');
  if (document.activeElement !== keep) keep.value = S.rules.keep.join('\n');
}

/* --- The list of finds --- */
function renderFindList() {
  const box = $('#findList');
  const d = curDoc();
  const openGroups = new Set($$('details.fgroup[open]', box).map(x => x.dataset.kind));
  const firstRender = !box.dataset.rendered;
  box.textContent = '';
  box.dataset.rendered = '1';
  if (!d || d.state !== 'ready') return;
  const boxes = allBoxes(d);
  if (!d.finds.length && !boxes.length) {
    box.append(h('p', { class: 'fempty' }, d.kind === 'pdf' ? 'Nothing found to take out for this purpose. Add words above, or draw a box over anything.' : (d.kind === 'docx' || d.kind === 'xlsx' ? 'Nothing found to take out for this purpose. Add words above to take out anything else.' : 'Nothing marked yet. A picture cannot be searched for words: press Draw a box, then drag over anything you want gone.')));
    return;
  }
  const groups = new Map();
  for (const f of d.finds) { if (!groups.has(f.kind)) groups.set(f.kind, []); groups.get(f.kind).push(f); }
  const kinds = [...groups.keys()].sort((a, b) => GROUP_ORDER.indexOf(a) - GROUP_ORDER.indexOf(b));
  for (const k of kinds) {
    const items = groups.get(k);
    const on = items.filter(f => !d.off.has(f.key)).length;
    const gcheck = h('input', { type: 'checkbox', class: 'gcheck', id: 'g-' + d.id + '-' + k, 'aria-label': 'Take out every ' + kindShort(k).toLowerCase(), onclick: ev => ev.stopPropagation(), onchange: ev => {
      for (const f of items) { if (ev.target.checked) d.off.delete(f.key); else d.off.add(f.key); }
      S.sealed = null; afterMarksChanged();
    } });
    gcheck.checked = on === items.length;
    gcheck.indeterminate = on > 0 && on < items.length;
    const det = h('details', { class: 'fgroup', dataset: { kind: k } }, h('summary', null, gcheck, kindShort(k), h('span', { class: 'count' }, on === items.length ? String(items.length) : on + ' of ' + items.length)));
    if (openGroups.has(k) || (firstRender && kinds.length <= 4) || (firstRender && k === 'covered')) det.open = true;
    for (const f of items.slice(0, 300)) {
      const id = 'f-' + d.id + '-' + f.key.replace(/[^\w-]/g, '_');
      const where = d.kind === 'pdf' ? 'page ' + (f.page + 1) : (f.partLabel && f.partLabel !== 'Body' ? f.partLabel.toLowerCase() : (d.kind === 'xlsx' ? f.where || '' : ''));
      det.append(h('div', { class: 'fitem' },
        h('input', { type: 'checkbox', id, checked: !d.off.has(f.key), onchange: () => toggleFind(d, f.key) }),
        h('label', { class: 'ft', for: id }, f.text.length > 90 ? f.text.slice(0, 88) + '...' : f.text, f.row && f.amount != null ? h('span', { class: 'ctx' }, '  ' + f.date + ', ' + f.amount.toFixed(2)) : null),
        h('span', { class: 'fw' }, where ? h('button', { type: 'button', class: 'goto', onclick: () => gotoFind(d, f) }, where) : null, where ? ' \u00b7 ' : '', f.why)));
    }
    if (items.length > 300) det.append(h('p', { class: 'hint' }, 'and ' + (items.length - 300) + ' more of the same kind.'));
    box.append(det);
  }
  if (boxes.length) {
    const det = h('details', { class: 'fgroup', open: true, dataset: { kind: 'boxes' } }, h('summary', null, 'Boxes', h('span', { class: 'count' }, String(boxes.length))));
    for (const b of boxes) {
      det.append(h('div', { class: 'fitem' }, h('span'), h('span', { class: 'ft' }, b.source === 'marked' ? 'Marked for redaction elsewhere' : (b.source === 'template' ? 'Same place on every page' : 'A box you drew')),
        h('span', { class: 'fw' }, d.kind === 'pdf' ? h('button', { type: 'button', class: 'goto', onclick: () => { S.page = b.page; S.sel = b.id; showPane('page'); } }, 'page ' + (b.page + 1)) : null, d.kind === 'pdf' ? ' \u00b7 ' : '', h('button', { type: 'button', class: 'goto', onclick: () => deleteBox(d, b) }, 'remove'))));
    }
    box.append(det);
  }
}

function gotoFind(d, f) {
  if (getComputedStyle($('#viewer')).display === 'none') { S.page = f.page || 0; $('#desk').dataset.pane = 'page'; showPane('page'); setTimeout(() => flash(f.key), 350); return; }
  if (d.kind === 'pdf' && f.page !== S.page) { S.page = f.page; renderPage().then(() => flash(f.key)); }
  else flash(f.key);
}

function flash(key) {
  const els = $$('[data-key="' + CSS.escape(key) + '"]');
  els.forEach(el => { el.classList.add('focus'); setTimeout(() => el.classList.remove('focus'), 1400); });
  if (els[0] && els[0].scrollIntoView) els[0].scrollIntoView({ block: 'center', behavior: REDUCED() ? 'auto' : 'smooth' });
}

function deleteBox(d, b) {
  if (b.source === 'template') S.rules.templates.splice(b.tpl, 1);
  else d.boxes = d.boxes.filter(x => x.id !== b.id);
  S.sel = null; S.sealed = null;
  computeFinds(d);
  for (const o of S.docs) if (o !== d) computeFinds(o);
  afterMarksChanged();
  $('#boxTools').hidden = true;
}

/* --- Hidden extras --- */
function renderExtras() {
  const box = $('#extras');
  // Each file folds to one line saying what it carries. The first with
  // something risky starts open; after that, whatever you opened stays open.
  const seen = $$('details.xfile', box);
  const ready = S.docs.filter(d => d.state === 'ready');
  const openFiles = seen.length && seen.some(x => ready.some(d => d.id === x.dataset.id)) ? new Set(seen.filter(x => x.open).map(x => x.dataset.id)) : null;
  const firstRisky = ready.find(d => (d.inventory || []).some(i => i.risk === 'high'));
  const focusId = document.activeElement && box.contains(document.activeElement) ? document.activeElement.id : '';
  box.textContent = '';
  if (!ready.length) { box.append(h('p', { class: 'fempty' }, 'Put in a file to see what it carries besides its pages.')); return; }
  for (const d of ready) {
    const items = d.inventory || [];
    const sec = h('details', { class: 'xfile', open: openFiles ? openFiles.has(d.id) : d === firstRisky, dataset: { id: d.id } }, h('summary', null, h('h3', null, d.name), h('span', { class: 'sub' }, ...extrasLine(items))));
    const ul = h('ul', { class: 'xlist' });
    if (!items.length) ul.append(h('li', { class: 'xnone' }, d.kind === 'pdf' ? 'No comments, attachments, properties, hidden words or earlier versions.' : 'Nothing hidden found.'));
    const firstFor = {};
    for (const it of items) {
      const key = EXTRA_KEY[it.id];
      const always = ALWAYS[it.id];
      const id = 'x-' + d.id + '-' + it.id;
      let control;
      // Several items can share one choice (the author, the template path and
      // the editing codes all go with "document properties"): only the first
      // has the tick box, the others say they go with it.
      const sharedWith = key && always == null && firstFor[key] ? firstFor[key] : null;
      if (key && always == null && !sharedWith) firstFor[key] = it.label;
      if (sharedWith) {
        control = h('span', { 'aria-hidden': 'true' });
        it._note = extraOn(it.id) ? 'Taken out with "' + sharedWith + '" above.' : 'Kept, like "' + sharedWith + '" above.';
      } else if (key && always == null) {
        control = h('input', { type: 'checkbox', id, checked: extraOn(it.id), 'aria-label': 'Take out: ' + it.label, onchange: ev => {
          S.rules.extras[key] = key === 'forms' ? (ev.target.checked ? 'flatten' : 'keep') : ev.target.checked;
          if (key === 'changes' || key === 'hidden' || key === 'comments') recomputeAll(); else renderAll();
          saveRulesLocally();
        } });
      } else control = h('span', { 'aria-hidden': 'true' });
      const note = it._note || (always != null ? always : (key ? '' : 'Left as it is.'));
      ul.append(h('li', { class: 'xitem' }, control,
        h('label', { class: 'xl', for: key && always == null && !sharedWith ? id : null }, it.label),
        h('span', { class: 'risk ' + it.risk }, it.risk === 'high' ? 'risky' : (it.risk === 'medium' ? 'worth a look' : 'minor')),
        h('span', { class: 'xd' }, it.detail + (note ? ' ' + note : '')),
        it.samples && it.samples.length ? h('span', { class: 'xs' }, ...it.samples.map(s => h('span', null, String(s).length > 120 ? String(s).slice(0, 118) + '...' : String(s)))) : null));
    }
    sec.append(ul);
    box.append(sec);
  }
  if (focusId) { const el = document.getElementById(focusId); if (el) el.focus({ preventScroll: true }); }
}

// "3 risky: comments, tracked changes, hidden text" then how many more.
function extrasLine(items) {
  if (!items.length) return ['nothing besides the words'];
  const risky = items.filter(i => i.risk === 'high'), rest = items.length - risky.length;
  const out = [];
  if (risky.length) out.push(h('b', { class: 'warn' }, risky.length + ' risky: ' + risky.map(i => i.label.toLowerCase()).join(', ')));
  if (rest) out.push(risky.length ? ' and ' + rest + ' smaller' : plural(rest, 'smaller thing') + ': ' + items.slice(0, 3).map(i => i.label.toLowerCase()).join(', '));
  return out;
}

/* On a narrow screen the page and the list take turns. */
function showPane(p) {
  $('#desk').dataset.pane = p;
  for (const [id, v] of [['#showPage', 'page'], ['#showList', 'list']]) { $(id).classList.toggle('on', p === v); $(id).setAttribute('aria-pressed', String(p === v)); }
  if (p === 'page') renderPage();
}

/* --- Totals and the contents margin --- */
function totals() {
  const ready = S.docs.filter(d => d.state === 'ready');
  let marks = 0, extras = 0, risky = 0, pagesRebuilt = 0;
  for (const d of ready) {
    const c = docCounts(d);
    marks += c.total;
    extras += c.extras;
    risky += (d.inventory || []).filter(i => i.risk === 'high').length;
    if (d.kind === 'pdf') pagePlan(d).forEach((p, i) => { if (p.rects.length || S.rules.extras.flattenAll || (S.rules.extras.rebuildHidden && d.pages[i] && d.pages[i].groups.some(g => g.cls !== 'covered'))) pagesRebuilt++; });
  }
  return { ready, marks, extras, risky, pagesRebuilt };
}

function renderSealSummary() {
  const t = totals();
  const btn = $('#sealBtn');
  btn.disabled = !t.ready.length || S.busy;
  btn.textContent = S.busy ? 'Sealing...' : (t.ready.length ? 'Seal ' + plural(t.ready.length, 'file') : 'Seal the files');
  $('#sealSum').textContent = t.ready.length && !t.marks && !t.extras ? 'Nothing to take out yet. Sealing still makes clean copies, but there is nothing to remove.' : t.ready.length ? plural(t.marks, 'thing') + ' to take out and ' + plural(t.extras, 'hidden extra') + ' to remove. ' + (t.pagesRebuilt ? plural(t.pagesRebuilt, 'PDF page') + ' will be rebuilt; the rest are kept exactly.' : '') : 'Put in a file first.';
  const bare = t.ready.filter(d => !docCounts(d).total).map(d => d.name);
  if (t.marks && bare.length) $('#sealSum').append(h('strong', { class: 'bare' }, 'Nothing is marked in ' + bare.join(bare.length > 2 ? ', ' : ' and ') + ', so everything ' + (bare.length === 1 ? 'it says or shows' : 'they say or show') + ' stays readable.'));
  if (!S.sealed) { const r = $('#results'); if (r.dataset.state === 'done') { r.textContent = ''; r.dataset.state = ''; r.append(h('p', { class: 'hint' }, 'You changed something since sealing. Seal again to get files that match.')); } }
  const row = $('#dpiRow');
  if (!row.children.length || row.dataset.dpi !== String(S.rules.quality.dpi)) {
    row.textContent = '';
    for (const [v, label] of [[150, 'Screen'], [200, 'Standard'], [300, 'Print']]) {
      row.append(h('button', { type: 'button', role: 'radio', class: 'seg', 'aria-checked': String(S.rules.quality.dpi === v), onclick: () => { S.rules.quality.dpi = v; S.sealed = null; keepFocus(renderSealSummary); saveRulesLocally(); } }, label));
    }
    row.dataset.dpi = String(S.rules.quality.dpi);
  }
  $('#dpiHint').textContent = { 150: 'Fine for reading on screen; smallest files.', 200: 'Sharp on screen and fine printed. Recommended.', 300: 'For printing or small print; larger files.' }[S.rules.quality.dpi] || '';
  $('#optLabels').checked = !!S.rules.style.label;
  $('#optWhite').checked = S.rules.style.fill === 'white';
  $('#optFlattenAll').checked = !!S.rules.extras.flattenAll;
  $('#optPng').checked = S.rules.quality.format === 'png';
}

function renderStatus() {
  const t = totals();
  const set = (k, v, warn) => { const el = $('[data-status="' + k + '"]'); if (el) { el.textContent = v; el.classList.toggle('warn', !!warn); } };
  set('sending', S.docs.length ? plural(S.docs.length, 'file') : 'no files yet');
  set('saying', t.ready.length ? plural(t.marks, 'thing') + ' to take out' : '');
  set('hiding', t.ready.length ? plural(t.extras, 'extra') + (t.risky ? ', ' + t.risky + ' risky' : '') : '', t.risky > 0);
  set('sealing', S.sealed ? (S.sealed.left ? S.sealed.left + ' still readable' : (S.sealed.kept ? 'sealed, extras kept' : 'sealed, nothing left')) : 'not sealed yet', S.sealed && S.sealed.left);
  const leaks = S.checks.reduce((s, c) => s + (c.leaks || 0), 0);
  set('checking', S.checks.length ? plural(S.checks.length, 'file') + ', ' + (leaks ? plural(leaks, 'leak') : 'clean') : '', leaks > 0);
}

let saveTimer = null;
function saveRulesLocally() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => store('rules', JSON.parse(NU.rulesToJson(S.rules))), 300);
}
