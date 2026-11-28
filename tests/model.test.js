// Tests of the browser model, loaded from the MODEL block in app/index.html (or src/model.js before the first build).
// Run with: node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = path.join(__dirname, '..');
function loadModel() {
  const appPath = path.join(root, 'app', 'index.html');
  let source;
  if (fs.existsSync(appPath)) {
    const html = fs.readFileSync(appPath, 'utf8');
    source = html.slice(html.indexOf('/* MODEL START */'), html.indexOf('/* MODEL END */') + 15);
  } else source = fs.readFileSync(path.join(root, 'src', 'model.js'), 'utf8');
  const box = { module: { exports: {} } };
  vm.createContext(box);
  vm.runInContext(source, box);
  return box.module.exports;
}
const M = loadModel();
const data = (name) => fs.readFileSync(path.join(root, 'data', name), 'utf8');
const plain = (x) => JSON.parse(JSON.stringify(x));
// Values made inside the model's sandbox have their own Array prototype, so compare them as JSON.
const same = (actual, expected, msg) => assert.deepEqual(plain(actual), expected, msg);

test('dates: civil days round trip and UK, ISO, text and serial dates', () => {
  for (let d = -800; d < 30000; d += 37) assert.equal(M.fromIso(M.iso(d)), d);
  assert.equal(M.iso(M.parseWhen('29/07/2026 14:05').day), '2026-07-29');
  assert.equal(M.parseWhen('29/07/2026 14:05').secs, 14 * 3600 + 5 * 60);
  assert.equal(M.iso(M.parseWhen('2026-07-14 08:41:12').day), '2026-07-14');
  assert.equal(M.iso(M.parseWhen('Tue 14 Jul 2026').day), '2026-07-14');
  assert.equal(M.iso(M.parseWhen('07/29/2026').day), '2026-07-29', 'a month-first date is read when the day cannot be a month');
  assert.equal(M.iso(M.parseWhen('46217').day), '2026-07-14', 'spreadsheet serial numbers');
  assert.equal(M.parseWhen('31/09/2026'), null, 'an impossible date is refused');
  assert.equal(M.parseWhen('last Tuesday'), null);
  assert.equal(M.parseClock('9:05 pm'), 21 * 3600 + 300);
  assert.equal(M.dateText(M.fromIso('2026-11-28')), 'Sat 28 Nov 2026');
});

test('CSV: quotes, commas, line breaks, byte order mark, blank rows, title lines and delimiters', () => {
  const t = M.readTable('\ufeffSurvey responses\n\nName,Idea,Notes\n"Smith, Jo","Say ""hello""","line one\nline two"\n,,\nA,B,C\n');
  assert.equal(t.error, '');
  same(t.headers, ['Name', 'Idea', 'Notes']);
  assert.equal(t.rows.length, 2);
  same(t.rows[0].cells, ['Smith, Jo', 'Say "hello"', 'line one\nline two']);
  assert.equal(t.blank, 1);
  assert.equal(M.detectDelimiter('a;b;c\n1;2;3\n'), ';');
  assert.equal(M.detectDelimiter('Idea\tTeam\tNotes, more\nx\ty\tz\n'), '\t');
  assert.match(M.readTable('PK\u0003\u0004rubbish').error, /workbook/);
  assert.match(M.readTable('').error, /empty/);
  assert.equal(M.toCsv([['=SUM(A1)', 'a,b', 'say "hi"']]), "'=SUM(A1),\"a,b\",\"say \"\"hi\"\"\"\r\n");
});

