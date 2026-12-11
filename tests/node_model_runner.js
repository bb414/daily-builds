#!/usr/bin/env node
/*
 * Runs a JSON job against the Háček browser model and prints the results as JSON,
 * so the Python tests can check that companion/hacek/model.py agrees with it.
 *
 *   node tests/node_model_runner.js [model file] < job.json
 *
 * The model is the code between the MODEL START and MODEL END comments in the
 * given file (app/src/model.js by default; app/index.html carries the same block).
 *
 * A job is {"ops": [...]}. Each op adds one entry to "results":
 *   {"op": "call", "fn": "parsePinyin", "args": [...], "save": "name", "quiet": false}
 *   {"op": "map", "fn": "pinyinMarks", "argsList": [[...], [...]]}
 *   {"op": "set", "name": "p", "value": ...}
 *   {"op": "assign", "name": "p", "path": ["settings", "newPerDay"], "value": 12}
 *   {"op": "get", "name": "p", "path": ["cards", 0]}
 *   {"op": "drill", "project": "p", "start": "2026-12-11", "days": 10, "skip": [3]}
 * In arguments, {"$var": "name", "path": [...]} is a saved value (passed by reference,
 * so calls can change it), {"$bytes": "<base64>"} is a Uint8Array and
 * {"$undefined": true} is undefined. A call that throws gives {"$error": message}.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const START = '/* MODEL START */';
const END = '/* MODEL END */';

function loadModel(file) {
  const src = fs.readFileSync(file, 'utf8');
  const a = src.indexOf(START), b = src.indexOf(END);
  if (a < 0 || b < a) throw new Error('No ' + START + ' ... ' + END + ' block in ' + file);
  const code = src.slice(a + START.length, b);
  const mod = { exports: {} };
  new Function('module', code)(mod);
  if (!mod.exports || typeof mod.exports.parsePinyin !== 'function') throw new Error('The model block in ' + file + ' did not export Hacek');
  return mod.exports;
}

function decode(v, vars) {
  if (Array.isArray(v)) return v.map(x => decode(x, vars));
  if (v && typeof v === 'object') {
    if ('$bytes' in v) return new Uint8Array(Buffer.from(v.$bytes, 'base64'));
    if ('$undefined' in v) return undefined;
    if ('$var' in v) {
      if (!(v.$var in vars)) throw new Error('No saved value called ' + v.$var);
      let x = vars[v.$var];
      for (const k of v.path || []) x = x[k];
      return x;
    }
    const o = {};
    for (const k of Object.keys(v)) o[k] = decode(v[k], vars);
    return o;
  }
  return v;
}

function encode(v) {
  if (v instanceof Uint8Array) return { $bytes: Buffer.from(v).toString('base64') };
  if (v instanceof Set) return { $set: Array.from(v).map(encode) };
  if (Array.isArray(v)) return v.map(encode);
  if (v && typeof v === 'object') {
    const o = {};
    for (const k of Object.keys(v)) o[k] = encode(v[k]);
    return o;
  }
  return v;
}

function guarded(fn) {
  try { return fn(); } catch (e) { return { $error: e && e.message ? e.message : String(e) }; }
}

// ---------------------------------------------------------------- scripted drill
// Keep in step with drill() and scripted_answer() in tests/test_agreement.py.

