// Runs the JavaScript model over every sample (and a set of made-up inputs
// that reach the corners the samples do not) and prints one JSON document:
// for each case, what was read, the events, the findings, every file the
// model writes and the hours. tests/py/test_parity.py runs the Python port on
// the same inputs and compares the two field by field.
//
//   node tests/js/dump.js > dump.json
//
// Each case lists its inputs as a path under the repository or as base64, so
// the Python side reads exactly the same bytes.
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModel, ROOT } = require('./load-model.js');

const M = loadModel();
const U = M.util;
const TODAY = U.dayNum(2026, 12, 24);
const NOW = Date.UTC(2027, 0, 1, 12, 0, 0);

function fromFile(rel) { return { name: path.basename(rel), path: rel }; }
function fromText(name, text) { return { name: name, b64: Buffer.from(text, 'utf8').toString('base64') }; }
function fromBytes(name, bytes) { return { name: name, b64: Buffer.from(bytes).toString('base64') }; }
function load(inp) {
  const bytes = inp.path ? fs.readFileSync(path.join(ROOT, inp.path)) : Buffer.from(inp.b64, 'base64');
  return { name: inp.name, bytes: new Uint8Array(bytes) };
}

// --- the samples ----------------------------------------------------------------
function sampleFiles() {
  const out = [];
  ['samples', 'samples/awkward'].forEach(function (dir) {
    fs.readdirSync(path.join(ROOT, dir)).sort().forEach(function (f) {
      const full = path.join(ROOT, dir, f);
      if (fs.statSync(full).isFile()) out.push(dir + '/' + f);
    });
  });
  return out;
}

// --- made-up inputs for the corners -----------------------------------------------
const CRLF = function (lines) { return lines.join('\r\n') + '\r\n'; };

const ICS_RULES = CRLF([
  'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Example//Rules//EN', 'X-WR-CALNAME:Rules\\, repeats and zones', 'X-WR-TIMEZONE:Europe/London',
  'BEGIN:VTIMEZONE', 'TZID:Custom Zone', 'BEGIN:STANDARD', 'DTSTART:19701025T030000', 'TZOFFSETFROM:+0200', 'TZOFFSETTO:+0100',
  'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU', 'END:STANDARD', 'BEGIN:DAYLIGHT', 'DTSTART:19700329T020000', 'TZOFFSETFROM:+0100',
  'TZOFFSETTO:+0200', 'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU', 'END:DAYLIGHT', 'END:VTIMEZONE',
  'BEGIN:VEVENT', 'UID:monthly-2tu', 'SUMMARY:Board meeting', 'DTSTART;TZID=America/New_York:20270112T090000',
  'DTEND;TZID=America/New_York:20270112T103000', 'RRULE:FREQ=MONTHLY;BYDAY=2TU;COUNT=6', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:last-day', 'SUMMARY:Month end figures', 'DTSTART;VALUE=DATE:20270131', 'DTEND;VALUE=DATE:20270201',
  'RRULE:FREQ=MONTHLY;BYMONTHDAY=-1;UNTIL=20270630', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:alt-days', 'SUMMARY:Physio exercises', 'DTSTART:20270104T073000Z', 'DURATION:PT20M',
  'RRULE:FREQ=DAILY;INTERVAL=2;UNTIL=20270120T073000Z', 'EXDATE:20270108T073000Z', 'RDATE:20270125T073000Z', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:mwf', 'SUMMARY:Gym', 'DTSTART;TZID=Custom Zone:20270104T180000', 'DTEND;TZID=Custom Zone:20270104T190000',
  'RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;COUNT=9', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:weekly-moved', 'SUMMARY:Team stand-up', 'DTSTART;TZID=Europe/London:20270104T093000',
  'DTEND;TZID=Europe/London:20270104T094500', 'RRULE:FREQ=WEEKLY;UNTIL=20270201T093000Z', 'SEQUENCE:4', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:weekly-moved', 'RECURRENCE-ID;TZID=Europe/London:20270111T093000', 'SUMMARY:Team stand-up (moved)',
  'DTSTART;TZID=Europe/London:20270112T140000', 'DTEND;TZID=Europe/London:20270112T143000', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:weekly-moved', 'RECURRENCE-ID;TZID=Europe/London:20270118T093000', 'STATUS:CANCELLED',
  'SUMMARY:Team stand-up', 'DTSTART;TZID=Europe/London:20270118T093000', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:yearly', 'SUMMARY:Insurance renewal', 'DTSTART;VALUE=DATE:20270315', 'RRULE:FREQ=YEARLY;COUNT=3', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:setpos', 'SUMMARY:Last working day', 'DTSTART:20270129T170000', 'DTEND:20270129T173000',
  'RRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=4', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:floating', 'SUMMARY:Floating lunch', 'DTSTART:20270120T123000', 'DTEND:20270120T133000',
  'DESCRIPTION:<p>Bring <b>sandwiches</b></p>', 'STATUS:TENTATIVE', 'CATEGORIES:Food,Social', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:unknown-zone', 'SUMMARY:Call with the Mars office', 'DTSTART;TZID=Olympus Mons Time:20270121T150000',
  'DTEND;TZID=Olympus Mons Time:20270121T160000', 'LOCATION:Video call\\; link in the invite', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:windows-zone', 'SUMMARY:Supplier call', 'DTSTART;TZID="(UTC+01:00) Amsterdam, Berlin, Bern, Rome":20270122T100000',
  'DTEND;TZID="(UTC+01:00) Amsterdam, Berlin, Bern, Rome":20270122T110000', 'END:VEVENT',
  'BEGIN:VEVENT', 'SUMMARY:No UID here', 'DTSTART;VALUE=DATE:20270201', 'DTEND;VALUE=DATE:20270204', 'TRANSP:TRANSPARENT', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:no-start', 'SUMMARY:Lost event', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:bad-start', 'SUMMARY:Broken', 'DTSTART:2027-01-05', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:clocks', 'SUMMARY:Night shift across the change', 'DTSTART;TZID=Europe/London:20270327T220000',
  'DTEND;TZID=Europe/London:20270328T060000', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:endless', 'SUMMARY:Bins out', 'DTSTART;VALUE=DATE:20270105', 'RRULE:FREQ=WEEKLY', 'END:VEVENT',
  'BEGIN:VTODO', 'UID:todo-1', 'SUMMARY:Order more stock', 'END:VTODO',
  'BEGIN:VEVENT', 'UID:long-description', 'SUMMARY:A very long title that will need folding across more than one line in the file',
  'DTSTART:20270210T100000Z', 'DTEND:20270210T110000Z', 'DESCRIPTION:Caf\u00e9 \u2013 \u00a3 \u20ac \u{1F370} ' + 'x'.repeat(90), 'END:VEVENT',
  'END:VCALENDAR'
]);

const CSV_LIST = CRLF([
  'Fixture date,KO,Opposition,H/A,Venue,Team,Status,Player,Notes',
  'January 2027,,,,,,,,',
  'Sat 9th Jan,2.15pm,Hollingbury Hawks,H,,1st XV,,Sam & Alex,',
  ',3pm,Saltdean Vikings,A,Longhill Fields,2nd XV,,Priya,',
  'Sat 16 Jan,14:00,Ditchling Rovers (P-P\\, new date tbc),A,Ditchling,1st XV,,Sam,',
  'Sat 23 Jan,TBC,v Portslade Pirates (h),,,1st XV,provisional,,',
  '31/02/2027,14:00,Nobody,H,,1st XV,,,',
  'Sat 30 Jan,14:30,Kemptown Wanderers,N,Neutral Ground,2nd XV,cancelled,Alex,Bring boots',
  'Sun 7 Feb,11:00,Hove Harriers,H,,Colts,,,',
  'Sat 13 Feb,2:30,Lewes Lions,A,,1st XV,,Sam; Priya,',
  'February 2027,,,,,,,,',
  'Sun 21,11:00,Leap Year Lads,H,,Colts,,,'
]);

