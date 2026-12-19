// Word documents: what they hide, finding, redacting and proving.
const test = require('node:test');
const assert = require('node:assert/strict');
const NU = require('./load-model');

async function letter() { return NU.unzip(NU.sample('reference-letter.docx')); }
const opts = rules => ({ kinds: rules.kinds, words: rules.words, keep: rules.keep });

test('the sample letter carries tracked changes, a comment, hidden and blacked-out words', async () => {
  const inv = NU.docxInventory(await letter());
  const ids = inv.items.map(i => i.id);
  for (const id of ['blackbox', 'changes', 'comments', 'hidden', 'metadata', 'templatepath', 'people', 'thumbnail', 'rsids', 'links']) assert.ok(ids.includes(id), id);
  assert.match(inv.items.find(i => i.id === 'changes').samples[0], /two late payments/);
  assert.match(inv.items.find(i => i.id === 'blackbox').samples[0], /9 Cobb Lane/);
  assert.equal(inv.props.creator, 'Harriet Lowe');
});

test('finds in the letter, including words blacked out with highlighting', async () => {
  const rules = NU.DEFAULT_RULES();
  const list = NU.docxFindList(await letter(), rules, opts(rules));
  const got = list.map(f => f.kind + ':' + f.text);
  assert.ok(got.includes('phone:07700 900461'));
  assert.ok(got.includes('email:harriet@larchrow.example'));
  assert.ok(got.includes('dob:14/07/2003'));
  assert.ok(got.includes('covered:9 Cobb Lane, Lewes BN7 2QQ'));
  assert.ok(list.every(f => f.key === f.part + '|' + f.para + '|' + f.start + '|' + f.end));
});

test('sealing the letter: nothing removed can be found, and the hidden extras are gone', async () => {
  const rules = NU.DEFAULT_RULES();
  rules.words = ['Harriet Lowe'];
  const res = NU.docxRedact(await letter(), rules, opts(rules), new Set());
  const bytes = await NU.zip(res.entries);
  const back = await NU.unzip(bytes);
  const all = NU.docxAllText(back);
  assert.equal(NU.proveGone(res.log, all).left.length, 0);
  assert.ok(!/late payments/.test(all), 'the deleted sentence is gone');
  assert.ok(!/Mira asked me not to/.test(all), 'the comment is gone');
  assert.ok(!/DPS 4471902/.test(all), 'hidden text is gone');
  assert.ok(!/hlowe/.test(all), 'the template path is gone');
  assert.ok(!back.some(e => /thumbnail/.test(e.name)), 'the preview picture is gone');
  assert.equal(NU.docxInventory(back).items.length, 0);
  const body = NU.docxReadParts(back, rules)[0].paras.join('\n');
  assert.match(body, /She has always paid in full\./, 'the insertion is kept');
  assert.match(body, /Telephone \u2588{6}, email \u2588{6}/);
});

test('unticked finds stay, and labels can replace the blocks', async () => {
  const rules = NU.DEFAULT_RULES();
  rules.style.label = true;
  const entries = await letter();
  const list = NU.docxFindList(entries, rules, opts(rules));
  const phone = list.find(f => f.kind === 'phone');
  const res = NU.docxRedact(entries, rules, opts(rules), new Set([phone.key]));
  const body = NU.docxReadParts(res.entries, rules)[0].paras.join('\n');
  assert.match(body, /Telephone 07700 900461, email \[Email\]/);
  assert.match(body, /my mobile is \[Phone\]/);
});

test('keeping tracked changes keeps the deleted words, but still redacts inside them', async () => {
  const rules = NU.DEFAULT_RULES();
  rules.extras.changes = false;
  rules.words = ['late payments'];
  const res = NU.docxRedact(await letter(), rules, opts(rules), new Set());
  const all = NU.docxAllText(res.entries);
  assert.match(all, /There were two/);
  assert.ok(!/late payments/.test(all));
});

test('a run split across several pieces is redacted as one', () => {
  const xml = '<w:document><w:body><w:p><w:r><w:t>Account 3192</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>6604 here</w:t></w:r></w:p></w:body></w:document>';
  const entries = [{ name: 'word/document.xml', data: NU.utf8(xml) }];
  const rules = NU.DEFAULT_RULES();
  const res = NU.docxRedact(entries, rules, { kinds: { account: true } }, new Set());
  const out = NU.fromUtf8(res.entries[0].data);
  assert.match(out, /<w:t xml:space="preserve">Account \u2588{6}<\/w:t>/);
  assert.match(out, /<w:t xml:space="preserve"> here<\/w:t>/);
});

test('XML escaping survives a round trip', () => {
  const toks = NU.xmlTokens('<a x="1 &amp; 2"><b>Tom &amp; Jerry &lt;3</b></a>');
  assert.equal(NU.xmlJoin(toks), '<a x="1 &amp; 2"><b>Tom &amp; Jerry &lt;3</b></a>');
  assert.equal(NU.decodeXml('Tom &amp; Jerry &#x41;&#66;'), 'Tom & Jerry AB');
});

test('a password-protected or damaged Word file gives a plain message', async () => {
  const bytes = NU.sample('reference-letter.docx').slice();
  bytes[6] |= 1;
  // The encrypted flag lives in the central directory too; set it there.
  const b = bytes;
  for (let i = b.length - 22; i > 0; i--) if (b[i] === 0x50 && b[i + 1] === 0x4b && b[i + 2] === 1 && b[i + 3] === 2) { b[i + 8] |= 1; break; }
  await assert.rejects(NU.unzip(b), /password-protected/);
  const cut = await NU.unzip(NU.sample('reference-letter.docx').slice(0, 2000));
  assert.equal(cut.rescued, true, 'a file cut short is read from the parts that survived');
  assert.ok(cut.length >= 1 && cut[0].name === '[Content_Types].xml');
  await assert.rejects(NU.unzip(new Uint8Array([1, 2, 3, 4, 5])), /not a complete zip/);
});
