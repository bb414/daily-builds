// Tests for the browser app's model (src/model.js), run with: node --test tests/
// Node's built-in test runner; no packages needed.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const FH = require('../src/model.js');

const ROOT = path.join(__dirname, '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const sample = () => FH.loadProject(read('data/sample-project.json'));
const EM_DASH = '\u2014';

test('reads quoted, semicolon, tab and BOM files', () => {
  const p = FH.parseDelimited('\uFEFFTeam;Members\r\n"Kestrel; and co";"A, B"\r\n\r\nNorth;C\r\n');
  assert.equal(p.delimiter, ';');
  assert.equal(p.bom, true);
  assert.deepEqual(p.rows[1], ['Kestrel; and co', 'A, B']);
  const t = FH.parseDelimited('a\tb\n"multi\nline"\tx\n');
  assert.equal(t.delimiter, '\t');
  assert.equal(t.rows[1][0], 'multi\nline');
  assert.equal(t.lines[1], 2);
});

test('reads clock times and timing notes the way people write them', () => {
  assert.equal(FH.parseClock('9.30am'), 570);
  assert.equal(FH.parseClock('14:00'), 840);
  assert.equal(FH.parseClock('2pm'), 840);
  assert.equal(FH.parseClock('noon'), 720);
  assert.equal(FH.parseClock('3'), 900, 'a bare 3 on a competition day means 3pm');
  assert.equal(FH.parseClock('25:00'), null);
  const cases = {
    'not before 14:00': [840, 1440],
    'must leave by 4pm (train)': [0, 960],
    '10:00-13:00': [600, 780],
    'Two of us have a seminar until 2pm, so not before 14:00 please': [840, 1440],
    'lecture till 11': [660, 1440],
    'not available after 3pm': [0, 900],
    'morning only': [0, 750],
    'None': [0, 1440]
  };
  for (const [text, [from, until]] of Object.entries(cases)) {
    const w = FH.parseWindow(text);
    assert.ok(w.ok, text);
    assert.deepEqual([w.from, w.until], [from, until], text);
  }
  assert.equal(FH.parseWindow('only if we can go early').ok, false);
});

test('reads UK, ISO and US-style timestamps for picking the latest sign-up', () => {
  assert.ok(FH.parseStamp('28/11/2026 14:03:11') > FH.parseStamp('28/11/2026 09:00'));
  assert.equal(FH.parseStamp('2026-11-28T14:03:11'), FH.parseStamp('28/11/2026 14:03:11'));
  assert.equal(FH.parseStamp('11/28/2026 2:03:11 PM'), FH.parseStamp('28/11/2026 14:03:11'));
  assert.equal(FH.parseDate('5 December 2026'), '2026-12-05');
  assert.equal(FH.parseDate('05/12/2026'), '2026-12-05');
  assert.equal(FH.longDate('2026-12-05'), 'Saturday 5 December 2026');
});

test('imports the Google Forms sample, keeping the latest of a repeated sign-up', () => {
  const r = FH.importTeams(read('data/winter-case-challenge-teams.csv'));
  assert.equal(r.teams.length, 18);
  assert.equal(r.layout, 'team-per-row');
  const copper = r.teams.find((t) => t.name === 'Copperleaf');
  assert.ok(copper.members.length >= 3, 'the later, complete submission is kept');
  assert.ok(r.issues.some((i) => /Copperleaf signed up 2 times/.test(i.message)));
  const tide = r.teams.find((t) => t.name === 'Tidewater');
  assert.equal(tide.earliest, 840);
  const salt = r.teams.find((t) => t.name === 'Saltmarsh');
  assert.equal(salt.latest, 960);
});

test('imports a messy one-row-per-person export and says what it could not read', () => {
  const r = FH.importTeams(read('data/messy-teams-export.csv'));
  assert.equal(r.layout, 'person-per-row');
  assert.equal(r.teams.length, 6);
  assert.ok(r.issues.some((i) => i.level === 'error' && /no team name/.test(i.message)));
  // "team kestrel partners" style rows join their team rather than making a new one
  r.teams.forEach((t) => assert.ok(t.members.length >= 3, t.name));
  // Microsoft Forms puts "anonymous" in the Email column: it is not an email address
  r.teams.forEach((t) => assert.ok(!/anonymous/.test(t.email)));
});

test('imports a single members column with names and emails', () => {
  const r = FH.importTeams('Team name,Members,University\nOwls,"Ana Silva <ana@x.example>; Ben Ode (ben@x.example)",X Uni\nHawks,Cy and Di,Y Uni\n');
  assert.equal(r.teams[0].members.length, 2);
  assert.equal(r.teams[0].members[0].email, 'ana@x.example');
  assert.equal(r.teams[0].email, 'ana@x.example');
  assert.deepEqual(r.teams[1].members.map((m) => m.name), ['Cy', 'Di']);
});

test('a ticketing export: first and last names, and the team name typed four ways', () => {
  const r = FH.importTeams(read('data/ticketing-attendees-export.csv'));
  assert.equal(r.layout, 'person-per-row');
  assert.equal(r.teams.length, 6);
  r.teams.forEach((t) => {
    assert.ok(t.members.length >= 3, t.name);
    t.members.forEach((m) => assert.ok(!/Attending|Competitor/.test(m.name), 'status columns are not names'));
  });
  assert.ok(r.issues.some((i) => /spelt differently/.test(i.message)));
  assert.ok(r.issues.some((i) => /also spell it/.test(i.message)));
  assert.ok(!FH.similarTeamKey('a', 'b'), 'Team A and Team B stay apart');
});

test('a person can choose which heading holds which field', () => {
  const text = 'Crew,Where from,Person A,Person B\nOwls,X Uni,Ana Silva,Ben Ode\nHawks,Y Uni,Cy Ng,Di Ray\n';
  const auto = FH.importTeams(text);
  assert.equal(auto.teams.length, 0);
  assert.deepEqual(auto.headers, ['Crew', 'Where from', 'Person A', 'Person B']);
  const chosen = FH.importTeams(text, { columns: { team: 'Crew', institution: 'Where from' } });
  assert.deepEqual(chosen.teams.map((t) => [t.name, t.institution, t.members.length]), [['Owls', 'X Uni', 2], ['Hawks', 'Y Uni', 2]]);
  const off = FH.importTeams('Team name,University\nOwls,X\n', { columns: { institution: '(none)' } });
  assert.equal(off.teams[0].institution, '');
  const p = FH.emptyProject();
  p.sources.teams = text;
  p.sources.teamsColumns = { team: 'Crew' };
  assert.equal(FH.runAll(FH.loadProject(FH.saveProject(p))).teams.length, 2, 'choices are saved with the project');
});

test('refuses a file with no team column, with a helpful message', () => {
  const r = FH.importTeams('Name,Score\nA,1\n');
  assert.equal(r.teams.length, 0);
  assert.match(r.issues[0].message, /team name column/);
  assert.match(FH.importTeams('').issues[0].message, /empty/);
});

test('reads judges, their roles, times and limits', () => {
  const r = FH.importJudges(read('data/winter-case-challenge-judges.csv'));
  assert.equal(r.judges.length, 12);
  const marcus = r.judges.find((j) => j.name === 'Marcus Feld');
  assert.equal(marcus.until, 900);
  const lena = r.judges.find((j) => j.name === 'Lena Marsh');
  assert.equal(lena.maxSessions, 1);
  assert.equal(r.judges.filter((j) => j.chair).length, 6, 'chairs plus the one marked experienced');
  const plain = FH.importJudges('Ann Rinder, Fern Ltd\nBo Chen\n');
  assert.equal(plain.judges.length, 2);
  assert.equal(plain.judges[0].organisation, 'Fern Ltd');
});

test('finds conflicts from declarations, institutions, email domains and membership', () => {
  const st = FH.runAll(sample());
  const by = (j, t) => st.conflicts.find((c) => c.judgeId === j && c.teamId === t);
  assert.ok(by('j-james-whitlock', 't-kestrel-partners'), 'declared mentor');
  assert.ok(by('j-grace-mwangi', 't-foxglove'), 'declared brother, a team member');
  const ashcombe = st.teams.filter((t) => t.institution === 'Ashcombe University');
  ashcombe.forEach((t) => assert.ok(by('j-ruth-calloway', t.id), 'works at the same university: ' + t.name));
  assert.equal(FH.emailDomain('someone@gmail.com'), '', 'webmail never links people');
  assert.equal(FH.emailDomain('a@students.ashcombe-uni.example'), 'ashcombe-uni.example');
  assert.equal(FH.emailDomain('a@dept.northgate.ac.uk'), 'northgate.ac.uk');
  // dismiss and add by hand
  const p = sample();
  p.conflicts.dismiss.push('j-james-whitlock|t-kestrel-partners');
  p.conflicts.add.push({ judgeId: 'j-tom-okonjo', teamId: 't-granite', reason: 'Former colleague' });
  const st2 = FH.runAll(p);
  assert.equal(st2.conflicts.find((c) => c.judgeId === 'j-james-whitlock' && c.teamId === 't-kestrel-partners').dismissed, true);
  assert.deepEqual(st2.conflicts.find((c) => c.judgeId === 'j-tom-okonjo' && c.teamId === 't-granite').sources, ['manual']);
});

test('the seeded random numbers are mulberry32 and repeatable', () => {
  const a = FH.makeRng(1), b = FH.makeRng(1);
  const xs = [a(), a(), a()];
  assert.deepEqual(xs, [b(), b(), b()]);
  assert.equal(xs[0], 2693262067);
  const r = FH.makeRng(7);
  for (let i = 0; i < 1000; i++) { const v = FH.randInt(r, 6); assert.ok(v >= 0 && v < 6); }
});

test('the sample draw breaks no hard rule and links every room', () => {
  const st = FH.runAll(sample());
  assert.equal(st.drawInfo.problems.filter((p) => p.level === 'error').length, 0);
  assert.equal(st.drawInfo.stats.conflicts, 0);
  assert.equal(st.drawInfo.stats.components, 1);
  // no judge hears a conflicted team, nobody sits twice at once, everyone is inside their times
  const cf = new Set(st.conflicts.filter((c) => !c.dismissed).map((c) => c.judgeId + '|' + c.teamId));
  st.schedule.rows.forEach((row) => {
    if (!row.teamId) return;
    row.panel.forEach((j) => assert.ok(!cf.has(j + '|' + row.teamId)));
    const t = st.teams.find((x) => x.id === row.teamId);
    assert.ok(t.earliest <= row.start && t.latest >= row.end, t.name);
  });
  Object.values(st.schedule.byJudge).forEach((sessions) => {
    const starts = sessions.map((s) => s.start);
    assert.equal(new Set(starts).size, starts.length);
  });
});

test('the same seed gives the same draw, and pins are kept', () => {
  const st = FH.runAll(sample());
  const d1 = FH.makeDraw(st.teams, st.judges, st.conflicts, st.format, { seed: 11 });
  const d2 = FH.makeDraw(st.teams, st.judges, st.conflicts, st.format, { seed: 11 });
  assert.deepEqual(d1.cells, d2.cells);
  assert.deepEqual(d1.panels, d2.panels);
  const pins = { cells: [{ room: 2, slot: 5, teamId: 't-juniper' }], seats: [{ room: 0, session: 1, seat: 0, judgeId: 'j-grace-mwangi' }] };
  const d3 = FH.makeDraw(st.teams, st.judges, st.conflicts, st.format, { seed: 12, pins });
  assert.equal(d3.cells[2][5], 't-juniper');
  assert.equal(d3.panels[0][1][0], 'j-grace-mwangi');
});

test('fixed panels are flagged: rooms cannot be compared', () => {
  const p = sample();
  p.format.heats.rotate = 'never';
  p.draw = null;
  let st = FH.runAll(p);
  p.draw = FH.makeDraw(st.teams, st.judges, st.conflicts, st.format);
  st = FH.runAll(p);
  assert.ok(st.drawInfo.problems.some((x) => x.kind === 'link' && x.level === 'warn'));
});

test('too few judges leaves empty seats and says so', () => {
  const p = sample();
  p.sources.judges = 'Name,Organisation\nA One,X\nB Two,Y\nC Three,Z\n';
  p.draw = null;
  let st = FH.runAll(p);
  p.draw = FH.makeDraw(st.teams, st.judges, st.conflicts, st.format);
  st = FH.runAll(p);
  assert.ok(st.drawInfo.stats.emptySeats > 0);
  assert.ok(st.drawInfo.problems.some((x) => x.kind === 'seats' && x.level === 'error'));
});

test('a draw made for other teams is reported as out of date', () => {
  const p = sample();
  p.sources.teams = 'Team name\nOnly One\nOnly Two\n';
  const st = FH.runAll(p);
  assert.equal(st.drawInfo.stale, true);
  assert.equal(st.schedule, null);
});

test('reads score sheets in four layouts and turns them into percentages', () => {
  const st = FH.runAll(sample());
  const ctx = { teams: st.teams, judges: st.judges, rubric: st.format.rubric };
  const wide = FH.importScores('Judge,Team,Problem structuring,Analysis and evidence,Recommendation,Delivery and slides,Handling questions\nTom Okonjo,Granite,8,7,9,6,7\n', ctx);
  assert.equal(wide.layout, 'wide');
  const long = FH.importScores('Judge,Team,Criterion,Score\nTom Okonjo,Granite,Recommendation,9\nTom Okonjo,Granite,Analysis and evidence,7\n', ctx);
  assert.equal(long.layout, 'long');
  assert.equal(long.entries.length, 1);
  assert.deepEqual(long.entries[0].scores, { recommendation: 9, analysis: 7 });
  const total = FH.importScores('Judge,Team,Total,Out of\nTom Okonjo,Juniper,"36,5",50\nTom Okonjo,Lantern,7/10,\n', ctx);
  assert.equal(total.layout, 'total');
  assert.equal(total.entries[0].total, 36.5);
  assert.equal(total.entries[1].outOf, 10);
  const matrix = FH.importScores('Team,Tom Okonjo,Grace Mwangi\nGranite,70,64\nLantern,n/a,58\n', ctx);
  assert.equal(matrix.layout, 'matrix');
  assert.equal(matrix.entries.length, 3);
  const checked = FH.checkScores(wide.entries.concat(total.entries), Object.assign({ conflicts: st.conflicts }, ctx));
  const g = checked.scored.find((x) => x.teamId === 't-granite' && Object.keys(x.scores).length);
  // (20*8 + 25*7 + 25*9 + 15*6 + 15*7) / 100 / 10 * 100
  assert.ok(Math.abs(g.pct - 75.5) < 1e-9);
  assert.ok(Math.abs(checked.scored.find((x) => x.teamId === 't-lantern').pct - 70) < 1e-9);
});

test('score sheets with typos, duplicates and out-of-range marks are cleaned and explained', () => {
  const st = FH.runAll(sample());
  const ctx = { teams: st.teams, judges: st.judges, rubric: st.format.rubric };
  const r = FH.importScores(read('data/messy-scores.csv'), ctx);
  const msgs = r.issues.map((i) => i.message).join('\n');
  assert.match(msgs, /Someone Else/);
  assert.match(msgs, /thirty/);
  assert.match(msgs, /Read "/);
  const c = FH.checkScores(r.entries, Object.assign({ conflicts: st.conflicts }, ctx));
  assert.ok(c.issues.some((i) => /outside 0 to 50/.test(i.message)), 'a total of 62 out of 50 is refused');
  const bad = FH.importScores('Judge,Team,Problem structuring\nTom Okonjo,Granite,75\n', ctx);
  const c2 = FH.checkScores(bad.entries, Object.assign({ conflicts: st.conflicts }, ctx));
  assert.ok(c2.issues.some((i) => /outside 0 to 10/.test(i.message)));
});

test('the sample tells its story: missing sheet, resubmission, slip, adjustment and a tie', () => {
  const st = FH.runAll(sample());
  assert.equal(st.missing.length, 1);
  assert.equal(st.missing[0].judgeId, 'j-tom-okonjo');
  assert.ok(st.issues.scores.some((i) => /sent 2 score sheets for Granite/.test(i.message)));
  assert.deepEqual(st.heatResults.outliers.map((o) => [o.judgeId, o.teamId]), [['j-helen-achterberg', 't-tidewater']]);
  assert.deepEqual(st.decision.through, ['t-granite', 't-hawthorn-and-co', 't-juniper', 't-kestrel-partners']);
  assert.ok(st.decision.disputed.some((d) => d.teamId === 't-kestrel-partners' && d.under.join() === 'adjusted'));
  assert.equal(st.decision.closeCalls[0].tied, true);
  assert.equal(st.decision.closeCalls[0].resolvedBy, 'tieBreak');
  assert.deepEqual(st.finalRanking, ['t-juniper', 't-granite', 't-hawthorn-and-co', 't-kestrel-partners']);
});

test('the fair score recovers known judge tendencies better than the plain average', () => {
  // 12 teams, 6 judges in a rotating design, with known strengths and tendencies
  const teams = Array.from({ length: 12 }, (_, i) => ({ id: 't' + i, name: 'Team ' + i, members: [] }));
  const judges = Array.from({ length: 6 }, (_, i) => ({ id: 'j' + i, name: 'Judge ' + i }));
  const strength = teams.map((_, i) => 50 + i * 2);
  const tendency = [-8, -4, 0, 0, 4, 8];
  const rng = FH.makeRng(3);
  const scored = [];
  teams.forEach((t, i) => {
    [i % 6, (i + 1) % 6, (i + 3) % 6].forEach((j) => {
      const noise = (FH.randInt(rng, 1001) - 500) / 250;
      scored.push({ judgeId: 'j' + j, teamId: t.id, round: 'heats', scores: {}, pct: strength[i] + tendency[j] + noise });
    });
  });
  const res = FH.computeResults(scored, { teams, judges, rubric: [], shrink: 0 });
  const err = (key) => res.teams.reduce((s, t) => s + Math.abs(t[key] - strength[+t.teamId.slice(1)] - (key === 'raw' ? 0 : 0)), 0);
  // compare orderings rather than levels: count pairs in the wrong order
  const wrong = (key) => {
    let n = 0;
    res.teams.forEach((a) => res.teams.forEach((b) => { const ia = +a.teamId.slice(1), ib = +b.teamId.slice(1); if (ia < ib && a[key] > b[key]) n++; }));
    return n;
  };
  assert.ok(wrong('adjusted') < wrong('raw'), 'adjusted ' + wrong('adjusted') + ' vs raw ' + wrong('raw'));
  const sev = res.judges.map((j) => j.severity);
  assert.ok(sev[0] < sev[2] && sev[2] < sev[5]);
  assert.ok(err('adjusted') >= 0);
});

test('close calls, ties and per-room advancement', () => {
  const st = FH.runAll(sample());
  const d = FH.decideAdvance(st.heatResults, { method: 'adjusted', advance: { mode: 'per-room', count: 4, perRoom: 1 }, roomOf: st.roomOf, tieBreak: 'questions' });
  const rooms = new Set(d.through.slice(0, 3).map((t) => st.roomOf[t]));
  assert.equal(rooms.size, 3, 'one winner from each room');
  assert.match(d.reasons[d.through[3]], /wildcard/);
  const noTie = FH.decideAdvance(st.heatResults, { method: 'adjusted', advance: { mode: 'overall', count: 4 }, roomOf: st.roomOf, tieBreak: '' });
  assert.equal(noTie.closeCalls[0].resolvedBy, 'name', 'nothing but the name separates the tied teams');
});

test('how sure: re-running the judging gives each team a chance of going through', () => {
  const st = FH.runAll(sample());
  const ctx = { teams: st.teams, judges: st.judges, shrink: st.format.shrink, method: 'adjusted', advance: st.format.advance, roomOf: st.roomOf };
  const a = FH.advanceChances(st.heatResults, ctx, 100, 1);
  const b = FH.advanceChances(st.heatResults, ctx, 100, 1);
  assert.deepEqual(a, b, 'the same seed gives the same chances');
  const total = Object.values(a.through).reduce((x, y) => x + y, 0);
  assert.equal(total, 100 * 4, 'four places each run');
  assert.ok(a.through['t-granite'] > 80, 'the clear leader nearly always goes through');
  assert.ok(a.through['t-kestrel-partners'] < 60, 'the tied place is far from settled');
  const rng = FH.makeRng(9);
  let sum = 0, sq = 0;
  for (let i = 0; i < 5000; i++) { const z = FH.normal12(rng); sum += z; sq += z * z; }
  assert.ok(Math.abs(sum / 5000) < 0.05 && Math.abs(sq / 5000 - 1) < 0.06, 'roughly standard normal');
});

test('across rounds: round difficulty is separated from team strength', () => {
  const A = sample();
  const st = FH.runAll(A);
  const tb = Object.fromEntries(st.teams.map((t) => [t.id, t])), jb = Object.fromEntries(st.judges.map((j) => [j.id, j]));
  // round two: the same sheets, every one 5 points more generous (an easier case)
  const rows = [['Judge', 'Team', 'Total', 'Out of']].concat(st.scored.filter((x) => x.round === 'heats' && !x.excluded)
    .map((x) => [jb[x.judgeId].name, tb[x.teamId].name, Math.round((x.pct + 5) * 1e6) / 1e6, 100]));
  const B = JSON.parse(JSON.stringify(A));
  B.sources.scores = [{ name: 'b.csv', text: FH.toCSV(rows) }];
  B.format.eventName = 'Round two';
  const s = FH.seriesResults([A, B], { top: 4 });
  assert.equal(s.rounds.length, 2);
  assert.ok(Math.abs(s.rounds[1].difficulty + 5) < 1e-6, 'round two was 5 points easier');
  assert.equal(s.rounds[0].difficulty, 0);
  s.teams.forEach((t) => { assert.ok(Math.abs(t.byRound[0].score - t.byRound[1].score) < 1e-6, t.name); });
  assert.equal(s.cut.close, true, 'the tied place stays too close to call');
  assert.deepEqual(s.problems, []);
  const csv = FH.parseDelimited(FH.seriesCSV(s)).rows;
  assert.equal(csv[0][0], 'Place');
  assert.equal(csv.length - 1 - (csv[csv.length - 1].length === 1 ? 1 : 0), 18);
  assert.deepEqual(FH.seriesResults([FH.emptyProject()]).problems, ['None of these rounds has heat score sheets yet.']);
});

test('explanations say how the judges moved a team', () => {
  const st = FH.runAll(sample());
  const k = st.heatResults.teams.find((t) => t.teamId === 't-kestrel-partners');
  const text = FH.explainTeam(k, st.heatResults, Object.fromEntries(st.judges.map((j) => [j.id, j])));
  assert.match(text, /Plain average 68\.5 from 3 judges/);
  assert.match(text, /tougher than the field/);
  assert.match(text, /fair score is 71\.0/);
});

test('on the day: a withdrawal moves nobody else, and an absent judge is replaced', () => {
  let p = sample();
  const before = JSON.stringify(p.draw.cells);
  p = FH.withdrawTeam(p, 't-tidewater');
  const after = FH.runAll(p);
  assert.equal(after.drawInfo.stale, undefined, 'the draw stays valid');
  assert.equal(after.teams.length, 17);
  assert.deepEqual(after.withdrawn.map((t) => t.name), ['Tidewater']);
  assert.equal(JSON.stringify(p.draw.cells).replace('"t-tidewater"', 'null'), before.replace('"t-tidewater"', 'null'));
  assert.ok(after.scoreFiles[0].issues.some((i) => /Marks for Tidewater were left out/.test(i.message)));
  p = FH.setJudgeChange(p, 'j-priya-natarajan', { absent: true });
  assert.ok(FH.runAll(p).drawInfo.problems.some((x) => /Priya Natarajan is on the .* panel .* but cannot come/.test(x.message)));
  const r = FH.repairDraw(p);
  assert.deepEqual(r.problems, []);
  assert.equal(r.changes.length, 2);
  r.changes.forEach((c) => { assert.equal(c.from, 'j-priya-natarajan'); assert.ok(c.to); assert.equal(c.why, 'cannot come'); });
  // nothing else moved
  const changed = new Set(r.changes.map((c) => c.roomIndex + ',' + c.session + ',' + c.seat));
  p.draw.panels.forEach((rp, ri) => rp.forEach((panel, si) => panel.forEach((j, i) => { if (!changed.has(ri + ',' + si + ',' + i)) assert.equal(r.draw.panels[ri][si][i], j); })));
  assert.deepEqual(r.draw.cells, p.draw.cells);
  assert.equal(r.tell.length, 2);
  assert.match(r.tell[0].message, /Please join the Room . panel from/);
});

test('on the day: a seat nobody can fill, a team put back, and undoing a judge change', () => {
  let p = sample();
  p = FH.setJudgeChange(p, 'j-priya-natarajan', { absent: true });
  p = FH.setJudgeChange(p, 'j-tom-okonjo', { until: 870 });
  const r = FH.repairDraw(p);
  assert.equal(r.changes.filter((c) => !c.to).length, 1, 'nobody free can take the seat');
  assert.ok(r.tell.some((t) => /nobody free could take their place/.test(t.message)));
  assert.equal(r.problems.length, 1);
  p = FH.withdrawTeam(sample(), 't-juniper');
  p = FH.restoreTeam(p, 't-juniper');
  assert.deepEqual(p.draw.cells, sample().draw.cells, 'back in the same slot');
  p = FH.setJudgeChange(sample(), 'j-felix-brandt', { from: 900 });
  p = FH.setJudgeChange(p, 'j-felix-brandt', null);
  assert.deepEqual(p.dayOf.judges, []);
  let all = sample();
  FH.runAll(all).teams.forEach((t) => { all = FH.withdrawTeam(all, t.id); });
  assert.deepEqual(FH.repairDraw(all).problems, ['Every team has withdrawn, so there is nothing to draw.']);
  const saved = FH.loadProject(FH.saveProject(FH.withdrawTeam(sample(), 't-oakmoor')));
  assert.deepEqual(saved.dayOf.withdrawn.map((w) => w.teamId), ['t-oakmoor']);
});

test('CSV output quotes and defuses formulas', () => {
  assert.equal(FH.csvCell('=SUM(A1)'), "'=SUM(A1)");
  assert.equal(FH.csvCell('-5'), '-5');
  assert.equal(FH.csvCell('- dash'), "'- dash");
  assert.equal(FH.csvCell('a, b'), '"a, b"');
  assert.equal(FH.csvCell('say "hi"'), '"say ""hi"""');
  assert.equal(FH.toCSV([['a', 1], ['b', 2.5]]), 'a,1\r\nb,2.5\r\n');
});

test('calendars are valid iCalendar with folded lines', () => {
  const st = FH.runAll(sample());
  const ics = FH.makeICS(FH.eventsForAll(st), { name: 'Winter Case Challenge', stamp: '20261201T090000Z' });
  assert.ok(ics.startsWith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'));
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, (ics.match(/END:VEVENT/g) || []).length);
  ics.split('\r\n').forEach((line) => assert.ok(Buffer.byteLength(line, 'utf8') <= 75, line));
  assert.ok(/DTSTART:20261205T130000/.test(ics));
  const team = FH.makeICS(FH.eventsForTeam(st, 't-juniper'), {});
  assert.equal((team.match(/BEGIN:VEVENT/g) || []).length, 2, 'heat and final');
});

test('itineraries read in time order and the mail merge has one row per person', () => {
  const st = FH.runAll(sample());
  const text = FH.teamItinerary(st, 't-copperleaf');
  const times = text.split('\n').slice(1).map((l) => l.slice(0, 5)).filter((x) => /\d\d:\d\d/.test(x));
  assert.deepEqual(times, times.slice().sort());
  assert.match(FH.judgeItinerary(st, 'j-helen-achterberg'), /Final panel in Main hall/);
  const mm = FH.parseDelimited(FH.mailMerge(st, 'teams')).rows.filter((r) => r.length > 1);
  assert.equal(mm.length, 19);
  assert.deepEqual(mm[0], ['Name', 'Email', 'Subject', 'Message']);
});

test('feedback, results and announcements', () => {
  const st = FH.runAll(sample());
  const fb = FH.feedbackText(st, 't-kestrel-partners');
  assert.match(fb, /went through to the final, finishing fourth/);
  assert.match(fb, /Judge 1:/);
  assert.match(FH.announcement(st), /^Results of the Winter Case Challenge final/);
  const csv = FH.parseDelimited(FH.resultsCSV(st, 'final')).rows;
  assert.equal(csv[1][1], 'Juniper');
  assert.equal(csv[1][2], 'Main hall');
  assert.match(FH.conflictRegisterCSV(st), /Kept off panels that hear this team/);
  assert.match(FH.scoreTemplate(st), /^Round,Room,Time,Judge,Team,Problem structuring \(0-10\)/);
});

test('projects save and reopen to the same state', () => {
  const p = sample();
  const again = FH.loadProject(FH.saveProject(p));
  const a = FH.runAll(p), b = FH.runAll(again);
  assert.deepEqual(a.decision, b.decision);
  assert.deepEqual(a.finalRanking, b.finalRanking);
  assert.throws(() => FH.loadProject('{"app":"something else"}'), /not a Fair hearing project/);
  assert.throws(() => FH.loadProject('not json'), /not valid JSON/);
});

test('an empty project runs without errors', () => {
  const st = FH.runAll(FH.emptyProject());
  assert.equal(st.teams.length, 0);
  assert.equal(st.schedule, null);
  assert.equal(st.heatResults.n, 0);
});

test('no em dash characters in the model, the app or the sample data', () => {
  ['src/model.js', 'src/ui.js', 'src/shell.html', 'src/style.css', 'data/sample-project.json'].forEach((f) => {
    assert.ok(!read(f).includes(EM_DASH), f);
  });
});