function scriptedAnswer(H, card, dir, today, attempt) {
  const h = parseInt(H.fnv1a(card.id + '|' + dir + '|' + today + '|' + attempt), 16) % 12;
  if (dir === 'recall') {
    const alts = H.meaningAlts(card.meaning, card.term);
    const first = alts[0] || card.meaning;
    if (h <= 5) return first;
    if (h === 6) return Array.from(first).slice(0, -1).join('');
    if (h === 7) return '';
    if (h === 8) return 'no idea';
    if (h === 9) return alts.length > 1 ? alts.slice(0, 2).join(', ') : first.toUpperCase();
    if (h === 10) return 'the ' + first;
    return 'table';
  }
  if (card.lang === 'zh') {
    const p = H.parsePinyin(card.reading || '');
    if (!p.ok) return card.term;
    if (h <= 4) return H.pinyinNumbers(card.reading);
    if (h === 5) return p.syllables.map(s => s.base).join(' ');
    if (h === 6) return p.syllables.map(s => s.base + (s.tone === 3 ? '2' : s.tone === 2 ? '3' : s.tone && s.tone !== 5 ? String(s.tone) : '')).join(' ');
    if (h === 7) return card.term;
    if (h === 8) return '';
    if (h === 9) return H.pinyinMarks(card.reading);
    if (h === 10) return 'hao3';
    return p.syllables.map(s => s.base + '4').join('');
  }
  const word = H.termAlts(card.term)[0] || card.term;
  if (h <= 4) return word;
  if (h === 5) return H.stripMarks(word);
  if (h === 6) return word.replace(/y/g, 'i').replace(/ý/g, 'í');
  if (h === 7) return Array.from(word).slice(1).join('');
  if (h === 8) return '';
  if (h === 9) return 'nevim';
  if (h === 10) return word.toUpperCase();
  return word.replace(/[ěé]/g, 'e').replace(/ů/g, 'ú');
}

function drill(H, project, start, days, skip) {
  const out = [];
  for (let day = 0; day < days; day++) {
    const today = H.addDays(start, day);
    if ((skip || []).includes(day)) { out.push({ today, skipped: true }); continue; }
    const queue = H.buildQueue(project, today);
    const pending = queue.slice();
    const answers = [];
    let guard = 0, attempt = 0;
    while (pending.length && guard < 600) {
      guard++;
      const item = pending.shift();
      const card = project.cards.find(c => c.id === item.id);
      const typed = scriptedAnswer(H, card, item.dir, today, attempt++);
      let mark = H.markAnswer(project, card, item.dir, typed);
      let final = typed;
      if (mark.retry) {
        final = H.termAlts(card.term)[0] || card.term;
        mark = H.markAnswer(project, card, item.dir, final);
      }
      const grade = mark.grade === null || mark.grade === undefined ? 1 : mark.grade;
      const preview = H.previewIntervals(project, item.id, item.dir, today);
      const res = H.gradeItem(project, item, grade, today, mark, final);
      answers.push({ id: item.id, dir: item.dir, typed, final, mark, grade, preview, state: res.state, requeue: res.requeue });
      if (res.requeue) pending.splice(Math.min(pending.length, 4), 0, item);
    }
    out.push({ today, queue, answers, summary: H.sessionSummary(project, today) });
  }
  return out;
}

// ---------------------------------------------------------------- the job

function run(H, job) {
  const vars = {};
  const results = [];
  for (const op of job.ops || []) {
    if (op.op === 'call') {
      const r = guarded(() => {
        if (typeof H[op.fn] !== 'function') throw new Error('The model has no function ' + op.fn);
        const value = H[op.fn](...decode(op.args || [], vars));
        if (op.save) vars[op.save] = value;
        return op.quiet ? null : encode(value);
      });
      results.push(r);
    } else if (op.op === 'map') {
      results.push(op.argsList.map(args => guarded(() => encode(H[op.fn](...decode(args, vars))))));
    } else if (op.op === 'set') {
      vars[op.name] = decode(op.value, vars);
      results.push(null);
    } else if (op.op === 'assign') {
      results.push(guarded(() => {
        let x = vars[op.name];
        for (const k of op.path.slice(0, -1)) x = x[k];
        x[op.path[op.path.length - 1]] = decode(op.value, vars);
        return null;
      }));
    } else if (op.op === 'get') {
      results.push(guarded(() => encode(decode({ $var: op.name, path: op.path || [] }, vars))));
    } else if (op.op === 'drill') {
      results.push(guarded(() => encode(drill(H, vars[op.project], op.start, op.days, op.skip))));
    } else {
      results.push({ $error: 'Unknown op ' + op.op });
    }
  }
  return results;
}

function main() {
  const file = path.resolve(process.argv[2] || path.join(__dirname, '..', 'app', 'src', 'model.js'));
  const H = loadModel(file);
  const input = fs.readFileSync(0, 'utf8');
  const job = input.trim() ? JSON.parse(input) : { ops: [] };
  process.stdout.write(JSON.stringify({ model: file, version: H.VERSION, results: run(H, job) }));
}

main();
