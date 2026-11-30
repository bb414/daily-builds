'use strict';
// Tests for the core model of Selection night (the MODEL block in app/index.html).
// Run with:  node --test            (from the project root)
//       or:  node --test tests/model.test.js
// Every expected value below was checked by reading the model and running it.
// "Regressions" covers bugs this suite found that are now fixed. Under "Still open", a
// "BUG n current" test pins behaviour that looks wrong and the it.todo next to it states
// what we would expect once it is fixed.

const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const loadModel = require('./load_model');

const M = loadModel();
const SAMPLE = loadModel.loadSample();
const ROOT = path.join(__dirname, '..');
const readSample = (rel) => fs.readFileSync(path.join(ROOT, 'samples', rel), 'utf8');
const clone = (x) => JSON.parse(JSON.stringify(x));
const U15 = M.getFormat('union15');

const SQUAD = M.readSquad(SAMPLE.squadText);
const PLAYERS = SQUAD.players;
const BY_ID = Object.fromEntries(PLAYERS.map((p) => [p.id, p]));
const HISTORY = M.readHistory(SAMPLE.historyText, PLAYERS).history;

// The state the app builds for its sample (sampleState() in app/index.html).
function sampleState() {
  return {
    club: SAMPLE.club, settings: M.defaultSettings(), squadText: SAMPLE.squadText,
    sources: clone(SAMPLE.sources), fixtures: clone(SAMPLE.fixtures),
    manual: {}, matchFixes: {}, locks: {}, history: clone(HISTORY)
  };
}
function runSample(change) { const st = sampleState(); if (change) change(st); return M.run(st); }
const BASE = runSample();

const squadIds = (t) => t.starters.filter((s) => s.id).map((s) => s.id).concat(t.bench.map((b) => b.id));
const cardTitles = (t) => t.checks.map((c) => c.level + ': ' + c.title);
function where(res, id) {
  for (const t of res.selection.teams) {
    const s = t.starters.find((x) => x.id === id);
    if (s) return { team: t.index, n: s.n, start: true, locked: s.locked };
    const b = t.bench.find((x) => x.id === id);
    if (b) return { team: t.index, n: b.n, start: false, why: b.why };
  }
  return res.selection.spare.includes(id) ? 'spare' : null;
}
// A small deterministic generator (linear congruential), so random tests repeat.
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
function squadCsv(rows) { return 'Name,Positions,Front row trained,Rating\n' + rows.map((r) => r.join(',')).join('\n') + '\n'; }
function pickAllIn(text, settings) {
  const players = M.readSquad(text).players;
  const manual = Object.fromEntries(players.map((p) => [p.id, 'in']));
  const availability = M.buildAvailability(players, [], { manual });
  return { players, availability, sel: M.pickTeams(players, availability, settings || M.defaultSettings(), [], {}) };
}

describe('load_model helper', () => {
  it('extracts the MODEL block and returns the exported API', () => {
    assert.equal(M.MODEL_VERSION, 1);
    assert.deepEqual(Object.keys(M.FORMATS), ['union15', 'sevens', 'football11', 'netball7', 'hockey11']);
    for (const fn of ['parseCSV', 'readSquad', 'classifyText', 'parseWhatsApp', 'buildAvailability', 'pickTeams', 'hungarian', 'makeICS', 'run']) {
      assert.equal(typeof M[fn], 'function', fn);
    }
  });
  it('loads the SAMPLE block, which matches the files in samples/', () => {
    const n = (s) => s.replace(/\r\n/g, '\n');
    assert.equal(n(SAMPLE.squadText), n(readSample('squad.csv')));
    assert.equal(n(SAMPLE.historyText), n(readSample('season-so-far.csv')));
    assert.equal(SAMPLE.sources[0].text, readSample('whatsapp-chat.txt'));
    assert.equal(SAMPLE.sources[1].text, readSample('form-responses.csv'));
    assert.equal(SAMPLE.fixtures.length, 2);
  });
});

describe('CSV', () => {
  it('reads quotes, escaped quotes, and commas and newlines inside fields', () => {
    assert.deepEqual(M.parseCSV('a,b\n"x, y","he said ""hi"""\n"multi\nline",z\n'),
      [['a', 'b'], ['x, y', 'he said "hi"'], ['multi\nline', 'z']]);
  });
  it('strips a BOM and sniffs semicolon, tab and pipe delimiters', () => {
    assert.deepEqual(M.parseCSV('\uFEFFname;pos\r\nTom;1\r\n'), [['name', 'pos'], ['Tom', '1']]);
    assert.deepEqual(M.parseCSV('a\tb\n1\t2\n'), [['a', 'b'], ['1', '2']]);
    assert.deepEqual(M.parseCSV('a|b\n1|2'), [['a', 'b'], ['1', '2']]);
    assert.deepEqual(M.parseCSV('a,b', ';'), [['a,b']], 'an explicit delimiter wins');
  });
  it('handles CRLF, a missing final newline, blank rows and padded cells', () => {
    assert.deepEqual(M.parseCSV('a,b\r\n1,2'), [['a', 'b'], ['1', '2']]);
    assert.deepEqual(M.parseCSV('a,b\n,\n\n1,2\n'), [['a', 'b'], ['', ''], [''], ['1', '2']]);
    assert.deepEqual(M.parseCSV('  " padded " ,b'), [['padded', 'b']]);
    assert.deepEqual(M.parseCSV(''), []);
    assert.deepEqual(M.parseCSV(null), []);
  });
  it('toCSV quotes where needed, uses CRLF and guards cells starting with = + @ or -letter', () => {
    assert.equal(M.toCSV([['a', 'b,c', 'he "x"', 'line\nbreak']]), 'a,"b,c","he ""x""","line\nbreak"\r\n');
    assert.equal(M.toCSV([['=SUM(A1)', '+44 7700', '@me', '-x', '-5', null, undefined, 3]]), "'=SUM(A1),'+44 7700,'@me,'-x,-5,,,3\r\n");
    assert.equal(M.toCSV([]), '\r\n');
  });
  it('round-trips a table through toCSV and parseCSV', () => {
    const rows = [['Name', 'Note'], ['Tom, Jr', 'said "in"\nlate'], ['Kofi', '']];
    assert.deepEqual(M.parseCSV(M.toCSV(rows)), rows);
  });
});

describe('Dates and times', () => {
  const cases = [
    ['2026-12-05', '2026-12-05', '2026-12-05'], ['2026/12/5', '2026-12-05', '2026-12-05'],
    ['05/12/2026', '2026-12-05', '2026-05-12'], ['5/12/26', '2026-12-05', '2026-05-12'], ['5.12.2026', '2026-12-05', '2026-05-12'],
    ['12/31/2026', '2026-12-31', '2026-12-31'], ['13/05/2026', '2026-05-13', '2026-05-13'],
    ['5th Dec 2026', '2026-12-05', '2026-12-05'], ['Dec 5, 2026', '2026-12-05', '2026-12-05'], ['December 5th 2026', '2026-12-05', '2026-12-05'],
    ['Sat 5 Dec 2026', '2026-12-05', '2026-12-05'], ['5th of December 2026', '2026-12-05', '2026-12-05'], ['sept 3 2026', '2026-09-03', '2026-09-03'],
    ['5 dec 26', '2026-12-05', '2026-12-05'], ['29/02/2028', '2028-02-29', '2028-02-29'],
    ['31/02/2026', '', ''], ['29/02/2027', '', ''], ['2026-13-01', '', ''], ['2026-02-30', '', ''], ['garbage', '', ''], ['', '', '']
  ];
  for (const [s, dmy, mdy] of cases) {
    it('parseDate(' + JSON.stringify(s) + ')', () => {
      assert.equal(M.parseDate(s), dmy);
      assert.equal(M.parseDate(s, 'mdy'), mdy);
    });
  }
  it('uses the fallback year only when the text has none', () => {
    assert.equal(M.parseDate('5 December'), '');
    assert.equal(M.parseDate('5 December', 'dmy', 2026), '2026-12-05');
    assert.equal(M.parseDate('5 December 2025', 'dmy', 2026), '2025-12-05');
  });
  it('parseTime reads 24-hour, am/pm and four-digit times', () => {
    const t = { '14:30': 870, '2.30pm': 870, '2pm': 840, '12am': 0, '12pm': 720, '12:30am': 30, '1430': 870, '0930': 570,
      '2:30 PM': 870, '9.15 a.m.': 555, '14:30:15': 870, '1:45': 105, garbage: -1, '': -1, '25:00': -1, '7:5': -1,
      2: 120, 14: 840, 24: -1 }; // a bare number is an hour
    for (const k of Object.keys(t)) assert.equal(M.parseTime(k), t[k], k);
    assert.equal(M.parseTime(null), -1);
  });
  it('formats dates and times', () => {
    assert.equal(M.fmtDate('2026-12-05'), 'Sat 5 Dec');
    assert.equal(M.fmtDate('2026-12-05', true), 'Sat 5 Dec 2026');
    assert.equal(M.fmtDate(''), '');
    assert.equal(M.fmtTime(825), '13:45');
    assert.equal(M.fmtTime(-1), '');
    assert.deepEqual([825, 720, 0, 870].map(M.fmtTime12), ['1:45pm', '12pm', '12am', '2:30pm']);
    assert.equal(M.addDays('2026-12-31', 1), '2027-01-01');
    assert.equal(M.addDays('2028-02-28', 1), '2028-02-29');
    assert.equal(M.daysBetween('2026-11-30', '2026-12-05'), 5);
  });
});

describe('Positions', () => {
  const pos = (text, fmt) => M.parsePositions(text, M.getFormat(fmt || 'union15'));
  const ns = (text, fmt) => pos(text, fmt).positions.map((p) => p.n);
  it('reads rugby words, numbers and asides', () => {
    const t = {
      'Loosehead (can do TH)': [1, 3], 'Loose-head (can do TH)': [1, 3], 'No.8': [8], 'No. 8, Flanker': [8, 6, 7], '2nd row': [4, 5],
      'Stand-off; 15': [10, 15], 'Prop (either side)': [1, 3], 'W/FB': [11, 14, 15], Utility: [12, 13, 15], '10 / 12': [10, 12],
      'Hooker / Prop': [2, 1, 3], '1,3': [1, 3], 'back row; 4/5': [6, 7, 8, 4, 5], 'Front row': [1, 2, 3], 'Back three': [11, 14, 15],
      'Hooker, mainly; prop at a push': [2, 1, 3], '4 5': [4, 5], 'Wing - Full-back': [11, 14, 15], 'LH prop': [1]
    };
    for (const k of Object.keys(t)) { assert.deepEqual(ns(k), t[k], k); assert.deepEqual(pos(k).unread, [], k); }
  });
  it('ranks positions in the order written, sharing a rank within one word', () => {
    assert.deepEqual(pos('Loosehead (can do TH)').positions, [{ n: 1, rank: 0 }, { n: 3, rank: 1 }]);
    assert.deepEqual(pos('W/FB').positions, [{ n: 11, rank: 0 }, { n: 14, rank: 0 }, { n: 15, rank: 1 }]);
    assert.deepEqual(pos('back row; 4/5').positions.map((p) => p.rank), [0, 0, 0, 1, 2]);
  });
  it('lists words it could not read', () => {
    assert.deepEqual(pos('goalkeeper'), { positions: [], unread: ['goalkeeper'] });
    assert.deepEqual(pos('anywhere').unread, ['anywhere']);
    assert.deepEqual(pos('16').unread, ['16']);
    assert.deepEqual(pos('?'), { positions: [], unread: [] });
    assert.deepEqual(pos(''), { positions: [], unread: [] });
  });
  it('reads football, netball, hockey and sevens positions', () => {
    assert.deepEqual(ns('GK', 'football11'), [1]);
    assert.deepEqual(ns('CB, RB', 'football11'), [4, 5, 2]);
    assert.deepEqual(ns('Midfield', 'football11'), [6, 8, 7, 11]);
    assert.deepEqual(pos('12', 'football11').unread, ['12']);
    assert.deepEqual(ns('GA/WA', 'netball7'), [6, 5]);
    assert.deepEqual(ns('Centre', 'netball7'), [4]);
    assert.deepEqual(pos('1', 'netball7').unread, ['1'], 'netball does not take shirt numbers');
    assert.deepEqual(ns('Defence', 'hockey11'), [3, 4, 2, 5]);
    assert.deepEqual(ns('right inner', 'hockey11'), [6]);
    assert.deepEqual(ns('Striker', 'hockey11'), [10]);
    assert.deepEqual(['Hooker', 'Lock', 'Fly-half', '9', '12', 'Full-back'].map((x) => ns(x, 'sevens')), [[2], [1, 3], [5], [4], [6], [7]]);
    assert.equal(M.getFormat('nonsense').id, 'union15');
  });
});

describe('Squad parsing', () => {
  it('reads the sample squad: 60 players, 13 front-row trained', () => {
    assert.equal(PLAYERS.length, 60);
    assert.equal(PLAYERS.filter((p) => p.fr).length, 13);
    assert.deepEqual(SQUAD.ignored, []);
    assert.deepEqual(SQUAD.columns.map, { name: 0, positions: 1, fr: 2, rating: 3, team: 4, aliases: 5, phone: 6, role: 7, kicker: 8, status: 9 });
  });
  it('marks Harvey Linden injured, flags Jake Summers (no position) and notes Euan McAllister (front-row trained, no front-row position)', () => {
    const h = BY_ID['harvey-linden'];
    assert.equal(h.injured, true);
    assert.equal(h.injuredUntil, '');
    assert.equal(h.statusText, 'Injured (calf)');
    assert.deepEqual(h.positions, [{ n: 3, rank: 0 }]);
    const j = BY_ID['jake-summers'];
    assert.deepEqual([j.positions, j.fr, j.rating, j.ratingGiven, j.team], [[], false, 3, false, '']);
    assert.deepEqual(SQUAD.problems, [{ row: 14, text: 'Euan McAllister is marked front-row trained but lists no front-row position, so they count as able to cover any front-row position. Add LH, HK or TH to be precise.' },
      { row: 61, text: 'Jake Summers has no position the app recognised, so they will only be picked to fill a gap.' }]);
  });
  it('reads nicknames, phones, roles and kickers', () => {
    assert.deepEqual(BY_ID['tom-hadley'].aliases, ['Hads']);
    assert.equal(BY_ID['tom-hadley'].phone, '7700900879');
    assert.equal(BY_ID['josh-ellery'].role, 'C');
    assert.equal(BY_ID['rhys-pengelly'].role, 'VC');
    assert.deepEqual(PLAYERS.filter((p) => p.kicker).map((p) => p.id), ['henry-ashcombe', 'rory-quinlan', 'toby-marsh']);
  });

  const MESSY = readSample('messy/squad-export-semicolons.csv');
  it('messy semicolon export, with the header row (row 2) and columns picked as the app offers', () => {
    const r = M.readSquad(MESSY, { columns: { first: 0, last: 1, positions: 2, fr: 3, rating: 4, team: 5, phone: 6, notes: 7 }, headerRow: 1 });
    assert.equal(r.players.length, 60, 'blank row skipped silently');
    assert.equal(r.players.filter((p) => p.fr).length, 13);
    assert.deepEqual(r.problems.map((p) => p.text), [
      'Euan McAllister is marked front-row trained but lists no front-row position, so they count as able to cover any front-row position. Add LH, HK or TH to be precise.',
      'Jake Summers has no position the app recognised ("?"), so they will only be picked to fill a gap.',
      'Ryan Tolley appears twice in the squad list (rows 38 and 64); the second row was skipped.',
      'Row 65 ("TOTAL") is not a player, so it was skipped.'
    ]);
    const g = (name) => r.players.find((p) => p.name === name);
    assert.deepEqual(g('Tom Hadley').positions.map((p) => p.n), [1, 3]);
    assert.deepEqual(g('Matt Okonjo').positions.map((p) => p.n), [8]);
    assert.deepEqual(g('Henry Ashcombe').positions.map((p) => p.n), [10, 15]);
    assert.deepEqual(g('Theo Barnard').positions.map((p) => p.n), [12, 13, 15]);
    assert.deepEqual(['Kofi Mensah', 'Tom Hadley', 'Danny Kirwan'].map((n) => g(n).rating), [5, 4, 3], 'grades A, B, C');
    assert.equal(g('Sam Okoro').row, 40);
    assert.equal(g('Tom Hadley').phone, '7700900879');
  });
  it('messy semicolon export read with no help: the best-scoring row (row 2) is the header', () => {
    const r = M.readSquad(MESSY);
    assert.equal(r.columns.headerRow, 1, 'the title row "registered players" is passed over');
    assert.deepEqual(r.columns.map, { name: 0, last: 1, positions: 2, fr: 3, rating: 4, team: 5, phone: 6, notes: 7 });
    assert.equal(r.players.length, 60);
    assert.deepEqual(r.players.map((p) => p.name).sort(), PLAYERS.map((p) => p.name).sort(), 'the same 60 players as squad.csv');
    assert.deepEqual(r.problems.map((p) => p.row), [15, 63, 64, 65], 'Euan McAllister, Jake Summers "?", the Ryan Tolley duplicate and TOTAL');
    assert.equal(r.players.filter((p) => p.fr).length, 13);
  });
  it('findColumns scores each of the first rows and keeps the best', () => {
    const spec = { name: ['name', 'players'], pos: ['position'], team: ['team'] };
    assert.equal(M.findColumns([['All players'], ['Name', 'Position', 'Team'], ['Tom', '1', '1st XV']], spec).headerRow, 1);
    assert.equal(M.findColumns([['Name'], ['Tom']], spec).headerRow, 0, 'one exact name header is enough');
    assert.equal(M.findColumns([['Our players'], ['Tom']], spec), null, 'one loose match is not');
  });
  it('finds the header row automatically when there is no title row above it', () => {
    const r = M.readSquad(MESSY.split(/\r?\n/).slice(1).join('\r\n'));
    assert.equal(r.columns.headerRow, 0);
    assert.deepEqual(r.columns.map, { name: 0, last: 1, positions: 2, fr: 3, rating: 4, team: 5, phone: 6, notes: 7 });
    assert.equal(r.players.length, 60);
    assert.equal(r.players[0].name, 'Tom Hadley', '"First name" maps to name and the surname is appended');
  });
  it('reports a file with no name column and an empty file', () => {
    const none = M.readSquad('Club,Pos\nTom,1\n');
    assert.deepEqual(none.players, []);
    assert.match(none.problems[0].text, /^Could not find a name column/);
    for (const empty of ['', '\n\n,,\n', null]) {
      assert.deepEqual(M.readSquad(empty).problems, [{ row: 0, text: 'The squad file is empty.' }]);
    }
  });
  it('front-row flag "no" with a prop position: not front-row capable, plus a problem', () => {
    const r = M.readSquad('Name,Position,Front row\nBig Dave,Prop,no\nLittle Joe,Hooker,\nNo Pos,,yes\n');
    assert.deepEqual(r.players.map((p) => [p.name, p.frFlag, p.fr]), [['Big Dave', false, false], ['Little Joe', null, true], ['No Pos', true, true]]);
    assert.equal(r.problems[0].text, 'Big Dave lists a front-row position but is marked as not front-row trained, so they will not be picked in the front row.');
  });
  it('skips duplicates, TOTAL/TBC rows and nameless rows with a problem each', () => {
    const r = M.readSquad('Name,Position\nTom Smith,Prop\nTom Smith,Hooker\ntotal,\nTBC,\n,Lock\n');
    assert.equal(r.players.length, 1);
    assert.deepEqual(r.problems.map((p) => p.row), [3, 4, 5, 6]);
  });
  it('reads ratings, injuries and return dates', () => {
    const r = M.readSquad('Name,Rating\nA,4\nB,8/10\nC,75%\nD,B+\nE,1st team\nF,dev\nG,x\nH,10\nJ,0\n');
    assert.deepEqual(r.players.map((p) => [p.rating, p.ratingGiven]), [[4, true], [4, true], [4, true], [4, true], [4.5, true], [2, true], [3, false], [5, true], [1, true]]);
    const inj = M.readSquad('Name,Status,Injured until\nA B,Injured,12/12/2026\nC D,Fit,\nG H,,31/02/2026\n');
    assert.deepEqual(inj.players.map((p) => [p.injured, p.injuredUntil]), [[true, '2026-12-12'], [false, ''], [false, '']]);
    assert.ok(inj.problems.some((p) => p.text === 'Could not read the date "31/02/2026" for G H.'));
    assert.equal(M.readSquad('Name,Status\nSam S,Injured until 12 Dec\n', { year: 2026 }).players[0].injuredUntil, '2026-12-12');
  });
});

describe('classifyText', () => {
  // [text, status, conditions, about]
  const CASES = [
    ['In 👍', 'in', {}], ['👍🏾', 'in', {}], ['in', 'in', {}], ['IN', 'in', {}], ['Yes mate', 'in', {}], ['yep in', 'in', {}],
    ['Available', 'in', {}], ['+1', 'in', {}], ['✅', 'in', {}], ['y', 'in', {}], ['can do', 'in', {}], ['in thanks', 'in', {}],
    ['Count me in, new lad, happy to play anywhere', 'in', {}], ["I'm in obviously 😂", 'in', {}],
    ['In. Last season before my knees go 😂', 'in', {}], ["Can't wait 🔥 in", 'in', {}], ['in for sat', 'in', {}],
    ["Can't this week, working", 'out', {}], ["Can't, working", 'out', {}], ["Out sorry lads, brother's wedding", 'out', {}],
    ['Out, family thing', 'out', {}], ['Out, uni exams', 'out', {}], ['Out, away for the weekend', 'out', {}],
    ['Sorry lads, have to pull out', 'out', {}], ["can't make it, sorry", 'out', {}], ["I can't make it", 'out', {}],
    ["won't make it", 'out', {}], ['count me out', 'out', {}], ['unavailable', 'out', {}], ['no', 'out', {}], ['nope', 'out', {}],
    ['nah', 'out', {}], ['n', 'out', {}], ['👎', 'out', {}], ['❌', 'out', {}], ['Stag do', 'out', {}], ['Sorry, now away', 'out', {}],
    ['Out, ankle still not right', 'out', { injured: true }], ["I'm out, hamstring", 'out', { injured: true }], ['injured', 'out', { injured: true }],
    ['50/50, will confirm Thurs', 'maybe', {}], ['maybe, depends on work', 'maybe', {}], ['Depends on work', 'maybe', {}],
    ['not sure', 'maybe', {}], ['tbc', 'maybe', {}], ['🤞', 'maybe', {}], ['probably in', 'maybe', {}],
    ['probably not, ankle', 'maybe', { injured: true }], // "probably" wins over "not"; the injury is kept for a maybe
    ['in, running late though, there by 1:45', 'in', { late: '13:45' }], ['In but late, can get there for 2:15', 'in', { late: '14:15' }],
    ['in, can get there from 3pm', 'in', { late: '15:00' }], ['in, after 2.30', 'in', { late: '14:30' }], ['in, late', 'in', { late: 'yes' }],
    ['in, bench only please', 'in', { bench: true }], ['in, but only 40 mins', 'in', { bench: true }], ['in, last 20', 'in', { bench: true }],
    ['In for the 2nds please', 'in', { team: 1 }], ["in for 2nds, can't do 1sts", 'in', { team: 1 }], ['in for the 1sts only', 'in', { team: 0 }],
    ['in for the 2nds, not the 1sts', 'in', { team: 1 }], ['Can play 2nds or 1sts', 'in', {}],
    ['In. Can cover hooker too', 'in', { offers: [2] }], ['in, can play 12 too', 'in', { offers: [12] }],
    ['In, can do flanker or hooker', 'in', { offers: [6, 7, 2] }], ['yes, can cover 9 and 10', 'in', { offers: [9, 10] }],
    ['in, need a lift though', 'in', { lift: true }], ['In, car share please', 'in', { lift: true }],
    ["I'm in but have to leave early", 'in', { early: true }],
    ["Harvey's out, calf still bad", 'out', { injured: true }, 'harvey'], ['Gus is in', 'in', {}, 'gus'], ["Dave's out", 'out', {}, 'dave'],
    ['in. update: out now, ankle', 'out', { injured: true }], ["Out. Actually I'm in", 'in', {}], ["in, actually can't", 'out', {}],
    ['not out', 'in', {}],
    ["What time's the coach back?", null, {}], ['What time is kick off?', null, {}], ["Who's in for Saturday?", null, {}],
    ['Am I needed?', null, {}], ["I'm in, what time is kick off?", 'in', {}], // first-person questions are still read
    ['image omitted', null, {}], ['<Media omitted>', null, {}], ['This message was deleted', null, {}], ['no worries', null, {}],
    ['No worries Theo. Still need to hear from a few', null, {}], ['Haha', null, {}], ['need a lift', null, {}],
    ['in town tonight', null, {}], ['find out tomorrow', null, {}], ['Training Thursday 7pm as normal, selection after', null, {}],
    // Surprises, pinned as current behaviour (see the report): a social question read as a reply.
    // Questions with no first person are not replies.
    ['out tonight anyone?', null, {}], ['in or out?', null, {}], ['In?', null, {}],
    // Negations, second thoughts, proxies and conditions (fixed in the model; see the regressions at the end).
    ["in. Actually can't now", 'out', {}], ['not available', 'out', {}], ['not in', 'out', {}], ['not playing', 'out', {}],
    ['no can do', 'out', {}], ['definitely not', 'out', {}], ['put Sam down as a maybe', 'maybe', {}, 'sam'],
    ["Sorry can't make it", 'out', {}], ["and Dave can't make it", 'out', {}, 'dave'], ['Tom is in', 'in', {}, 'tom'],
    ['in\nbut might be late', 'in', { late: 'yes' }], ['in, arriving 1pm', 'in', { late: '13:00' }],
    ['in. can play prop if needed', 'in', { offers: [1, 3] }], ['thanks all, team out tonight', null, {}],
    ['yes in for 2nds or 1sts', 'in', {}],
    // Surprise, pinned as current behaviour: first-person chatter with "away" reads as out
    // (only matters when the whole chat is read, as it comes before the call in the sample).
    ["Who's got my boots? Left them in the away changing room", 'out', {}]
  ];
  for (const [text, status, conds, about] of CASES) {
    it(JSON.stringify(text) + ' -> ' + status, () => {
      const r = M.classifyText(text, { format: 'union15' });
      assert.equal(r.status, status);
      assert.deepEqual(r.conds, conds);
      assert.equal(r.about, about || '');
    });
  }
  it('has at least 60 cases', () => assert.ok(CASES.length >= 60));
  it('records cues, and only reads offered positions when given a format', () => {
    assert.equal(M.classifyText('Sorry lads, have to pull out').cue, 'have to pull out');
    assert.equal(M.classifyText("Out. Actually I'm in").cue, 'changed mind: "i\'m in"');
    assert.deepEqual(M.classifyText('In. Can cover hooker too').conds, {});
    assert.deepEqual(M.classifyText('in, can play 12 too', { format: 'sevens' }).conds, { offers: [6] });
    assert.equal(M.classifyText('Harvey is out', { proxy: false }).about, '');
  });
});

