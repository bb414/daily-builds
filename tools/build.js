// Build app/index.html: one self-contained file with the page, its styles,
// the fonts, the packed PDF libraries, the sample files, the model and the UI.
//
//     node tools/build.js
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const ROOT = path.join(__dirname, '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p));
const b64 = (buf) => Buffer.from(buf).toString('base64');

function packed(id, file) {
  const gz = zlib.gzipSync(read(file), { level: 9 });
  return `<script type="application/x-gzip-base64" id="${id}">${b64(gz)}</script>`;
}

const fonts = `/* Archivo, by Omnibus-Type, SIL Open Font License 1.1 (fonts/OFL.txt): variable weight and width, Latin and Latin Extended. */
@font-face { font-family: 'Archivo'; font-style: normal; font-display: swap; font-weight: 100 900; font-stretch: 62% 125%;
  src: url(data:font/woff2;base64,${b64(read('fonts/archivo-latin-ext-wdth-normal.woff2'))}) format('woff2');
  unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF; }
@font-face { font-family: 'Archivo'; font-style: normal; font-display: swap; font-weight: 100 900; font-stretch: 62% 125%;
  src: url(data:font/woff2;base64,${b64(read('fonts/archivo-latin-wdth-normal.woff2'))}) format('woff2');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD; }`;

const libs = [
  '<!-- pdf.js 3.11.174 (legacy build) and its worker, Mozilla Foundation, Apache License 2.0 (vendor/pdfjs-LICENSE.txt); gzip then base64 -->',
  packed('lib-pdfjs', 'vendor/pdf.min.js'),
  packed('lib-pdfworker', 'vendor/pdf.worker.min.js'),
  '<!-- pdf-lib 1.17.1, Andrew Dillon, MIT License (vendor/pdf-lib-LICENSE.md); @pdf-lib/fontkit 1.1.1, MIT License (vendor/fontkit-LICENSE.txt); gzip then base64 -->',
  packed('lib-pdflib', 'vendor/pdf-lib.min.js'),
  packed('lib-fontkit', 'vendor/fontkit.umd.min.js'),
  '<!-- Archivo Regular and Bold as TrueType, SIL Open Font License 1.1, for writing names into PDFs; gzip then base64 -->',
  packed('font-archivo', 'fonts/Archivo-Regular.ttf'),
  packed('font-archivo-bold', 'fonts/Archivo-Bold.ttf'),
].join('\n');

const run = JSON.parse(read('samples/winter-case-cup-run.json'));
const files = {};
files[run.list] = b64(read('samples/' + run.list));
const templates = run.templates.map((t) => {
  files[t.file] = b64(read('samples/' + t.file));
  const kind = /\.pdf$/i.test(t.file) ? 'pdf' : /\.docx$/i.test(t.file) ? 'docx' : 'email';
  const out = { kind, file: t.file, label: t.label };
  if (kind === 'pdf') { out.pages = [{ w: 841.89, h: 595.28, rotate: 0 }]; out.boxes = t.boxes; }
  return out;
});
const samples = `<script type="application/json" id="samples">${JSON.stringify({ name: run.name, list: run.list, templates, settings: run.settings, files })}</script>`;

const model = require('./build_model.js');
const uiDir = path.join(ROOT, 'src', 'ui');
const ui = fs.readdirSync(uiDir).filter((f) => f.endsWith('.js')).sort().map((f) => `// ==== ${f}\n` + fs.readFileSync(path.join(uiDir, f), 'utf8')).join('\n');

let page = read('src/page.html').toString();
const put = (marker, text) => { if (!page.includes(marker)) throw new Error('missing ' + marker); page = page.split(marker).join(text); };
put('/*FONTS*/', fonts);
put('/*STYLE*/', read('src/style.css').toString());
put('<!--LIBS-->', libs);
put('<!--SAMPLES-->', samples);
put('/*MODEL*/', model.replace(/<\/script/gi, '<\\/script'));
put('/*UI*/', `(function () {\n'use strict';\n${ui.replace(/<\/script/gi, '<\\/script')}\n})();`);
fs.mkdirSync(path.join(ROOT, 'app'), { recursive: true });
fs.writeFileSync(path.join(ROOT, 'app', 'index.html'), page);
console.log(`app/index.html: ${(page.length / 1048576).toFixed(2)} MB`);
