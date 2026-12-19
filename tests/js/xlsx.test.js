// Excel workbooks: hidden sheets, rows and columns, column headings, notes and redaction.
const test = require('node:test');
const assert = require('node:assert/strict');
const NU = require('./load-model');

const book = () => NU.unzip(NU.sample('affordability-budget.xlsx'));
const opts = rules => ({ kinds: rules.kinds, words: rules.words, keep: rules.keep });

test('reading the sample budget: sheets, hidden parts and headings', async () => {
  const b = NU.xlsxRead(await book());
  assert.deepEqual(b.sheets.map(s => s.name + ':' + s.state), ['Monthly budget:visible', 'Notes to self:hidden']);
  const s = b.sheets[0];
  assert.equal(s.headRow, 1);
  assert.deepEqual(s.hiddenCols, [[4, 4]]);
  assert.equal(s.columnKinds[4].kind, 'card');
  assert.ok(s.cells.find(c => c.ref === 'D4').hidden);
});

test('the inventory names the hidden sheet, hidden column, note and save folder', async () => {
  const inv = NU.xlsxInventory(await book());
  const ids = inv.items.map(i => i.id);
  assert.deepEqual(ids, ['hiddensheets', 'hiddencells', 'comments', 'abspath', 'metadata']);
  assert.match(inv.items[1].samples[0], /Card number/);
  assert.match(inv.items[2].samples[0], /Dad pays half/);
  assert.match(inv.items[3].detail, /mira\.okafor/);
});

test('column headings decide what a column holds', () => {
  assert.equal(NU.columnKind('Email address'), 'email');
  assert.equal(NU.columnKind('Mobile'), 'phone');
  assert.equal(NU.columnKind('Date of birth'), 'dob');
  assert.equal(NU.columnKind('Surname'), 'name');
  assert.equal(NU.columnKind('Membership no'), 'ref');
  assert.equal(NU.columnKind('Amount'), null);
});

test('sealing the budget: cells redacted, hidden parts emptied, originals gone', async () => {
  const rules = NU.DEFAULT_RULES();
  const entries = await book();
  const { list } = NU.xlsxFindList(entries, rules, opts(rules));
  assert.deepEqual(list.map(f => f.where + ':' + f.text), ['Monthly budget!C2:31926604', 'Monthly budget!C2:52-41-08', 'Monthly budget!C3:6604', 'Monthly budget!C9:CL-0417']);
  const res = NU.xlsxRedact(entries, rules, opts(rules), new Set());
  const back = await NU.unzip(await NU.zip(res.entries));
  const all = NU.xlsxAllTextFrom(back);
  for (const gone of ['31926604', '52-41-08', '4000 0012 3456 7899', 'Swiftcash', '66120458', 'Dad pays half', 'mira.okafor', 'CL-0417']) assert.ok(!all.includes(gone), gone);
  assert.ok(all.includes('Standing order on the 1st'), 'everything else stays');
  assert.equal(NU.proveGone(res.log, all).left.length, 0);
  assert.deepEqual(NU.xlsxInventory(back).items.filter(i => i.risk === 'high'), []);
  const wb = NU.fromUtf8(back.find(e => e.name === 'xl/workbook.xml').data);
  assert.match(wb, /fullCalcOnLoad="1"/);
  const sheet = NU.fromUtf8(back.find(e => e.name === 'xl/worksheets/sheet1.xml').data);
  assert.match(sheet, /<c r="C2" t="inlineStr"><is><t xml:space="preserve">Fenmoor current account \u2588{6}, sort code \u2588{6}<\/t><\/is><\/c>/);
});

test('an unticked cell and keeping hidden parts', async () => {
  const rules = NU.DEFAULT_RULES();
  rules.extras.hidden = false;
  const entries = await book();
  const { list } = NU.xlsxFindList(entries, rules, opts(rules));
  assert.ok(list.some(f => f.where === 'Monthly budget!D4' && f.kind === 'card'), 'the card column is listed when hidden cells stay');
  const keep = list.find(f => f.text === 'CL-0417');
  const res = NU.xlsxRedact(entries, rules, opts(rules), new Set([keep.key]));
  const all = NU.xlsxAllTextFrom(res.entries);
  assert.ok(all.includes('CL-0417'));
  assert.ok(!all.includes('4000 0012 3456 7899'));
  assert.ok(all.includes('Swiftcash advance of 250'), 'the hidden sheet stays when asked');
  assert.ok(!all.includes('07700 900183'), 'but its phone number is still taken out');
});