describe('WhatsApp parsing', () => {
  const IOS = readSample('whatsapp-chat.txt');
  const ANDROID = readSample('messy/android-chat-us-dates.txt');
  it('iPhone sample: messages, date order and the multi-line call message', () => {
    const w = M.parseWhatsApp(IOS);
    assert.deepEqual([w.messages.length, w.dateOrder, w.dateOrderGuessed, w.polls, w.system], [71, 'dmy', false, 0, 1]);
    assert.equal(w.messages[0].sender, 'Josh Ellery', 'the encryption notice is a system line');
    const call = w.messages[5];
    assert.equal(call.sender, 'Josh Ellery');
    assert.equal(call.when, '2026-11-30T18:02');
    assert.equal(call.text.split('\n').length, 4);
    assert.equal(call.text.split('\n')[3], 'Reply in or out by Thursday 9pm please 🙏');
    assert.equal(w.messages[1].text, 'image omitted', 'the hidden mark before "image omitted" is removed');
    assert.equal(w.messages[69].when, '2026-12-03T18:47', 'out-of-order line keeps its own time');
  });
  it('iPhone sample: findCalls finds the cut-off and readReplies skips everything before it', () => {
    const calls = M.findCalls(M.parseWhatsApp(IOS).messages);
    assert.deepEqual(calls.map((c) => [c.when, c.sender]), [['2026-11-30T18:02', 'Josh Ellery']]);
    const r = M.readReplies(IOS, { format: 'union15' });
    assert.deepEqual([r.kind, r.since, r.messageCount, r.replies.length, r.problems], ['whatsapp', '2026-11-30T18:02', 71, 58, []]);
    assert.ok(r.replies.every((x) => x.when >= r.since));
    assert.ok(!r.replies.some((x) => /^Availability for Saturday/.test(x.text)), 'the call itself is not a reply');
    assert.ok(!r.replies.some((x) => x.sender === 'Danny K' && /tonight/.test(x.text)));
    assert.ok(!r.replies.some((x) => /omitted|deleted/.test(x.text)));
    assert.equal(M.detectReplyKind(IOS, 'chat.txt'), 'whatsapp');
  });
  it('Android sample with US dates: order, 12-hour times, poll and continuation lines', () => {
    const w = M.parseWhatsApp(ANDROID);
    assert.deepEqual([w.messages.length, w.dateOrder, w.dateOrderGuessed, w.polls, w.system], [15, 'mdy', false, 1, 2]);
    assert.equal(w.messages[0].when, '2026-11-30T18:15');
    assert.equal(w.messages[7].when, '2026-12-01T07:15');
    assert.equal(w.messages[3].text, 'in\nbut might be late');
    assert.match(w.messages[1].text, /^POLL:\nAvailable Sat\?/);
    const r = M.readReplies(ANDROID, { format: 'union15' });
    assert.equal(r.since, '2026-11-30T18:16', 'the poll is the latest call');
    assert.deepEqual(r.problems.map((p) => p.text), ['This chat has 1 poll. WhatsApp does not export who voted, so poll votes cannot be counted; replies typed into the chat are.']);
    const st = Object.fromEntries(r.replies.map((x) => [x.sender, x.status]));
    assert.deepEqual([st['Marcus Ilori'], st['Luke Fenwick'], st.Hamish, st['Ryan Tolley'], st['Zach Amesbury'], st['Nathan Pryor']], ['in', 'in', 'out', 'in', 'in', 'maybe']);
    assert.deepEqual(r.replies.find((x) => x.sender === 'Danny K').conds, { late: 'yes' }, '"in" then "but might be late"');
    assert.equal(st['Danny K'], 'in');
    assert.equal(r.replies.length, 10, "the captain's \"team out tonight\" is not a reply");
    assert.deepEqual(r.replies.find((x) => x.sender === 'Patrick Nolan').conds, { team: 1 });
    assert.equal(r.replies.find((x) => x.sender === 'Gus').about, 'gus');
  });
  it('flags ambiguous day/month dates and reads them day-first', () => {
    const chat = '[01/02/2026, 10:00:00] Tom: in\n[03/04/2026, 11:00:00] Kofi: out\n';
    const w = M.parseWhatsApp(chat);
    assert.equal(w.dateOrderGuessed, true);
    assert.deepEqual(w.messages.map((m) => m.when), ['2026-02-01T10:00', '2026-04-03T11:00']);
    assert.match(M.readReplies(chat).problems[0].text, /could be day-first or month-first/);
    assert.equal(M.parseWhatsApp('2026-12-01, 10:00 - Tom: in\n2026-12-02, 11:00 - Kofi: out\n').dateOrder, 'ymd');
  });
  it('an empty chat gives no messages and a helpful problem', () => {
    assert.deepEqual(M.parseWhatsApp(''), { messages: [], dateOrder: 'dmy', dateOrderGuessed: false, polls: 0, system: 0 });
    assert.match(M.readReplies('', { kind: 'whatsapp' }).problems[0].text, /^No messages found/);
  });
});

describe('Reply tables and pasted lists', () => {
  const FORM = readSample('form-responses.csv');
  const APP = readSample('messy/team-app-attendance.csv');
  it('form CSV: one reply per row with times, blank answers as no reply', () => {
    const r = M.readReplies(FORM, { filename: 'form-responses.csv', format: 'union15' });
    assert.equal(r.kind, 'table');
    assert.deepEqual(r.replies.map((x) => [x.sender, x.status, x.when]), [
      ['Dom Achterberg', 'out', '2026-12-01T08:14'], ['Max Delaney', 'out', '2026-12-02T12:40'], ['Lewis Penhaligon', 'maybe', '2026-12-02T21:16'],
      ['Arthur Penrose', 'in', '2026-12-03T17:55'], ['Jack Moorcroft', null, '2026-12-03T20:09']]);
    assert.equal(r.replies[4].noReply, true);
    assert.deepEqual(r.fixtureColumns, [{ col: 2, header: 'Are you available for Sat 5 Dec?' }]);
    assert.equal(r.fixtureColumn, null, 'the single answer column is used directly');
  });
  it('buildAvailability keeps the latest answer per person by time and reports conflicts', () => {
    const form = 'Timestamp,Name,Available?\n02/12/2026 09:00,Tom Hadley,No\n01/12/2026 10:00,Tom Hadley,Yes\n03/12/2026 08:00,Kofi Mensah,Yes\n01/12/2026 08:00,Kofi Mensah,No\n';
    const src = Object.assign(M.readReplies(form, { filename: 'f.csv' }), { label: 'Form' });
    const av = M.buildAvailability(PLAYERS, [src]);
    assert.equal(av.avail['tom-hadley'].status, 'out');
    assert.equal(av.avail['kofi-mensah'].status, 'in');
    assert.equal(av.conflicts.length, 0, 'one source changing its mind is not a conflict');
    assert.deepEqual(BASE.availability.conflicts.map((c) => [c.playerId, c.used.status, c.entries.map((e) => e.status)]),
      [['arthur-penrose', 'in', ['maybe', 'in']], ['max-delaney', 'out', ['in', 'out']]]);
  });
  it('team-app export: Accepted, Declined, Tentative and Unanswered', () => {
    const r = M.readReplies(APP, { format: 'union15' });
    assert.equal(M.detectReplyKind(APP), 'table');
    assert.deepEqual(r.replies.slice(0, 6).map((x) => [x.sender, x.status, x.noReply]), [
      ['Tom Hadley', 'in', false], ['Kofi Mensah', 'in', false], ['Aled Rowlands', 'out', false],
      ['Arthur Penrose', 'maybe', false], ['Ollie Brennan', 'in', false], ['Jack Moorcroft', null, true]]);
    assert.deepEqual(r.replies.map((x) => x.when).slice(0, 6), ['2026-11-30T18:20', '2026-11-30T19:01', '2026-12-01T08:44', '2026-12-01T10:02', '2026-12-01T12:30', ''], '"Responded" is the time column');
    assert.deepEqual(r.replies.find((x) => x.sender === 'Gus Hollins').conds, { bench: true }, '"Bench only please" is kept');
    assert.deepEqual(r.replies.find((x) => x.sender === 'Ollie Brennan').conds, { offers: [2] }, '"Can cover hooker" is kept');
    const av = M.buildAvailability(PLAYERS, [Object.assign(r, { label: 'Team app' })]);
    assert.deepEqual([av.avail['tom-hadley'].status, av.avail['tom-hadley'].entry.when], ['out', '2026-12-03T21:40'], '"Thomas Hadley, Declined" is the latest');
    assert.equal(av.avail['tom-hadley'].entry.method, 'short name and surname');
    assert.deepEqual(av.unmatched.map((u) => u.name), ['Unknown Person']);
    assert.deepEqual(av.counts, { in: 3, out: 4, maybe: 1, unclear: 0, none: 52 });
  });
  const MULTI = 'Timestamp,Name,Sat 5 Dec v Haddon Moor,Sat 12 Dec v Ashby Quay,Sat 19 Dec v Kelsey Bridge,Comments\n' +
    '01/12/2026 10:00,Tom Hadley,Yes,No,Maybe,\n02/12/2026 11:00,Kofi Mensah,No,Yes,Yes,away 5th\n';
  it('a form with several fixture columns: the last by default, or chosen by column or hint', () => {
    const pick = (o) => { const r = M.readReplyTable(MULTI, o); return [r.fixtureColumn, r.replies.map((x) => x.status)]; };
    assert.deepEqual(M.readReplyTable(MULTI).fixtureColumns.map((f) => f.col), [2, 3, 4]);
    assert.deepEqual(pick({}), [4, ['maybe', 'in']]);
    assert.deepEqual(pick({ fixtureColumn: 2 }), [2, ['in', 'out']]);
    assert.deepEqual(pick({ fixtureColumn: 99 }), [4, ['maybe', 'in']]);
    assert.deepEqual(pick({ fixtureHint: 'Ashby Quay' }), [3, ['out', 'in']]);
    assert.deepEqual(pick({ fixtureHint: 'nothing matches' }), [4, ['maybe', 'in']]);
    assert.equal(M.readReplyTable(MULTI, { fixtureHint: 'Haddon Moor' }).fixtureHeader, 'Sat 5 Dec v Haddon Moor');
  });
  it('reports tables with no name or no answer column', () => {
    assert.equal(M.readReplyTable('Foo,Bar\n1,2\n').problems[0].text, 'Could not find a name column in this file.');
    assert.match(M.readReplyTable('Name,Notes\nTom,hello\n').problems[0].text, /^Could not find a column with the answers/);
  });
  it('pasted lists: headed lists, ticks and "name - status" lines', () => {
    const r = M.readPastedList('IN (4): Tom, Kofi\nOUT: Aled (wedding)\nSione ✅\nNathan - out (ankle)\nMax: maybe\n', { format: 'union15' });
    assert.deepEqual(r.replies.map((x) => [x.sender, x.status]), [['Tom', 'in'], ['Kofi', 'in'], ['Aled', 'out'], ['Sione', 'in'], ['Nathan', 'out'], ['Max', 'maybe']]);
    assert.deepEqual(r.replies[4].conds, { injured: true });
    const lines = M.readPastedList('In:\nTom\nKofi\nOut:\nAled\n');
    assert.deepEqual(lines.replies.map((x) => [x.sender, x.status, x.cue]), [['Tom', 'in', 'listed under in'], ['Kofi', 'in', 'listed under in'], ['Aled', 'out', 'listed under out']]);
    assert.equal(M.detectReplyKind(readSample('messy/pasted-list.txt')), 'list');
  });
});

describe('matchName', () => {
  const m = (raw, fixes) => M.matchName(raw, PLAYERS, fixes);
  const CASES = [
    ['Tom Hadley', 'tom-hadley', 'full name'], ['tom hadley', 'tom-hadley', 'full name'], ['Josh Ellery (C)', 'josh-ellery', 'full name'],
    ['Max Delaney 1sts', 'max-delaney', 'full name'], ['Hads', 'tom-hadley', 'nickname in squad list'], ['Whitty', 'dan-whitcombe', 'nickname in squad list'],
    ['Ash', 'will-ashworth', 'nickname in squad list'], ['+44 7700 900779', 'george-tranter', 'phone number'], ['07700 900779', 'george-tranter', 'phone number'],
    ['\u200e+44 7700 900779', 'george-tranter', 'phone number'], ['Callum S', 'callum-strachan', 'first name and initial'],
    ['Danny K', 'danny-kirwan', 'first name and initial'], ['Will D', 'will-dunmore', 'first name and initial'], ['Tommy H', 'tom-hadley', 'short name and initial'],
    ['Thomas Hadley', 'tom-hadley', 'short name and surname'], ['Cam Frost', 'cameron-frost', 'short name and surname'],
    ['Archie', 'archie-lindqvist', 'first name (only one in the squad)'], ['~ Kofi', 'kofi-mensah', 'first name (only one in the squad)'],
    ['Cam', 'cameron-frost', 'short form of a first name'], ['Penrose', 'arthur-penrose', 'surname (only one in the squad)'],
    ['Mensah Kofi', 'kofi-mensah', 'surname and first name'], ['Kofi Mensa', 'kofi-mensah', 'first name and surname'],
    ['Tom Hadly', 'tom-hadley', 'close spelling'], ['Zebedee Quux', '', 'no player of that name'], ['+44 7700 999999', '', 'unknown number'], ['', '', '']
  ];
  for (const [raw, id, method] of CASES) {
    it(JSON.stringify(raw) + ' -> ' + (id || 'no match'), () => {
      const r = m(raw);
      assert.equal(r.id, id);
      assert.equal(r.method, method);
    });
  }
  it('returns candidates for an ambiguous first name', () => {
    assert.deepEqual(m('Tom'), { id: '', method: 'more than one player has this first name', candidates: ['tom-hadley', 'tom-seddon'] });
    assert.deepEqual(m('Will').candidates, ['will-ashworth', 'will-dunmore']);
  });
  it("uses the user's earlier choices, including '__ignore'", () => {
    assert.deepEqual(m('Big T', { 'big t': 'tom-hadley' }), { id: 'tom-hadley', method: 'your earlier choice', candidates: [] });
    assert.equal(m('Big T (1sts)', { 'big t': 'tom-hadley' }).id, 'tom-hadley');
    assert.equal(m('+44 7700 123456', { '44 7700 123456': 'kofi-mensah' }).id, 'kofi-mensah');
    assert.equal(m('Spammer', { spammer: '__ignore' }).id, '__ignore');
    const av = M.buildAvailability(PLAYERS, [{ label: 'x', kind: 'list', replies: [{ sender: 'Spammer', status: 'in', conds: {} }] }], { matchFixes: { spammer: '__ignore' } });
    assert.deepEqual(av.unmatched, []);
  });
  it('normalises phone numbers and names', () => {
    assert.deepEqual(['+44 7700 900779', '07700 900779', '0044 7700 900779', '12345'].map(M.phoneKey), ['7700900779', '7700900779', '7700900779', '']);
    assert.equal(M.norm('  Héllo, Wörld!! '), 'hello world');
    assert.equal(M.norm("O'Brien"), 'obrien');
    assert.deepEqual([M.editDistance('kitten', 'sitting'), M.editDistance('ab', 'ba'), M.editDistance('', 'abc')], [3, 1, 3]);
  });
});

describe('buildAvailability on the sample', () => {
  const av = BASE.availability;
  it('counts the replies', () => assert.deepEqual(av.counts, { in: 46, out: 11, maybe: 1, unclear: 0, none: 2 }));
  it('Theo Barnard changed his mind (later message, listed out of order)', () => {
    assert.equal(av.avail['theo-barnard'].status, 'out');
    assert.equal(av.avail['theo-barnard'].history.length, 2);
    assert.equal(av.avail['theo-barnard'].entry.when, '2026-12-03T18:47');
  });
  it('Max Delaney is out from the newer form answer; Arthur Penrose is in', () => {
    assert.equal(av.avail['max-delaney'].status, 'out');
    assert.equal(av.avail['max-delaney'].entry.source, 'Form responses');
    assert.equal(av.avail['arthur-penrose'].status, 'in');
  });
  it('George Tranter is matched by phone and keeps his team condition', () => {
    assert.equal(av.avail['george-tranter'].entry.method, 'phone number');
    assert.deepEqual(av.avail['george-tranter'].conds, { team: 1 });
  });
  it('Harvey Linden is out from a team-mate\'s message', () => {
    assert.deepEqual([av.avail['harvey-linden'].status, av.avail['harvey-linden'].entry.about], ['out', 'harvey']);
  });
  it('conditions are kept: late, bench only, offers', () => {
    assert.deepEqual(av.avail['finn-galloway'].conds, { late: '13:45' });
    assert.deepEqual(av.avail['danny-kirwan'].conds, { late: '14:15' });
    assert.deepEqual(av.avail['gus-hollins'].conds, { bench: true });
    assert.deepEqual(av.avail['euan-mcallister'].conds, { offers: [2] });
    assert.deepEqual(Object.keys(av.avail).filter((id) => av.avail[id].status === 'none'), ['jack-moorcroft', 'connor-blythe']);
  });
  it('manual overrides win', () => {
    const r = runSample((st) => { st.manual = { 'theo-barnard': 'in', 'tom-hadley': 'out' }; });
    assert.deepEqual([r.availability.avail['theo-barnard'].status, r.availability.avail['theo-barnard'].by], ['in', 'you']);
    assert.equal(r.availability.avail['tom-hadley'].status, 'out');
    assert.deepEqual(r.availability.counts, { in: 46, out: 11, maybe: 1, unclear: 0, none: 2 });
  });
  it('injured players are out unless their return date is before the match', () => {
    const players = M.readSquad('Name,Position,Status,Injured until\nA One,Prop,Injured,12/12/2026\nB Two,Hooker,Injured,01/12/2026\nC Three,Lock,Injured,\n').players;
    const src = { label: 'x', kind: 'list', replies: players.map((p) => ({ sender: p.name, status: 'in', conds: {} })) };
    const st = (date) => { const a = M.buildAvailability(players, [src], { date }); return players.map((p) => a.avail[p.id].status + '/' + a.avail[p.id].by); };
    assert.deepEqual(st('2026-12-05'), ['out/injury list', 'in/reply', 'out/injury list']);
    assert.deepEqual(st('2026-12-20'), ['in/reply', 'in/reply', 'out/injury list']);
    assert.deepEqual(M.buildAvailability(players, [], { date: '2026-12-05' }).avail['a-one'].conds, { injured: true });
  });
});

