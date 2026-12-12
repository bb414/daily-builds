'use strict';
/* Reading payslips, spreadsheets, timesheets, calendars and rota lines. */
const test = require('node:test');
const assert = require('node:assert/strict');
const { load, read } = require('./helpers');
const { M } = load();
const same = (a, b, msg) => assert.equal(JSON.stringify(a), JSON.stringify(b), msg);

test('money and dates are read in the forms people write them', () => {
  const money = [['£1,234.56', 123456], ['1234.5', 123450], ['(12.40)', -1240], ['-£5.00', -500], ['12.40-', -1240], ['£0', 0], ['1.234,56', 123456], ['3,5', 350], ['', null], ['abc', null], ['12.40 CR', 1240], ['GBP 7.10', 710]];
  for (const [t, p] of money) assert.equal(M.parseMoney(t), p, t);
  const dates = [['28/11/2026', '2026-11-28'], ['28/11/26', '2026-11-28'], ['2026-11-28', '2026-11-28'], ['28 Nov 2026', '2026-11-28'], ['Fri 28th November 2026', '2026-11-28'],
    ['November 28, 2026', '2026-11-28'], ['11/28/2026', '2026-11-28'], ['28.11.2026', '2026-11-28'], ['46354', '2026-11-28'], ['2026-11-28T00:00:00Z', '2026-11-28'], ['31/02/2026', null], ['TBC', null]];
  for (const [t, d] of dates) assert.equal(M.parseDate(t), d, t);
  assert.equal(M.parseDate('03/04/2026', 'us'), '2026-03-04');
});

test('CSV with quotes, commas inside fields, a byte order mark and semicolons', () => {
  const r = M.parseCSV('﻿a,b,c\r\n"x, y","say ""hi""",3\r\n\r\n');
  assert.equal(r.rows[1][0], 'x, y');
  assert.equal(r.rows[1][1], 'say "hi"');
  assert.equal(M.parseCSV('a;b;c\n1;2;3\n').delimiter, ';');
  assert.equal(M.parseCSV('a\tb\tc\n1\t2\t3\n').delimiter, '\t');
  assert.equal(M.toCSV([['a,b', 'c"d', 'e']]), '"a,b","c""d",e\r\n');
});

test('a payslip copied out of a PDF is read field by field', () => {
  const s = M.parsePayslipText(read('samples/payslips/fernside-2026-07.txt'), { name: 'f.txt' });
  assert.equal(s.employer, 'FERNSIDE LEISURE CENTRE');
  assert.equal(s.payDate, '2026-07-24');
  assert.equal(s.code, '1257L M1');
  assert.equal(s.niLetter, 'A');
  assert.equal(s.period, 4);
  assert.equal(s.periodStart, '2026-06-16');
  assert.equal(s.periodEnd, '2026-07-15');
  assert.equal(s.totals.gross, 134520);
  assert.equal(s.totals.net, 126222);
  assert.equal(M.itemAmount(s, 'tax'), 5920);
  assert.equal(M.itemAmount(s, 'ni'), 2378);
  assert.equal(s.ytd.taxable, 316920);
  const basic = s.items.find((i) => i.type === 'basic');
  assert.equal(basic.units, 118); assert.equal(basic.rate, 1140); assert.equal(basic.amount, 134520);
  assert.ok(s.read.some((r) => r.field === 'niNumber'), 'the NI number is noticed');
  assert.ok(!JSON.stringify(s).includes('QQ 12 34 56'), 'the NI number is not kept');
});

