// Load the model block straight out of the built app, so the tests check the shipped code.
// pdf-lib is loaded into the same sandbox, as it shares one page with the model in the browser.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..', '..');
let cached = null;

function context() {
  if (cached) return cached;
  const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
  const start = html.indexOf('/* MODEL START */');
  const end = html.indexOf('/* MODEL END */');
  if (start < 0 || end < 0) throw new Error('model block not found in app/index.html');
  const sandbox = { console, TextDecoder, TextEncoder, setTimeout, clearTimeout, setImmediate, queueMicrotask, crypto: globalThis.crypto };
  vm.createContext(sandbox);
  sandbox.module = { exports: {} };
  sandbox.exports = sandbox.module.exports;
  vm.runInContext(fs.readFileSync(path.join(ROOT, 'vendor', 'pdf-lib.min.js'), 'utf8'), sandbox, { filename: 'pdf-lib.min.js' });
  const PDFLib = sandbox.module.exports;
  sandbox.module = { exports: {} };
  vm.runInContext(html.slice(start, end), sandbox, { filename: 'model-block.js' });
  const M = sandbox.module.exports;
  // bytes from Node must become the sandbox's own Uint8Array
  const U8 = vm.runInContext('Uint8Array', sandbox);
  const bytes = (buf) => { const u = new U8(buf.length); u.set(buf); return u; };
  cached = { M, PDFLib, bytes, sandbox };
  return cached;
}

function loadModel() { return context().M; }
function loadPdfLib() { return context().PDFLib; }

module.exports = { loadModel, loadPdfLib, context, ROOT };