describe('Picking on the full sample run', () => {
  const [first, second] = BASE.selection.teams;
  it('1st XV: 23 named with 6 front-row players and a green card', () => {
    assert.equal(squadIds(first).length, 23);
    assert.equal(squadIds(first).filter((id) => BY_ID[id].fr).length, 6);
    assert.deepEqual(first.checks, [{ level: 'green', title: 'Good to go', text: 'A full 23-player squad with 6 front-row players and cover for every front-row role.', ids: [] }]);
  });
  it('1st XV bench covers hooker, loosehead and tighthead at 16 to 18', () => {
    assert.deepEqual(first.bench.slice(0, 3).map((b) => [b.n, b.id, b.cover, b.why]), [
      [16, 'ollie-brennan', 2, 'front-row cover'], [17, 'callum-strachan', 1, 'front-row cover'], [18, 'sione-vake', 3, 'front-row cover']]);
    assert.deepEqual(first.bench.map((b) => b.n), [16, 17, 18, 19, 20, 21, 22, 23]);
    assert.equal(first.bench[5].why, 'scrum-half cover');
    assert.equal(first.starters[0].reason, 'first-choice position, usual team; next best Callum Strachan (level on 146)');
  });
  it('2nd XV: 18 named because only 10 front-row players are available', () => {
    assert.deepEqual([squadIds(second).length, second.benchSize, second.benchAsked], [18, 3, 5]);
    const d = BASE.selection.decisions[0];
    assert.equal(d.kind, 'bench-cut');
    assert.deepEqual(d.alternative, [7, 5]);
    assert.equal(d.text, 'Only 10 front-row players are available, so named 18 rather than 20 for the 2nd XV. Law 3.8 needs 6 front-row players in a squad of 23, 5 in 19 to 22, 4 in 16 to 18 and 3 in 15 or fewer. The other legal option is 22 for the 1st XV and 20 for the 2nd XV (42 named in all, against 41).');
    assert.deepEqual(cardTitles(second), ['yellow: Bench not full', 'yellow: Out of position', 'yellow: No goal-kicker']);
  });
  it('nobody is in two teams, nobody unavailable is picked, front-row places go to trained players', () => {
    const all = BASE.selection.teams.flatMap(squadIds);
    assert.equal(new Set(all).size, all.length);
    assert.ok(all.every((id) => BASE.availability.avail[id].status === 'in'));
    for (const t of BASE.selection.teams) for (const s of t.starters.filter((x) => x.pos.fr)) assert.equal(BY_ID[s.id].fr, true, t.label + ' ' + s.n);
  });
  it('lists the spare players with reasons', () => {
    assert.deepEqual(BASE.selection.spareReasons, {
      'finn-galloway': 'behind James Okafor (1st XV) and Will Dunmore (2nd XV) at lock; arriving late (13:45)',
      'gus-hollins': 'behind Jonny Akande (1st XV) and Ryan Tolley (2nd XV) at inside centre; bench only, and there was no room on a bench',
      'lewis-penhaligon': 'replied maybe; behind Sam Okoro (1st XV) and Elliot Varley (2nd XV) at left wing',
      'joe-barrowman': 'behind Ade Ogunleye (2nd XV) at blindside flanker; asked for the 2nd XV',
      'mike-trelawny': 'behind James Okafor (1st XV) and Will Dunmore (2nd XV) at lock',
      'jake-summers': 'no recognised position'
    });
  });
  it("frPriority 'most' names 22 and 20", () => {
    const r = runSample((st) => { st.settings.frPriority = 'most'; });
    assert.deepEqual(r.selection.teams.map((t) => squadIds(t).length), [22, 20]);
    assert.match(r.selection.decisions[0].text, /named 22 rather than 23 for the 1st XV.*The other legal option is 23 for the 1st XV and 18 for the 2nd XV \(41 named in all, against 42\)/);
  });
  it('protectScrums false names 23 and 20, with red cards for the 2nd XV', () => {
    const r = runSample((st) => { st.settings.protectScrums = false; });
    assert.deepEqual(r.selection.teams.map((t) => squadIds(t).length), [23, 20]);
    assert.deepEqual(r.selection.decisions, []);
    const t2 = r.selection.teams[1];
    assert.deepEqual(cardTitles(t2).slice(0, 2), ['red: Front-row numbers (Law 3.8)', 'red: Front-row replacements']);
    assert.equal(t2.checks[0].text, 'A squad of 20 needs at least 5 front-row players; this one has 3. Name fewer replacements or find another front-row player.');
  });
  it('a position lock and a bench lock are respected', () => {
    const r = runSample((st) => { st.locks = { 'gus-hollins': { team: 0, slot: 'pos:12' }, 'mike-trelawny': { team: 0, slot: 'bench' } }; });
    assert.deepEqual(where(r, 'gus-hollins'), { team: 0, n: 12, start: true, locked: true });
    assert.equal(where(r, 'mike-trelawny').why, 'locked');
    assert.match(r.selection.teams[0].bench.find((b) => b.id === 'mike-trelawny').reason, /^Put on the bench by you/);
  });
  it("'out' keeps a player out of every team and the spare list; 'not' keeps them out of one team", () => {
    const r = runSample((st) => { st.locks = { 'tom-hadley': { slot: 'out' }, 'kofi-mensah': { team: 0, slot: 'not' } }; });
    assert.equal(where(r, 'tom-hadley'), null);
    assert.equal(where(r, 'kofi-mensah').team, 1);
  });
  it('locking an unavailable player gives a red card', () => {
    const r = runSample((st) => { st.locks = { 'aled-rowlands': { team: 0, slot: 'pos:2' } }; });
    assert.equal(where(r, 'aled-rowlands').n, 2);
    assert.deepEqual(r.selection.teams[0].checks.map((c) => c.title + ': ' + c.text), ['Picked but not available: Aled Rowlands (out).']);
  });
  it('fairness 0 and 100 change who plays in the 2nd XV', () => {
    const fair = (f) => runSample((st) => { st.settings.fairness = f; }).selection;
    const s0 = fair(0), s100 = fair(100);
    assert.deepEqual(squadIds(s0.teams[0]).sort(), squadIds(s100.teams[0]).sort(), '1st XV unchanged');
    assert.ok(squadIds(s0.teams[1]).includes('joe-barrowman') && !squadIds(s0.teams[1]).includes('ade-ogunleye'));
    assert.ok(squadIds(s100.teams[1]).includes('ade-ogunleye') && !squadIds(s100.teams[1]).includes('joe-barrowman'));
    assert.ok(s0.teams.every((t) => t.starters.every((s) => !s.parts || s.parts.fair === 0)));
    assert.deepEqual(M.fairnessDeficits(HISTORY, PLAYERS, '2026-12-05', 6)['danny-kirwan'], { avail: 4, picked: 1, missed: 3, streak: 3 });
  });
  it('three teams share 10 front-row players by the plan', () => {
    const r = runSample((st) => { st.settings.teams = [{ label: '1st XV', bench: 8 }, { label: '2nd XV', bench: 5 }, { label: '3rd XV', bench: 3 }]; });
    const ts = r.selection.teams;
    assert.deepEqual(ts.map((t) => t.benchSize), [1, 0, 0], 'the 1st XV bench gives way so the 3rd XV can start more players');
    assert.match(r.selection.decisions[0].text, /named 18 rather than 23 for the 1st XV, named 15 rather than 20 for the 2nd XV and named 15 rather than 18 for the 3rd XV/);
    assert.equal(r.selection.decisions[1].text, 'Named 16 rather than 18 for the 1st XV, so the 2nd XV and the 3rd XV can start 15 first: 46 players are available for 3 teams.');
    assert.deepEqual(ts.map((t) => t.starters.filter((x) => x.id).length), [15, 15, 12]);
    const all = ts.flatMap(squadIds);
    assert.equal(new Set(all).size, all.length);
    assert.deepEqual(cardTitles(ts[0]), ['yellow: Bench not full']);
    // Current behaviour: George Tranter said "In for 2nds" (a firm team choice), was not needed
    // there and sits spare, so the 3rd XV has no tighthead. The count of 46 includes him, Zach
    // Amesbury and Joe Barrowman (2nds only) and Gus Hollins (bench only), so the 3rd XV is
    // still three short. See the report.
    assert.equal(where(r, 'george-tranter'), 'spare');
    assert.deepEqual(cardTitles(ts[2]).slice(0, 2), ['red: Short of starters', 'red: No contested scrums']);
  });
  it('maybes policies: short, never and include', () => {
    const rows = [['Loose Head', 'Loosehead', 'Yes', 3], ['Hook Er', 'Hooker', 'Yes', 3], ['Tight Head', 'Tighthead', 'Yes', 3], ['Lock One', 'Lock', '', 3],
      ['Lock Two', 'Lock', '', 3], ['Blind Side', 'Blindside', '', 3], ['Open Side', 'Openside', '', 3], ['Eight Man', 'Number 8', '', 3], ['Scrum Half', 'Scrum-half', '', 3],
      ['Fly Half', 'Fly-half', '', 3], ['Left Wing', 'Left wing', '', 3], ['Inside Centre', 'Inside centre', '', 3], ['Outside Centre', 'Outside centre', '', 3],
      ['Right Wing', 'Right wing', '', 3], ['Full Back', 'Full-back', '', 1], ['Star Fullback', 'Full-back', '', 5]];
    const players = M.readSquad(squadCsv(rows)).players;
    const at15 = (policy, fbOut) => {
      const manual = Object.fromEntries(players.map((p) => [p.id, 'in']));
      manual['star-fullback'] = 'maybe';
      if (fbOut) manual['full-back'] = 'out';
      const settings = Object.assign(M.defaultSettings(), { maybes: policy, teams: [{ label: '1st XV', bench: 0 }] });
      const t = M.pickTeams(players, M.buildAvailability(players, [], { manual }), settings, [], {}).teams[0];
      return [t.starters[14].id, cardTitles(t)];
    };
    assert.deepEqual(at15('short', true), ['star-fullback', ['yellow: Maybes picked']], 'short of players: the maybe plays');
    assert.deepEqual(at15('never', true), ['', ['red: Short of starters']]);
    assert.deepEqual(at15('include', true), ['star-fullback', ['yellow: Maybes picked']]);
    assert.deepEqual(at15('short', false), ['full-back', ['green: Good to go']], 'enough players: the maybe waits');
    assert.deepEqual(at15('include', false), ['star-fullback', ['yellow: Maybes picked']], 'better by more than the maybe penalty');
  });
  it('a squad with too few players gets "Short of starters"', () => {
    const pos = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Lock', 'Blindside', 'Openside', 'Number 8', 'Scrum-half', 'Fly-half'];
    const { sel } = pickAllIn(squadCsv(pos.map((p, i) => ['Player ' + String.fromCharCode(65 + i) + ' Smith', p, i < 3 ? 'Yes' : '', 3])));
    assert.equal(sel.teams[0].checks[0].title, 'Short of starters');
    assert.equal(sel.teams[0].checks[0].text, 'Only 10 of 15 starting places are filled. Empty: 11 left wing, 12 inside centre, 13 outside centre, 14 right wing, 15 full-back.');
  });
  it('a squad with no front-row players gets "No contested scrums"', () => {
    const pos = ['Lock', 'Flanker', 'Centre', 'Wing', 'Scrum-half', 'Fly-half', 'Full-back', 'Number 8'];
    const { sel } = pickAllIn(squadCsv(Array.from({ length: 30 }, (_, i) => ['Nofr ' + i + ' Jones', pos[i % 8], '', 3])));
    const t = sel.teams[0];
    assert.deepEqual(t.starters.slice(0, 3).map((s) => s.id), ['', '', '']);
    assert.ok(cardTitles(t).includes('red: No contested scrums'));
    assert.equal(sel.decisions[0].kind, 'fr-short');
  });
});

describe('Law 3.8 helpers', () => {
  it('frontRowNeeded and frontRowCover for squads of 15 to 23', () => {
    const sizes = [15, 16, 17, 18, 19, 20, 21, 22, 23];
    assert.deepEqual(sizes.map(M.frontRowNeeded), [3, 4, 4, 4, 5, 5, 5, 5, 6]);
    assert.deepEqual(sizes.map(M.frontRowCover), [[], [[1, 2, 3]], [[1, 2, 3]], [[1, 2, 3]], [[1, 3], [2]], [[1, 3], [2]], [[1, 3], [2]], [[1, 3], [2]], [[1], [3], [2]]]);
  });
  it('planBenches cuts benches to the front-row players available', () => {
    const plan = (fr, change) => { const s = Object.assign(M.defaultSettings(), change); const p = M.planBenches(U15, s, fr); return [p.bench, p.alternative]; };
    assert.deepEqual(plan(6), [[0, 0], null]);
    assert.deepEqual(plan(7), [[3, 0], null]);
    assert.deepEqual(plan(8), [[7, 0], null]);
    assert.deepEqual(plan(9), [[8, 0], [7, 3]]);
    assert.deepEqual(plan(10), [[8, 3], [7, 5]]);
    assert.deepEqual(plan(11), [[8, 5], null]);
    assert.deepEqual(plan(10, { frPriority: 'most' }), [[7, 5], [8, 3]]);
    assert.deepEqual(plan(0, { protectScrums: false }), [[8, 5], null]);
    assert.deepEqual(M.planBenches(M.getFormat('football11'), M.defaultSettings(), 0).bench, [7, 5], 'no front-row law; football bench capped at 7');
    const odd = Object.assign(M.defaultSettings(), { teams: [{ label: 'A', bench: 12 }, { label: 'B' }, { label: 'C', bench: -2 }, { label: 'D', bench: 'x' }] });
    assert.deepEqual(M.planBenches(U15, odd, 99).bench, [8, 8, 0, 0]);
  });
  it('planBenches when there are not enough front-row players for three per team: the higher teams take what is left', () => {
    const plan = (fr, settings) => { const p = M.planBenches(U15, settings || M.defaultSettings(), fr); return [p.bench, p.frCap]; };
    assert.deepEqual(plan(5), [[7, 5], [5, 0]]);
    assert.deepEqual(plan(4), [[3, 5], [4, 0]]);
    assert.deepEqual(plan(3), [[0, 5], [3, 0]]);
    assert.deepEqual(plan(2), [[8, 5], [2, 0]], 'nobody can field three, so benches stay as asked');
    assert.equal(M.planBenches(U15, M.defaultSettings(), 5).decisions[0].text,
      'Only 5 front-row players are available, which is not enough for every team to put out a trained front row of three, so the higher teams take them first (named 22 rather than 23 for the 1st XV). Scrums for the 2nd XV would be uncontested unless more front-row players reply.');
    const three = Object.assign(M.defaultSettings(), { teams: [{ label: 'A', bench: 8 }, { label: 'B', bench: 8 }, { label: 'C', bench: 8 }] });
    const p = M.planBenches(U15, three, 8);
    assert.deepEqual([p.decisions[0].kind, p.bench, p.frCap], ['fr-short', [8, 8, 8], [8, 2, 0]]);
    assert.match(p.decisions[0].text, /Scrums for the B and the C would be uncontested/);
    assert.deepEqual(plan(5, three), [[7, 8, 8], [5, 0, 0]]);
    assert.deepEqual(M.planBenches(U15, three, 9).bench, [0, 0, 0]);
    assert.equal(M.planBenches(U15, three, 9).frCap, undefined, 'frCap is only set when there are too few');
    assert.deepEqual(M.planBenches(U15, three, 12).bench, [8, 0, 0]);
  });
  it('a player marked front-row trained with no front-row position can cover any front-row role', () => {
    assert.deepEqual([1, 2, 3].map((n) => M.fitAt(BY_ID['euan-mcallister'], n, U15)), [72, 72, 72], 'above the out-of-position line (70)');
    assert.equal(M.fitAt(BY_ID['euan-mcallister'], 2, U15, [2]), 82, 'an offer still scores higher');
    const pos = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Lock', 'Blindside', 'Openside', 'Number 8', 'Scrum-half', 'Fly-half', 'Left wing', 'Inside centre', 'Outside centre', 'Right wing', 'Full-back'];
    const rows = pos.map((p, i) => ['Starter ' + i + ' Smith', p, i < 3 ? 'Yes' : '', 3]).concat([['Bench Generic', 'Flanker', 'Yes', 3], ['Bench Wing', 'Wing', '', 3], ['Bench Nine', 'Scrum-half', '', 3]]);
    const settings = Object.assign(M.defaultSettings(), { teams: [{ label: '1st XV', bench: 3 }] });
    const { sel, players } = pickAllIn(squadCsv(rows), settings);
    assert.deepEqual(cardTitles(sel.teams[0]), ['green: Good to go'], 'the generic front-row player covers the bench role');
    assert.deepEqual(sel.teams[0].bench[0], Object.assign({}, sel.teams[0].bench[0], { n: 16, id: 'bench-generic', why: 'front-row cover', cover: 1 }));
    assert.match(M.readSquad(squadCsv(rows)).problems[0].text, /^Bench Generic is marked front-row trained but lists no front-row position/);
    assert.equal(players.find((p) => p.id === 'bench-generic').fr, true);
  });
  it('fitAt scores listed, related and out-of-position places; untrained players cannot prop', () => {
    const f = (id, n, extra) => M.fitAt(BY_ID[id], n, U15, extra);
    assert.deepEqual([f('tom-hadley', 1), f('tom-hadley', 3), f('tom-hadley', 2), f('josh-ellery', 1)], [100, 90, 45, null]);
    assert.deepEqual([f('josh-ellery', 8), f('josh-ellery', 4), f('josh-ellery', 9), f('charlie-vosper', 11)], [60, 45, 8, 25]);
    assert.deepEqual([f('jake-summers', 10), f('euan-mcallister', 2, [2])], [20, 82]);
    assert.equal(M.fitAt({ positions: [{ n: 9, rank: 0 }], fr: false }, 1, M.getFormat('football11')), 5, 'specialist keeper');
  });
});

describe('hungarian', () => {
  function brute(c) {
    const n = c.length, m = c[0].length, used = new Array(m).fill(false);
    let best = Infinity;
    (function rec(i, acc) {
      if (i === n) { if (acc < best) best = acc; return; }
      for (let k = 0; k < m; k++) if (!used[k]) { used[k] = true; rec(i + 1, acc + c[i][k]); used[k] = false; }
    })(0, 0);
    return best;
  }
  it('more rows than columns: the search ends and the extra rows get -1', () => {
    assert.deepEqual([M.hungarian([[1], [2]]), M.hungarian([[5], [1], [3]]), M.hungarian([[4, 1], [2, 0], [3, 2]])], [[0, -1], [-1, 0, -1], [1, 0, -1]]);
    const R = rng(9);
    const best = (c) => { // brute force where some rows may stay unassigned
      const n = c.length, m = c[0].length, used = new Array(m).fill(false);
      let b = Infinity;
      (function rec(i, acc, k) {
        if (i === n) { if (acc < b) b = acc; return; }
        for (let q = 0; q < m; q++) if (!used[q]) { used[q] = true; rec(i + 1, acc + c[i][q], k + 1); used[q] = false; }
        if (n - i > m - k) rec(i + 1, acc, k);
      })(0, 0, 0);
      return b;
    };
    for (let t = 0; t < 200; t++) {
      const m = 1 + Math.floor(R() * 4), n = m + Math.floor(R() * 3);
      const c = Array.from({ length: n }, () => Array.from({ length: m }, () => Math.floor(R() * 200) - 100));
      const a = M.hungarian(c), cols = a.filter((k) => k >= 0);
      assert.deepEqual([cols.length, new Set(cols).size], [m, m], JSON.stringify(c));
      assert.equal(a.reduce((sum, k, i) => sum + (k >= 0 ? c[i][k] : 0), 0), best(c), JSON.stringify(c));
    }
  });
  it('solves a known 3 x 3 case', () => {
    assert.deepEqual(M.hungarian([[4, 1, 3], [2, 0, 5], [3, 2, 2]]), [1, 0, 2]);
    assert.deepEqual(M.hungarian([[5, 1, 9, 9]]), [1]);
  });
  it('matches brute force on 300 seeded random matrices, square and rectangular, with forbidden cells', () => {
    const R = rng(42);
    for (let t = 0; t < 300; t++) {
      const n = 1 + Math.floor(R() * 5), m = n + Math.floor(R() * 3);
      const c = Array.from({ length: n }, () => Array.from({ length: m }, () => (R() < 0.15 ? 1e9 : Math.floor(R() * 200) - 100)));
      const a = M.hungarian(c);
      assert.equal(new Set(a).size, n, 'each row gets its own column');
      assert.ok(a.every((k) => k >= 0 && k < m));
      assert.equal(a.reduce((s, k, i) => s + c[i][k], 0), brute(c), JSON.stringify(c));
    }
  });
});

describe('Outputs', () => {
  const sel = BASE.selection;
  const [first, second] = sel.teams;
  it('teamMessage lists the fixture, the starters, replacements and notes', () => {
    const lines = M.teamMessage(second, sel, PLAYERS, SAMPLE.fixtures[1]).split('\n');
    assert.deepEqual(lines.slice(0, 5), ['*2nd XV v Tollmere Vale 2nds (home)*', 'Sat 5 Dec, KO 2pm, meet 12:45pm at the clubhouse', 'Corvid Park, pitch 1', '', '1. George Tranter']);
    assert.deepEqual(lines.slice(19), ['', '_Replacements_', '16. Euan McAllister', '17. Zach Amesbury', '18. Danny Kirwan', '', 'Kit and match balls in the shed. Teas after.']);
    const one = M.teamMessage(first, sel, PLAYERS, SAMPLE.fixtures[0], { spare: ['finn-galloway', 'gus-hollins'], signoff: 'Josh' }).split('\n');
    assert.equal(one[0], '*1st XV away at Haddon Moor*');
    assert.equal(one[1], 'Sat 5 Dec, KO 2:30pm, meet 11:45am at the clubhouse (coach leaves 12:00)');
    assert.ok(one.includes('2. Rhys Pengelly (VC)') && one.includes('7. Josh Ellery (C)'));
    assert.ok(one.includes('Travelling reserve: Finn Galloway, Gus Hollins'));
    assert.equal(one[one.length - 1], 'Josh');
    assert.deepEqual(M.teamMessage(second, sel, PLAYERS, null).split('\n').slice(0, 3), ['*2nd XV*', '', '1. George Tranter']);
  });
  it('chaseMessage names who has not replied, the maybes and the unclear', () => {
    assert.equal(M.chaseMessage(PLAYERS, BASE.availability, 'Sat 5 Dec', 'Thursday 9pm'),
      'Availability for Sat 5 Dec: please reply in or out by Thursday 9pm.\nStill need to hear from: @Jack, @Connor\nCan you confirm: @Lewis');
    const av = { avail: Object.fromEntries(PLAYERS.map((p) => [p.id, { status: 'in' }])) };
    assert.equal(M.chaseMessage(PLAYERS, av), 'Everyone has replied. Team out soon.');
    av.avail['tom-hadley'].status = 'none'; av.avail['tom-seddon'].status = 'none'; av.avail['kofi-mensah'].status = 'unclear';
    assert.equal(M.chaseMessage(PLAYERS, av), 'Availability: please reply in or out.\nStill need to hear from: @Tom H, @Tom S\nNot sure if you are in or out: @Kofi');
  });
  it('selectionRows: header plus one row per named player, and it survives CSV', () => {
    const rows = M.selectionRows(sel, PLAYERS, SAMPLE.fixtures, BASE.availability);
    assert.deepEqual(rows[0], ['Date', 'Team', 'Opponent', 'Home or away', 'Number', 'Position', 'Player', 'Role', 'Front row', 'Reply']);
    assert.equal(rows.length, 1 + 23 + 18);
    assert.deepEqual(rows[1], ['2026-12-05', '1st XV', 'Haddon Moor', 'away', 1, 'Loosehead prop', 'Tom Hadley', 'Starter', 'Yes', 'In']);
    assert.deepEqual(rows[16].slice(4, 7), [16, 'Replacement (hooker)', 'Ollie Brennan']);
    assert.deepEqual(M.parseCSV(M.toCSV(rows)), rows.map((r) => r.map(String)));
  });
  it('fixtureEvents start at the meet time and end two hours after kick-off', () => {
    const ev = M.fixtureEvents(sel, PLAYERS, SAMPLE.fixtures);
    assert.deepEqual(ev.map((e) => [e.date, e.title, e.start, e.end, e.location, e.alarm]), [
      ['2026-12-05', '1st XV away at Haddon Moor', 705, 990, 'Haddon Moor RFC, Moor Lane', 120],
      ['2026-12-05', '2nd XV v Tollmere Vale 2nds (home)', 765, 960, 'Corvid Park, pitch 1', 120]]);
    const d = ev[0].description.split('\n');
    assert.deepEqual([d.length, d[0], d[1], d[23]], [24, 'Kick-off 14:30. Meet 11:45 at the clubhouse (coach leaves 12:00).', '1 Tom Hadley', '23 Dev Raman']);
  });
  it('makeICS: fixed stamp, VTIMEZONE, escaping, folding and CRLF', () => {
    const title = '1st XV v Haddon Moor; cup, round 2';
    const desc = 'Line one\nLine two; with, punctuation \\ backslash ' + 'and a long tail '.repeat(6);
    const ics = M.makeICS([{ date: '2026-12-05', title, location: 'Moor Lane, Haddon', description: desc, start: 795, end: 990, alarm: 90 }, { date: '', title: 'skipped' }], '20261203T120000Z');
    assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
    assert.ok(!/[^\r]\n/.test(ics), 'every line ends with CRLF');
    const lines = ics.split('\r\n');
    assert.ok(lines.every((l) => l.length <= 75), 'lines folded');
    for (const l of ['BEGIN:VTIMEZONE', 'TZID:Europe/London', 'TZNAME:BST', 'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU', 'DTSTAMP:20261203T120000Z',
      'UID:1st-xv-v-haddon-moor-cup-round-2-2026-12-05-0@selection-night', 'DTSTART;TZID=Europe/London:20261205T131500',
      'DTEND;TZID=Europe/London:20261205T163000', 'SUMMARY:1st XV v Haddon Moor\\; cup\\, round 2', 'LOCATION:Moor Lane\\, Haddon', 'TRIGGER:-PT90M']) {
      assert.ok(lines.includes(l), l);
    }
    assert.equal(lines.filter((l) => l === 'BEGIN:VEVENT').length, 1, 'an event without a date is skipped');
    const unfolded = ics.replace(/\r\n /g, '').split('\r\n');
    assert.ok(unfolded.includes('DESCRIPTION:Line one\\nLine two\\; with\\, punctuation \\\\ backslash ' + 'and a long tail '.repeat(6)));
    assert.ok(lines.some((l) => l.startsWith(' ')), 'the long description was folded');
  });
  it('makeICS defaults: noon start, three hours long, capped at 23:59, default stamp', () => {
    const at = (ev) => M.makeICS([Object.assign({ date: '2026-12-05', title: 'x' }, ev)]).split('\r\n').filter((l) => /^(DTSTART;|DTEND;|DTSTAMP)/.test(l));
    assert.deepEqual(at({ start: -1, end: -1 }), ['DTSTAMP:20260101T000000Z', 'DTSTART;TZID=Europe/London:20261205T120000', 'DTEND;TZID=Europe/London:20261205T150000']);
    assert.deepEqual(at({ start: 23 * 60, end: -1 }).slice(1), ['DTSTART;TZID=Europe/London:20261205T230000', 'DTEND;TZID=Europe/London:20261205T235900']);
  });

  // An independent reading of season-so-far.csv, without the model's CSV reader.
  function splitLine(line) { const out = []; let cur = '', q = false; for (const ch of line) { if (ch === '"') q = !q; else if (ch === ',' && !q) { out.push(cur); cur = ''; } else cur += ch; } out.push(cur); return out; }
  const HROWS = SAMPLE.historyText.split(/\r?\n/).filter(Boolean).slice(1).map(splitLine);
  function independent(name) {
    const byDate = {};
    HROWS.filter((r) => r[5] === name).forEach((r) => { (byDate[r[0]] = byDate[r[0]] || []).push(r[6]); });
    const o = { starts: 0, bench: 0, availNotPicked: 0, unavailable: 0, noReply: 0 };
    Object.values(byDate).forEach((st) => {
      if (st.includes('Started')) o.starts++; else if (st.includes('Replacement')) o.bench++;
      else if (st.includes('Available, not picked')) o.availNotPicked++; else if (st.includes('Unavailable')) o.unavailable++; else if (st.includes('No reply')) o.noReply++;
    });
    o.picked = o.starts + o.bench;
    return o;
  }
  it('seasonStats on the sample: 7 weekends and numbers that match the CSV for every player', () => {
    const ss = M.seasonStats(HISTORY, PLAYERS);
    assert.equal(ss.weekends, 7);
    assert.deepEqual(ss.dates, ['2026-10-17', '2026-10-24', '2026-10-31', '2026-11-07', '2026-11-14', '2026-11-21', '2026-11-28']);
    for (const s of ss.players) {
      const want = independent(BY_ID[s.id].name);
      assert.deepEqual({ starts: s.starts, bench: s.bench, availNotPicked: s.availNotPicked, unavailable: s.unavailable, noReply: s.noReply, picked: s.picked }, want, s.id);
    }
    const g = (id) => ss.players.find((x) => x.id === id);
    assert.deepEqual([g('tom-hadley').starts, g('tom-hadley').bench, g('tom-hadley').unavailable, g('tom-hadley').availRate, g('tom-hadley').pickRate], [2, 2, 3, 57, 100]);
    assert.deepEqual([g('kofi-mensah').starts, g('kofi-mensah').positions], [6, { 1: 6 }]);
    assert.deepEqual([g('danny-kirwan').streak, g('danny-kirwan').pickRate, g('danny-kirwan').flag], [3, 25, 'due a game']);
    assert.deepEqual([g('connor-blythe').availRate, g('connor-blythe').flag], [100, '']);
    assert.equal(g('jake-summers').weeks, 0);
  });
  it('depthByWeek counts available and front-row players per weekend', () => {
    const depth = M.depthByWeek(HISTORY, PLAYERS);
    assert.equal(depth.length, 7);
    for (const d of depth) {
      const names = new Set(HROWS.filter((r) => r[0] === d.date && /Started|Replacement|Available, not picked/.test(r[6])).map((r) => r[5]));
      const fr = [...names].filter((n) => PLAYERS.find((p) => p.name === n).fr).length;
      assert.deepEqual(d, { date: d.date, available: names.size, frontRow: fr, teams: 2 });
    }
    assert.deepEqual(depth[0], { date: '2026-10-17', available: 42, frontRow: 9, teams: 2 });
  });
  it('historyRows and readHistory round-trip the sample season', () => {
    const rows = M.historyRows(HISTORY, PLAYERS);
    assert.equal(rows.length, 414, 'same number of lines as season-so-far.csv');
    const back = M.readHistory(M.toCSV(rows), PLAYERS);
    assert.deepEqual(back.problems, []);
    const tidy = (h) => h.map((e) => Object.assign({}, e, { available: e.available.slice().sort(), unavailable: e.unavailable.slice().sort(), noReply: e.noReply.slice().sort() }));
    assert.deepEqual(tidy(back.history), tidy(HISTORY));
  });
  it("historyEntries records this week's teams; availability sits on the first team", () => {
    const he = M.historyEntries(sel, BASE.availability, SAMPLE.fixtures, PLAYERS);
    assert.deepEqual(he.map((h) => [h.date, h.team, h.opponent, h.home, h.starters.length, h.bench.length, h.available.length, h.unavailable.length, h.noReply.length]),
      [['2026-12-05', '1st XV', 'Haddon Moor', 'away', 15, 8, 47, 11, 2], ['2026-12-05', '2nd XV', 'Tollmere Vale 2nds', 'home', 15, 3, 0, 0, 0]]);
    const back = M.readHistory(M.toCSV(M.historyRows(he, PLAYERS)), PLAYERS).history;
    assert.deepEqual(back.map((h) => [h.team, h.starters.length, h.bench.length, h.unavailable.length, h.noReply.length]), [['1st XV', 15, 8, 11, 2], ['2nd XV', 15, 3, 0, 0]]);
  });
  it('readHistory reports bad dates, unknown names and unknown statuses', () => {
    const r = M.readHistory('Date,Player,Status\n31/02/2026,Tom Hadley,Started\n05/12/2026,Nobody Here,Started\n05/12/2026,Nobody Here,Started\n05/12/2026,Kofi Mensah,Waterboy\n', PLAYERS);
    assert.deepEqual(r.problems.map((p) => p.text), ['Row 2: could not read the date "31/02/2026".', 'Row 5: could not tell what "Waterboy" means.', '"Nobody Here" (2 rows) is not in the squad list, so those rows were skipped.']);
    assert.equal(M.readHistory('Foo,Bar\n1,2\n', PLAYERS).problems[0].text, 'A history file needs at least Date and Player columns.');
  });
  it('makeProject and readProject round-trip, with clear errors', () => {
    const st = sampleState();
    st.manual = { 'tom-hadley': 'out' }; st.locks = { 'gus-hollins': { team: 0, slot: 'bench' } }; st.matchFixes = { 'big t': 'kofi-mensah' };
    const pr = M.makeProject(st);
    assert.deepEqual([pr.app, pr.version, pr.sources[0].since, pr.sources[0].fixtureColumn], ['selection-night', 1, null, null]);
    const back = M.readProject(JSON.stringify(pr)).project;
    assert.deepEqual([back.club, back.settings, back.manual, back.locks, back.matchFixes], [SAMPLE.club, M.defaultSettings(), st.manual, st.locks, st.matchFixes]);
    assert.deepEqual(M.run(back).availability.counts, M.run(st).availability.counts);
    assert.deepEqual(M.readProject('not json'), { error: 'This is not a Selection night project file (it is not valid JSON).' });
    assert.deepEqual(M.readProject('{"app":"other"}'), { error: 'This file was not saved by Selection night.' });
    assert.deepEqual(M.readProject(JSON.stringify({ app: 'selection-night', version: 2 })), { error: 'This project was saved by a newer version of Selection night.' });
    const loose = M.readProject(JSON.stringify({ app: 'selection-night', version: 1, settings: { fairness: 90, teams: [] }, sources: [{ text: 5 }, { label: 'ok', text: 'x' }, null] })).project;
    assert.equal(loose.settings.fairness, 90);
    assert.deepEqual(loose.settings.teams, M.defaultSettings().teams, 'empty team list replaced');
    assert.deepEqual(loose.sources, [{ label: 'ok', text: 'x' }]);
  });
});

