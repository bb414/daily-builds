// Loads the model block from the browser app (app/index.html) so Node.js
// tests run exactly the code the page runs. Falls back to the model being
// developed on its own (app/model.part.js) if the page has no model yet.
'use strict';
const fs = require('fs');
const path = require('path');

const html = path.join(__dirname, '..', 'app', 'index.html');
let src = null;
if (fs.existsSync(html)) {
  const page = fs.readFileSync(html, 'utf8');
  const a = page.indexOf('/* MODEL START */');
  const b = page.indexOf('/* MODEL END */');
  if (a >= 0 && b > a) src = page.slice(a, b);
}
if (!src) src = fs.readFileSync(path.join(__dirname, '..', 'app', 'model.part.js'), 'utf8');
const mod = { exports: {} };
new Function('module', src + '\nmodule.exports = ITW;')(mod);
module.exports = mod.exports;
