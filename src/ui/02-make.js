/* Making one code: what it says, how it looks, how far it reads. */
const KIND_WORDS = {
  link: 'open a link', wifi: 'join the Wi-Fi', contact: 'save a contact', event: 'add an event', pay: 'fill in a payment',
  message: 'start a message', email: 'start an email', phone: 'make a call', text: 'show some words'
};
const FORMS = {
  link: [['url', 'The address', { type: 'text', inputmode: 'url', placeholder: 'https://', spellcheck: 'false', autocapitalize: 'none', enterkeyhint: 'done' }]],
  wifi: [['ssid', 'Network name', { type: 'text', spellcheck: 'false' }, 'half'], ['password', 'Password', { type: 'text', spellcheck: 'false' }, 'half'],
    ['security', 'Protection', [['WPA', 'WPA (most)'], ['nopass', 'No password'], ['WEP', 'WEP (very old)']], 'half'], ['hidden', 'It is a hidden network', 'tick', 'half']],
  contact: [['name', 'Name', { type: 'text' }, 'half'], ['org', 'Organisation', { type: 'text' }, 'half'], ['title', 'Role', { type: 'text' }, 'half'], ['phone', 'Mobile', { type: 'tel' }, 'half'],
    ['email', 'Email', { type: 'email' }, 'half'], ['url', 'Website', { type: 'text', inputmode: 'url' }, 'half']],
  event: [['title', 'Event', { type: 'text' }], ['date', 'Date', { type: 'date' }, 'third'], ['start', 'Starts', { type: 'time' }, 'third'], ['end', 'Ends', { type: 'time' }, 'third'], ['place', 'Place', { type: 'text' }]],
  pay: [['scheme', 'Which banks', [['sepa', 'Euro transfer (most of Europe)'], ['cz', 'Czech QR platba'], ['paynow', 'PayNow, Singapore']]], ['account', 'Account', { type: 'text', spellcheck: 'false' }],
    ['name', 'Paid to', { type: 'text' }, 'half'], ['amount', 'Amount', { type: 'text', inputmode: 'decimal' }, 'half'], ['reference', 'Message or reference', { type: 'text' }], ['symbol', 'Variable symbol', { type: 'text', inputmode: 'numeric' }]],
  message: [['app', 'In', [['whatsapp', 'WhatsApp'], ['sms', 'Text message']], 'half'], ['number', 'To this number', { type: 'tel' }, 'half'], ['body', 'Already written for them', 'area']],
  email: [['to', 'To', { type: 'email' }, 'half'], ['subject', 'Subject', { type: 'text' }, 'half'], ['body', 'Already written for them', 'area']],
  phone: [['number', 'Number', { type: 'tel' }]],
  text: [['text', 'The words', 'area']]
};
const ACCOUNT_LABEL = { sepa: 'IBAN', cz: 'Account number or IBAN', paynow: 'UEN or mobile number' };
const SAMPLE_ACCOUNT = { sepa: 'DE89 3704 0044 0532 0130 00', cz: '19-2000145399/0800', paynow: '201812345K' };
const FIRST_FIELDS = {
  link: { url: 'https://example.org/wexcombe-lido/join' },
  wifi: { ssid: 'Wexcombe Lido Guest', password: 'cold-water-2027', security: 'WPA' },
  contact: { name: 'Nerys Haddow', org: 'Wexcombe Lido', title: 'Duty manager', phone: '07700 900482', email: 'nerys@example.org' },
  event: { title: 'First swim of the year', date: '2027-01-01', start: '10:00', end: '12:00', place: 'Wexcombe Lido' },
  pay: { scheme: 'sepa', account: SAMPLE_ACCOUNT.sepa, name: 'Wexcombe Lido', amount: '12.50', reference: 'Guest swim' },
  message: { app: 'whatsapp', number: '07700 900482', body: 'Hello, is the pool open today?' },
  email: { to: 'nerys@example.org', subject: 'Lane booking' },
  phone: { number: '07700 900482' },
  text: { text: 'Locker 14. Key is at the front desk.' }
};
const SHAPES = [['square', 'Plain'], ['soft', 'Soft'], ['tile', 'Tiles'], ['dot', 'Dots']];
const CORNERS = [['square', 'Plain'], ['soft', 'Soft'], ['round', 'Round']];
const SWATCHES = [['#0b2e4a', '#ffffff', 'Navy on white'], ['#000000', '#ffffff', 'Black on white'], ['#7a1420', '#ffe9ec', 'Claret on pink'], ['#0d4a3c', '#d9f5e3', 'Pine on mint'], ['#3a1d6e', '#fff3a8', 'Violet on yellow']];