const CSV_TERM = CRLF([
  'When (date and time),Event,Duration,Where,Host,Category',
  '2027-01-11 18:00,Pottery taster,90 mins,Studio 2,Bea,Craft',
  '2027-01-18 18:00,Pottery taster,90 mins,Studio 2,Bea,Craft',
  '2027-01-25 18:00,Pottery taster,1h30,Studio 2,Bea,Craft',
  '2027-02-01 18:00,Pottery taster,1.5 hours,Studio 2,Bea,Craft',
  '2027-02-08 18:00,Pottery taster,90 mins,Studio 2,Bea,Craft',
  '2027-02-15 18:00,Pottery taster,90 mins,Studio 2,Bea,Craft',
  '2027-01-14 19:30,Life drawing,2 hrs,Studio 1,Cal,Art',
  '2027-01-28 19:30,Life drawing,2 hrs,Studio 1,Cal,Art',
  '2027-02-11 19:30,Life drawing,2 hrs,Studio 1,Cal,Art',
  '2027-02-25 19:30,Life drawing,2 hrs,Studio 1,Cal,Art',
  '2026-03-11 19:30,Life drawing,2 hrs,Studio 1,Cal,Art'
]);

const CSV_GRID = CRLF([
  'Shop rota: week commencing 1st March',
  'Name,Mon 1 Mar,Tue 2 Mar,Wed 3 Mar,Thu 4 Mar,Fri 5 Mar,Sat 6 Mar,Sun 7 Mar',
  'Ana Silva,E,E/L,off,7-11 & 5-10,9-5 Dover,6pm-late,hol',
  'Ben Ito,L,L,L,L,L,L,L',
  'Cara Mbeki,Z,TBC,sick,10-6 (till),N,N,',
  ',E,E,,,,,',
  'Dev Patel,07:00-19:30,07:00-19:30,07:00-19:30,07:00-19:30,,,',
  'Total hours,40,40,40,40,40,40,40',
  'Key: E = Early 07:00-15:00; L = Late 14:00-22:00',
  'N = Night 22:00-06:00'
]);

const CSV_GRID_CLOCKS = CRLF([
  'Name,Fri 26 Mar 2027,Sat 27 Mar 2027,Sun 28 Mar 2027,Mon 29 Mar 2027',
  'Night porter,22:00-06:00,22:00-06:00,22:00-06:00,off',
  'Day porter,06:00-18:00,06:00-18:00,05:30-18:30,06:00-14:00',
  'Day porter,06:00-18:00,,,',
  'Typo Tess,22:00-06:00,,,',
  '',
  'Name,Fri 29 Oct 2027,Sat 30 Oct 2027,Sun 31 Oct 2027,Mon 1 Nov 2027',
  'Night porter,22:00-06:00,22:00-06:00,22:00-06:00,22:00-06:00'
]);

const CSV_TIMETABLE_GRID = CRLF([
  'Timetable: week 1 begins 18 January',
  'Time,Monday,Tuesday,Wednesday,Thursday,Friday',
  '09:00,Statistics lecture @ Room 101,,Seminar (B12),,',
  '10:00,Statistics lecture @ Room 101,Lab weeks 1-5,,Tutorial,',
  '11:00,,Lab weeks 1-5,,,Reading group (wks 2,4,6)',
  '12:00,,,,Tutorial,',
  '13:00-14:30,Lunch talk,,,,'
]);

const LINES_FIXTURES = [
  'Ladies 1st XI: hockey fixtures',
  '',
  'FEBRUARY 2027',
  'Sat 6  v Brighton & Hove (H) 1pm  meet 12.15',
  'Sat 13  Away at Lewes v Lewes Ladies (A) 11.30am',
  'Sun 21  Indoor tournament 9am-5pm @ Sports Centre',
  'Sat 27  v Worthing h',
  'Bring shin pads and a water bottle.',
  'MARCH',
  'Sat 6  Bye',
  'Sat 13  v Chichester (A) KO tbc',
  'Sat 20  v Horsham (H)  2.00pm  postponed',
  'Fri 2 April 2027 7.30pm Club dinner',
  '30 Feb 2027 v Nobody',
  'E = 10:00-12:00'
].join('\n');

const LINES_LEAP = 'Club nights\n12 Jan  Quiz 8pm\n29/02  Leap night social 7pm\n';

const HTML_NO_TABLES = '<!DOCTYPE html><html><body><h1>Open days</h1><p>Sat 6 March 2027 10am - 4pm Open day &amp; tours</p>' +
  '<p>Sat 13 March 2027 10:00 Taster session</p><div>Sun 14 March 2027 all day: Family fun day</div></body></html>';

const TSV_MDY = 'Date\tEvent\tTime\n01/13/2027\tBoard call\t9:00 AM\n01/20/2027\tBoard call\t9:00 AM\n02/17/2027\tBoard call\t9:00 AM\n';

// A small Excel file written by hand: an [h]:mm format, rows without their numbers, a time and a date column.
function handXlsx() {
  const sheet = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' +
    '<row><c t="inlineStr"><is><t>Date</t></is></c><c t="inlineStr"><is><t>Event</t></is></c><c t="inlineStr"><is><t>Start</t></is></c><c t="inlineStr"><is><t>Hours</t></is></c></row>' +
    '<row><c s="1"><v>46400</v></c><c t="inlineStr"><is><t>Stocktake \u2014 back room</t></is></c><c s="2"><v>0.375</v></c><c s="3"><v>1.25</v></c></row>' +
    '<row r="5"><c r="A5" s="1"><v>46407</v></c><c r="B5" t="inlineStr"><is><t>Deliveries</t></is></c><c r="C5" s="2"><v>0.3125</v></c><c r="D5" s="3"><v>0.5</v></c></row>' +
    '<row><c s="1"><v>46414</v></c><c t="inlineStr"><is><t>Window display</t></is></c><c s="2"><v>0.5833333333333334</v></c><c s="3"><v>2</v></c></row>' +
    '</sheetData></worksheet>';
  return M.zip.writeZip([
    { name: 'xl/workbook.xml', data: '<workbook xmlns:r="r"><sheets><sheet name="Jobs" sheetId="1" r:id="rId1"/></sheets></workbook>' },
    { name: 'xl/_rels/workbook.xml.rels', data: '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>' },
    { name: 'xl/styles.xml', data: '<styleSheet><numFmts><numFmt numFmtId="170" formatCode="[h]:mm"/></numFmts><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="20"/><xf numFmtId="170"/></cellXfs></styleSheet>' },
    { name: 'xl/worksheets/sheet1.xml', data: sheet }
  ]);
}
// A cafe rota written in Excel with the key's times in cells of their own, as Excel times: people across, or days down the side.
function keyTimesXlsx(daysDown) {
  const serial = function (y, m, d) { return U.dayNum(y, m, d) - U.dayNum(1899, 12, 30); };
  const t = function (s) { return '<c t="inlineStr"><is><t>' + s + '</t></is></c>'; };
  const date = function (d) { return '<c s="1"><v>' + serial(2027, 2, d) + '</v></c>'; };
  const time = function (h, mi) { return '<c s="2"><v>' + ((h * 60 + mi) / 1440) + '</v></c>'; };
  const people = ['Gina', 'Owen', 'Fran'];
  const shifts = [['O', 'C', 'OFF'], ['O', 'OFF', 'M'], ['OFF', 'C', 'O'], ['C', 'O', 'M']];
  const rows = [];
  if (daysDown) {
    rows.push([t('Day')].concat(people.map(t)));
    shifts.forEach(function (s, i) { rows.push([date(15 + i)].concat(s.map(t))); });
  } else {
    rows.push([t('Name')].concat(shifts.map(function (_, i) { return date(15 + i); })));
    people.forEach(function (p, pi) { rows.push([t(p)].concat(shifts.map(function (s) { return t(s[pi]); }))); });
  }
  rows.push([]);
  rows.push([t('Key')]);
  rows.push([t('O'), t('Open'), time(6, 30), time(14, 30)]);
  rows.push([t('C'), time(14, 0), time(22, 30)]);
  rows.push([t('M'), t('Middle'), time(10, 0), time(16, 0)]);
  const sheet = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' +
    rows.map(function (r) { return '<row>' + r.join('') + '</row>'; }).join('') + '</sheetData></worksheet>';
  return M.zip.writeZip([
    { name: 'xl/workbook.xml', data: '<workbook xmlns:r="r"><sheets><sheet name="Rota" sheetId="1" r:id="rId1"/></sheets></workbook>' },
    { name: 'xl/_rels/workbook.xml.rels', data: '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>' },
    { name: 'xl/styles.xml', data: '<styleSheet><cellXfs count="3"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="20"/></cellXfs></styleSheet>' },
    { name: 'xl/worksheets/sheet1.xml', data: sheet }
  ]);
}

