'use strict';
// Tests for the browser app's model (src/model.js), run with: node --test tests/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const M = require('../src/model.js');

const SAMPLES = path.join(__dirname, '..', 'samples');
const bytes = (name) => new Uint8Array(fs.readFileSync(path.join(SAMPLES, name)));
const v1 = () => M.readPptx(bytes('case-deck-v1.pptx'), 'case-deck-v1.pptx');
const v2 = () => M.readPptx(bytes('case-deck-v2.pptx'), 'case-deck-v2.pptx');
const checks = (a) => a.issues.map((i) => i.check);

// ------------------------------------------------------------ bytes, zip, xml
test('inflate matches zlib for stored, fixed and dynamic blocks', () => {
  let seed = 7;
  const rand = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const text = Buffer.from('Ghost deck reads the titles. '.repeat(400) + Array.from({ length: 3000 }, () => String.fromCharCode(65 + Math.floor(rand() * 26))).join(''));
  for (const level of [0, 1, 6, 9]) {
    const packed = zlib.deflateRawSync(text, { level });
    assert.deepEqual(Buffer.from(M.inflateRaw(packed, text.length)), text, 'level ' + level);
  }
  assert.deepEqual(Buffer.from(M.inflateRaw(zlib.deflateRawSync(Buffer.from('a')), 0)), Buffer.from('a'));
  assert.throws(() => M.inflateRaw(new Uint8Array([0xff, 0xff]), 10), /damaged|ends too early/);
});

test('crc32 and zip writing round-trip', () => {
  const data = M.encodeUtf8('hello, £ and ünïcode');
  assert.equal(M.crc32(data), zlib.crc32(Buffer.from(data)));
  const z = M.writeZip([{ name: 'a.txt', data }, { name: 'dir/b.xml', data: M.encodeUtf8('<x/>') }]);
  const r = M.readZip(z);
  assert.deepEqual(r.entries.map((e) => e.name), ['a.txt', 'dir/b.xml']);
  assert.equal(M.decodeText(M.zipData(r, 'a.txt')), 'hello, £ and ünïcode');
});

test('xml reader decodes entities and keeps positions', () => {
  const src = '<?xml version="1.0"?><a:p x="1 &amp; 2"><a:r><a:t>Tom &amp; Jerry &#8217;s &#x41;</a:t></a:r><!-- c --><a:br/></a:p>';
  const doc = M.parseXml(src);
  const p = doc.children[0];
  assert.equal(p.local, 'p');
  assert.equal(p.attrs.x, '1 & 2');
  assert.equal(src.slice(p.start, p.end), src.slice(src.indexOf('<a:p'), src.length));
  const t = p.children[0].children[0];
  assert.equal(t.children[0].text, 'Tom & Jerry ’s A');
});

test('sniffing explains files that are not decks', () => {
  assert.throws(() => M.readPptx(new Uint8Array(0), 'x.pptx'), (e) => e.code === 'empty');
  assert.throws(() => M.readPptx(M.encodeUtf8('%PDF-1.7 ...'), 'x.pdf'), (e) => e.code === 'pdf' && /export the deck as \.pptx/.test(e.message));
  assert.throws(() => M.readPptx(new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1, 0]), 'old.ppt'), (e) => e.code === 'ole');
  const docx = M.writeZip([{ name: 'word/document.xml', data: M.encodeUtf8('<w/>') }]);
  assert.throws(() => M.readPptx(docx, 'x.docx'), (e) => e.code === 'docx');
  const key = M.writeZip([{ name: 'Index/Document.iwa', data: new Uint8Array(3) }]);
  assert.throws(() => M.readPptx(key, 'x.key'), (e) => e.code === 'keynote');
  const odp = M.writeZip([{ name: 'mimetype', data: M.encodeUtf8('application/vnd.oasis.opendocument.presentation') }, { name: 'content.xml', data: M.encodeUtf8('<x/>') }]);
  assert.throws(() => M.readPptx(odp, 'x.odp'), (e) => e.code === 'no-slides', 'an .odp is read, and an empty one says so');
  const cut = bytes('case-deck-v1.pptx').slice(0, 2000);
  assert.throws(() => M.readPptx(cut, 'cut.pptx'), (e) => e.code === 'zip');
});

