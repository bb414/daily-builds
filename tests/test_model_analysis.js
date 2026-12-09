// Agreement, saturation, interview checks, counting, writing up and the sample study end to end.
'use strict';
const { describe, test } = require('node:test');
const assert = require('node:assert/strict');
const { ITW, project, withCodebook, tidOf, pidOf, sampleProject, tinyProject } = require('./model_helpers');

const SECOND = 'Participant,Code,Quote\nP01,Spending,"Charlie three. Delta four. Echo five."\nP01,Owner,Golf seven.\nP01,Owner,Not in the transcript at all here.\n';
function agreed() {
  // Mine: Cost on 1-4, Owner on 8. Theirs: Cost on 3-5, Owner on 8 (and one quote that is nowhere).
  const p = tinyProject(), tid = p.transcripts[0].id;
  ITW.addCoding(p, tid, 1, 4, 'c-cost');
  ITW.addCoding(p, tid, 8, 8, 'c-owner');
  ITW.importSecondCoder(p, SECOND, 'Colleague');
  p.second.codeMap.Spending = 'c-cost';
  ITW.compareSecond(p); // the code matches changed, so take the before-discussion record again
  return p;
}

describe('agreement between coders', () => {
  test('kappaFrom against hand-calculated values', () => {
    assert.deepEqual(ITW.kappaFrom(20, 5, 10, 15), { kappa: 0.4, po: 0.7 }); // po .70, pe .50
    assert.deepEqual(ITW.kappaFrom(45, 15, 25, 15), { kappa: 0.1304, po: 0.6 }); // po .60, pe .54
    assert.deepEqual(ITW.kappaFrom(5, 0, 0, 5), { kappa: 1, po: 1 });
    assert.deepEqual(ITW.kappaFrom(0, 5, 5, 0), { kappa: -1, po: 0 });
    assert.deepEqual(ITW.kappaFrom(10, 0, 0, 0), { kappa: null, po: 1 }, 'chance agreement of 1 gives no kappa');
    assert.deepEqual(ITW.kappaFrom(0, 0, 0, 0), { kappa: null, po: null });
  });
  test('kappaLabel follows Landis and Koch', () => {
    assert.deepEqual([null, -0.1, 0, 0.2, 0.21, 0.4, 0.41, 0.6, 0.61, 0.8, 0.81, 1].map(ITW.kappaLabel),
      ['not enough to judge', 'worse than chance', 'slight', 'slight', 'fair', 'fair', 'moderate', 'moderate', 'substantial', 'substantial', 'almost perfect', 'almost perfect']);
  });
  test('agreement on a tiny hand-built study', () => {
    const p = agreed();
    assert.deepEqual(p.second.items.map((i) => [i.status, i.from, i.to]), [['exact', 3, 5], ['exact', 8, 8], ['missing', null, null]]);
    const ag = ITW.agreement(p);
    assert.equal(ag.units, 10, 'only the participant’s sentences count');
    // Cost: both {3,4}, only mine {1,2}, only theirs {5}, neither 5: po .7, pe (4*3+6*7)/100 = .54, kappa .16/.46.
    // Owner: both {8}, neither 9: po 1, pe .82, kappa 1. Pooled 3/2/1/14: po .85, pe (5*4+15*16)/400 = .65, kappa .2/.35.
    assert.deepEqual(ag.codes.map((c) => [c.code, c.both, c.onlyMine, c.onlyTheirs, c.neither, c.kappa, c.agreement, c.label]),
      [['c-cost', 2, 2, 1, 5, 0.3478, 0.7, 'fair'], ['c-owner', 1, 0, 0, 9, 1, 1, 'almost perfect']]);
    assert.deepEqual([ag.pooled, ag.pooledAgreement, ag.pooledLabel, ag.meanKappa], [0.5714, 0.85, 'moderate', 0.6739]);
    assert.deepEqual(ag.disagreements.map((d) => [d.from, d.to, d.code, d.kind, d.key]), [[1, 2, 'c-cost', 'mine', 't1:1:2:c-cost:mine'], [5, 5, 'c-cost', 'theirs', 't1:5:5:c-cost:theirs']]);
    assert.equal(ag.open, 2);
    assert.deepEqual(ag.excerpts, { matched: 2, otherCode: 0, unmatched: 0, unmapped: 0 });
  });
  test('excerpts they coded differently, that you left uncoded, or whose code is not mapped', () => {
    const p = agreed();
    ITW.importSecondCoder(p, 'Participant,Code,Quote\nP01,Owner,Alpha one.\nP01,Owner,India nine.\nP01,Weather,Juliet ten.\n', 'Colleague');
    assert.equal(p.second.codeMap.Weather, null);
    assert.deepEqual(ITW.agreement(p).excerpts, { matched: 0, otherCode: 1, unmatched: 1, unmapped: 1 });
    assert.equal(ITW.agreement(ITW.newProject()), null);
  });
  test('compareSecond keeps the agreement before discussion, and must be run again after changing a code match', () => {
    const p = tinyProject(), tid = p.transcripts[0].id;
    ITW.addCoding(p, tid, 1, 4, 'c-cost');
    ITW.addCoding(p, tid, 8, 8, 'c-owner');
    ITW.importSecondCoder(p, SECOND, 'Colleague');
    assert.equal(p.second.codeMap.Spending, null, '"Spending" shares no word with any code');
    // Taken at import with only Owner matched, so your Cost on 1-4 has nothing to agree with:
    // pooled 1/4/0/15 gives po .8, pe (5*1+15*19)/400 = .725, kappa .075/.275.
    assert.deepEqual([p.second.before.pooled, p.second.before.disagreements.length], [0.2727, 1]);
    p.second.codeMap.Spending = 'c-cost';
    assert.equal(p.second.before.pooled, 0.2727, 'not yet refreshed');
    const bf = ITW.compareSecond(p);
    assert.equal(bf, p.second.before);
    assert.deepEqual([bf.pooled, bf.pooledAgreement, bf.pooledLabel, bf.meanKappa, bf.units, bf.transcripts], [0.5714, 0.85, 'moderate', 0.6739, 10, [tid]]);
    assert.deepEqual(bf.codes.map((c) => [c.code, c.kappa]), [['c-cost', 0.3478], ['c-owner', 1]]);
    assert.deepEqual(bf.excerpts, { matched: 2, otherCode: 0, unmatched: 0, unmapped: 0 });
    assert.equal(ITW.compareSecond(ITW.newProject()), null);
  });
  test('disagreements(p) is the list fixed before discussion, with what was decided', () => {
    const p = agreed();
    assert.deepEqual(ITW.disagreements(p), [{ tid: 't1', from: 1, to: 2, code: 'c-cost', kind: 'mine', key: 't1:1:2:c-cost:mine', resolved: null },
      { tid: 't1', from: 5, to: 5, code: 'c-cost', kind: 'theirs', key: 't1:5:5:c-cost:theirs', resolved: null }]);
    ITW.disagreements(p).forEach((d) => ITW.resolveDisagreement(p, d, d.kind === 'theirs' ? 'add' : 'drop'));
    assert.deepEqual(ITW.agreement(p).disagreements, [], 'the coding now agrees');
    assert.deepEqual(ITW.disagreements(p).map((d) => d.resolved), ['drop', 'add'], 'but the list keeps both, settled');
    assert.equal(ITW.progress(p).openDisagreements, 0);
    p.second.resolved.stale = 'keep';
    ITW.compareSecond(p);
    assert.deepEqual(Object.keys(p.second.resolved), [], 'running it again drops decisions about disagreements that no longer exist');
    assert.deepEqual(ITW.disagreements(ITW.newProject()), []);
  });
  test('resolveDisagreement adds their coding, drops yours, or only records the decision', () => {
    const p = agreed(), [mine, theirs] = ITW.agreement(p).disagreements;
    ITW.resolveDisagreement(p, theirs, 'add');
    assert.deepEqual(p.segments.map((s) => [s.from, s.to, s.code]), [[1, 5, 'c-cost'], [8, 8, 'c-owner']]);
    ITW.resolveDisagreement(p, mine, 'keep');
    assert.equal(p.segments.length, 2);
    ITW.resolveDisagreement(p, mine, 'drop');
    assert.deepEqual(p.segments.map((s) => [s.from, s.to, s.code]), [[3, 5, 'c-cost'], [8, 8, 'c-owner']]);
    assert.deepEqual(p.second.resolved, { 't1:5:5:c-cost:theirs': 'add', 't1:1:2:c-cost:mine': 'drop' });
    assert.equal(ITW.agreement(p).open, 0);
  });
  test('the method paragraph reports the agreement found before disagreements were settled', () => {
    const p = agreed();
    const open = ITW.methodsParagraph(p);
    assert.match(open, /A second coder \(Colleague\) coded 1 of the 1 transcripts; before any discussion, agreement at sentence level gave a pooled Cohen\u2019s kappa of 0\.57 across codes \(moderate on the Landis and Koch scale\)\. Of 2 disagreements, 0 have been discussed and settled and 2 are still open\.$/);
    const [mine, theirs] = ITW.disagreements(p);
    ITW.resolveDisagreement(p, theirs, 'add');
    assert.match(ITW.methodsParagraph(p), /Of 2 disagreements, 1 has been discussed and settled and 1 is still open\.$/);
    ITW.resolveDisagreement(p, mine, 'drop');
    const text = ITW.methodsParagraph(p);
    assert.match(text, /kappa of 0\.57/);
    assert.match(text, /All 2 disagreements were discussed and settled\.$/);
  });
  test('the agreement table export also reports the agreement before discussion', { todo: 'agreementCsv still calls agreement() on the coding as it is now, so after settling it says 1.00 while the method paragraph says 0.57' }, () => {
    const p = agreed();
    ITW.disagreements(p).forEach((d) => ITW.resolveDisagreement(p, d, d.kind === 'theirs' ? 'add' : 'drop'));
    assert.match(ITW.agreementCsv(p), /All codes \(pooled\),,0\.57,85\.0%,moderate/);
  });
  test('a second coder imported before you code is compared once you have coded', { todo: 'the before-discussion record is only taken at import (the app never calls compareSecond), so it stays empty: no kappa in the method paragraph and no disagreements' }, () => {
    const p = tinyProject(), tid = p.transcripts[0].id;
    ITW.importSecondCoder(p, 'Participant,Code,Quote\nP01,Cost,"Charlie three. Delta four."\n', 'Colleague');
    ITW.addCoding(p, tid, 1, 4, 'c-cost');
    assert.equal(ITW.agreement(p).pooled, 0.5455);
    assert.match(ITW.methodsParagraph(p), /kappa of 0\.55/);
    assert.equal(ITW.disagreements(p).length, 1);
  });
  test('removing a transcript also removes it from the comparison with the second coder', { todo: 'p.second.before is not refreshed, so the paragraph says "coded 2 of the 1 transcripts" and counts disagreements in the removed transcript' }, () => {
    const p = withCodebook(project([['interview-01.txt', 'Sam: How?\nPriya: Alpha one. Bravo two.\nSam: Why?\nPriya: Charlie three.'], ['interview-02.txt', 'Sam: How?\nTom: Delta four. Echo five.\nSam: Why?\nTom: Foxtrot six.']]), 'Theme,Code\nT,Cost\n');
    const [t1, t2] = p.transcripts.map((t) => t.id);
    ITW.addCoding(p, t1, 1, 1, 'c-cost'); ITW.addCoding(p, t2, 1, 1, 'c-cost');
    ITW.importSecondCoder(p, 'Participant,Code,Quote\nP01,Cost,Bravo two.\nP02,Cost,Echo five.\n', 'C');
    ITW.removeTranscript(p, t2);
    assert.ok(ITW.disagreements(p).every((d) => d.tid === t1));
    assert.match(ITW.methodsParagraph(p), /coded 1 of the 1 transcripts/);
  });
  test('agreementCsv and quoteCheckCsv', () => {
    const p = agreed();
    assert.equal(ITW.agreementCsv(p), '﻿Code,Theme,Cohen kappa,Agreement,Strength,Both coded,Only you,Only second coder,Neither\r\n' +
      'Cost,Money,0.35,70.0%,fair,2,2,1,5\r\nOwner,Money,1.00,100.0%,almost perfect,1,0,0,9\r\nAll codes (pooled before discussion),,0.57,85.0%,moderate,,,,\r\n');
    assert.equal(ITW.quoteCheckCsv(p), '﻿Line,Their reference,Their code,Your code,Quote,Found,Similarity,In transcript,Closest passage\r\n' +
      '2,P01,Spending,Cost,Charlie three. Delta four. Echo five.,Word for word,100%,P01,\r\n3,P01,Owner,Owner,Golf seven.,Word for word,100%,P01,\r\n' +
      '4,P01,Owner,Owner,Not in the transcript at all here.,Not in any transcript,0%,,\r\n');
    const none = ITW.newProject();
    assert.equal(ITW.agreementCsv(none).split('\r\n').length, 2);
    assert.equal(ITW.quoteCheckCsv(none).split('\r\n').length, 2);
  });
});

