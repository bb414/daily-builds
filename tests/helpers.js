'use strict';
/* Loads the model and the view straight out of the built app/index.html, so the
   tests check the code that actually ships. */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const APP = path.join(ROOT, 'app', 'index.html');

function block(html, start, end) {
  const a = html.indexOf(start), b = html.indexOf(end);
  if (a < 0 || b < 0) throw new Error('Block ' + start + ' not found in app/index.html');
  return html.slice(a, b + end.length);
}

function load() {
  const html = fs.readFileSync(APP, 'utf8');
  const ctx = { console };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(block(html, '/* MODEL START */', '/* MODEL END */'), ctx);
  vm.runInContext(block(html, '/* VIEW START */', '/* VIEW END */'), ctx);
  return { M: ctx.PaidRight, V: ctx.PaidRightView, html };
}

function sampleFiles() {
  const dir = path.join(ROOT, 'samples');
  const setup = JSON.parse(fs.readFileSync(path.join(dir, 'jordan-setup.json'), 'utf8'));
  const files = [];
  for (const sub of ['payslips', 'shifts']) {
    for (const f of fs.readdirSync(path.join(dir, sub)).sort()) files.push({ name: f, text: fs.readFileSync(path.join(dir, sub, f), 'utf8') });
  }
  return { setup, files };
}

function read(rel) { return fs.readFileSync(path.join(ROOT, rel), 'utf8'); }

module.exports = { load, sampleFiles, read, ROOT };
