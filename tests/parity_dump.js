'use strict';
// Print a canonical JSON summary of one deck's review, so tests/test_parity.py
// can compare src/model.js with the Python companion (ghostdeck/dump.py).
//
//   node tests/parity_dump.js FILE [SETTINGS_JSON]
//
// A DeckError is reported as {code, message}; any other failure as
// {code: 'crash'}, because the two languages word those differently.
var fs = require('fs');
var path = require('path');
var M = require(path.join(__dirname, '..', 'src', 'model.js'));

function failure(e) {
  return e && e.deckError ? { code: e.code, message: e.message } : { code: 'crash', message: '' };
}

function attempt(fn) {
  try { return fn(); } catch (e) { return { error: failure(e) }; }
}

function dump(file, settings) {
  var bytes = new Uint8Array(fs.readFileSync(file));
  var deck;
  try { deck = M.readAny(bytes, path.basename(file)); } catch (e) { return { error: failure(e) }; }
  var out = {
    deck: { kind: deck.kind, name: deck.name, title: deck.title, sectionSource: deck.sectionSource, warnings: deck.warnings }
  };
  var a;
  try { a = M.analyse(deck, settings); } catch (e) { out.error = failure(e); return out; }
  out.slides = a.slides.map(function (s) {
    return {
      n: s.n, title: s.title, titleSource: s.titleSource, role: s.role, verdict: s.verdict, verdictWhy: s.verdictWhy,
      hidden: s.hidden, inAppendix: s.inAppendix, presented: s.presented, section: s.section, words: s.words,
      notesWords: s.notesWords, tables: s.tables, charts: s.charts, images: s.images, sources: s.sources, backed: s.backed
    };
  });
  out.sections = a.sections;
  out.issues = a.issues.map(function (it) {
    return { id: it.id, check: it.check, area: it.area, label: it.label, severity: it.severity, slide: it.slide, slides: it.slides, message: it.message, fix: it.fix, detail: it.detail || null };
  });
  var t = a.timing;
  out.timing = {
    rows: t.rows.map(function (r) { return { n: r.n, secs: r.secs, start: r.start, speaker: r.speaker, fromNotes: r.fromNotes }; }),
    total: t.total, limit: t.limit, over: t.over, cuts: t.cuts, speakers: t.speakers, speakersFromDeck: t.speakersFromDeck
  };
  out.storyline = { readAcross: a.storyline.readAcross, flow: a.storyline.flow };
  out.summary = a.summary;
  out.figures = a.figures;
  out.brief = a.brief;
  out.issuesCsv = attempt(function () { return M.issuesCsv(a, {}); });
  out.storylineMarkdown = attempt(function () { return M.storylineMarkdown(a, {}); });
  out.execSummary = attempt(function () { return M.execSummary(a, {}); });
  out.runSheetCsv = attempt(function () { return M.runSheetCsv(a); });
  out.titleHelp = deck.slides.map(function (s) { return { n: s.n, help: M.titleHelp(deck, s.n) }; });
  return out;
}

if (require.main === module) {
  var settings = process.argv[3] ? JSON.parse(process.argv[3]) : {};
  process.stdout.write(JSON.stringify(dump(process.argv[2], settings)) + '\n');
}

module.exports = { dump: dump };
