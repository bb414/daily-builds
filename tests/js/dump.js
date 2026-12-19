// Run the app's model over a file of cases and print what it returns, as
// JSON, so the Python companion's port can be checked against it:
//   node tests/js/dump.js cases.json
// Each case is { op, ...arguments }; the output is one result per case, in order.
const fs = require('fs');
const path = require('path');
const NU = require('./load-model');

const b64 = bytes => Buffer.from(bytes).toString('base64');

async function docxEntries(file) {
  return NU.unzip(new Uint8Array(fs.readFileSync(path.join(NU.ROOT, file))));
}

// A workbook from a sample file, or from parts written out in the case.
async function bookEntries(c) {
  if (c.file) return docxEntries(c.file);
  return c.parts.map(p => ({ name: p.name, data: NU.utf8(p.xml) }));
}

// A workbook as read, with each sheet's set of hidden rows as a list.
const bookJson = book => ({ shared: book.shared, sheets: book.sheets.map(s => Object.assign({}, s, { hiddenRows: [...s.hiddenRows] })) });

function finderOpts(o) {
  const out = Object.assign({}, o || {});
  if (typeof out.kinds === 'string') out.kinds = NU.kindsForPurpose(out.kinds);
  return out;
}

const OPS = {
  findAll: c => NU.findAll(c.text, finderOpts(c.opts)),
  findAllOnPage: c => {
    const page = NU.buildPageText(c.items, c.pageOpts);
    return { page, finds: NU.findAll(page.text, Object.assign(finderOpts(c.opts), { page })) };
  },
  buildPageText: c => NU.buildPageText(c.items, c.opts),
  wordVariants: c => NU.wordVariants(c.entry),
  validators: c => c.values.map(v => [NU.luhnValid(v), NU.ibanValid(v), NU.nhsValid(v), NU.niValid(v)]),
  statementRows: c => NU.findStatementRows(c.text).rows,
  statementOnPage: c => {
    const page = NU.buildPageText(c.items);
    const cf = NU.columnFinder(page);
    return { columns: cf.columns, rows: NU.findStatementRows(page.text, cf).rows };
  },
  rowsToHide: c => NU.statementRowsToHide(NU.findStatementRows(c.text).rows, c.rule, c.keep).map(r => r.line),
  ink: c => c.samples.map(l => { const st = NU.inkStats(l); return { st, cls: NU.classifyInk(st) }; }),
  inkPage: c => {
    const page = NU.buildPageText(c.items);
    const words = NU.pageWords(page);
    const chars = NU.pageChars(page);
    const charClasses = chars.map((ch, k) => c.charClasses[k % c.charClasses.length]);
    const classes = NU.wordClasses(page, chars, charClasses);
    return { words, classes, groups: NU.inkFindings(page, words, classes, c.pageBox) };
  },
  coverage: c => {
    const page = NU.buildPageText(c.items);
    const rects = NU.boxesForRange(page, c.start, c.end, c.pad);
    const covered = NU.charsCovered(page, rects);
    return { rects, covered, runs: NU.keptRuns(page, covered, c.inkOk) };
  },
  pageList: c => NU.parsePageList(c.spec, c.count),
  versions: c => NU.pdfVersionEnds(new Uint8Array(Buffer.from(c.data, 'base64'))),
  wordsDropped: c => NU.wordsDropped(c.earlier, c.later),
  proveGone: c => NU.proveGone(c.removed, c.text),
  parseRules: c => NU.parseRules(c.input),
  rulesToJson: c => NU.rulesToJson(c.rules),
  redactionLog: c => NU.redactionLog(c.entries, c.withText),
  toCsv: c => NU.toCsv(c.rows, c.cols),
  outputName: c => NU.outputName(c.name, c.suffix),
  fileKind: c => NU.fileKind(c.name, new Uint8Array(Buffer.from(c.data, 'base64'))),
  inventory: c => NU.pdfInventoryItems(c.facts),
  xml: c => ({ tokens: NU.xmlTokens(c.xml), decoded: NU.decodeXml(c.xml) }),
  docxInventory: async c => NU.docxInventory(await docxEntries(c.file)),
  docxFindList: async c => NU.docxFindList(await docxEntries(c.file), c.rules, finderOpts(c.opts)),
  docxReadParts: async c => NU.docxReadParts(await docxEntries(c.file), c.rules),
  docxRedact: async c => {
    const res = NU.docxRedact(await docxEntries(c.file), c.rules, finderOpts(c.opts), new Set(c.skip || []));
    return { entries: res.entries.map(e => ({ name: e.name, data: b64(e.data) })), log: res.log, counts: res.counts, allText: NU.docxAllText(res.entries) };
  },
  rescuePdf: c => { const r = NU.rescuePdf(new Uint8Array(Buffer.from(c.data, 'base64'))); return r && Object.assign({}, r, { bytes: b64(r.bytes) }); },
  unzip: async c => { const e = await NU.unzip(new Uint8Array(Buffer.from(c.data, 'base64'))); return { rescued: !!e.rescued, entries: e.map(x => ({ name: x.name, data: b64(x.data) })) }; },
  summariseLog: c => NU.summariseLog(c.log),
  handoverNote: c => NU.handoverNote(c.files, c.purpose),
  columnKind: c => c.headers.map(NU.columnKind),
  xlsxRead: async c => bookJson(NU.xlsxRead(await bookEntries(c))),
  xlsxFindList: async c => { const r = NU.xlsxFindList(await bookEntries(c), c.rules, finderOpts(c.opts)); return { list: r.list, book: bookJson(r.book) }; },
  xlsxInventory: async c => NU.xlsxInventory(await bookEntries(c)).items,
  xlsxRedact: async c => {
    const res = NU.xlsxRedact(await bookEntries(c), c.rules, finderOpts(c.opts), new Set(c.skip || []));
    return { entries: res.entries.map(e => ({ name: e.name, data: b64(e.data) })), log: res.log, counts: res.counts, allText: NU.xlsxAllTextFrom(res.entries) };
  },
  docxXml: async c => {
    const entries = c.parts.map(p => ({ name: p.name, data: NU.utf8(p.xml) }));
    const res = NU.docxRedact(entries, c.rules, finderOpts(c.opts), new Set());
    return { entries: res.entries.map(e => ({ name: e.name, data: b64(e.data) })), log: res.log, inventory: NU.docxInventory(entries).items };
  }
};

(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const out = [];
  for (const c of cases) {
    const fn = OPS[c.op];
    if (!fn) throw new Error('Unknown case: ' + c.op);
    try { out.push(await fn(c)); } catch (e) { out.push({ error: String(e && e.message) }); }
  }
  process.stdout.write(JSON.stringify(out));
})().catch(e => { process.stderr.write(String(e && e.stack) + '\n'); process.exit(1); });