test('answers: ranges, units, bands, rates and money are read, and unreadable ones are reported', () => {
  same(M.readVolume('200-300').v, [200, 250, 300]);
  same(M.readVolume('about 50 a week').v, [null, 217, null]);
  same(M.readVolume('10 a day').v, [null, 300, null]);
  same(M.readVolume('300 a year').v, [null, 25, null]);
  same(M.readVolume('1,200').v, [null, 1200, null]);
  assert.equal(M.readVolume('loads').err, 'not a number');
  same(M.readMinutes('2 hours').v, [null, 1200, null]);
  same(M.readMinutes('90 seconds').v, [null, 15, null]);
  same(M.readMinutes('1h 30m').v, [null, 900, null]);
  same(M.readMinutes('20-30').v, [200, 250, 300]);
  same(M.readMinutes('half an hour').v, [null, 300, null]);
  same(M.readShare('Half or more').v, [40, 60, 80]);
  same(M.readShare('About a quarter to a half').v, [20, 35, 50]);
  same(M.readShare('40%').v, [null, 40, null]);
  same(M.readRate('1 in 50').v, [null, 20, null]);
  same(M.readRate('2%').v, [null, 20, null]);
  same(M.readRate('never').v, [0, 0, 0]);
  same(M.readMoney('\u00a320-\u00a340', false, 10000000).v, [2000, 3000, 4000]);
  same(M.readMoney('\u00a31.2k', false, 10000000).v, [null, 120000, null]);
  assert.equal(M.readMoney('no', true, 1000000000).v, null);
  assert.equal(M.yesNo('Yes - goes to the couple'), 'yes');
  assert.equal(M.yesNo('Not sure'), 'unsure');
  assert.equal(M.normaliseDept('Customer services'), 'Customer services', 'team names are kept as typed');
  assert.equal(M.normaliseDept('shop floor'), 'Shop floor');
  assert.equal(M.teamGroup('Customer services'), 'Customer service', 'but counted with their kind of team');
  assert.equal(M.teamGroup('Shop floor'), 'Shops');
  assert.equal(M.teamGroup('Logistics / vans'), 'Operations');
  same(M.splitMulti('Draft or write text, Sort, tag or route things', M.HELP_OPTIONS), ['Draft or write text', 'Sort, tag or route things']);
});

test('the survey export: every column found by its meaning', () => {
  const r = M.readIdeas(data('kettlewick-ideas-form.csv'), 'form.csv');
  assert.equal(r.error, '');
  assert.equal(r.ideas.length, 22);
  const fields = r.mapping.map((x) => x.field).filter(Boolean).sort();
  same(fields, plain(M.FIELD_KEYS).sort());
  const first = r.ideas[0];
  assert.equal(first.title, "Tomorrow's order from today's leftovers");
  same(first.help, ['Forecast or plan', 'Pull details out of documents or forms']);
  same(first.systems, ['Till and sales', 'Ordering and stock']);
});

test('the messy export: reordered columns, UK dates, extra questions, blank rows and plain messages', () => {
  const r = M.readIdeas(data('kettlewick-shop-workshop.csv'), 'messy.csv');
  assert.equal(r.error, '');
  assert.equal(r.ideas.length, 7);
  assert.equal(r.blank, 3);
  const texts = r.messages.map((x) => x.text).join('\n');
  assert.match(texts, /"loads" could not be read \(not a number\)/);
  assert.match(texts, /"last Tuesday" is not a date/);
  assert.match(texts, /Row 10 has no idea in it/);
  assert.match(texts, /read as a daily figure/);
  const vans = r.ideas.find((x) => /van route/.test(x.title));
  same(vans.minutes, [null, 1200, null]);
  assert.equal(vans.dept, 'Logistics / vans');
  assert.equal(M.teamGroup(vans.dept), 'Operations');
  assert.match(vans.notes, /How did you hear about this survey\?: Shop meeting/);
});

test('near-duplicates across the two exports, and merging widens the ranges', () => {
  const p = M.newProject();
  M.addIdeas(p, M.readIdeas(data('kettlewick-ideas-form.csv'), 'a.csv'), '2026-07-27');
  M.addIdeas(p, M.readIdeas(data('kettlewick-shop-workshop.csv'), 'b.csv'), '2026-07-31');
  const pairs = M.findDuplicates(p).map((d) => d.a + '-' + d.b);
  same(pairs, ['I01-I23', 'I07-I24', 'I14-I25', 'I19-I26']);
  const msg = M.mergeIdeas(p, 'I01', 'I23');
  assert.match(msg, /Merged I23 into I01 \(now raised by 2 people\)/);
  same(M.findIdea(p, 'I01').minutes, [200, 250, 300]);
  assert.equal(M.findIdea(p, 'I23'), null);
  // Reading the same export again adds nothing.
  const again = M.addIdeas(p, M.readIdeas(data('kettlewick-ideas-form.csv'), 'a.csv'), '2026-08-01');
  assert.equal(again.added.length, 0);
  assert.equal(again.repeats, 22);
});