// ------------------------------------------------------------ readers
test('reads the sample deck: titles, roles, notes, charts, tables, hidden slides', () => {
  const d = v1();
  assert.equal(d.slides.length, 21);
  assert.equal(d.slides[4].title, 'The market grew 25% a year since 2023');
  assert.equal(d.slides[10].titleSource, 'guessed');
  assert.equal(d.slides[10].title, 'Competition');
  assert.equal(d.slides[20].hidden, true);
  assert.ok(d.slides[3].notes.startsWith('Let me start with the market.'));
  const chart = d.slides[4].charts[0];
  assert.equal(chart.type, 'bar');
  assert.deepEqual(chart.series[0].vals, [300, 340, 380, 420]);
  assert.deepEqual(chart.series[0].cats, ['2023', '2024', '2025', '2026']);
  assert.equal(d.slides[9].tables[0].rows[1][0], 'Brighton');
  assert.ok(d.slides[10].smallText > 0);
  assert.ok(d.slides[3].paras.some((p) => p.kind === 'source'));
});

test('named sections come from PowerPoint section markers', () => {
  const d = v2();
  assert.equal(d.sectionSource, 'pptx');
  const a = M.analyse(d, {});
  assert.deepEqual(a.sections.map((s) => s.name), ['Opening', 'Market', 'Customers', 'Launch city', 'Economics', 'Risks', 'Appendix']);
});

test('Canva-style decks: titles guessed from the biggest text at the top', () => {
  const d = M.readPptx(bytes('canva-export.pptx'), 'canva-export.pptx');
  assert.ok(d.slides.every((s) => s.titleSource === 'guessed'));
  const a = M.analyse(d, {});
  assert.ok(checks(a).includes('guessed-title'));
  assert.equal(a.slides[0].role, 'title');
});

test('messy outline: headings, bullets of any kind, notes, tables and sources', () => {
  const d = M.readOutline(fs.readFileSync(path.join(SAMPLES, 'messy-outline.md'), 'utf8'), 'messy-outline.md');
  assert.equal(d.title, 'Consulting society: autumn term review');
  assert.deepEqual(d.slides.map((s) => s.title), ['Membership doubled to 240 this term', 'Events', 'Turnout falls when events clash with deadlines', 'Sponsorship', 'We should run fewer, bigger events in spring', 'Next steps']);
  assert.equal(d.slides[0].notes, 'thank the freshers\' fair team.');
  assert.equal(d.slides[1].paras.filter((p) => p.level === 2).length, 1);
  assert.equal(d.slides[3].tables[0].rows.length, 3);
  assert.equal(d.slides[3].paras.filter((p) => p.kind === 'source').length, 1);
  assert.equal(d.slides[0].section, 'Where we are');
});

test('plain lists, numbered lines and --- breaks', () => {
  assert.deepEqual(M.readOutline('Market overview\nPrices rose 12% in 2026\n  - a bullet\nNext steps').slides.map((s) => s.title), ['Market overview', 'Prices rose 12% in 2026', 'Next steps']);
  assert.deepEqual(M.readOutline('1. First point\n2) Second point\nSlide 3: Third point').slides.map((s) => s.title), ['First point', 'Second point', 'Third point']);
  const br = M.readOutline('Title one\n- body\n---\nTitle two\nmore body');
  assert.deepEqual(br.slides.map((s) => s.title), ['Title one', 'Title two']);
  assert.throws(() => M.readOutline('   \n  '), (e) => e.code === 'empty');
});

test('messy CSV: Windows-1252, columns in any order, blank and duplicate rows', () => {
  const d = M.readAny(bytes('messy-ghost-deck.csv'), 'messy-ghost-deck.csv');
  assert.equal(d.kind, 'csv');
  assert.equal(d.slides[0].title, 'Society finances: a review');
  assert.ok(d.slides.some((s) => s.title.includes('£2,000')), 'the pound sign survives');
  const msgs = d.warnings.map((w) => w.message).join(' | ');
  assert.match(msgs, /Columns not used: colour/);
  assert.match(msgs, /Row 7 has no title or body/);
  assert.match(msgs, /Slide number 7 appears twice/);
  assert.equal(d.slides[2].section, 'Money');
  assert.equal(d.slides[2].speaker, 'Ben');
});

