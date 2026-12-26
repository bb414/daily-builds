// Loads the model block from app/index.html so tests run the exact code the page runs.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
const start = html.indexOf('/* MODEL START */');
const end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0) throw new Error('model block not found in app/index.html');
const code = html.slice(start, end);
const sandbox = { module: { exports: {} }, TextEncoder, TextDecoder, console };
vm.runInNewContext(code, sandbox, { filename: 'app/index.html (model block)' });
module.exports = sandbox.module.exports;
