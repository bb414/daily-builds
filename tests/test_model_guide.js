'use strict';
// The interview guide: reading it, matching questions to interviewer turns,
// coverage, answers side by side and hand-set matches.
const { test, describe } = require('node:test');
const assert = require('node:assert/strict');
const ITW = require('./load_model');
const { readFolder } = require('./dump_model');

function study(text) {
  const p = ITW.newProject('Guide test');
  ITW.addTranscript(p, 'interview-01.txt', text);
  return p;
}
const T1 = 'Interviewer: Could you tell me about your role?\nAlex Moss: I run the warehouse.\n' +
  'Interviewer: How did staff respond to the new scanners?\nAlex Moss: They hated them at first. Then they got used to them.\n' +
  'Interviewer: Why?\nAlex Moss: Because the old ones kept breaking.\nInterviewer: Anything else to add?\nAlex Moss: No.';

describe('reading a guide', () => {
  test('numbered, bulleted and Q-labelled questions; prompts and headings are left out', () => {
    const g = ITW.parseGuide('Interview guide for the study\n\n1. Tell me about your role.\n- How did staff respond?\n   Prompt: and managers?\nQ3: Anything else?\nProbe: say more\n');
    assert.deepEqual(g.guide.map((q) => q.text), ['Tell me about your role.', 'How did staff respond?', 'Anything else?']);
    assert.deepEqual(g.guide.map((q) => q.id), ['q1', 'q2', 'q3']);
    assert.equal(g.warnings.length, 1);
    assert.match(g.warnings[0].reason, /heading/);
  });
  test('a CSV guide with question and topic columns', () => {
    const g = ITW.parseGuide('Topic,Question\nIntro,Tell me about your role\nPeople,How did staff respond?\nPeople,\n');
    assert.deepEqual(g.guide.map((q) => [q.text, q.topic]), [['Tell me about your role', 'Intro'], ['How did staff respond?', 'People']]);
    assert.equal(g.warnings.length, 1);
  });
  test('unnumbered lines without a question mark are headings', () => {
    assert.equal(ITW.parseGuide('Section one\nWhat happened next?').guide.length, 1);
  });
});

describe('matching the guide to what was asked', () => {
  test('questions are matched to the turns that ask them, with the answers up to the next guide question', () => {
    const p = study(T1);
    p.guide = ITW.parseGuide('1. Tell me about your role.\n2. How did staff respond to the tool?\n3. What would you do differently?\n4. Is there anything else you would like to add?').guide;
    const t = p.transcripts[0];
    const m = ITW.matchGuide(p, t);
    assert.equal(m.q1.turn, 0);
    assert.equal(m.q2.turn, 2);
    assert.equal(m.q3, undefined);
    assert.equal(m.q4.turn, 6);
    // The probe "Why?" and its answer belong to question 2.
    assert.deepEqual(m.q2.answer, [3, 5]);
    const cov = ITW.guideCoverage(p);
    assert.deepEqual(cov.questions.map((q) => q.asked), [1, 1, 0, 1]);
    assert.deepEqual(cov.cases[0].missing, ['q3']);
    const a = ITW.answersTo(p, 'q2', false);
    assert.equal(a[0].answer, 'They hated them at first. Then they got used to them. Because the old ones kept breaking.');
    assert.equal(ITW.answersTo(p, 'q3', false)[0].asked, false);
  });
  test('a match set by hand wins, and -1 marks a question as not asked', () => {
    const p = study(T1);
    p.guide = ITW.parseGuide('1. Tell me about your role.\n2. How did staff respond to the tool?').guide;
    const tid = p.transcripts[0].id;
    ITW.setGuideMatch(p, tid, 'q2', 4);
    let m = ITW.matchGuide(p, p.transcripts[0]);
    assert.equal(m.q2.turn, 4);
    assert.equal(m.q2.set, true);
    ITW.setGuideMatch(p, tid, 'q1', -1);
    m = ITW.matchGuide(p, p.transcripts[0]);
    assert.equal(m.q1, undefined);
    ITW.setGuideMatch(p, tid, 'q1', null);
    assert.equal(ITW.matchGuide(p, p.transcripts[0]).q1.turn, 0);
    const back = ITW.fromJson(ITW.toJson(p));
    assert.equal(ITW.matchGuide(back, back.transcripts[0]).q2.turn, 4);
  });
  test('scores reward covering the guide question’s words', () => {
    assert.ok(ITW.guideScore('How did staff respond to the tool?', 'How did your staff respond to the tool?') > 0.8);
    assert.ok(ITW.guideScore('How did staff respond to the tool?', 'What about funding?') < 0.4);
    assert.equal(ITW.guideScore('', 'anything'), 0);
  });
});

describe('the guide in the sample study', () => {
  const p = ITW.buildFromFiles(readFolder(require('path').join(__dirname, '..', 'sample'), 'assistant-coding.csv'), 'Sample');
  test('the guide file is recognised by its name and read', () => {
    assert.equal(p.guide.length, 9);
    assert.ok(p.log.some((l) => l.kind === 'guide' && l.note === '9 questions'));
  });
  test('coverage shows the interviews that drifted from the guide', () => {
    const cov = ITW.guideCoverage(p);
    assert.deepEqual(cov.questions.map((q) => q.asked), [8, 8, 6, 6, 3, 6, 3, 1, 4]);
    const p06 = cov.cases.find((c) => ITW.transcriptById(p, c.tid).pid === 'P06');
    assert.deepEqual(p06.missing, ['q3', 'q4', 'q5', 'q6', 'q8', 'q9']);
  });
  test('codes in the answers to each question, and the question-by-question CSV', () => {
    const qc = ITW.questionCodes(p);
    assert.ok(qc.q3['c-benefits-hard-to-measure'] >= 4);
    const csv = ITW.guideCsv(p);
    assert.ok(csv.startsWith('﻿Question,P01,P02,P03,P04,P05,P06,P07,P08\r\n'));
    assert.ok(csv.includes('(not asked)'));
    assert.ok(!csv.includes('Priya'));
  });
});
