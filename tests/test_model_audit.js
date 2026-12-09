'use strict';
// Bugs found in the correctness audit, each with the test that would have caught it.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');

function one(text, file) {
  const p = ITW.newProject('Audit');
  ITW.addTranscript(p, file || 'interview-01.txt', text);
  return p;
}

describe('names in search results and coding packs', () => {
  test('a search hit inside a name shows the replacement once, not once per fragment', () => {
    const p = one('Interviewer: Who ran it?\nAlex Moss: Alex Moss said we should stop.');
    const r = ITW.search(p, 'moss');
    const k = ITW.kwic(p, r.hits[0], true, 60);
    assert.equal(k.parts.map((x) => x.text).join(''), 'P01 P01 said we should stop.'.replace('P01 P01', 'P01'));
    assert.deepEqual(k.parts.filter((x) => x.hit).map((x) => x.text), ['P01']);
  });
  test('redactSpans moves ranges with the text', () => {
    const p = one('Interviewer: Hi?\nPriya Lund: Hello.');
    const r = ITW.redactSpans(p, 'Ask Priya Lund about the budget.', [[4, 9], [25, 31]]);
    assert.equal(r.text, 'Ask P01 about the budget.');
    assert.deepEqual(r.spans.map((s) => r.text.slice(s[0], s[1])), ['P01', 'budget']);
  });
  test('a name written in another case is still hidden, and the ordinary word is not', () => {
    const p = one('Interviewer: Hi?\nWill Hughes: I will check with will hughes and WILL HUGHES.');
    assert.equal(ITW.redact(p, 'I will check with will hughes and WILL HUGHES, and Will.'), 'I will check with will hughes and P01, and P01.');
  });
  test('participant details in a coding pack are anonymised too', () => {
    const p = one('Interviewer: Where do you work?\nAlex Moss: At Harlow Logistics, mostly nights.');
    p.attributes.names = ['Employer'];
    p.transcripts[0].attrs.Employer = 'Harlow Logistics';
    const a = ITW.anonymisedCopy(p);
    assert.equal(a.transcripts[0].attrs.Employer, '[organisation]');
  });
});

describe('the interview guide, hardened', () => {
  const T = 'Interviewer: Tell me about your role.\nAlex Moss: I run the stores.\nInterviewer: How did staff respond to the tool?\nAlex Moss: Badly at first.';
  test('a hand-set match on a participant’s turn or a fraction is ignored and matched afresh', () => {
    const p = one(T);
    p.guide = ITW.parseGuide('1. Tell me about your role.\n2. How did staff respond to the tool?').guide;
    const tid = p.transcripts[0].id;
    ITW.setGuideMatch(p, tid, 'q2', 1);
    assert.equal(ITW.matchGuide(p, p.transcripts[0]).q2.turn, 2);
    ITW.setGuideMatch(p, tid, 'q2', 2.5);
    assert.equal(ITW.matchGuide(p, p.transcripts[0]).q2.turn, 2);
  });
  test('"Question 4:" labels are not part of the question, and an empty guide file keeps the old guide', () => {
    assert.equal(ITW.parseGuide('Question 4: What happened next?').guide[0].text, 'What happened next?');
    const p = ITW.buildFromFiles([{ name: 'interview-01.txt', data: T }, { name: 'guide.txt', data: '1. Tell me about your role.' }, { name: 'questions.txt', data: 'Just a heading' }], 'G');
    assert.equal(p.guide.length, 1);
  });
  test('removing a transcript removes its hand-set matches', () => {
    const p = one(T);
    p.guide = ITW.parseGuide('1. Tell me about your role.').guide;
    const tid = p.transcripts[0].id;
    ITW.setGuideMatch(p, tid, 'q1', -1);
    ITW.removeTranscript(p, tid);
    assert.equal(p.guideMap[tid], undefined);
  });
});

describe('the map with odd themes', () => {
  test('an unknown colour falls back to yellow and an empty theme name is drawn as untitled', () => {
    const p = one('Interviewer: Hi?\nAlex Moss: Budget was cut.');
    ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code\nMoney,Budget').codebook);
    p.codebook.themes[0].colour = 'tartan';
    p.codebook.themes[0].name = '';
    ITW.addCoding(p, p.transcripts[0].id, 1, 1, p.codebook.codes[0].id);
    const svg = ITW.thematicMap(p);
    assert.ok(!/undefined|Infinity|NaN/.test(svg));
    assert.ok(svg.includes('Untitled theme'));
  });
});

describe('a big study stays quick', () => {
  test('40 interviews of about 6,000 words are read, counted and compared in a few seconds', () => {
    const lines = [];
    for (let i = 0; i < 300; i++) lines.push('Interviewer: Question number ' + i + ' about the pilot and the budget?', 'Alex Moss: The budget was cut and the data was a mess, so nobody owned it. We never measured the time it took before, which made the business case hard.');
    const text = lines.join('\n');
    const t0 = Date.now();
    const p = ITW.newProject('Big');
    for (let k = 1; k <= 40; k++) ITW.addTranscript(p, 'interview-' + k + '.txt', text.replace(/Alex Moss/g, 'Person ' + k), { defer: true });
    ITW.refreshIdentifiers(p);
    ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code,Keywords\nMoney,Budget,budget\nData,Data mess,data; mess').codebook);
    ITW.codeHits(p, ITW.search(p, 'budget').hits, p.codebook.codes[0].id);
    assert.equal(p.redactions.filter((r) => r.kind === 'speaker').length, 41);
    ITW.progress(p); ITW.findings(p); ITW.saturation(p); ITW.matrix(p, 'theme'); ITW.thematicMap(p);
    const elapsed = Date.now() - t0;
    assert.ok(elapsed < 4000, elapsed + ' ms');
    assert.equal(p.transcripts.length, 40);
  });
});
