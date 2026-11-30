'use strict';
// Loads the core model of Selection night straight out of app/index.html, so the
// tests always run against the code that ships. No dependencies.
//
//   const M = require('./load_model')();          // the exported API
//   const { SAMPLE } = require('./load_model');   // the app's built-in sample

const fs = require('fs');
const path = require('path');

const APP = path.join(__dirname, '..', 'app', 'index.html');

function readApp() {
  return fs.readFileSync(APP, 'utf8');
}

function between(html, start, end) {
  const a = html.indexOf(start);
  const b = html.indexOf(end);
  if (a < 0 || b < 0 || b < a) throw new Error('Could not find ' + start + ' ... ' + end + ' in ' + APP);
  return html.slice(a + start.length, b);
}

let cached = null;

// Returns the API object the MODEL block puts on module.exports.
function loadModel(opts) {
  opts = opts || {};
  if (cached && !opts.fresh) return cached;
  const src = between(readApp(), '/* MODEL START */', '/* MODEL END */');
  const mod = { exports: {} };
  // The block ends with "(typeof window !== 'undefined' ? window : this)"; under
  // Node there is no window, so it sees module.exports and fills that in.
  new Function('module', 'exports', src)(mod, mod.exports);
  if (typeof mod.exports.run !== 'function') throw new Error('The MODEL block did not export its API.');
  if (!opts.fresh) cached = mod.exports;
  return mod.exports;
}

// The SAMPLE object (club, squadText, sources, historyText, fixtures).
function loadSample() {
  const src = between(readApp(), '/* SAMPLE START */', '/* SAMPLE END */');
  return new Function(src + '\n;return SAMPLE;')();
}

module.exports = loadModel;
module.exports.loadModel = loadModel;
module.exports.loadSample = loadSample;
module.exports.APP_PATH = APP;
Object.defineProperty(module.exports, 'SAMPLE', { get: loadSample, enumerable: true });
