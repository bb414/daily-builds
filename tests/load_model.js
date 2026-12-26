// Loads the model block from app/index.html so tests run the exact code the page runs.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
const start = html.indexOf('/* MODEL START */');
const end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0) throw new Error('model block not found in app/index.html');
const code = html.slice(start, end);
// run in this context, so arrays and objects it returns compare equal to the tests' own
const holder = { exports: {} };
vm.runInThisContext('(function (module) {' + code + '\n})', { filename: 'app/index.html (model block)' })(holder);
module.exports = holder.exports;