test('other payslip layouts: label and value lists, YTD columns, refunds and sacrifice', () => {
  const a = M.parsePayslipText([
    'Acme Coffee Ltd', 'Pay advice', 'Pay date: 31/10/2026', 'Tax code: S1257L', 'NI category: M', 'Pay frequency: Monthly',
    'Description          This period    Year to date',
    'Salary                1,600.00        11,200.00',
    'Holiday pay              80.00           160.00',
    'Salary sacrifice pension 64.00',
    'PAYE tax                111.20           778.40',
    'Employee NI              45.12           315.84',
    'Student Loan Plan 2      0.00             0.00',
    'Net pay              1,459.68'].join('\n'));
  assert.equal(a.employer, 'Acme Coffee Ltd');
  assert.equal(a.payDate, '2026-10-31');
  assert.equal(a.code, 'S1257L');
  assert.equal(a.niLetter, 'M');
  assert.equal(a.freq, 'monthly');
  assert.equal(a.items.find((i) => i.type === 'basic').amount, 160000);
  assert.equal(a.items.find((i) => i.type === 'holiday').amount, 8000);
  assert.equal(a.items.find((i) => i.type === 'sacrifice').amount, -6400);
  assert.equal(M.itemAmount(a, 'tax'), 11120);
  assert.equal(a.ytd.tax, 77840);
  assert.equal(a.totals.gross, 161600);
  const r = M.parsePayslipText('Pay Date 25/09/2026\nTax Code 1257L\nBasic Pay 100.00\nTax refund 132.20\nNet Pay 232.20');
  assert.equal(M.itemAmount(r, 'tax'), -13220);
  const w = M.parsePayslipText('Hours 20 x 12.71 254.20\nBonus box office 50.00');
  assert.equal(w.warnings.length >= 1, true, 'no pay date is reported');
  assert.equal(w.items.find((i) => i.type === 'bonus').label, 'Bonus box office', 'letters x inside words are kept');
});

test('the payroll export and a messy hand-kept spreadsheet', () => {
  const exp = M.importPayslipCSV(read('samples/payslips/northgate-payslips-export.csv'));
  assert.equal(exp.slips.length, 14);
  assert.equal(exp.problems.length, 0);
  const s = exp.slips[1];
  assert.equal(s.freq, 'weekly'); assert.equal(s.period, 24); assert.equal(s.code, 'BR');
  assert.equal(s.periodStart, '2026-09-07'); assert.equal(s.ytd.taxable, 48350);
  const messy = M.importPayslipCSV(read('samples/messy/northgate-payslips-by-hand.csv'));
  assert.equal(messy.headerRow, 4);
  assert.equal(messy.slips.length, 15);
  same(messy.problems.map((p) => p.reason), ['Pay date "TBC" could not be read.', 'Totals row skipped.']);
  const p = M.emptyProject();
  const rep = M.importFile(p, { name: 'northgate-payslips-by-hand.csv', text: read('samples/messy/northgate-payslips-by-hand.csv') });
  assert.equal(rep.added, 14);
  assert.equal(rep.duplicates, 1);
  assert.equal(p.jobs[0].name, 'Northgate Tap Room', 'the job is named from the title row above the table');
  assert.equal(p.jobs[0].freq, 'weekly');
  const long = M.importPayslipCSV('Pay date,Element,Hours,Rate,Amount\n28/11/2026,Basic pay,10,12.71,127.10\n28/11/2026,PAYE tax,,,0\n28/11/2026,Net pay,,,127.10\n');
  assert.equal(long.long, true);
  assert.equal(long.slips.length, 1);
  assert.equal(long.slips[0].totals.net, 12710);
  const none = M.importPayslipCSV('When,Paid,Kept\n28/11/2026,120.00,96.00\n05/12/2026,80.00,64.00\n');
  assert.equal(none.slips.length, 0);
  assert.equal(none.needsMapping, true);
  same(none.columns.map((c) => c.name), ['When', 'Paid', 'Kept']);
  const picked = M.importPayslipCSV('When,Paid,Kept\n28/11/2026,120.00,96.00\n05/12/2026,80.00,64.00\n', { columns: ['payDate', 'gross', 'net'] });
  assert.equal(picked.slips.length, 2);
  assert.equal(picked.slips[0].totals.gross, 12000);
  assert.equal(picked.slips[1].totals.net, 6400);
  const noDate = M.importPayslipCSV('Gross,Tax\n100,0\n', { columns: ['gross', 'tax'] });
  assert.match(noDate.problems[0].reason, /pay date/);
  assert.equal(M.importShiftsCSV('Day,From,Until\n01/12/2026,9am,5pm\n').shifts[0].hours, 8);
  const sh = M.importShiftsCSV('When,A,B\n01/12/2026,9am,5pm\n');
  assert.equal(sh.needsMapping, true);
  const sh2 = M.importShiftsCSV('When,A,B\n01/12/2026,9am,5pm\n', { columns: ['date', 'start', 'end'] });
  assert.equal(sh2.shifts[0].hours, 8);
});

