/* Putting the code on something: a sign, a table card, a sheet of labels. */
const THINGS = [
  ['tent', 'Table cards', 'folded', '<path d="M4 26 12 5h9l7 21z" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M12 5 8 26" stroke="currentColor" stroke-width="1.6"/>'],
  ['sign', 'Wall sign', 'A4', '<rect x="6" y="3" width="18" height="25" fill="none" stroke="currentColor" stroke-width="2.2"/><rect x="10" y="11" width="10" height="10" fill="currentColor"/>'],
  ['a5', 'Small signs', 'A5, two a sheet', '<rect x="2" y="7" width="12" height="17" fill="none" stroke="currentColor" stroke-width="2"/><rect x="16" y="7" width="12" height="17" fill="none" stroke="currentColor" stroke-width="2"/>'],
  ['cards', 'Business cards', '10 a sheet', '<rect x="2" y="8" width="26" height="16" fill="none" stroke="currentColor" stroke-width="2.2"/><rect x="6" y="12" width="8" height="8" fill="currentColor"/>'],
  ['stickers', 'Square stickers', '12 a sheet', '<rect x="5" y="6" width="20" height="20" rx="3" fill="none" stroke="currentColor" stroke-width="2.2"/><rect x="10" y="11" width="10" height="10" fill="currentColor"/>'],
  ['label', 'Sticky labels', 'standard sheets', '<path d="M3 4h24M3 11h24M3 18h24M3 25h24M3 4v21M15 4v21M27 4v21" stroke="currentColor" stroke-width="2"/>']
];
const STANDS = [[250, 'holding it'], [500, 'sitting at the table'], [1500, 'a step or two back'], [3000, 'across a room'], [6000, 'across the street']];
const P = { thing: 'tent', label: 'L7160', start: 1, stand: 500, touched: false };

function printJob(thing) {
  const item = { drawing: S.drawing, title: S.title, line: S.line, ink: S.style.ink, paper: S.style.paper, copies: 1 };
  const sheet = thing || (P.thing === 'label' ? P.label : P.thing);
  const custom = CUSTOM.grid;
  const start = sheetGrid(sheet) ? P.start : 1;
  const per = layoutSheets([item], { sheet, custom }, fonts()).perPage;
  item.copies = Math.max(1, per - start + 1);
  return layoutSheets([item], { sheet, start, custom }, fonts());
}
function drawPrintOpts() { keepFocus($('print-opts'), drawPrintOptsNow); }
function drawPrintOptsNow() {
  const set = key => e => { S[key] = e.target.value; P.touched = true; drawPreview(); };
  fill($('print-opts'),
    el('div', { class: 'things', role: 'group', 'aria-label': 'What to print on' }, THINGS.map(([k, t, small, svg]) => el('button', { type: 'button', 'aria-pressed': String(P.thing === k), onclick: () => { P.thing = k; P.stand = { tent: 500, sign: 1500, a5: 1500 }[k] || 250; drawPrintOpts(); drawPreview(); } }, el('span', { html: '<svg viewBox="0 0 30 32" aria-hidden="true">' + svg + '</svg>', style: 'display:contents' }), t, el('small', {}, small)))),
    el('div', { class: 'grid6' },
      P.thing === 'label' ? field('Label sheet, by the number on the packet', el('select', { onchange: e => { P.label = e.target.value; P.start = 1; drawPrintOpts(); drawPreview(); } }, options(Object.keys(LABELS).map(k => [k, labelName(k)]).concat([['custom', 'Another size: measure it']]), P.label))) : null,
      P.thing === 'label' && P.label === 'custom' ? customBox(() => { P.start = 1; drawPreview(); if (L.sheet === 'custom') drawListOut(); }) : null,
      field('Words above the code', el('input', { id: 'words-title', type: 'text', value: S.title, oninput: set('title') })),
      field('Words below it', el('input', { id: 'words-line', type: 'text', value: S.line, oninput: set('line') })),
      field('People will scan it', el('select', { onchange: e => { P.stand = +e.target.value; drawPreview(); } }, options(STANDS, P.stand)))),
    el('div', { class: 'row' }, el('button', { type: 'button', class: 'go', onclick: savePages }, 'Save the PDF to print')),
    el('p', { id: 'print-done', class: 'done', role: 'status' }));
}
// Something that can be done about a code too small for where it will hang.
function biggerIdea() {
  const need = sizeForDistance(P.stand, S.code.size);
  for (const [thing, name] of [['tent', 'A table card'], ['a5', 'A small sign'], ['sign', 'An A4 wall sign']]) {
    if (thing !== P.thing && easyFor(printJob(thing).codeMm) >= P.stand * 0.95) return name + ' would give it room.';
  }
  return 'It needs to be ' + sayMm(need) + ' wide. Set that size at the top, save the PDF there and have it printed large.';
}
function drawPreview() { if (S.drawing) keepFocus($('print-view'), drawPreviewNow); }
function drawPreviewNow() {
  const job = printJob();
  const page = job.pages[0];
  const far = easyFor(job.codeMm);
  const enough = far >= P.stand * 0.95;
  const where = STANDS.find(s => s[0] === P.stand)[1];
  const verdict = el('p', { class: 'verdict' }, 'The code comes out ', el('b', {}, sayMm(job.codeMm) + ' wide'), !far ? ', but this design does not read at any distance. Try plainer colours, squares or a smaller logo.' : enough ? '. That is plenty for someone ' + where + '.'
    : '. That reads easily from ' + sayDistance(far) + ', so ' + where + ' is a stretch. ' + biggerIdea());
  const grid = P.thing === 'label' ? sheetGrid(P.label) : null;
  const holder = el('div', { class: 'page' + (page.w > page.h ? ' land' : ''), html: pageSvg(page, { logoSrc: S.style.logoThumb, cells: !!grid, label: 'Preview of the printed page' }) });
  if (grid) addStartPicker(holder, page, i => { P.start = i; drawPreview(); });
  fill($('print-view'), verdict, grid ? el('p', { class: 'say', style: 'margin-bottom:12px' }, 'Part-used sheet? Choose the first empty label. Not sure they line up? ', el('button', { type: 'button', class: 'link', onclick: () => saveOutlines(P.label) }, 'Print the outlines first')) : null, holder);
}
// Clicking a label on the preview starts printing there.
function addStartPicker(holder, page, choose) {
  const svg = holder.querySelector('svg');
  svg.classList.add('startpick');
  page.cells.forEach((c, i) => {
    const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    for (const [k, v] of Object.entries({ class: 'hit', x: c.x, y: c.y, width: c.w, height: c.h, tabindex: 0, role: 'button', 'aria-label': 'Start at label ' + (i + 1) })) r.setAttribute(k, v);
    r.addEventListener('click', () => choose(i + 1));
    r.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(i + 1); } });
    svg.append(r);
  });
}
async function savePages() {
  if (S.payload.problems.length) { say($('print-done'), 'The code itself needs fixing first. Look at the line marked in red at the top.'); return; }
  const name = fileTitle().replace(/^qr /, '') + ' ' + THINGS.find(t => t[0] === P.thing)[1].toLowerCase() + '.pdf';
  const bytes = await pagesPdf(printJob().pages, fonts(), { title: S.title || 'QR code', logoPixels, drawText });
  download(name, bytes, 'application/pdf');
  say($('print-done'), 'Saved ' + name + ' (' + sizeOf(bytes) + '). In the print box choose “Actual size” or 100%, then scan one copy before you print the rest.' + deadWarning());
}
function startPrint() {
  drawPrintOpts();
  onCode(drawPreview);
}