test('CSV quirks: semicolons, quoted commas, no header row', () => {
  const semi = M.readGhostCsv('Title;Body\n"Prices rose, then fell";"a; b"\n');
  assert.equal(semi.slides[0].title, 'Prices rose, then fell');
  const nohead = M.readGhostCsv('1,Intro,Our answer is yes,point one\n2,Detail,Costs fell 10% in 2026,point\n');
  assert.equal(nohead.slides[1].title, 'Costs fell 10% in 2026');
  assert.match(nohead.warnings[0].message, /No header row/);
  assert.throws(() => M.readGhostCsv('Name,Body\nx,y\n'), (e) => e.code === 'csv-no-title');
});

// ------------------------------------------------------------ language
test('titles: points against labels', () => {
  const points = ['Students want flexible, cheap transport', 'We recommend launching in Brighton in September 2027', 'Revenue grew 40% from 2023 to 2026',
    'Costs fall as the fleet grows', 'Three risks could delay the launch', 'Launch in Brighton first', 'Footfall peaks between 11am and 2pm',
    'Theft is the biggest risk and adds about 8% to costs', 'Membership doubled to 240 this term', '£420m market growing 12% a year'];
  const labels = ['Market overview', 'Key risks', 'Competition', 'Customer Segments and Their Spend', 'Revenue forecast by city', 'Next steps',
    'Stall rota', 'Proposed approach', 'Freshers\' fair stall plan', 'Sales forecast by region'];
  for (const t of points) assert.ok(M.looksLikePoint(t), 'should make a point: ' + t);
  for (const t of labels) assert.ok(!M.looksLikePoint(t), 'should be a label: ' + t);
});

test('figures: currencies, scales, percentages, ranges and years', () => {
  const f = M.findNumbers('The market is worth £4.2bn, up 12% (from $3-4m), 1,200 riders, 2.5x, 3 pp, in 2026; Q3 and 5G are not figures.');
  const by = (t) => f.find((x) => x.text === t);
  assert.equal(by('£4.2bn').value, 4.2e9);
  assert.equal(by('£4.2bn').unit, 'GBP');
  assert.equal(by('12%').unit, 'pct');
  assert.equal(by('$3').unit, 'USD');
  assert.equal(by('$3').value, 3e6, 'a range takes its scale from the second figure');
  assert.equal(by('4m').unit, 'USD');
  assert.equal(by('1,200').value, 1200);
  assert.equal(by('2.5x').unit, 'mult');
  assert.equal(by('3 pp').unit, 'pp');
  assert.equal(by('2026').unit, 'year');
  assert.ok(!f.some((x) => x.text === '3' && x.unit === 'num'), 'Q3 is not a figure');
  assert.equal(M.findNumbers('£4bn')[0].tol, 0.5e9, 'a round figure allows for rounding');
});

test('figures are tagged with the measure they describe', () => {
  const f = M.figuresIn('UK e-bike subscription market worth £420m by 2027', 'body');
  assert.equal(f[0].anchor, 'market');
  assert.deepEqual(f[0].years, [2027]);
});

// ------------------------------------------------------------ the checks
test('the first draft: every planted problem is found', () => {
  const a = M.analyse(v1(), {});
  const c = checks(a);
  for (const want of ['no-answer-first', 'over-time', 'chart-claim', 'placeholder', 'figure-mismatch', 'agenda-mismatch', 'label-title', 'shares-total',
    'no-source', 'title-figure', 'title-style', 'after-close', 'guessed-title', 'currency-mix', 'scale-style', 'acronym', 'spelling', 'notes-gap',
    'long-title', 'dense', 'long-bullet', 'deep-bullets', 'small-text', 'vague-title']) {
    assert.ok(c.includes(want), 'missing ' + want);
  }
  const mm = a.issues.find((i) => i.check === 'figure-mismatch');
  assert.deepEqual(mm.detail.values.map((v) => v.text), ['£420m', '£450m']);
  assert.equal(a.issues.find((i) => i.check === 'chart-claim').slide, 5);
  assert.equal(a.summary.labelTitles, 5);
  assert.equal(a.summary.checkedTitles, 10);
  assert.ok(a.issues.every((i, k) => k === 0 || ['high', 'medium', 'low'].indexOf(a.issues[k - 1].severity) <= ['high', 'medium', 'low'].indexOf(i.severity)), 'sorted by priority');
});