test('the sample project: ranking, the plan, charters and the two verdicts', () => {
  const p = M.readProject(data('sample-project.json')).project;
  const a = M.analyse(p);
  assert.equal(a.scored.length, 29);
  assert.equal(a.scored[0].id, 'I01');
  assert.equal(a.scored[a.scored.length - 1].id, 'I08', 'ideas that cannot be valued go last');
  same(a.portfolio.chosen.map((c) => c.id), ['I14', 'I17', 'I05'], 'the pinned sales pilot and the two best that fit beside it');
  assert.ok(a.portfolio.proven);
  assert.ok(a.portfolio.weeks <= p.round.capacity && a.portfolio.spend <= p.round.budget);
  assert.equal(a.verdicts.I01.verdict, 'scale');
  assert.equal(a.verdicts.I19.verdict, 'extend');
  const s = a.verdicts.I01.saving;
  assert.ok(s.lo <= s.point && s.point <= s.hi);
  assert.ok(s.lo >= M.findPilot(p, 'I01').minimum * 100);
  const due = M.reviewsDue(p, M.fromIso('2026-11-28'), 30);
  assert.equal(due.length, 1);
  assert.ok(due[0].overdue);
  for (const l of a.portfolio.left) assert.ok(l.why.length > 10, 'every idea left out says why');
});

test('portfolio search is exact: it matches brute force on small random cases', () => {
  let seed = 7;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  for (let k = 0; k < 60; k++) {
    const n = 2 + Math.floor(rnd() * 9), items = [];
    for (let i = 0; i < n; i++) items.push({ obj: Math.floor(rnd() * 90), weeks: 1 + Math.floor(rnd() * 8), spend: Math.floor(rnd() * 5) * 10000 });
    items.sort((a, b) => b.obj - a.obj);
    const cap = 4 + Math.floor(rnd() * 14), bud = Math.floor(rnd() * 6) * 10000, maxN = 1 + Math.floor(rnd() * 4);
    let best = 0;
    for (let mask = 0; mask < (1 << n); mask++) {
      let o = 0, w = 0, s = 0, c = 0;
      for (let i = 0; i < n; i++) if (mask & (1 << i)) { o += items[i].obj; w += items[i].weeks; s += items[i].spend; c++; }
      if (w <= cap && s <= bud && c <= maxN && o > best) best = o;
    }
    assert.equal(M.searchBest(items, cap, bud, maxN).obj, best);
  }
});

