/* Keeping work for next time: one small file with the code, its look, the
   list and the sheet it prints on. Dropping it on the page opens it again. */
const LOOK_KEYS = ['ink', 'paper', 'shape', 'corner', 'logo', 'logoRatio', 'logoSize'];

function setUpFile() {
  const out = { quietZone: 1, kind: S.kind, fields: S.fields[S.kind], level: S.level, mm: S.mm, clean: S.clean, style: {}, words: { title: S.title, line: S.line }, print: { thing: P.thing, label: P.label, stand: P.stand }, custom: CUSTOM.on ? CUSTOM.grid : null };
  for (const k of LOOK_KEYS) out.style[k] = S.style[k];
  if (S.exact) out.exact = Object.assign({}, S.exact, { grid: S.exact.grid.map(r => Array.from(r).join('')) });
  if (L.table && !L.sample) out.list = { name: L.name, table: L.table, map: L.map, sheet: L.sheet };
  return out;
}
function keepSetUp() {
  const f = setUpFile();
  const name = (f.list ? safeName(f.list.name.replace(/\.\w+$/, ''), 'list') : fileTitle().replace(/^qr /, '')) + '.quietzone.json';
  download(name, JSON.stringify(f, null, 1), 'application/json');
  say($('kept'), 'Kept as ' + name + (f.list ? ', list and all' : '') + '.');
}
// Anything could be in a file, so each part is checked before it is used.
async function openSetUp(file) {
  let f;
  try { f = JSON.parse(await file.text()); } catch (e) { f = null; }
  if (!f || f.quietZone !== 1) { say($('kept'), '“' + file.name + '” is not something this page kept.'); $('make').scrollIntoView(); return; }
  const pick = (v, list, fallback) => (list.includes(v) ? v : fallback);
  const words = v => (typeof v === 'string' ? v.slice(0, 4000) : '');
  S.own = true;
  S.kind = pick(f.kind, KINDS, 'link');
  const clean = {};
  for (const [k, v] of Object.entries(f.fields || {})) clean[k] = typeof v === 'boolean' ? v : words(v);
  S.fields[S.kind] = clean;
  S.level = pick(f.level, LEVELS, 'M');
  S.clean = f.clean !== false;
  const st = f.style || {};
  const colour = (v, d) => (/^#[0-9a-f]{6}$/i.test(v) ? v : d);
  S.style = Object.assign({}, PLAIN_STYLE, { ink: colour(st.ink, PLAIN_STYLE.ink), paper: colour(st.paper, PLAIN_STYLE.paper), shape: pick(st.shape, SHAPES.map(s => s[0]), 'square'), corner: pick(st.corner, CORNERS.map(s => s[0]), 'square') });
  if (typeof st.logo === 'string' && /^data:image\//.test(st.logo)) Object.assign(S.style, { logo: st.logo, logoRatio: +st.logoRatio || 1, logoSize: Math.min(0.34, Math.max(0.1, +st.logoSize || 0.2)) });
  S.logoSet = true;
  S.exact = null;
  const x = f.exact;
  if (x && Array.isArray(x.grid) && x.grid.length === x.size) {
    const back = decodeGrid(x.grid.map(r => Uint8Array.from(String(r), c => (c === '1' ? 1 : 0))));
    if (back) S.exact = exactCode(back);
  }
  if (f.words) { P.touched = true; S.title = words(f.words.title); S.line = words(f.words.line); }
  if (f.custom && customProblem(f.custom) === '') { CUSTOM.grid = f.custom; CUSTOM.on = true; }
  if (f.print) { P.thing = pick(f.print.thing, THINGS.map(t => t[0]), 'tent'); P.label = pick(f.print.label, Object.keys(LABELS).concat('custom'), 'L7160'); P.stand = pick(+f.print.stand, STANDS.map(s => s[0]), 500); }
  if (P.label === 'custom' && !CUSTOM.on) P.label = 'L7160';
  setMm(+f.mm);
  $('kind').value = S.kind;
  drawFields();
  drawLook();
  remake();
  drawPrintOpts();
  const t = f.list && f.list.table;
  if (t && Array.isArray(t.headers) && Array.isArray(t.rows)) {
    L.table = { headers: t.headers.map(words), rows: t.rows.filter(r => r && Array.isArray(r.cells)).map((r, i) => ({ line: +r.line || i + 1, cells: t.headers.map((_, k) => words(r.cells[k])), links: t.headers.map((_, k) => (r.links && typeof r.links[k] === 'string' ? r.links[k] : null)) })), notes: [], sheet: null, headed: true };
    L.map = Object.assign(guessColumns(L.table), f.list.map || {});
    L.name = words(f.list.name) || 'list';
    L.sheet = pick(f.list.sheet, LIST_SHEETS().map(s => s[0]), 'L7160');
    L.sample = false;
    L.start = 1;
    runList();
  }
  say($('kept'), 'Opened ' + file.name + (t ? ', with its list of ' + plural(L.table.rows.length, 'row') : '') + '.');
  $('make').scrollIntoView();
}

/* ---- a look to use every time, on this device only ---- */
function rememberLook(on) {
  try {
    if (on) localStorage.setItem('quiet-zone-look', JSON.stringify(Object.fromEntries(LOOK_KEYS.map(k => [k, S.style[k]]).concat([['level', S.level]]))));
    else localStorage.removeItem('quiet-zone-look');
    return true;
  } catch (e) { return false; }
}
function recallLook() {
  try {
    const v = JSON.parse(localStorage.getItem('quiet-zone-look'));
    if (!v) return;
    for (const k of LOOK_KEYS) if (v[k] != null) S.style[k] = v[k];
    if (LEVELS.includes(v.level)) S.level = v.level;
    S.logoSet = true;
    $('look-keep').checked = true;
  } catch (e) { /* no storage here, so nothing to recall */ }
}

/* ---- labels that are not in the list: measured with a ruler ---- */
const CUSTOM = { on: false, grid: { w: 40, h: 40, cols: 4, rows: 6, x: 12, y: 18, dx: 48.67, dy: 44.2 } };
const RULER = [['w', 'One label, across'], ['h', 'One label, down'], ['cols', 'Labels across'], ['rows', 'Labels down'], ['x', 'Left edge to first label'], ['y', 'Top edge to first label']];
function customProblem(g) {
  if (!g || RULER.some(([k]) => !(+g[k] >= 0)) || g.w < 10 || g.h < 10) return 'Each label needs to be at least 10 mm each way.';
  if (g.cols < 1 || g.rows < 1 || g.cols > 20 || g.rows > 40) return 'Count the labels across and down.';
  if (g.x + (g.cols - 1) * g.dx + g.w > 210.6 || g.y + (g.rows - 1) * g.dy + g.h > 297.6 || (g.cols > 1 && g.dx < g.w - 0.05) || (g.rows > 1 && g.dy < g.h - 0.05)) return 'That is more than fits on A4. Check the count and the sizes.';
  return '';
}
// Sheets are nearly always even, so the gaps follow from the edges.
function customBox(changed) {
  const g = CUSTOM.grid;
  const note = el('p', { class: 'note bad', hidden: true });
  const inputs = RULER.map(([k, label]) => field(label + (k === 'cols' || k === 'rows' ? '' : ', mm'), el('input', { type: 'number', step: k === 'cols' || k === 'rows' ? 1 : 0.1, min: 0, value: g[k], oninput: e => {
    const next = Object.assign({}, g, { [k]: k === 'cols' || k === 'rows' ? Math.round(+e.target.value) : +e.target.value });
    next.dx = next.cols > 1 ? (210 - 2 * next.x - next.w) / (next.cols - 1) : next.w;
    next.dy = next.rows > 1 ? (297 - 2 * next.y - next.h) / (next.rows - 1) : next.h;
    const wrong = customProblem(next);
    note.hidden = !wrong;
    note.textContent = wrong;
    if (!wrong) { Object.assign(g, next); CUSTOM.on = true; changed(); }
  } }), 'half'));
  return el('div', { class: 'grid6 ruler', style: 'grid-column:span 6;margin-top:0' }, inputs, el('div', { class: 'f' }, note, el('button', { type: 'button', class: 'plain small', style: 'margin-top:4px', onclick: async () => {
    const laid = layoutSheets([{ drawing: S.drawing, title: '', line: '', ink: S.style.ink, paper: '#ffffff', copies: 1 }], { sheet: 'custom', custom: g, outlines: true }, fonts());
    download('label outlines.pdf', await pagesPdf(laid.pages, fonts(), { title: 'Label outlines', logoPixels, drawText }), 'application/pdf');
  } }, 'Print the outlines on plain paper to check')));
}
function sheetGrid(sheet) { return sheet === 'custom' ? CUSTOM.grid : LABELS[sheet] || null; }

function startKeep() {
  $('keep').addEventListener('click', keepSetUp);
  $('keep-open').addEventListener('click', () => $('keep-file').click());
  $('keep-file').addEventListener('change', e => { if (e.target.files[0]) openSetUp(e.target.files[0]); e.target.value = ''; });
  $('look-keep').addEventListener('change', e => { if (!rememberLook(e.target.checked)) { e.target.checked = false; say($('kept'), 'This browser will not let the page remember things. Keep it as a file instead.'); } });
}
