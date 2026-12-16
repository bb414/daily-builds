/* ------------------------------------------------------------------
   Judging a code that already exists: is the margin clear, is there
   enough contrast, how worn is it, and is it big enough for where it
   will hang?
   ------------------------------------------------------------------ */

function measureCode(img, r) {
  const n = r.size;
  const read = (x, y) => { const [a, b] = project(r.map, x, y); return a < -1.5 || b < -1.5 || a > img.w + 0.5 || b > img.h + 0.5 ? null : sampleGrey(img, a, b); };
  // A mirrored code was turned over to read it, so turn it back to look at it.
  const grid = r.mirrored ? transpose(r.grid) : r.grid;
  let dark = 0; let light = 0; let nd = 0; let nl = 0;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const v = read(x + 0.5, y + 0.5);
    if (v == null) continue;
    if (grid[y][x]) { dark += v; nd++; } else { light += v; nl++; }
  }
  dark /= nd || 1;
  light /= nl || 1;
  const cut = (dark + light) / 2;
  const isDark = v => (dark < light ? v < cut : v > cut);
  // Walk outwards from each side until something other than paper turns up.
  const sides = [];
  for (let s = 0; s < 4; s++) {
    let clear = 0;
    let cropped = false;
    for (let ring = 0; ring < 8; ring++) {
      let hits = 0;
      let seen = 0;
      for (let i = 0; i <= n * 2; i++) {
        const along = i / 2;
        const out = ring / 2 + 0.35;
        const v = s === 0 ? read(along, -out) : s === 1 ? read(n + out, along) : s === 2 ? read(along, n + out) : read(-out, along);
        if (v == null) continue;
        seen++;
        if (isDark(v)) hits++;
      }
      if (seen < n) { cropped = true; break; }
      if (hits / seen > 0.05) break;
      clear = (ring + 1) / 2;
    }
    sides.push({ clear, cropped });
  }
  // What was read the first time may be out by half a module in places. Now
  // that the code is squared up, a second look is fairer to it.
  let used = Math.max(...r.damage);
  let worn = r.grid.reduce((t, row, y) => t + row.reduce((u, v, x) => u + (v !== r.seen[y][x] ? 1 : 0), 0), 0);
  const grey = sampleGrid(r.flipped ? inverted(img) : img, r.map, n, null);
  if (grey) {
    const g = decideGrid(grey, n, 3);
    const again = r.mirrored ? transpose(g) : g;
    const lay = blockLayout(r.version, r.level);
    const path = dataPath(r.version);
    const bad = new Set();
    let wrong = 0;
    r.grid.forEach((row, y) => row.forEach((v, x) => { if (v !== again[y][x]) wrong++; }));
    for (let i = 0; i < lay.owner.length * 8; i++) { const x = path[i] % n; const y = (path[i] - x) / n; if (r.grid[y][x] !== again[y][x]) bad.add(i >> 3); }
    const per = new Array(lay.blocks).fill(0);
    for (const w of bad) per[lay.owner[w][0]]++;
    used = Math.min(used, Math.max(...per));
    worn = Math.min(worn, wrong);
  }
  const px = Math.sqrt(areaOf(r.outline)) / n;
  return { dark, light, gap: Math.abs(reflectance(light) - reflectance(dark)), sides, margin: Math.min(...sides.map(s => s.clear)), worn, pixels: px, used, repairs: r.repairs };
}
function areaOf(p) { let a = 0; p.forEach(([x, y], i) => { const [u, v] = p[(i + 1) % p.length]; a += x * v - u * y; }); return Math.abs(a) / 2; }

const SIDE_NAMES = ['top', 'right', 'bottom', 'left'];
/* Findings in plain words. mm: printed width of the code if known.
   distance: how far away people will stand, in mm. */
function judgeCode(r, m, opts) {
  const o = opts || {};
  const out = [];
  const add = (level, id, say) => out.push({ level, id, say });
  const tight = m.sides.map((s, i) => [s, SIDE_NAMES[i]]).filter(([s]) => s.clear < 3.5);
  if (m.margin < 3.5) {
    const worst = m.margin;
    const where = tight.map(t => t[1]);
    const list = where.length === 4 ? 'all round' : 'at the ' + where.join(' and ');
    const cut = tight.every(([s]) => s.cropped);
    if (cut) add('note', 'margin-cut', 'The picture stops too close to the code to see its margin ' + list + '. Leave at least four squares of blank space there.');
    else add(worst < 1.5 ? 'fix' : 'note', 'margin', 'There is ' + (worst < 0.5 ? 'no' : 'only about ' + worst + (worst === 1 ? ' square' : ' squares') + ' of') + ' blank margin ' + list + '. There should be four squares. Some phones will not see the code at all.');
  }
  if (m.gap < 0.4 && Math.max(m.dark, m.light) < 130) add('note', 'dark', 'The photo is dark, so there is no telling how strong the print is. The notice itself may be fine.');
  else if (m.gap < 0.2) add('fix', 'contrast', 'The dark and light parts are very alike in this picture. In print, use a darker ink or a lighter background.');
  else if (m.gap < 0.4) add('note', 'contrast', 'The contrast is on the weak side, so it may fail in dim light.');
  if (r.flipped) add('note', 'flipped', 'It is light on dark. Most phones manage, but some scanners do not.');
  if (r.mirrored) add('fix', 'mirrored', 'It is back to front. It may be a photo of the back of a window sticker, or a transfer printed the wrong way round.');
  const share = m.used / m.repairs;
  if (share > 0.6) add('fix', 'worn', 'It only just reads: ' + m.used + ' of the ' + m.repairs + ' repairs in its worst part are already in use. One more scratch could finish it.');
  else if (share > 0.25) add('note', 'worn', 'It has already used ' + m.used + ' of ' + m.repairs + ' repairs, because of a logo, damage or a poor picture.');
  if (o.mm) {
    const far = easyDistance(o.mm, r.size);
    if (o.distance && far < o.distance * 0.98) {
      const need = Math.ceil(sizeForDistance(o.distance, r.size));
      add(far < o.distance * 0.5 ? 'fix' : 'note', 'small', 'At ' + sayMm(o.mm) + ' wide it reads easily from ' + sayDistance(far) + '. For people ' + sayDistance(o.distance) + ' away, make it at least ' + sayMm(need) + '.');
    }
  }
  return out;
}
// Always rounded down, so a distance is never promised that is not there.
function sayDistance(mm) { return mm < 1000 ? Math.floor(mm / 10 + 1e-6) + ' cm' : (Math.floor(mm / 100 + 1e-6) / 10).toFixed(1).replace('.0', '') + ' m'; }
function sayMm(mm) { return mm >= 1000 ? (mm / 1000).toFixed(2).replace(/0$/, '') + ' m' : (mm < 10 ? Math.round(mm * 10) / 10 : Math.round(mm)) + ' mm'; }