const S = {
  kind: 'link',
  fields: JSON.parse(JSON.stringify(FIRST_FIELDS)),
  samples: new Set(KINDS),
  own: false,
  clean: true,
  style: Object.assign({}, PLAIN_STYLE),
  level: 'M',
  mm: 40,
  exact: null,
  payload: null, code: null, drawing: null, print: null, reach: null,
  loose: true,
  title: 'Come for a swim', line: 'Scan to book a lane'
};
const watchers = [];
function onCode(fn) { watchers.push(fn); }

/* ---- the form ---- */
function drawFields() {
  const f = S.fields[S.kind];
  const nodes = FORMS[S.kind].map(([key, label, how, cls]) => {
    if (S.kind === 'pay' && key === 'symbol' && f.scheme !== 'cz') return null;
    if (S.kind === 'pay' && key === 'account') label = ACCOUNT_LABEL[f.scheme];
    if (S.kind === 'wifi' && key === 'password' && f.security === 'nopass') return null;
    const set = e => {
      const value = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
      S.own = true;
      S.exact = null;
      const was = S.samples.has(S.kind);
      f[key] = value;
      // The first thing typed clears the invented details, so none of them can
      // end up in a real code.
      if (was && !Array.isArray(how)) { clearSamples(key); drawFields(); }
      if (key === 'scheme') f.account = was ? SAMPLE_ACCOUNT[value] : '';
      if (key === 'scheme' || key === 'security') drawFields();
      remake();
    };
    if (how === 'tick') return el('label', { class: 'f tick ' + (cls || '') }, el('input', { type: 'checkbox', checked: !!f[key], onchange: set }), el('span', {}, label));
    const id = 'f-' + key;
    const input = how === 'area' ? el('textarea', { id, oninput: set }, f[key] || '')
      : Array.isArray(how) ? el('select', { id, onchange: set }, options(how, f[key] || how[0][0]))
        : el('input', Object.assign({ id, value: f[key] || '', oninput: set }, how));
    // An invented detail is there to be typed over, so one tap selects it all.
    if (!Array.isArray(how)) input.addEventListener('focus', () => { if (S.samples.has(S.kind)) setTimeout(() => input.select()); });
    if (S.kind === 'link') return el('div', { class: 'f' }, el('label', { for: id }, label), el('div', { class: 'withpaste' }, input, el('button', { type: 'button', id: 'paste-url', onclick: pasteAddress }, 'Paste')));
    return field(label, input, cls);
  });
  keepFocus($('fields'), () => fill($('fields'), nodes));
}
// One press puts a copied address in. Where the browser keeps the clipboard
// to itself, the box is made ready to paste into by hand.
async function pasteAddress() {
  let text = '';
  try { text = (await navigator.clipboard.readText()).trim(); } catch (e) { /* not allowed here */ }
  const box = $('f-url');
  if (!box) return;
  if (text) { box.value = text; box.dispatchEvent(new Event('input')); return; }
  box.focus();
  box.select();
  $('say-notes').append(el('p', { class: 'note' }, TOUCH ? 'Press and hold in the box, then choose Paste.' : 'The box is ready: press Ctrl and V, or Command and V, to paste.'));
}
function clearSamples(keep) {
  for (const kind of S.samples) for (const [key, , how] of FORMS[kind]) if (!Array.isArray(how) && !(kind === S.kind && key === keep)) S.fields[kind][key] = '';
  S.samples.clear();
}
function sayNotes() {
  const p = S.payload;
  const out = [];
  if (S.exact) out.push(el('p', { class: 'note' }, 'This is an exact copy of the code you read. Change anything above to make a new one.'));
  for (const n of p.problems) out.push(el('p', { class: n.id === 'empty' ? 'note' : 'note bad' }, n.say));
  for (const n of p.notes) {
    const line = el('p', { class: 'note' }, n.say + ' ');
    if (n.id === 'trackers-off') line.append(el('button', { type: 'button', onclick: () => { S.clean = false; remake(); } }, 'Keep the tracking'));
    if (n.id === 'trackers') line.append(el('button', { type: 'button', onclick: () => { S.clean = true; remake(); } }, 'Leave it out'));
    out.push(line);
  }
  keepFocus($('say-notes'), () => fill($('say-notes'), out));
}

