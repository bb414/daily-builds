// Loads the model block from the built app (app/index.html), exactly as it
// ships, so the tests check the code people actually run. Falls back to the
// source files when the app has not been built yet.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..', '..');

function modelSource() {
  const app = path.join(ROOT, 'app', 'index.html');
  if (fs.existsSync(app) && !process.env.CF_FROM_SRC) {
    const html = fs.readFileSync(app, 'utf8');
    const a = html.indexOf('/* MODEL START */');
    const b = html.indexOf('/* MODEL END */');
    if (a >= 0 && b > a) return html.slice(a, b);
  }
  const dir = path.join(ROOT, 'app', 'src', 'model');
  return fs.readdirSync(dir).filter((f) => f.endsWith('.js')).sort().map((f) => fs.readFileSync(path.join(dir, f), 'utf8')).join('\n');
}

function load() {
  // run in this realm, so arrays and objects from the model compare normally
  const factory = vm.runInThisContext('(function (module) {\n' + modelSource() + '\n;return CF;\n})', { filename: 'model.js' });
  return factory({ exports: {} });
}

module.exports = { load, ROOT };
