#!/usr/bin/env node
/*
  Builds app/index.html, the single self-contained file, from src/.
  - inlines the stylesheet, the hero illustration, the fonts (base64 woff2),
    the model, the view and the interface code;
  - embeds the sample files from samples/ so the app opens worked through;
  - renders every view for the sample into the page, so it is complete before
    any script runs (and with scripts off, and when printed).
  Run: node tools/build.js
*/
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const src = (f) => fs.readFileSync(path.join(ROOT, 'src', f), 'utf8');

function fontFaces() {
  const faces = [
    ['Chivo', 400, 'chivo-latin-400-normal.woff2'],
    ['Chivo', 700, 'chivo-latin-700-normal.woff2'],
    ['Chivo', 900, 'chivo-latin-900-normal.woff2'],
    ['Chivo Mono', 400, 'chivo-mono-latin-400-normal.woff2'],
    ['Chivo Mono', 600, 'chivo-mono-latin-600-normal.woff2']
  ];
  const css = faces.map(([family, weight, file]) => {
    const b64 = fs.readFileSync(path.join(ROOT, 'src', 'fonts', file)).toString('base64');
    return `@font-face{font-family:'${family}';font-style:normal;font-weight:${weight};font-display:swap;src:url(data:font/woff2;base64,${b64}) format('woff2');}`;
  }).join('\n');
  return '<style>\n/* Chivo and Chivo Mono by the Chivo Project Authors (Omnibus-Type), Latin subsets, licensed under the SIL Open Font License 1.1 (src/fonts/OFL-*.txt). Embedded so the app works offline. */\n' + css + '\n</style>';
}

function sampleFiles() {
  const dir = path.join(ROOT, 'samples');
  const setup = JSON.parse(fs.readFileSync(path.join(dir, 'jordan-setup.json'), 'utf8'));
  const files = [];
  for (const sub of ['payslips', 'shifts']) {
    for (const f of fs.readdirSync(path.join(dir, sub)).sort()) {
      files.push({ name: f, text: fs.readFileSync(path.join(dir, sub, f), 'utf8') });
    }
  }
  const templates = {};
  for (const f of fs.readdirSync(path.join(dir, 'templates')).sort()) templates[f] = fs.readFileSync(path.join(dir, 'templates', f), 'utf8');
  return { setup, files, templates };
}

function build() {
  const model = src('model.js');
  const view = src('view.js');
  const ui = src('ui.js');
  const samples = sampleFiles();

  // Render the sample in Node with the same code the page runs.
  const ctx = { console, window: undefined };
  ctx.window = ctx; ctx.self = ctx;
  vm.createContext(ctx);
  // Fixed clock and seeded random numbers, so building twice gives the same file.
  vm.runInContext('(function () { var s = 20261212; Math.random = function () { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; }; Date.now = function () { return 1765497600000; }; })();', ctx);
  vm.runInContext(model, ctx, { filename: 'model.js' });
  vm.runInContext(view, ctx, { filename: 'view.js' });
  const M = ctx.PaidRight, V = ctx.PaidRightView;
  const state = V.sampleState(M, samples);
  const html = V.renderAll(M, state);

  let page = src('app.html');
  const json = JSON.stringify(samples).replace(/</g, '\\u003c');
  const rep = (marker, value) => {
    if (page.indexOf(marker) < 0) throw new Error('Missing marker ' + marker);
    page = page.split(marker).join(value);
  };
  rep('<!--FONTS-->', fontFaces());
  rep('/*STYLES*/', src('styles.css'));
  rep('<!--SCENE-->', src('scene.svg'));
  rep('<!--SAMPLES-->', json);
  rep('/*MODEL*/', model);
  rep('/*VIEW*/', view);
  rep('/*UI*/', ui);
  rep('<!--WHO-->', html.who);
  rep('<!--LEDE-->', html.lede);
  rep('<!--STEPS-->', html.steps);
  for (const v of ['payslips', 'check', 'hours', 'year', 'takeaway']) rep('<!--VIEW:' + v + '-->', html.views[v]);
  fs.mkdirSync(path.join(ROOT, 'app'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 'app', 'index.html'), page);
  return { bytes: Buffer.byteLength(page), headline: html.lede.replace(/<[^>]+>/g, '') };
}

if (require.main === module) {
  const r = build();
  console.log('app/index.html written:', Math.round(r.bytes / 1024) + ' KB');
  console.log('Hero:', r.headline);
}
module.exports = { build };
