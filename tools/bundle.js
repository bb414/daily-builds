// Joins the model's parts into the one marked block that goes into the app,
// and loads that block from the built app for tests and scripts.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');

function modelSource() {
  const dir = path.join(ROOT, 'src', 'model');
  const parts = fs.readdirSync(dir).filter((f) => f.endsWith('.js')).sort()
    .map((f) => fs.readFileSync(path.join(dir, f), 'utf8'));
  return '/* MODEL START */\n' +
    'const OrderDay = (function () {\n\'use strict\';\n' + parts.join('\n') + '\nreturn API;\n})();\n' +
    "if (typeof module !== 'undefined' && module.exports) { module.exports = OrderDay; }\n" +
    '/* MODEL END */';
}

// Run a MODEL START ... MODEL END block on its own and return the model.
function loadBlock(src) {
  const a = src.indexOf('/* MODEL START */');
  const b = src.indexOf('/* MODEL END */');
  if (a < 0 || b < 0) throw new Error('No model block found');
  const code = src.slice(a, b + '/* MODEL END */'.length);
  const sandbox = { module: { exports: {} }, console: console };
  vm.runInNewContext(code, sandbox, { filename: 'model.js' });
  return sandbox.module.exports;
}

function loadFromSource() { return loadBlock(modelSource()); }

function loadFromApp() {
  return loadBlock(fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8'));
}

function sampleInputs() {
  const dir = path.join(ROOT, 'data', 'sample');
  const manifest = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'));
  return { manifest: manifest, files: manifest.files.map((f) => ({ name: f, text: fs.readFileSync(path.join(dir, f), 'utf8') })) };
}

module.exports = { modelSource, loadBlock, loadFromSource, loadFromApp, sampleInputs, ROOT };