describe('Robustness', () => {
  it('public functions accept empty strings and nulls without throwing', () => {
    const calls = [
      ['norm', null], ['phoneKey', null], ['parseCSV', null], ['toCSV', [[null]]], ['parseDate', null], ['parseTime', null], ['fmtTime', null], ['fmtTime12', null],
      ['fmtDate', ''], ['parsePositions', null, U15], ['readSquad', null], ['matchName', null, []], ['matchName', '  ', []], ['classifyText', null],
      ['classifyText', '   '], ['parseWhatsApp', null], ['looksLikeWhatsApp', ''], ['findCalls', []], ['readReplyTable', null], ['readPastedList', ''],
      ['detectReplyKind', null], ['readReplies', '', { kind: 'whatsapp' }], ['readReplies', '', { kind: 'table' }], ['readReplies', ''],
      ['buildAvailability', [], [{}]], ['seasonStats', null, []], ['depthByWeek', null, []], ['historyRows', null, []], ['readHistory', null, []],
      ['makeICS', []], ['readProject', ''], ['readProject', null], ['makeProject', {}], ['chaseMessage', [], { avail: {} }], ['listText', []],
      ['getFormat', null], ['fixtureLine', null], ['statusWord', 'x'], ['findColumns', [], { name: ['name'] }], ['editDistance', '', ''],
      ['fairnessDeficits', null, [], '', 6], ['planBenches', U15, M.defaultSettings(), 0], ['hungarian', [[0]]]
    ];
    for (const [fn, ...args] of calls) assert.doesNotThrow(() => M[fn](...args), fn);
    assert.deepEqual(M.hungarian([]), []);
    assert.deepEqual(M.classifyText(null), { status: null, cue: '', conds: {}, about: '' });
    assert.deepEqual(M.matchName(null, []), { id: '', method: '', candidates: [] });
    assert.deepEqual(M.readReplies('').replies, []);
  });
  it('run({}) gives two empty teams with red cards, and the outputs still work', () => {
    const r = M.run({});
    assert.deepEqual(r.squad.problems, [{ row: 0, text: 'The squad file is empty.' }]);
    assert.deepEqual(r.selection.teams.map(cardTitles), [['red: Short of starters', 'red: No contested scrums', 'yellow: Bench not full'], ['red: Short of starters', 'red: No contested scrums', 'yellow: Bench not full']]);
    assert.equal(M.selectionRows(r.selection, [], [], r.availability).length, 31);
    assert.equal(M.teamMessage(r.selection.teams[0], r.selection, [], null).split('\n')[2], '1. TBC');
    assert.equal(M.fixtureEvents(r.selection, [], [])[0].description.split('\n')[1], '1 TBC');
    assert.deepEqual(M.historyEntries(r.selection, r.availability, [], [])[0].starters, []);
  });

  const R = rng(7);
  const TEXTS = ['in', 'out', 'maybe', 'In 👍', "Can't, working", "What time's KO?", 'image omitted', 'yep in', '50/50', 'in, bench only', 'in for 2nds', 'haha', 'in but late, there by 2:15'];
  const CHAT = ['[30/11/2026, 18:00:00] Josh Ellery: Availability for Saturday please lads?'];
  for (let i = 1; i < 5000; i++) {
    const d = new Date(Date.UTC(2026, 10, 30, 18, 0, 0) + i * 60000);
    const stamp = String(d.getUTCDate()).padStart(2, '0') + '/' + String(d.getUTCMonth() + 1).padStart(2, '0') + '/2026, ' + String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0') + ':00';
    CHAT.push('[' + stamp + '] ' + PLAYERS[Math.floor(R() * PLAYERS.length)].name + ': ' + TEXTS[Math.floor(R() * TEXTS.length)]);
  }
  it('a 5,000-line chat is read and run in under 2 seconds', () => {
    const t0 = Date.now();
    const text = CHAT.join('\n');
    const w = M.parseWhatsApp(text);
    const r = M.run({ settings: M.defaultSettings(), squadText: SAMPLE.squadText, sources: [{ label: 'big', kind: 'whatsapp', text }] });
    const ms = Date.now() - t0;
    assert.ok(ms < 2000, 'took ' + ms + ' ms');
    assert.equal(w.messages.length, 5000);
    assert.equal(r.sources[0].since, '2026-11-30T18:00');
    assert.ok(r.sources[0].replies.length > 3000);
    assert.deepEqual(r.availability.unmatched, []);
    assert.equal(Object.values(r.availability.counts).reduce((a, b) => a + b, 0), 60);
  });
  it('a 2,000-row squad is read and picked in under 2 seconds', () => {
    const pos = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Flanker', 'Number 8', 'Scrum-half', 'Fly-half', 'Centre', 'Wing', 'Full-back'];
    const rows = ['Name,Positions,Front row trained,Rating,Usual team,Mobile'];
    for (let i = 0; i < 2000; i++) rows.push('Player' + i + ' Surname' + i + ',' + pos[i % 11] + ',' + (i % 11 < 3 ? 'Yes' : '') + ',' + (1 + (i % 5)) + ',' + (i % 2 ? '1st XV' : '2nd XV') + ',07700 9' + String(i).padStart(5, '0'));
    const t0 = Date.now();
    const { players, sel } = pickAllIn(rows.join('\n'));
    const ms = Date.now() - t0;
    assert.ok(ms < 2000, 'took ' + ms + ' ms');
    assert.equal(players.length, 2000);
    assert.equal(new Set(players.map((p) => p.id)).size, 2000);
    assert.deepEqual(sel.teams.map((t) => squadIds(t).length), [23, 20]);
    assert.deepEqual(sel.teams.map(cardTitles), [['green: Good to go'], ['green: Good to go']]);
    assert.equal(sel.spare.length, 2000 - 43);
  });
  it('2,000 players and 500 replies from 50 unknown senders: each sender is matched once, quickly', () => {
    const pos = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Flanker', 'Centre', 'Wing', 'Full-back'];
    const players = M.readSquad(squadCsv(Array.from({ length: 2000 }, (_, i) => ['Player' + i + ' Surname' + i, pos[i % 8], i % 8 < 3 ? 'Yes' : '', 3]))).players;
    const replies = Array.from({ length: 500 }, (_, i) => ({ sender: 'Stranger ' + (i % 50) + ' Nobody', status: 'in', conds: {}, when: '' }));
    const t0 = Date.now();
    const av = M.buildAvailability(players, [{ label: 'chat', kind: 'whatsapp', replies }]);
    const ms = Date.now() - t0;
    assert.ok(ms < 2000, 'took ' + ms + ' ms');
    assert.equal(av.unmatched.length, 500);
    assert.equal(new Set(av.unmatched.map((u) => u.name)).size, 50);
    assert.equal(av.counts.none, 2000);
  });
});

describe('Regressions: bugs found by this suite and fixed in the model', () => {
  it('BUG 1: a title row above the header no longer hides the real header (see Squad parsing)', () => {
    const r = M.readSquad(readSample('messy/squad-export-semicolons.csv'));
    assert.deepEqual([r.columns.headerRow, r.players.length, r.players[0].name], [1, 60, 'Tom Hadley']);
  });
  it('BUG 2: "Not heard from:" and "Injured:" headings in a pasted list', () => {
    const r = M.readPastedList('Not heard from: Jack, Dom\nInjured: Harvey\n');
    assert.deepEqual(r.replies.map((x) => [x.sender, x.status, x.noReply, x.conds]), [['Jack', null, true, {}], ['Dom', null, true, {}], ['Harvey', 'out', false, { injured: true }]]);
    const sample = M.readPastedList(readSample('messy/pasted-list.txt'));
    assert.deepEqual(sample.replies.filter((x) => x.noReply).map((x) => x.sender), ['Jack', 'Dom']);
  });
  it('BUG 3: an impossible ISO date is empty', () => {
    assert.equal(M.parseDate('2026-02-30'), '');
    assert.equal(M.parseDate('2026-02-28'), '2026-02-28');
  });
  it('BUG 4: second thoughts, negations, proxies, two-team answers and lateness (also in the classifyText table)', () => {
    const st = (t) => M.classifyText(t, { format: 'union15' });
    assert.deepEqual([st("in. Actually can't now").status, st("in. Actually can't now").cue], ['out', 'changed mind: "can\'t"']);
    assert.deepEqual(["Sorry can't make it", "and Dave can't make it"].map((t) => [st(t).status, st(t).about]), [['out', ''], ['out', 'dave']]);
    assert.deepEqual(st('put Sam down as a maybe').about, 'sam');
  });
  it('BUG 5: the iPhone encryption notice is a system line, even over the whole chat', () => {
    const w = M.parseWhatsApp(readSample('whatsapp-chat.txt'));
    assert.deepEqual([w.messages.length, w.system], [71, 1]);
    const r = M.readReplies(readSample('whatsapp-chat.txt'), { since: '', format: 'union15' });
    assert.ok(!r.replies.some((x) => x.sender === 'Corvid Park RFC Squad'));
    assert.equal(r.replies.length, 61, 'all 71 messages read: 58 replies plus 3 before the call');
  });
  it('BUG 6: conditions in a team-app note carry over to the answer (see Reply tables)', () => {
    const r = M.readReplyTable('Member,Response,Comment\nGus Hollins,Accepted,Bench only please\nOllie Brennan,Accepted,Can cover hooker\nTom Hadley,Accepted,"Sorry, can\'t now"\n', { format: 'union15' });
    assert.deepEqual(r.replies.map((x) => [x.status, x.conds]), [['in', { bench: true }], ['in', { offers: [2] }], ['unclear', {}]]);
  });
  const FIVE = squadCsv([['Front A Row', 'Loosehead', 'Yes', 3], ['Front B Row', 'Hooker', 'Yes', 3], ['Front C Row', 'Tighthead', 'Yes', 3], ['Front D Row', 'Prop', 'Yes', 3], ['Front E Row', 'Hooker', 'Yes', 3]]
    .concat(Array.from({ length: 35 }, (_, i) => ['Back ' + i + ' Line', ['Lock', 'Flanker', 'Centre', 'Wing', 'Scrum-half', 'Fly-half', 'Full-back', 'Number 8'][i % 8], '', 3])));
  it('BUG 7: with 5 front-row players the 1st XV names 22 with all 5, and the 2nd XV is uncontested', () => {
    const { players, sel } = pickAllIn(FIVE);
    const fr = (t) => squadIds(t).filter((id) => players.find((p) => p.id === id).fr).length;
    assert.deepEqual(sel.teams.map((t) => [squadIds(t).length, fr(t), t.frCap]), [[22, 5, 5], [17, 0, 0]]);
    assert.deepEqual(cardTitles(sel.teams[0]), ['yellow: Bench not full']);
    assert.deepEqual(sel.teams[0].bench.slice(0, 2).map((b) => [b.n, b.cover, b.why]), [[16, 2, 'front-row cover'], [17, 1, 'front-row cover']]);
    assert.ok(cardTitles(sel.teams[1]).includes('red: No contested scrums'));
  });
  it("BUG 8: historyRows lists only the 6 players left out as 'Available, not picked'", () => {
    const rows = M.historyRows(M.historyEntries(BASE.selection, BASE.availability, SAMPLE.fixtures, PLAYERS), PLAYERS);
    assert.deepEqual(rows.filter((r) => r[6] === 'Available, not picked').map((r) => r[5]),
      ['Finn Galloway', 'Gus Hollins', 'Lewis Penhaligon', 'Joe Barrowman', 'Mike Trelawny', 'Jake Summers']);
    assert.deepEqual(rows.filter((r) => r[5] === 'George Tranter').map((r) => r[6]), ['Started']);
    assert.equal(rows.length, 1 + 41 + 6 + 11 + 2);
  });
  it('BUG 9: readPastedList(null) and readReplies(null) have no replies', () => {
    assert.deepEqual(M.readPastedList(null).replies, []);
    assert.deepEqual(M.readReplies(null).replies, []);
  });
  it('BUG 10: folded ICS text lines are at most 75 UTF-8 octets and never split an emoji', () => {
    const title = 'a'.repeat(65) + '🏉🏉🏉', desc = 'é'.repeat(100), where = 'Ünïcödé ground '.repeat(10);
    const ics = M.makeICS([{ date: '2026-12-05', title, description: desc, location: where }]);
    const lines = ics.split('\r\n').filter((l) => /^(SUMMARY|DESCRIPTION|LOCATION)|^ /.test(l));
    assert.ok(lines.length > 6);
    for (const l of lines) {
      assert.ok(Buffer.byteLength(l) <= 75, Buffer.byteLength(l) + ' octets');
      assert.ok(!/[\uD800-\uDBFF]$/.test(l) && !/^ ?[\uDC00-\uDFFF]/.test(l), 'emoji split');
    }
    const unfolded = ics.replace(/\r\n /g, '').split('\r\n');
    assert.ok(unfolded.includes('SUMMARY:' + title) && unfolded.includes('DESCRIPTION:' + desc));
    const sample = M.makeICS(M.fixtureEvents(BASE.selection, PLAYERS, SAMPLE.fixtures), '20261203T120000Z');
    assert.ok(sample.split('\r\n').every((l) => Buffer.byteLength(l) <= 75), 'the sample calendar');
  });
  it('readHistory skips rows the user chose to ignore', () => {
    const r = M.readHistory('Date,Player,Status\n05/12/2026,Tom Hadley,Started\n05/12/2026,Ghost Writer,Started\n', PLAYERS, { matchFixes: { 'ghost writer': '__ignore' } });
    assert.deepEqual(r.problems, []);
    assert.deepEqual(r.history.map((h) => h.starters.map((s) => s.id)), [['tom-hadley']]);
  });
  it('a player called "Constructor" (or other built-in property names) is handled', () => {
    const sq = M.readSquad('Name,Position\nConstructor,Prop\nToString Smith,Hooker\n__proto__,Lock\nTom Jones,Wing\n');
    assert.deepEqual(sq.players.map((p) => p.id), ['constructor-p', 'tostring-smith', 'proto', 'tom-jones']);
    assert.deepEqual(sq.problems, []);
    assert.deepEqual(M.matchName('constructor', sq.players, {}), { id: 'constructor-p', method: 'full name', candidates: [] });
    const av = M.buildAvailability(sq.players, [{ label: 'x', kind: 'list', replies: [{ sender: 'Constructor', status: 'in', conds: {} }, { sender: 'toString', status: 'out', conds: {} }] }], { manual: {} });
    assert.deepEqual(sq.players.map((p) => av.avail[p.id].status), ['in', 'out', 'none', 'none']);
    assert.deepEqual(av.counts, { in: 1, out: 1, maybe: 0, unclear: 0, none: 2 });
  });
  it('BUG 11: the UID and the alarm DESCRIPTION are folded too, so every calendar line is at most 75 octets', () => {
    const ics = M.makeICS([{ date: '2026-12-05', title: 'x'.repeat(200), alarm: 60 }]);
    assert.ok(ics.split('\r\n').every((l) => Buffer.byteLength(l) <= 75));
    const unfolded = ics.replace(/\r\n /g, '').split('\r\n');
    assert.ok(unfolded.includes('UID:' + 'x'.repeat(40) + '-2026-12-05-0@selection-night'), 'slug cut to 40 characters');
    assert.equal(unfolded.filter((l) => l === 'DESCRIPTION:' + 'x'.repeat(200)).length, 1, 'the alarm text');
  });
});

// Unpacks a .zip with the model's directory reader and Node's zlib (the browser uses DecompressionStream).
function unzip(buf) {
  const out = {};
  for (const e of M.readZipEntries(buf).entries) {
    const raw = buf.subarray(e.dataAt, e.dataAt + e.compressedSize);
    out[e.name] = (e.method === 8 ? zlib.inflateRawSync(raw) : Buffer.from(raw)).toString('utf8');
  }
  return out;
}
// Builds a small .zip: [{ name, data, store, extra }], with an optional archive comment.
function makeZip(files, comment) {
  const parts = [], central = [];
  let offset = 0;
  for (const f of files) {
    const name = Buffer.from(f.name, 'utf8'), raw = Buffer.from(f.data || '', 'utf8'), extra = Buffer.alloc(f.extra || 0);
    const body = f.store ? raw : zlib.deflateRawSync(raw), method = f.store ? 0 : 8, crc = zlib.crc32 ? zlib.crc32(raw) : 0;
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0); lh.writeUInt16LE(20, 4); lh.writeUInt16LE(0x800, 6); lh.writeUInt16LE(method, 8); lh.writeUInt32LE(crc, 14);
    lh.writeUInt32LE(body.length, 18); lh.writeUInt32LE(raw.length, 22); lh.writeUInt16LE(name.length, 26); lh.writeUInt16LE(extra.length, 28);
    const ch = Buffer.alloc(46);
    ch.writeUInt32LE(0x02014b50, 0); ch.writeUInt16LE(20, 4); ch.writeUInt16LE(20, 6); ch.writeUInt16LE(0x800, 8); ch.writeUInt16LE(method, 10); ch.writeUInt32LE(crc, 16);
    ch.writeUInt32LE(body.length, 20); ch.writeUInt32LE(raw.length, 24); ch.writeUInt16LE(name.length, 28); ch.writeUInt32LE(offset, 42);
    parts.push(lh, name, extra, body); central.push(ch, name);
    offset += 30 + name.length + extra.length + body.length;
  }
  const cd = Buffer.concat(central), note = Buffer.from(comment || ''), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(files.length, 8); end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(offset, 16); end.writeUInt16LE(note.length, 20);
  return Buffer.concat([...parts, cd, end, note]);
}
const sampleBytes = (rel) => fs.readFileSync(path.join(ROOT, 'samples', rel));

