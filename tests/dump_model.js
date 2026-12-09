#!/usr/bin/env node
// Builds a project from a folder of files with the browser app's model and
// prints a canonical JSON summary. The Python companion prints the same
// summary with `python -m in_their_words dump`; tests/test_parity.py checks
// that the two agree.
//
// Usage: node tests/dump_model.js <folder> [--second <file name>]
'use strict';
const fs = require('fs');
const path = require('path');
const ITW = require('./load_model');

function readFolder(dir, secondName) {
  const files = [];
  function walk(d, rel) {
    fs.readdirSync(d).sort().forEach((n) => {
      const full = path.join(d, n);
      if (fs.statSync(full).isDirectory()) return walk(full, rel + n + '/');
      const lower = n.toLowerCase();
      const binary = /\.(docx|zip)$/.test(lower);
      const data = binary ? new Uint8Array(fs.readFileSync(full)) : ITW.decodeBytes(new Uint8Array(fs.readFileSync(full))).text;
      const f = { name: n, data };
      if (secondName && n === secondName) { f.role = 'second'; f.label = 'Second coder'; }
      files.push(f);
    });
  }
  walk(dir, '');
  return files;
}

function summary(p) {
  const pidOf = {};
  p.transcripts.forEach((t) => { pidOf[t.id] = t.pid; });
  const out = {};
  out.transcripts = p.transcripts.map((t) => ({
    pid: t.pid, file: t.file, name: t.name, format: t.format, reader: t.reader,
    speakers: t.speakers.map((s) => ({ label: s.label, aliases: s.aliases, role: s.role, words: s.words, turns: s.turns })),
    turns: t.turns.map((u) => ({ speaker: u.speaker, start: u.start, text: u.text, s0: u.s0, n: u.n })),
    sentences: t.sentences.map((s) => s.text),
    skipped: t.skipped.map((s) => s.text), warnings: t.warnings.map((w) => w.reason), decisions: t.decisions, noise: t.noise,
    lastTime: t.lastTime, words: t.words, attrs: t.attrs,
  }));
  out.redactions = p.redactions.map((r) => ({ text: r.text, kind: r.kind, replacement: r.replacement, on: r.on, count: r.count }));
  out.codebook = p.codebook;
  out.segments = p.segments.map((s) => ({ pid: pidOf[s.tid], from: s.from, to: s.to, code: s.code, origin: s.origin, memo: s.memo }));
  const cs = ITW.codeStats(p);
  out.codeStats = {};
  Object.keys(cs).forEach((k) => { out.codeStats[k] = { segments: cs[k].segments, caseCount: cs[k].caseCount, sentences: cs[k].sentences, words: cs[k].words }; });
  const ts = ITW.themeStats(p);
  out.themeStats = {};
  Object.keys(ts).forEach((k) => { out.themeStats[k] = { segments: ts[k].segments, caseCount: ts[k].caseCount, codes: ts[k].codes }; });
  const m = ITW.matrix(p, 'theme');
  out.matrix = { rows: m.rows.map((r) => pidOf[r]), cells: {} };
  Object.keys(m.cells).sort().forEach((k) => { const [tid, col] = k.split('|'); out.matrix.cells[pidOf[tid] + '|' + col] = m.cells[k].length; });
  out.cooccurrence = ITW.cooccurrence(p);
  out.groups = p.attributes.names.map((a) => ITW.groupCompare(p, a));
  const sat = ITW.saturation(p);
  sat.order = sat.order.map((t) => pidOf[t]);
  sat.per = sat.per.map((x) => ({ pid: pidOf[x.tid], codes: x.codes, fresh: x.fresh, cumulative: x.cumulative }));
  out.saturation = sat;
  out.checks = p.transcripts.map((t) => {
    const c = ITW.interviewChecks(p, t);
    return { pid: t.pid, interviewerWords: c.interviewerWords, participantWords: c.participantWords, interviewerShare: c.interviewerShare, questions: c.questions,
      closed: c.closed, closedShare: c.closedShare, leading: c.leading.map((x) => x.s), doubles: c.doubles.map((x) => x.s), longTurns: c.longTurns, minutes: c.minutes, flags: c.flags };
  });
  out.suggestions = ITW.suggestions(p).map((s) => ({ pid: pidOf[s.tid], s: s.s, code: s.code, terms: s.terms }));
  if (p.second) {
    out.second = {
      name: p.second.name, codeMap: p.second.codeMap,
      items: p.second.items.map((it) => ({ line: it.line, ref: it.ref, refPid: it.refTid ? pidOf[it.refTid] : null, theirCode: it.theirCode, status: it.status, score: it.score,
        pid: it.tid ? pidOf[it.tid] : null, from: it.from, to: it.to, elsewhere: it.elsewhere })),
      quoteCheck: ITW.quoteCheck(p),
      codeNames: p.second.codeNames,
      before: { pooled: p.second.before.pooled, pooledLabel: p.second.before.pooledLabel, units: p.second.before.units, disagreements: p.second.before.disagreements.length },
    };
    const ag = ITW.agreement(p);
    out.agreement = { transcripts: ag.transcripts.map((t) => pidOf[t]), units: ag.units, codes: ag.codes, pooled: ag.pooled, pooledAgreement: ag.pooledAgreement,
      meanKappa: ag.meanKappa, disagreements: ag.disagreements.map((d) => ({ pid: pidOf[d.tid], from: d.from, to: d.to, code: d.code, kind: d.kind })), open: ag.open, excerpts: ag.excerpts };
  }
  out.findings = ITW.findings(p).map((th) => ({ id: th.id, cases: th.cases, segments: th.segments, prevalence: th.prevalence, codes: th.codes,
    quotes: th.quotes.map((q) => ({ text: q.text, who: q.who, time: q.time, code: q.code })) }));
  out.guide = p.guide;
  const cov = ITW.guideCoverage(p);
  out.guideCoverage = {
    questions: cov.questions.map((q) => ({ id: q.id, asked: q.asked, of: q.of, missing: q.missing.map((t) => pidOf[t]) })),
    cases: cov.cases.map((c) => ({ pid: pidOf[c.tid], asked: c.asked, missing: c.missing, outOfOrder: c.outOfOrder, matches: c.matches })),
  };
  out.questionCodes = ITW.questionCodes(p);
  out.answers = (p.guide || []).map((q) => ITW.answersTo(p, q.id, true).map((a) => ({ pid: pidOf[a.tid], asked: a.asked, question: a.question, answer: a.answer, codes: a.codes })));
  out.search = ['budget funding', '"business case"', 'measur*', 'data', 'trust OR "the board"'].map((q) => {
    const r = ITW.search(p, q, {});
    return { q, terms: r.terms, cases: r.cases, hits: r.hits.map((h) => ({ pid: pidOf[h.tid], s: h.s, spans: h.spans, terms: h.terms, codes: h.codes, kwic: ITW.kwic(p, h, true, 40).parts })) };
  });
  out.map = ITW.thematicMap(p, { data: true });
  out.methods = ITW.methodsParagraph(p);
  out.files = {
    'segments.csv': ITW.segmentsCsv(p), 'codebook.csv': ITW.codebookCsv(p), 'matrix.csv': ITW.matrixCsv(p),
    'agreement.csv': ITW.agreementCsv(p), 'guide.csv': ITW.guideCsv(p), 'search.csv': ITW.searchCsv(p, 'budget funding', { interviewer: true }), 'quote-check.csv': ITW.quoteCheckCsv(p), 'findings.md': ITW.findingsMarkdown(p),
  };
  p.transcripts.forEach((t) => { out.files[t.pid + '.txt'] = ITW.transcriptText(p, t, true); });
  out.files['map.svg'] = ITW.thematicMap(p);
  out.progress = ITW.progress(p);
  // A coding pack, and a colleague's coding of it coming back as the second coder.
  const a = ITW.anonymisedCopy(p);
  out.pack = { name: a.name, transcripts: a.transcripts.map((t) => ({ pid: t.pid, file: t.file, speakers: t.speakers.map((s) => s.label), turns: t.turns.map((u) => u.text) })), codebook: ITW.codebookCsv(a) };
  const even = a.transcripts.filter((t, i) => i % 2 === 1);
  p.segments.forEach((s, i) => {
    const pid = pidOf[s.tid], t = even.find((x) => x.pid === pid);
    if (t && i % 3) a.segments.push({ tid: t.id, from: s.from, to: s.to, code: s.code, memo: '', star: false, origin: 'me' });
  });
  ITW.importSecondProject(p, JSON.stringify(a), 'Colleague');
  const ag = ITW.agreement(p);
  out.colleague = { items: p.second.items.map((it) => ({ pid: pidOf[it.tid], from: it.from, to: it.to, theirCode: it.theirCode, quote: it.quote })), warnings: p.second.warnings, pooled: ag.pooled, transcripts: ag.transcripts.map((t) => pidOf[t]) };
  return out;
}

if (require.main === module) {
  const args = process.argv.slice(2);
  const dir = args[0];
  const si = args.indexOf('--second');
  const p = ITW.buildFromFiles(readFolder(dir, si >= 0 ? args[si + 1] : null), 'Study');
  process.stdout.write(JSON.stringify(summary(p), null, 1) + '\n');
}

module.exports = { readFolder, summary };