describe('saturation', () => {
  // Seven interviews; codes per interview are given by letter.
  function sat(perCase, opts) {
    const p = project(perCase.map((_, i) => ['interview-0' + (i + 1) + '.txt', 'Sam: How?\nPerson Number' + i + ': Fine.\nSam: Why?\nPerson Number' + i + ': Because.']));
    withCodebook(p, 'Theme,Code\n' + 'abcdefghij'.split('').map((c) => 'T,' + c).join('\n'));
    p.segments = [];
    perCase.forEach((codes, i) => codes.split('').forEach((c) => p.segments.push({ tid: p.transcripts[i].id, from: 1, to: 1, code: 'c-' + c })));
    ITW.normaliseSegments(p);
    return { p, s: ITW.saturation(p, opts) };
  }
  test('reached when a run of two adds nothing new after a base of four', () => {
    const { s } = sat(['abc', 'bd', 'e', 'af', 'a', 'b']);
    assert.deepEqual(s.per.map((x) => [x.codes, x.fresh, x.cumulative]), [[3, ['c-a', 'c-b', 'c-c'], 3], [2, ['c-d'], 4], [1, ['c-e'], 5], [2, ['c-f'], 6], [1, [], 6], [1, [], 6]]);
    assert.deepEqual([s.enough, s.baseCodes, s.reachedBy, s.by], [true, 6, 4, 'participant number']);
    assert.deepEqual(s.runs, [{ from: 5, to: 6, fresh: 0, ratio: 0 }]);
  });
  test('reached later, after one run still added a new code', () => {
    const { s } = sat(['abc', 'bd', 'e', 'af', 'g', 'a', 'b']);
    assert.deepEqual(s.runs.map((r) => [r.from, r.to, r.fresh, r.ratio]), [[5, 6, 1, 0.1667], [6, 7, 0, 0]]);
    assert.equal(s.reachedBy, 5, 'interviews 6 and 7 added nothing after the first 5');
  });
  test('not reached while every run adds codes', () => {
    const { p, s } = sat(['abc', 'bd', 'e', 'af', 'g', 'h', 'i']);
    assert.deepEqual(s.runs.map((r) => r.ratio), [0.3333, 0.3333]);
    assert.equal(s.reachedBy, null);
    assert.match(ITW.methodsParagraph(p), /no run fell to 5% new codes or less, so code saturation was not shown\./);
  });
  test('too few coded interviews, with uncoded ones left out of the count', () => {
    const { s } = sat(['abc', 'bd', '', 'e', 'af']);
    assert.deepEqual([s.order.length, s.enough, s.baseCodes, s.runs, s.reachedBy], [4, false, null, [], null]);
  });
  test('base, run and threshold can be changed, and interview dates set the order', () => {
    const { p } = sat(['abc', 'bd', 'e', 'af', 'g', 'a', 'b']);
    assert.equal(ITW.saturation(p, { base: 3, run: 2, threshold: 0.2 }).reachedBy, 4, 'base of 5 codes; interviews 5 and 6 add 1, which is 20%');
    ITW.parseAttributes(p, 'Participant,Interview date\nP01,20/10/2026\nP02,06/10/2026\nP03,14 Oct 2026\nP04,\n');
    const s = ITW.saturation(p);
    assert.equal(s.by, 'interview date');
    assert.deepEqual(s.order.map((tid) => pidOf(p, tid)), ['P02', 'P03', 'P01', 'P04', 'P05', 'P06', 'P07']);
  });
});