// A zip whose one entry claims deflate but holds a stored block with a bad length check, or one that is cut short.
function badDeflateZip(nlenOk, short) {
  const body = 'Date,Event\n2027-01-05,Thing\n';
  const raw = [0x01, body.length & 0xff, body.length >> 8, nlenOk ? (body.length ^ 0xffff) & 0xff : 0x12, nlenOk ? (body.length ^ 0xffff) >> 8 : 0x34]
    .concat(Array.from(Buffer.from(short ? body.slice(0, 5) : body)));
  const z = Buffer.from(M.zip.writeZip([{ name: 'xl/workbook.xml', data: Uint8Array.from(raw) }]));
  z.writeUInt16LE(8, 8);  // the local header's method
  const cd = z.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02]));
  z.writeUInt16LE(8, cd + 10);  // the central directory's method
  return z;
}

const ICS_VTZ_RULES = CRLF([
  'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Example//Zones//EN',
  'BEGIN:VTIMEZONE', 'TZID:Shop Time', 'BEGIN:STANDARD', 'DTSTART:19701025T030000', 'TZOFFSETFROM:+0200', 'TZOFFSETTO:+0100',
  'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU', 'END:STANDARD', 'BEGIN:DAYLIGHT', 'DTSTART:19700329T020000', 'TZOFFSETFROM:+0100',
  'TZOFFSETTO:+0200', 'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU', 'END:DAYLIGHT', 'END:VTIMEZONE',
  'BEGIN:VEVENT', 'UID:vtz-until', 'SUMMARY:Late opening', 'DTSTART;TZID=Shop Time:20270104T003000', 'DURATION:PT2H',
  'RRULE:FREQ=WEEKLY;UNTIL=20270124T233000Z', 'EXDATE:20270110T233000Z', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:vtz-until', 'RECURRENCE-ID:20270117T233000Z', 'SUMMARY:Late opening (moved)', 'DTSTART;TZID=Shop Time:20270119T003000',
  'DTEND;TZID=Shop Time:20270119T020000', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:old-daily', 'SUMMARY:Water the plants', 'DTSTART;VALUE=DATE:20200101', 'RRULE:FREQ=DAILY;INTERVAL=3', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:old-count', 'SUMMARY:Ten sessions', 'DTSTART;VALUE=DATE:20240101', 'RRULE:FREQ=WEEKLY;COUNT=10', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:doubled', 'SUMMARY:Night run', 'DTSTART;TZID=Europe/London:20271031T013000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:missing', 'SUMMARY:Spring run', 'DTSTART;TZID=Europe/London:20270328T013000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:lower-zone', 'SUMMARY:Lower case zone', 'DTSTART;TZID=europe/paris:20270201T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:fraction', 'SUMMARY:Odd rule', 'DTSTART:20270105T090000Z', 'DURATION:PT1H', 'RRULE:FREQ=WEEKLY;INTERVAL=1.5;COUNT=3', 'END:VEVENT',
  'END:VCALENDAR'
]);

const VCS_QP = CRLF(['BEGIN:VCALENDAR', 'VERSION:1.0', 'BEGIN:VEVENT', 'DTSTART:20270105T190000Z', 'DTEND:20270105T200000Z',
  'SUMMARY;ENCODING=QUOTED-PRINTABLE;CHARSET=UTF-8:Choir =E2=80=93 =', 'spring =', 'concert', 'LOCATION;QUOTED-PRINTABLE:St Peter=E2=80=99s =', 'Hall',
  'RRULE:MP1 1+ TU 2- FR #4', 'END:VEVENT', 'END:VCALENDAR']);

const LINES_MONTH_FIRST = ['MARCH 2027', 'Sat 6  v Brighton & Hove h  2pm', 'Sat 13  v Lewes (A) KO 2pm', 'Sat 20  v Horsham (H) 2pm', 'Sat 27  Away day  10am-4pm'].join('\n');

const CSV_TIMES = CRLF(['Date,Event,Time,Where', '12/01/2027,Quiz,evening,Bar', '19/01/2027,Quiz,7.30pm,Bar', '26/01/2027,Quiz,7.30-10pm,Bar',
  '02/02/2027,Pub golf,11am-1,Town', '09/02/2027,Late lab,12-12,Lab', '16/02/2027,Overnight,midnight-8am,Lab', '23/02/2027,Brunch,1030am,Cafe']);

const CSV_WEEKS = CRLF(['Module,Day,Start,End,Weeks', 'Stats,Monday,10:00,11:00,"1-5, 7-11"', 'Stats,Wednesday,14:00,15:00,all weeks',
  'Law,Friday,09:00,10:00,w1-3', 'Law,Thursday,09:00,10:00,every week']);

function utf16(text) { return Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(text, 'utf16le')]); }

