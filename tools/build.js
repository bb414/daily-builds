// Build app/index.html: one self-contained file with the fonts, the model, the
// interface and the sample data inside it, so it works offline when double-clicked.
//
//   node tools/build.js
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

function modelSource() {
  const dir = path.join(ROOT, 'src', 'model');
  const parts = fs.readdirSync(dir).filter((f) => /\.js$/.test(f)).sort().map((f) => fs.readFileSync(path.join(dir, f), 'utf8'));
  return '/* MODEL START */\n' +
    'var S104 = (function () {\n\'use strict\';\n' + parts.join('\n') + '\n})();\n' +
    "if (typeof module !== 'undefined' && module.exports) module.exports = S104;\n" +
    '/* MODEL END */';
}

function sampleProject() {
  const dir = path.join(ROOT, 'data', 'sample');
  const man = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'));
  return {
    files: man.files.map((name) => ({ name, text: fs.readFileSync(path.join(dir, name), 'utf8') })),
    manual: man.manual, person: man.person, plan: man.plan, accounts: {}, settings: {}, asOf: man.asOf, sample: true
  };
}

function fontFace(family, file, weight) {
  const b64 = fs.readFileSync(path.join(ROOT, 'src', 'fonts', file)).toString('base64');
  return `@font-face{font-family:'${family}';font-style:normal;font-weight:${weight};font-display:swap;src:url(data:font/woff2;base64,${b64}) format('woff2');}`;
}

function build() {
  const fonts = [
    '/* Sofia Sans and Sofia Sans Extra Condensed, Copyright 2019 The Sofia Sans Project Authors (github.com/lettersoup/Sofia-Sans),',
    '   licensed under the SIL Open Font License 1.1. Latin subsets only; see src/fonts for the licence text. */',
    fontFace('Sofia Sans', 'sofia-sans-latin-400-normal.woff2', 400),
    fontFace('Sofia Sans', 'sofia-sans-latin-600-normal.woff2', 600),
    fontFace('Sofia Sans', 'sofia-sans-latin-700-normal.woff2', 700),
    fontFace('Sofia Sans Extra Condensed', 'sofia-sans-extra-condensed-latin-700-normal.woff2', 700),
    fontFace('Sofia Sans Extra Condensed', 'sofia-sans-extra-condensed-latin-800-normal.woff2', 800)
  ].join('\n');
  let html = read('src/shell.html');
  // Work the sample through now, so the headline's result is in the page even before scripts run.
  const S104 = new Function('module', modelSource() + '\nreturn S104;')({});
  const sp = sampleProject();
  html = html.replace('<!--HERO_DETAIL-->', S104.headline(S104.run(sp, { asOf: sp.asOf }), true));
  const sample = JSON.stringify(sampleProject()).replace(/</g, '\\u003c');
  const parts = {
    '/*FONTS*/': fonts,
    '/*STYLES*/': read('src/styles.css'),
    '<!--HERO-->': read('src/hero.svg'),
    '/*MODEL*/': modelSource(),
    '/*SAMPLE*/': 'var SAMPLE_PROJECT = ' + sample + ';',
    '/*UI*/': read('src/ui.js')
  };
  for (const [k, v] of Object.entries(parts)) {
    if (html.indexOf(k) < 0) throw new Error('Missing placeholder ' + k);
    html = html.split(k).join(v);
  }
  // The template people download is the same file as the one in data/templates.
  fs.mkdirSync(path.join(ROOT, 'data', 'templates'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'data', 'templates', 'template-trades.csv'), S104.templateCSV());
  fs.mkdirSync(path.join(ROOT, 'app'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'app', 'index.html'), html);
  return html.length;
}

module.exports = { modelSource, sampleProject };
if (require.main === module) {
  const n = build();
  console.log('Wrote app/index.html (' + Math.round(n / 1024) + ' KB)');
}
