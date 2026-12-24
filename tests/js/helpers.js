// Shared helpers for the model tests.
//
// The model is loaded once from the built app (see load-model.js), the
// reference day is Thursday 24 December 2026, and these small functions open
// samples or pasted text in a fresh session, describe events in one readable
// line and call Python for the cross-checks. Objects made inside the model's
// sandbox have their own prototypes, so plain() copies them before they are
// compared with assert.deepStrictEqual.
'use strict';
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const { loadModel, sample, ROOT, SAMPLES } = require('./load-model.js');

const M = loadModel();
const U = M.util;
const TODAY = U.dayNum(2026, 12, 24);
const D = function (y, m, d) { return U.dayNum(y, m, d); };

function plain(x) { return structuredClone(x); }

// A new session with the given sample files (paths relative to samples/).
function sessionWithSamples(names, settings) {
  const st = M.session.newState(TODAY);
  Object.assign(st.settings, settings || {});
  names.forEach(function (n) {
    M.session.sourcesFromFile(st, path.basename(n), sample(n)).forEach(function (s) { st.sources.push(s); });
  });
  return st;
}
function buildSamples(names, settings) {
  const state = sessionWithSamples(names, settings);
  const built = M.session.build(state);
  return { state: state, built: built, events: built.events, findings: built.findings };
}
// A new session holding one file made from text, read as if it had been opened.
function buildText(name, text, settings, sourceOpts) {
  const st = M.session.newState(TODAY);
  Object.assign(st.settings, settings || {});
  M.session.sourcesFromText(st, name, text).forEach(function (s) { Object.assign(s.opts, sourceOpts || {}); st.sources.push(s); });
  const built = M.session.build(st);
  return { state: st, built: built, events: built.events, findings: built.findings };
}

// "Priya Shah|2027-01-04|07:00-15:00|Early shift", with "+1" when it ends the next day.
function line(e) {
  const when = e.allDay ? 'all day' : U.hm(e.start) + '-' + U.hm(e.end) + (e.endDay > e.day ? '+' + (e.endDay - e.day) : '');
  return [e.calendar, U.isoDate(e.day), when, e.title].join('|');
}
// Arrays made here, not in the sandbox, so deepStrictEqual compares them with literals.
function lines(events) { return Array.from(events, line); }
function byCalendar(events, name) { return Array.from(events).filter(function (e) { return e.calendar === name; }); }
function countBy(events, key) {
  const out = {};
  events.forEach(function (e) { const k = typeof key === 'function' ? key(e) : e[key]; out[k] = (out[k] || 0) + 1; });
  return out;
}
function findingTypes(findings) { return Array.from(findings, function (f) { return f.type; }); }
function finding(findings, type) { return findings.filter(function (f) { return f.type === type; })[0]; }
function minutesOf(events, tz) {
  return events.reduce(function (a, e) { return a + M.checks.realMinutes(e, tz || 'Europe/London'); }, 0);
}

// A minimal event for the checks and outputs, filled in by the model's own makeEvent.
// end is in minutes from the start day's midnight, so 22:00 to 06:00 is start 1320, end 1800.
let evSeq = 0;
function ev(o) {
  evSeq++;
  const base = { id: 'x:' + evSeq, key: 'k' + evSeq, calendar: 'Anna', title: 'Shift', kind: 'shift',
    src: { sourceId: 'x', r: evSeq, c: 1, text: '' } };
  return M.extract.makeEvent(Object.assign(base, o));
}

// Run a Python snippet with the given arguments (and bytes on stdin); returns { ok, out, err }.
// A test that gets ok: false should skip rather than fail: Python is only a cross-check.
function python(script, args, input) {
  const r = spawnSync('python3', ['-I', '-c', script].concat(args || []), { encoding: 'utf8', timeout: 60000, input: input });
  if (r.error || r.status !== 0) return { ok: false, out: r.stdout || '', err: (r.error && r.error.message) || r.stderr || '' };
  return { ok: true, out: r.stdout, err: r.stderr };
}

function text(name) { return new TextDecoder().decode(sample(name)); }

module.exports = { M, U, TODAY, D, plain, sample, text, ROOT, SAMPLES, sessionWithSamples, buildSamples, buildText,
  line, lines, byCalendar, countBy, findingTypes, finding, minutesOf, ev, python };
