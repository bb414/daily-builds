// Shared helpers for the model tests (not a test file itself).
'use strict';
const path = require('path');
const ITW = require('./load_model');
const { readFolder } = require('./dump_model');

const SAMPLE = path.join(__dirname, '..', 'sample');

// A project built from [file name, text] pairs.
function project(files, name) {
  const p = ITW.newProject(name || 'Test study');
  files.forEach(([n, t]) => ITW.addTranscript(p, n, t));
  return p;
}
function withCodebook(p, csv) { ITW.mergeCodebook(p, ITW.parseCodebook(csv).codebook); return p; }
function tidOf(p, pid) { return p.transcripts.find((t) => t.pid === pid).id; }
function pidOf(p, tid) { return p.transcripts.find((t) => t.id === tid).pid; }
function roles(t) { return t.speakers.map((s) => [s.label, s.role]); }
function said(t) { return t.turns.map((u) => [ITW.speakerOf(t, u.speaker).label, u.text]); }
function read(name, text) { return ITW.parseTranscript(name, text); }

// The sample folder, with the second coder's file marked as the dump tool does.
function sampleProject() { return ITW.buildFromFiles(readFolder(SAMPLE, 'assistant-coding.csv'), 'Study'); }

// A minimal Word file: each paragraph is a string or an array of runs split by line breaks.
function docx(paragraphs) {
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const body = paragraphs.map((para) => '<w:p>' + [].concat(para).map((r) => '<w:r><w:t xml:space="preserve">' + esc(r) + '</w:t></w:r>').join('<w:r><w:br/></w:r>') + '</w:p>').join('');
  return ITW.makeZip([
    { name: '[Content_Types].xml', data: '<?xml version="1.0"?><Types/>' },
    { name: 'word/document.xml', data: '<?xml version="1.0"?><w:document xmlns:w="urn:w"><w:body>' + body + '</w:body></w:document>' },
  ]);
}

// Ten numbered participant sentences in two answers; sentence 0 and 6 are the interviewer's.
// 0 What happened? | 1 Alpha .. 5 Echo | 6 And? | 7 Foxtrot .. 11 Juliet
const TINY_WORDS = ['Alpha one.', 'Bravo two.', 'Charlie three.', 'Delta four.', 'Echo five.', 'Foxtrot six.', 'Golf seven.', 'Hotel eight.', 'India nine.', 'Juliet ten.'];
function tinyProject() {
  const p = project([['interview-01.txt', 'Interviewer: What happened?\nPriya Lund: ' + TINY_WORDS.slice(0, 5).join(' ') + '\nInterviewer: And?\nPriya Lund: ' + TINY_WORDS.slice(5).join(' ')]], 'Tiny');
  return withCodebook(p, 'Theme,Code\nMoney,Cost\nMoney,Owner\n');
}

// A seeded random number generator so the garbage tests repeat exactly.
function rng(seed) { let s = seed; return () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; }; }

module.exports = { ITW, SAMPLE, project, withCodebook, tidOf, pidOf, roles, said, read, sampleProject, docx, tinyProject, rng };