describe('Zip files and WhatsApp exports', () => {
  it('reads the iPhone export: one deflated _chat.txt that matches whatsapp-chat.txt', () => {
    const zip = sampleBytes('messy/whatsapp-iphone-export.zip');
    const r = M.readZipEntries(zip);
    assert.deepEqual(r, { error: '', entries: [{ name: '_chat.txt', method: 8, compressedSize: 1881, size: 4103, dataAt: 39 }] });
    const text = unzip(zip)['_chat.txt'];
    assert.equal(text, readSample('whatsapp-chat.txt'));
    assert.equal(M.chatEntry(r.entries.map((e) => e.name)), '_chat.txt');
    assert.equal(M.readReplies(text, { format: 'union15' }).replies.length, 58);
  });
  it('lists the parts of squad-register.xlsx, each inflating to its stated size', () => {
    const xlsx = sampleBytes('squad-register.xlsx');
    const r = M.readZipEntries(xlsx);
    assert.equal(r.error, '');
    assert.deepEqual(r.entries.map((e) => e.name), ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels',
      'xl/sharedStrings.xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml']);
    assert.ok(r.entries.every((e) => e.method === 8));
    assert.deepEqual(r.entries.slice(0, 3).map((e) => e.dataAt), [49, 376, 598]);
    const parts = unzip(xlsx);
    for (const e of r.entries) assert.equal(Buffer.byteLength(parts[e.name]), e.size, e.name);
    assert.match(parts['xl/workbook.xml'], /<sheet name="Lookups" sheetId="2" state="hidden"/);
  });
  it('reports a truncated, damaged or non-zip buffer', () => {
    const zip = sampleBytes('squad-register.xlsx');
    const none = 'This does not look like a .zip file (no directory found).';
    assert.deepEqual(M.readZipEntries(zip.subarray(0, zip.length - 10)), { error: none, entries: [] });
    assert.deepEqual(M.readZipEntries(Buffer.from('hello, this is not a zip')), { error: none, entries: [] });
    assert.deepEqual(M.readZipEntries(new Uint8Array(0)), { error: none, entries: [] });
    const cut = M.readZipEntries(Buffer.concat([zip.subarray(0, zip.length - 200), zip.subarray(zip.length - 22)]));
    assert.equal(cut.error, 'The .zip directory is damaged.');
    assert.equal(cut.entries.length, 5, 'the entries read before the damage are kept');
  });
  it('handles stored entries, UTF-8 names, extra fields, folders and an archive comment', () => {
    const zip = makeZip([{ name: 'Équipe/', data: '', store: true }, { name: 'Équipe/_chat.txt', data: '[01/12/2026, 10:00:00] Tom: in\n', store: true, extra: 9 },
      { name: '__MACOSX/Équipe/._chat.txt', data: 'junk' }, { name: 'Équipe/photo.jpg', data: 'x'.repeat(500) }], 'exported');
    const r = M.readZipEntries(zip);
    assert.equal(r.error, '');
    assert.deepEqual(r.entries.map((e) => [e.name, e.method]), [['Équipe/_chat.txt', 0], ['__MACOSX/Équipe/._chat.txt', 8], ['Équipe/photo.jpg', 8]], 'the folder entry is skipped');
    const name = M.chatEntry(r.entries.map((e) => e.name));
    assert.equal(name, 'Équipe/_chat.txt');
    assert.equal(unzip(zip)[name], '[01/12/2026, 10:00:00] Tom: in\n');
    assert.equal(unzip(zip)['Équipe/photo.jpg'].length, 500);
  });
  it('chatEntry prefers _chat.txt, then "WhatsApp Chat with ...", and skips __MACOSX', () => {
    const t = [
      [['_chat.txt'], '_chat.txt'], [['notes.txt', 'x/_chat.txt'], 'x/_chat.txt'],
      [['__MACOSX/._chat.txt', '__MACOSX/x/._WhatsApp Chat.txt', 'WhatsApp Chat with Corvid Park RFC.txt', 'IMG-001.jpg'], 'WhatsApp Chat with Corvid Park RFC.txt'],
      [['readme.TXT', 'other.txt'], 'readme.TXT'], [['IMG.jpg'], ''], [['__MACOSX/._chat.txt'], ''], [[], '']
    ];
    for (const [names, want] of t) assert.equal(M.chatEntry(names), want, JSON.stringify(names));
  });
});

// A workbook made from XML strings: sheets [{ name, xml, hidden, target }].
function book(sheets, o) {
  o = o || {};
  const files = {
    'xl/workbook.xml': '<workbook>' + (o.date1904 ? '<workbookPr date1904="1"/>' : '') + '<sheets>' + sheets.map((s, i) => '<sheet name="' + s.name + '" sheetId="' + (i + 1) + '"' + (s.hidden ? ' state="hidden"' : '') + ' r:id="rId' + (i + 1) + '"/>').join('') + '</sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships>' + sheets.map((s, i) => '<Relationship Id="rId' + (i + 1) + '" Target="' + (s.target || 'worksheets/sheet' + (i + 1) + '.xml') + '"/>').join('') + '</Relationships>'
  };
  sheets.forEach((s, i) => { files[s.target && s.target[0] === '/' ? s.target.slice(1) : 'xl/' + (s.target || 'worksheets/sheet' + (i + 1) + '.xml')] = '<worksheet><sheetData>' + s.xml + '</sheetData></worksheet>'; });
  if (o.shared) files['xl/sharedStrings.xml'] = '<sst>' + o.shared.map((x) => '<si>' + x + '</si>').join('') + '</sst>';
  if (o.styles) files['xl/styles.xml'] = o.styles;
  return files;
}
const rowsOf = (sheetXml, o) => M.xlsxToRows(book([{ name: 'S', xml: sheetXml }], o)).rows;

describe('Spreadsheets (.xlsx)', () => {
  it('squad-register.xlsx: the Registrations sheet, not the hidden Lookups, with digits and numbers as text', () => {
    const r = M.xlsxToRows(unzip(sampleBytes('squad-register.xlsx')));
    assert.deepEqual([r.error, r.sheetName, r.sheets.map((x) => [x.name, x.hidden, x.rows.length])], ['', 'Registrations', [['Registrations', false, 62], ['Lookups', true, 3]]]);
    assert.deepEqual(r.sheets[1].rows, [['Teams'], ['1st XV'], ['2nd XV']]);
    assert.deepEqual(r.rows[0], ['Corvid Park RFC registrations 2026/27', '', '', '', '', '']);
    assert.deepEqual(r.rows[1], ['Player', 'Playing position(s)', 'Front row?', 'Ability (1-5)', 'Team', 'Phone']);
    assert.deepEqual(r.rows[2], ['Tom Hadley', 'Loosehead, Tighthead', 'Y', '4', '1st XV', '7700900879']);
    assert.deepEqual(r.rows[61], ['Jake Summers', '', '', '', '', '7700900820']);
  });
  it('readSquad on the converted register: 60 players, title row skipped, same details as squad.csv', () => {
    const sq = M.readSquad(M.toCSV(M.xlsxToRows(unzip(sampleBytes('squad-register.xlsx'))).rows));
    assert.deepEqual([sq.players.length, sq.columns.headerRow], [60, 1]);
    assert.deepEqual(sq.columns.map, { name: 0, positions: 1, fr: 2, rating: 3, team: 4, phone: 5 });
    assert.deepEqual(sq.problems.map((x) => x.row), [15, 62], 'Euan McAllister and Jake Summers');
    for (const p of sq.players) {
      const q = PLAYERS.find((x) => x.name === p.name);
      assert.deepEqual([p.positions, p.fr, p.rating, p.team, p.phone], [q.positions, q.fr, q.rating, q.team, q.phone], p.name);
    }
  });
  it('forms-export.xlsx: date-time cells become "YYYY-MM-DD HH:MM" and the replies read as a form', () => {
    const rows = M.xlsxToRows(unzip(sampleBytes('messy/forms-export.xlsx'))).rows;
    assert.deepEqual(rows[0], ['ID', 'Start time', 'Completion time', 'Email', 'Name', 'Are you available for Sat 5 Dec?', 'Anything we should know?']);
    assert.deepEqual(rows[1], ['1', '2026-12-01 08:13', '2026-12-01 08:14', 'anonymous', 'Dom Achterberg', 'No', 'Stag do']);
    const r = M.readReplies(M.toCSV(rows), { filename: 'forms-export.csv', format: 'union15' });
    assert.deepEqual(r.replies.map((x) => [x.sender, x.status, x.when]), [['Dom Achterberg', 'out', '2026-12-01T08:14'], ['Max Delaney', 'out', '2026-12-02T12:40'],
      ['Lewis Penhaligon', 'maybe', '2026-12-02T21:16'], ['Arthur Penrose', 'in', '2026-12-03T17:55']], 'Completion time is the time');
    assert.deepEqual(r.replies[3].conds, { bench: true }, '"Anything we should know?" is the note column');
  });
  it('findColumns takes exact matches in synonym order before loose ones', () => {
    const hdr = [['Start time', 'Completion time', 'Name']];
    assert.deepEqual(M.findColumns(hdr, { when: ['completion time', 'start time'], name: ['name'] }).map, { when: 1, name: 2 });
    assert.deepEqual(M.findColumns(hdr, { when: ['start time', 'completion time'], name: ['name'] }).map, { when: 0, name: 2 });
    assert.deepEqual(M.findColumns([['Name of player', 'Player']], { name: ['player', 'name'] }).map, { name: 1 });
    assert.deepEqual(M.findColumns([['Your full name please', 'Response']], { name: ['name'], status: ['response'] }).map, { name: 0, status: 1 });
  });
  it('reads inline strings, booleans, error cells, formulas and plain numbers', () => {
    assert.deepEqual(rowsOf('<row r="1"><c r="A1" t="inlineStr"><is><t>Tom</t></is></c><c r="B1" t="inlineStr"><is><r><t>Ha</t></r><r><rPr/><t>dley</t></r></is></c>' +
      '<c r="C1" t="b"><v>1</v></c><c r="D1" t="b"><v>0</v></c><c r="E1" t="e"><v>#N/A</v></c><c r="F1" t="str"><f>A1&amp;B1</f><v>Tom Hadley</v></c>' +
      '<c r="G1"><f>1+1</f><v>2</v></c><c r="H1"><v>0.5</v></c></row>'), [['Tom', 'Hadley', 'TRUE', 'FALSE', '', 'Tom Hadley', '2', '0.5']]);
  });
  it('fills sparse cells and rows, drops trailing empty rows and copes without cell references', () => {
    assert.deepEqual(rowsOf('<row r="2"><c r="C2"><v>3</v></c></row><row r="4"><c r="A4" t="inlineStr"><is><t>x</t></is></c><c r="E4"><v>5</v></c></row><row r="6"/><row r="7"><c r="B7"/></row>'),
      [['', '', '', '', ''], ['', '', '3', '', ''], ['', '', '', '', ''], ['x', '', '', '', '5']]);
    assert.deepEqual(rowsOf('<row><c><v>1</v></c><c><v>2</v></c></row><row><c><v>3</v></c></row>'), [['1', '2'], ['3', '']]);
    assert.equal(rowsOf('<row r="1"><c r="AA1"><v>1</v></c></row>')[0].length, 27);
  });
  it('shared strings: rich text runs joined, phonetic (rPh) text dropped, entities decoded', () => {
    const shared = ['<r><t xml:space="preserve">Tom </t></r><r><rPr><b/></rPr><t>Hadley</t></r><rPh sb="0" eb="1"><t>TOMU</t></rPh>',
      '<t>Fish &amp; Chips &lt;3 &#233;&#x1F3C9; &quot;q&quot; &apos;a&apos;</t>', '<t/>'];
    assert.deepEqual(rowsOf('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>9</v></c></row>', { shared }),
      [['Tom Hadley', 'Fish & Chips <3 é🏉 "q" \'a\'', '', '']]);
  });
  it('date formats: built-in and custom date codes convert, number and text codes do not; 1904 workbooks shift', () => {
    const codes = ['dd/mm/yyyy hh:mm', '0.00', '&quot;Day &quot;0', '[h]:mm', '[Red]#,##0', 'd mmm yyyy', '\\d0', '@', 'General'];
    const styles = '<styleSheet><numFmts>' + codes.map((c, i) => '<numFmt numFmtId="' + (164 + i) + '" formatCode="' + c + '"/>').join('') + '</numFmts><cellXfs><xf numFmtId="0"/>' +
      codes.map((c, i) => '<xf numFmtId="' + (164 + i) + '"/>').join('') + '<xf numFmtId="14"/><xf numFmtId="22"/><xf numFmtId="2"/></cellXfs></styleSheet>';
    const xml = '<row r="1">' + Array.from({ length: 14 }, (_, s) => '<c r="' + String.fromCharCode(65 + s) + '1" s="' + s + '"><v>46361.5</v></c>').join('') + '<c r="O1" s="99"><v>46361.5</v></c></row>';
    const D = '2026-12-05 12:00', N = '46361.5';
    // styles: 0 General, 1-9 the custom codes above, 10 id 14, 11 id 22, 12 id 2, 99 missing
    assert.deepEqual(rowsOf(xml, { styles })[0], [N, D, N, N, D, N, D, N, N, N, D, D, N, N, N]);
    assert.equal(rowsOf(xml, { styles, date1904: true })[0][1], '2030-12-06 12:00');
  });
  it('picks the first visible sheet with data, and reports workbooks it cannot read', () => {
    const pick = (sheets) => M.xlsxToRows(book(sheets)).sheetName;
    assert.equal(pick([{ name: 'Hidden', hidden: true, xml: '<row r="1"><c r="A1"><v>1</v></c></row>' }, { name: 'Empty', xml: '' }, { name: 'Data', xml: '<row r="1"><c r="A1"><v>2</v></c></row>' }]), 'Data');
    assert.equal(pick([{ name: 'Only hidden', hidden: true, xml: '<row r="1"><c r="A1"><v>1</v></c></row>' }]), 'Only hidden', 'falls back to the first sheet');
    assert.equal(pick([{ name: 'Fish &amp; Chips', xml: '<row r="1"><c r="A1"><v>1</v></c></row>' }]), 'Fish & Chips');
    assert.deepEqual(M.xlsxToRows(book([{ name: 'Abs', target: '/xl/worksheets/a.xml', xml: '<row r="1"><c r="A1"><v>7</v></c></row>' }])).rows, [['7']], 'absolute target');
    const slashed = Object.fromEntries(Object.entries(book([{ name: 'S', xml: '<row r="1"><c r="A1"><v>8</v></c></row>' }])).map(([k, v]) => ['/' + k, v]));
    assert.deepEqual(M.xlsxToRows(slashed).rows, [['8']], 'part names with a leading slash');
    assert.equal(M.xlsxToRows({}).error, 'This .xlsx has no workbook inside, so it could not be read.');
    assert.equal(M.xlsxToRows(book([])).error, 'The workbook has no sheets with data.');
  });
  it('excelDate: day numbers, times, rounding to the next day and values it leaves alone', () => {
    const t = [[0, '1899-12-30'], [61, '1900-03-01'], [46361, '2026-12-05'], [46361.5, '2026-12-05 12:00'], [46357.34247685, '2026-12-01 08:13'],
      [46361 + 29 / 86400, '2026-12-05 00:00'], [46361 + 59.9 / 86400, '2026-12-05 00:01'], [46361 + 86399.9 / 86400, '2026-12-06'], [' 46361 ', '2026-12-05'],
      [2958465, '9999-12-31'], [2958466, '2958466'], [-1, '-1'], ['abc', 'abc'], ['', '']];
    for (const [v, want] of t) assert.equal(M.excelDate(v), want, String(v));
    assert.deepEqual([M.excelDate(0, true), M.excelDate(46361, true)], ['1904-01-01', '2030-12-06']);
  });
});

describe('Squad editing helpers', () => {
  const KEYS = ['id', 'name', 'first', 'last', 'positions', 'posText', 'frFlag', 'fr', 'rating', 'ratingGiven', 'team', 'role', 'aliases', 'phone', 'kicker', 'injured', 'injuredUntil', 'statusText', 'notes'];
  const same = (a, b) => a.map((p, i) => KEYS.filter((k) => JSON.stringify(p[k]) !== JSON.stringify(b[i][k])).map((k) => p.name + '.' + k)).flat();
  it('squadToCSV round-trips the sample squad', () => {
    const csv = M.squadToCSV(PLAYERS);
    assert.equal(csv.split('\r\n')[0], 'Name,Positions,Front row trained,Rating,Usual team,Nickname,Mobile,Role,Goal kicker,Status,Injured until,Notes');
    assert.equal(csv.split('\r\n')[1], 'Tom Hadley,"Loosehead, Tighthead",Yes,4,1st XV,Hads,7700900879,,,,,');
    const back = M.readSquad(csv);
    assert.equal(back.players.length, 60);
    assert.deepEqual(same(PLAYERS, back.players), [], 'names, positions and ranks, front-row flags, ratings, teams, roles, nicknames and phones');
    assert.deepEqual(back.problems, SQUAD.problems);
  });
  it('squadToCSV round-trips injuries, kickers and the messy export', () => {
    const tp = M.readSquad(readSample('templates/squad-template.csv')).players;
    assert.deepEqual(same(tp, M.readSquad(M.squadToCSV(tp)).players), []);
    assert.equal(M.squadToCSV(tp).split('\r\n')[2], 'Sam Sample,Fly-half / 12,,3,2nd XV,,,,Yes,Injured until 12/12/2026,2026-12-12,');
    const messy = M.readSquad(readSample('messy/squad-export-semicolons.csv')).players;
    assert.deepEqual(same(messy, M.readSquad(M.squadToCSV(messy)).players), []);
    const dave = M.readSquad('Name,Position,Front row\nBig Dave,Prop,no\n').players;
    assert.deepEqual(M.readSquad(M.squadToCSV(dave)).players.map((p) => [p.frFlag, p.fr]), [[false, false]]);
  });
  it('newPlayer gives a blank player with the usual defaults', () => {
    assert.deepEqual(M.newPlayer('  Big   Dave  Smith '), { id: 'big-dave-smith', name: 'Big Dave Smith', first: 'Big', last: 'Smith', aliases: [], phone: '', positions: [], posText: '',
      frFlag: null, fr: false, rating: 3, ratingGiven: false, team: '', role: '', kicker: false, injured: false, injuredUntil: '', statusText: '', notes: '', row: 0 });
    assert.deepEqual([M.newPlayer('').id, M.newPlayer().name, M.newPlayer('Constructor').id], ['player', '', 'constructor-p']);
  });
  it('namesFromReplies: phone senders apart, team tags and "~" stripped, duplicates merged', () => {
    const r = M.namesFromReplies([{ name: '+44 7700 123456' }, { name: '~ Big Dave (2nds)' }, { name: 'big dave' }, { name: 'Zeb 🏉' }, { name: '' },
      { name: '+44 7700 123456' }, { name: 'José Ortiz' }, { name: 'tom [1sts]' }, { name: 'Sam 3rds' }, { name: "O'Brien" }]);
    assert.deepEqual(r, { names: ['Big Dave', 'Zeb', 'José Ortiz', 'Tom', 'Sam', "O'Brien"], numbers: ['+44 7700 123456'] });
    assert.deepEqual(M.namesFromReplies(null), { names: [], numbers: [] });
    const app = Object.assign(M.readReplies(readSample('messy/team-app-attendance.csv')), { label: 'Team app' });
    assert.deepEqual(M.namesFromReplies(M.buildAvailability(PLAYERS, [app]).unmatched), { names: ['Unknown Person'], numbers: [] }, 'straight from buildAvailability');
  });
  it('run() uses state.squadColumns when the headers are not recognised', () => {
    const st = { settings: M.defaultSettings(), squadText: 'Bloke,Spot,FR\nTom Hadley,Loosehead,Y\nKofi Mensah,Tighthead,Y\n', sources: [] };
    assert.match(M.run(st).squad.problems[0].text, /^Could not find a name column/);
    st.squadColumns = { map: { name: 0, positions: 1, fr: 2 }, headerRow: 0 };
    assert.deepEqual(M.run(st).squad.players.map((p) => [p.id, p.positions.map((x) => x.n), p.fr]), [['tom-hadley', [1], true], ['kofi-mensah', [3], true]]);
    const messy = M.run({ squadText: readSample('messy/squad-export-semicolons.csv'), squadColumns: { map: { first: 0, last: 1, positions: 2, fr: 3, rating: 4, team: 5, phone: 6, notes: 7 }, headerRow: 1 } });
    assert.deepEqual([messy.squad.players.length, messy.squad.players[0].name], [60, 'Tom Hadley']);
    assert.match(M.run({ squadText: st.squadText, squadColumns: { headerRow: 0 } }).squad.problems[0].text, /^Could not find a name column/, 'no map: detect as usual');
  });
  it('makeProject and readProject keep squadColumns', () => {
    const cols = { map: { name: 0, positions: 2 }, headerRow: 2 };
    const pr = M.makeProject({ squadText: 'x', squadColumns: cols });
    assert.deepEqual(pr.squadColumns, cols);
    assert.deepEqual(M.readProject(JSON.stringify(pr)).project.squadColumns, cols);
    assert.equal(M.makeProject({}).squadColumns, null);
    for (const bad of [undefined, { headerRow: 1 }, 'bad']) {
      assert.equal(M.readProject(JSON.stringify({ app: 'selection-night', version: 1, squadColumns: bad })).project.squadColumns, null, JSON.stringify(bad));
    }
  });
});

describe('Regressions: spreadsheet times, the CSV guard and phone senders (fixed in the model)', () => {
  const TIME = '<row r="1"><c r="A1" s="1"><v>0.6041666667</v></c><c r="B1" s="2"><v>0.5</v></c><c r="C1" s="3"><v>1.25</v></c><c r="D1" s="1"><v>46361.6041666667</v></c></row>';
  const TIME_STYLES = '<styleSheet><numFmts><numFmt numFmtId="164" formatCode="mm:ss"/><numFmt numFmtId="165" formatCode="[h]:mm"/></numFmts>' +
    '<cellXfs><xf numFmtId="0"/><xf numFmtId="20"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>';
  it('BUG 12: time-only cells read as HH:MM; a day number with a time format keeps its date', () => {
    assert.deepEqual(rowsOf(TIME, { styles: TIME_STYLES }), [['14:30', '12:00', '1899-12-31 06:00', '2026-12-05 14:30']]);
    assert.equal(rowsOf(TIME, { styles: TIME_STYLES, date1904: true })[0][0], '14:30');
    assert.deepEqual([M.excelDate(0.6041666667, false, true), M.excelDate(0.6041666667), M.excelDate(1.5, false, true)], ['14:30', '1899-12-30 14:30', '1899-12-31 12:00']);
  });
  it('BUG 13: the guard quote toCSV adds is removed again by readSquad, readReplyTable and readHistory', () => {
    const p = M.readSquad('Name,Nickname\n=Evil Knievel,@ek\n').players;
    assert.deepEqual(M.readSquad(M.squadToCSV(p)).players.map((x) => [x.name, x.aliases]), [['=Evil Knievel', ['@ek']]]);
    const replies = M.readReplyTable(M.toCSV([['Name', 'Response'], ['=Evil Knievel', 'Yes'], ["'plain quote", 'No']])).replies;
    assert.deepEqual(replies.map((x) => [x.sender, x.status]), [['=Evil Knievel', 'in'], ["'plain quote", 'out']], 'only a quote before = + @ or - is removed');
    const hist = M.readHistory(M.toCSV(M.historyRows([{ date: '2026-12-05', team: '1st XV', opponent: 'X', starters: [{ n: 1, id: p[0].id }], bench: [] }], p)), p);
    assert.deepEqual([hist.problems, hist.history[0].starters], [[], [{ n: 1, id: 'evil-knievel' }]]);
  });
  it('BUG 14: namesFromReplies merges one phone number written several ways', () => {
    assert.deepEqual(M.namesFromReplies([{ name: '+44 7700 123456' }, { name: '\u200e+44 7700 123456' }, { name: '07700 123456' }, { name: '~ +44 7700 654321' }]).numbers,
      ['+44 7700 123456', '+44 7700 654321']);
  });
});

