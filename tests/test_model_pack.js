'use strict';
// A coding pack for a colleague, and their saved project back as the second coder.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');

function study() {
  const p = ITW.newProject('Pack test');
  ITW.addTranscript(p, 'interview-01.txt', 'Interviewer: Tell me about your role.\nPriya Lund: I work at Kestrelmoor Mutual. Our budget was cut. Nobody owned it after the pilot.');
  ITW.addTranscript(p, 'interview-02.txt', 'Interviewer: And you?\nTom Achebe: The data was a mess. We had no baseline.');
  ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code\nMoney,Budget\nOwnership,No owner\nData,Data mess').codebook);
  const code = (n) => p.codebook.codes.find((c) => c.name === n).id;
  ITW.addCoding(p, p.transcripts[0].id, 2, 2, code('Budget'));
  ITW.addCoding(p, p.transcripts[0].id, 3, 3, code('No owner'));
  ITW.addCoding(p, p.transcripts[1].id, 1, 1, code('Data mess'));
  return { p, code };
}

describe('the coding pack', () => {
  test('the anonymised copy keeps every sentence in place but no names, coding or notes', () => {
    const { p } = study();
    p.notes[p.transcripts[0].id + '|th-money'] = 'Mentions Priya';
    const a = ITW.anonymisedCopy(p);
    assert.equal(a.segments.length, 0);
    assert.deepEqual(a.notes, {});
    assert.equal(a.redactions.length, 0);
    assert.deepEqual(a.transcripts.map((t) => t.sentences.length), p.transcripts.map((t) => t.sentences.length));
    const all = JSON.stringify(a.transcripts);
    ['Priya', 'Lund', 'Kestrelmoor', 'Tom', 'Achebe', 'interview-01.txt'].forEach((w) => assert.ok(!all.includes(w), w));
    assert.deepEqual(a.transcripts[0].speakers.map((s) => s.label), ['Interviewer', 'P01']);
    assert.equal(a.pack.from, 'Pack test');
  });
  test('the pack holds instructions, a starter project that opens, the codebook, a template and one text file per transcript', () => {
    const { p } = study();
    const z = ITW.readZip(ITW.codingPack(p));
    assert.deepEqual(z.names, ['README.txt', 'starter-project.itw.json', 'codebook.csv', 'coding-template.csv', 'transcripts/P01.txt', 'transcripts/P02.txt']);
    const starter = ITW.fromJson(ITW.decodeBytes(z.read('starter-project.itw.json')).text);
    assert.equal(starter.pack.from, 'Pack test');
    assert.equal(starter.codebook.codes.length, 3);
    const t1 = ITW.decodeBytes(z.read('transcripts/P01.txt')).text;
    assert.match(t1, /P01: I work at \[organisation\]\./);
    assert.match(ITW.decodeBytes(z.read('README.txt')).text, /second coder/);
  });
});

describe('a colleague’s project as the second coder', () => {
  test('their excerpts are placed by participant and sentence, and agreement is worked out', () => {
    const { p, code } = study();
    const a = ITW.anonymisedCopy(p);
    a.segments.push({ tid: a.transcripts[0].id, from: 2, to: 2, code: code('Budget'), memo: 'cut', star: false, origin: 'me' });
    a.segments.push({ tid: a.transcripts[1].id, from: 2, to: 2, code: code('Data mess'), memo: '', star: false, origin: 'me' });
    ITW.importSecondProject(p, ITW.toJson(a), 'Colleague');
    assert.equal(p.second.source, 'project');
    assert.deepEqual(p.second.items.map((i) => [i.ref, i.from, i.status, i.theirCode, i.memo]), [['P01', 2, 'exact', 'Budget', 'cut'], ['P02', 2, 'exact', 'Data mess', '']]);
    assert.ok(p.second.items.every((i) => !/Priya|Tom/.test(i.quote)));
    const ag = ITW.agreement(p);
    assert.equal(ag.transcripts.length, 2);
    assert.ok(ag.pooled !== null && ag.pooled < 1);
    assert.ok(p.second.before.disagreements.length >= 2);
  });
  test('transcripts that are missing or have a different number of sentences are left out with a reason', () => {
    const { p, code } = study();
    const a = ITW.anonymisedCopy(p);
    a.transcripts[1].sentences.push({ turn: 1, text: 'Extra.' });
    a.transcripts[0].pid = 'P09';
    a.segments.push({ tid: a.transcripts[0].id, from: 1, to: 1, code: code('Budget'), memo: '', star: false, origin: 'me' });
    ITW.importSecondProject(p, ITW.toJson(a), 'Colleague');
    assert.equal(p.second.items.length, 0);
    assert.equal(p.second.warnings.length, 2);
    assert.match(p.second.warnings[0].reason, /No transcript P09/);
    assert.match(p.second.warnings[1].reason, /sentences/);
  });
  test('a file that is not a project is refused', () => {
    const { p } = study();
    assert.throws(() => ITW.importSecondProject(p, '{"app":"other"}', 'X'), /not saved by In their words/);
  });
});