describe('interview checks', () => {
  const lines = ['Interviewer: Wouldn\'t you say the budget was the problem?', 'Priya: Maybe.', 'Interviewer: Could you tell me about the pilot?', 'Priya: It ran. [inaudible] Then it stopped.',
    'Interviewer: Did it work?', 'Priya: No.', 'Interviewer: It was hard, right?', 'Priya: Yes.', 'Interviewer: What did the team think about the pilot, and how did the managers react to it?', 'Priya: Fine.',
    'Interviewer: ' + 'I want to give you some background first. '.repeat(8) + 'What do you think?', 'Priya: Not sure.'];
  test('leading, double and closed questions, long turns and the interviewer’s share', () => {
    const p = project([['interview-01.txt', lines.join('\n')]]), t = p.transcripts[0];
    const c = ITW.interviewChecks(p, t);
    assert.deepEqual(c.leading.map((l) => [l.text, l.reason]), [['Wouldn\'t you say the budget was the problem?', 'Starts with a negative question that expects the answer yes'], ['It was hard, right?', 'Ends by asking for agreement']]);
    assert.deepEqual(c.doubles.map((d) => d.text), ['What did the team think about the pilot, and how did the managers react to it?']);
    assert.deepEqual([c.questions, c.closed, c.closedShare], [6, 2, 0.3333]);
    assert.deepEqual(c.longTurns, [{ turn: 10, words: 68 }]);
    assert.equal(c.interviewerWords + c.participantWords, t.words);
    assert.deepEqual([c.participantWords, c.inaudible, c.minutes], [12, 1, null]);
    assert.deepEqual(c.flags, ['The interviewer speaks ' + Math.round(c.interviewerShare * 100) + '% of the words; aim for well under a third.', '2 leading questions.', '1 double question.',
      '1 long interviewer turn (over 60 words).', '1 inaudible passage to check against the recording.']);
  });
  test('a short, open interview raises no flags', () => {
    const p = project([['interview-01.txt', 'Sam: How did it go?\nPriya: ' + 'It went well in the end and people liked it. '.repeat(4) + '\nSam: What happened next?\nPriya: ' + 'We rolled it out to every team over the summer. '.repeat(3)]]);
    const c = ITW.interviewChecks(p, p.transcripts[0]);
    assert.deepEqual([c.flags, c.closed, c.leading, c.doubles], [[], 0, [], []]);
  });
  test('curly apostrophes, as Word writes them, are recognised in leading and closed questions', () => {
    const p = project([['interview-01.txt', 'Interviewer: Wouldn’t you say the budget was the problem?\nPriya: Maybe.\nInterviewer: Don’t you think it was hard?\nPriya: Yes.\nInterviewer: It was hard, wasn’t it?\nPriya: Yes.']]);
    const c = ITW.interviewChecks(p, p.transcripts[0]);
    assert.equal(c.leading.length, 3);
    assert.equal(c.closed, 2);
  });
});

