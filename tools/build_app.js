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
    ['Rubik', 700, 'rubik-latin-700-normal.woff2'],
    ['Rubik', 800, 'rubik-latin-800-normal.woff2'],
    ['Instrument Sans', 400, 'instrument-sans-latin-400-normal.woff2'],
    ['Instrument Sans', 600, 'instrument-sans-latin-600-normal.woff2'],
    ['Instrument Sans', 700, 'instrument-sans-latin-700-normal.woff2'],
  ];
  return '/* Fonts: Rubik and Instrument Sans (Latin subsets), both under the SIL Open Font License 1.1.\n' +
    '   Embedded so the page works offline. Licence texts: src/fonts/OFL-rubik.txt and src/fonts/OFL-instrument-sans.txt */\n' +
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
    '<!--{{HERO_SVG}}-->': read('src/hero.svg').replace(/<\?xml[^>]*>\s*/, ''),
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
