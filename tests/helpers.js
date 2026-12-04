// Shared helpers for the tests: the model is taken from the built app itself,
// between its MODEL START and MODEL END markers, so the tests check what ships.
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');

function loadModel() {
  const html = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
  const a = html.indexOf('/* MODEL START */'), b = html.indexOf('/* MODEL END */');
  if (a < 0 || b < 0) throw new Error('No model block in app/index.html: run node tools/build.js');
  const mod = { exports: {} };
  new Function('module', html.slice(a, b))(mod);
  return mod.exports;
}

function sampleProject() {
  const dir = path.join(ROOT, 'data', 'sample');
  const man = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'));
  return {
    files: man.files.map((name) => ({ name, text: fs.readFileSync(path.join(dir, name), 'utf8') })),
    manual: man.manual, person: man.person, plan: man.plan, accounts: {}, settings: {}, asOf: man.asOf
  };
}
function messy(name) { return fs.readFileSync(path.join(ROOT, 'data', 'messy', name), 'utf8'); }

// A tiny project from lines of the template layout: "date,type,ticker,qty,price[,fees]".
function project(lines, extra) {
  const text = 'Date,Type,Ticker,Quantity,Price,Fees\n' + lines.join('\n') + '\n';
  return Object.assign({ files: [{ name: 'trades.csv', text }], manual: {}, person: {}, plan: {}, accounts: {}, settings: {}, asOf: '2026-12-04' }, extra || {});
}

module.exports = { loadModel, sampleProject, messy, project, ROOT };
