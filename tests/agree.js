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
//                                               record and one-file archive pages, for
//                                               what the app keeps by default (no spam
//                                               or trash), and a mailbox per folder
//   node tests/agree.js --ranges N FILE...      mailbox message ranges found by
//                                               MboxScanner fed N bytes at a time
//   node tests/agree.js --threads FILE...       threadKeys over all the files together
//                                               and over each alone, normaliseSubject and
//                                               quotedSplit of every message, conversations
//                                               and the record of each with two or more
//   node tests/agree.js --folders FILE...       folderNames of every message, folderList of
//                                               each file and of all together, folderPath
//   node tests/agree.js --checksums < JSON      parseChecksums of each of {"texts": [...]},
//                                               checksumText of each of "lists" and
//                                               compareChecksums of each of "compares"
//                                               ({text, actual: [[path, hash]]})
//   node tests/agree.js --strings < JSON        quotedSplit of each of {"texts": [...]} (a text, or [text, subject]) and
//                                               normaliseSubject of each of {"subjects": [...]}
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
  if (['--eml', '--index', '--threads', '--folders'].includes(args[0])) mode = args.shift().slice(2);
  else if (args[0] === '--ranges') { mode = 'ranges'; args.shift(); chunk = parseInt(args.shift(), 10); }
  else if (args[0] === '--checksums') {
    const given = JSON.parse(fs.readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify({
      parsed: (given.texts || []).map(CC.parseChecksums),
      written: (given.lists || []).map(CC.checksumText),
      compared: (given.compares || []).map(c => CC.compareChecksums(CC.parseChecksums(c.text), new Map(c.actual))),
    }) + '\n');
    return;
  }
  else if (args[0] === '--strings') {
    const given = JSON.parse(fs.readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify({
      splits: (given.texts || []).map(t => { const s = Array.isArray(t) ? CC.quotedSplit(t[0], t[1]) : CC.quotedSplit(t); return [s.fresh, s.quoted]; }),
      subjects: (given.subjects || []).map(CC.normaliseSubject),
    }) + '\n');
    return;
  }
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
  // index, threads and folders: everything loaded together, as the app holds it
  const msgs = [];
  for (const f of files) for (const m of f.r.messages) msgs.push(m);
  if (mode === 'folders') {
    const names = {}, each = {};
    for (const f of files) { names[f.name] = f.r.messages.map(CC.folderNames); each[f.name] = CC.folderList(f.r.messages); }
    const together = CC.folderList(msgs);
    process.stdout.write(JSON.stringify({ names, each, together, paths: together.map(f => CC.folderPath(f.name)) }) + '\n');
    return;
  }
  if (mode === 'threads') {
    const each = {};
    for (const f of files) each[f.name] = CC.threadKeys(f.r.messages);
    const convos = CC.conversations(msgs);
    const records = [];
    for (const [key, list] of convos) {
      if (list.length < 2) continue;
      // The title the companion's conversation command gives: the newest message's subject without REPLY_PREFIX.
      const subject = (msgs[list[list.length - 1]].subject || '(no subject)').replace(/^\s*((re|fw|fwd|aw|wg|sv|vs|odp|rif|tr|antw|ynt|enc|res|r)(\[\d+\])?\s*:\s*)+/i, '') || '(no subject)';
      records.push({ key, doc: CC.recordDocument(list.map(i => msgs[i]), { conversation: true, title: 'Conversation: ' + subject, made: '22 December 2026' }) });
    }
    process.stdout.write(JSON.stringify({
      together: CC.threadKeys(msgs), each,
      subjects: msgs.map(m => CC.normaliseSubject(m.subject)),
      splits: msgs.map(m => { const s = CC.quotedSplit(m.text || ''); return [s.fresh, s.quoted]; }),
      conversations: Array.from(convos.entries()), records,
    }) + '\n');
    return;
  }
  const keys = CC.groupKeys(msgs);
  const firsts = [];
  const seen = new Set();
  msgs.forEach((m, i) => { if (!seen.has(keys[i])) { seen.add(keys[i]); firsts.push(m); } });
  // What the app's Keep view keeps by default (src/ui/50-keep.js keepIndices): no deleted messages, and
  // only those filed in at least one folder that is not spam, junk or trash.
  const off = new Set(CC.folderList(firsts).filter(f => f.leftOut).map(f => f.name));
  const kept = byDate(firsts.filter(m => !m.flags.deleted && CC.folderNames(m).some(f => !off.has(f))));
  const used = new Set(), usedByFolder = new Set();
  const savedAs = new Map(), savedByFolder = new Map();
  for (const m of kept) {
    const year = m.dateMs === null ? 'undated' : CC.displayDate(m).date.slice(0, 4);
    savedAs.set(m, uniquePath('Messages/' + year + '/' + CC.emlFileName(m), used));
    // emlPath when the .eml files are arranged in the folders they were filed in
    const folder = CC.folderNames(m).find(f => !off.has(f)) || CC.folderNames(m)[0];
    savedByFolder.set(m, uniquePath('Messages/' + CC.folderPath(folder) + '/' + CC.emlFileName(m), usedByFolder));
  }
  // A mailbox file for each folder kept, each message in each of its folders (makeKeepsake in src/ui/50-keep.js)
  const mailboxes = CC.folderList(kept).filter(f => !off.has(f.name)).map(f => ({
    name: f.name, path: 'Mailboxes/' + CC.folderPath(f.name) + '.mbox', mbox: b64(CC.exportMbox(kept.filter(m => CC.folderNames(m).includes(f.name)))),
  }));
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
    csvKeptByFolder: CC.csvIndex(kept.map(m => ({ msg: m, savedAs: savedByFolder.get(m) }))),
    mailboxes,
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
