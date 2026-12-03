// Runs the browser app's own model (the MODEL block inside app/index.html) on a job read
// from standard input and prints everything it decides and every file it would export,
// as JSON. The Python companion's tests run this and compare the two, line for line.
//
//     node tools/dump.js < job.json
//
// job.json: { "files": [{"name": "...", "text": "..."}], "settings": {}, "choices": {},
//             "fileOptions": {}, "today": "2026-12-03" }
'use strict';
const bundle = require('./bundle');

function dump(M, job) {
  const today = job.today ? M.parseIsoDay(job.today) : null;
  const r = M.run(job.files, { settings: job.settings || {}, choices: job.choices || {}, fileOptions: job.fileOptions || {}, today: today });
  const orders = {};
  for (const o of r.orders) {
    if (!o.lines.length) continue;
    orders[o.name] = { csv: M.orderCSV(r, o), text: M.orderText(r, o), eml: M.orderEml(r, o), receiving: M.receivingText(r, o),
      file: M.orderFileName(r, o, 'csv') };
  }
  return {
    canonical: M.canonical(r),
    hero: M.heroLine(r),
    headline: M.headline(r),
    exports: { allOrders: M.allOrdersCSV(r), plan: M.planCSV(r), moves: M.movesCSV(r), movesText: M.movesText(r),
      expiry: M.expiryCSV(r), calendar: M.calendarICS(r), orders: orders },
  };
}

if (require.main === module) {
  let input = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', (c) => { input += c; });
  process.stdin.on('end', () => {
    const job = JSON.parse(input);
    const M = job.fromSource ? bundle.loadFromSource() : bundle.loadFromApp();
    process.stdout.write(JSON.stringify(dump(M, job)));
  });
}

module.exports = { dump };