// Word documents written by hand: paragraphs, tables with merged cells, deleted text and fields.
function docx(body) {
  return M.zip.writeZip([{ name: '[Content_Types].xml', data: '<Types/>' }, { name: 'word/document.xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + body + '<w:sectPr/></w:body></w:document>' }]);
}
function wP(t) { return '<w:p><w:r><w:t xml:space="preserve">' + t + '</w:t></w:r></w:p>'; }
function wTC(t, pr) { return '<w:tc>' + (pr ? '<w:tcPr>' + pr + '</w:tcPr>' : '') + (Array.isArray(t) ? t.map(wP).join('') : t.indexOf('<w:') === 0 ? t : wP(t)) + '</w:tc>'; }
function wTR(cells) { return '<w:tr>' + cells.map(function (c) { return Array.isArray(c) ? wTC(c[0], c[1]) : wTC(c); }).join('') + '</w:tr>'; }
function wTable(rows) { return '<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/></w:tblPr>' + rows.map(wTR).join('') + '</w:tbl>'; }

const DOCX_ROTA = docx(wP('Bar rota \u2013 w/c 11 January 2027') + wP('Swaps go through Dan.') + wTable([
  ['Name', 'Mon 11 Jan', 'Tue 12 Jan', 'Wed 13 Jan', 'Thu 14 Jan', 'Fri 15 Jan'],
  ['Dan', 'E', ['Holiday', '<w:gridSpan w:val="2"/>'], 'L', 'off'],
  ['Zoe', ['Training 10-4', '<w:vMerge w:val="restart"/>'], '5-11', 'E', ['E', '<w:gridSpan w:val="0"/>'], '9-5'],
  ['Kofi', ['', '<w:vMerge/>'], '<w:p><w:del><w:r><w:delText>9-5</w:delText></w:r></w:del><w:ins><w:r><w:t>10-6</w:t></w:r></w:ins></w:p>',
    '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> MERGEFIELD shift </w:instrText></w:r><w:r><w:t>L</w:t></w:r></w:p>', [['2-10', 'cover'], '<w:gridSpan/>'], 'E'],
  ['Mo', 'E', ['L', '<w:vMerge/>'], 'E', 'E', 'L'],
  ['E', '07:00-15:00'],
  ['L', 'Late', '15:00-23:00']
]) + '<w:sdt><w:sdtContent>' + wP('Printed 1 Jan') + '</w:sdtContent></w:sdt>');

const DOCX_LINES = docx(wP('Netball firsts \u2013 spring fixtures') + wP('') +
  '<w:p><w:r><w:t>Sat 16 Jan 2027</w:t></w:r><w:r><w:tab/><w:t>v Riverside (H)</w:t></w:r><w:r><w:tab/><w:t>2pm</w:t></w:r></w:p>' +
  '<w:p><w:r><w:t>Sat 23 Jan 2027 v Hove Park (A) 1.30pm</w:t></w:r><w:r><w:br/><w:t>Meet at the station</w:t></w:r></w:p>' +
  '<w:p><w:del><w:r><w:delText>Sat 30 Jan 2027 v Old Town (H) 2pm</w:delText></w:r></w:del></w:p>' +
  wTable([['Captain', 'Phone'], ['Asha', '07700 900123']]) +
  '<w:sdt><w:sdtContent>' + wP('Sat 6 Feb 2027 v Lewes (H) 2pm') + '</w:sdtContent></w:sdt>' + wP('Teas: Jo &amp; Sam'));

const DOCX_STEWARDS = docx(wP('Stewards \u2013 spring fair') + wTable([
  ['Date', 'Time', 'Who'], ['Sat 13 March 2027', '9-1', 'Ali, Ben'], ['Sat 13 March 2027', '1-5', 'Cat'], ['Sun 14 March 2027', '10-4', 'Ali']]));
const DOCX_HELPERS = docx(wP('Helpers needed for the whole of the summer open weekend and the evening before it') + wTable([
  ['Date', 'Start', 'Finish', 'Name'], ['Fri 18 June 2027', '17:00', '20:00', 'Dee'], ['Sat 19 June 2027', '09:00', '13:00', 'Eve'], ['Sat 19 June 2027', '13:00', '17:00', 'Dee']]));
// a calendar full of double bookings: fifty jobs at once make over a thousand clashes, and a clinic is down twice a day
const CSV_CROWDED = CRLF(['Date,Start,End,Event,Who'].concat(Array.from({ length: 50 }, function (_, i) { return '2027-01-25,09:00,17:00,Job ' + (i + 1) + ',Bea'; }),
  Array.from({ length: 44 }, function (_, i) {
  const d = U.isoDate(U.dayNum(2027, 2, 1) + i);
  return [d + ',09:00,12:00,Clinic,Ann', d + ',10:00,11:00,Call,Ann', d + ',09:00,12:00,Clinic,Ann'].join('\r\n');
})));

// zone names written with a path in front, and names that are built-in properties
const ICS_PREFIXED = CRLF([
  'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Example//Prefixed//EN',
  'BEGIN:VTIMEZONE', 'TZID:constructor', 'BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:+0300', 'TZOFFSETTO:+0300', 'END:STANDARD', 'END:VTIMEZONE',
  'BEGIN:VEVENT', 'UID:ba', 'SUMMARY:Buenos Aires call', 'DTSTART;TZID=/mozilla.org/20070129_1/America/Argentina/Buenos_Aires:20270112T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:knox', 'SUMMARY:Knox call', 'DTSTART;TZID=/softwarestudio.org/Olson_20011030_5/America/Indiana/Knox:20270113T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:custom', 'SUMMARY:Custom path', 'DTSTART;TZID=Custom/Europe/Paris:20270114T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:ctor', 'SUMMARY:Zone named constructor', 'DTSTART;TZID=constructor:20270115T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:tostr', 'SUMMARY:Zone named toString', 'DTSTART;TZID=toString:20270116T090000', 'DURATION:PT1H', 'END:VEVENT',
  'BEGIN:VEVENT', 'UID:proto', 'SUMMARY:Zone named __proto__', 'DTSTART;TZID=__proto__:20270117T090000', 'DURATION:PT1H', 'END:VEVENT',
  'END:VCALENDAR'
]);

// people whose names are written with accents, hyphens, dots and other scripts
const CSV_NAMES_ROTA = CRLF(['Rota w/c 11 January 2027', 'Name,Mon 11 Jan 2027,Tue 12 Jan 2027,Wed 13 Jan 2027,Thu 14 Jan 2027,Fri 15 Jan 2027',
  'Zo\u00eb Hart,9-5,9-5,off,9-5,off', 'Mary-Jane Smith,off,9-5,9-5,off,9-5', '\u674e\u660e,9-5,off,off,9-5,9-5', '\u0141ukasz Nowak,off,off,9-5,9-5,off']);

const DOCX_CONTACTS = docx(wTable([['Name', 'Phone'], ['Asha', '07700 900123'], ['Ben', '07700 900456']]) + wP('   '));

function extraCases() {
  const zipSchedules = M.zip.writeZip([
    { name: 'term/consulting-society-term-card.csv', data: fs.readFileSync(path.join(ROOT, 'samples/consulting-society-term-card.csv')) },
    { name: 'term/__MACOSX/._junk.csv', data: 'junk' },
    { name: 'term/.hidden.csv', data: 'Date,Event\n2027-01-01,Hidden' },
    { name: 'term/readme.pdf', data: '%PDF-1.4' },
    { name: 'term/fixtures.txt', data: fs.readFileSync(path.join(ROOT, 'samples/fixtures-2nd-xv-pasted.txt')) }
  ]);
  const inner2 = M.zip.writeZip([{ name: 'a.csv', data: 'Date,Event\n2027-01-01,Thing' }]);
  const inner1 = M.zip.writeZip([{ name: 'inner.zip', data: inner2 }]);
  const zipOfZips = M.zip.writeZip([{ name: 'outer.zip', data: inner1 }]);
  const docx = M.zip.writeZip([{ name: 'word/document.xml', data: '<w:document/>' }]);
  return [
    { name: 'made-up: calendar with rules, zones and overrides', inputs: [fromText('rules-and-zones.ics', ICS_RULES)] },
    { name: 'made-up: calendar read in UTC', inputs: [fromText('rules-and-zones.ics', ICS_RULES)], settings: { tz: 'UTC' } },
    { name: 'made-up: calendar read in New York', inputs: [fromText('rules-and-zones.ics', ICS_RULES)], settings: { tz: 'America/New_York' } },
    { name: 'made-up: fixture table with players and teams', inputs: [fromText('club-fixtures.csv', CSV_LIST)], settings: { region: 'scotland' } },
    { name: 'made-up: term card with durations and a typo year', inputs: [fromText('evening-classes.csv', CSV_TERM)], settings: { join: true, alarm: 15, series: 'spring' } },
    { name: 'made-up: shop rota with codes, splits and leave', inputs: [fromText('shop-rota.csv', CSV_GRID)], settings: { includeLeave: false, titlePrefix: 'Shop: ' } },
    { name: 'made-up: shop rota with fixes applied', inputs: [fromText('shop-rota.csv', CSV_GRID)],
      fixes: [['open-end', 1], ['clash', 0], ['unknown-code', 1], ['need-week', -1]] },
    { name: 'made-up: porters across both clock changes', inputs: [fromText('porters.csv', CSV_GRID_CLOCKS)], settings: { restHours: 12, region: 'northern-ireland' } },
    { name: 'made-up: timetable grid with weeks and rooms', inputs: [fromText('timetable.csv', CSV_TIMETABLE_GRID)] },
    { name: 'made-up: hockey fixtures as lines', inputs: [fromText('hockey.txt', LINES_FIXTURES)], settings: { startAtMeet: true, alarm: null } },
    { name: 'made-up: a 29 February with no year', inputs: [fromText('club-nights.txt', LINES_LEAP),
      fromText('leap-list.csv', 'Date,Event\n12 Jan,Quiz\n29 Feb,Leap night\n')] },
    { name: 'made-up: a web page with no tables', inputs: [fromText('open-days.html', HTML_NO_TABLES)] },
    { name: 'made-up: month-first dates, tab separated', inputs: [fromText('board.tsv', TSV_MDY)] },
    { name: 'made-up: UTF-16 and Windows-1252 text', inputs: [fromBytes('utf16-term-card.csv', utf16('Date,Event,Start,End\r\n2027-01-11,Caf\u00e9 night,19:00,21:00\r\n2027-01-18,Cr\u00eape night,19:00,21:00\r\n')),
      fromBytes('cp1252.csv', Buffer.concat([Buffer.from('Date;Event;Time\r\n14.01.2027;Caf', 'latin1'), Buffer.from([0xe9, 0x20, 0x96, 0x20, 0x80]), Buffer.from(';19:30-21:30\r\n21.01.2027;Quiz;20:00-22:00\r\n', 'latin1')]))] },
    { name: 'made-up: a zip of schedules', inputs: [fromBytes('spring-term.zip', zipSchedules)] },
    { name: 'made-up: files that are not schedules', inputs: [fromBytes('empty.csv', []), fromText('scan.pdf', '%PDF-1.7\n...'),
      fromBytes('old.xls', [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1]), fromBytes('letter.docx', docx), fromBytes('nested.zip', zipOfZips),
      fromText('blank.txt', '\n\n   \n'), fromBytes('truncated.zip', [0x50, 0x4b, 0x03, 0x04, 1, 2, 3, 4, 5, 6])] },
    { name: 'made-up: the sample generator read as text', inputs: [fromFile('samples/make_samples.py')] },
    { name: 'made-up: zones defined in the file, old and doubled times', inputs: [fromText('zones.ics', ICS_VTZ_RULES)] },
    { name: 'made-up: a quoted-printable phone export over several lines', inputs: [fromText('phone.vcs', VCS_QP)] },
    { name: 'made-up: fixtures under a month heading, with a home ground', inputs: [fromText('copy of hockey-v2.txt', LINES_MONTH_FIRST)],
      srcOpts: { homeVenue: 'The Rec' } },
    { name: 'made-up: fixtures named by the user', inputs: [fromText('hockey.txt', LINES_MONTH_FIRST)], srcOpts: { calendarName: 'Hockey firsts' } },
    { name: 'made-up: times written every which way', inputs: [fromText('socials.csv', CSV_TIMES)] },
    { name: 'made-up: weekly classes with a mid-week start', inputs: [fromText('classes.csv', CSV_WEEKS)], srcOpts: { termStart: U.dayNum(2027, 1, 13) } },
    { name: 'made-up: timetable grid with a mid-week start', inputs: [fromText('timetable.csv', CSV_TIMETABLE_GRID)], srcOpts: { termStart: U.dayNum(2027, 1, 20) } },
    { name: 'made-up: a hand-written Excel file', inputs: [fromBytes('Copy of jobs (2).xlsx', handXlsx())] },
    { name: 'made-up: damaged compressed data', inputs: [fromBytes('bad-length.xlsx', badDeflateZip(false, false)),
      fromBytes('short.xlsx', badDeflateZip(true, true)), fromBytes('fine.xlsx', badDeflateZip(true, false))] },
    { name: 'made-up: a Word rota with merged cells', inputs: [fromBytes('bar-rota.docx', DOCX_ROTA)] },
    { name: 'made-up: a Word fixture list in paragraphs', inputs: [fromBytes('netball.docx', DOCX_LINES)] },
    { name: 'made-up: Word lists with no titles of their own', inputs: [fromBytes('stewards.docx', DOCX_STEWARDS), fromBytes('helpers.docx', DOCX_HELPERS),
      fromBytes('contacts.docx', DOCX_CONTACTS), fromBytes('packs.zip', M.zip.writeZip([{ name: 'packs/stewards.docx', data: DOCX_STEWARDS }]))] },
    { name: 'made-up: shop rota with the rest check off', inputs: [fromText('shop-rota.csv', CSV_GRID)], settings: { restHours: 0 } },
    { name: 'made-up: added and changed by hand', inputs: [fromFile('samples/rota-w-c-4-jan-2027.xlsx'), fromFile('samples/fixtures-2nd-xv-pasted.txt')],
      settings: { me: 'Priya Shah' }, edits: [
        ['add', { calendar: 'Priya Shah', title: 'Training', day: U.dayNum(2027, 1, 6), start: 600, end: 720, location: 'Room 2', kind: 'shift' }],
        ['add', { calendar: 'Tom Okafor', title: 'Night cover', day: U.dayNum(2027, 1, 7), start: 1320, end: 360, kind: 'shift' }],
        ['add', { calendar: 'Fenwick Vale RFC 2nd XV', title: 'Kit wash', day: U.dayNum(2027, 1, 10), allDay: true, notes: 'Bring bags' }],
        ['add', { calendar: 'Priya Shah', title: 'Dentist', day: U.dayNum(2027, 1, 4), start: 480, end: 540 }],
        ['add', { calendar: 'Ruth Adeyemi', title: 'No time yet', day: U.dayNum(2027, 1, 7) }],
        ['edit', 's1:0', { start: 480, end: 960 }],
        ['edit', 's1:2', { allDay: true }],
        ['edit', 's1:5', { location: 'Back office', title: 'Late (cover)' }],
        ['edit', 's1:8', { end: 960 }],
        ['edit', 's1:9', { start: 900 }],
        ['edit', 's1:10', { day: U.dayNum(2027, 1, 11), start: 1380, end: 120 }],
        ['edit', 's1:22', { start: 540, end: 1020, calendar: 'Aisha Begum' }],
        ['edit', 'added:1', { start: 660, end: 780, byHand: true, location: 'Room 3' }],
        ['edit', 'added:3', { title: 'Kit wash and dry' }],
        ['edit', 's2:2', { start: 870 }],
        ['edit', 's2:4', { location: '' }],
        ['edit', 'nobody:1', { start: 600 }],
        ['revert', 's1:5'],
        ['revert', 'added:2'],
        ['remove', 'added:4'],
        ['add', { calendar: 'Priya Shah', title: 'Late swap', day: U.dayNum(2027, 1, 10), start: 840, end: 1320, kind: 'shift' }]
      ] },
    { name: 'made-up: your own schedules against each other', inputs: [fromFile('samples/awkward/rota-pasted-from-email.txt'), fromFile('samples/module-timetable.csv'),
      fromFile('samples/fixtures-2nd-xv-pasted.txt')], settings: { me: 'Priya' } },
    { name: 'made-up: your own schedules, all of a calendar file', inputs: [fromFile('samples/outlook-calendar-export.ics'), fromFile('samples/consulting-society-term-card.csv'),
      fromFile('samples/rota-w-c-4-jan-2027.xlsx')], settings: { me: 'tom okafor' } },
    { name: 'made-up: a calendar full of double bookings', inputs: [fromText('clinic.csv', CSV_CROWDED)] },
    { name: 'made-up: left out by hand, then put back', inputs: [fromFile('samples/rota-w-c-4-jan-2027.xlsx')], edits: [
      ['add', { calendar: 'Priya Shah', title: 'Dentist', day: U.dayNum(2027, 1, 4), start: 480, end: 540 }],
      ['fix', 'clash', 0],
      ['remove', 'added:1'],
      ['add', { calendar: 'Priya Shah', title: 'Training', day: U.dayNum(2027, 1, 6), start: 600, end: 660 }],
      ['edit', 's1:3', { drop: true }],
      ['edit', 's1:12', { drop: true }]
    ] },
    { name: 'made-up: left out, then all put back', inputs: [fromFile('samples/rota-w-c-4-jan-2027.xlsx')], edits: [
      ['add', { calendar: 'Priya Shah', title: 'Dentist', day: U.dayNum(2027, 1, 4), start: 480, end: 540 }],
      ['fix', 'clash', 0],
      ['edit', 's1:3', { drop: true }],
      ['fix', 'left-out', 0],
      ['add', { calendar: 'Tom Okafor', title: 'Cover', day: U.dayNum(2027, 1, 7), start: 600, end: 660 }]
    ] },
    { name: 'made-up: fixtures with the time to be confirmed left out', inputs: [fromFile('samples/fixtures-2nd-xv-pasted.txt')], fixes: [['tbc', 0]] },
    { name: 'made-up: names with accents, hyphens and other scripts', inputs: [fromText('names-rota.csv', CSV_NAMES_ROTA), fromFile('samples/module-timetable.csv')],
      settings: { me: 'zoe hart' } },
    { name: 'made-up: the same, for a name in another script', inputs: [fromText('names-rota.csv', CSV_NAMES_ROTA), fromFile('samples/module-timetable.csv')],
      settings: { me: '\u674e\u660e' } },
    { name: 'made-up: zone names with a path in front', inputs: [fromText('prefixed.ics', ICS_PREFIXED)] },
    { name: 'made-up: lines with no dates in them', inputs: [fromText('team-notes.txt', 'Team notes\nBring water.\nKit is in the shed, ask Jo for the key.\n'),
      fromText('blank-lines.txt', '\n \n')] },
    { name: 'made-up: fixture lines named by you, with a title line', inputs: [fromText('hockey.txt', LINES_FIXTURES)], srcOpts: { calendarName: 'Ladies firsts' } },
    { name: 'made-up: a key with its times in cells of their own', inputs: [fromFile('tests/fixtures/rota-key-in-cells.csv')] },
    { name: 'made-up: a key in Excel time cells, people across', inputs: [fromBytes('cafe-key-times.xlsx', keyTimesXlsx(false))] },
    { name: 'made-up: a key in Excel time cells, days down the side', inputs: [fromBytes('cafe-days-down.xlsx', keyTimesXlsx(true))] },
    { name: 'made-up: a weekend rota of two days', inputs: [fromFile('tests/fixtures/weekend-rota.csv')] },
    { name: 'made-up: two dates in a row that is not a header', inputs: [fromFile('tests/fixtures/rota-with-swap-dates.csv')] },
    { name: 'made-up: two days down the side', inputs: [fromFile('tests/fixtures/two-days-turned.csv')] },
    { name: 'made-up: a team name merged down the side', inputs: [fromFile('tests/fixtures/team-down-the-side.html')] },
    { name: 'made-up: venues after the home or away mark, and bare meet times', inputs: [fromFile('tests/fixtures/netball-venues.txt')] },
    { name: 'made-up: the same, starting at the meet', inputs: [fromFile('tests/fixtures/netball-venues.txt')], settings: { startAtMeet: true } },
    { name: 'made-up: a day name that disagrees in a rota header', inputs: [fromFile('tests/fixtures/rota-wrong-day-name.csv')] },
    { name: 'made-up: calendars that are not people', inputs: [fromFile('tests/fixtures/calendars-not-people.csv')] }
  ];
}

function cases() {
  const out = [];
  sampleFiles().forEach(function (rel) {
    if (/make_samples\.py$/.test(rel)) return;
    out.push({ name: rel, inputs: [fromFile(rel)] });
  });
  out.push({ name: 'rota with the draft as the previous version', inputs: [fromFile('samples/rota-w-c-4-jan-2027.xlsx')],
    previous: fromFile('samples/rota-w-c-4-jan-2027-draft.xlsx') });
  out.push({ name: 'term card with weekly repeats joined', inputs: [fromFile('samples/consulting-society-term-card.csv')], settings: { join: true } });
  out.push({ name: 'rota with fixes applied', inputs: [fromFile('samples/rota-w-c-4-jan-2027.xlsx')],
    fixes: [['unknown-code', 1], ['short-rest', -1]] });
  out.push({ name: 'fixtures with the weekday typo moved', inputs: [fromFile('samples/fixtures-2nd-xv-pasted.txt')],
    fixes: [['weekday', 0], ['tbc', 0]] });
  out.push({ name: 'everything at once', inputs: sampleFiles().filter(function (r) { return !/make_samples\.py$/.test(r); }).map(fromFile),
    settings: { region: 'england-wales' } });
  return out.concat(extraCases());
}

// --- one case ---------------------------------------------------------------------
function summariseSource(s) {
  const o = { id: s.id, name: s.name, kind: s.kind, how: s.how || '', encoding: s.encoding || '', error: s.error || '', fromZip: s.fromZip || '', role: s.role || '' };
  if (s.tables) o.tables = s.tables.map(function (t) { return { name: t.name, hidden: !!t.hidden, rows: t.rows }; });
  if (s.lines) o.lines = s.lines;
  return o;
}
function summarisePer(p) {
  const o = { layout: p.layout, cells: p.cells || {}, columns: p.columns || null, header: p.header == null ? null : p.header,
    calendarBy: p.calendarBy || null, order: p.order || null, codes: p.codes || null, calendarNames: p.calendarNames || null };
  if (p.analysis) {
    o.analysis = { order: p.analysis.order, orderSure: p.analysis.orderSure, layout: p.analysis.layout, context: p.analysis.context,
      codes: p.analysis.codes, candidates: p.analysis.candidates };
  }
  return o;
}

// edits: [['add', entry] | ['edit', id, changes] | ['revert', id] | ['remove', id]], each on a fresh build
function applyEdits(st, edits) {
  const ids = [];
  edits.forEach(function (op) {
    const built = M.session.build(st);
    if (op[0] === 'add') ids.push(M.session.addEvent(st, op[1]));
    else if (op[0] === 'edit') M.session.editEvent(st, built, op[1], op[2]);
    else if (op[0] === 'revert') M.session.revertEvent(st, built, op[1]);
    else if (op[0] === 'remove') M.session.removeAdded(st, op[1]);
    else if (op[0] === 'fix') {
      const f = built.findings.filter(function (x) { return x.type === op[1]; })[0];
      const fixId = f && (op[2] < 0 ? 'keep' : (f.fixes[op[2]] || {}).id);
      if (fixId) M.session.applyFix(st, built, f, fixId);
    }
  });
  return ids;
}

// the rota back out, as the Check view saves it: the first grid's people, its codes and the entries added by hand
function rotaOut(st, b) {
  const src = st.sources.filter(function (x) { const r = b.per[x.id]; return x.role !== 'previous' && r && (r.layout === 'grid-people' || r.layout === 'grid-dates'); })[0];
  if (!src) return null;
  const r = b.per[src.id];
  const evs = b.events.filter(function (e) { return e.src && (e.src.sourceId === src.id || e.src.sourceId === 'added') && e.status !== 'CANCELLED'; });
  const order = [];
  r.events.forEach(function (e) { if (order.indexOf(e.calendar) < 0) order.push(e.calendar); });
  evs.forEach(function (e) { if (order.indexOf(e.calendar) < 0) order.push(e.calendar); });
  const sheet = M.output.rotaSheet(evs, { calendars: order, codes: r.codes, tz: st.settings.tz, title: 'Checked rota' });
  const grid = sheet.grid;
  delete sheet.grid;
  return { grid: grid, sheet: sheet, csv: M.output.toCSV(sheet.rows), xlsx: U.base64Encode(M.output.toXLSX([sheet])) };
}

// fixes: [[finding type, index of the fix to apply, or -1 to dismiss it]], each on a fresh build
function applyFixes(st, fixes) {
  fixes.forEach(function (fx) {
    const built = M.session.build(st);
    const f = built.findings.filter(function (x) { return x.type === fx[0]; })[0];
    if (!f) return;
    const fixId = fx[1] < 0 ? 'keep' : (f.fixes[fx[1]] || {}).id;
    if (fixId) M.session.applyFix(st, built, f, fixId);
  });
}

function run(c) {
  const st = M.session.newState(TODAY);
  Object.assign(st.settings, c.settings || {});
  c.inputs.forEach(function (inp) {
    const f = load(inp);
    M.session.sourcesFromFile(st, f.name, f.bytes).forEach(function (s) { Object.assign(s.opts, c.srcOpts || {}); st.sources.push(s); });
  });
  if (c.previous) {
    const p = load(c.previous);
    M.session.sourcesFromFile(st, p.name, p.bytes).forEach(function (s) { s.role = 'previous'; st.sources.push(s); });
  }
  if (c.fixes) applyFixes(st, c.fixes);
  const addedIds = c.edits ? applyEdits(st, c.edits) : null;
  const b = M.session.build(st);
  const s = st.settings;
  const events = b.events;
  const out = {
    sources: st.sources.map(summariseSource),
    per: Object.keys(b.per).reduce(function (o, k) { o[k] = summarisePer(b.per[k]); return o; }, {}),
    events: events, findings: b.findings, calendars: b.calendars,
    overrides: st.overrides, dismissed: st.dismissed,
    ics: {}, messages: {},
    icsAll: M.output.toICS(events, { name: 'Everyone', tz: s.tz, now: NOW, alarm: s.alarm, withName: true, join: s.join, series: s.series }),
    googleCSV: M.output.toGoogleCSV(events, { titlePrefix: s.titlePrefix }),
    outlookCSV: M.output.toOutlookCSV(events, { alarm: s.alarm, titlePrefix: s.titlePrefix }),
    outlookCSVmdy: M.output.toOutlookCSV(events, { alarm: 90, dateOrder: 'mdy' }),
    eventRows: M.output.eventRows(events, s.tz),
    eventsCSV: M.output.toCSV(M.output.eventRows(events, s.tz)),
    hours: {}, hoursCSV: {},
    timesheet: M.changes.timesheetRows(events, { tz: s.tz }),
    xlsx: U.base64Encode(M.output.toXLSX([M.output.eventsSheet(events, s.tz)])),
    snapshot: M.session.snapshot(events),
    project: M.session.toProject(st),
    rota: rotaOut(st, b),
    rotaAll: M.output.rotaRows(events, { tz: s.tz }),
    rotaWindow: M.output.rotaRows(events, { tz: s.tz, from: TODAY + 12, to: TODAY + 15, calendars: [] }),
    mine: s.me ? M.checks.myEvents(events, s.me).map(function (e) { return e.id; }) : null
  };
  if (c.edits) {
    out.addedIds = addedIds;
    out.added = st.added;
    const again = M.session.build(M.session.fromProject(out.project, TODAY));
    out.reloaded = { events: again.events, findings: again.findings };
  }
  b.calendars.forEach(function (cal) {
    const evs = events.filter(function (e) { return e.calendar === cal.name; });
    out.ics[cal.name] = M.output.toICS(evs, { name: cal.name, tz: s.tz, now: NOW, alarm: s.alarm, titlePrefix: s.titlePrefix, join: s.join,
      series: s.series, describeSource: true });
    out.messages[cal.name] = M.output.personMessage(cal.name, evs, { tz: s.tz });
  });
  const hoursOpts = {
    'calendar/week': { by: 'calendar', period: 'week' },
    'title/month': { by: 'title', period: 'month' },
    'category/total': { by: 'category', period: 'total', allDayMinutes: 420, rules: [{ match: 'case', group: 'Casework' }, { match: 'fernside' }] },
    'location/week': { by: 'location', period: 'week', from: U.dayNum(2027, 1, 10), to: U.dayNum(2027, 2, 20), allDayMinutes: 60, countLeave: true }
  };
  Object.keys(hoursOpts).forEach(function (k) {
    const sum = M.changes.hoursSummary(events, Object.assign({ tz: s.tz }, hoursOpts[k]));
    out.hours[k] = sum;
    out.hoursCSV[k] = M.changes.hoursCSV(sum);
  });
  if (c.previous) {
    const prev = M.session.previousEvents(st);
    const diff = M.changes.diffEvents(prev.events, events);
    out.previous = { name: prev.name, events: prev.events };
    out.diff = diff;
    out.updates = {};
    out.changeMessages = {};
    Object.keys(diff.calendars).forEach(function (name) {
      out.updates[name] = M.changes.updateICS(diff.calendars[name], { tz: s.tz, now: NOW, alarm: s.alarm, series: s.series, name: name });
      out.changeMessages[name] = M.changes.changeMessage(name, diff.calendars[name]);
    });
  }
  return out;
}

// --- unit-level checks: many generated inputs through the small readers ------------
// A fixed-seed generator, so every run (and the Python side, which reads the
// inputs from this output) sees the same strings.
function lcg(seed) { let x = seed >>> 0; return function () { x = (Math.imul(x, 1664525) + 1013904223) >>> 0; return x / 4294967296; }; }
const TOKENS = ['7', '07:00', '7pm', '7.30', '19:30', '1930', '930am', '12', '12am', '12pm', '0', '00:00', '24:00', '13', '25', '9', '5pm',
  '-', ' - ', 'till', 'to', '->', '\u2013', 'late', 'close', 'noon', 'midday', 'midnight', 'KO', 'ko:', 'kick-off', 'meet', 'doors open', '@',
  'Sat', 'saturday', 'Sun', 'Mon', 'tues', 'Thurs', 'we', 'th', '9th', '1st', '22nd', 'the', 'of', 'Jan', 'january', 'Sept', 'feb', 'Mar.',
  '2027', '27', '2026/27', '04/01', '4/1/27', '31/12/2026', '13/01', '01/13', '29/02', '2027-01-04', '20270104', '4.1.2027', '4-jan-27',
  'TBC', 'tba', 't.b.c.', 'to be confirmed', '?', 'h', 'A', 'n', 'home', 'v', 'vs', 'versus', '(H)', '(a)', ',', '&', 'and', '+', '/', ';',
  'weeks', 'wk', '1-5', '7-11', '2, 4, 8', 'odd', 'even', 'all', '90 mins', '1h30', '1.5 hours', '2 hrs', '45m', '1:15',
  'E', 'L', 'M/E', 'E + L', 'off', 'OFF', 'hol', 'A/L', 'sick', 'toil', 'trn', 'x', 'n/a', 'Dover', '(till)', 'shift', 'Early',
  'Caf\u00e9', 'na\u00efve', '\u00c9cole', '\u{1F370}', '\u00a0', '\u2009', ' ', '  ', 'Re:', 'FW:', '(copy)', '- updated', 'Total', 'Key:', 'w/c',
  'week commencing', 'week 1 begins', 'season', 'term', 'room', 'rm.', 'B12', 'xv', 'U12s', 'Ladies', 'Sam', 'Priya Shah', 'O\'Neil', '"quoted"',
  '1230pm', '1015am', 'all weeks', 'every week', 'w1-3', 'wk2', '13.01', '13.01.27', '9-5 and 6-8', '11am-1', '12-12', 'midnight-8am',
  '2026/28', 'copy of', '\u2014', '\u2012', '7\u20133'];
function makeStrings(n, seed) {
  const r = lcg(seed), out = [];
  for (let i = 0; i < n; i++) {
    const k = 1 + Math.floor(r() * 4), parts = [];
    for (let j = 0; j < k; j++) parts.push(TOKENS[Math.floor(r() * TOKENS.length)]);
    out.push(parts.join(r() < 0.75 ? ' ' : ''));
  }
  return out;
}
function makeRules(n, seed) {
  const r = lcg(seed), out = [];
  const pick = function (a) { return a[Math.floor(r() * a.length)]; };
  for (let i = 0; i < n; i++) {
    const parts = ['FREQ=' + pick(['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY', 'HOURLY'])];
    if (r() < 0.5) parts.push('INTERVAL=' + pick(['1', '2', '3', '0', 'x']));
    if (r() < 0.5) parts.push('COUNT=' + pick(['1', '3', '5', '10', '0']));
    if (r() < 0.4) parts.push('UNTIL=' + pick(['20270301', '20270615T120000Z', '20261231', '20280229']));
    if (r() < 0.5) parts.push('BYDAY=' + pick(['MO', 'TU,TH', '-1SU', '2WE', 'MO,WE,FR', '+3FR', '1MO,-1FR', 'SA,SU', '5FR', 'xx']));
    if (r() < 0.3) parts.push('BYMONTHDAY=' + pick(['1', '15', '-1', '31', '29,30', '0']));
    if (r() < 0.3) parts.push('BYMONTH=' + pick(['1', '3,6,9', '2', '12', '13']));
    if (r() < 0.15) parts.push('BYSETPOS=' + pick(['1', '-1', '2,-2', '0']));
    if (r() < 0.1) parts.push('BYYEARDAY=' + pick(['1', '100', '-1']));
    if (r() < 0.2) parts.push('WKST=' + pick(['SU', 'MO', 'XX']));
    out.push({ rule: parts.join(';'), start: U.dayNum(2027, 1, 1) + Math.floor(r() * 400) - 30, until: r() < 0.5 ? null : U.dayNum(2027, 1, 1) + Math.floor(r() * 900) });
  }
  return out;
}
const ZONES = ['Europe/London', 'Europe/Dublin', 'America/New_York', 'Australia/Lord_Howe', 'Asia/Kathmandu', 'Pacific/Chatham',
  'America/St_Johns', 'Europe/Berlin', 'Asia/Tokyo', 'UTC', '+05:30', '-0800', 'europe/paris', 'Nowhere/Atlantis'];
function units() {
  const strings = makeStrings(4000, 2027);
  const legend = M.layout.findCodes([[M.sheets.textCell('E = Early 07:00-15:00'), M.sheets.textCell('L: Late 2pm-10pm'),
    M.sheets.textCell('Middle (M) 10-6')]]);
  const tc = M.sheets.textCell;
  const res = strings.map(function (s) {
    return {
      clean: U.clean(s), tidy: U.tidy(s), slug: U.slug(s), hash: U.hashText(s), time: M.parse.parseTime(s), range: M.parse.parseTimeRange(s),
      tbc: M.parse.isTBC(s), dur: M.parse.parseDuration(s), date: M.parse.parseDate(s), dateMdy: M.parse.parseDate(s, 'mdy'),
      norm: M.parse.normDateText(s), weeks: M.parse.parseWeeks(s, 10), wd: M.parse.weekdayWord(s), month: M.parse.monthWord(s),
      shift: M.layout.readShiftCell(s, legend), role: M.layout.roleForHeading(s), looks: M.layout.cellLooks(tc(s), 'dmy'),
      header: M.layout.headerDate(tc(s), 'dmy'), people: M.extract.splitPeople(s), key: M.extract.normKey(s),
      first: M.output.firstName(s), esc: M.output.icsEscape(s), fold: M.output.foldLine('SUMMARY:' + s + s + s + s),
      title: M.changes.normTitle(s), vcs: M.ics.parseVCSRule(s), zone: M.ics.resolveZoneName(s, { 'My Zone': [] }),
      context: M.parse.findContext([s, s + ' 2027'], 'dmy'), csv: M.sheets.splitCSV(s + '\n' + s, ','), pasted: M.sheets.readPastedText(s + '\n' + s + '\n' + s)
    };
  });
  const numbers = [];
  const r = lcg(99);
  for (let i = 0; i < 600; i++) {
    const v = i < 100 ? i * 7.5 - 30 : (r() - 0.3) * Math.pow(10, Math.floor(r() * 12) - 4);
    numbers.push(v);
  }
  const nums = numbers.map(function (v) {
    return { hours: U.hoursText(Math.abs(v)), serialDate: M.sheets.serialToCell(Math.abs(v) + 20000, 'date', false),
      serialTime: M.sheets.serialToCell(Math.abs(v) % 1, 'time', false), serial1904: M.sheets.serialToCell(Math.abs(v) + 30000, 'datetime', true),
      round: Math.round(v), fixed: v.toFixed(2), str: String(v) };
  });
  const rules = makeRules(1500, 7).map(function (x) {
    const rule = M.ics.parseRRule(x.rule);
    return { input: x, rule: rule, days: M.ics.expandRule(M.ics.parseRRule(x.rule), x.start, x.until, 300),
      daysFrom: M.ics.expandRule(M.ics.parseRRule(x.rule), x.start, x.until, 300, x.start + 45) };
  });
  const zr = lcg(5);
  const zones = [];
  ZONES.forEach(function (tz) {
    for (let i = 0; i < 60; i++) {
      const ms = Date.UTC(1975, 0, 1) + Math.floor(zr() * 65 * 365.25) * 86400000 + Math.floor(zr() * 1440) * 60000;
      const day = Math.floor(ms / 86400000), min = Math.floor(zr() * 1440);
      zones.push({ tz: tz, ms: ms, day: day, min: min, offset: M.ics.offsetAt(ms, tz), toUtc: M.ics.wallToUtc(day, min, tz),
        toWall: M.ics.utcToWall(ms, tz), status: M.ics.wallStatus(day, min, tz), ok: M.ics.zoneOK(tz) });
    }
  });
  const clocks = [];
  const around = [];
  ZONES.concat(['America/Santiago', 'Asia/Beirut', 'America/Havana']).forEach(function (tz) {
    [1996, 2007, 2024, 2027, 2038].forEach(function (y) {
      const ch = M.checks.clockChanges(y, tz);
      clocks.push({ tz: tz, y: y, changes: ch, vtimezone: M.output.vtimezone(tz, y) });
      // wall times either side of each change: the doubled and the missing hour
      ch.forEach(function (c) {
        for (let k = -6; k <= 6; k++) {
          const day = c.day + Math.floor((c.atMin + k * 15) / 1440), min = ((c.atMin + k * 15) % 1440 + 1440) % 1440;
          around.push({ tz: tz, day: day, min: min, toUtc: M.ics.wallToUtc(day, min, tz), status: M.ics.wallStatus(day, min, tz) });
        }
      });
    });
  });
  // zone names as people type them: canonical names, links and three-part names, in other cases
  const zoneNames = [];
  Intl.supportedValuesOf('timeZone').concat(['GB', 'US/Eastern', 'Europe/Kyiv', 'Asia/Kolkata', 'Etc/UTC', 'GMT', 'UTC', 'Europe/Belfast',
    'America/Argentina/Buenos_Aires', 'America/Indiana/Knox', 'Asia/Calcutta', 'Etc/GMT+5', '+0100', '+01:00', 'US/Pacific-New', 'Zulu',
    '/mozilla.org/20070129_1/Europe/London', '/mozilla.org/20070129_1/America/Argentina/Buenos_Aires', '/softwarestudio.org/Olson_20011030_5/America/Indiana/Knox',
    '"Europe/Paris"', 'Custom/Europe/Paris', 'constructor', '__proto__', 'toString'])
    .forEach(function (n) { [n, n.toLowerCase(), n.toUpperCase()].forEach(function (v) { zoneNames.push({ name: v, resolved: M.ics.resolveZoneName(v) }); }); });
  const holidays = [];
  for (let y = 2018; y <= 2032; y++) ['england-wales', 'scotland', 'northern-ireland'].forEach(function (reg) {
    holidays.push({ y: y, region: reg, days: M.checks.bankHolidays(y, reg), easter: M.checks.easterSunday(y) });
  });
  // names as people write them, against each other
  const people = ['Priya', 'Priya Shah', 'priya shah', 'PRIYA', ' Priya  Shah ', 'Priya-Shah', 'Dr. Priya Shah', 'Priya Shah-Jones', 'Sam', 'Samira',
    'Sam Jones', 'Jo', 'Jo Ann', "O'Neil", 'ONeil', 'oneil', 'Zo\u00eb', 'Zoe', 'Zoe\u0308', 'Zo', '', '   ', '!!', '2nd XV', '2nd', 'Tom Okafor', 'tom',
    '\u674e\u660e', '\u674e\u660e \u738b', 'Jos\u00e9', 'Jos Buttler', '\u0141ukasz', 'Lukasz', '\u00c6gir', 'Stra\u00dfe', 'STRASSE', '\u00c5ngstr\u00f6m',
    '\u0130nci', 'inci', '\u03a3\u03c9\u03ba\u03c1\u03ac\u03c4\u03b7\u03c2', '\u03c3\u03c9\u03ba\u03c1\u03b1\u03c4\u03b7\u03c3', 'Mary-Jane Smith', 'Mary Jane',
    'J.R.R. Tolkien', 'J R R Tolkien', 'Nguy\u1ec5n V\u0103n An', 'Nguyen Van An', 'O\u2019Brien', 'OBrien', 'Ana\u00a0Silva', 'Ana Silva', '\ufb01ona', 'Fiona',
    '\u0661\u0662\u0663', '123', '\u0915\u093f\u0930\u0923', '\ud83d\ude00 Sam', 'Sam\u200b'];
  const names = [];
  people.forEach(function (a) { people.forEach(function (b) { names.push([a, b, M.checks.sameName(a, b)]); }); });
  // calendar names a message might be addressed to
  const firsts = people.concat(['Westbourne Choir Committee', 'Person 01', 'Mary Ann Lou Smith', 'Mary Ann Smith', 'Fenwick RFC', 'Brighton FC',
    'Consulting Soc', 'Work calendar', 'Staff rota', 'Year 9 trip', 'Riverside School', 'St Anne Church', 'Youth group', 'Head office', 'Sunday League',
    'FA Cup', 'Students Union', 'Parents Association', 'Choral Scholars', 'Society', 'Ann-Marie Cole', 'Jo', 'Row 3', 'Not assigned', 'Calendar'])
    .map(function (n) { return [n, M.output.firstName(n)]; });
  return { strings: strings, results: res, numbers: numbers, nums: nums, rules: rules, zones: zones, clocks: clocks, around: around,
    zoneNames: zoneNames, holidays: holidays, names: names, firsts: firsts };
}

const result = { today: TODAY, now: NOW, units: units(), cases: cases().map(function (c) {
  return { name: c.name, inputs: c.inputs, previous: c.previous || null, settings: c.settings || {}, srcOpts: c.srcOpts || null,
    fixes: c.fixes || null, edits: c.edits || null, out: run(c) };
}) };
process.stdout.write(JSON.stringify(result));
