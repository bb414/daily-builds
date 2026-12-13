// Builds app/index.html: one self-contained file with the fonts, the model, the
// interface and the compressed sample files inside it, so it works offline.
//
//     node tools/build_app.js
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const bundle = require('./bundle');

const ROOT = bundle.ROOT;
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

function fontFaces() {
  const faces = [
    ['JetBrains Mono', 400, 'jetbrains-mono-latin-400-normal.woff2'],
    ['JetBrains Mono', 700, 'jetbrains-mono-latin-700-normal.woff2'],
    ['JetBrains Mono', 800, 'jetbrains-mono-latin-800-normal.woff2'],
  ];
  return '/* Font: JetBrains Mono (Latin subset), under the SIL Open Font License 1.1.\n' +
    '   Embedded so the page works offline. Licence text: src/fonts/OFL-jetbrains-mono.txt */\n' +
    faces.map(([family, weight, file]) => {
      const b64 = fs.readFileSync(path.join(ROOT, 'src', 'fonts', file)).toString('base64');
      return "@font-face{font-family:'" + family + "';font-style:normal;font-weight:" + weight +
        ";font-display:swap;src:url(data:font/woff2;base64," + b64 + ") format('woff2')}";
    }).join('\n');
}

function sampleBlock() {
  const s = bundle.sampleInputs();
  const gz = (text) => zlib.gzipSync(Buffer.from(text, 'utf8'), { level: 9 }).toString('base64');
  const files = s.files.map((f) => ({ name: f.name, gz: gz(f.text) }));
  const note = s.manifest.deliveryNote;
  const noteText = note ? fs.readFileSync(path.join(ROOT, 'data', 'deliveries', note), 'utf8') : null;
  return JSON.stringify({ planDate: s.manifest.planDate, about: s.manifest.about, files: files,
    delivery: note ? { supplier: 'Tollgate Fudge Kitchen', name: note, gz: gz(noteText) } : null });
}

function escapeHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// The barcode at the foot of the receipt is only decoration: bars of one to four
// widths drawn from a seeded sequence, so every build draws the same one.
function barcode(seed) {
  let s = 0;
  for (const ch of seed) s = (s * 31 + ch.charCodeAt(0)) >>> 0;
  const next = () => { s = (s * 1103515245 + 12345) >>> 0; return s >>> 16; };
  const bars = [];
  let x = 0;
  const guard = () => { bars.push([x, 1]); x += 2; bars.push([x, 1]); x += 2; };
  guard();
  for (let i = 0; i < 42; i++) {
    const w = 1 + (next() % 3);
    const gap = 1 + (next() % 3);
    bars.push([x, w]);
    x += w + gap;
    if (i === 20) { x += 1; guard(); }
  }
  guard();
  const W = x;
  return '<svg class="barcode" viewBox="0 0 ' + W + ' 40" preserveAspectRatio="none" aria-hidden="true" focusable="false">' +
    bars.map(([bx, bw]) => '<rect x="' + bx + '" y="0" width="' + bw + '" height="40"/>').join('') + '</svg>';
}

function build() {
  const model = bundle.modelSource();
  const M = bundle.loadBlock(model);
  const s = bundle.sampleInputs();
  const result = M.run(s.files, { settings: { planDate: s.manifest.planDate } });
  const hero = M.heroLine(result);
  let html = read('src/shell.html');
  const parts = {
    '/*{{FONTS}}*/': fontFaces(),
    '/*{{CSS}}*/': read('src/styles.css'),
    '<!--{{BARCODE}}-->': barcode('order-day ' + s.manifest.planDate),
    '{{HERO_LINE}}': hero.html,
    '{{HERO_FACT}}': escapeHtml(hero.fact),
    '/*{{MODEL}}*/': model,
    '/*{{UI}}*/': read('src/ui.js'),
    '{{SAMPLE}}': sampleBlock().replace(/</g, '\\u003c'),
  };
  for (const k of Object.keys(parts)) {
    if (html.indexOf(k) < 0) throw new Error('Placeholder missing from shell: ' + k);
    html = html.split(k).join(parts[k]);
  }
  fs.mkdirSync(path.join(ROOT, 'app'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'app', 'index.html'), html);
  return { bytes: Buffer.byteLength(html), hero: hero };
}

if (require.main === module) {
  const r = build();
  console.log('app/index.html written: ' + Math.round(r.bytes / 1024) + ' KB');
  console.log('Hero: ' + r.hero.fact);
}

module.exports = { build };
