// Prints what the browser app's model reads from statements, as JSON, so the
// Python companion can be checked against it line for line.
//   node tests/js/dump.js [--password PW] file.pdf ...
//   node tests/js/dump.js --book file.pdf ...   (adds the exports of all files together)
'use strict';
const fs = require('fs');
const path = require('path');
const { load } = require('./load-model.js');
const CF = load();

function passwordFor(file, given) {
  if (given) return given;
  const m = /password is (\w+)/.exec(path.basename(file));
  return m ? m[1] : '';
}

function dumpStatement(st) {
  const out = {
    file: st.fileName, id: st.id, verdict: st.verdict, problem: st.problem, message: st.message,
    notes: st.notes || [],
    account: st.account ? { key: st.account.key || null, kind: st.account.kind || null, label: st.account.label || null, issuer: st.account.issuer || null } : null,
    period: st.period ? { start: st.period.start || null, end: st.period.end || null } : null,
    summary: {}, rows: [], checks: null, layout: (st.layout || []).map((p) => ({ n: p.n, how: p.how, columns: p.columns }))
  };
  for (const k of Object.keys(st.summary || {}).sort()) out.summary[k] = [st.summary[k].amount.pence, !!st.summary[k].amount.neg, st.summary[k].amount.mark];
  for (const r of st.rows || []) out.rows.push([r.id, r.date, r.type, r.desc, r.value, r.balance, r.check.status]);
  if (st.checks) {
    out.checks = { ok: st.checks.ok, bad: st.checks.bad, fixed: st.checks.fixed, checkpoints: st.checks.checkpoints, opening: st.checks.opening, closing: st.checks.closing,
      totals: st.checks.totals.map((t) => [t.key, t.printed, t.worked, t.ok]), missing: st.checks.missing || null };
  }
  return out;
}

function main(argv) {
  let password = '';
  let book = false;
  const files = [];
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--password') password = argv[++i];
    else if (argv[i] === '--book') book = true;
    else files.push(argv[i]);
  }
  const sts = files.map((f) => CF.readStatement(new Uint8Array(fs.readFileSync(f)), path.basename(f), { password: passwordFor(f, password) }));
  const result = { statements: sts.map(dumpStatement) };
  if (book) {
    const b = CF.makeBook(sts, { rows: {}, added: [] });
    const rows = CF.exportRows(b, {});
    result.book = { counts: b.counts, accounts: b.accounts.map((a) => ({ key: a.key, chain: a.chain.map((l) => [l.ok === undefined ? null : l.ok, l.gap || null, l.diff === undefined ? null : l.diff]) })) };
    result.exports = {};
    for (const p of Object.keys(CF.PRESETS)) result.exports[p] = CF.toCsv(rows, p);
    const first = b.accounts[0];
    if (first) {
      const mine = rows.filter((r) => r.account === first.key);
      result.exports.ofx = CF.toOfx(mine, first.statements[0].account, '2026-12-21');
      result.exports.qif = CF.toQif(mine, first.statements[0].account);
    }
    result.exports.name = CF.exportName(b, null, null, null, 'csv');
  }
  process.stdout.write(JSON.stringify(result, null, 1) + '\n');
}

main(process.argv.slice(2));
