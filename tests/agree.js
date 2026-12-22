#!/usr/bin/env node
// Runs the browser app's model (the code between MODEL START and MODEL END in
// app/index.html) on mail files and prints JSON that the Python companion can
// compare with its own results.
//
//   node tests/agree.js FILE...                 the same JSON as `summary --json`
//   node tests/agree.js --eml FILE...           exportEml of every message, base64
//   node tests/agree.js --index FILE...         csvIndex, planAttachments for every
//                                               scheme, groupKeys, emlFileName,
//                                               exportMbox, frame documents and the
//                                               record and one-file archive pages
//   node tests/agree.js --ranges N FILE...      mailbox message ranges found by
//                                               MboxScanner fed N bytes at a time
//
// File names in the output are the base names of the paths given. Set CC_APP
// to another built page to try a changed model before rebuilding app/index.html.

'use strict';

const fs = require('fs');
const path = require('path');

function loadModel() {
  const html = fs.readFileSync(process.env.CC_APP || path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  const start = html.indexOf('/* MODEL START */');
  const end = html.indexOf('/* MODEL END */');
  if (start < 0 || end < 0) throw new Error('app/index.html has no MODEL START and MODEL END markers');
  const code = html.slice(start, end);
  return new Function('module', code + '\nreturn CC;')({ exports: {} });
}

const CC = loadModel();

function b64(bytes) { return Buffer.from(bytes.buffer, bytes.byteOffset, bytes.length).toString('base64'); }

function readBytes(p) { return new Uint8Array(fs.readFileSync(p)); }

function fileJson(name, r) {
  return {
    name, kind: r.file.kind, label: r.file.label,
    error: r.file.error ? { code: r.file.error.code, text: r.file.error.text } : null,
    notes: r.file.notes.map(n => n.code),
    count: r.file.count, deleted: r.file.deleted,
    messages: r.messages.map(CC.summarise),
  };
}

function uniquePath(p, used) {
  let out = p, n = 2;
  const m = /^(.*?)(\.[A-Za-z0-9]{1,5})?$/.exec(p);
  while (used.has(out.toLowerCase())) { out = m[1] + ' (' + n + ')' + (m[2] || ''); n++; }
  used.add(out.toLowerCase());
  return out;
}

function byDate(msgs) {
  return msgs.slice().sort((a, b) => (a.dateMs === null ? Infinity : a.dateMs) - (b.dateMs === null ? Infinity : b.dateMs));
}

async function readAll(paths) {
  const out = [];
  for (const p of paths) {
    const name = path.basename(p);
    out.push({ name, r: await CC.readFile(name, readBytes(p)) });
  }
  return out;
}

async function main() {
  const args = process.argv.slice(2);
  let mode = 'summary', chunk = 0;
  if (args[0] === '--eml' || args[0] === '--index') mode = args.shift().slice(2);
  else if (args[0] === '--ranges') { mode = 'ranges'; args.shift(); chunk = parseInt(args.shift(), 10); }
  if (!args.length) {
    process.stderr.write('Give one or more mail files.\n');
    process.exit(2);
  }
  if (mode === 'ranges') {
    const out = [];
    for (const p of args) {
      const bytes = readBytes(p);
      const sc = new CC.MboxScanner();
      for (let o = 0; o < bytes.length; o += chunk) sc.push(bytes.subarray(o, Math.min(bytes.length, o + chunk)), o);
      out.push({ name: path.basename(p), ranges: sc.finish() });
    }
    process.stdout.write(JSON.stringify(out) + '\n');
    return;
  }
  const files = await readAll(args);
  if (mode === 'summary') {
    process.stdout.write(JSON.stringify(files.map(f => fileJson(f.name, f.r)), null, 1) + '\n');
    return;
  }
  if (mode === 'eml') {
    const out = {};
    for (const f of files) out[f.name] = f.r.messages.map(m => b64(CC.exportEml(m)));
    process.stdout.write(JSON.stringify(out) + '\n');
    return;
  }
  // index: everything loaded together, as the app holds it
  const msgs = [];
  for (const f of files) for (const m of f.r.messages) msgs.push(m);
  const keys = CC.groupKeys(msgs);
  const firsts = [];
  const seen = new Set();
  msgs.forEach((m, i) => { if (!seen.has(keys[i])) { seen.add(keys[i]); firsts.push(m); } });
  const kept = byDate(firsts.filter(m => !m.flags.deleted));
  const used = new Set();
  const savedAs = new Map();
  for (const m of kept) {
    const year = m.dateMs === null ? 'undated' : CC.displayDate(m).date.slice(0, 4);
    savedAs.set(m, uniquePath('Messages/' + year + '/' + CC.emlFileName(m), used));
  }
  const plans = {};
  for (const s of CC.SCHEMES) {
    plans[s] = CC.planAttachments(kept, s).map(p => ({ path: p.path, dupOf: p.dupOf, sha: p.sha, name: p.att.name }));
  }
  const paths = {};
  for (const p of CC.planAttachments(kept, 'by-sender')) if (!p.dupOf) paths[p.sha] = 'Attachments/' + p.path;
  const out = {
    groupKeys: keys,
    emlNames: msgs.map(CC.emlFileName),
    csvAll: CC.csvIndex(msgs.map(m => ({ msg: m, savedAs: '' }))),
    csvKept: CC.csvIndex(kept.map(m => ({ msg: m, savedAs: savedAs.get(m) }))),
    plans,
    mbox: b64(CC.exportMbox(kept)),
    frames: msgs.map(m => CC.frameDoc(m, {})),
    framesPlain: msgs.map(m => CC.frameDoc(m, { plain: true }).doc),
    framesRemote: msgs.map(m => CC.frameDoc(m, { allowRemote: true })),
    record: CC.recordDocument(kept, { title: 'Email record', made: '22 December 2026', notes: kept.map((m, i) => (i % 3 === 0 ? 'Kept for the deposit claim' : '')) }),
    archive: CC.archiveHtml(kept, { title: 'Kept mail, 2026-12-22', made: '22 December 2026', paths }),
    archiveSmall: CC.archiveHtml(kept, { title: 'Small', embedLimit: 2000, totalLimit: 6000 }),
  };
  process.stdout.write(JSON.stringify(out) + '\n');
}

main().catch(e => { process.stderr.write(String(e && e.stack || e) + '\n'); process.exit(1); });
