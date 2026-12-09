'use strict';
// The thematic map: a fixed layout drawn from the coding.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');
const { readFolder } = require('./dump_model');
const path = require('path');

describe('the thematic map', () => {
  const p = ITW.buildFromFiles(readFolder(path.join(__dirname, '..', 'sample'), 'assistant-coding.csv'), 'Why <AI> pilots stall & more');
  test('every theme and every used code is placed, codes on the left and right only', () => {
    const d = ITW.thematicMap(p, { data: true });
    assert.equal(d.themes.length, 6);
    assert.equal(d.codes.length, 15);
    assert.ok(d.codes.every((c) => Math.abs(Math.cos(c.angle)) > 0.4), 'no labels at the very top or bottom');
    assert.ok(d.codes.every((c) => c.x > 0 && c.x < d.width && c.y > 70 && c.y < d.height));
    assert.deepEqual(d.themes.map((t) => t.name).slice(0, 2), ['Value nobody could show', 'Nobody owns it after the pilot']);
    const big = d.codes.find((c) => c.name === 'Benefits hard to measure');
    const small = d.codes.find((c) => c.name === 'Sponsor moved on');
    assert.ok(big.r > small.r);
    assert.ok(d.links.every((l) => l.turns >= 2));
  });
  test('the same coding always draws the same picture, with names escaped', () => {
    const a = ITW.thematicMap(p), b = ITW.thematicMap(p);
    assert.equal(a, b);
    assert.match(a, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" viewBox="0 0 1200 780"/);
    assert.ok(a.includes('Why &lt;AI&gt; pilots stall &amp; more'));
    assert.ok(a.includes('stroke-dasharray'));
    assert.ok(a.trim().endsWith('</svg>'));
  });
  test('a study with one theme puts it in the middle; an empty study still draws', () => {
    const q = ITW.newProject('One');
    ITW.addTranscript(q, 'interview-01.txt', 'Interviewer: Hi?\nAlex Moss: Budget was cut. Nobody owned it.');
    ITW.mergeCodebook(q, ITW.parseCodebook('Theme,Code\nMoney,Budget').codebook);
    ITW.addCoding(q, q.transcripts[0].id, 1, 1, q.codebook.codes[0].id);
    const d = ITW.thematicMap(q, { data: true });
    assert.deepEqual([d.themes[0].x, d.themes.length, d.codes.length], [600, 1, 1]);
    assert.match(ITW.thematicMap(ITW.newProject('Empty')), /<\/svg>$/);
  });
  test('wrapping labels keeps whole words', () => {
    assert.deepEqual(ITW.wrapWords('Hard to connect to existing systems (3)', 22), ['Hard to connect to', 'existing systems (3)']);
  });
});