test('charters: minimum worthwhile, sample size and the Markdown and calendar files', () => {
  const p = M.readProject(data('sample-project.json')).project;
  const a = M.analyse(p);
  const c = a.drafts[0];
  assert.equal(c.ideaId, 'I14');
  assert.ok(c.minimum >= 5 && c.minimum <= c.target);
  assert.ok(c.samples >= 20);
  const md = M.charterMarkdown(c, p.settings.org);
  assert.match(md, /^# Pilot charter: Staff handbook questions\n/);
  assert.match(md, /## Stop, extend or scale/);
  assert.match(md, /Estimates, not promises/);
  const ics = M.icsFile(a.drafts.concat(p.pilots), M.fromIso('2026-11-28'));
  assert.match(ics, /^BEGIN:VCALENDAR\r\n/);
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
  for (const line of ics.split('\r\n')) assert.ok(Buffer.byteLength(line, 'utf8') <= 75, 'folded at 75 octets');
  // Only what is still to come: the three drafts' events and the email pilot's overdue review (the scaled pilot has none).
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 3 * a.drafts.length + 1);
  assert.match(ics, /SUMMARY:Overdue review: Draft replies to customer emails \(due 9 Nov 2026\)/);
  assert.doesNotMatch(ics, /Tomorrow's order/);
});

test('sales pilots: extra sales at their margin, a sales charter and a difference-in-differences verdict', () => {
  const p = M.readProject(data('sample-project.json')).project;
  const a = M.analyse(p);
  const c = a.drafts.find((x) => x.ideaId === 'I05');
  assert.equal(c.measure, 'sales');
  assert.equal(c.salesTarget, 236, '850 pounds a month across 12 sites is 2.36 a site a day');
  assert.ok(c.salesMinimum > 0 && c.salesMinimum <= c.salesTarget);
  assert.match(M.charterMarkdown(c, ''), /extra sales a site a day/);
  const s = a.scored.find((x) => x.id === 'I05');
  assert.equal(s.monthly.revenue[1], 42500, 'extra sales count at a 50% margin');
  M.agreePilot(p, a, 'I05', '2026-12-01');
  const pl = M.findPilot(p, 'I05');
  pl.evidence.saleslog = { name: 'sales.csv', text: data('example-upsell-sales-log.csv') };
  const v = M.judgePilot(pl);
  assert.equal(v.sales.hasControl, true);
  assert.equal(v.sales.closed, 27);
  assert.ok(v.saving.lo <= v.saving.point && v.saving.point <= v.saving.hi);
  assert.match(v.reasons[0], /a site a day/);
  // Without comparison sites the same log is judged on the pilot sites alone, with a caution.
  const lines = data('example-upsell-sales-log.csv').split('\r\n').filter((l, i) => i === 0 || /Pilot/.test(l));
  pl.evidence.saleslog = { name: 'pilot-only.csv', text: lines.join('\r\n') };
  const v2 = M.judgePilot(pl);
  assert.equal(v2.sales.hasControl, false);
  assert.ok(v2.cautions.some((x) => /No comparison sites/.test(x)));
  const r = M.readSalesLog('Date,Shop,Group,Sales\n2026-01-01,A,Pilot,\u00a312.50\n2026-01-02,A,Pilot,0\n2026-01-03,B,Maybe,10\nbad,A,Pilot,5\n2026-01-04,A,Pilot,20-30\n', { start: '2026-01-02' });
  same(r.pilotBefore, [1250]);
  assert.equal(r.closed, 1);
  assert.equal(r.messages.length, 4);
});

test('workshop estimates: the sheet, reading it back, lowest low, middle likely, highest high and disagreements', () => {
  const p = M.newProject();
  M.addIdeas(p, M.readIdeas(data('marrowby-workshop.tsv'), 'm.tsv'), '2026-11-21');
  const sheet = M.ratingsTemplate(p);
  assert.equal(sheet.split('\r\n')[0].split(',').slice(0, 3).join(','), 'Idea ID,Idea,Rater');
  assert.equal(sheet.split('\r\n').length, 11);
  const all = [];
  for (const n of ['aisha', 'tom', 'mei', 'kacper']) {
    const r = M.readRatings(data('marrowby-estimates/' + n + '.csv'), p, n + '.csv');
    assert.equal(r.error, '');
    r.ratings.forEach((x) => all.push(x));
  }
  assert.equal(all.length, 23);
  const summary = M.combineRatings(p, all);
  const plant = summary.find((r) => r.id === 'I01');
  same(plant.raters, ['Aisha', 'Tom', 'Mei', 'Kacper']);
  same(M.findIdea(p, 'I01').minutes, [20, 40, 100], 'two to ten minutes, likely four (the middle of 3 and 5)');
  same(M.findIdea(p, 'I01').volume, [500, 600, 800]);
  assert.equal(M.findIdea(p, 'I01').set.feasData, 2);
  assert.equal(plant.flags.length, 1);
  assert.match(plant.flags[0], /Minutes each: the likely figures run from 2 min to 10 min/);
  same(M.findIdea(p, 'I06').minutes, [null, 1200, null], 'an idea nobody estimated keeps its own figures');
  // Matching by a close name, and a sheet with nothing to match.
  assert.equal(M.matchIdea(p, '', 'cafe waste forecasting').id, 'I03');
  assert.match(M.readRatings('Colour,Size\nred,big\n', p, 'x.csv').error, /idea ID or idea name/);
  assert.match(M.ratingsCsv(summary), /Plant care answers,Minutes each,4,Aisha: 3 min; Tom: 2 min; Mei: 5 min; Kacper: 10 min,2 min,4 min,10 min,yes/);
});

test('the bootstrap is seeded: the same timings always give the same interval', () => {
  const before = [], after = [];
  for (let i = 0; i < 40; i++) { before.push(300 + (i * 37) % 120); after.push(220 + (i * 53) % 100); }
  const x = M.bootstrapSaving(before, after, 90, 12345), y = M.bootstrapSaving(before, after, 90, 12345);
  same(plain(x), plain(y));
  assert.ok(x.lo < x.point && x.point < x.hi);
  const wide = M.bootstrapSaving(before, after, 95, 12345);
  assert.ok(wide.lo <= x.lo && wide.hi >= x.hi, 'a 95% interval is at least as wide as a 90% one');
  const rng = M.mulberry32(1);
  same([rng(), rng(), rng()], [2693262067, 11749833, 2265367787]);
});

test('time logs: start and finish times, phases from dates, outliers and unreadable rows', () => {
  const charter = { ideaId: 'I99', start: '2026-09-07', weeks: 6, extendWeeks: 4, extensions: 0, baselineWeeks: 2, review: '2026-10-26', pilotUsers: 2 };
  const text = 'Date,Started,Finished,Mistake?\n01/09/2026,20:00,20:25,no\n02/09/2026,20:00,20:27,yes\n03/09/2026,20:00,23:59,no\n' +
    '08/09/2026,20:00,20:11,no\n09/09/2026,20:00,20:12,no\n10/09/2026,20:00,??,no\n31/09/2026,20:00,20:10,no\n';
  const r = M.readTimeLog(text, charter, 'log.csv');
  assert.equal(r.error, '');
  same(r.before, [1500, 1620]);
  same(r.after, [660, 720]);
  assert.equal(r.excluded.length, 1);
  assert.match(r.messages.join('\n'), /start or finish time could not be read/);
  assert.match(r.messages.join('\n'), /"31\/09\/2026" could not be read/);
  same(plain(r.errBefore), { tasks: 2, errors: 1 });
  assert.equal(M.readDuration('4:35', 'min'), 275);
  assert.equal(M.readDuration('1:02:03', 'min'), 3723);
  assert.equal(M.readDuration('4m 30s', 'min'), 270);
  assert.equal(M.readDuration('4.5', 'min'), 270);
  assert.equal(M.readDuration('90', 'sec'), 90);
});

test('decisions: logging moves the pilot on and an extension moves the review', () => {
  const p = M.readProject(data('sample-project.json')).project;
  const before = M.findPilot(p, 'I19').review;
  const e = M.decide(p, 'I19', 'extend', '2026-11-28', 'Grace Okafor', '');
  assert.equal(e.ruleSaid, 'extend');
  assert.equal(M.findPilot(p, 'I19').extensions, 1);
  assert.equal(M.fromIso(M.findPilot(p, 'I19').review) - M.fromIso(before), 28);
  assert.equal(M.analyse(p).verdicts.I19.final, true, 'after one extension the next review is final');
  const csv = M.decisionsCsv(p);
  assert.equal(csv.split('\r\n').length, 4);
});

test('project files: a saved project reopens to the same bytes, and bad files are refused plainly', () => {
  const text = data('sample-project.json');
  const r = M.readProject(text);
  same(r.messages, []);
  assert.equal(M.projectJson(r.project, M.fromIso('2026-11-28')), text);
  assert.equal(M.readProject('not json').project, null);
  assert.equal(M.readProject('[1,2]').project, null);
  const odd = M.readProject(JSON.stringify({ app: 'proof-of-value', ideas: [{ id: 'bad' }, { id: 'I01', title: 'x', volume: [5, 'a', 9] }, [1]], pilots: [{ ideaId: 'I01' }] }));
  assert.equal(odd.project.ideas.length, 1);
  assert.equal(odd.project.ideas[0].volume, null);
  assert.ok(odd.messages.some((x) => /without a proper ID/.test(x)));
  assert.ok(odd.messages.some((x) => /no readable start date/.test(x)));
});

test('an empty project and an empty file do not break anything', () => {
  const p = M.newProject();
  const a = M.analyse(p);
  assert.equal(a.scored.length, 0);
  assert.equal(a.portfolio.chosen.length, 0);
  assert.equal(M.registerCsv(p).split('\r\n').length, 2);
  assert.match(M.readIdeas('', 'x.csv').error, /empty/);
  assert.match(M.readIdeas('Colour,Size\nred,big\n', 'x.csv').error, /which column holds the ideas/);
});

// Loop 6 audit: each of these was a bug found by feeding the model odd, malformed and very large files.

test('audit: "during" and other everyday phase words are understood', () => {
  for (const w of ['During', 'during pilot', 'In pilot', 'Live', 'AI-assisted', 'new process', 'Pilot', 'after']) assert.equal(M.phaseOf(w), 'after', w);
  for (const w of ['Before', 'Baseline', 'old way', 'Usual', 'normal', 'existing process', 'as is', 'without']) assert.equal(M.phaseOf(w), 'before', w);
  assert.equal(M.phaseOf('lunchtime'), '?');
  const p = M.readProject(data('sample-project.json')).project;
  const log = M.readTimeLog('Phase,Minutes\n' + 'before,10\nduring,6\n'.repeat(5), M.findPilot(p, 'I19'), 'x.csv');
  assert.equal(log.before.length, 5);
  assert.equal(log.after.length, 5, 'rows marked "during" count as during the pilot');
});

test('audit: a quote mark that is never closed is reported, not silently swallowing the rest of the file', () => {
  const r = M.readIdeas('Idea,Team\n"Open quote,Shops\nNext idea,HR\n', 'q.csv');
  assert.equal(r.ideas.length, 1);
  assert.match(r.messages[0].text, /quote mark opened on row 2 is never closed/);
  assert.equal(r.messages[0].level, 'error');
  assert.equal(M.readTable('a,b\n"x,y\n').unclosed, 2);
  assert.equal(M.readTable('a,b\n"x",y\n').unclosed, 0);
  const p = M.readProject(data('sample-project.json')).project;
  assert.match(M.readTimeLog('Phase,Minutes\nbefore,"5\nduring,4\n', M.findPilot(p, 'I19'), 'q.csv').messages[0], /never closed/);
});

test('audit: a decimal comma is a decimal point; three digits after a comma are thousands', () => {
  same(M.readMinutes('12,5').v, [null, 125, null]);
  same(M.readVolume('1,250').v, [null, 1250, null]);
  same(M.readMoney('\u00a31,50', false, 10000000).v, [null, 150, null]);
  same(M.readVolume('1,5k').v, [null, 1500, null]);
});

test('audit: CSV cells that a spreadsheet could run as formulas are made text, plain negative numbers are not', () => {
  assert.equal(M.toCsv([['-3', '-4.1%', '-cmd', '-', '-2+3', '=1', '@x', '+1', 'ok']]), "-3,-4.1%,'-cmd,-,'-2+3,'=1,'@x,'+1,ok\r\n");
});

test('audit: the tray holds at most MAX_IDEAS ideas and says how many more were left out', () => {
  assert.equal(M.MAX_IDEAS, 5000);
  let text = 'Idea,Team\n';
  for (let i = 0; i < 5003; i++) text += 'Idea number ' + i + ',Shops\n';
  const p = M.newProject();
  const add = M.addIdeas(p, M.readIdeas(text, 'big.csv'), '2026-11-28');
  assert.equal(add.added.length, 5000);
  assert.equal(add.capped, 3);
  assert.match(add.messages[add.messages.length - 1], /holds up to 5,000 ideas, so 3 more ideas from big\.csv were not added/);
  const again = M.addIdeas(p, M.readIdeas('Idea,Team\nOne more,HR\n', 'one.csv'), '2026-11-28');
  assert.equal(again.capped, 1);
  assert.match(again.messages[0], /1 more idea from one\.csv was not added/);
});

test('audit: an idea sent in by many people is still found as a duplicate', () => {
  for (const [n, copies] of [[300, 60], [2600, 2500]]) {
    let t = 'Idea,Your name,Team,What task would AI help with\n';
    for (let i = 0; i < n; i++) t += i < copies ? 'Chatbot for the website,Person ' + i + ',Shops,Answer customer questions about opening hours allergens and cake orders\n' : 'Idea ' + i + ' rota,Person ' + i + ',HR,Plan the rota number ' + i + ' for shop ' + (i % 10) + '\n';
    const p = M.newProject();
    M.addIdeas(p, M.readIdeas(t, 'popular.csv'), '2026-11-28');
    const d = M.findDuplicates(p);
    assert.ok(d.length >= copies - 1 || d.length === 500, n + ' ideas: ' + d.length + ' pairs');
    same(d.slice(0, 2).map((x) => x.a + '-' + x.b), ['I01-I02', 'I01-I03']);
  }
});

test('audit: the what-ifs reuse each idea\'s eligibility and give the same plans as a fresh search', () => {
  const p = M.readProject(data('sample-project.json')).project;
  const a = M.analyse(p);
  const cache = Object.create(null);
  same(M.choosePortfolio(p, a.scored, false, cache), plain(M.choosePortfolio(p, a.scored, false)));
  same(M.choosePortfolio(p, a.scored, false, cache), plain(M.choosePortfolio(p, a.scored, false)), 'a filled cache gives the same plan');
  assert.equal(Object.keys(cache).length, a.scored.length);
});

// Loop 7: the independent review's findings, one test each.

test('review 1: pilots already agreed for a round use up its people-weeks, budget and places', () => {
  const p = M.readProject(data('sample-project.json')).project;
  let a = M.analyse(p);
  const total = (pf) => pf.weeks + pf.committedWeeks;
  for (let k = 0; k < 6 && a.drafts.length; k++) {
    M.agreePilot(p, a, a.drafts[0].ideaId, '2026-11-28');
    a = M.analyse(p);
    assert.ok(total(a.portfolio) <= p.round.capacity, 'never more people-weeks than the round has');
    assert.ok(a.portfolio.spend + a.portfolio.committedSpend <= p.round.budget);
    assert.ok(a.portfolio.chosen.length + a.portfolio.committed.length <= p.round.maxPilots, 'never more pilots than places');
  }
  assert.equal(a.portfolio.committed.length, 3);
  assert.equal(a.portfolio.chosen.length, 0);
  assert.match(a.portfolio.left.find((l) => l.eligible).why, /after the pilots already agreed|next to the pilots already agreed/);
});

test('review 2: an idea merged into another stays recognised when the same export is read again', () => {
  const p = M.newProject();
  const text = 'Idea,Your name,Team,What task today\nChase clients for missing records,Ann Lee,Bookkeeping,Emailing clients for missing receipts\nChasing clients for missing records,Bob Hale,Bookkeeping,Emailing clients for the receipts they have not sent\n';
  M.addIdeas(p, M.readIdeas(text, 'q1.csv'), '2027-01-25');
  M.mergeIdeas(p, 'I01', 'I02');
  const again = M.readProject(M.projectJson(p, M.fromIso('2027-01-25'))).project;
  const add = M.addIdeas(again, M.readIdeas(text, 'q1.csv'), '2027-04-25');
  assert.equal(add.added.length, 0);
  assert.equal(add.repeats, 2);
  assert.match(add.messages[1], /was merged into I01 before/);
});

test('review 4: other wordings of the questions are matched, and missing ones are said plainly', () => {
  const h = 'Your idea,Which part of the practice do you work in?,Which kinds of AI help would suit it?,Where is that data held today?,Would clients see the output or talk to it?,Who would be willing to lead a small pilot?,Times a month,Minutes each';
  const r = M.readIdeas(h + '\nClient onboarding pack,Tax,Draft or write text,In one system,Yes,Priya,20,30\n', 'practice.csv');
  const by = {};
  r.mapping.forEach((x) => { by[x.header] = x.field; });
  same([by['Which part of the practice do you work in?'], by['Which kinds of AI help would suit it?'], by['Where is that data held today?'],
    by['Would clients see the output or talk to it?'], by['Who would be willing to lead a small pilot?']], ['dept', 'help', 'dataWhere', 'customer', 'owner']);
  assert.equal(r.ideas[0].customer, 'yes');
  const texts = r.messages.map((x) => x.text);
  assert.ok(texts.some((t) => /No column was matched to "Personal data", so no idea is flagged for using personal data/.test(t)));
  assert.ok(texts.some((t) => /No column was matched to "Decisions about people"/.test(t)));
  const blank = M.readIdeas('Idea,Team,Would customers see it?\nA,Tax,\nB,Tax,\n', 'blank.csv');
  assert.ok(blank.messages.some((x) => x.level === 'error' && /column is empty in every row, so no idea is flagged for customers/.test(x.text)));
  const extra = M.readIdeas('Idea,Team,What is your favourite biscuit?\nA,Tax,Custard cream\n', 'extra.csv');
  assert.ok(extra.messages.some((x) => /"What is your favourite biscuit\?" was not matched to any question/.test(x.text)));
});

test('review 5: team names are kept, rates come from the team, its kind of team or the default, and say which', () => {
  const s = M.defaultSettings();
  same(M.rateFor(s, 'Bookkeeping'), { pence: 2350, source: 'like', like: 'Finance' });
  same(M.rateFor(s, 'Partners'), { pence: 1800, source: 'default', like: '' });
  s.hourly.splice(s.hourly.length - 1, 0, ['Partners', 9000]);
  same(M.rateFor(s, 'partners'), { pence: 9000, source: 'own', like: '' });
  const p = M.newProject();
  M.addIdeas(p, M.readIdeas('Idea,Team,Times a month,Minutes each\nBank reconciliations,Bookkeeping,40,30\n', 'x.csv'), '2027-01-01');
  assert.equal(p.ideas[0].dept, 'Bookkeeping');
  p.ideas[0].set.hourly = 4000;
  assert.equal(M.analyse(p).scored[0].drivers.hourly, 4000, 'one idea can have its own rate');
});

test('review 6: "coding" and "code" share a stem, so the obvious duplicate is found', () => {
  assert.equal(M.keyWords('Read receipts and code them to the ledger').join(' '), 'read receipt cod ledger');
  const p = M.newProject();
  M.addIdeas(p, M.readIdeas('Idea,Your name,Team\nRead receipts and code them to the ledger,Ann Lee,Bookkeeping\nReading receipts and coding them,Ann Lee,Bookkeeping\n', 'x.csv'), '2027-01-01');
  assert.equal(M.findDuplicates(p).length, 1);
});

test('review 7: an idea that cannot be measured in a sensible time is left out of the plan, in step with its charter check', () => {
  const p = M.newProject();
  p.round.start = '2027-02-01';
  M.addIdeas(p, M.readIdeas('Idea,Team,Times a month,Minutes each,How much could AI save?\nYear-end pack,Partners,6,240,About a quarter to a half\nInvoice coding,Bookkeeping,900,6,Half or more\n', 'x.csv'), '2027-01-01');
  const a = M.analyse(p);
  const left = a.portfolio.left.find((l) => l.id === 'I01');
  assert.match(left.why, /^cannot be measured in a sensible time: at about 6 tasks a month it would take \d+ weeks/);
  const c = M.charterFor(a.byId.I01, p.ideas[0], p);
  assert.match(M.charterChecks(c, M.fromIso('2027-01-01'), 12).map((k) => k.text).join(' '), /longer than the 12 weeks this project allows/);
});

test('review 9: an unreadable date is reported even when the phase column decides the period', () => {
  const pl = M.findPilot(M.readProject(data('sample-project.json')).project, 'I19');
  const log = M.readTimeLog('Date,Phase,Minutes\n32/12/2026,before,5\n2026-10-01,during,4\n', pl, 'x.csv');
  assert.equal(log.before.length, 1);
  assert.match(log.messages[0], /Row 2: the date "32\/12\/2026" could not be read; the phase column said before the pilot, so the row still counts/);
});

test('review 17: the reason names the expected and the likely value', () => {
  const a = M.analyse(M.readProject(data('sample-project.json')).project);
  assert.match(a.scored[0].reason, /Expected \u00a315,620 a year \(likely \u00a314,724, range \u00a35,616 to \u00a329,210\)/);
  assert.ok(a.scored.every((s) => s.quadrant !== 'Not now'));
});

// Loop 8: a third kind of organisation (an invented housing co-operative): its forms export, timesheet log and usage export.

const fixture = (name) => fs.readFileSync(path.join(__dirname, 'fixtures', name), 'utf8');

test('a housing co-operative\'s export: tenants, month-first dates, "monthly", "2 days", "rarely" and "a lot"', () => {
  const r = M.readIdeas(fixture('coop-ideas.csv'), 'coop-ideas.csv');
  assert.equal(r.ideas.length, 9);
  const by = {};
  r.mapping.forEach((x) => { by[x.header] = x.field; });
  assert.equal(by['Would tenants see it or talk to it?'], 'customer');
  assert.equal(by['How much of that could AI take off you?'], 'share');
  assert.equal(by['Happy to help test it?'], 'owner');
  assert.ok(r.messages.some((m) => /read month first/.test(m.text)));
  assert.equal(r.ideas[0].submitted, '2027-01-14');
  const t = (title) => r.ideas.find((x) => x.title.indexOf(title) === 0);
  same(t('Board pack').volume, [null, 1, null], '"monthly" is once a month');
  same(t('Newsletter').minutes, [null, 9000, null], '"2 days" is two working days of 7.5 hours');
  assert.equal(t('Newsletter').volume, null, '"4 a year" rounds to none, so it is reported rather than valued at nothing');
  same(t('Viewing slots').errRate, [0, 10, 20], '"rarely" is about 1 in 100');
  same(t('Viewing slots').share, [40, 60, 80], '"a lot" is half or more');
  assert.equal(M.normaliseRow({ title: 'x', name: 'Ann Lee', owner: 'Yes - me' }).idea.owner, 'Ann Lee');
  assert.equal(M.normaliseRow({ title: 'x', name: 'Ann Lee', owner: 'No' }).idea.owner, '');
  assert.equal(M.normaliseRow({ title: 'x', name: 'Ann Lee', owner: 'Noel Hart' }).idea.owner, 'Noel Hart', 'a name starting with "No" stays a name');
});

test('a timesheet with a yes/no "With AI?" column and h:mm times, and a usage export with last-active dates', () => {
  const p = M.newProject();
  p.round.start = '2027-03-01';
  M.addIdeas(p, M.readIdeas(fixture('coop-ideas.csv'), 'coop-ideas.csv'), '2027-01-20');
  const a = M.analyse(p), c = M.charterFor(a.byId.I01, p.ideas[0], p);
  c.status = 'agreed'; c.start = '2027-03-01';
  c.evidence = { timelog: { name: 't', text: fixture('coop-timelog.csv') }, usage: { name: 'u', text: fixture('coop-usage.csv') }, errorlog: null, saleslog: null };
  const v = M.judgePilot(c);
  assert.equal(v.log.columns.duration, 'Time spent (h:mm)');
  same([v.log.before.length, v.log.after.length], [18, 18]);
  assert.equal(v.verdict, 'extend');
  assert.match(v.reasons[0], /^The time saving clears the bar/);
  assert.match(v.reasons[1], /^Adoption is 50% of the 4 pilot users/);
  assert.equal(M.parseWhen('3/4/2027', 'mdy').day, M.fromIso('2027-03-04'));
  assert.equal(M.parseWhen('3/4/2027').day, M.fromIso('2027-04-03'), 'day first unless the column says otherwise');
});