/* ---- making it ---- */
const measureLater = later(measureReach, 120);
function currentPayload() {
  if (S.exact) return { text: S.exact.text, notes: [], problems: [] };
  return buildPayload(S.kind, Object.assign({ clean: S.clean }, S.fields[S.kind]));
}
function remake(opts) {
  S.payload = currentPayload();
  S.reach = null;
  $('test').classList.add('waiting');
  $('saved').textContent = '';
  if ($('print-done')) $('print-done').textContent = '';
  const colours = judgeColours(S.style.ink, S.style.paper);
  if (colours.grade === 'stop') S.payload.problems.push({ id: 'colours', say: colours.say + ' Change one under Colours, shape and logo.' });
  let code = null;
  if (!S.payload.problems.length) {
    try { code = S.exact || codeFor(S.payload, { level: S.level }); } catch (e) { S.payload.problems.push({ id: 'too-long', say: e.message }); }
  }
  sayNotes();
  $('save').setAttribute('aria-disabled', String(!code));
  $('panel').classList.toggle('stale', !code);
  $('stale').hidden = !!code;
  $('stale').textContent = S.payload.problems.every(p => p.id === 'empty') ? 'Waiting for the details.' : 'The last one that worked. See the note in red.';
  $('print').classList.toggle('stale', !code);
  if (!code) {
    tester.stop();
    reachRun++;
    $('far').textContent = '…';
    $('far-say').textContent = 'until that is put right';
    $('reach').className = '';
    lookChanged();
    return;
  }
  $('far').textContent = '…';
  $('far-say').textContent = 'testing how far away it reads';
  $('reach').className = 'busy-now';
  suggestWords();
  const before = S.code;
  S.code = code;
  if (S.style.logo && !S.logoSet) S.style.logoSize = Math.max(0.12, bestLogoShare(code));
  S.drawing = drawCode(code, S.style);
  layTiles(before, opts && opts.still);
  sayLook();
  $('mini').innerHTML = codeSvg(S.drawing, { logoSrc: S.style.logoThumb });
  if ($('look-keep').checked && !rememberLook(true)) $('look-keep').checked = false;
  lookChanged();
  drawPreview();
  measureLater();
}
// Until someone writes their own, the words on the printed piece follow what
// the code does.
function suggestWords() {
  if (P.touched || (S.samples.has('link') && S.kind === 'link')) return;
  const f = S.fields[S.kind];
  const site = /^https?:\/\/(?:www\.)?([^/?#]+)/.exec(S.payload.text);
  const words = {
    link: ['Scan me', site ? site[1] : ''], wifi: ['Free Wi-Fi', f.ssid], contact: [f.name || f.org, f.name ? f.org : ''], event: [f.title, f.place ? 'At ' + f.place + '. Scan to add it' : 'Scan to add it to your calendar'],
    pay: ['Scan to pay', [f.name, f.amount].filter(Boolean).join(', ')], message: ['Message us', 'Scan to start'], email: ['Email us', f.to], phone: ['Call us', f.number], text: ['', '']
  }[S.kind];
  S.title = words[0] || '';
  S.line = words[1] || '';
  for (const [id, v] of [['words-title', S.title], ['words-line', S.line]]) if ($(id)) $(id).value = v;
}
let reachRun = 0;
async function measureReach() {
  const run = ++reachRun;
  tester.stop();
  const want = S.code.text;
  const print = await printOf(S.drawing);
  if (run !== reachRun) return;
  S.print = print;
  try {
    let reach = { steady: await tester.run('limit', print, want, 'steady') };
    // The grain in a far picture can fill in a hidden square by luck. A design
    // that does not read sharp and close to does not read.
    if (reach.steady) {
      const sharp = await tester.run('read', { w: print.w, h: print.h, px: print.px }, { quick: true, invert: print.flip });
      if (!sharp.codes.some(c => c.text === want)) reach = null;
    }
    if (run !== reachRun) return;
    S.reach = reach || { steady: null, shaky: null, dim: null, side: null };
  } catch (e) { if (e !== STOPPED) throw e; return; }
  sayReach();
  for (const fn of watchers) fn();
}
// The list follows the look chosen here, once it has settled.
const relist = later(() => { if (L.table) runList(true); }, 300);
function lookChanged() {
  const s = S.style;
  const look = JSON.stringify([s.ink, s.paper, s.shape, s.corner, s.logo ? s.logo.length : 0, s.logoSize, S.level]);
  if (S.look && S.look !== look) relist();
  S.look = look;
}
function metresAt(how) {
  const p = S.reach && S.reach[how];
  return p ? PHONE_PIXELS * S.mm / S.code.size / p : 0;
}
// Never call a distance easy when the design itself gives out sooner.
function easyFor(mm) {
  const easy = easyDistance(mm, S.code.size);
  if (!S.reach) return easy;
  return S.reach.steady ? Math.min(easy, PHONE_PIXELS * mm / S.code.size / S.reach.steady) : 0;
}
function sayReach() {
  if (!S.reach || S.payload.problems.length) return;
  const far = metresAt('steady');
  $('far').textContent = far ? sayDistance(far) : 'No luck';
  $('reach').className = far ? 'tested' : 'failed';
  // Beside a design that does not read, the loose tile has nothing true to say.
  $('loose').hidden = S.looseAt < 0 || !far;
  $('far-say').textContent = far ? 'Tested. A steady phone reads it from this far,' : S.style.logo ? 'this design does not read. Make the logo smaller, or try plainer colours.' : 'this design does not read. Try plainer colours or squares.';
}

/* ---- the wall of tiles ---- */
const mosaic = $('mosaic');
let tileRun = 0;
function tone(i) { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); }
function pickLoose(code) {
  // A dark tile low down on the right whose loss costs a single repair.
  const n = code.size;
  const f = functionModules(code.version);
  for (let y = n - 3; y > n / 2; y--) for (let x = n - 2; x > n / 2; x--) {
    if (code.grid[y][x] && !f[y][x] && !code.grid[y - 1][x] && !code.grid[y][x - 1] && damageOf(code, new Set([y * n + x])).worst <= 1) return y * n + x;
  }
  return -1;
}
function layTiles(before, still) {
  const code = S.code;
  const span = code.size + 8;
  const box = $('panel').clientWidth;
  const ratio = Math.min(2.5, window.devicePixelRatio || 1);
  mosaic.width = mosaic.height = Math.round(box * ratio);
  const u = box / span;
  document.documentElement.style.setProperty('--u', u + 'px');
  S.looseAt = S.loose ? pickLoose(code) : -1;
  const ink = rgbOf(S.style.ink);
  const paper = rgbOf(S.style.paper);
  $('loose').hidden = S.looseAt < 0;
  $('loose').firstElementChild.style.background = 'rgb(' + ink.map((v, i) => Math.round(v * 0.8 + [60, 120, 170][i] * 0.2)) + ')';
  const spare = damageOf(code, new Set(S.looseAt >= 0 ? [S.looseAt] : [])).repairs;
  $('loose').setAttribute('aria-label', 'One tile has come off. The code still reads, because it can lose ' + spare + (code.version > 2 ? ' pieces in each part' : ' pieces') + '. Put the tile back.');
  $('loose').title = 'One has come off. It still scans. Click to put it back.';
  mosaic.setAttribute('aria-label', 'QR code. ' + explain(code.text).does);
  const same = before && before.size === code.size;
  const changed = [];
  if (same && !still && !calm()) for (let y = 0; y < code.size; y++) for (let x = 0; x < code.size; x++) if (before.grid[y][x] !== code.grid[y][x]) changed.push(y * code.size + x);
  const run = ++tileRun;
  const g = mosaic.getContext('2d');
  const patch = S.style.logo ? logoPatch(code, S.style.logoSize) : null;
  const t = mosaic.width / span;
  const grout = Math.max(1, t * 0.055);
  const bed = 'rgb(' + ink.map((v, i) => Math.round(v * 0.55 + [140, 165, 175][i] * 0.45)) + ')';
  const tile = (cx, cy, dark, size) => {
    const i = cy * span + cx;
    const wobble = (tone(i) - 0.5) * (dark ? 26 : 11);
    const c = dark ? ink : paper;
    const w = (t - grout) * size;
    const x = cx * t + grout / 2 + (t - grout - w) / 2;
    const y = cy * t + grout / 2 + (t - grout - w) / 2;
    if (dark && size === 1) { g.fillStyle = bed; g.fillRect(cx * t, cy * t, t, t); }
    g.fillStyle = 'rgb(' + c.map(v => Math.max(0, Math.min(255, Math.round(v + wobble - (dark ? 0 : 5))))) + ')';
    g.fillRect(x, y, w, w);
    if (w < 6) return;
    const e = Math.max(1, w * 0.07);
    g.fillStyle = dark ? 'rgba(255,255,255,.2)' : 'rgba(255,255,255,.75)';
    g.fillRect(x, y, w, e); g.fillRect(x, y, e, w);
    g.fillStyle = dark ? 'rgba(0,0,0,.34)' : 'rgba(6,43,69,.09)';
    g.fillRect(x, y + w - e, w, e); g.fillRect(x + w - e, y, e, w);
  };
  const gap = (cx, cy) => {
    const x = cx * t; const y = cy * t;
    g.fillStyle = '#c9c4b8';
    g.fillRect(x, y, t, t);
    g.strokeStyle = 'rgba(80,70,60,.3)';
    g.lineWidth = Math.max(1, t * 0.05);
    for (let k = 0.2; k < 1; k += 0.2) { g.beginPath(); g.moveTo(x + t * 0.1, y + t * k); g.lineTo(x + t * 0.9, y + t * (k + 0.05)); g.stroke(); }
    g.fillStyle = 'rgba(0,0,0,.28)';
    g.fillRect(x, y, t, t * 0.09); g.fillRect(x, y, t * 0.09, t);
  };
  const whole = mask => {
    g.fillStyle = 'rgb(' + paper.map((v, i) => Math.round(v * 0.82 + [6, 43, 69][i] * 0.1)) + ')';
    g.fillRect(0, 0, mosaic.width, mosaic.height);
    for (let y = 0; y < span; y++) for (let x = 0; x < span; x++) {
      const mx = x - 4; const my = y - 4;
      const in_ = mx >= 0 && my >= 0 && mx < code.size && my < code.size;
      const at = my * code.size + mx;
      if (in_ && at === S.looseAt) { gap(x, y); continue; }
      if (in_ && mask && mask.has(at)) tile(x, y, !code.grid[my][mx], 1);
      else tile(x, y, in_ && code.grid[my][mx] && !inPatch(patch, mx, my), 1);
    }
    if (patch) picture(S.style.logo).then(i => {
      if (run !== tileRun) return;
      const l = fitInside({ x: patch.x + 4.4, y: patch.y + 4.4, w: patch.w - 0.8, h: patch.h - 0.8 }, i.naturalWidth / i.naturalHeight);
      g.drawImage(i, l.x * t, l.y * t, l.w * t, l.h * t);
    }, () => {});
  };
  if (!changed.length) { whole(null); return; }
  whole(new Set(changed));
  // Changed tiles are pressed in from the side the typing came from.
  const start = performance.now();
  const done = new Set();
  const step = now => {
    if (run !== tileRun) return;
    for (const at of changed) {
      if (done.has(at)) continue;
      const x = at % code.size;
      const y = (at - x) / code.size;
      const age = (now - start - (code.size - x) * 5) / 170;
      if (age <= 0) continue;
      const k = Math.min(1, age);
      const ease = 1 - (1 - k) ** 3;
      if (at === S.looseAt) { gap(x + 4, y + 4); done.add(at); continue; }
      tile(x + 4, y + 4, code.grid[y][x] && !inPatch(patch, x, y), 0.55 + 0.45 * ease);
      if (k === 1) done.add(at);
    }
    // One clean pass at the end puts the logo and the grout back on top.
    if (done.size < changed.length) requestAnimationFrame(step); else whole(null);
  };
  requestAnimationFrame(step);
}
// Slightly uneven glaze for the wall behind everything.
function glaze() {
  const n = 12;
  const px = 24;
  const c = el('canvas', { width: n * px, height: n * px });
  const g = c.getContext('2d');
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const k = tone(y * 31 + x * 7 + 3);
    g.fillStyle = k > 0.5 ? 'rgba(255,255,255,' + ((k - 0.5) * 0.6).toFixed(3) + ')' : 'rgba(6,43,69,' + ((0.5 - k) * 0.32).toFixed(3) + ')';
    g.fillRect(x * px, y * px, px, px);
  }
  document.documentElement.style.setProperty('--tiles', 'url(' + c.toDataURL() + ')');
}

