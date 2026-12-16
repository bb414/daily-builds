/* How much the code can lose before it stops reading, and how tough to
   make it. Tiles can be knocked off with a click or a drag. */
const TOUGH = [['L', 'Light', 'Clean indoor print, short life'], ['M', 'Normal', 'Most signs, cards and labels'], ['Q', 'Strong', 'Outdoors, busy places, or with a logo'], ['H', 'Toughest', 'Floors, tools, anything that gets scraped']];
const K = { lost: new Set(), run: 0, reads: true, code: null };

function knockPreset(kind) {
  const n = S.code.size;
  const rnd = seeded(K.lost.size * 31 + n + 7);
  const lose = (x, y) => { if (x >= 0 && y >= 0 && x < n && y < n) K.lost.add(y * n + x); };
  if (kind === 'corner') {
    const k = Math.round(n * 0.3);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if ((n - 1 - x) + (n - 1 - y) < k + Math.round(tone(y) * 2)) lose(x, y);
  } else if (kind === 'sticker') {
    const r = n * 0.12;
    const cx = n * (0.36 + rnd() * 0.3);
    const cy = n * (0.4 + rnd() * 0.25);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (Math.hypot(x - cx, y - cy) < r) lose(x, y);
  } else {
    const from = n * (0.25 + rnd() * 0.3);
    const lean = 0.35 + rnd() * 0.4;
    for (let x = 0; x < n; x++) { const y = Math.round(from + x * lean); lose(x, y); if (tone(x + n) > 0.45) lose(x, y + 1); }
  }
  wearChanged();
}
function drawKnocked(canvas) {
  const code = S.code;
  const span = code.size + 4;
  const box = canvas.clientWidth || 340;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = canvas.height = Math.round(box * ratio);
  const g = canvas.getContext('2d');
  const t = canvas.width / span;
  g.fillStyle = S.style.paper;
  g.fillRect(0, 0, canvas.width, canvas.height);
  const gap = Math.max(0.5, t * 0.05);
  for (let y = 0; y < code.size; y++) for (let x = 0; x < code.size; x++) {
    const gone = K.lost.has(y * code.size + x);
    if (!gone && !code.grid[y][x]) continue;
    g.fillStyle = gone ? '#c9c4b8' : S.style.ink;
    g.fillRect((x + 2) * t + gap / 2, (y + 2) * t + gap / 2, t - gap, t - gap);
  }
}
function wearChanged() {
  const canvas = $('knock-code');
  drawKnocked(canvas);
  const run = ++K.run;
  const lost = new Set(K.lost);
  const d = damageOf(S.code, lost);
  const drawing = drawCode(S.code, Object.assign({}, S.style, { logo: null }), lost);
  printOf(drawing).then(print => work.run('read', { w: print.w, h: print.h, px: print.px }, { quick: true, invert: print.flip })).then(r => {
    if (run !== K.run) return;
    const ok = r.codes.some(c => c.text === S.code.text);
    const share = lost.size / (S.code.size * S.code.size);
    const inCorner = [[0, 0], [S.code.size - 7, 0], [0, S.code.size - 7]].some(([cx, cy]) => Array.from(lost).filter(i => { const x = i % S.code.size; const y = (i - x) / S.code.size; return x >= cx && y >= cy && x < cx + 7 && y < cy + 7; }).length > 5);
    const parts = d.per.length > 1 ? ' in its worst part' : '';
    fill($('knock-say'), !lost.size ? [el('b', {}, 'Nothing missing yet.'), ' This one can put right ' + d.repairs + ' mistakes' + (d.per.length > 1 ? ' in each of its ' + d.per.length + ' parts' : '') + '. Knock some tiles off and see.']
      : ok ? [el('b', {}, 'Still reads.'), ' ' + plural(lost.size, 'tile') + ' gone, ' + Math.max(1, Math.round(share * 100)) + '% of it, using ' + d.worst + ' of ' + d.repairs + ' repairs' + parts + '.']
        : [el('b', {}, 'That finished it.'), inCorner ? ' One of the three big corner squares has gone. Phones look for those first, and no amount of repair brings them back.' : ' ' + plural(lost.size, 'tile') + ' gone. It needed ' + d.worst + ' repairs' + parts + ' and has ' + d.repairs + '.']);
    $('knock').classList.toggle('dead', !ok);
  });
}
function drawWear() { keepFocus($('knock'), drawWearNow); }
function drawWearNow() {
  const first = !K.code;
  if (K.code !== S.code) K.lost = new Set();
  K.code = S.code;
  const fixed = explain(S.code.text).kind === 'pay';
  const level = S.exact ? S.exact.level : S.level;
  const canvas = el('canvas', { id: 'knock-code', role: 'img', 'aria-label': 'The code, with tiles you can knock off. The buttons beside it do the same.' });
  const at = e => {
    const r = canvas.getBoundingClientRect();
    const span = S.code.size + 4;
    const x = Math.floor((e.clientX - r.left) / r.width * span) - 2;
    const y = Math.floor((e.clientY - r.top) / r.height * span) - 2;
    if (x < 0 || y < 0 || x >= S.code.size || y >= S.code.size) return;
    const i = y * S.code.size + x;
    if (!K.lost.has(i)) { K.lost.add(i); wearChanged(); }
  };
  let down = false;
  canvas.addEventListener('pointerdown', e => { down = true; at(e); });
  canvas.addEventListener('pointermove', e => { if (down && e.pointerType === 'mouse') at(e); });
  addEventListener('pointerup', () => { down = false; });
  const choices = TOUGH.map(([level, name, use]) => {
    let c = null;
    try { c = codeFor({ text: S.code.text }, { level, boost: false }); } catch (e) { return null; }
    const logo = bestLogoShare(c);
    return { level, name, use, size: c.size, far: easyDistance(S.mm, c.size), logo };
  }).filter(Boolean);
  fill($('knock'),
    el('div', { class: 'knock-left' }, canvas, el('div', { class: 'row', style: 'margin-top:14px;gap:8px' },
      [['scratch', 'Scratch it'], ['sticker', 'Cover a bit'], ['corner', 'Tear a corner']].map(([k, t]) => el('button', { type: 'button', class: 'plain small', onclick: () => knockPreset(k) }, t)),
      el('button', { type: 'button', class: 'plain small', onclick: () => { K.lost = new Set(); wearChanged(); } }, 'Mend it'))),
    el('div', { class: 'knock-right' }, el('h3', {}, 'How much can it lose?'), el('p', { id: 'knock-say', role: 'status' }),
      el('h3', { style: 'margin-top:26px' }, 'How tough should it be?'),
      fixed ? el('p', { class: 'say', style: 'margin-top:8px' }, 'Payment codes have their strength set by the banks, so there is nothing to choose.')
        : el('div', { class: 'tough', role: 'radiogroup', 'aria-label': 'How tough' }, choices.map(c => el('button', { type: 'button', role: 'radio', 'aria-checked': String(level === c.level), onclick: () => { S.level = c.level; S.exact = null; remake(); } },
          el('b', {}, c.name), el('span', {}, c.use), el('span', {}, c.size + ' squares across, easy from ' + sayDistance(c.far)))))));
  if (first) knockPreset('sticker'); else wearChanged();
}