// Four participants with five four-word sentences each: sentence 0 and 4 are questions.
function counted() {
  const names = ['Priya Lund', 'Tom Achebe', 'Hannah Weir', 'Rob Tanner'];
  const p = project(names.map((n, i) => ['interview-0' + (i + 1) + '.txt', 'Sam: What happened first?\n' + n + ': Alpha bravo charlie delta. Echo foxtrot golf hotel. India juliet kilo lima.\nSam: And then?\n' + n + ': Mike november oscar papa. Quebec romeo sierra tango.']));
  withCodebook(p, 'Theme,Code,Definition\nT1,A,Code A means this.\nT1,B,\nT2,C,\n');
  const [t1, t2, t3] = p.transcripts.map((t) => t.id);
  ITW.addCoding(p, t1, 1, 2, 'c-a'); ITW.addCoding(p, t1, 2, 2, 'c-b'); ITW.addCoding(p, t1, 5, 5, 'c-c');
  ITW.addCoding(p, t2, 1, 1, 'c-a'); ITW.addCoding(p, t2, 1, 1, 'c-c'); ITW.addCoding(p, t3, 1, 1, 'c-b', 'me', '=HYPERLINK("http://x")');
  ITW.parseAttributes(p, 'Participant,Sector\nPriya Lund,Retail\nTom Achebe,Retail\nHannah Weir,Housing\nRob Tanner,Housing\n');
  return p;
}

