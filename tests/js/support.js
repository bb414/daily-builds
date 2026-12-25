// Shared pieces for the *.test.js files: made-up pages, a scratch folder, outside tools and a
// small PNG reader for checking rendered pixels. Not a test file itself.
const fs = require('fs');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const { spawnSync } = require('child_process');
const { context, ROOT } = require('./load-model');

const { M, PDFLib, bytes, sandbox } = context();
// pdf-lib checks dates with instanceof, so they must be made inside the sandbox too
const SandboxDate = require('vm').runInContext('Date', sandbox);
const dateOf = (ms) => new SandboxDate(ms);
const A4 = [595.28, 841.89];

// Outputs go here; set FOLD_HERE_TEST_OUT to keep them somewhere else.
const SCRATCH = process.env.FOLD_HERE_TEST_OUT || path.join(os.tmpdir(), 'fold-here-js-out');
fs.mkdirSync(SCRATCH, { recursive: true });

// Objects made inside the model's sandbox have that sandbox's prototypes, so compare copies.
const plain = (x) => JSON.parse(JSON.stringify(x));
const same = (actual, expected, msg) => require('node:assert/strict').deepEqual(plain(actual), plain(expected), msg);

// A page as pageList would hand it to the planners.
function page(id, w, h, extra) {
  return Object.assign({ id: String(id), file: 0, index: Number(id) || 0, half: null, kind: 'pdf',
    box: [0, 0, w, h], w, h, rotate: 0, facts: {}, name: 'made-up.pdf' }, extra || {});
}
function pagesOf(n, w, h, facts) {
  const out = [];
  for (let i = 0; i < n; i += 1) out.push(page(i, w || A4[0], h || A4[1], { index: i, facts: Object.assign({}, facts || {}) }));
  return out;
}

const near = (a, b, tol) => Math.abs(a - b) <= (tol === undefined ? 1e-6 : tol);
const centre = (r) => [r[0] + r[2] / 2, r[1] + r[3] / 2];

function have(cmd) {
  const r = spawnSync(cmd, ['--version'], { encoding: 'utf8', timeout: 10000 });
  return !r.error;
}
function run(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: 'utf8' });
  if (r.error) throw r.error;
  return r;
}

// Decode an 8-bit, non-interlaced PNG (what pdftoppm writes) into a pixel reader.
function decodePng(buf) {
  let pos = 8; let width = 0; let height = 0; let depth = 0; let type = 0; const idat = [];
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos);
    const kind = buf.toString('latin1', pos + 4, pos + 8);
    const data = buf.subarray(pos + 8, pos + 8 + len);
    if (kind === 'IHDR') { width = data.readUInt32BE(0); height = data.readUInt32BE(4); depth = data[8]; type = data[9]; }
    if (kind === 'IDAT') idat.push(data);
    if (kind === 'IEND') break;
    pos += 12 + len;
  }
  if (depth !== 8) throw new Error('only 8-bit PNGs are read here');
  const bpp = { 0: 1, 2: 3, 4: 2, 6: 4 }[type];
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const stride = width * bpp;
  const out = Buffer.alloc(height * stride);
  for (let y = 0; y < height; y += 1) {
    const filter = raw[y * (stride + 1)];
    const row = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let x = 0; x < stride; x += 1) {
      const a = x >= bpp ? out[y * stride + x - bpp] : 0;
      const b = y ? out[(y - 1) * stride + x] : 0;
      const c = x >= bpp && y ? out[(y - 1) * stride + x - bpp] : 0;
      let v = row[x];
      if (filter === 1) v += a;
      else if (filter === 2) v += b;
      else if (filter === 3) v += (a + b) >> 1;
      else if (filter === 4) {
        const p = a + b - c; const pa = Math.abs(p - a); const pb = Math.abs(p - b); const pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : (pb <= pc ? b : c);
      }
      out[y * stride + x] = v & 255;
    }
  }
  const at = (x, y) => { const i = (y * width + x) * bpp; return bpp >= 3 ? [out[i], out[i + 1], out[i + 2]] : [out[i], out[i], out[i]]; };
  return { width, height, at };
}

// Render one page of a PDF with pdftoppm and return its pixels, with a helper that measures
// the share of pixels inside a rectangle given in PDF points that pass a test.
function render(pdfPath, pageNo, res) {
  const prefix = path.join(SCRATCH, path.basename(pdfPath, '.pdf') + '-r' + pageNo);
  run('pdftoppm', ['-r', String(res), '-png', '-f', String(pageNo), '-l', String(pageNo), '-singlefile', pdfPath, prefix]);
  const img = decodePng(fs.readFileSync(prefix + '.png'));
  const k = res / 72;
  img.share = (rect, sheetH, test) => {
    const [x, y, w, h] = rect;
    const x0 = Math.ceil(x * k) + 1; const x1 = Math.floor((x + w) * k) - 1;
    const y0 = Math.ceil((sheetH - y - h) * k) + 1; const y1 = Math.floor((sheetH - y) * k) - 1;
    let hit = 0; let all = 0;
    for (let py = Math.max(0, y0); py < Math.min(img.height, y1); py += 1) {
      for (let px = Math.max(0, x0); px < Math.min(img.width, x1); px += 1) { all += 1; if (test(img.at(px, py))) hit += 1; }
    }
    if (!all) throw new Error('the rectangle ' + JSON.stringify(rect) + ' covers no whole pixels');
    return hit / all;
  };
  return img;
}
const like = (rgb, tol) => (p) => Math.abs(p[0] - rgb[0]) <= tol && Math.abs(p[1] - rgb[1]) <= tol && Math.abs(p[2] - rgb[2]) <= tol;
const inked = (p) => p[0] < 243 || p[1] < 243 || p[2] < 243;

module.exports = { M, PDFLib, bytes, dateOf, ROOT, A4, SCRATCH, plain, same, page, pagesOf, near, centre, have, run, decodePng, render, like, inked };
