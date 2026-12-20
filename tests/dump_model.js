// Runs the browser app's model on files and prints everything it decided as
// JSON, so the Python companion can be checked against it line by line.
//   node tests/dump_model.js [--country GB] file ...
'use strict';
const fs = require('fs');
const path = require('path');
const { M } = require('./load_model.js');

function dump(paths, country) {
  const files = [];
  paths.forEach((p) => {
    const r = M.readFile(path.basename(p), new Uint8Array(fs.readFileSync(p)));
    const list = r.inner && r.inner.length ? r.inner : [r];
    list.forEach((x) => files.push({ id: 'f' + (files.length + 1), name: x.name, result: x, country: country || 'GB', label: '' }));
  });
  const book = M.build(files, {});
  const td = new TextDecoder();
  const phone = (p) => [p.value, p.e164, p.type, p.status, p.label];
  const out = {
    files: files.map((f) => ({ name: f.name, what: f.result.what, encoding: f.result.encoding || '', count: f.result.contacts.length, failed: !!f.result.failed,
      issues: f.result.issues.map((i) => [i.level, i.where, i.msg]), mapping: f.result.table ? f.result.table.mapping : null, headerRow: f.result.table ? f.result.table.headerRow : null })),
    cards: book.cards.map((c) => ({ id: c.id, display: c.display, name: c.name, nick: c.nick, kin: c.kin, phones: c.phones.map(phone), emails: c.emails.map((e) => [e.value, e.key, e.status]),
      org: c.org, title: c.title, bday: M.isoDate(c.bday), cats: c.cats, note: c.note, changes: c.changes.map((x) => [x.what, x.from, x.to, x.why]), problems: c.problems.map((x) => [x.level, x.msg]) })),
    doubles: {
      groups: book.doubles.groups.map((g) => [g.id, g.kind, g.reasons]),
      apart: book.doubles.apart.map((g) => [g.id, g.kind, g.reasons]),
      notes: book.doubles.notes
    },
    people: book.people.map((p) => ({ id: p.id, display: p.display, nick: p.nick, phones: p.phones.map(phone), emails: p.emails.map((e) => e.value), org: p.org, title: p.title,
      bday: M.isoDate(p.bday), cats: p.cats, note: p.note, problems: p.problems.map((x) => x.msg) })),
    summary: book.summary,
    exports: {}
  };
  M.DESTINATIONS.forEach((d) => {
    const ex = M.exportPeople(book.people, { dest: d.id, stamp: '20261220T120000Z', reminder: 'before' });
    out.exports[d.id] = d.format === 'xlsx' ? M.sheetRows(book.people, { include: null }) : ex.files.map((f) => td.decode(f.data)).join('');
  });
  out.exports.changes = M.changesCsv(book.people);
  out.preflight = {};
  M.DESTINATIONS.forEach((d) => { out.preflight[d.id] = M.preflight(book.people, { dest: d.id }); });
  out.readBack = {};
  M.DESTINATIONS.filter((d) => M.CONTACT_FORMATS[d.format]).forEach((d) => {
    const rb = M.readBack(M.exportPeople(book.people, { dest: d.id }).files, book.people.filter((p) => !p.omit), 'GB');
    out.readBack[d.id] = [rb.matched, rb.missing.map((m) => m.display), rb.changed.map((c) => [c.display, c.lost]), rb.extra.length];
  });
  return out;
}

if (require.main === module) {
  const args = process.argv.slice(2);
  let country = 'GB';
  const ci = args.indexOf('--country');
  if (ci >= 0) { country = args[ci + 1]; args.splice(ci, 2); }
  process.stdout.write(JSON.stringify(dump(args, country)));
}

module.exports = { dump };