test('timesheets, calendars (with British Summer Time) and rota lines', () => {
  const t = M.importShiftsCSV(read('samples/shifts/northgate-timesheet.csv'));
  assert.equal(t.shifts.length, 50);
  assert.equal(t.problems[0].reason, 'Shift marked "Declined": skipped.');
  const ov = M.importShiftsCSV('Date,Start,End,Break\n05/12/2026,18:00,00:30,30\n');
  assert.equal(ov.shifts[0].hours, 6, 'an overnight shift runs past midnight');
  const cal = M.parseICS(read('samples/shifts/fernside-calendar.ics'));
  assert.equal(cal.shifts.length, 23);
  assert.equal(cal.skipped, 2);
  const utc = M.parseICS('BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20260710T160000Z\nDTEND:20260710T200000Z\nSUMMARY:Bar shift\\; late\nEND:VEVENT\nBEGIN:VEVENT\nDTSTART:20261210T160000Z\nDTEND:20261210T200000Z\nSUMMARY:Bar shift\nEND:VEVENT\nEND:VCALENDAR');
  assert.equal(utc.shifts[0].start, 17 * 60, 'summer: 16:00 UTC is 17:00 in the UK');
  assert.equal(utc.shifts[1].start, 16 * 60, 'winter: no change');
  assert.equal(utc.shifts[0].employer, 'Bar ; late', 'escaped semicolons are read back');
  const rota = M.parseRotaText('Fri 20 Nov 18:00-00:30 (30 min break) Northgate\nSat 21 Nov 9-5pm\nSun 22 Nov 6-11pm\nlunch with Sam', { asOf: '2026-12-12' });
  same(rota.shifts.map((s) => [s.date, s.start, s.hours]), [['2026-11-20', 1080, 6], ['2026-11-21', 540, 8], ['2026-11-22', 1080, 5]]);
  assert.equal(rota.problems.length, 0);
  const p = M.emptyProject();
  assert.equal(M.sniffFile('rota.txt', 'Tue 1 Dec 18:00-22:00 Cafe'), 'rota', 'a single rota line is still a rota');
  const rep = M.importFile(p, { name: 'rota.txt', text: 'Tue 1 Dec 18:00-22:00 Cafe' }, { asOf: '2026-12-12' });
  assert.equal(rep.added, 1);
  assert.equal(p.payslips.length, 0);
});

test('what kind of file it is', () => {
  assert.equal(M.sniffFile('x.ics', 'BEGIN:VCALENDAR'), 'calendar');
  assert.equal(M.sniffFile('x.json', '{"jobs":[]}'), 'project');
  assert.equal(M.sniffFile('a.csv', read('samples/shifts/northgate-timesheet.csv')), 'shifts');
  assert.equal(M.sniffFile('a.csv', read('samples/payslips/northgate-payslips-export.csv')), 'payslips');
  assert.equal(M.sniffFile('a.txt', read('samples/payslips/fernside-2026-04.txt')), 'payslip-text');
  assert.equal(M.sniffFile('a.txt', read('samples/templates/rota-lines-example.txt')), 'rota');
  const p = M.emptyProject();
  const bad = M.importFile(p, { name: 'notes.csv', text: 'colour,size\nred,10\n' });
  assert.equal(bad.added, 0);
  assert.ok(bad.problems.length >= 1);
});

test('saved checks open again exactly, and junk is refused', () => {
  const p = M.emptyProject();
  M.importFile(p, { name: 'fernside-2026-07.txt', text: read('samples/payslips/fernside-2026-07.txt') });
  const back = M.loadProject(M.saveProject(p));
  assert.equal(back.project.payslips.length, 1);
  assert.equal(back.project.payslips[0].totals.gross, 134520);
  assert.match(M.loadProject('not json').error, /not valid JSON/);
  assert.match(M.loadProject('{"a":1}').error, /no jobs or payslips/);
});
