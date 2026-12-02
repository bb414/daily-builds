// Reads the bundled sample files into the shape buildProject() expects.
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
function sampleInputs(dir) {
  dir = dir || path.join(ROOT, 'data', 'sample');
  const manifest = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'));
  const read = (...p) => fs.readFileSync(path.join(dir, ...p), 'utf8');
  return {
    asOf: manifest.asOf,
    pages: manifest.pages.map((name) => ({ name, text: read('pages', name) })),
    tracker: read('my-tracker.csv'),
    referees: read('referees.csv'),
    profile: JSON.parse(read('profile.json')),
    drafts: Object.entries(manifest.drafts).map(([name, programmes]) => ({ name, text: read('drafts', name), programmes })),
    done: manifest.done,
  };
}
module.exports = { sampleInputs, ROOT };