describe('Teams marked as sent: snapshot, diffTeams, repairTeams and changeMessage', () => {
  const SENT = M.snapshot(BASE.selection, '2026-12-03T21:00');
  const sentRun = (change) => runSample((st) => { st.sent = clone(SENT); if (change) change(st); });
  const slots = (sel) => sel.teams.map((t) => t.starters.map((s) => s.n + ':' + (s.id || '-')).concat(t.bench.map((b) => b.n + ':' + b.id)));
  it('snapshot keeps the format, the time sent and each filled slot', () => {
    assert.deepEqual([SENT.at, SENT.format, SENT.teams.map((t) => [t.label, t.starters.length, t.bench.length])], ['2026-12-03T21:00', 'union15', [['1st XV', 15, 8], ['2nd XV', 15, 3]]]);
    assert.deepEqual(SENT.teams[0].bench[0], { n: 16, id: 'ollie-brennan' });
    assert.deepEqual(M.snapshot({ format: 'union15', teams: [{ label: 'X', starters: [{ n: 1, id: '' }, { n: 2, id: 'b' }], bench: [{ n: 16, id: 'c' }] }] }).teams[0],
      { label: 'X', starters: [{ n: 2, id: 'b' }], bench: [{ n: 16, id: 'c' }] }, 'empty slots are not recorded');
    assert.deepEqual(M.diffTeams(SENT, BASE.selection), []);
    assert.deepEqual(M.diffTeams({ teams: [] }, { teams: [{ starters: [{ n: 1, id: 'a' }], bench: [] }] }), [{ team: 0, n: 1, out: '', in: 'a' }]);
  });
  it('nothing changes when nothing has changed, and repeated runs stay stable', () => {
    const r = sentRun();
    assert.deepEqual([r.selection.changes, r.selection.withdrawn], [[], []]);
    assert.deepEqual(slots(r.selection), slots(BASE.selection));
    assert.equal(M.changeMessage(r.selection, PLAYERS, SAMPLE.fixtures, {}), '');
    const again = runSample((st) => { st.sent = M.snapshot(r.selection); });
    assert.deepEqual(again.selection.changes, []);
  });

  const TOM = sentRun((st) => { st.manual = { 'tom-hadley': 'out' }; });
  it('Tom Hadley out: the smallest repair across both teams', () => {
    const sel = TOM.selection;
    assert.deepEqual(sel.withdrawn, ['tom-hadley']);
    assert.deepEqual(sel.changes, [
      { team: 0, n: 1, out: 'tom-hadley', in: 'callum-strachan' }, { team: 0, n: 17, out: 'callum-strachan', in: 'dan-whitcombe' },
      { team: 1, n: 3, out: 'dan-whitcombe', in: 'euan-mcallister' }, { team: 1, n: 16, out: 'euan-mcallister', in: '' },
      { team: 1, n: 17, out: 'zach-amesbury', in: '' }, { team: 1, n: 18, out: 'danny-kirwan', in: '' }]);
    assert.deepEqual(sel.teams[0].bench.map((b) => b.n + ':' + b.id), ['16:ollie-brennan', '17:dan-whitcombe', '18:sione-vake', '19:fraser-kilbride',
      '20:isaac-mwale', '21:alfie-reddan', '22:cameron-frost', '23:dev-raman'], 'everyone else keeps their bench number');
    assert.deepEqual([sel.teams[1].starters[2].id, sel.teams[1].bench, sel.teams[1].benchSize], ['euan-mcallister', [], 0]);
    assert.match(sel.decisions[0].text, /^Only 9 front-row players are available, so named 15 rather than 20 for the 2nd XV/);
    assert.deepEqual(cardTitles(sel.teams[0]), ['green: Good to go']);
    const changed = new Set(sel.changes.map((c) => c.team + ':' + c.n));
    SENT.teams.forEach((t, ti) => t.starters.concat(t.bench).forEach((s) => {
      if (!changed.has(ti + ':' + s.n)) assert.equal(slots(sel)[ti].includes(s.n + ':' + s.id), true, s.id + ' kept at ' + s.n);
    }));
  });
  it('kept players carry the stay bonus and say so', () => {
    const [t1] = TOM.selection.teams;
    assert.deepEqual(t1.starters[1].parts, { fit: 100, ability: 36, fair: 0, pull: 10, maybe: 0, late: 0, total: 176, stay: 30 });
    assert.equal(t1.starters[1].reason, 'first-choice position, usual team, kept from the team sent; next best Ollie Brennan (94 to 176)', 'the rival pays the moving cost too');
    assert.equal(t1.starters[0].parts.stay, undefined, 'Callum moved up, so no bonus at 1');
    assert.ok(t1.starters.slice(1).every((s) => s.parts.stay === 30));
    assert.match(t1.bench[0].reason, /; kept from the team sent$/);
    assert.doesNotMatch(t1.bench[1].reason, /kept from the team sent/, 'Dan Whitcombe is new to the bench');
    assert.deepEqual(t1.starters[0].parts, { fit: 100, ability: 36, fair: 0, pull: 10, maybe: 0, late: 0, total: 116, move: -30 }, 'a replacement moving up pays the moving cost');
    const euan = TOM.selection.teams[1].starters[2];
    assert.deepEqual([euan.id, euan.parts.fit, euan.reason], ['euan-mcallister', 72, 'front-row trained, usual team, moved since the team was sent']);
    assert.ok(!TOM.selection.teams[1].checks.find((c) => c.title === 'Out of position').ids.includes('euan-mcallister'));
    assert.match(t1.starters[0].reason, /^first-choice position, usual team, moved since the team was sent;/);
    assert.equal(t1.bench[1].parts.move, -30, 'Dan Whitcombe comes up from the 2nd XV');
  });
  it('changeMessage for Tom Hadley out', () => {
    assert.equal(M.changeMessage(TOM.selection, PLAYERS, SAMPLE.fixtures, { 'tom-hadley': 'ill' }), [
      '*Change to the 1st XV away at Haddon Moor*', 'Out: Tom Hadley (ill)', '1. Callum Strachan, loosehead prop (up from the bench)', '17. Dan Whitcombe (from the 2nd XV)', '',
      '*Change to the 2nd XV v Tollmere Vale 2nds (home)*', 'Out: Dan Whitcombe (moves to the 1st XV)', 'Out: Zach Amesbury (stood down, the bench is smaller now)',
      'Out: Danny Kirwan (stood down, the bench is smaller now)', '3. Euan McAllister, tighthead prop (up from the bench)',
      'Replacements now 0: with 3 front-row players, Law 3.8 allows a squad of 15.'].join('\n'));
    assert.match(M.changeMessage(TOM.selection, PLAYERS, SAMPLE.fixtures), /^Out: Tom Hadley \(unavailable\)$/m, 'no reason given');
  });
  it('a bench player out: a spare takes the same number', () => {
    const sel = sentRun((st) => { st.manual = { 'fraser-kilbride': 'out' }; }).selection;
    assert.deepEqual(sel.changes, [{ team: 0, n: 19, out: 'fraser-kilbride', in: 'finn-galloway' }]);
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, { 'fraser-kilbride': 'work' }), '*Change to the 1st XV away at Haddon Moor*\nOut: Fraser Kilbride (work)\n19. Finn Galloway (in)');
  });
  it('a starter out with a spare at the same position: the spare comes in and nothing else moves', () => {
    const sel = sentRun((st) => { st.manual = { 'will-dunmore': 'out' }; }).selection;
    assert.deepEqual(sel.changes, [{ team: 1, n: 4, out: 'will-dunmore', in: 'mike-trelawny' }]);
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, {}), '*Change to the 2nd XV v Tollmere Vale 2nds (home)*\nOut: Will Dunmore (unavailable)\n4. Mike Trelawny, lock (in)');
  });
  it('two drop-outs', () => {
    const sel = sentRun((st) => { st.manual = { 'tom-hadley': 'out', 'sam-okoro': 'out' }; }).selection;
    assert.deepEqual(sel.withdrawn, ['tom-hadley', 'sam-okoro']);
    assert.deepEqual(sel.changes.filter((c) => c.team === 0), [{ team: 0, n: 1, out: 'tom-hadley', in: 'callum-strachan' },
      { team: 0, n: 11, out: 'sam-okoro', in: 'ibrahim-sesay' }, { team: 0, n: 17, out: 'callum-strachan', in: 'dan-whitcombe' }]);
    const msg = M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, { 'tom-hadley': 'ill', 'sam-okoro': 'family' }).split('\n');
    assert.deepEqual(msg.slice(0, 5), ['*Change to the 1st XV away at Haddon Moor*', 'Out: Tom Hadley (ill)', 'Out: Sam Okoro (family)', '1. Callum Strachan, loosehead prop (up from the bench)', '11. Ibrahim Sesay, left wing (from the 2nd XV)']);
    assert.ok(msg.includes('Out: Ibrahim Sesay (moves to the 1st XV)') && msg.includes('15. Jake Summers, full-back (in)') && msg.includes('14. Patrick Nolan, right wing (moves from 15)'));
    assert.deepEqual(cardTitles(sel.teams[0]), ['green: Good to go']);
  });
  it('a lock set after sending wins over the sent place', () => {
    const sel = sentRun((st) => { st.locks = { 'gus-hollins': { team: 0, slot: 'pos:12' } }; }).selection;
    assert.deepEqual([sel.changes, sel.withdrawn], [[{ team: 0, n: 12, out: 'jonny-akande', in: 'gus-hollins' }], []]);
    assert.ok(sel.spare.includes('jonny-akande'));
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, {}), '*Change to the 1st XV away at Haddon Moor*\nOut: Jonny Akande (left out)\n12. Gus Hollins, inside centre (in)');
    const bench = sentRun((st) => { st.locks = { 'mike-trelawny': { team: 0, slot: 'bench' } }; }).selection;
    assert.deepEqual(bench.changes, [{ team: 0, n: 19, out: 'fraser-kilbride', in: 'mike-trelawny' }]);
  });
  it('withdrawn lists sent players who are no longer in or maybe, including an "out" lock', () => {
    assert.deepEqual(sentRun((st) => { st.locks = { 'toby-marsh': { slot: 'out' } }; st.manual = { 'patrick-nolan': 'unclear', 'liam-corrigan': 'maybe' }; }).selection.withdrawn,
      ['toby-marsh', 'patrick-nolan']);
  });
  it('keepBenchNumbers: when the bench grows, kept players keep 16 to 18 and newcomers take the free numbers', () => {
    const sel = sentRun((st) => { st.manual = { 'jack-moorcroft': 'in' }; }).selection;
    assert.deepEqual(sel.teams[1].bench.map((b) => b.n + ':' + b.id), ['16:euan-mcallister', '17:zach-amesbury', '18:danny-kirwan', '19:jack-moorcroft', '20:gus-hollins']);
    assert.deepEqual(sel.changes, [{ team: 1, n: 19, out: '', in: 'jack-moorcroft' }, { team: 1, n: 20, out: '', in: 'gus-hollins' }]);
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, {}), '*Change to the 2nd XV v Tollmere Vale 2nds (home)*\n19. Jack Moorcroft (in)\n20. Gus Hollins (in)');
  });
  it('a sent team beyond the current settings is ignored', () => {
    const r = runSample((st) => { st.sent = clone(SENT); st.sent.teams.push({ label: '3rd XV', starters: [{ n: 1, id: 'jake-summers' }], bench: [] }); });
    assert.deepEqual([r.selection.changes, r.selection.teams.length], [[], 2]);
  });
  it('makeProject and readProject keep what was sent and the reasons', () => {
    const st = Object.assign(sampleState(), { sent: SENT, reasons: { 'tom-hadley': 'ill' } });
    const back = M.readProject(JSON.stringify(M.makeProject(st))).project;
    assert.deepEqual([back.sent, back.reasons], [SENT, { 'tom-hadley': 'ill' }]);
    assert.deepEqual(M.run(Object.assign({}, back, { manual: { 'tom-hadley': 'out' } })).selection.changes, TOM.selection.changes);
    assert.deepEqual([M.makeProject({}).sent, M.makeProject({}).reasons], [null, {}]);
    assert.equal(M.readProject(JSON.stringify({ app: 'selection-night', version: 1, sent: { teams: 'x' } })).project.sent, null);
  });
});

describe('Regressions: the smallest repair after sending (BUG 15, fixed with a moving cost)', () => {
  const SENT = M.snapshot(BASE.selection);
  const repaired = (manual) => runSample((st) => { st.sent = clone(SENT); st.manual = manual; }).selection;
  it('Ade Ogunleye out: the spare Joe Barrowman comes straight in at 6', () => {
    const sel = repaired({ 'ade-ogunleye': 'out' });
    assert.deepEqual(sel.changes, [{ team: 1, n: 6, out: 'ade-ogunleye', in: 'joe-barrowman' }]);
    assert.deepEqual(sel.teams[1].bench.map((b) => b.n + ':' + b.id), ['16:euan-mcallister', '17:zach-amesbury', '18:danny-kirwan']);
  });
  it('Jonny Akande out: Cameron Frost up to 12 and the spare Gus Hollins onto the bench; the 2nd XV untouched', () => {
    const sel = repaired({ 'jonny-akande': 'out' });
    assert.deepEqual(sel.changes, [{ team: 0, n: 12, out: 'jonny-akande', in: 'cameron-frost' }, { team: 0, n: 22, out: 'cameron-frost', in: 'gus-hollins' }]);
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, {}), '*Change to the 1st XV away at Haddon Moor*\nOut: Jonny Akande (unavailable)\n12. Cameron Frost, inside centre (up from the bench)\n22. Gus Hollins (in)');
  });
  it('James Okafor out: the spare Mike Trelawny comes in, rather than Hamish Byrne moving up from the 2nd XV', () => {
    assert.deepEqual(repaired({ 'james-okafor': 'out' }).changes, [{ team: 0, n: 4, out: 'james-okafor', in: 'mike-trelawny' }]);
  });
  it('when the bench shrinks, kept players close the gap instead of keeping high numbers', () => {
    const sentWithJack = M.snapshot(runSample((st) => { st.manual = { 'jack-moorcroft': 'in' }; }).selection);
    assert.deepEqual(sentWithJack.teams[1].bench.map((b) => b.n + ':' + b.id), ['16:euan-mcallister', '17:jack-moorcroft', '18:zach-amesbury', '19:danny-kirwan', '20:gus-hollins']);
    const sel = runSample((st) => { st.sent = clone(sentWithJack); st.manual = { 'jack-moorcroft': 'out' }; }).selection;
    assert.deepEqual(sel.teams[1].bench.map((b) => b.n + ':' + b.id), ['16:euan-mcallister', '17:danny-kirwan', '18:zach-amesbury']);
    assert.equal(M.changeMessage(sel, PLAYERS, SAMPLE.fixtures, {}), ['*Change to the 2nd XV v Tollmere Vale 2nds (home)*', 'Out: Jack Moorcroft (unavailable)',
      'Out: Gus Hollins (stood down, the bench is smaller now)', '17. Danny Kirwan (moves from 19)', 'Replacements now 3: with 4 front-row players, Law 3.8 allows a squad of 18.'].join('\n'));
  });
});

const FIXTURE_LIST = M.readFixtureList(SAMPLE.fixtureListText);
const AHEAD = M.readAhead(SAMPLE.aheadText, { today: '2026-11-30' });

describe('Fixture list and season calendar', () => {
  it('the SAMPLE block carries the new files', () => {
    const n = (x) => x.replace(/\r\n/g, '\n');
    assert.equal(n(SAMPLE.fixtureListText), n(readSample('fixtures.csv')));
    assert.equal(n(SAMPLE.aheadText), n(readSample('availability-ahead.csv')));
  });
  it('readFixtureList reads the sample: 12 fixtures sorted, H/A as home/away, kick-off times', () => {
    const f = FIXTURE_LIST.fixtures;
    assert.deepEqual([f.length, FIXTURE_LIST.problems], [12, []]);
    assert.deepEqual(f.map((x) => x.date), [...f.map((x) => x.date)].sort());
    assert.deepEqual(f[2], { date: '2026-12-05', team: '1st XV', opponent: 'Haddon Moor', home: 'away', ko: '14:30', meet: '', venue: 'Haddon Moor RFC, Moor Lane', competition: 'League' });
    assert.deepEqual(f.filter((x) => x.date === '2026-12-19').map((x) => [x.team, x.home, x.competition]), [['1st XV', 'away', 'Cup'], ['2nd XV', 'home', 'League']]);
    assert.deepEqual([f[10].date, f[11].team], ['2027-01-16', '2nd XV']);
  });
  it('readFixtureList normalises times, reads other headers and reports bad rows', () => {
    const r = M.readFixtureList('Date,Team,Opponent,H/A,KO\n31/02/2026,1st XV,Nowhere,H,2.30pm\n05/12/2026,,Haddon Moor,Away,2pm\n,,,\n5 Dec,1st XV,Somewhere,home,14:30\n', { year: 2026 });
    assert.deepEqual(r.problems, [{ row: 2, text: 'Row 2: could not read the date "31/02/2026".' }]);
    assert.deepEqual(r.fixtures.map((x) => [x.date, x.team, x.opponent, x.home, x.ko]), [['2026-12-05', '', 'Haddon Moor', 'away', '14:00'], ['2026-12-05', '1st XV', 'Somewhere', 'home', '14:30']]);
    assert.deepEqual(M.readFixtureList('Date,Opponent,Home,Kick off,Meet,Ground,Comp\n2026-12-05,Haddon Moor,a,1430,12.45pm,Moor Lane,Cup\n').fixtures,
      [{ date: '2026-12-05', team: '', opponent: 'Haddon Moor', home: 'away', ko: '14:30', meet: '12:45', venue: 'Moor Lane', competition: 'Cup' }]);
    const need = [{ row: 1, text: 'A fixture list needs a Date column and an Opponent (or Team) column.' }];
    for (const bad of ['Team,Opponent\n1st XV,X\n', 'Date,Venue\n05/12/2026,X\n', '']) assert.deepEqual(M.readFixtureList(bad), { fixtures: [], problems: need }, JSON.stringify(bad));
    assert.equal(M.readFixtureList('Date,Team\n05/12/2026,1st XV\n').fixtures.length, 1, 'a Team column is enough');
  });
  it('fixtureFor matches the exact team label, then 1sts/2nds words, then a single fixture with no team', () => {
    const teams = M.defaultSettings().teams;
    assert.equal(M.fixtureFor(FIXTURE_LIST.fixtures, '2026-12-12', '2nd XV', 1, teams).opponent, 'Brayfield 2nds');
    assert.equal(M.fixtureFor(FIXTURE_LIST.fixtures, '2026-12-26', '1st XV', 0, teams), null);
    const words = [{ date: '2026-12-12', team: '1sts', opponent: 'A' }, { date: '2026-12-12', team: 'Seconds', opponent: 'B' }];
    assert.deepEqual([0, 1, 2].map((i) => (M.fixtureFor(words, '2026-12-12', ['1st XV', '2nd XV', '3rd XV'][i], i, teams) || {}).opponent || null), ['A', 'B', null]);
    const solo = [{ date: '2026-12-12', team: '', opponent: 'Solo' }];
    assert.deepEqual([M.fixtureFor(solo, '2026-12-12', '1st XV', 0, teams).opponent, M.fixtureFor(solo, '2026-12-12', '2nd XV', 1, teams)], ['Solo', null]);
    assert.equal(M.fixtureFor(solo.concat([{ date: '2026-12-12', team: '', opponent: 'Two' }]), '2026-12-12', '1st XV', 0, teams), null);
    assert.equal(M.fixtureFor(null, '2026-12-12', '1st XV', 0, teams), null);
  });
  it('seasonEvents: the meet time, or kick-off less 75 minutes at home and 120 away; team filter; alarm', () => {
    const ev = M.seasonEvents(FIXTURE_LIST.fixtures);
    assert.deepEqual(ev.slice(0, 2).map((e) => [e.title, e.start, e.end, e.description, e.alarm]), [
      ['1st XV v Ashby Quay (home)', 795, 990, 'League. Kick-off 14:30. Meet 13:15', 0], ['2nd XV away at Stoke Ferris 2nds', 720, 960, 'League. Kick-off 14:00. Meet 12:00', 0]]);
    const own = M.seasonEvents([{ date: '2026-12-05', team: '1st XV', opponent: 'Haddon Moor', home: 'away', ko: '14:30', meet: '11:45', venue: 'Moor Lane', competition: 'League' },
      { date: '2026-12-05', team: '2nd XV', opponent: 'T', home: 'home', ko: '14:00' }, { date: '2026-12-06', team: '', opponent: 'X' }], { club: 'Corvid Park RFC', alarm: 90, meetHome: 60, meetAway: 150 });
    assert.deepEqual(own.map((e) => [e.title, e.start, e.end, e.description, e.alarm]), [['Corvid Park RFC 1st XV away at Haddon Moor', 705, 990, 'League. Kick-off 14:30. Meet 11:45', 90],
      ['Corvid Park RFC 2nd XV v T (home)', 780, 960, 'Kick-off 14:00. Meet 13:00', 90], ['Corvid Park RFC Match v X', -1, -1, '', 90]]);
    assert.deepEqual(M.seasonEvents(FIXTURE_LIST.fixtures, { team: '2nd xv' }).length, 6);
    assert.deepEqual(M.seasonEvents(null), []);
  });
  it('seasonEvents through makeICS: 12 events, alarms only when asked, every line within 75 octets', () => {
    const ics = M.makeICS(M.seasonEvents(FIXTURE_LIST.fixtures, { club: 'Corvid Park RFC', alarm: 60 }), '20261201T090000Z');
    const lines = ics.split('\r\n');
    assert.equal(lines.filter((l) => l === 'BEGIN:VEVENT').length, 12);
    assert.equal(lines.filter((l) => l === 'TRIGGER:-PT60M').length, 12);
    for (const l of ['DTSTART;TZID=Europe/London:20261017T131500', 'DTEND;TZID=Europe/London:20261017T163000', 'SUMMARY:Corvid Park RFC 1st XV v Ashby Quay (home)',
      'DESCRIPTION:League. Kick-off 14:30. Meet 13:15', 'LOCATION:Corvid Park\\, pitch 1', 'DTSTART;TZID=Europe/London:20270116T121500']) assert.ok(lines.includes(l), l);
    assert.ok(lines.every((l) => Buffer.byteLength(l) <= 75));
    assert.ok(!M.makeICS(M.seasonEvents(FIXTURE_LIST.fixtures.slice(0, 1))).includes('BEGIN:VALARM'));
  });
});