test('the revised deck is much cleaner', () => {
  const a1 = M.analyse(v1(), {}), a2 = M.analyse(v2(), {});
  assert.ok(a2.issues.length < a1.issues.length / 3);
  assert.equal(a2.summary.counts.high, 0);
  assert.ok(checks(a2).includes('duplicate-title'));
  assert.ok(checks(a2).includes('summary-unbacked'));
  assert.equal(a2.summary.labelTitles, 0);
});

test('settings change what is checked', () => {
  const read = M.analyse(v1(), { mode: 'read' });
  assert.ok(!checks(read).includes('over-time'));
  assert.ok(!checks(read).includes('small-text'));
  const none = M.analyse(v1(), { appendixFrom: 'none' });
  assert.equal(none.summary.appendix, 0);
  const from = M.analyse(v1(), { appendixFrom: 17 });
  assert.ok(from.slides.filter((s) => s.inAppendix).every((s) => s.n >= 17));
  const roomy = M.analyse(v1(), { minutes: 20 });
  assert.ok(!checks(roomy).includes('over-time'));
});

test('timing: notes, estimates, cuts and a fair split between speakers', () => {
  const a = M.analyse(v1(), { speakers: ['Ava', 'Ben', 'Cara'] });
  const t = a.timing;
  assert.equal(t.rows.reduce((s, r) => s + r.secs, 0), t.total);
  assert.ok(t.total > t.limit);
  assert.ok(t.cuts.length >= 1);
  assert.equal(t.speakers.length, 3);
  const seq = t.rows.map((r) => r.speaker);
  for (let i = 1; i < seq.length; i++) if (seq[i] !== seq[i - 1]) assert.ok(['Ava', 'Ben', 'Cara'].indexOf(seq[i]) > ['Ava', 'Ben', 'Cara'].indexOf(seq[i - 1]), 'speakers take contiguous runs');
  const loads = t.speakers.map((s) => s.secs);
  assert.ok(Math.max(...loads) < t.total * 0.5, 'no speaker carries half the talk');
  const r4 = t.rows.find((r) => r.n === 4);
  assert.equal(r4.fromNotes, true);
});

test('a big deck is analysed quickly', () => {
  const lines = [];
  for (let i = 0; i < 400; i++) lines.push('## Slide ' + i + ' shows revenue grew ' + (i % 30) + '% in 2026\n- Market worth £' + (400 + i) + 'm\n- CAC of £40\n');
  const d = M.readOutline(lines.join('\n'));
  const t0 = Date.now();
  const a = M.analyse(d, {});
  assert.equal(a.slides.length, 400);
  assert.ok(Date.now() - t0 < 4000, 'took ' + (Date.now() - t0) + ' ms');
});

// ------------------------------------------------------------ outputs
test('the fix list CSV is quoted safely and guards against formulas', () => {
  const a = M.analyse(v1(), {});
  const marks = {};
  marks[a.issues[0].id] = { status: 'fixed', note: '=HYPERLINK("x"), done' };
  const csv = M.issuesCsv(a, marks);
  const lines = csv.trim().split('\r\n');
  assert.equal(lines[0], 'Slide,Priority,Area,Check,Issue,Suggested fix,Status,Note');
  assert.equal(lines.length, a.issues.length + 1);
  assert.match(lines[1], /,Fixed,"'=HYPERLINK\(""x""\), done"$/);
});

