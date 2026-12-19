// Load the model block out of the built app, exactly as the browser runs it.
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
const start = html.indexOf('/* MODEL START */');
const end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0) throw new Error('The model block is missing from app/index.html; run python tools/build_app.py');
const code = html.slice(start, end);
const holder = { exports: {} };
new Function('module', code)(holder);

module.exports = holder.exports;
module.exports.ROOT = ROOT;
module.exports.sample = name => new Uint8Array(fs.readFileSync(path.join(ROOT, 'samples', name)));

// Text items shaped like pdf.js output, for building pages in tests.
module.exports.item = (str, x, y, size, width) => ({
  str, transform: [size || 10, 0, 0, size || 10, x, y], width: width != null ? width : str.length * (size || 10) * 0.5, height: size || 10, fontName: 'f1', hasEOL: false
});