describe('The weeks ahead: readAhead, aheadWeeks and shoutMessage', () => {
  it('readAhead on the sample: 4 dates, the year rolling over, 57 people', () => {
    assert.deepEqual(AHEAD.weeks.map((w) => w.date), ['2026-12-12', '2026-12-19', '2027-01-09', '2027-01-16']);
    assert.equal(AHEAD.weeks[0].header, 'Which Saturdays can you play? [12 Dec]');
    assert.deepEqual([AHEAD.rows.length, AHEAD.problems], [57, []]);
    assert.deepEqual(AHEAD.rows[1], { name: 'Kofi Mensah', statuses: ['in', 'out', 'in', 'in'], note: 'Away for Christmas from the 18th', row: 3, when: '2026-12-02T09:07' });
    const tally = AHEAD.weeks.map((w, i) => AHEAD.rows.reduce((o, r) => { o[r.statuses[i]] = (o[r.statuses[i]] || 0) + 1; return o; }, {}));
    assert.deepEqual(tally, [{ in: 47, maybe: 4, out: 6 }, { in: 43, out: 10, maybe: 4 }, { in: 46, maybe: 6, out: 5 }, { in: 49, out: 7, maybe: 1 }]);
  });
  it('readAhead: "Sat 12 Dec" headers, a later row replaces an earlier one, blanks are none, unreadable cells unclear', () => {
    const r = M.readAhead('Timestamp,Name,Sat 12 Dec,Sat 19 Dec,Notes\n01/12/2026 10:00,Tom Hadley,Yes,No,\n02/12/2026 11:00,Kofi Mensah,,Maybe,\n' +
      '03/12/2026 12:00,Tom Hadley,No,Yes,changed\n04/12/2026,Rhys Pengelly,Dunno mate,Accepted,\n,,,,\n05/12/2026,,Yes,Yes,\n', { today: '2026-11-30' });
    assert.deepEqual(r.weeks, [{ header: 'Sat 12 Dec', date: '2026-12-12' }, { header: 'Sat 19 Dec', date: '2026-12-19' }]);
    assert.deepEqual(r.rows, [{ name: 'Tom Hadley', statuses: ['out', 'in'], note: 'changed', row: 4, when: '2026-12-03T12:00' },
      { name: 'Kofi Mensah', statuses: ['none', 'maybe'], note: '', row: 3, when: '2026-12-02T11:00' }, { name: 'Rhys Pengelly', statuses: ['unclear', 'in'], note: '', row: 5, when: '2026-12-04T00:00' }]);
    assert.deepEqual(r.problems, [{ row: 5, text: 'Could not tell what "Dunno mate" means for Rhys Pengelly on Sat 12 Dec.' }, { row: 7, text: 'Row 7 has no name, so it was skipped.' }]);
    assert.deepEqual(M.readAhead('Name,12/12/2026,2026-12-19\nTom,Yes,No\n').weeks.map((w) => w.date), ['2026-12-12', '2026-12-19']);
    assert.deepEqual(M.readAhead('First name,Surname,Sat 12 Dec\nTom,Hadley,Yes\n', { year: 2026 }).rows[0].name, 'Tom');
  });
  it('readAhead reports files with no date column or no name column', () => {
    assert.deepEqual(M.readAhead('Name,Comments\nTom,hi\n').problems[0].text, 'No column in this file names a date (for example "Sat 12 Dec" or "Which Saturdays can you play? [12 Dec]").');
    for (const bad of ['Foo,Bar\n1,2\n', '']) assert.deepEqual(M.readAhead(bad), { weeks: [], rows: [], problems: [{ row: 1, text: 'Could not find a name column in this file.' }] });
  });

  const AW = M.aheadWeeks(PLAYERS, AHEAD, M.defaultSettings(), { history: HISTORY, fixtureList: FIXTURE_LIST.fixtures });
  const brief = (w) => [w.date, w.verdict, w.counts, w.frIn, w.frMaybe, w.expected, w.playersShort, w.frShort, w.teams.map((t) => t.named + '/' + t.asked)];
  it('aheadWeeks on the sample: 12 Dec tight, 19 Dec short, 9 and 16 Jan ok', () => {
    assert.deepEqual([AW.replied, AW.unmatched], [57, []]);
    assert.deepEqual(AW.weeks.map(brief), [
      ['2026-12-12', 'tight', { in: 47, out: 6, maybe: 4, unclear: 0, none: 3 }, 10, 1, 49, 0, 1, ['23/23', '18/20']],
      ['2026-12-19', 'short', { in: 43, out: 10, maybe: 4, unclear: 0, none: 3 }, 4, 1, 45, 0, 7, ['18/23', '17/20']],
      ['2027-01-09', 'ok', { in: 46, out: 5, maybe: 6, unclear: 0, none: 3 }, 12, 0, 48, 0, 0, ['23/23', '20/20']],
      ['2027-01-16', 'ok', { in: 49, out: 7, maybe: 1, unclear: 0, none: 3 }, 12, 0, 51, 0, 0, ['23/23', '20/20']]]);
    assert.deepEqual(AW.weeks.map((w) => w.text), ['2nd XV: 18 named of 20', '1st XV: 18 named of 23; 2nd XV: no trained front row, short of starters', 'Every team can be named in full', 'Every team can be named in full']);
    assert.deepEqual(AW.weeks[1].teams[1].red, ['Short of starters', 'No contested scrums', 'Front-row numbers (Law 3.8)', 'Front-row replacements']);
    assert.deepEqual([AW.weeks[0].placesWanted, AW.weeks[0].frWanted], [43, 11]);
    assert.deepEqual(AW.weeks[0].fixtures.map((f) => f.opponent), ['Brayfield', 'Brayfield 2nds']);
  });
  it('expected = replies in plus the usual turn-out of those who have not replied', () => {
    const ss = M.seasonStats(HISTORY, PLAYERS);
    const none = PLAYERS.filter((p) => !AHEAD.rows.some((r) => M.matchName(r.name, PLAYERS).id === p.id)).map((p) => p.id);
    assert.deepEqual(none, ['jack-moorcroft', 'connor-blythe', 'jake-summers']);
    const back = Math.round(none.reduce((sum, id) => { const s = ss.players.find((x) => x.id === id); return sum + (s.picked + s.availNotPicked) / ss.weekends; }, 0));
    AW.weeks.forEach((w) => assert.equal(w.expected, w.counts.in + back, w.date));
  });
  it('injured players are out until their return date; with no date, their own "in" counts', () => {
    assert.deepEqual(AHEAD.rows.find((r) => r.name === 'Harvey Linden').statuses, ['out', 'out', 'in', 'in'], 'he says he is back in January');
    assert.deepEqual(AW.weeks.map((w) => w.frIn), [10, 4, 12, 12], 'no return date on the squad list: his "in" for January counts');
    const until = (d) => M.readSquad(SAMPLE.squadText.replace('Injured (calf)', 'Injured until ' + d)).players;
    assert.equal(until('12/01/2027').find((p) => p.id === 'harvey-linden').injuredUntil, '2027-01-12');
    assert.deepEqual(M.aheadWeeks(until('12/01/2027'), AHEAD, M.defaultSettings(), { history: HISTORY }).weeks.map((w) => w.frIn), [10, 4, 11, 12], 'the return date wins over his "in" for 9 Jan');
    const maybe = M.readAhead(SAMPLE.aheadText.replace('Harvey Linden,No,No,Yes,Yes', 'Harvey Linden,No,No,Maybe,Maybe'), { today: '2026-11-30' });
    assert.deepEqual(M.aheadWeeks(PLAYERS, maybe, M.defaultSettings(), { history: HISTORY }).weeks.map((w) => [w.frIn, w.frMaybe]), [[10, 1], [4, 1], [11, 0], [11, 0]], 'only an "in" lifts the injury');
  });
  it('aheadWeeks lists names it cannot match and skips ignored ones', () => {
    const ah = M.readAhead(SAMPLE.aheadText + '01/12/2026 08:00:00,Zebedee Quux,Yes,Yes,Yes,Yes,\n01/12/2026 08:00:00,Spam Bot,Yes,Yes,Yes,Yes,\n', { today: '2026-11-30' });
    const aw = M.aheadWeeks(PLAYERS, ah, M.defaultSettings(), { history: HISTORY, matchFixes: { 'spam bot': '__ignore' } });
    assert.deepEqual([aw.unmatched, aw.replied], [[{ name: 'Zebedee Quux', method: 'no player of that name', candidates: [] }], 57]);
    assert.deepEqual(aw.weeks[0].fixtures, [null, null], 'no fixture list given');
    assert.deepEqual(M.aheadWeeks(PLAYERS, { weeks: [], rows: [] }, M.defaultSettings(), {}), { weeks: [], unmatched: [], replied: 0 });
  });
  it('shoutMessage asks for what is missing and names who has not answered', () => {
    const settings = M.defaultSettings();
    assert.equal(M.shoutMessage(AW.weeks[0], settings, PLAYERS, AHEAD), '*Sat 12 Dec: 1st XV v Brayfield (home), 2nd XV away at Brayfield 2nds*\n' +
      'We need 1 more front-row player to name every team in full. Can anyone else make it?\nNot heard from: @Jack, @Connor, @Jake');
    assert.match(M.shoutMessage(AW.weeks[1], settings, PLAYERS, AHEAD), /^We need 7 more front-row players to name every team in full\./m);
    assert.equal(M.shoutMessage(AW.weeks[2], settings, PLAYERS, AHEAD).split('\n')[1], 'Looking good so far. Please keep your answers up to date.');
    assert.equal(M.shoutMessage(Object.assign({}, AW.weeks[0], { playersShort: 3 }), settings, PLAYERS, AHEAD).split('\n')[1],
      'We need 3 more players and 1 more front-row player to name every team in full. Can anyone else make it?');
    assert.equal(M.shoutMessage(Object.assign({}, AW.weeks[0], { fixtures: [null, null] }), settings, PLAYERS, { rows: [] }),
      '*Sat 12 Dec*\nWe need 1 more front-row player to name every team in full. Can anyone else make it?', 'more than 15 not heard from: no list');
  });
  it('makeProject and readProject keep the fixture list and the weeks-ahead file', () => {
    const back = M.readProject(JSON.stringify(M.makeProject({ fixtureListText: SAMPLE.fixtureListText, aheadText: SAMPLE.aheadText }))).project;
    assert.deepEqual([back.fixtureListText, back.aheadText], [SAMPLE.fixtureListText, SAMPLE.aheadText]);
    assert.deepEqual([M.makeProject({}).fixtureListText, M.readProject(JSON.stringify({ app: 'selection-night', version: 1, aheadText: 5 })).project.aheadText], ['', '']);
  });
});

describe('Regressions: "next best" points and dates without a year (BUG 16 and 17, fixed in the model)', () => {
  it('BUG 16: after a repair the next best is scored with the same stay and moving parts', () => {
    const tom = runSample((st) => { st.sent = M.snapshot(BASE.selection); st.manual = { 'tom-hadley': 'out' }; }).selection;
    assert.equal(tom.teams[0].starters[0].reason, 'first-choice position, usual team, moved since the team was sent; next best Sione Vake (106 to 116)');
    for (const sel of [tom, BASE.selection]) for (const t of sel.teams) for (const s of t.starters) if (s.nextBest) assert.ok(s.nextBest.total <= s.parts.total, t.label + ' ' + s.n);
  });
  it('BUG 17: a form read on 28 Dec about 2 and 9 Jan means next January', () => {
    const late = 'Name,Sat 2 Jan,Sat 9 Jan\nTom Hadley,Yes,No\n';
    assert.deepEqual(M.readAhead(late, { today: '2026-12-28' }).weeks.map((w) => w.date), ['2027-01-02', '2027-01-09']);
    assert.deepEqual(M.readAhead(late).weeks.map((w) => w.date), ['2026-01-02', '2026-01-09'], 'with no today the year defaults to 2026');
    assert.deepEqual(M.readFixtureList('Date,Opponent\n2 Jan,X\n12 Dec,Y\n12/12/2025,Z\n', { today: '2026-12-28' }).fixtures.map((f) => f.date), ['2025-12-12', '2026-12-12', '2027-01-02']);
    assert.deepEqual(M.readFixtureList('Date,Opponent\n2 Jan,X\n').problems, [{ row: 2, text: 'Row 2: could not read the date "2 Jan".' }], 'no year and no today');
  });
});

describe('dateNear: dates written without a year', () => {
  const cases = [
    ['2 Jan', '2026-12-28', 'future', '2027-01-02'], ['9 Jan', '2026-12-28', 'future', '2027-01-09'], ['2 Jan', '2026-12-28', 'none', '2027-01-02'],
    ['2 Jan', '2026-12-28', 'past', '2027-01-02'], // within the two weeks a register may run ahead
    ['1 Dec', '2027-01-05', 'past', '2026-12-01'], ['1 Dec', '2027-01-05', 'none', '2026-12-01'], ['Tue 1 Dec', '2026-12-03', 'past', '2026-12-01'],
    ['19 Jan', '2027-01-05', 'past', '2027-01-19'], ['20 Jan', '2027-01-05', 'past', '2026-01-20'], ['20 Jan', '2027-01-05', 'future', '2027-01-20'],
    ['16 Nov', '2026-12-28', 'future', '2026-11-16'], ['15 Nov', '2026-12-28', 'future', '2027-11-15'], // six weeks back is the limit
    ['30 Jun', '2026-12-28', 'none', '2026-06-30'], ['28 Jun', '2026-12-28', 'none', '2027-06-28'], ['29 Feb', '2027-01-05', 'none', '2028-02-29'],
    ['1 Dec 2025', '2026-12-28', 'future', '2025-12-01'], ['01/12/2030', '2026-12-28', 'past', '2030-12-01'], ['', '2026-12-28', 'none', ''], ['junk', '2026-12-28', 'none', ''],
    ['12 Dec', '', 'none', ''], ['12/12/2026', '', 'none', '2026-12-12']
  ];
  for (const [text, today, lean, want] of cases) {
    it(JSON.stringify(text) + ' on ' + (today || 'no date') + ' leaning ' + lean + ' -> ' + (want || "''"), () => assert.equal(M.dateNear(text, today, lean), want));
  }
});

const REGISTER = M.readTraining(SAMPLE.trainingText, { today: '2026-12-05' });
const TRAIN = M.trainingStats(PLAYERS, REGISTER, '2026-12-05');

describe('Training register: readTraining and trainingStats', () => {
  it('the SAMPLE block carries training-register.csv', () => {
    assert.equal(SAMPLE.trainingText.replace(/\r\n/g, '\n'), readSample('training-register.csv').replace(/\r\n/g, '\n'));
  });
  it('readTraining reads the wide sample: 6 sessions from 17 Nov to 3 Dec 2026, one mark per player per session', () => {
    assert.deepEqual([REGISTER.layout, REGISTER.sessions, REGISTER.marks.length, REGISTER.problems],
      ['wide', ['2026-11-17', '2026-11-19', '2026-11-24', '2026-11-26', '2026-12-01', '2026-12-03'], 57 * 6, []]);
    assert.deepEqual(REGISTER.marks.slice(0, 3), [{ name: 'Tom Hadley', date: '2026-11-17', present: true }, { name: 'Tom Hadley', date: '2026-11-19', present: false }, { name: 'Tom Hadley', date: '2026-11-24', present: false }]);
    assert.deepEqual(M.readTraining(SAMPLE.trainingText).sessions, REGISTER.sessions, 'with no today the year defaults to 2026');
    assert.deepEqual(M.readTraining('Name,Tue 1 Dec,Tue 5 Jan\nTom Hadley,Y,Y\n', { today: '2027-01-06' }).sessions, ['2026-12-01', '2027-01-05'], 'read on 6 Jan, 1 Dec is last month');
  });
  it('readTraining: ticks and crosses, blanks as absent, unreadable cells reported, nameless rows skipped', () => {
    const r = M.readTraining('Name,Tue 1 Dec,Thu 3 Dec,Notes\nTom Hadley,✓,✗,\nKofi Mensah,x,,\nRhys Pengelly,maybe,Present,\n,Y,Y,\nSam Okoro,A,N,\n', { today: '2026-12-05' });
    assert.deepEqual(r.marks.map((m) => m.name + ' ' + m.date.slice(8) + ' ' + m.present), ['Tom Hadley 01 true', 'Tom Hadley 03 false', 'Kofi Mensah 01 true', 'Kofi Mensah 03 false',
      'Rhys Pengelly 01 false', 'Rhys Pengelly 03 true', 'Sam Okoro 01 false', 'Sam Okoro 03 false']);
    assert.deepEqual(r.problems, [{ row: 4, text: 'Could not read "maybe" for Rhys Pengelly on Tue 1 Dec; counted as not there.' }, { row: 5, text: 'Row 5 has no name, so it was skipped.' }]);
  });
  it('readTraining reads a long layout: one row per player per session', () => {
    const r = M.readTraining('Date,Player,Attended\n01/12/2026,Tom Hadley,Yes\n01/12/2026,Kofi Mensah,No\n03/12/2026,Tom Hadley,\n24/11/2026,Kofi Mensah,Y\nbad,Rhys Pengelly,Y\n03/12/2026,,Y\nTue 6 Nov,Rhys Pengelly,yes\n', { today: '2026-12-05' });
    assert.deepEqual([r.layout, r.sessions], ['long', ['2026-11-06', '2026-11-24', '2026-12-01', '2026-12-03']]);
    assert.deepEqual(r.marks.map((m) => [m.name, m.date, m.present]), [['Tom Hadley', '2026-12-01', true], ['Kofi Mensah', '2026-12-01', false], ['Tom Hadley', '2026-12-03', true],
      ['Kofi Mensah', '2026-11-24', true], ['Rhys Pengelly', '2026-11-06', true]], 'a blank mark in the long layout means present');
    assert.deepEqual(r.problems.map((x) => x.text), ['Row 6: needs a name and a readable date.', 'Row 7: needs a name and a readable date.']);
    const st = M.trainingStats(PLAYERS, r, '2026-12-05');
    assert.deepEqual(['tom-hadley', 'kofi-mensah', 'rhys-pengelly'].map((id) => [st.byId[id].week, st.byId[id].recent, st.byId[id].last]), [[2, 2, '2026-12-03'], [0, 1, '2026-11-24'], [0, 0, '2026-11-06']]);
  });
  it('readTraining reports a register with no name column or no date columns', () => {
    assert.deepEqual(M.readTraining('Foo,Tue 1 Dec\nTom,Y\n'), { sessions: [], marks: [], problems: [{ row: 1, text: 'A training register needs a Name column.' }], layout: '' });
    assert.deepEqual(M.readTraining('').problems[0].text, 'A training register needs a Name column.');
    assert.deepEqual(M.readTraining('Name,Notes\nTom,hi\n').problems, [{ row: 1, text: 'No column in the register names a date (for example "Tue 1 Dec").' }]);
  });
  it('trainingStats: the week is the 7 days before the match, recent is 28 days', () => {
    assert.deepEqual([TRAIN.week, TRAIN.month, TRAIN.unmatched], [['2026-12-01', '2026-12-03'], REGISTER.sessions, []]);
    assert.deepEqual(TRAIN.byId['sam-okoro'], { week: 0, weekSessions: 2, recent: 0, recentSessions: 6, last: '' });
    assert.deepEqual(TRAIN.byId['seb-lowther'], { week: 0, weekSessions: 2, recent: 3, recentSessions: 6, last: '2026-11-24' });
    assert.deepEqual(TRAIN.byId['tom-hadley'], { week: 2, weekSessions: 2, recent: 4, recentSessions: 6, last: '2026-12-03' });
    assert.deepEqual(PLAYERS.filter((p) => TRAIN.byId[p.id].week === 0).map((p) => p.id), ['harvey-linden', 'jack-moorcroft', 'seb-lowther', 'zach-amesbury', 'alfie-reddan', 'sam-okoro',
      'ade-ogunleye', 'connor-blythe', 'stuart-gillies', 'jake-summers']);
    assert.deepEqual(M.trainingStats(PLAYERS, REGISTER).week, TRAIN.week, 'no date: the day after the last session');
    const later = M.trainingStats(PLAYERS, REGISTER, '2026-12-12');
    assert.deepEqual([later.week, later.byId['tom-hadley'].weekSessions, later.byId['tom-hadley'].recent], [[], 0, 4], 'no session in the week before 12 Dec');
  });
  it('trainingStats lists names it cannot match once, and skips ignored ones', () => {
    const r = M.readTraining('Name,Tue 1 Dec,Thu 3 Dec\nZebedee Quux,Y,Y\nSpam Bot,Y,Y\nTom Hadley,Y,\n', { today: '2026-12-05' });
    const st = M.trainingStats(PLAYERS, r, '2026-12-05', { matchFixes: { 'spam bot': '__ignore' } });
    assert.deepEqual(st.unmatched, [{ name: 'Zebedee Quux', method: 'no player of that name', candidates: [] }]);
    assert.equal(st.byId['tom-hadley'].week, 1);
  });
});

describe('Training in selection: run() with trainingText', () => {
  const withTraining = (mode) => runSample((st) => { st.trainingText = SAMPLE.trainingText; st.settings.training = mode; });
  const parts = (sel) => sel.teams.flatMap((t) => t.starters.concat(t.bench)).filter((s) => s.id && s.parts);
  it("'ignore' (the default) changes nothing and adds no training parts", () => {
    const r = withTraining('ignore');
    assert.equal(M.defaultSettings().training, 'ignore');
    assert.deepEqual(r.training.week, ['2026-12-01', '2026-12-03']);
    assert.deepEqual(r.register.problems, []);
    assert.deepEqual(r.selection.teams.map(squadIds), BASE.selection.teams.map(squadIds));
    assert.ok(parts(r.selection).every((s) => s.parts.train === undefined));
    assert.deepEqual(r.selection.spareReasons, BASE.selection.spareReasons, 'no training words in the spare reasons');
  });
  it("'prefer': +15 for training this week, -10 for not; Sam Okoro and Seb Lowther still start for the 1st XV", () => {
    const sel = withTraining('prefer').selection;
    assert.ok(parts(sel).every((s) => s.parts.train === (TRAIN.byId[s.id].week > 0 ? 15 : -10)));
    assert.equal(sel.teams[0].starters[0].reason, 'first-choice position, usual team, trained this week; next best Callum Strachan (level on 161)');
    assert.ok(squadIds(sel.teams[0]).includes('sam-okoro') && squadIds(sel.teams[0]).includes('seb-lowther'));
    assert.deepEqual(squadIds(sel.teams[0]).filter((id) => !squadIds(BASE.selection.teams[0]).includes(id)), ['liam-corrigan'], 'Alfie Reddan (no training) off the 1st XV bench');
    assert.deepEqual([sel.spareReasons['ade-ogunleye'], sel.spareReasons['jake-summers']], ['behind Seb Lowther (1st XV) and Joe Barrowman (2nd XV) at blindside flanker; did not train this week', 'no recognised position; did not train this week']);
    assert.equal(sel.spareReasons['finn-galloway'], 'behind James Okafor (1st XV) and Will Dunmore (2nd XV) at lock; arriving late (13:45)', 'he trained');
  });
  it("'require': no train, no play, unless needed, with a yellow card", () => {
    const sel = withTraining('require').selection;
    const [first, second] = sel.teams;
    assert.ok(!squadIds(first).includes('sam-okoro') && !squadIds(first).includes('seb-lowther'), 'dropped from the 1st XV');
    assert.ok(squadIds(first).every((id) => TRAIN.byId[id].week > 0), 'the whole 1st XV trained');
    assert.deepEqual(cardTitles(first), ['green: Good to go']);
    assert.deepEqual(parts(sel).filter((s) => s.parts.train).map((s) => [s.id, s.parts.train]), [['seb-lowther', -60], ['sam-okoro', -60], ['alfie-reddan', -60]], 'only the -60 shows; training earns nothing');
    assert.deepEqual([second.starters[5].id, second.starters[14].id], ['seb-lowther', 'sam-okoro']);
    assert.match(second.starters[5].reason, /^first-choice position, did not train this week;/);
    assert.match(second.bench.find((b) => b.id === 'alfie-reddan').reason, /; did not train this week$/);
    const card = second.checks.find((c) => c.title === 'Picked without training');
    assert.deepEqual([card.level, card.text, card.ids], ['yellow', 'Seb Lowther, Sam Okoro and Alfie Reddan have not trained this week but are needed to fill the squad.', ['seb-lowther', 'sam-okoro', 'alfie-reddan']]);
    assert.equal(sel.spareReasons['zach-amesbury'], 'behind Seb Lowther (2nd XV) at blindside flanker; did not train this week; asked for the 2nd XV');
  });
  it('a register with no session in the week before the match has no effect', () => {
    const r = runSample((st) => { st.trainingText = SAMPLE.trainingText; st.settings.training = 'require'; st.fixtures[0].date = '2026-12-12'; });
    assert.deepEqual(r.training.week, []);
    assert.ok(parts(r.selection).every((s) => s.parts.train === undefined));
  });
  it('makeProject and readProject keep trainingText', () => {
    const back = M.readProject(JSON.stringify(M.makeProject({ trainingText: SAMPLE.trainingText }))).project;
    assert.equal(back.trainingText, SAMPLE.trainingText);
    assert.deepEqual([M.makeProject({}).trainingText, M.readProject(JSON.stringify({ app: 'selection-night', version: 1, trainingText: 7 })).project.trainingText], ['', '']);
  });
});

describe('readAhead and shoutMessage, loop 4 changes', () => {
  it('readAhead keeps the newest timestamped row; with no timestamp, the later row', () => {
    const r = M.readAhead('Timestamp,Name,Sat 12 Dec\n03/12/2026 12:00,Tom Hadley,No\n01/12/2026 10:00,Tom Hadley,Yes\n02/12/2026 09:00,Kofi Mensah,Yes\n,Kofi Mensah,No\n', { today: '2026-11-30' });
    assert.deepEqual(r.rows, [{ name: 'Tom Hadley', statuses: ['out'], note: '', row: 2, when: '2026-12-03T12:00' }, { name: 'Kofi Mensah', statuses: ['out'], note: '', row: 5, when: '' }]);
  });
  const AW = M.aheadWeeks(PLAYERS, AHEAD, M.defaultSettings(), { history: HISTORY, fixtureList: FIXTURE_LIST.fixtures });
  it('shoutMessage works per week: a blank answer for that week counts as not heard from', () => {
    const ah = M.readAhead(SAMPLE.aheadText.replace('Tom Hadley,Yes,Yes,Yes,Yes', 'Tom Hadley,Yes,,Yes,Yes'), { today: '2026-11-30' });
    const aw = M.aheadWeeks(PLAYERS, ah, M.defaultSettings(), { history: HISTORY, fixtureList: FIXTURE_LIST.fixtures });
    const last = (wi) => M.shoutMessage(aw.weeks[wi], M.defaultSettings(), PLAYERS, ah).split('\n').pop();
    assert.deepEqual([last(0), last(1)], ['Not heard from: @Jack, @Connor, @Jake', 'Not heard from: @Tom, @Jack, @Connor, @Jake']);
  });
  it('shoutMessage takes the user\'s name fixes', () => {
    const ah = M.readAhead(SAMPLE.aheadText.replace('Tom Hadley,', 'Big T,'), { today: '2026-11-30' });
    assert.equal(M.shoutMessage(AW.weeks[0], M.defaultSettings(), PLAYERS, ah).split('\n').pop(), 'Not heard from: @Tom, @Jack, @Connor, @Jake');
    assert.equal(M.shoutMessage(AW.weeks[0], M.defaultSettings(), PLAYERS, ah, { 'big t': 'tom-hadley' }).split('\n').pop(), 'Not heard from: @Jack, @Connor, @Jake');
  });
  it('shoutMessage names red cards when the numbers alone are not short', () => {
    const week = Object.assign({}, AW.weeks[0], { playersShort: 0, frShort: 0, teams: [{ label: '1st XV', red: [], named: 23, asked: 23 }, { label: '2nd XV', red: ['No contested scrums', 'Short of starters'], named: 17, asked: 20 }] });
    assert.equal(M.shoutMessage(week, M.defaultSettings(), PLAYERS, AHEAD).split('\n')[1], 'We are short (2nd XV: no contested scrums, short of starters). Can anyone help?');
  });
});