describe('counting', () => {
  test('codeStats and themeStats', () => {
    const p = counted();
    const cs = ITW.codeStats(p), ts = ITW.themeStats(p);
    assert.deepEqual(Object.keys(cs).map((k) => [k, cs[k].segments, cs[k].caseCount, cs[k].sentences, cs[k].words]), [['c-a', 2, 2, 3, 12], ['c-b', 2, 2, 2, 8], ['c-c', 2, 2, 2, 8]]);
    assert.deepEqual(Object.keys(ts).map((k) => [k, ts[k].segments, ts[k].caseCount, ts[k].codes]), [['th-t1', 4, 3, 2], ['th-t2', 2, 2, 1]]);
  });
  test('matrix by theme and by code', () => {
    const p = counted(), [t1, t2, t3, t4] = p.transcripts.map((t) => t.id);
    const m = ITW.matrix(p, 'theme');
    assert.deepEqual([m.rows, m.cols], [[t1, t2, t3, t4], ['th-t1', 'th-t2']]);
    assert.deepEqual(m.cells, { [t1 + '|th-t1']: [0, 1], [t1 + '|th-t2']: [2], [t2 + '|th-t1']: [3], [t2 + '|th-t2']: [4], [t3 + '|th-t1']: [5] });
    assert.deepEqual(Object.keys(ITW.matrix(p, 'code').cells).sort(), [t1 + '|c-a', t1 + '|c-b', t1 + '|c-c', t2 + '|c-a', t2 + '|c-c', t3 + '|c-b'].sort());
  });
  test('cooccurrence counts codes sharing a turn', () => {
    assert.deepEqual(ITW.cooccurrence(counted()), [{ a: 'c-a', b: 'c-b', turns: 1, jaccard: 0.3333 }, { a: 'c-a', b: 'c-c', turns: 1, jaccard: 0.3333 }]);
  });
  test('groupCompare by a participant detail', () => {
    const g = ITW.groupCompare(counted(), 'Sector');
    assert.deepEqual(g.groups, [{ name: 'Housing', cases: 2 }, { name: 'Retail', cases: 2 }]);
    assert.deepEqual(g.rows.map((r) => [r.code, r.shares.map((s) => s.n + '/' + s.of), r.diff, r.notable]), [['c-a', ['0/2', '2/2'], 1, true], ['c-c', ['0/2', '2/2'], 1, true], ['c-b', ['1/2', '1/2'], 0, false]]);
    assert.deepEqual(ITW.groupCompare(counted(), 'Missing').groups, []);
  });
  test('progress', () => {
    const p = counted();
    p.done[p.transcripts[0].id] = true;
    p.notes[p.transcripts[0].id + '|th-t1'] = 'A summary.';
    p.redactions.forEach((r) => { r.reviewed = true; });
    assert.deepEqual(ITW.progress(p), { transcripts: 4, identifiersToReview: 0, codedTranscripts: 3, doneTranscripts: 1, participantSentences: 20, codedSentences: 5,
      codes: 3, themes: 2, unusedCodes: 0, cells: 5, cellsSummarised: 1, secondCoder: false, openDisagreements: null, segments: 6 });
  });
});