test('storyline, summary, run sheet and title changes use the new titles', () => {
  const a = M.analyse(v1(), {});
  const nt = { 4: 'The UK market will be worth £420m by 2027' };
  const md = M.storylineMarkdown(a, nt);
  assert.match(md, /^# Wrenbury Wheels: student e-bike subscription: storyline/);
  assert.match(md, /4\. The UK market will be worth £420m by 2027 _\(was: Market overview\)_/);
  assert.match(md, /8\. Customer Segments and Their Spend _\(label, not a point\)_/);
  const ex = M.execSummary(a, nt);
  assert.match(ex, /^We recommend launching in Brighton in September 2027\./);
  assert.match(ex, /- The UK market will be worth £420m by 2027\./);
  assert.match(M.titleChanges(a, nt), /Slide 4\n {2}was: Market overview\n {2}now: The UK market/);
  const rs = M.runSheetCsv(a).split('\r\n');
  assert.equal(rs[0], 'Start,Slide,Title,Speaker,Seconds,Ends at,Timed from');
  assert.match(rs[1], /^0:00,1,/);
});

test('new titles are written into a copy of the .pptx and nothing else changes', () => {
  const b = bytes('case-deck-v1.pptx');
  const d = M.readPptx(b, 'v1.pptx');
  const res = M.retitlePptx(b, d, { 4: 'The UK market will be worth £420m by 2027 & growing <fast>', 11: 'Rivals lack theft cover', 8: '' });
  assert.deepEqual(res.changed, [4, 11]);
  const again = M.readPptx(res.bytes, 'out.pptx');
  assert.equal(again.slides[3].title, 'The UK market will be worth £420m by 2027 & growing <fast>');
  assert.equal(again.slides[10].title, 'Rivals lack theft cover');
  assert.equal(again.slides[7].title, d.slides[7].title);
  const z0 = M.readZip(b), z1 = M.readZip(res.bytes);
  assert.deepEqual(z1.entries.map((e) => e.name), z0.entries.map((e) => e.name));
  for (const e of z0.entries) {
    if (e.name === 'ppt/slides/slide4.xml' || e.name === 'ppt/slides/slide11.xml') continue;
    assert.deepEqual(Buffer.from(M.zipData(z1, e.name)), Buffer.from(M.zipData(z0, e.name)), e.name);
  }
});

test('a review file round-trips with marks, new titles and the deck itself', () => {
  const b = bytes('case-deck-v1.pptx');
  const d = M.readPptx(b, 'v1.pptx');
  const text = M.projectFile({ savedAt: '2026-12-01T10:00:00Z', settings: { minutes: 8 }, deck: d, marks: { x: { status: 'fine', note: 'ok' } }, newTitles: { 4: 'New' }, original: b });
  const p = M.readProject(text);
  assert.equal(p.settings.minutes, 8);
  assert.deepEqual(p.marks, { x: { status: 'fine', note: 'ok' } });
  assert.equal(p.newTitles[4], 'New');
  assert.deepEqual(Buffer.from(p.original), Buffer.from(b));
  assert.deepEqual(M.analyse(p.deck, p.settings).issues, M.analyse(d, { minutes: 8 }).issues);
  assert.throws(() => M.readProject('{"app":"other"}'), (e) => e.code === 'project');
  assert.throws(() => M.readProject('not json'), (e) => e.code === 'project');
});

test('the headline sentence and the version comparison', () => {
  const a1 = M.analyse(v1(), {}), a2 = M.analyse(v2(), {});
  assert.equal(M.headline(a1, true), 'Read title by title, the sample case deck makes no point on <strong>5 of its 10</strong> content slides, and quotes the market figure as <span class="mark">£420m on slide 4</span> but <span class="mark">£450m on slide 13</span>.');
  assert.match(M.headline(a2, false), /^Read title by title, this deck makes a point on <strong>every one of its 9<\/strong>/);
  const c = M.compareVersions(a1, a2);
  assert.ok(c.fixed.length > 20);
  assert.ok(c.added.length >= 3);
  assert.ok(c.retitled.some((r) => r.from === 'Subscriptions could pay back in 14 months'));
  const same = M.compareVersions(a1, a1);
  assert.equal(same.fixed.length, 0);
  assert.equal(same.retitled.length, 0);
});

test('the template CSV reads back as a ghost deck', () => {
  const d = M.readAny(M.templateCsv(), 'template.csv');
  assert.equal(d.kind, 'csv');
  assert.equal(d.slides.length, 5);
  assert.equal(d.slides[1].paras.length, 3);
});

test('OpenDocument decks: lists, notes, a chart object, a table and hidden slides', () => {
  const d = M.readAny(bytes('impress-deck.odp'), 'impress-deck.odp');
  assert.equal(d.kind, 'odp');
  assert.equal(d.title, 'Kit and travel budget');
  assert.equal(d.slides[1].title, 'Away travel costs rose 30% this season', 'text:s becomes a space');
  assert.deepEqual(d.slides[1].paras.slice(0, 3).map((p) => p.level), [0, 1, 2]);
  assert.equal(d.slides[1].paras[4].kind, 'source');
  assert.match(d.slides[1].notes, /^Coach hire is the main driver/);
  assert.deepEqual(d.slides[1].charts[0].series[0].vals, [2400, 3100]);
  assert.equal(d.slides[2].tables[0].rows[3][1], '15%');
  assert.equal(d.slides[3].titleSource, 'guessed');
  assert.equal(d.slides[4].hidden, true);
  assert.equal(d.slides[0].layout, 'Title and Content');
  const notPres = M.writeZip([{ name: 'mimetype', data: M.encodeUtf8('application/vnd.oasis.opendocument.text') }, { name: 'content.xml', data: M.encodeUtf8('<x/>') }]);
  assert.throws(() => M.readAny(notPres, 'x.odt'), (e) => e.code === 'odf');
});

test('rehearsal runs: totals, the last run against the plan, and advice', () => {
  const a = M.analyse(v1(), {});
  const rows = a.timing.rows;
  const full = { at: '2026-12-01T18:00:00Z', slides: rows.map((r) => ({ n: r.n, secs: r.secs + (r.n === 4 ? 40 : 0) })) };
  const partial = { at: '2026-12-02T18:00:00Z', slides: rows.filter((r) => r.n < 10).map((r) => ({ n: r.n, secs: r.secs })) };
  const quick = { at: '2026-12-03T18:00:00Z', slides: rows.filter((r) => r.n !== 7).map((r) => ({ n: r.n, secs: Math.round(r.secs * 0.8) })) };
  const s1 = M.rehearsalSummary(a, [full]);
  assert.equal(s1.last.total, a.timing.total + 40);
  assert.match(s1.advice, /^Your last run took 12:00 against a 10:00 slot: 2 min over\. Slide 4 \(\+40 s\) ran furthest past the plan: trim those first\.$/);
  const s2 = M.rehearsalSummary(a, [full, partial]);
  assert.match(s2.advice, /^Your last run stopped after slide 9: 4:51 for slides planned at 4:51, so slides 10-18 still use the estimate\.$/);
  assert.equal(s2.last.complete, false);
  const s3 = M.rehearsalSummary(a, [full, partial, quick]);
  assert.match(s3.advice, /faster than your last full run\. Slide 7 was skipped in this run\.$/);
  assert.deepEqual(s3.runs.map((r) => r.complete), [true, false, true]);
  const csv = M.rehearsalCsv(a, [full, quick]).split('\r\n');
  assert.equal(csv[0], 'Slide,Title,Planned seconds,Run 1 seconds,Run 2 seconds');
  assert.match(csv[csv.length - 2], /^,Total,680,720,/);
  const p = M.readProject(M.projectFile({ deck: v1(), rehearsals: [full, { at: 'bad', slides: [{ n: 'x', secs: 1 }, { n: 2, secs: 3.6 }] }] }));
  assert.deepEqual(p.rehearsals[1].slides, [{ n: 2, secs: 4 }]);
  assert.deepEqual(M.rehearsalSummary(a, []).runs, []);
});

test('the review as PowerPoint comments, on top of comments already there', () => {
  const b = bytes('case-deck-v1.pptx');
  const d = M.readPptx(b, 'v1.pptx');
  const a = M.analyse(d, {});
  const marks = {};
  marks[a.issues[0].id] = { status: 'fixed' };
  const plan = M.commentPlan(d, a, marks);
  assert.equal(plan[0].n, 1, 'deck-wide issues go on the first slide');
  assert.ok(plan.find((p) => p.n === 4).texts.some((t) => /^Fix: Same figure, different numbers\./.test(t)), 'a clash is noted on each slide it involves');
  assert.ok(plan.find((p) => p.n === 13).texts.some((t) => /£420m \(slide 4\), £450m \(slide 13\)/.test(t)));
  assert.ok(!plan.some((p) => p.texts.some((t) => t.indexOf(a.issues[0].message) >= 0)), 'issues marked fixed are left out');
  const r = M.exportPptx(b, d, a, { marks, comments: true, newTitles: { 8: 'Commuting students are the biggest segment' }, when: '2026-12-01T10:00:00.000' });
  assert.deepEqual(r.changed, [8]);
  assert.equal(r.comments, plan.reduce((n, p) => n + p.texts.length, 0), 'one comment per issue per slide it names');
  assert.ok(r.comments > a.issues.length, 'issues across slides are noted on each of them');
  const again = M.readPptx(r.bytes, 'out.pptx');
  assert.equal(again.slides[7].title, 'Commuting students are the biggest segment');
  assert.equal(M.readComments(r.bytes).length, r.comments);
  const z = M.readZip(r.bytes);
  for (const e of z.entries) if (/\.(xml|rels)$/.test(e.name)) assert.ok(M.parseXml(M.decodeText(M.zipData(z, e.name))).children.length, e.name);
  const ct = M.decodeText(M.zipData(z, '[Content_Types].xml'));
  assert.match(ct, /PartName="\/ppt\/commentAuthors\.xml"/);
  assert.match(ct, /PartName="\/ppt\/comments\/comment1\.xml"/);
  const r2 = M.exportPptx(r.bytes, again, M.analyse(again, {}), { comments: true, when: '2026-12-02T10:00:00.000' });
  const authors = M.decodeText(M.zipData(M.readZip(r2.bytes), 'ppt/commentAuthors.xml'));
  assert.equal((authors.match(/<p:cmAuthor /g) || []).length, 1, 'the same author is reused');
  assert.match(authors, new RegExp('lastIdx="' + (r.comments + r2.comments) + '"'));
  assert.equal(M.readComments(r2.bytes).length, r.comments + r2.comments);
});

test('the brief: questions are found and checked against the titles', () => {
  const brief = fs.readFileSync(path.join(SAMPLES, 'case-brief.txt'), 'utf8');
  assert.equal(M.readBrief(brief).length, 6, 'context lines and the time limit are not questions');
  assert.deepEqual(M.readBrief('Estimate the size of the market\nSome background text here.\n- Propose a price for students\nWhy now? And who pays?'),
    ['Estimate the size of the market', 'Propose a price for students', 'And who pays?']);
  const by = (a) => Object.fromEntries(a.brief.asks.map((q) => [q.text.split(' ').slice(0, 3).join(' '), q.status]));
  const a1 = M.analyse(v1(), { brief });
  assert.deepEqual(by(a1), { 'How large is': 'buried', 'Which city should': 'answered', 'What price should': 'buried', 'What are the': 'answered', 'How much investment': 'answered', 'What should the': 'missing' });
  assert.ok(checks(a1).includes('brief-missing') && checks(a1).includes('brief-buried'));
  const a2 = M.analyse(v2(), { brief });
  assert.equal(a2.brief.asks.filter((q) => q.status === 'answered').length, 5);
  const price = a2.brief.asks.find((q) => /price/.test(q.text));
  assert.equal(price.status, 'missing');
  assert.deepEqual(price.nearWords, ['price'], 'a missing answer names the words the nearest slide shares');
  assert.match(a2.issues.find((i) => i.check === 'brief-missing').message, /\(slide 17 mentions "price"\)\.$/);
  assert.deepEqual(M.analyse(v1(), {}).brief.asks, []);
  const noNumber = M.analyse(M.readOutline('## Brighton is the best city to launch first\n- Students like it\n## How we will price it\n- Cheaper than the bus'), { brief: 'How much should we charge per month for it?' });
  assert.ok(checks(noNumber).includes('brief-number') || checks(noNumber).includes('brief-missing'));
});

test('messages say what the figures are', () => {
  const a = M.analyse(v1(), {});
  const claim = a.issues.find((i) => i.check === 'chart-claim');
  assert.match(claim.message, /from 2023 to 2026 \(12% a year on average\)/, 'year categories give a yearly rate');
  const traced = a.issues.find((i) => i.check === 'title-figure' && i.slides[0] === 13);
  assert.match(traced.message, /^The title figure 14 months cannot be traced/);
});

test('plain present-tense verbs, dates, reference slides and course codes', () => {
  for (const t of ['Most customers find us through friends', 'The council backs the scheme', 'Prices vary widely between cities',
    'Cash runs out in March without new funding', 'Students like the flexibility more than the price', 'A swap shop costs little to run']) {
    assert.ok(M.looksLikePoint(t), t);
  }
  for (const t of ['Competitors like Lime and Tier', 'Customer care team', 'Parental leave policy', 'Back office costs', 'Bike rides by month']) {
    assert.ok(!M.looksLikePoint(t), t);
  }
  assert.deepEqual(M.findNumbers('Vote at the 8 December meeting, by March 31, with 40 members').map((f) => f.text), ['40']);
  const d = M.readOutline('# Society update\n## Members rose to 140 this term\n- 140 members on 30 November\n- MN2031 students joined\n## References\n- Union handbook 2026');
  const a = M.analyse(d, {});
  assert.equal(a.slides.find((s) => s.title === 'References').role, 'appendix');
  assert.ok(!a.issues.some((i) => i.check === 'acronym'), 'a course code is not an acronym');
});

test('speakers from a ghost-deck CSV, and a title figure only the summary has', () => {
  const csv = 'Slide,Title,Notes,Speaker\n1,Our society should run a swap shop,Hello everyone,Ava\n2,Students want a swap shop on campus,We asked 214 students,\n3,The union will host it in February,The hall is booked,Ben\n';
  const a = M.analyse(M.readGhostCsv(csv, 'team.csv'), {});
  assert.equal(a.timing.speakersFromDeck, true);
  assert.deepEqual(a.timing.speakers.map((s) => [s.name, s.slides]), [['Ava', [1, 2]], ['Ben', [3]]]);
  assert.deepEqual(M.analyse(M.readGhostCsv(csv, 'team.csv'), { speakers: 'Cara' }).timing.speakers.map((s) => s.name), ['Cara']);
  const s = M.analyse(M.readOutline('## Executive summary\n- Membership will reach 300 by June next year\n- The swap shop pays for itself\n## Membership will reach 300 by June\n- Sign-ups are steady\n## Next steps: vote on 8 December\n- Book the hall'), {});
  const tf = s.issues.find((i) => i.check === 'title-figure');
  assert.match(tf.message, /^The title figure 300 appears only in the executive summary/);
});

test('nouns that can be verbs stay labels; dates need a capital and no noun after', () => {
  for (const t of ['A closer look at the numbers', 'Trust in the brand by age group', 'Average rents in the city centre', 'Store visits in the last year',
    'Customer care in the first week', 'Join rate by channel', 'Know your customer process', 'Fit with our strategy and values', 'Savings run rate by month',
    'The agreed budget for 2027', 'Our seed funding round in detail', 'Competitors like the big four banks', 'In favour of option B', 'See appendix for details']) {
    assert.ok(!M.looksLikePoint(t), t);
  }
  for (const t of ['Commuters care about price above all', 'Young buyers trust reviews over adverts', 'Most users never open the app twice', 'Customers find us through friends']) {
    assert.ok(M.looksLikePoint(t), t);
  }
  const kept = (t) => M.findNumbers(t).map((f) => f.text);
  assert.deepEqual(kept('Up to 30 may leave'), ['30']);
  assert.deepEqual(kept('Since January 30 volunteers have helped'), ['30']);
  assert.deepEqual(kept('Decide by 31 January, or by March 31, to launch'), []);
});

test('a sources slide in the middle does not start the appendix', () => {
  const a = M.analyse(M.readOutline('## Students want a swap shop on campus\n- 72% would use it\n## Sources\n- Our survey\n## We should run it in February\n- The hall is free\n## Thank you\n## References\n- Union handbook'), {});
  const by = Object.fromEntries(a.slides.map((s) => [s.title, s]));
  assert.equal(by['We should run it in February'].presented, true);
  assert.equal(by['Sources'].inAppendix, false);
  assert.equal(by['References'].inAppendix, true);
});

test('verbs that are usually nouns still read as verbs in a sentence', () => {
  for (const t of ['Members like the new Thursday timetable', 'The tram looks like the best option', 'Few students know the hardship fund exists',
    'Students join for the socials', 'Option B fits our budget and timeline', 'Half dropped out before week three', 'It feels like a club, not a gym',
    'The cafe runs at a loss every winter', 'Graduates leave London within five years', 'Prices look high next to our rivals', 'Nobody likes the new logo',
    'Most users subscribe for a single month', 'Families book later every year']) {
    assert.ok(M.looksLikePoint(t), t);
  }
  assert.deepEqual(M.findNumbers('Sign the lease before the June 30 board meeting').map((f) => f.text), []);
  const a = M.analyse(M.readOutline('## Students want a swap shop on campus\n- 72% would use it\n## Thank you\n## References\n- Union handbook\n## Survey questions\n- Q1'), {});
  assert.ok(a.slides.filter((s) => /References|Survey/.test(s.title)).every((s) => s.inAppendix));
});