describe('Regressions: "next best" leaves out front-row players held on a bench (BUG 18, fixed in the model)', () => {
  it("under 'require', Seb Lowther's next best at 6 is Ade Ogunleye, not Euan McAllister", () => {
    const sel = runSample((st) => { st.trainingText = SAMPLE.trainingText; st.settings.training = 'require'; }).selection;
    assert.equal(sel.teams[1].starters[5].reason, 'first-choice position, did not train this week; next best Ade Ogunleye (level on 76)');
    assert.ok(sel.decisions.some((d) => d.kind === 'fr-kept' && d.team === 1), 'Euan McAllister is still kept for the bench');
    for (const t of sel.teams) for (const s of t.starters) if (s.nextBest) assert.ok(s.nextBest.total <= s.parts.total, t.label + ' ' + s.n);
  });
});

describe('Timestamps: stampOrder and parseStamp', () => {
  const t = [
    ['01.12.2026 08:00', undefined, '2026-12-01T08:00'], ['03.12.2026 08.00', undefined, '2026-12-03T08:00'], ['12/1/2026 9:00 PM', 'mdy', '2026-12-01T21:00'],
    ['12/1/2026 9:00 PM', 'dmy', '2026-01-12T21:00'], ['12/3/2026 5:55 PM', 'mdy', '2026-12-03T17:55'], ['03/12/2026 12:30 a.m.', undefined, '2026-12-03T00:30'],
    ['3 Dec 2026 17:55', undefined, '2026-12-03T17:55'], ['Thu 3 Dec 2026, 7:05 pm', undefined, '2026-12-03T19:05'], ['2026-12-03T17:55:10', undefined, '2026-12-03T17:55'],
    ['2026-12-03 9.15pm', undefined, '2026-12-03T21:15'], ['03/12/2026 17:55:10', undefined, '2026-12-03T17:55'], ['03/12/2026', undefined, '2026-12-03T00:00'],
    ['junk', undefined, ''], ['', undefined, ''], [null, undefined, '']
  ];
  for (const [text, order, want] of t) it('parseStamp(' + JSON.stringify(text) + (order ? ', ' + order : '') + ') -> ' + (want || "''"), () => assert.equal(M.parseStamp(text, order), want));
  it('stampOrder: day first unless a day over 12 says otherwise', () => {
    const o = [[['01/12/2026', '02/12/2026'], 'dmy'], [['12/1/2026', '12/13/2026'], 'mdy'], [['13/12/2026', '12/13/2026'], 'dmy'], [['01.12.2026 08:00', '12.25.2026 10:00'], 'mdy'],
      [['2026-12-13', '12/1/2026'], 'dmy'], [['3 Dec 2026'], 'dmy'], [[null, '', ' '], 'dmy'], [[], 'dmy']];
    for (const [cells, want] of o) assert.equal(M.stampOrder(cells), want, JSON.stringify(cells));
  });
  it('readReplyTable picks the newest answer with dotted timestamps', () => {
    const r = M.readReplyTable('Timestamp,Name,Available?\n01.12.2026 08:00,Tom Hadley,Yes\n02.12.2026 07:59,Tom Hadley,No\n03.12.2026 09:00,Kofi Mensah,No\n03.12.2026 08:59,Kofi Mensah,Yes\n');
    assert.deepEqual(r.replies.map((x) => x.when), ['2026-12-01T08:00', '2026-12-02T07:59', '2026-12-03T09:00', '2026-12-03T08:59']);
    const av = M.buildAvailability(PLAYERS, [Object.assign(r, { label: 'Form' })]);
    assert.deepEqual([av.avail['tom-hadley'].status, av.avail['kofi-mensah'].status], ['out', 'out']);
  });
  it('readReplyTable picks the newest answer with 12-hour, month-first timestamps', () => {
    const r = M.readReplyTable('Timestamp,Name,Available?\n12/1/2026 9:00 PM,Tom Hadley,Yes\n12/1/2026 10:00 AM,Tom Hadley,No\n12/13/2026 8:00 AM,Kofi Mensah,Yes\n' +
      '12/2/2026 12:30 PM,Rhys Pengelly,No\n12/2/2026 12:30 AM,Rhys Pengelly,Yes\n');
    assert.deepEqual(r.replies.map((x) => x.when), ['2026-12-01T21:00', '2026-12-01T10:00', '2026-12-13T08:00', '2026-12-02T12:30', '2026-12-02T00:30']);
    const av = M.buildAvailability(PLAYERS, [Object.assign(r, { label: 'Form' })]);
    assert.deepEqual(['tom-hadley', 'rhys-pengelly', 'kofi-mensah'].map((id) => av.avail[id].status), ['in', 'out', 'in'], '9 PM beats 10 AM; 12:30 PM beats 12:30 AM');
  });
  it('readAhead keeps the newest answer across dotted and 12-hour timestamps', () => {
    assert.deepEqual(M.readAhead('Timestamp,Name,Sat 12 Dec\n12/1/2026 9:00 PM,Tom Hadley,Yes\n12/1/2026 10:00 AM,Tom Hadley,No\n12/13/2026 8:00 AM,Kofi Mensah,Yes\n', { today: '2026-11-30' }).rows
      .map((x) => [x.name, x.statuses[0], x.when]), [['Tom Hadley', 'in', '2026-12-01T21:00'], ['Kofi Mensah', 'in', '2026-12-13T08:00']]);
    assert.deepEqual(M.readAhead('Timestamp,Name,Sat 12 Dec\n02.12.2026 07:59,Tom Hadley,No\n01.12.2026 08:00,Tom Hadley,Yes\n', { today: '2026-11-30' }).rows
      .map((x) => [x.statuses[0], x.row]), [['out', 2]], 'the earlier-stamped row further down does not win');
  });
});

describe('Saved fixes, the name cache and the long register (loops 5 and 6)', () => {
  it('matchName ignores a saved fix that points to a player no longer in the squad', () => {
    assert.deepEqual(M.matchName('Big T', PLAYERS, { 'big t': 'gone-player' }), { id: '', method: 'no player of that name', candidates: [] });
    assert.deepEqual(M.matchName('Tom', PLAYERS, { tom: 'removed-guy' }).candidates, ['tom-hadley', 'tom-seddon']);
    assert.equal(M.matchName('+44 7700 123456', PLAYERS, { '44 7700 123456': 'gone' }).method, 'unknown number');
    assert.equal(M.matchName('Big T', PLAYERS, { 'big t': '__ignore' }).id, '__ignore', '"ignore" still counts');
    assert.equal(M.matchName('Ash', PLAYERS, { ash: 'gone-too' }).id, 'will-ashworth', 'falls back to the usual matching');
  });
  it('run() with a training register and stale fixes does not throw', () => {
    const r = runSample((st) => { st.settings.training = 'require'; st.trainingText = SAMPLE.trainingText.replace('Tom Hadley,', 'Big T,'); st.matchFixes = { 'big t': 'gone-player', ash: 'gone-too' }; });
    assert.deepEqual(r.training.unmatched.map((u) => u.name), ['Big T']);
    assert.equal(r.training.byId['tom-hadley'].week, 0);
    assert.equal(r.availability.avail['will-ashworth'].status, 'in');
    assert.ok(!squadIds(r.selection.teams[0]).includes('tom-hadley'), 'no register line for him now, so he has not trained');
  });
  it('the long register reports an unreadable mark and counts it as absent', () => {
    const r = M.readTraining('Date,Player,Attended\n01/12/2026,Tom Hadley,maybe\n01/12/2026,Kofi Mensah,absent\n01/12/2026,Rhys Pengelly,\n', { today: '2026-12-05' });
    assert.deepEqual(r.marks.map((m) => m.present), [false, false, true]);
    assert.deepEqual(r.problems, [{ row: 2, text: 'Could not read "maybe" for Tom Hadley on Tue 1 Dec; counted as not there.' }]);
  });
  it('buildAvailability with a shared cache gives the same results run after run', () => {
    const cache = Object.create(null);
    const a = runSample((st) => { st.matchCache = cache; });
    const filled = Object.keys(cache).length;
    const b = runSample((st) => { st.matchCache = cache; });
    assert.ok(filled > 50);
    assert.equal(Object.keys(cache).length, filled, 'nothing new to match the second time');
    assert.deepEqual(b.availability, a.availability);
    assert.deepEqual(a.availability.counts, BASE.availability.counts);
    assert.deepEqual(b.selection.teams.map(squadIds), BASE.selection.teams.map(squadIds));
    // The cache belongs to one squad and one set of fixes; the app starts a new one when they change.
    const stale = runSample((st) => { st.matchCache = cache; st.matchFixes = { 'tom hadley': '__ignore' }; });
    assert.equal(stale.availability.avail['tom-hadley'].status, 'in', 'a reused cache keeps the old match');
  });
  it('run() on a 2,000-player squad with a 5,000-line chat, a third of it from 100 unknown senders, takes a few seconds', () => {
    const pos = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Flanker', 'Number 8', 'Scrum-half', 'Fly-half', 'Centre', 'Wing', 'Full-back'];
    const squad = squadCsv(Array.from({ length: 2000 }, (_, i) => ['Player' + i + ' Surname' + i, pos[i % 11], i % 11 < 3 ? 'Yes' : '', 1 + (i % 5)]));
    const lines = ['[30/11/2026, 18:00:00] Captain: Availability for Saturday please lads?'];
    for (let i = 1; i < 5000; i++) {
      const d = new Date(Date.UTC(2026, 10, 30, 18, 0, 0) + i * 60000);
      const stamp = String(d.getUTCDate()).padStart(2, '0') + '/' + String(d.getUTCMonth() + 1).padStart(2, '0') + '/2026, ' + String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0') + ':00';
      lines.push('[' + stamp + '] ' + (i % 3 === 0 ? 'Visitor ' + (i % 100) + ' Unknown' : 'Player' + (i % 200) + ' Surname' + (i % 200)) + ': ' + (i % 4 ? 'in' : 'out'));
    }
    const t0 = Date.now();
    const r = M.run({ settings: M.defaultSettings(), squadText: squad, sources: [{ label: 'chat', kind: 'whatsapp', text: lines.join('\n') }] });
    const ms = Date.now() - t0;
    assert.ok(ms < 5000, 'took ' + ms + ' ms');
    assert.deepEqual([r.availability.unmatched.length, new Set(r.availability.unmatched.map((u) => u.name)).size], [1666, 100]);
    assert.deepEqual(r.availability.counts, { in: 150, out: 50, maybe: 0, unclear: 0, none: 1800 });
    assert.deepEqual(r.selection.teams.map(cardTitles), [['green: Good to go'], ['green: Good to go']]);
  });
  it.todo('BUG 19: each new unknown sender still costs about 12 ms against 2,000 players (500 senders take about 6 s); the model now uses boundedDistance, which did not change that time much');
});

describe('Regressions: hour-only timestamps (BUG 20, fixed in the model)', () => {
  it('"3/12/26 9am" reads as 09:00', () => {
    assert.deepEqual(['3/12/26 9am', '3/12/26 9 a.m.', '3/12/26 12pm', '3/12/26 at 9'].map((x) => M.parseStamp(x)), ['2026-12-03T09:00', '2026-12-03T09:00', '2026-12-03T12:00', '2026-12-03T00:00']);
  });
});

// A second club's squad list and chat (tests/data/harrowgate), with their own wording.
const HARROW_DIR = path.join(__dirname, 'data', 'harrowgate');
const HARROW_SQUAD = fs.readFileSync(path.join(HARROW_DIR, 'harrowgate-squad.csv'), 'utf8');
const HARROW_CHAT = fs.readFileSync(path.join(HARROW_DIR, 'WhatsApp Chat with Harrowgate Vale Seniors.txt'), 'utf8');
const harrowRun = (settings) => M.run({ settings: Object.assign(M.defaultSettings(), settings || {}), squadText: HARROW_SQUAD,
  sources: [{ label: 'WhatsApp', kind: 'whatsapp', text: HARROW_CHAT }], fixtures: [{ date: '2026-12-05' }, { date: '2026-12-05' }] });

describe('Loop 7: squad headers, replies, benches and hand-set conditions', () => {
  it('reads a squad with other header words: Player name, Known as, Plays, Scrum trained?, Grade (1-5), Normally plays for, C / VC', () => {
    const r = M.readSquad(HARROW_SQUAD);
    assert.deepEqual([r.players.length, r.columns.headerRow, r.ignored], [40, 2, ['Shirt']]);
    assert.deepEqual(r.columns.map, { name: 1, positions: 3, fr: 4, rating: 5, team: 6, aliases: 2, phone: 7, role: 8, kicker: 9, status: 10 });
    const g = (n) => r.players.find((p) => p.name === n);
    assert.deepEqual([g('Gareth Pryce').aliases, g('Gareth Pryce').role, g('Gareth Pryce').fr, g('Gareth Pryce').rating, g('Gareth Pryce').team], [['Gaz'], 'C', true, 4, '1s']);
    assert.deepEqual([g('Rhodri Lloyd').role, g('Rhys Beynon').kicker, g('Jordan Pike').positions.map((x) => x.n), g('Jordan Pike').frFlag], ['VC', true, [6, 7, 8, 2], true]);
    assert.deepEqual([g('Tyler Banks').fr, g('Adam Kerr').injured, g('Adam Kerr').injuredUntil], [false, true, '2026-12-20']);
    assert.deepEqual(r.problems.map((x) => x.row), [41, 42, 41, 42], 'Tyler Banks (prop, not trained) and Marco Rossi ("Utility forward")');
  });
  it('the Harrowgate chat: answers in the new forms are read', () => {
    const r = harrowRun();
    const a = r.availability.avail;
    assert.deepEqual(r.availability.counts, { in: 30, out: 6, maybe: 2, unclear: 0, none: 2 });
    assert.deepEqual(['kyle-bassett', 'scott-dyer', 'rhys-beynon', 'ben-talbot', 'steffan-watts', 'nathan-cole', 'lewis-carne'].map((id) => [a[id].status, a[id].conds]),
      [['in', { late: '14:00' }], ['in', { bench: true }], ['in', {}], ['out', {}], ['out', { injured: true }], ['in', { team: 1 }], ['in', { team: 1 }]]);
    assert.deepEqual(r.availability.unmatched.map((u) => [u.name, u.method]), [['+44 7700 900417', 'unknown number'], ['Dan Morris', 'no player of that name']]);
  });
  it('fieldAll: both Harrowgate teams start 15, Jordan Pike starts, and front-row hold-back leaves no empty place', () => {
    const sel = harrowRun().selection;
    assert.deepEqual(sel.teams.map((t) => [t.starters.filter((x) => x.id).length, t.bench.length]), [[15, 1], [15, 0]]);
    assert.equal(where({ selection: sel }, 'jordan-pike').n, 7);
    assert.ok(!sel.decisions.some((d) => d.kind === 'fr-kept'));
    assert.equal(sel.decisions[1].text, 'Named 16 rather than 22 for the 1st XV, so the 2nd XV can start 15 first: 30 players are available for 2 teams.');
    // Current behaviour: the extra place is counted for Scott Dyer (bench only), but a squad of 16
    // needs a fourth front-row player (Law 3.8), so it goes to Aled Vaughan as front-row cover and
    // Scott Dyer stays spare. See the report.
    assert.deepEqual(sel.teams[0].bench.map((b) => [b.n, b.id, b.why]), [[16, 'aled-vaughan', 'front-row cover']]);
    assert.deepEqual([sel.spare, sel.spareReasons['scott-dyer']], [['scott-dyer'], 'behind Dewi Hughes (1st XV) and Nathan Cole (2nd XV) at scrum-half; bench only, and there was no room on a bench']);
    assert.equal(where({ selection: sel }, 'lewis-carne').team, 1, 'Lewis Carne, now read as in for the 2nds, plays for them');
    for (const t of sel.teams) for (const s of t.starters) assert.notEqual(s.nextBest && s.nextBest.id, 'scott-dyer', 'a bench-only player is never the next best starter');
    const old = harrowRun({ fieldAll: false }).selection;
    assert.deepEqual(old.teams.map((t) => [t.starters.filter((x) => x.id).length, t.bench.length]), [[15, 7], [10, 0]], 'fieldAll false: the 1st XV fills its bench first');
    assert.equal(old.teams[1].checks[0].text, 'Only 10 of 15 starting places are filled. Empty: 7 openside flanker, 8 number 8, 10 fly-half, 13 outside centre, 14 right wing.');
  });
  it('fieldAll on a 32-player squad: the 1st XV bench is cut so the 2nd XV starts 15', () => {
    const POS = ['Loosehead', 'Hooker', 'Tighthead', 'Lock', 'Lock', 'Blindside', 'Openside', 'Number 8', 'Scrum-half', 'Fly-half', 'Left wing', 'Inside centre', 'Outside centre', 'Right wing', 'Full-back'];
    const rows = [];
    for (const t of ['A', 'B']) POS.forEach((pos, i) => rows.push([t + 'team P' + i + ' Smith', pos, i < 3 ? 'Yes' : '', t === 'A' ? 4 : 3]));
    rows.push(['Extra Hooker Jones', 'Hooker', 'Yes', 3], ['Extra Wing Jones', 'Wing', '', 3]);
    const pick = (fieldAll) => pickAllIn(squadCsv(rows), Object.assign(M.defaultSettings(), { fieldAll })).sel;
    const on = pick(true), off = pick(false);
    assert.equal(M.defaultSettings().fieldAll, true);
    assert.deepEqual(on.teams.map((t) => [t.starters.filter((x) => x.id).length, t.bench.length]), [[15, 2], [15, 0]]);
    assert.deepEqual(on.decisions.map((d) => d.kind), ['bench-cut', 'bench-for-starters']);
    assert.equal(on.decisions[1].text, 'Named 17 rather than 18 for the 1st XV, so the 2nd XV can start 15 first: 32 players are available for 2 teams.');
    assert.deepEqual(off.teams.map((t) => [t.starters.filter((x) => x.id).length, t.bench.length]), [[15, 3], [14, 0]]);
    assert.deepEqual([off.decisions.map((d) => d.kind), cardTitles(off.teams[1])[0]], [['bench-cut'], 'red: Short of starters']);
  });
  it('the sample still picks as before: plenty of players means no bench is cut', () => {
    assert.ok(!BASE.selection.decisions.some((d) => d.kind === 'bench-for-starters'));
    assert.deepEqual(BASE.availability.counts, { in: 46, out: 11, maybe: 1, unclear: 0, none: 2 });
    const tally = BASE.sources[0].replies.reduce((o, r) => { o[r.status] = (o[r.status] || 0) + 1; return o; }, {});
    assert.deepEqual(tally, { in: 47, out: 9, maybe: 2 }, 'the 58 chat replies read as before, with no unclear');
  });
  it('planBenches with no front-row players at all', () => {
    const p = M.planBenches(U15, M.defaultSettings(), 0);
    assert.deepEqual([p.bench, p.frCap], [[8, 5], [0, 0]]);
    assert.equal(p.decisions[0].text, 'No front-row players are available, which is not enough for every team to put out a trained front row of three, so the higher teams take them first. Scrums for the 1st XV and the 2nd XV would be uncontested unless more front-row players reply.');
  });
  it('a sent player who now says maybe keeps their place', () => {
    const sent = M.snapshot(BASE.selection);
    const sel = runSample((st) => { st.sent = clone(sent); st.manual = { 'sam-okoro': 'maybe' }; }).selection;
    assert.deepEqual([sel.changes, sel.withdrawn], [[], []]);
    assert.deepEqual(sel.teams[0].starters[10].parts, { fit: 100, ability: 48, fair: 0, pull: 10, maybe: -35, late: 0, total: 153, stay: 30 });
    assert.deepEqual(cardTitles(sel.teams[0]), ['yellow: Maybes picked']);
    assert.equal(runSample((st) => { st.manual = { 'sam-okoro': 'maybe' }; }).selection.spare.includes('sam-okoro'), true, 'not sent: a maybe waits under "short"');
    assert.equal(runSample((st) => { st.sent = clone(sent); st.manual = { 'sam-okoro': 'maybe' }; st.settings.maybes = 'never'; }).selection.changes[0].out, 'sam-okoro', '"never" still drops him');
  });
  it('"next best" never names a bench-only player for a starting place', () => {
    for (const t of BASE.selection.teams) for (const s of t.starters) if (s.nextBest) assert.ok(!BASE.availability.avail[s.nextBest.id].conds.bench, t.label + ' ' + s.n);
    assert.equal(BASE.selection.teams[1].starters[11].reason, 'first-choice position, +14 for games missed, usual team', 'Gus Hollins (bench only) is no longer named');
  });
  it('manualConds: bench only, one team only, late, and null or false to clear', () => {
    const av = M.buildAvailability(PLAYERS, [{ label: 'x', kind: 'list', replies: [{ sender: 'Gus Hollins', status: 'in', conds: { bench: true, late: '14:00' } }] }],
      { manual: { 'tom-hadley': 'in' }, manualConds: { 'tom-hadley': { bench: true }, 'gus-hollins': { bench: false }, nobody: { bench: true } } });
    assert.deepEqual([av.avail['tom-hadley'].conds, av.avail['gus-hollins'].conds], [{ bench: true }, { late: '14:00' }]);
    const conds = { 'tom-hadley': { bench: true }, 'kofi-mensah': { team: 1 }, 'finn-galloway': { late: null }, 'gus-hollins': { bench: null }, 'george-tranter': { team: null }, 'josh-ellery': { late: '14:45' } };
    const r = runSample((st) => { st.manualConds = conds; });
    const a = r.availability.avail;
    assert.deepEqual(Object.keys(conds).map((id) => a[id].conds), [{ bench: true }, { team: 1 }, {}, {}, {}, { late: '14:45' }]);
    assert.deepEqual(Object.keys(conds).map((id) => { const w = where(r, id); return w === 'spare' ? w : w.team + (w.start ? ':' : ':bench:') + w.n; }),
      ['0:bench:17', '1:3', '0:bench:19', 'spare', '1:1', '0:bench:20']);
    const back = M.readProject(JSON.stringify(M.makeProject({ manualConds: conds }))).project;
    assert.deepEqual(back.manualConds, conds);
    assert.deepEqual([M.makeProject({}).manualConds, M.readProject(JSON.stringify({ app: 'selection-night', version: 1 })).project.manualConds], [{}, {}]);
  });
});

describe('Regressions: narrower negation, "for the 2s", and sent players in the front-row plan (BUG 21 and 22, fixed in the model)', () => {
  it('BUG 21: Lewis Carne is in for the 2nds, and "for the 2s" is as firm as "for the 2nds"', () => {
    const st = (x) => M.classifyText(x, { format: 'union15' });
    assert.deepEqual([st('Can only do the 2nds this week, not played for a month').status, st('Can only do the 2nds this week, not played for a month').conds], ['in', { team: 1 }]);
    assert.deepEqual([st('in for the 2s').conds, st('in for the 2nds').conds, st('in for the 1s').conds], [{ team: 1 }, { team: 1 }, { team: 0 }]);
    assert.deepEqual(['not played much but in', 'not available', 'definitely not', "in. Actually can't now"].map((x) => st(x).status), ['in', 'out', 'out', 'out']);
  });
  it('BUG 22: a sent front-row player who now says maybe stays, and the front-row plan counts him', () => {
    const sent = M.snapshot(BASE.selection);
    const sel = runSample((st) => { st.sent = clone(sent); st.manual = { 'dan-whitcombe': 'maybe' }; }).selection;
    assert.deepEqual(sel.changes, []);
    assert.equal(where({ selection: sel }, 'dan-whitcombe').n, 3);
    assert.match(sel.decisions[0].text, /^Only 10 front-row players are available/);
  });
});
