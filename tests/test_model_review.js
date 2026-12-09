'use strict';
// Problems found by the fresh-eyes review, each with the test that would have caught it.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');

const TALK = 'Interviewer: How did the repair go?\n' +
  'Callum Price: I took it to Chainwheel Cycles on Leith Walk. I didn\'t get a quote first, and the bill was a shock.\n' +
  'Interviewer: What mattered most?\n' +
  'Callum Price: Price, mostly. Price was the main thing, and Tomasz there was kind about it.\n';

function study() {
  const p = ITW.newProject('Review');
  ITW.addTranscript(p, 'callum.txt', TALK);
  ITW.addTranscript(p, 'second.txt', 'Interviewer: Hello?\nSiobhan Kerr: The shop was fine. They fixed it the same day.\n');
  return p;
}

describe('files that are not transcripts', () => {
  test('an empty file, a picture and a PDF with the wrong name are refused with a reason', () => {
    const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10, 0, 0, 0, 13]);
    const pdf = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 0x31, 0x2e, 0x37, 10]);
    assert.equal(ITW.fileProblem('a.txt', ''), 'The file is empty.');
    assert.equal(ITW.fileProblem('a.txt', ' \n \n'), 'The file is empty.');
    assert.match(ITW.fileProblem('shot.txt', png), /picture/);
    assert.match(ITW.fileProblem('shot.txt', ITW.decodeBytes(png).text), /picture/);
    assert.match(ITW.fileProblem('notes.docx', pdf), /^This is a PDF/);
    assert.match(ITW.fileProblem('notes.txt', pdf), /^This is a PDF/);
    assert.match(ITW.fileProblem('notes.docx', new Uint8Array([1, 2, 3])), /not a Word file/);
    assert.match(ITW.fileProblem('x.txt', '\u0001\u0002\u0003abc\u0004\u0005'), /not a text file/);
    assert.equal(ITW.fileProblem('a.txt', 'Sam: Hello.'), '');
    assert.equal(ITW.fileProblem('a.docx', new Uint8Array([0x50, 0x4b, 3, 4])), '');
  });
  test('refused files take no P number, so the real interview stays P01', () => {
    const p = ITW.buildFromFiles([{ name: 'a-empty.txt', data: '' }, { name: 'b-empty.vtt', data: 'WEBVTT\n\n' },
      { name: 'c.txt', data: 'Interviewer: How?\nPriya: Fine.\nInterviewer: Why?\nPriya: Because.' }], 'G');
    assert.deepEqual(p.transcripts.map((t) => [t.file, t.pid]), [['c.txt', 'P01']]);
    assert.deepEqual(p.log.map((l) => [l.file, l.kind]), [['a-empty.txt', 'error'], ['b-empty.vtt', 'error'], ['c.txt', 'transcript']]);
    assert.equal(p.log[0].note, 'The file is empty.');
    assert.equal(p.log[1].note, 'No speech found in this file, so it was not added.');
  });
});

describe('codebooks with their own column names', () => {
  const CSV = 'Area,Tag,What we mean,Use it when,Do not use when,Trigger words,Owner\n' +
    'Trust,Fixed the same day,Repair finished on the day it came in,They say it was done that day,Only promised,same day; today,Ali\n';
  test('is recognised as a codebook, not participant details', () => {
    assert.equal(ITW.classify('codes.csv', CSV), 'codebook');
    assert.equal(ITW.classify('people.csv', 'Name,Role,Sector\nAli,Owner,Retail\n'), 'participants');
    assert.equal(ITW.classify('book.csv', 'Name,Definition,Keywords\nTrust,Feeling safe,trust\n'), 'codebook');
  });
  test('every column is read, and the one left over is named in a warning', () => {
    const r = ITW.parseCodebook(CSV);
    assert.deepEqual(r.codebook.themes.map((t) => t.name), ['Trust']);
    const c = r.codebook.codes[0];
    assert.deepEqual([c.name, c.definition, c.include, c.exclude, c.keywords], ['Fixed the same day', 'Repair finished on the day it came in', 'They say it was done that day', 'Only promised', ['same day', 'today']]);
    assert.equal(r.warnings.length, 1);
    assert.equal(r.warnings[0].text, 'Owner');
    assert.match(r.warnings[0].reason, /^This column was not used/);
  });
  test('"Do not use when" is never read as the include column', () => {
    const r = ITW.parseCodebook('Code,Do not use when,Use when\nA,never,always\n');
    assert.deepEqual([r.codebook.codes[0].include, r.codebook.codes[0].exclude], ['always', 'never']);
  });
});

