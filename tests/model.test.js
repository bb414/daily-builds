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
  it('marks Harvey Linden injured and flags Jake Summers as having no position', () => {
    const h = BY_ID['harvey-linden'];
    assert.equal(h.injured, true);
    assert.equal(h.injuredUntil, '');
    assert.equal(h.statusText, 'Injured (calf)');
    assert.deepEqual(h.positions, [{ n: 3, rank: 0 }]);
    const j = BY_ID['jake-summers'];
    assert.deepEqual([j.positions, j.fr, j.rating, j.ratingGiven, j.team], [[], false, 3, false, '']);
    assert.deepEqual(SQUAD.problems, [{ row: 61, text: 'Jake Summers has no position the app recognised, so they will only be picked to fill a gap.' }]);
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
    assert.deepEqual(r.problems.map((p) => p.row), [63, 64, 65], 'Jake Summers "?", the Ryan Tolley duplicate and TOTAL');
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
    ["Harvey's out, calf still bad", 'out', {}, 'harvey'], ['Gus is in', 'in', {}, 'gus'], ["Dave's out", 'out', {}, 'dave'],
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
    assert.equal(first.starters[0].reason, 'first-choice position, usual team; next best Callum Strachan, level on 146');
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
      'gus-hollins': 'behind Jonny Akande (1st XV) and Ryan Tolley (2nd XV) at inside centre; bench only, and the benches were full',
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
    assert.deepEqual(ts.map((t) => t.benchSize), [3, 0, 0]);
    assert.match(r.selection.decisions[0].text, /named 18 rather than 23 for the 1st XV, named 15 rather than 20 for the 2nd XV and named 15 rather than 18 for the 3rd XV/);
    const all = ts.flatMap(squadIds);
    assert.equal(new Set(all).size, all.length);
    assert.deepEqual(cardTitles(ts[0]), ['yellow: Bench not full']);
    // Current behaviour: George Tranter said "In for 2nds" (a firm team choice), was not
    // needed there and sits spare, so the 3rd XV has no tighthead. See the report.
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
    // hungarian expects at least one row and no more rows than columns (pickTeams always pads).
    assert.throws(() => M.hungarian([]), TypeError);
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
});

describe('Still open (current behaviour pinned; the todo states the expected behaviour)', () => {
  const LONG = { date: '2026-12-05', title: 'x'.repeat(200), alarm: 60 };
  it('BUG 11 current: the UID and the alarm DESCRIPTION lines are not folded', () => {
    const long = M.makeICS([LONG]).split('\r\n').filter((l) => Buffer.byteLength(l) > 75).map((l) => l.split(':')[0]);
    assert.deepEqual(long, ['UID', 'DESCRIPTION']);
  });
  it.todo('BUG 11 expected: every line of the calendar is at most 75 octets', () => {
    assert.ok(M.makeICS([LONG]).split('\r\n').every((l) => Buffer.byteLength(l) <= 75));
  });
});
