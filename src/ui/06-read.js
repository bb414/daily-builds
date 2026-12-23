/* Reading codes that already exist, from photos, screenshots and posters. */
const R = { files: [], at: 0, trouble: [], locked: [], stand: 1500, sample: true };

async function openPicture(blob, name) {
  let im = null;
  try { im = await createImageBitmap(blob, { imageOrientation: 'from-image' }); } catch (e) { /* try the slower way */ }
  if (!im) {
    const url = URL.createObjectURL(blob);
    try { im = await picture(url); } catch (e) {
      const head = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
      const tag = String.fromCharCode(...head.slice(4, 12));
      if (/ftyp(heic|heix|mif1|hevc|msf1)/.test(tag)) throw new Error('“' + name + '” is an iPhone HEIC photo, which this browser cannot open. Take a screenshot of it, or share it as “Most Compatible”, and try that.');
      if ((head[0] === 73 && head[1] === 73) || (head[0] === 77 && head[1] === 77)) throw new Error('“' + name + '” is a TIFF, which browsers cannot open. Save it as PNG or JPEG first.');
      throw new Error(blob.size ? '“' + name + '” is damaged or is not a picture.' : '“' + name + '” is empty.');
    }
  }
  const w = im.naturalWidth || im.width || 1200;
  const h = im.naturalHeight || im.height || 1200;
  const vector = /svg/.test(blob.type);
  const k = vector ? 1600 / Math.max(w, h) : Math.min(1, 3600 / Math.max(w, h));
  const c = el('canvas', { width: Math.max(1, Math.round(w * k)), height: Math.max(1, Math.round(h * k)) });
  const g = c.getContext('2d', { willReadFrequently: true });
  g.fillStyle = '#fff';
  g.fillRect(0, 0, c.width, c.height);
  g.drawImage(im, 0, 0, c.width, c.height);
  return c;
}
async function readCanvas(canvas, name, extra) {
  const img = greyOf(canvas);
  const out = await work.run('read', img, {});
  const entry = Object.assign({ name, w: canvas.width, h: canvas.height, codes: out.codes, nearly: out.nearly }, extra || {});
  // Keep a smaller copy to show, so twenty photos do not fill the memory.
  const k = Math.min(1, 1300 / Math.max(canvas.width, canvas.height));
  entry.view = el('canvas', { width: Math.round(canvas.width * k), height: Math.round(canvas.height * k) });
  entry.view.getContext('2d').drawImage(canvas, 0, 0, entry.view.width, entry.view.height);
  entry.k = k;
  return entry;
}
async function readFiles(files) {
  const fresh = [];
  R.trouble = [];
  if (R.sample) { R.files = []; R.locked = []; R.sample = false; }
  const total = files.length;
  for (let i = 0; i < total; i++) {
    const which = files[i].name + (total > 1 ? ' (' + (i + 1) + ' of ' + total + ')' : '');
    sayReading('Reading ' + which + '…');
    try { fresh.push(...await readAny(files[i], '', t => sayReading('Reading ' + which + ', ' + t + '…'))); } catch (e) {
      if (e instanceof Locked) R.locked.push({ file: files[i], wrong: false });
      else R.trouble.push(e.message);
    }
  }
  R.at = fresh.length ? R.files.length : R.at;
  R.files.push(...fresh);
  drawRead();
}
async function unlock(item, password) {
  try {
    const got = await readAny(item.file, password, t => sayReading('Reading ' + item.file.name + ', ' + t + '…'));
    R.locked = R.locked.filter(l => l !== item);
    R.at = R.files.length;
    R.files.push(...got);
  } catch (e) {
    if (e instanceof Locked) item.wrong = true;
    else { R.locked = R.locked.filter(l => l !== item); R.trouble.push(e.message); }
  }
  drawRead();
}
function lockCard(item) {
  const box = el('input', { type: 'password', autocomplete: 'off', 'aria-label': 'Password for ' + item.file.name });
  return el('form', { class: 'trouble', onsubmit: e => { e.preventDefault(); unlock(item, box.value); } }, el('p', {}, '“' + item.file.name + '” needs its password' + (item.wrong ? '. That one did not open it.' : '. It is used here and nowhere else.')),
    el('div', { class: 'row', style: 'margin-top:8px' }, el('span', { class: 'f', style: 'flex:0 1 240px' }, box), el('button', { type: 'submit', class: 'plain' }, 'Open it')));
}
function sayReading(text) { fill($('read-out'), el('p', { class: 'verdict', style: 'margin-top:30px' }, el('span', { class: 'busy', 'aria-hidden': 'true' }), text)); }