/* ---- looks ---- */
function sampleShape(shape, corner) {
  const cells = [[0, 0], [1, 0], [2, 1], [0, 2], [2, 2], [1, 2], [2, 0]];
  const cmds = [];
  if (corner) {
    const [a, b, c] = corner === 'round' ? [3.5, 2.5, 1.5] : corner === 'soft' ? [2, 1.3, 0.8] : [0, 0, 0];
    roundRect(cmds, 0, 0, 7, 7, a); roundRect(cmds, 1, 1, 5, 5, b); roundRect(cmds, 2, 2, 3, 3, c);
    return '<svg viewBox="-.3 -.3 7.6 7.6" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="' + pathData(cmds) + '"/></svg>';
  }
  if (shape === 'dot' || shape === 'tile') for (const [x, y] of cells) roundRect(cmds, x + 0.06, y + 0.06, 0.88, 0.88, shape === 'dot' ? 0.44 : 0.14);
  else for (const l of traceCells((x, y) => cells.some(c => c[0] === x && c[1] === y), 3)) loopPath(cmds, l, shape === 'soft' ? 0.36 : 0, 0, 0);
  return '<svg viewBox="-.2 -.2 3.4 3.4" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="' + pathData(cmds) + '"/></svg>';
}
function drawLook() { keepFocus($('look'), drawLookNow); }
function drawLookNow() {
  const group = (id, list, key) => fill($(id), list.map(([v, t]) => el('button', { type: 'button', 'aria-pressed': String(S.style[key] === v), html: (key === 'shape' ? sampleShape(v) : sampleShape('', v)) + t, onclick: () => { S.style[key] = v; drawLook(); remake({ still: true }); } })));
  group('shape', SHAPES, 'shape');
  group('corner', CORNERS, 'corner');
  fill($('swatches'), SWATCHES.map(([a, b, name]) => el('button', { type: 'button', title: name, 'aria-label': name, style: '--a:' + a + ';--b:' + b, onclick: () => { S.style.ink = a; S.style.paper = b; drawLook(); remake({ still: true }); } })));
  $('ink').value = S.style.ink;
  $('paper').value = S.style.paper;
  const on = !!S.style.logo;
  $('logo-pick').textContent = on ? 'Take the logo out' : 'Put a logo in the middle';
  $('logo-size').hidden = !on;
  if (on) $('logo-range').value = Math.round(S.style.logoSize * 100);
}
function sayLook() {
  const out = [];
  const c = judgeColours(S.style.ink, S.style.paper);
  if (c.say) out.push(c.say);
  if (S.style.logo) {
    const d = damageOf(S.code, patchModules(S.code, logoPatch(S.code, S.style.logoSize)));
    out.push(d.ok ? 'The logo uses ' + d.worst + ' of the ' + d.repairs + ' repairs this code can make' + (d.share > 0.6 ? ', which leaves little for scratches. Make it smaller.' : ', leaving the rest for wear and tear.') : 'The logo covers more than the code can repair. Make it smaller.');
  }
  fill($('look-say'), out.join(' '));
}
async function setLogo(file) {
  try {
    const src = await new Promise((yes, no) => { const r = new FileReader(); r.onload = () => yes(r.result); r.onerror = no; r.readAsDataURL(file); });
    Object.assign(S.style, await smallLogo(src));
    PICTURES.delete(src);
    S.logoSet = false;
    S.levelBefore = S.level;
    S.level = 'Q';
    S.exact = null;
    fill($('logo-say'));
    remake({ still: true });
    drawLook();
  } catch (e) { fill($('logo-say'), '“' + file.name + '” could not be opened as a picture. Try a PNG, JPEG or SVG.'); }
}

