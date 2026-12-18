// Loads the browser app's model (the block between MODEL START and MODEL END
// in app/index.html) so Node.js can run exactly the code the page runs.
'use strict';
const fs = require('fs');
const path = require('path');

function loadModel() {
  const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  const a = html.indexOf('/* MODEL START */');
  const b = html.indexOf('/* MODEL END */');
  if (a < 0 || b < 0) throw new Error('model markers not found in app/index.html');
  const code = html.slice(a, b + '/* MODEL END */'.length);
  const mod = { exports: {} };
  new Function('module', 'globalThis', code)(mod, {});
  return mod.exports;
}

module.exports = { loadModel };