describe('quotes from a coding pack', () => {
  test('a quote copied from the pack, with "[redacted]" or a pseudonym in it, is word for word', () => {
    const p = study();
    ITW.addRedaction(p, 'Chainwheel Cycles', '[redacted]');
    ITW.importSecondCoder(p, 'Participant,Code,Quote\n' +
      'P01,Shop,"I took it to [redacted] on Leith Walk."\n' +
      'P01,Shop,"Price, mostly. Price was the main thing, and Tomasz there was kind about it."\n' +
      'P02,Speed,"They fixed it the same day."\n', 'Colleague');
    assert.deepEqual(p.second.items.map((it) => it.status), ['exact', 'exact', 'exact']);
  });
  test('the quote check CSV hides names in every column while pseudonyms are on', () => {
    const p = study();
    ITW.addRedaction(p, 'Chainwheel Cycles', '[shop]');
    ITW.importSecondCoder(p, 'Participant,Code,Quote\nCallum Price,Shop,"I took it to Chainwheel Cycles and the bill came as a real shock because I hadn\'t been given a quote."\n', 'Colleague');
    p.settings.anonymise = true;
    const csv = ITW.quoteCheckCsv(p);
    assert.doesNotMatch(csv, /Chainwheel|Callum/);
    assert.match(csv, /\[shop\]/);
    p.settings.anonymise = false;
    assert.match(ITW.quoteCheckCsv(p), /Chainwheel/);
  });
});

describe('names that are also words', () => {
  test('a surname that is an everyday word is found but left unticked; the full name is still hidden', () => {
    const p = study();
    const byText = {};
    p.redactions.forEach((e) => { byText[e.text] = e; });
    assert.equal(byText.Price.on, false);
    assert.match(byText.Price.reason, /everyday word/);
    assert.equal(byText.Callum.on, true);
    assert.equal(ITW.redact(p, 'Callum Price said: Price, mostly.'), 'P01 said: Price, mostly.');
  });
});

describe('thematic map', () => {
  test('a theme box is wide enough for its "N of M people" line', () => {
    const p = study();
    ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code\nTrust,Kind staff\n').codebook);
    const t = p.transcripts[0];
    ITW.addCoding(p, t.id, t.sentences.length - 1, t.sentences.length - 1, p.codebook.codes[0].id, 'me');
    const svg = ITW.thematicMap(p);
    const m = svg.match(/<rect x="[^"]+" y="[^"]+" width="([\d.]+)" height="\d+" rx="4" fill="#(?!0b1934)/);
    assert.ok(+m[1] >= '1 of 2 people'.length * 6.4 + 28, 'box width ' + m[1]);
  });
});

describe('separator lines', () => {
  test('dashes, stars and page numbers between turns are skipped, not stuck onto speech', () => {
    const text = 'Interviewer: How is it going?\nAlex: Fine thanks, the rota is a mess.\n-----\n***\n[page 2]\nInterviewer: Why?\nAlex: Nobody owns it.\n====\nPage 3 of 4\n';
    const t = ITW.parseTranscript('typed.txt', text);
    assert.deepEqual(t.turns.map((u) => u.text), ['How is it going?', 'Fine thanks, the rota is a mess.', 'Why?', 'Nobody owns it.']);
    assert.deepEqual(t.skipped.map((s) => s.text), ['-----', '***', '[page 2]', '====', 'Page 3 of 4']);
    assert.ok(t.skipped.every((s) => s.reason === 'A separator or page number, not speech'));
    const u = ITW.parseTranscript('otter.txt', 'Sam  0:01\nHow?\n-----\nPriya  0:05\nFine.\nSam  0:09\nGood.\n*****\nPriya  0:12\nYes.\n');
    assert.deepEqual(u.turns.map((x) => x.text), ['How?', 'Fine.', 'Good.', 'Yes.']);
  });
});
