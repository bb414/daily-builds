'use strict';
// Searching every transcript, keyword in context, and coding the hits.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');

function study() {
  const p = ITW.newProject('Search test');
  ITW.addTranscript(p, 'interview-01.txt', 'Interviewer: How was the budget?\nAlex Moss: The budget was tight. We measured nothing before the pilot. The business case came later.\n' +
    'Interviewer: And funding?\nAlex Moss: Funding was one-off money. Alex Moss said we were measuring the wrong thing.');
  ITW.addTranscript(p, 'interview-02.txt', 'Interviewer: Tell me more.\nBea Hart: Our Business Case was never signed. Budgets were frozen.');
  const cb = ITW.parseCodebook('Theme,Code\nMoney,Funding\nValue,No baseline').codebook;
  ITW.mergeCodebook(p, cb);
  return p;
}

describe('reading a query', () => {
  test('words are alternatives, quotes keep a phrase together, a trailing star matches any ending, OR is ignored', () => {
    const q = ITW.parseQuery('budget OR "business case" measur* and');
    assert.deepEqual(q.map((t) => [t.text, t.seq, t.prefix]), [['budget', ['budget'], false], ['business case', ['busin', 'cas'], false], ['measur', ['measur'], true]]);
    assert.deepEqual(ITW.parseQuery('  '), []);
  });
});

describe('searching', () => {
  test('word endings are ignored, interviewer turns are left out unless asked for, and hits are marked', () => {
    const p = study();
    const r = ITW.search(p, 'budget funding');
    assert.deepEqual(r.hits.map((h) => [p.transcripts.findIndex((t) => t.id === h.tid), h.s]), [[0, 1], [0, 5], [1, 2]]);
    assert.equal(r.cases, 2);
    const first = ITW.transcriptById(p, r.hits[0].tid).sentences[r.hits[0].s].text;
    assert.equal(first.slice(r.hits[0].spans[0][0], r.hits[0].spans[0][1]), 'budget');
    assert.equal(ITW.search(p, 'budget', { interviewer: true }).hits.length, 3);
  });
  test('a phrase must appear in order, in any case; a prefix finds every ending', () => {
    const p = study();
    assert.equal(ITW.search(p, '"business case"').hits.length, 2);
    assert.equal(ITW.search(p, '"case business"').hits.length, 0);
    const m = ITW.search(p, 'measur*');
    assert.equal(m.hits.length, 2);
    assert.deepEqual(m.hits[0].terms, ['measur']);
  });
  test('keyword in context shortens long sides and hides names', () => {
    const p = study();
    const r = ITW.search(p, 'measuring');
    assert.equal(r.hits.length, 2, 'measuring also finds measured');
    const k = ITW.kwic(p, r.hits[1], true, 60);
    assert.equal(k.pid, 'P01');
    assert.deepEqual(k.parts.map((x) => x.hit), [false, true, false]);
    assert.equal(k.parts[1].text, 'measuring');
    assert.equal(k.parts[0].text, 'P01 said we were ');
    const short = ITW.kwic(p, r.hits[1], true, 12);
    assert.equal(short.parts[0].text, String.fromCharCode(0x2026) + 'we were ');
  });
  test('coding the hits adds one-sentence excerpts and skips sentences that already have the code', () => {
    const p = study();
    const code = p.codebook.codes.find((c) => c.name === 'Funding').id;
    const r = ITW.search(p, 'budget funding');
    assert.equal(ITW.codeHits(p, r.hits.slice(0, 1), code), 1);
    assert.equal(ITW.codeHits(p, r.hits, code), 2);
    assert.ok(p.segments.every((s) => s.origin === 'search'));
    assert.deepEqual(ITW.search(p, 'budget').hits.map((h) => h.codes), [[code], [code]]);
  });
  test('the results table and an empty search', () => {
    const p = study();
    const csv = ITW.searchCsv(p, 'budget');
    assert.ok(csv.startsWith('﻿Participant,Time,Sentence,Matched,Codes already on it\r\nP01,,The budget was tight.,budget,\r\n'));
    assert.ok(!csv.includes('Alex'));
    assert.deepEqual(ITW.search(p, '').hits, []);
  });
});
