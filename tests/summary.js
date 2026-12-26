// Prints, as JSON, what the browser app's model makes of each file named on the command line.
// The Python companion prints the same shape (python -m pocket_edition summary FILES), and
// tests/test_agreement.py checks the two agree.
const fs = require('fs');
const path = require('path');
const M = require('./load_model.js');

// PDFs are read by pdf.js in the page; here their pages come from the saved pdf.js output in tests/fixtures
function open(file) {
  const bytes = new Uint8Array(fs.readFileSync(file));
  const name = path.basename(file);
  const fixture = path.join(__dirname, 'fixtures', name.replace(/\.pdf$/i, '.items.json'));
  if (/\.pdf$/i.test(name) && fs.existsSync(fixture)) {
    const d = JSON.parse(fs.readFileSync(fixture, 'utf8'));
    return [M.readPdfPages(d.pages, name, { info: d.info, size: bytes.length })];
  }
  return M.openFile(bytes, name);
}
function summarise(file) {
  return open(file).map((b) => ({
    file: b.fileName,
    format: b.format,
    unreadable: !!b.unreadable,
    locked: !!b.locked,
    title: b.meta.title,
    authors: b.meta.authors.map((a) => [a.name, a.sort]),
    language: b.meta.language,
    series: b.meta.series || '',
    seriesIndex: b.meta.seriesIndex || '',
    cover: !!b.cover,
    chapters: b.chapters.map((c) => [c.title, M.chapterWords(c)]),
    issues: b.issues.map((i) => [i.code, i.level, i.fixed === undefined ? null : i.fixed]),
    pictures: Object.keys(b.resources).length,
    text: b.unreadable ? '' : M.bookToText(b),
  }));
}
const out = [];
for (const f of process.argv.slice(2)) out.push(...summarise(f));
process.stdout.write(JSON.stringify(out, null, 1) + '\n');