/* ---- saving one ---- */
function fileTitle() {
  if (S.exact) return 'qr-code-copy';
  const f = S.fields[S.kind];
  let t = { wifi: f.ssid, contact: f.name, event: f.title, pay: f.name, email: f.to, message: 'message', phone: f.number, text: (f.text || '').slice(0, 30) }[S.kind];
  if (S.kind === 'link') { try { const u = new URL(S.payload.text); t = u.hostname.replace(/^www\./, '') + u.pathname; } catch (e) { t = 'link'; } }
  return 'qr ' + safeName(String(t || S.kind).replace(/[/]+/g, ' ').replace(/\.$/, ''), S.kind);
}
// Said after anything is saved while the design itself does not read.
const deadWarning = () => (S.reach && !S.reach.steady ? ' But this design does not read, so change it before you use it.' : '');
async function saveAs(how) {
  if (!S.code || S.payload.problems.length) { say($('saved'), 'Fix the line marked in red first.'); return; }
  const d = S.drawing;
  const width = sayMm(S.mm) + ' wide';
  if (how === 'svg') {
    const svg = codeSvg(d, { mm: S.mm, title: explain(S.code.text).does });
    download(fileTitle() + '.svg', svg, 'image/svg+xml');
    say($('saved'), 'Saved ' + fileTitle() + '.svg, ' + width + '. It stays sharp at any size.' + deadWarning());
  } else if (how === 'png') {
    const p = await pngOf(d, S.mm);
    download(fileTitle() + '.png', p.bytes, 'image/png');
    say($('saved'), 'Saved ' + fileTitle() + '.png, ' + p.side + ' pixels square. It drops into Word at ' + width + '.' + deadWarning());
  } else if (how === 'pdf') {
    const full = S.mm / d.modules * d.span;
    const bytes = await pagesPdf([{ w: full, h: full, marks: [{ type: 'code', drawing: d, x: 0, y: 0, side: full }] }], fonts(), { title: explain(S.code.text).does, logoPixels, drawText });
    download(fileTitle() + '.pdf', bytes, 'application/pdf');
    say($('saved'), 'Saved ' + fileTitle() + '.pdf, with the code exactly ' + width + ' and its blank margin round it.' + deadWarning());
  } else {
    const p = await pngOf(d, S.mm);
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': new Blob([p.bytes], { type: 'image/png' }) })]);
      say($('saved'), 'Copied. Paste it into your document or message.' + deadWarning());
    } catch (e) {
      download(fileTitle() + '.png', p.bytes, 'image/png');
      say($('saved'), 'This browser would not let the page use the clipboard, so it is saved as ' + fileTitle() + '.png instead.');
    }
  }
}
function say(node, text) { node.textContent = text; }

