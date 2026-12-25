// Print the browser model's plan for every fixture case as JSON (used by the Python tests
// to prove the companion plans exactly the same sheets).
//   node tests/js/dump-plans.js [tests/fixtures/cases.json]
const fs = require('fs');
const path = require('path');
const { loadModel, ROOT } = require('./load-model');

const M = loadModel();
const file = process.argv[2] || path.join(ROOT, 'tests', 'fixtures', 'cases.json');
const cases = JSON.parse(fs.readFileSync(file, 'utf8'));
const out = cases.map((c) => {
  const { pages, decisions } = M.pageList(c.files, c.pageOptions || {});
  const ordered = M.applyOrder(pages, c.order, c.turns || {});
  const plan = M.planJob(c.job, ordered, c.settings, c.meta);
  return { name: c.name, pageIds: ordered.map((p) => p.id), baseDecisions: decisions, plan: JSON.parse(JSON.stringify(plan)) };
});
process.stdout.write(JSON.stringify(out));
