/* ------------------------------------------------------------------
   What a phone would see. Takes the finished print (logo, colours and
   all), shrinks it to the pixels a phone camera gets at a distance, adds
   the blur, grain, shade and slant of real life, then tries to read it.
   ------------------------------------------------------------------ */

// A phone's live picture is about 1,920 pixels across a 65 degree view,
// which works out at 1,500 pixels for anything as wide as it is far away.
const PHONE_PIXELS = 1500;
// Five pixels for every module is easy for any phone; below two, few manage.
const EASY_PIXELS = 5;

function easyDistance(codeMm, modules) { return PHONE_PIXELS * codeMm / modules / EASY_PIXELS; }
function sizeForDistance(distanceMm, modules) { return distanceMm * modules * EASY_PIXELS / PHONE_PIXELS; }

function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function blurImage(img, sigma) {
  if (sigma < 0.2) return img;
  const r = Math.max(1, Math.ceil(sigma * 2.5));
  const k = [];
  let sum = 0;
  for (let i = -r; i <= r; i++) { const v = Math.exp(-i * i / (2 * sigma * sigma)); k.push(v); sum += v; }
  const { w, h } = img;
  const mid = new Float32Array(w * h);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let s = 0;
    for (let i = -r; i <= r; i++) s += k[i + r] * img.px[y * w + Math.min(w - 1, Math.max(0, x + i))];
    mid[y * w + x] = s / sum;
  }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let s = 0;
    for (let i = -r; i <= r; i++) s += k[i + r] * mid[Math.min(h - 1, Math.max(0, y + i)) * w + x];
    out[y * w + x] = s / sum;
  }
  return { w, h, px: out };
}

const CONDITIONS = {
  steady: { blur: 0.55, grain: 4, shade: 0.1, light: 1, slant: 0.04 },
  shaky: { blur: 1.05, grain: 6, shade: 0.15, light: 0.95, slant: 0.1 },
  dim: { blur: 0.75, grain: 13, shade: 0.45, light: 0.42, slant: 0.06 },
  side: { blur: 0.65, grain: 5, shade: 0.2, light: 0.95, slant: 0.5 }
};

/* print: { w, h, px, modules } where modules counts the margin too.
   pixels: how many camera pixels one module gets. */
function photograph(print, pixels, how, seed) {
  const c = typeof how === 'string' ? CONDITIONS[how] : how;
  const rnd = seeded(seed || 1);
  const side = print.modules * pixels;
  const size = Math.max(24, Math.ceil(side * 1.12));
  // Average down first, so nothing is lost between camera pixels.
  const perModule = print.w / print.modules;
  const work = pixels < perModule * 0.9 ? shrink(print, Math.max(pixels * 1.5, 3) / perModule) : print;
  const k = work.w / print.modules;
  const slant = c.slant;
  const turn = (rnd() - 0.5) * 0.12;
  const jitterX = rnd();
  const jitterY = rnd();
  const px = new Uint8Array(size * size);
  const cos = Math.cos(turn);
  const sin = Math.sin(turn);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    let u = (x - size / 2 + jitterX) / side;
    let v = (y - size / 2 + jitterY) / side;
    [u, v] = [u * cos - v * sin, u * sin + v * cos];
    // Seen from the side, the far edge is smaller and the width squeezed.
    const depth = 1 + slant * u * 0.9;
    const sx = u * (1 + slant * 0.35) / depth;
    const sy = v / depth;
    const mx = (sx + 0.5) * print.modules;
    const my = (sy + 0.5) * print.modules;
    const g = mx < 0 || my < 0 || mx > print.modules || my > print.modules ? 168 : sampleGrey(work, mx * k - 0.5, my * k - 0.5);
    px[y * size + x] = g;
  }
  const soft = blurImage({ w: size, h: size, px }, c.blur);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const i = y * size + x;
    const shade = 1 - c.shade * (x / size);
    const noise = (rnd() + rnd() + rnd() - 1.5) * 2 * c.grain;
    const v = (soft.px[i] * 0.86 + 12) * c.light * shade + noise;
    soft.px[i] = v < 0 ? 0 : v > 255 ? 255 : v;
  }
  return soft;
}

// A phone looks at many frames a second, so give it three goes.
function canRead(print, pixels, how, want) {
  for (let seed = 1; seed <= 3; seed++) {
    const shot = photograph(print, pixels, how, seed * 7919);
    const r = readPicture(shot, { quick: true, invert: print.flip });
    if (r.codes.some(c => c.text === want)) return { ok: true, shot, tries: seed, code: r.codes[0] };
    if (seed === 3) return { ok: false, shot, tries: 3 };
  }
}
/* The farthest a print can be read from, as pixels per module, or null if it
   does not read at all. Looks halfway between what reads and what does not
   until they are neighbours on the ladder, each about 15 per cent apart. */
const LADDER = [12, 8, 6, 5, 4.2, 3.5, 3, 2.6, 2.3, 2, 1.75, 1.5, 1.3, 1.15, 1];
function readingLimit(print, how, want) {
  const steps = print.modules > 100 ? LADDER.slice(2) : LADDER;
  let reads = -1;
  let fails = steps.length;
  while (fails - reads > 1) {
    const mid = (reads + fails) >> 1;
    if (canRead(print, steps[mid], how, want).ok) reads = mid; else fails = mid;
  }
  return reads < 0 ? null : steps[reads];
}
// A plain print from the grid alone, for tests and for batch checks.
function plainPrint(code, quiet, scale) {
  const q = quiet == null ? 4 : quiet;
  const s = scale || 6;
  const n = code.size + 2 * q;
  const px = new Uint8Array(n * n * s * s).fill(255);
  for (let y = 0; y < code.size; y++) for (let x = 0; x < code.size; x++) if (code.grid[y][x]) {
    for (let j = 0; j < s; j++) px.fill(0, ((y + q) * s + j) * n * s + (x + q) * s, ((y + q) * s + j) * n * s + (x + q + 1) * s);
  }
  return { w: n * s, h: n * s, px, modules: n };
}
