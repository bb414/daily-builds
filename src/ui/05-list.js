/* A whole list: bring it in, check every row, take away sheets or files. */
const L = { table: null, map: null, job: null, name: '', show: 'all', sheet: 'L7160', start: 1, sample: true, error: '', readBack: null, proof: null, columns: false, run: 0, page: 0 };
const labelName = k => k + ', ' + LABELS[k].name.replace(' to a sheet', ' a sheet');
const LIST_SHEETS = () => Object.keys(LABELS).map(k => [k, labelName(k)])
  .concat([['custom', 'Other labels: measure them'], ['tags', 'Shelf tags to cut out, 14 a sheet'], ['stickers', 'Square stickers to cut out, 12 a sheet'], ['cards', 'Business cards, 10 a sheet'], ['tent', 'Folded table cards, 2 a sheet'], ['a5', 'A5 signs, 2 a sheet'], ['sign', 'A4 signs, one a page']]);
const TEMPLATE = 'Name,Link,Second line,Copies\r\nPool side noticeboard,https://example.org/wexcombe-lido/join,Scan to book a lane,1\r\nChanging rooms,https://example.org/wexcombe-lido/lost-property,Lost something?,2\r\n';

// own: this came from the reader, not the sample.
async function loadList(source, name, own) {
  L.error = '';
  try {
    const table = await readTable(source, name);
    // The same list with its mistakes put right keeps the choices made for it.
    const again = L.table && !L.sample && L.table.headers.join('\n') === table.headers.join('\n');
    L.table = table;
    if (!again) L.map = guessColumns(table);
    L.name = name || 'the list you pasted';
    if (own) { L.sample = false; $('list-more').open = true; $('list-more').classList.add('own'); }
    await runList();
  } catch (e) {
    L.error = e.message;
    drawListIn();
  }
}
// same: the rows have not changed, only how they look, so keep the place.
async function runList(same) {
  const run = ++L.run;
  if (L.table.rows.length > 400) fill($('list-say'), el('span', { class: 'busy', 'aria-hidden': 'true' }), 'Working through ' + plural(L.table.rows.length, 'row') + '…');
  const job = await work.run('list', L.table, L.map, { level: S.level, clean: S.clean }, S.style.logo ? S.style.logoSize : 0);
  if (run !== L.run) return;
  L.job = job;
  L.readBack = null;
  L.proof = null;
  if (!same) L.show = job.bad ? 'fix' : 'all';
  drawListIn();
  drawListOut();
  checkList(job);
}
function listDrawing(it) { return drawCode(it.code, L.job.logoSize ? Object.assign({}, S.style, { logoSize: L.job.logoSize }) : S.style); }
// Draws every code as it will be printed, colours, logo and all, and reads it.
async function checkList(job) {
  const good = job.items.filter(i => i.code);
  const failed = [];
  const flip = lightOf(S.style.ink) > lightOf(S.style.paper === 'none' ? '#ffffff' : S.style.paper);
  for (let i = 0; i < good.length; i += 30) {
    const part = good.slice(i, i + 30);
    const pictures = [];
    for (const it of part) { const d = listDrawing(it); const g = greyOf(await paintCode(d, d.span * 5)); pictures.push({ w: g.w, h: g.h, px: g.px, want: it.text, flip }); }
    const ok = await work.run('readBack', pictures);
    if (L.job !== job) return;
    part.forEach((it, k) => { if (!ok[k]) failed.push(it); });
    if ($('list-check') && i + 30 < good.length) $('list-check').textContent = 'Read back ' + (i + 30) + ' of ' + good.length + '…';
  }
  L.readBack = failed;
  if ($('list-check')) $('list-check').textContent = readBackSay();
}
function readBackSay() {
  if (judgeColours(S.style.ink, S.style.paper).grade === 'stop') return 'These colours are too alike to scan. Change one at the top of the page first.';
  if (!L.readBack) return 'Reading every code back to check it…';
  if (!L.readBack.length) return 'Every code has been read back and matches its row.';
  return plural(L.readBack.length, 'code does', 'codes do') + ' not read back with this look: ' + L.readBack.slice(0, 5).map(i => i.title || 'row ' + i.row).join(', ') + (L.readBack.length > 5 ? ' and others' : '') + '. Try plainer colours or a smaller logo.';
}
function drawListIn() {
  if (!$('list-in').firstChild) {
    const pick = el('input', { type: 'file', accept: '.csv,.tsv,.txt,.xlsx,.xlsm', hidden: true, onchange: e => { if (e.target.files[0]) takeFiles(e.target.files); e.target.value = ''; } });
    const paste = el('textarea', { id: 'paste', 'aria-label': 'Paste a list', placeholder: 'Paste rows from a spreadsheet, or one link on each line', hidden: true, oninput: later(() => { if (paste.value.trim()) loadList(paste.value, '', true); }, 350) });
    fill($('list-in'), el('div', { class: 'drop' }, el('p', {}, el('b', {}, TOUCH ? 'Choose a spreadsheet' : 'Drop a spreadsheet here'), el('br'), 'Excel, CSV or rows copied from anywhere. One row makes one code.'),
      el('button', { type: 'button', class: 'plain', onclick: () => pick.click() }, 'Choose a file'),
      el('button', { type: 'button', class: 'plain', onclick: () => { paste.hidden = !paste.hidden; if (!paste.hidden) paste.focus(); } }, 'Paste rows'),
      el('button', { type: 'button', class: 'link', onclick: () => download('list for qr codes.csv', '\ufeff' + TEMPLATE, 'text/csv') }, 'Blank list to fill in'), pick), paste);
  }
  const old = $('list-trouble');
  if (old) old.remove();
  if (L.error) $('list-in').append(el('p', { id: 'list-trouble', class: 'trouble', role: 'alert' }, L.error));
  if (!L.job) return;
  const c = L.job.items.reduce((n, i) => n + (i.code ? i.copies : 0), 0);
  fill($('list-say'), L.sample ? 'Here is an invented lido’s list of notices, exactly as it was exported. ' : '', plural(L.job.good, 'code') + ' ready from ' + plural(L.job.items.length, 'row') + (c !== L.job.good ? ', ' + plural(c, 'copy', 'copies') + ' in all' : '') + '.' + (L.job.bad ? ' ' + plural(L.job.bad, 'row') + (L.job.bad === 1 ? ' needs' : ' need') + ' something from you first.' + (L.sample ? '' : ' Put ' + (L.job.bad === 1 ? 'it' : 'them') + ' right in your spreadsheet and choose it again, or save the rest without ' + (L.job.bad === 1 ? 'it.' : 'them.')) : ''));
}
// Rows with nothing to print, named wherever the rest are saved.
function leftOut() {
  const out = L.job.items.filter(i => !i.code);
  return out.length ? ' Left out: ' + out.slice(0, 4).map(i => i.title || 'row ' + i.row).join(', ') + (out.length > 4 ? ' and ' + (out.length - 4) + ' more' : '') + '.' : '';
}
const loud = it => it.problems.length > 0 || it.notes.some(n => !QUIET_NOTES.has(n.id));
const printable = () => L.job.items.filter(i => i.code && i.copies > 0);
const piecesOf = items => items.map(i => ({ drawing: listDrawing(i), title: i.title, line: i.line, ink: S.style.ink, paper: S.style.paper, copies: i.copies }));
const sheetJob = () => ({ sheet: L.sheet, start: sheetGrid(L.sheet) ? L.start : 1, custom: CUSTOM.grid });
// Only the page on show is laid out, however long the list.
function previewSheet(items) {
  const job = Object.assign(sheetJob(), { all: items });
  const per = layoutSheets([Object.assign(piecesOf(items.slice(0, 1))[0], { copies: 1 })], job, fonts()).perPage;
  const start = Math.min(job.start, per);
  const total = items.reduce((n, i) => n + i.copies, 0);
  const pages = Math.ceil((start - 1 + total) / per);
  L.page = Math.min(L.page, pages - 1);
  // The run of pieces that falls on this page, counted along the whole list.
  const from = Math.max(0, L.page * per - start + 1);
  const to = (L.page + 1) * per - start + 1;
  const some = [];
  let at = 0;
  for (const it of items) {
    const n = Math.min(to, at + it.copies) - Math.max(from, at);
    if (n > 0) some.push(Object.assign({}, it, { copies: n }));
    at += it.copies;
    if (at >= to) break;
  }
  const laid = layoutSheets(piecesOf(some), Object.assign(job, { start: L.page ? 1 : start }), fonts());
  return { page: laid.pages[0], codeMm: laid.codeMm, pages, modules: items[0].code.size };
}
function turnTo(page) { L.page = page; drawListOut(); }
function drawListOut() { if (L.job) keepFocus($('list-out'), drawListOutNow); }
function drawListOutNow() {
  const job = L.job;
  const t = L.table;
  const cols = [[-1, 'None']].concat(t.headers.map((h, i) => [i, h]));
  const set = key => e => { L.map[key] = +e.target.value; if (key === 'link' && L.map.link >= 0) L.map.mode = 'link'; runList(); };
  const choose = (label, key) => el('label', {}, label, el('select', { onchange: set(key) }, options(cols, L.map[key])));
  const modes = [['link', 'Opens the link in a column'], ['pattern', 'Opens a link built from the row'], ['contact', 'Saves a contact']];
  const mode = el('label', {}, 'Each code', el('select', { id: 'list-mode', onchange: e => { L.map.mode = e.target.value; runList(); } }, options(modes, L.map.mode)));
  const pickers = { link: [choose('Goes to', 'link'), choose('Name on it', 'title')], pattern: [choose('Name on it', 'title')], contact: [choose('Person', 'title'), choose('Mobile', 'phone'), choose('Email', 'email'), choose('Organisation', 'org')] }[L.map.mode];
  const toFix = job.items.filter(loud);
  const shown = L.show === 'fix' ? toFix : job.items;
  const waiting = L.map.mode === 'pattern' && !L.map.pattern.trim();
  const table = el('div', { class: 'slab' },
    el('div', { class: 'tally' }, el('span', {}, el('b', {}, L.name === 'the list you pasted' ? 'Pasted list' : L.name)),
      el('span', {}, t.notes.join(' ')),
      toFix.length ? el('div', { class: 'switch', role: 'group', 'aria-label': 'Rows to show' },
        el('button', { type: 'button', 'aria-checked': String(L.show === 'all'), 'aria-pressed': String(L.show === 'all'), onclick: () => { L.show = 'all'; drawListOut(); } }, 'All ' + job.items.length),
        el('button', { type: 'button', 'aria-checked': String(L.show === 'fix'), 'aria-pressed': String(L.show === 'fix'), onclick: () => { L.show = 'fix'; drawListOut(); } }, 'Worth a look ' + toFix.length)) : null),
    el('ul', { class: 'rows', tabindex: '0', 'aria-label': 'Rows in the list' }, shown.slice(0, 150).map(it => {
      const pic = it.code ? el('span', { style: 'display:contents', html: codeSvg(listDrawing(it), { logoSrc: S.style.logoThumb }).replace('<svg ', '<svg aria-hidden="true" ') }) : el('span', { class: 'none', 'aria-hidden': 'true' }, '?');
      return el('li', {}, pic, el('b', {}, it.title || 'Row ' + it.row, it.line ? el('i', {}, it.line) : null), el('span', { class: 'times' }, it.code ? (it.copies === 1 ? '' : '× ' + it.copies) : ''), el('span', { class: 'to' }, it.text ? it.text.replace(/^https?:\/\//, '').replace(/\n/g, ' · ') : 'Row ' + it.row),
        it.problems.map(n => el('span', { class: 'why bad' }, n.say)), it.notes.filter(n => L.show === 'fix' ? !QUIET_NOTES.has(n.id) : true).map(n => el('span', { class: 'why' }, n.say)));
    }), shown.length > 150 ? el('li', {}, '', el('span', { class: 'to' }, 'and ' + (shown.length - 150) + ' more, all included in what you save.')) : null));
  const items = printable();
  const first = items.length ? previewSheet(items) : null;
  const easy = first ? easyFor(first.codeMm * S.code.size / first.modules) : 0;
  const side = el('div', {},
    el('p', { class: 'verdict' }, first ? [el('b', {}, plural(first.pages, 'sheet')), ', codes ' + sayMm(first.codeMm) + ' wide' + (easy ? ', easy to read from ' + sayDistance(easy) : '') + '.'] : 'Nothing to print yet.'),
    el('label', { class: 'f' }, el('span', {}, 'Print them on'), el('select', { onchange: e => { L.sheet = e.target.value; L.start = 1; L.page = 0; drawListOut(); } }, options(LIST_SHEETS(), L.sheet))),
    L.sheet === 'custom' ? customBox(() => { L.start = 1; drawListSoon(); if (P.thing === 'label' && P.label === 'custom') drawPreview(); }) : null,
    first && sheetGrid(L.sheet) ? el('p', { class: 'say', style: 'margin-top:12px' }, 'Part-used sheet? Choose the first empty label. Not sure they line up? ', el('button', { type: 'button', class: 'link', onclick: () => saveOutlines(L.sheet) }, 'Print the outlines first')) : null,
    first ? el('div', { class: 'page' + (first.page.w > first.page.h ? ' land' : ''), style: 'margin:16px 0 20px', html: pageSvg(first.page, { logoSrc: S.style.logoThumb, cells: !!sheetGrid(L.sheet), label: 'Sheet ' + (L.page + 1) }) }) : null,
    first && first.pages > 1 ? el('div', { class: 'pager' }, el('button', { type: 'button', class: 'plain small', disabled: !L.page, onclick: () => turnTo(L.page - 1) }, 'Back'), el('span', {}, 'Sheet ' + (L.page + 1) + ' of ' + first.pages), el('button', { type: 'button', class: 'plain small', disabled: L.page >= first.pages - 1, onclick: () => turnTo(L.page + 1) }, 'Next')) : null,
    first ? el('div', { class: 'row', style: 'margin-top:0' }, el('button', { type: 'button', class: 'go', onclick: saveSheets }, 'Save the sheets'),
      el('button', { type: 'button', class: 'plain', onclick: () => saveEach('svg') }, 'SVG files'), el('button', { type: 'button', class: 'plain', onclick: () => saveEach('png') }, 'PNG files')) : null,
    first ? el('p', { class: 'say', id: 'list-check', style: 'margin-top:14px' }, readBackSay()) : null,
    el('p', { id: 'list-done', class: 'done', role: 'status' }));
  const name = k => (L.map[k] >= 0 ? '“' + t.headers[L.map[k]] + '”' : 'nothing');
  const read = { link: 'Each code opens ' + name('link') + ', with the name from ' + name('title'), pattern: 'Each code opens a link built from the row, with the name from ' + name('title'), contact: 'Each code saves the contact in ' + name('title') }[L.map.mode] + (L.map.line >= 0 ? ' and ' + name('line') + ' under it' : '') + (L.map.copies >= 0 ? ', as many times as ' + name('copies') + ' says' : '') + '. ';
  const columns = el('details', { class: 'columns', open: L.columns, ontoggle: e => { L.columns = e.target.open; } }, el('summary', {}, el('span', {}, read, el('u', {}, 'Change'))),
    el('div', { class: 'pick', id: 'list-cols' }, mode, pickers, choose(L.map.mode === 'contact' ? 'Role' : 'Second line', 'line'), choose('Copies', 'copies')));
  const left = el('div', {}, columns, L.map.mode === 'pattern' ? patternBox(t) : null, waiting ? el('p', { class: 'verdict' }, 'Write the link above, or press a column name to put it in, and every row gets its own code.') : table, waiting ? null : proofBox());
  const page = side.querySelector('.page');
  if (page && sheetGrid(L.sheet) && !L.page) addStartPicker(page, first.page, i => { L.start = i; drawListOut(); });
  const keep = $('list-out').querySelector('.rows');
  const at = keep && keep.scrollTop;
  fill($('list-out'), left, side);
  if (at) left.querySelector('.rows').scrollTop = at;
}
// A link with {Column} in it, filled in from each row.
function patternBox(t) {
  const input = el('input', { type: 'text', id: 'pattern', inputmode: 'url', spellcheck: 'false', placeholder: 'https://', value: L.map.pattern, onchange: e => { L.map.pattern = e.target.value.trim(); runList(); } });
  const add = h => { const at = input.selectionStart == null ? input.value.length : input.selectionStart; if (!input.value) input.value = 'https://'; input.value = input.value.slice(0, Math.max(at, 8)) + '{' + h + '}' + input.value.slice(Math.max(input.selectionEnd || at, 8)); L.map.pattern = input.value; runList(); };
  return el('div', { class: 'pattern' }, field('The link, with a column name in curly brackets wherever it should change', input),
    el('div', { class: 'row', style: 'margin:10px 0 18px;gap:8px' }, el('span', {}, 'Put in:'), t.headers.map(h => el('button', { type: 'button', class: 'plain small', onmousedown: e => e.preventDefault(), onclick: () => add(h) }, h))));
}

/* ---- is everything on the printed sheet? ---- */
function proofBox() {
  const pick = el('input', { type: 'file', multiple: true, accept: READ_TYPES, hidden: true, onchange: e => { if (e.target.files.length) checkProof(Array.from(e.target.files)); e.target.value = ''; } });
  const p = L.proof;
  const out = el('div', { id: 'proof' }, el('div', { class: 'row' }, el('button', { type: 'button', class: 'plain', onclick: () => pick.click() }, 'Check a printed sheet or proof against this list'), pick));
  if (!p) return out;
  if (p.busy || p.error) { out.append(el('p', { class: p.error ? 'trouble' : 'say', style: 'margin-top:14px', role: 'status' }, p.busy ? el('span', { class: 'busy', 'aria-hidden': 'true' }) : null, p.busy || p.error)); return out; }
  const r = p.result;
  const wrong = r.rows.filter(x => x.state !== 'there');
  out.append(el('div', { class: 'slab code', role: 'status' },
    el('p', { class: 'does' }, r.ok && !p.bad.length ? 'All ' + plural(r.rows.length, 'row') + ' are on it, the right number of times.' : r.there + ' of ' + plural(r.rows.length, 'row') + ' are right. ' + plural(wrong.length + r.extras.length + p.bad.length, 'thing') + ' to look at.'),
    el('p', { class: 'say' }, 'Read ' + plural(p.codes, 'code') + ' from ' + p.name + (p.unread ? '. ' + plural(p.unread, 'more code') + ' could be seen but not read' : '') + '.'),
    el('ul', { class: 'marks' }, p.bad.map(b => el('li', { class: 'fix' }, b)), wrong.map(x => el('li', { class: x.state === 'missing' ? 'fix' : 'note' }, el('b', {}, x.title || 'Row ' + x.row), { missing: ' is missing.', short: ' is there ' + x.got + (x.got === 1 ? ' time' : ' times') + ', and the list asks for ' + x.want + '.', over: ' is there ' + x.got + ' times, and the list asks for ' + x.want + '.' }[x.state])),
      r.extras.map(x => el('li', { class: 'fix' }, 'Not on your list: ', el('b', {}, x.text.replace(/^https?:\/\//, '').slice(0, 90)), ' (' + x.where + '). ', x.like ? 'It is close to ' + (x.like.title || 'row ' + x.like.row) + ', with ' + x.how + '.' : null))),
    el('div', { class: 'row' }, el('button', { type: 'button', class: 'plain', onclick: saveProof }, 'Save this as a spreadsheet'))));
  return out;
}
async function checkProof(files) {
  const job = L.job;
  const codes = [];
  let unread = 0;
  const bad = [];
  for (const f of files) {
    L.proof = { busy: 'Reading ' + f.name + '…' };
    drawListOut();
    try {
      for (const page of await readAny(f)) {
        unread += page.nearly.length;
        page.codes.forEach(c => codes.push({ text: c.text, where: page.name }));
      }
    } catch (e) { bad.push(e instanceof Locked ? '“' + f.name + '” needs a password. Save a copy without one and try that.' : e.message); }
    // A new list came in meanwhile, so this proof no longer answers anything.
    if (L.job !== job) return;
  }
  L.proof = !codes.length ? { error: bad.join(' ') || 'No codes could be read on ' + (files.length === 1 ? files[0].name : 'those files') + '. Try a sharper scan or the PDF itself.' }
    : { name: files.length === 1 ? files[0].name : plural(files.length - bad.length, 'file'), codes: codes.length, unread, bad, result: compareProof(printable(), codes) };
  drawListOut();
  $('proof').scrollIntoView({ block: 'nearest' });
}
function saveProof() {
  const r = L.proof.result;
  const words = { there: 'Right', missing: 'Missing', short: 'Too few', over: 'Too many' };
  download('proof check.csv', writeCsv([['Row', 'Name', 'Opens', 'Wanted', 'Found', 'Result']].concat(r.rows.map(x => [x.row, x.title, x.text, x.want, x.got, words[x.state]]), r.extras.map(x => ['', '', x.text, 0, 1, 'Not on the list' + (x.like ? '. Close to ' + x.like.title + ': ' + x.how : '')]))), 'text/csv');
}
const drawListSoon = later(drawListOut, 500);
const breathe = () => new Promise(r => setTimeout(r));
function lookStops() {
  const c = judgeColours(S.style.ink, S.style.paper);
  if (c.grade === 'stop') say($('list-done'), c.say + ' Nothing was saved.');
  return c.grade === 'stop';
}
async function saveSheets() {
  if (lookStops()) return;
  const name = safeName(L.name.replace(/\.\w+$/, ''), 'codes') + ' ' + (L.sheet === 'custom' ? 'labels' : L.sheet) + '.pdf';
  say($('list-done'), 'Laying out ' + name + '…');
  await breathe();
  const laid = layoutSheets(piecesOf(printable()), sheetJob(), fonts());
  const bytes = await pagesPdf(laid.pages, fonts(), { title: L.name, logoPixels, drawText, pause: breathe });
  download(name, bytes, 'application/pdf');
  say($('list-done'), 'Saved ' + name + ': ' + plural(laid.pieces, 'code') + ' on ' + plural(laid.pages.length, 'sheet') + '.' + leftOut() + ' Print at actual size. Try one sheet of plain paper first and hold it against the labels.');
}
async function saveEach(ext) {
  if (lookStops()) return;
  const files = [];
  const good = L.job.items.filter(i => i.code);
  for (const it of good) {
    const d = listDrawing(it);
    files.push({ name: it.file + '.' + ext, bytes: ext === 'svg' ? utf8(codeSvg(d, { mm: S.mm, title: it.title })) : (await pngOf(d, S.mm)).bytes });
    if (files.length % 10 === 0) { say($('list-done'), 'Drawing ' + files.length + ' of ' + good.length + '…'); await breathe(); }
  }
  files.push({ name: 'which code is which.csv', bytes: utf8(listIndex(L.job.items, ext)) });
  const name = safeName(L.name.replace(/\.\w+$/, ''), 'codes') + ' ' + ext + '.zip';
  const zip = makeZip(files);
  download(name, zip, 'application/zip');
  say($('list-done'), 'Saved ' + name + ' (' + sizeOf(zip) + '): ' + plural(good.length, 'code') + ' at ' + sayMm(S.mm) + ' wide, and a list saying which is which.' + leftOut());
}
function startList() {
  loadList(unpack64('app-list'), 'lido-notices.csv');
}