function setMm(v) {
  const was = S.mm;
  S.mm = Math.max(8, Math.min(2000, Math.round(v) || 40));
  // What was saved a moment ago was the old size.
  if (S.mm !== was) $('saved').textContent = '';
  for (const i of document.querySelectorAll('[data-mm]')) if (i !== document.activeElement) i.value = S.mm;
  sayReach();
  resized();
}
const resized = later(() => { if (S.reach && !S.payload.problems.length) for (const fn of watchers) fn(); }, 160);
function startMake() {
  glaze();
  fill($('kind'), options(KINDS.map(k => [k, KIND_WORDS[k]]), S.kind));
  $('kind').addEventListener('change', e => { S.kind = e.target.value; S.exact = null; drawFields(); remake(); });
  $('say').addEventListener('submit', e => { e.preventDefault(); if (TOUCH) document.activeElement.blur(); });
  $('mm').setAttribute('data-mm', '');
  $('mm').addEventListener('input', e => { if (+e.target.value >= 8) setMm(+e.target.value); });
  $('mm').addEventListener('change', e => { setMm(+e.target.value); e.target.value = S.mm; });
  $('mm-less').addEventListener('click', () => setMm(S.mm - (S.mm > 100 ? 10 : 5)));
  $('mm-more').addEventListener('click', () => setMm(S.mm + (S.mm >= 100 ? 10 : 5)));
  for (const b of $('save').querySelectorAll('button')) b.addEventListener('click', () => saveAs(b.dataset.save));
  $('ink').addEventListener('input', e => { S.style.ink = e.target.value; remake({ still: true }); });
  $('paper').addEventListener('input', e => { S.style.paper = e.target.value; remake({ still: true }); });
  $('logo-pick').addEventListener('click', () => {
    if (!S.style.logo) { $('logo-file').click(); return; }
    S.style.logo = null;
    S.level = S.levelBefore || 'M';
    drawLook();
    remake({ still: true });
  });
  $('logo-file').addEventListener('change', e => { if (e.target.files[0]) setLogo(e.target.files[0]); e.target.value = ''; });
  $('logo-range').addEventListener('input', e => { S.style.logoSize = e.target.value / 100; S.logoSet = true; remake({ still: true }); });
  $('loose').addEventListener('click', () => { S.loose = false; layTiles(null, true); $('kind').focus({ preventScroll: true }); });
  recallLook();
  startKeep();
  drawFields();
  drawLook();
  remake({ still: true });
  addEventListener('resize', later(() => S.code && layTiles(null, true), 120));
}
