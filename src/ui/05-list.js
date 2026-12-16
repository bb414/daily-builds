/* A whole list: bring it in, check every row, take away sheets or files. */
const L = { table: null, map: null, job: null, name: '', show: 'all', sheet: 'L7160', start: 1, sample: true, error: '', readBack: null };
const LIST_SHEETS = () => Object.keys(LABELS).map(k => [k, 'Labels ' + k + ', ' + LABELS[k].name])
  .concat([['custom', 'Labels of another size: measure them'], ['tags', 'Shelf tags to cut out, 14 a sheet'], ['stickers', 'Square stickers to cut out, 12 a sheet'], ['cards', 'Business cards, 10 a sheet'], ['tent', 'Folded table cards, 2 a sheet'], ['a5', 'A5 signs, 2 a sheet'], ['sign', 'A4 signs, one a page']]);
const TEMPLATE = 'Name,Link,Second line,Copies\r\nPool side noticeboard,https://example.org/wexcombe-lido/join,Scan to book a lane,1\r\nChanging rooms,https://example.org/wexcombe-lido/lost-property,Lost something?,2\r\n';

async function loadList(source, name) {
  L.error = '';
  try {
    L.table = await readTable(source, name);
    L.map = guessColumns(L.table);
    L.name = name || 'the list you pasted';
    L.start = 1;
    runList();
  } catch (e) {
    L.error = e.message;
    drawListIn();
  }
}
function runList() {
  L.job = buildList(L.table, L.map, { level: S.style.logo ? 'Q' : 'M', clean: S.clean });
  L.readBack = null;
  L.proof = null;
  L.show = L.job.bad ? 'fix' : 'all';
  drawListIn();
  drawListOut();
  const job = L.job;
  work('readBack', job.items.map(i => ({ text: i.text, code: i.code && { size: i.code.size, grid: i.code.grid } }))).then(ok => { if (L.job === job) { L.readBack = ok; drawListOut(); } }, () => {});
}
function drawListIn() {
  if (!$('list-in').firstChild) {
    const pick = el('input', { type: 'file', accept: '.csv,.tsv,.txt,.xlsx,.xlsm', hidden: true, onchange: e => { if (e.target.files[0]) takeFiles(e.target.files); e.target.value = ''; } });
    const paste = el('textarea', { id: 'paste', 'aria-label': 'Paste a list', placeholder: 'Paste rows from a spreadsheet, or one link on each line', hidden: true, oninput: later(() => { if (paste.value.trim()) { L.sample = false; loadList(paste.value, ''); } }, 350) });
    fill($('list-in'), el('div', { class: 'drop' }, el('p', {}, el('b', {}, 'Drop a spreadsheet here'), el('br'), 'Excel, CSV or rows copied from anywhere. One row makes one code.'),
      el('button', { type: 'button', class: 'plain', onclick: () => pick.click() }, 'Choose a file'),
      el('button', { type: 'button', class: 'plain', onclick: () => { paste.hidden = !paste.hidden; if (!paste.hidden) paste.focus(); } }, 'Paste rows'),
      el('button', { type: 'button', class: 'link', onclick: () => download('list for qr codes.csv', '\ufeff' + TEMPLATE, 'text/csv') }, 'Blank list to fill in'), pick), paste);
  }
  const old = $('list-trouble');
  if (old) old.remove();
  if (L.error) $('list-in').append(el('p', { id: 'list-trouble', class: 'trouble', role: 'alert' }, L.error));
  if (!L.job) return;
  const c = L.job.items.reduce((n, i) => n + (i.code ? i.copies : 0), 0);
  fill($('list-say'), L.sample ? 'Here is an invented lido’s list of notices, exactly as it was exported. ' : '', plural(L.job.good, 'code') + ' ready from ' + plural(L.job.items.length, 'row') + (c !== L.job.good ? ', ' + plural(c, 'copy', 'copies') + ' in all' : '') + '.' + (L.job.bad ? ' ' + plural(L.job.bad, 'row') + (L.job.bad === 1 ? ' needs' : ' need') + ' something from you first.' : ''));
}
const loud = it => it.problems.length > 0 || it.notes.some(n => !QUIET_NOTES.has(n.id));
function listItems() {
  return L.job.items.filter(i => i.code && i.copies > 0).map(i => ({ drawing: drawCode(i.code, S.style), title: i.title, line: i.line, ink: S.style.ink, paper: S.style.paper, copies: i.copies }));
}
function drawListOut() {
  const job = L.job;
  const t = L.table;
  const cols = [[-1, 'None']].concat(t.headers.map((h, i) => [i, h]));
  const set = key => e => { L.map[key] = +e.target.value; if (key === 'link' && L.map.link >= 0) L.map.mode = 'link'; L.start = 1; runList(); };
  const choose = (label, key) => el('label', {}, label, el('select', { onchange: set(key) }, options(cols, L.map[key])));
  const modes = [['link', 'Opens the link in a column'], ['pattern', 'Opens a link built from the row'], ['contact', 'Saves a contact']];
  const mode = el('label', {}, 'Each code', el('select', { id: 'list-mode', onchange: e => { L.map.mode = e.target.value; if (L.map.mode === 'pattern' && !L.map.pattern) L.map.pattern = 'https://example.org/?item={' + t.headers[Math.max(0, L.map.title)] + '}'; L.start = 1; runList(); } }, options(modes, L.map.mode)));
  const pickers = { link: [choose('Goes to', 'link'), choose('Name on it', 'title')], pattern: [choose('Name on it', 'title')], contact: [choose('Person', 'title'), choose('Mobile', 'phone'), choose('Email', 'email'), choose('Organisation', 'org')] }[L.map.mode];
  const toFix = job.items.filter(loud);
  const shown = L.show === 'fix' ? toFix : job.items;
  const allRead = L.readBack && job.items.every((it, i) => !it.code || L.readBack[i]);
  const table = el('div', { class: 'slab' },
    el('div', { class: 'tally' }, el('span', {}, el('b', {}, L.name === 'the list you pasted' ? 'Pasted list' : L.name)),
      el('span', {}, t.notes.join(' ')),
      toFix.length ? el('div', { class: 'switch', role: 'group', 'aria-label': 'Rows to show' },
        el('button', { type: 'button', 'aria-checked': String(L.show === 'all'), 'aria-pressed': String(L.show === 'all'), onclick: () => { L.show = 'all'; drawListOut(); } }, 'All ' + job.items.length),
        el('button', { type: 'button', 'aria-checked': String(L.show === 'fix'), 'aria-pressed': String(L.show === 'fix'), onclick: () => { L.show = 'fix'; drawListOut(); } }, 'Worth a look ' + toFix.length)) : null),
    el('ul', { class: 'rows', tabindex: '0', 'aria-label': 'Rows in the list' }, shown.slice(0, 150).map(it => {
      const pic = it.code ? el('span', { style: 'display:contents', html: codeSvg(drawCode(it.code, S.style)).replace('<svg ', '<svg aria-hidden="true" ') }) : el('span', { class: 'none', 'aria-hidden': 'true' }, '?');
      return el('li', {}, pic, el('b', {}, it.title || 'Row ' + it.row), el('span', { class: 'times' }, it.code ? (it.copies === 1 ? '' : '× ' + it.copies) : ''), el('span', { class: 'to' }, it.text ? it.text.replace(/^https?:\/\//, '').replace(/\n/g, ' · ') : 'Row ' + it.row),
        it.problems.map(n => el('span', { class: 'why bad' }, n.say)), it.notes.filter(n => L.show === 'fix' ? !QUIET_NOTES.has(n.id) : true).map(n => el('span', { class: 'why' }, n.say)));
    }), shown.length > 150 ? el('li', {}, '', el('span', { class: 'to' }, 'and ' + (shown.length - 150) + ' more, all included in what you save.')) : null));
  const items = listItems();
  const first = items.length ? layoutSheets(items, { sheet: L.sheet, start: sheetGrid(L.sheet) ? L.start : 1, custom: CUSTOM.grid }, fonts()) : null;
  const side = el('div', {},
    el('p', { class: 'verdict' }, first ? [el('b', {}, plural(first.pages.length, 'sheet')), ', codes ' + sayMm(first.codeMm) + ' wide, easy to read from ' + sayDistance(easyDistance(first.codeMm, items[0].drawing.modules)) + '.'] : 'Nothing to print yet.'),
    el('label', { class: 'f' }, el('span', {}, 'Print them on'), el('select', { onchange: e => { L.sheet = e.target.value; L.start = 1; drawListOut(); } }, options(LIST_SHEETS(), L.sheet))),
    L.sheet === 'custom' ? customBox(later(() => { L.start = 1; drawListOut(); }, 900)) : null,
    first && sheetGrid(L.sheet) ? el('p', { class: 'say', style: 'margin-top:12px' }, 'Part-used sheet? Choose the first empty label.') : null,
    first ? el('div', { class: 'page' + (first.pages[0].w > first.pages[0].h ? ' land' : ''), style: 'margin:16px 0 20px', html: pageSvg(first.pages[0], { cells: !!sheetGrid(L.sheet), label: 'The first sheet' }) }) : null,
    first ? el('div', { class: 'row', style: 'margin-top:0' }, el('button', { type: 'button', class: 'go', onclick: () => saveSheets(first) }, 'Save the sheets'),
      el('button', { type: 'button', class: 'plain', onclick: () => saveEach('svg') }, 'Each code as SVG'), el('button', { type: 'button', class: 'plain', onclick: () => saveEach('png') }, 'Each as PNG')) : null,
    el('p', { class: 'say', style: 'margin-top:14px' }, allRead ? 'Every code has been read back and matches its row.' : L.readBack ? 'One of the codes did not read back. Save them one at a time and check before printing.' : 'Reading every code back to check it…'),
    el('p', { id: 'list-done', class: 'done', role: 'status' }));
  const name = k => (L.map[k] >= 0 ? '“' + t.headers[L.map[k]] + '”' : 'nothing');
  const read = { link: 'Each code opens ' + name('link') + ', under the name in ' + name('title'), pattern: 'Each code opens a link built from the row, under the name in ' + name('title'), contact: 'Each code saves the contact in ' + name('title') }[L.map.mode] + (L.map.line >= 0 ? ', with ' + name('line') + ' below' : '') + (L.map.copies >= 0 ? ', as many times as ' + name('copies') + ' says' : '') + '. ';
  const columns = el('details', { class: 'columns', open: L.columns, ontoggle: e => { L.columns = e.target.open; } }, el('summary', {}, el('span', {}, read, el('u', {}, 'Change'))),
    el('div', { class: 'pick', id: 'list-cols' }, mode, pickers, choose(L.map.mode === 'contact' ? 'Role' : 'Second line', 'line'), choose('Copies', 'copies')));
  const left = el('div', {}, columns, L.map.mode === 'pattern' ? patternBox(t) : null, table, proofBox());
  const page = side.querySelector('.page');
  if (page && sheetGrid(L.sheet)) addStartPicker(page, first.pages[0], i => { L.start = i; drawListOut(); });
  const keep = $('list-out').querySelector('.rows');
  const at = keep && keep.scrollTop;
  fill($('list-out'), left, side);
  if (at) left.querySelector('.rows').scrollTop = at;
}
// A link with {Column} in it, filled in from each row.
function patternBox(t) {
  const input = el('input', { type: 'text', id: 'pattern', inputmode: 'url', spellcheck: 'false', value: L.map.pattern, onchange: e => { L.map.pattern = e.target.value.trim(); runList(); } });
  const add = h => { const at = input.selectionStart == null ? input.value.length : input.selectionStart; input.value = input.value.slice(0, at) + '{' + h + '}' + input.value.slice(input.selectionEnd || at); L.map.pattern = input.value; runList(); };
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
    el('p', { class: 'does' }, r.ok ? 'All ' + plural(r.rows.length, 'row') + ' are on it, the right number of times.' : r.there + ' of ' + plural(r.rows.length, 'row') + ' are right. ' + plural(wrong.length + r.extras.length, 'thing') + ' to look at.'),
    el('p', { class: 'say' }, 'Read ' + plural(p.codes, 'code') + ' from ' + p.name + (p.unread ? '. ' + plural(p.unread, 'more code') + ' could be seen but not read' : '') + '.'),
    el('ul', { class: 'marks' }, wrong.map(x => el('li', { class: x.state === 'missing' ? 'fix' : 'note' }, el('b', {}, x.title || 'Row ' + x.row), { missing: ' is missing.', short: ' is there ' + x.got + (x.got === 1 ? ' time' : ' times') + ', and the list asks for ' + x.want + '.', over: ' is there ' + x.got + ' times, and the list asks for ' + x.want + '.' }[x.state])),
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
  }
  if (L.job !== job) return;
  L.proof = !codes.length ? { error: bad.join(' ') || 'No codes could be read on ' + (files.length === 1 ? files[0].name : 'those files') + '. Try a sharper scan or the PDF itself.' }
    : { name: files.length === 1 ? files[0].name : plural(files.length, 'file'), codes: codes.length, unread, result: compareProof(job.items.filter(i => i.copies > 0), codes) };
  drawListOut();
  $('proof').scrollIntoView({ block: 'nearest' });
}
function saveProof() {
  const r = L.proof.result;
  const words = { there: 'Right', missing: 'Missing', short: 'Too few', over: 'Too many' };
  download('proof check.csv', writeCsv([['Row', 'Name', 'Opens', 'Wanted', 'Found', 'Result']].concat(r.rows.map(x => [x.row, x.title, x.text, x.want, x.got, words[x.state]]), r.extras.map(x => ['', '', x.text, 0, 1, 'Not on the list' + (x.like ? '. Close to ' + x.like.title + ': ' + x.how : '')]))), 'text/csv');
}
async function saveSheets(laid) {
  const name = safeName(L.name.replace(/\.\w+$/, ''), 'codes') + ' ' + L.sheet + '.pdf';
  const bytes = await pagesPdf(laid.pages, fonts(), { title: L.name, logoPixels, drawText });
  download(name, bytes, 'application/pdf');
  say($('list-done'), 'Saved ' + name + ': ' + plural(laid.pieces, 'code') + ' on ' + plural(laid.pages.length, 'sheet') + '. Print at actual size. Try one sheet of plain paper first and hold it against the labels.');
}
async function saveEach(ext) {
  const files = [];
  const good = L.job.items.filter(i => i.code);
  for (const it of good) {
    const d = drawCode(it.code, S.style);
    files.push({ name: it.file + '.' + ext, bytes: ext === 'svg' ? utf8(codeSvg(d, { mm: S.mm, title: it.title })) : (await pngOf(d, S.mm)).bytes });
    if (files.length % 10 === 0) { say($('list-done'), 'Drawing ' + files.length + ' of ' + good.length + '…'); await new Promise(r => setTimeout(r)); }
  }
  files.push({ name: 'which code is which.csv', bytes: utf8(listIndex(L.job.items, ext)) });
  const name = safeName(L.name.replace(/\.\w+$/, ''), 'codes') + ' ' + ext + '.zip';
  const zip = makeZip(files);
  download(name, zip, 'application/zip');
  say($('list-done'), 'Saved ' + name + ' (' + sizeOf(zip) + '): ' + plural(good.length, 'code') + ' at ' + sayMm(S.mm) + ' wide, and a list saying which is which.');
}
function startList() {
  loadList(unpack64('app-list'), 'lido-notices.csv');
}
