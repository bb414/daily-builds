// Loads the model block out of app/index.html so Node can test it.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
const start = html.indexOf('/* MODEL START */');
const end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0) throw new Error('model markers not found in app/index.html');
const code = html.slice(start, end);
// Run in this realm (so typed arrays are shared), with its own module object.
const mod = { exports: {} };
vm.runInThisContext('(function (module, globalThis) {' + code + '\n})', { filename: 'app/index.html (model)' })(mod, {});
const M = mod.exports;

function sample(name) { return new Uint8Array(fs.readFileSync(path.join(ROOT, 'samples', name))); }

// The four files the app opens with, in the order it shows them.
const SAMPLE_FILES = ['old-android-contacts.vcf', 'outlook-contacts.csv', 'rugby-squad-2026.xlsx', 'google-contacts.csv'];

function sampleBook(state) {
  const files = SAMPLE_FILES.map((name, i) => ({ id: 'f' + (i + 1), name, result: M.readFile(name, sample(name)), country: 'GB', label: '' }));
  return { files, book: M.build(files, state || {}) };
}

module.exports = { M, ROOT, sample, SAMPLE_FILES, sampleBook };