function showPicture(f) {
  const c = el('canvas', { width: f.view.width, height: f.view.height, role: 'img', 'aria-label': f.name + (f.codes.length ? ', with ' + plural(f.codes.length, 'code') + ' outlined' : '') });
  const g = c.getContext('2d');
  g.drawImage(f.view, 0, 0);
  const wide = Math.max(4, f.view.width / 150);
  const trace = (pts, colour, dash) => {
    g.lineJoin = 'round';
    g.beginPath();
    pts.forEach(([x, y], i) => g[i ? 'lineTo' : 'moveTo'](x * f.k, y * f.k));
    g.closePath();
    // A white edge, so the outline shows up on a red poster too.
    for (const [c, w] of [['#fff', wide * 2], [colour, wide]]) { g.strokeStyle = c; g.lineWidth = w; g.setLineDash(c === '#fff' ? [] : dash || []); g.stroke(); }
  };
  f.codes.forEach((code, i) => {
    const mid = [0, 1].map(k => code.outline.reduce((s, p) => s + p[k], 0) / 4);
    trace(code.outline.map(([x, y]) => [mid[0] + (x - mid[0]) * 1.1, mid[1] + (y - mid[1]) * 1.1]), '#d7261e');
    if (f.codes.length > 1) {
      // The number sits just outside the corner, clear of the code itself.
      const r = Math.max(16, f.view.width / 36);
      const [cx, cy] = code.outline[0];
      const away = Math.hypot(cx - mid[0], cy - mid[1]) || 1;
      const x = Math.max(r, cx * f.k + (cx - mid[0]) / away * r * 1.5);
      const y = Math.max(r, cy * f.k + (cy - mid[1]) / away * r * 1.5);
      g.setLineDash([]);
      g.beginPath(); g.arc(x, y, r, 0, 7);
      g.strokeStyle = '#fff'; g.lineWidth = wide; g.stroke();
      g.fillStyle = '#d7261e'; g.fill();
      g.fillStyle = '#fff'; g.font = '700 ' + r * 1.2 + 'px Jost'; g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText(String(i + 1), x, y + 1);
    }
  });
  for (const n of f.nearly) trace([n.corners[0], n.corners[1], [n.corners[1][0] + n.corners[2][0] - n.corners[0][0], n.corners[1][1] + n.corners[2][1] - n.corners[0][1]], n.corners[2]], '#ffb703', [14, 10]);
  return el('figure', { class: 'pic' }, c, el('figcaption', {}, f.name + (f.note ? '. ' + f.note : '')));
}
function exactCode(c) { return { text: c.text, version: c.version, level: c.level, mask: c.mask, size: c.size, grid: c.grid }; }
// What is said about one code. The same code printed many times on a sheet,
// with the same things said about it, is one card.
function marksOf(c) {
  const e = explain(c.text);
  const marks = judgeCode(c, c.measure, { mm: c.mm, distance: c.mm ? R.stand : 0 });
  for (const n of e.notes) marks.push({ level: n.id === 'crc' || n.id === 'iban' ? 'fix' : 'note', say: n.say });
  if (c.series) marks.push({ level: 'note', say: 'This is part ' + c.series.part + ' of a message split over ' + c.series.of + ' codes.' });
  if (!marks.length) marks.push({ level: 'fine', say: 'Nothing wrong with it. The margin is clear, the contrast is good and no repairs were needed.' });
  return marks;
}
function cardsFor(codes) {
  const cards = new Map();
  codes.forEach((c, i) => {
    const marks = marksOf(c);
    const key = JSON.stringify([c.text, c.mm ? sayMm(c.mm) : 0, marks.map(m => m.say)]);
    if (cards.has(key)) cards.get(key).at.push(i + 1); else cards.set(key, { c, marks, at: [i + 1] });
  });
  return Array.from(cards.values());
}
function numbersOf(at) {
  const run = at.length > 2 && at[at.length - 1] - at[0] === at.length - 1;
  return run ? at[0] + ' to ' + at[at.length - 1] : at.length < 2 ? String(at[0]) : at.slice(0, -1).join(', ') + ' and ' + at[at.length - 1];
}
function codeCard(f, { c, marks, at }, first) {
  const e = explain(c.text);
  const fixes = marks.filter(m => m.level === 'fix');
  // Too small is only true of a distance, so say which one.
  const worst = !fixes.length ? '' : fixes.every(m => m.id === 'small') ? 'Too small for someone ' + STANDS.find(s => s[0] === R.stand)[1] : plural(fixes.length, 'thing') + ' to fix';
  return el('details', { class: 'slab code', open: !NARROW() || first },
    el('summary', { class: 'does' }, el('span', {}, (f.codes.length > 1 ? numbersOf(at) + '. ' : '') + e.does, worst ? el('small', {}, worst) : null)),
    el('dl', {}, e.lines.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]).flat(), c.mm ? [el('dt', {}, 'Printed size'), el('dd', {}, sayMm(c.mm) + ' wide, easy to read from ' + sayDistance(easyDistance(c.mm, c.size)))] : null),
    el('ul', { class: 'marks' }, marks.map(m => el('li', { class: m.level }, m.say))),
    el('div', { class: 'row' }, el('button', { type: 'button', class: 'use', onclick: () => takeUp(c) }, 'Use a clean copy'),
      el('button', { type: 'button', class: 'plain', onclick: ev => { copyText(c.text, ev.target); } }, 'Copy what it says')));
}
async function copyText(text, button) {
  const was = button.textContent;
  try { await navigator.clipboard.writeText(text); button.textContent = 'Copied'; } catch (e) {
    const t = el('textarea', { style: 'position:fixed;left:-99px' }, text);
    document.body.append(t);
    t.select();
    button.textContent = document.execCommand('copy') ? 'Copied' : 'Select it and copy by hand';
    t.remove();
  }
  setTimeout(() => { button.textContent = was; }, 1800);
}
function fieldsFrom(text) {
  const e = explain(text);
  S.kind = e.kind === 'wifi' ? 'wifi' : /^https?:/i.test(text) ? 'link' : 'text';
  clearSamples();
  S.fields[S.kind] = S.kind === 'wifi' ? Object.assign({}, e.fields) : S.kind === 'link' ? { url: text } : { text };
}
// The very same squares, redrawn sharp, at the top of the page.
function takeUp(c) {
  S.own = true;
  fieldsFrom(c.text);
  S.exact = exactCode(c);
  if (c.mm) setMm(c.mm);
  $('kind').value = S.kind;
  drawFields();
  remake();
  $('make').scrollIntoView();
}
function drawRead() { keepFocus($('read-out'), drawReadNow); }
function drawReadNow() {
  if (!$('read-in').firstChild) {
    const pick = el('input', { type: 'file', multiple: true, accept: READ_TYPES, hidden: true, onchange: e => { if (e.target.files.length) takeFiles(e.target.files, 'read'); e.target.value = ''; } });
    fill($('read-in'), el('div', { class: 'drop' }, el('p', {}, el('b', {}, TOUCH ? 'Choose a photo, screenshot or poster' : 'Drop a photo, screenshot or poster'), el('br'), READ_SAY), el('button', { type: 'button', class: 'plain', onclick: () => pick.click() }, 'Choose files'), pick));
  }
  const f = R.files[R.at];
  const out = R.trouble.map(t => el('p', { class: 'trouble', role: 'alert' }, t)).concat(R.locked.map(lockCard));
  if (f) {
    if (R.files.length > 1) out.push(el('div', { class: 'filebar', role: 'group', 'aria-label': 'Files' }, R.files.map((x, i) => el('button', { type: 'button', 'aria-pressed': String(i === R.at), onclick: () => { R.at = i; R.trouble = []; drawRead(); } }, x.name + (x.codes.length === 1 ? '' : x.codes.length ? ' (' + x.codes.length + ')' : ' (none)')))));
    const right = el('div', {});
    if (f.codes.some(c => c.mm)) right.append(el('label', { class: 'f', style: 'margin-bottom:16px' }, el('span', {}, 'People will scan it'), el('select', { onchange: e => { R.stand = +e.target.value; drawRead(); } }, options(STANDS, R.stand))));
    cardsFor(f.codes).forEach((card, i) => right.append(codeCard(f, card, i === 0)));
    for (const n of f.nearly) right.append(el('article', { class: 'slab code' }, el('p', { class: 'does' }, 'There is a code here that will not read.'), el('p', { style: 'margin-top:10px' }, 'The corners are there, but too much of the middle is missing, blurred or too small in this picture. Try a sharper photo taken square on, filling the frame.')));
    if (!f.codes.length && !f.nearly.length) right.append(el('article', { class: 'slab code' }, el('p', { class: 'does' }, 'No QR code found in this one.'), el('p', { style: 'margin-top:10px' }, 'If you can see one, crop the picture closer to it, or take the photo again with the code filling more of the frame. Barcodes with lines rather than squares are not read here.')));
    out.push(el('div', { class: 'found' }, showPicture(f), right));
  }
  fill($('read-out'), out);
}
const READ_TYPES = 'image/*,.svg,.pdf,.docx,.pptx,.odt,.odp,.zip';
const READ_SAY = 'Pictures, PDFs, Word files, slides and zips, several at once. Slanted, sideways and scruffy is fine.';
async function startRead() {
  const blob = new Blob([unpack64('app-photo')], { type: 'image/jpeg' });
  const photo = await readCanvas(await openPicture(blob, 'noticeboard.jpg'), 'noticeboard.jpg');
  if (!R.sample) return;
  R.files = [photo];
  drawRead();
  // The poster needs the PDF reader, so it can wait until the page is idle.
  await new Promise(r => setTimeout(r, 700));
  if (!R.sample) return;
  const poster = await readPdf(unpack64('app-poster'), 'gala poster.pdf', '', () => {});
  if (R.sample) { R.files.push(...poster); drawRead(); }
}