describe('writing up', () => {
  test('findings orders themes by participants and picks one quote per participant', () => {
    const p = counted(), f = ITW.findings(p);
    assert.deepEqual(f.map((t) => [t.id, t.cases, t.segments, t.of, t.prevalence]), [['th-t1', 3, 4, 4, 'Raised by 3 of 4 participants'], ['th-t2', 2, 2, 4, 'Raised by 2 of 4 participants']]);
    assert.deepEqual(f[0].codes.map((c) => [c.name, c.cases, c.segments]), [['A', 2, 2], ['B', 2, 2]]);
    assert.deepEqual(f[0].quotes.map((q) => [q.seg, q.who, q.code, q.time]), [[0, 'P01', 'c-a', ''], [5, 'P03', 'c-b', ''], [3, 'P02', 'c-a', '']]);
    p.settings.attribution = 'Sector';
    assert.equal(ITW.findings(p)[0].quotes[0].who, 'P01, Retail');
  });
  test('pickQuotes uses starred excerpts first', () => {
    const p = counted();
    p.segments[1].star = true;
    assert.deepEqual(ITW.pickQuotes(p, 'th-t1', 3), [1]);
    assert.deepEqual(ITW.findings(p)[0].quotes.map((q) => q.seg), [1]);
  });
  test('methodsParagraph and findingsMarkdown', () => {
    const p = counted();
    const meth = '4 interview transcripts were analysed. Transcripts were anonymised, with names, organisations and contact details replaced, and coded sentence by sentence against a codebook of 3 codes grouped into 2 themes.';
    assert.equal(ITW.methodsParagraph(p), meth);
    assert.equal(ITW.methodsParagraph(ITW.newProject()), '');
    const md = ITW.findingsMarkdown(p).split('\n');
    assert.deepEqual(md.slice(0, 11), ['# Test study: findings draft', '', '## Method', '', meth, '', '## T1', '', '_Raised by 3 of 4 participants (4 excerpts)._', '', '- **A** (2 of 4): Code A means this.']);
    assert.ok(md.includes('> “Alpha bravo charlie delta. Echo foxtrot golf hotel.” (P01)'));
    assert.ok(md.includes('_Raised by 2 of 4 participants (2 excerpts)._'));
  });
  test('methodsParagraph says "1 code" and "1 theme" in the singular', () => {
    const p = tinyProject();
    ITW.addCoding(p, p.transcripts[0].id, 1, 1, 'c-cost');
    assert.match(ITW.methodsParagraph(p), /^1 interview transcript was analysed\. .* a codebook of 1 code grouped into 1 theme\.$/);
  });
  test('methodsParagraph does not claim anonymising when it is switched off or nothing is hidden', () => {
    const p = counted();
    p.settings.anonymise = false;
    assert.match(ITW.methodsParagraph(p), /Transcripts were coded sentence by sentence against a codebook of 3 codes grouped into 2 themes\./);
    p.settings.anonymise = true;
    p.redactions.forEach((r) => { r.on = false; });
    assert.doesNotMatch(ITW.methodsParagraph(p), /anonymised/);
  });
  test('segmentsCsv, codebookCsv and matrixCsv', () => {
    const p = counted();
    const seg = ITW.parseCsv(ITW.segmentsCsv(p));
    assert.equal(seg.length, 7);
    assert.deepEqual(seg[0], ['Participant', 'Transcript', 'Speaker', 'Time', 'Theme', 'Code', 'Excerpt', 'Memo', 'Starred', 'How coded']);
    assert.deepEqual(seg[1], ['P01', 'P01', 'P01', '', 'T1', 'A', 'Alpha bravo charlie delta. Echo foxtrot golf hotel.', '', '', 'me']);
    assert.match(ITW.segmentsCsv(p), /"'=HYPERLINK\(""http:\/\/x""\)"/, 'a memo that looks like a formula is guarded');
    p.settings.anonymise = false;
    assert.deepEqual(ITW.parseCsv(ITW.segmentsCsv(p))[1].slice(0, 3), ['P01', 'interview-01.txt', 'Priya Lund']);
    assert.equal(ITW.codebookCsv(p), '﻿Theme,Code,Definition,Include when,Exclude when,Keywords,Colour,Excerpts,Participants\r\nT1,A,Code A means this.,,,,yellow,2,2\r\nT1,B,,,,,yellow,2,2\r\nT2,C,,,,,pink,2,2\r\n');
    p.notes[p.transcripts[0].id + '|th-t1'] = 'Priya was unhappy.';
    p.settings.anonymise = true;
    assert.deepEqual(ITW.parseCsv(ITW.matrixCsv(p)).slice(0, 2), [['Participant', 'Sector', 'T1 (excerpts)', 'T1 (summary)', 'T2 (excerpts)', 'T2 (summary)'], ['P01', 'Retail', '2', 'P01 was unhappy.', '1', '']]);
  });
  test('transcriptText with and without anonymising, and transcriptsZip', () => {
    const p = project([['interview-07 Priya.txt', 'Sam Ellery: [00:00:05] Thanks Priya.\n(00:00:09) Priya Lund: I work at Kestrelmoor Mutual. Call 07700 900412.\nSam Ellery: Why?\nPriya Lund: Because.']]);
    const t = p.transcripts[0];
    assert.equal(ITW.transcriptText(p, t, true), 'P07 transcript\r\nSource file: (withheld)\r\n\r\nInterviewer [0:05]: Thanks P07.\r\n\r\nP07 [0:09]: I work at [organisation]. Call [phone].\r\n\r\nInterviewer: Why?\r\n\r\nP07: Because.\r\n');
    assert.equal(ITW.transcriptText(p, t, false).split('\r\n').slice(0, 4).join('|'), 'Priya Lund transcript|Source file: interview-07 Priya.txt||Sam Ellery [0:05]: Thanks Priya.');
    ITW.addTranscript(p, 'interview-07 Priya.vtt', 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Sam>Hello?</v>');
    const anon = ITW.readZip(ITW.transcriptsZip(p, true)), named = ITW.readZip(ITW.transcriptsZip(p, false));
    assert.deepEqual(anon.names, ['P01.txt', 'P02.txt']);
    assert.deepEqual(named.names, ['interview-07 Priya.txt', 'interview-07 Priya-2.txt']);
    assert.ok(Buffer.from(anon.read('P02.txt')).toString().startsWith('﻿P02 transcript'));
  });
  test('findingsBlocks and codebookBlocks build a Word file with every theme as a heading', () => {
    const p = counted();
    const text = ITW.docxText(ITW.buildDocx(ITW.findingsBlocks(p), 'Findings'));
    ['Test study: findings draft', 'Method', 'T1', 'T2', '“Alpha bravo charlie delta. Echo foxtrot golf hotel.” (P01)'].forEach((s) => assert.ok(text.includes(s), s));
    const cbText = ITW.docxText(ITW.buildDocx(ITW.codebookBlocks(p), 'Codebook'));
    assert.ok(cbText.startsWith('Test study: codebook\nT1\nCode\nDefinition'));
  });
});

describe('the sample study', () => {
  const p = sampleProject();
  test('reads 8 transcripts in the expected formats, numbered P01 to P08 in order', () => {
    assert.deepEqual(p.transcripts.map((t) => [t.pid, t.file, t.format, t.name]), [
      ['P01', 'interview-01-priya-lund.vtt', 'vtt', 'Priya Lund'], ['P02', 'interview-02-northwold.vtt', 'vtt', 'Tom Achebe'],
      ['P03', 'Hannah Weir interview (otter).txt', 'speaker-time', 'Hannah Weir'], ['P04', 'Interview 4 Marcus Feld - Transcript.docx', 'docx', 'Marcus Feld'],
      ['P05', 'fenwright typed up FINAL v2.txt', 'labelled', 'Aisha Karim'], ['P06', 'interview-06-wexcombe.srt', 'srt', 'Daniel Osei'],
      ['P07', 'Interview 7 - Transcript.txt', 'timestamped', 'Elena Novak'], ['P08', 'interview-08-sugarloft-notes.md', 'labelled', 'Rob']]);
    assert.deepEqual(p.transcripts.map((t) => t.sentences.length), [35, 29, 33, 24, 25, 24, 19, 18]);
    assert.deepEqual(p.transcripts.map((t) => t.reader), ['vtt', 'vtt', 'speaker-time', 'speaker-time', 'labelled', 'srt', 'timestamped', 'labelled']);
    assert.ok(!p.transcripts[6].turns.some((u) => /Meeting ended/.test(u.text)), 'the Interview 7 footer is skipped');
    p.transcripts.forEach((t) => {
      assert.deepEqual(t.speakers.map((s) => s.role).sort(), ['interviewer', 'participant'], t.pid);
      assert.match(t.speakers.find((s) => s.role === 'interviewer').label, /^(Sam Ellery|Sam|Interviewer)$/, t.pid);
    });
  });
  test('the codebook, the coding, the participants and the second coder all load', () => {
    assert.deepEqual([p.codebook.codes.length, p.codebook.themes.length, p.segments.length], [15, 6, 49]);
    assert.ok(p.segments.every((s) => s.origin === 'imported'));
    assert.deepEqual(p.log.map((l) => [l.kind, l.note]).slice(8), [['codebook', '15 codes'], ['guide', '9 questions'], ['participants', '8 participants matched'], ['coding', '49 excerpts placed'], ['second coder', '43 quotes']]);
    assert.ok(p.second && p.second.items.length === 43);
    const ag = ITW.agreement(p);
    assert.deepEqual([ag.transcripts.length, ag.units, ag.pooled, ag.meanKappa, ag.disagreements.length], [8, 138, 0.5373, 0.5331, 39]);
    assert.deepEqual(ag.excerpts, { matched: 25, otherCode: 7, unmatched: 8, unmapped: 0 });
    const bf = p.second.before;
    assert.deepEqual([bf.pooled, bf.units, bf.disagreements.length, ITW.disagreements(p).length], [0.5373, 138, 39, 39]);
  });
  test('saturation, method paragraph and progress', () => {
    const s = ITW.saturation(p);
    assert.deepEqual([s.by, s.baseCodes, s.reachedBy, s.order.map((tid) => pidOf(p, tid)).join(' ')], ['interview date', 15, 4, 'P01 P02 P03 P04 P05 P06 P07 P08']);
    const meth = ITW.methodsParagraph(p);
    assert.ok(meth.startsWith('8 interview transcripts were analysed (median length 3 minutes, 327 words).'), meth);
    assert.match(meth, /new codes fell to 5% or less of the base after interview 4, in order of interview date\./);
    assert.match(meth, /pooled Cohen’s kappa of 0\.54 across codes \(moderate on the Landis and Koch scale\)\. Of 39 disagreements, 0 have been discussed and settled and 39 are still open\.$/);
    const pr = ITW.progress(p);
    assert.deepEqual([pr.participantSentences, pr.codedSentences, pr.unusedCodes, pr.cells, pr.openDisagreements], [138, 73, 0, 31, 39]);
  });
  test('the anonymised exports hold none of the names, organisations or contact details found', () => {
    const out = [ITW.segmentsCsv(p), ITW.findingsMarkdown(p)].concat(p.transcripts.map((t) => ITW.transcriptText(p, t, true))).join('\n');
    ['Priya', 'Achebe', 'Hannah', 'Marcus', 'Aisha', 'Karim', 'Daniel', 'Elena', 'Graham', 'Kestrelmoor', 'Fenwright', 'Brindlewick', 'Calderway', 'Sugarloft', 'Wexcombe Borough',
      'aisha.karim@', '07700 900412', 'Sam Ellery'].forEach((s) => assert.ok(!out.includes(s), s));
  });
});
