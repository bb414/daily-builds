// Loads the model block out of the built app, so the tests check the code that ships.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ROOT = path.join(__dirname, '..', '..');
function loadModel() {
  const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
  const a = html.indexOf('/* MODEL START */'), b = html.indexOf('/* MODEL END */');
  if (a < 0 || b < 0) throw new Error('No MODEL block in app/index.html');
  const code = html.slice(a, b + '/* MODEL END */'.length);
  const mod = { exports: {} };
  vm.runInNewContext(code, { module: mod, globalThis: {}, Intl, Date, Math, JSON, Uint8Array, Uint16Array, Uint32Array, String, Array, Object, Number, Set, Error, RegExp, isNaN, isFinite, parseInt, parseFloat, Infinity, NaN });
  return mod.exports;
}
const SAMPLES = path.join(ROOT, 'samples');
function sample(name) { return new Uint8Array(fs.readFileSync(path.join(SAMPLES, name))); }
module.exports = { loadModel, sample, ROOT, SAMPLES };
