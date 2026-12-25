// Build tests/fixtures/cases.json: real page boxes from the sample files, set facts, and many
// settings. Both the browser model and the Python companion plan every case; the tests compare.
//   node tests/js/make-fixtures.js
const fs = require('fs');
const path = require('path');
const { readPdf, ROOT } = require('./helpers');
const { loadModel } = require('./load-model');

async function main() {
  const M = loadModel();
  const prog = (await readPdf('samples/brackenford-programme.pdf')).file;
  prog.pages.forEach((p, i) => { p.facts = { body: i === 8 ? 9.5 : 10.5, smallest: 7, chars: 1200, blank: false, ink: [0.07, 0.05, 0.93, 0.95] }; });
  prog.pages[0].facts = { blank: false, ink: [0, 0, 1, 1], chars: 90 };
  const slides = (await readPdf('samples/operations-lecture-slides.pdf')).file;
  slides.pages.forEach((p, i) => { p.facts = i === 11 ? { blank: true, ink: null, chars: 0 } : { body: 22, smallest: 9, chars: 160, blank: false, ink: [0, 0.03, 1, 1] }; });
  const poster = (await readPdf('samples/window-poster.pdf')).file;
  poster.pages[0].facts = { body: 15, smallest: 7, chars: 300, blank: false, ink: [0, 0, 1, 1] };
  const card = (await readPdf('samples/case-club-card.pdf')).file;
  card.pages.forEach((p) => { p.facts = { blank: false, ink: [0, 0, 1, 1], chars: 80 }; });
  const spreads = (await readPdf('samples/awkward/programme-saved-as-spreads.pdf')).file;
  const flyer = (await readPdf('samples/awkward/quiz-flyer-with-bleed.pdf')).file;
  const scan = (await readPdf('samples/awkward/scanned-letter-sideways.pdf')).file;
  scan.pages[0].facts = { imgPx: [1240, 1754], imgShare: 1, chars: 0, blank: false, ink: [0.1, 0.05, 0.9, 0.95] };
  const photo = { name: 'phone-photo-sideways.jpg', kind: 'image', pages: [M.imagePage(1200, 1600, 6, 72)] };
  const letterMix = { name: 'mixed-sizes.pdf', kind: 'pdf', pages: [
    { media: [0, 0, 595.28, 841.89], rotate: 0, facts: { body: 11, chars: 900 } },
    { media: [0, 0, 612, 792], rotate: 0, facts: { body: 11, chars: 900 } },
    { media: [0, 0, 595.28, 841.89], rotate: 90, facts: { body: 11, chars: 900 } },
    { media: [10, 20, 430, 615], crop: [12, 22, 428, 613], rotate: 180, facts: { body: 8, smallest: 5, chars: 900 } },
    { media: [0, 0, 841.89, 595.28], rotate: 0, facts: { blank: true } },
  ] };
  const cases = [];
  const add = (name, files, job, settings, extra) => cases.push(Object.assign({ name, files, job, settings: settings || {}, pageOptions: {}, order: null, turns: {}, meta: { title: files[0].name } }, extra || {}));
  add('booklet default', [prog], 'booklet');
  add('booklet A3 right to left', [prog], 'booklet', { paper: 'A3', rtl: true });
  add('booklet blanks at end, no marks', [prog], 'booklet', { blanks: 'end', marks: false });
  add('booklet blanks after cover, long edge only', [prog], 'booklet', { blanks: 'after-cover', longEdgeOnly: true });
  add('booklet sections of 2 with creep', [prog], 'booklet', { section: 2, creep: true, thickness: 0.12 });
  add('booklet cover separate, keep landscape upright', [prog], 'booklet', { cover: 'separate', turn: 'never', edge: 0 });
  add('booklet letter paper actual size', [prog], 'booklet', { paper: 'Letter', fit: 'actual' });
  add('booklet slides', [slides], 'booklet');
  add('booklet mixed sizes and turns', [letterMix], 'booklet');
  add('booklet spreads split', [spreads], 'booklet');
  add('booklet spreads kept', [spreads], 'booklet', {}, { pageOptions: { split: 'no' } });
  add('booklet reordered with blank and turn', [prog], 'booklet', {}, { order: ['0:0', '0:2', '0:1', 'blank-x1', '0:3', '0:13'], turns: { '0:2': 90 } });
  add('booklet two files', [prog, letterMix], 'booklet');
  add('booklet blank pages dropped', [letterMix], 'booklet', {}, { pageOptions: { dropBlank: true } });
  add('handout default slides', [slides], 'handout');
  add('handout 3 with lines', [slides], 'handout', { perSheet: 3, lines: true });
  add('handout 6 with lines clamps', [slides], 'handout', { perSheet: 6, lines: true });
  add('handout 2 one side down order', [slides], 'handout', { perSheet: 2, sides: 'one', order: 'down' });
  add('handout 9 landscape right to left', [slides], 'handout', { perSheet: 9, orientation: 'landscape', rtl: true });
  add('handout 16 plain', [prog], 'handout', { perSheet: 16, frame: false, numbers: false, header: false });
  add('handout 4 programme A3', [prog], 'handout', { perSheet: 4, paper: 'A3', gap: 3, margin: 6 });
  add('handout odd number fallback', [prog], 'handout', { perSheet: 7 });
  add('poster A2', [poster], 'poster');
  add('poster A1 portrait sheets', [poster], 'poster', { size: 'A1', orientation: 'portrait' });
  add('poster A0 on A3 no key', [poster], 'poster', { size: 'A0', paper: 'A3', key: false });
  add('poster width 700 mm overlap 15', [poster], 'poster', { widthMm: 700, overlap: 15, edge: 6 });
  add('poster from scan', [scan], 'poster', { size: 'A1' });
  add('poster from photo', [photo], 'poster', { size: 'A1' });
  add('poster A3 fits one sheet', [poster], 'poster', { size: 'A3', paper: 'A3' });
  add('poster page 3 of programme', [prog], 'poster', { page: 2, labels: false, marks: false });
  add('cards business with backs', [card], 'cards');
  add('cards no backs repeat 3 sheets', [card], 'cards', { backs: 'none', copies: 3 });
  add('cards A6 flush from programme', [prog], 'cards');
  add('cards A7 sequence cut stack', [prog], 'cards', { size: 'A7', cutStack: true });
  add('cards DL gap 3', [prog], 'cards', { size: 'DL', gap: 3 });
  add('cards custom 90 x 50 two copies', [card], 'cards', { widthMm: 90, heightMm: 50, copies: 2, mode: 'sequence' });
  add('cards flyer with bleed', [flyer], 'cards');
  add('cards flyer trim ignored', [flyer], 'cards', {}, { pageOptions: { useTrim: false } });
  add('cards too big', [poster], 'cards', { size: 'page', paper: 'A5' });
  add('cards ticket on letter', [prog], 'cards', { size: 'ticket', paper: 'Letter' });
  add('booklet with an added blank in the order', [prog], 'booklet', {}, { order: ['0:0', 'blank-x1', '0:1', '0:2', '0:3', '0:13'] });
  add('booklet actual size A5 pages on A4', [{ name: 'a5.pdf', kind: 'pdf', pages: [0, 1, 2, 3, 4, 5, 6, 7].map(() => ({ media: [0, 0, 419.53, 595.28], rotate: 0, facts: { body: 10, chars: 800 } })) }], 'booklet', { fit: 'actual' });
  add('booklet 48 pages with creep', [{ name: 'long.pdf', kind: 'pdf', pages: Array.from({ length: 48 }, () => ({ media: [0, 0, 595.28, 841.89], rotate: 0, facts: {} })) }], 'booklet', { creep: true, thickness: 0.1 });
  add('booklet section below one sheet', [prog], 'booklet', { section: 0.5 });
  add('poster overlap leaves no room', [poster], 'poster', { overlap: 200, paper: 'A5', edge: 5 });
  add('unknown paper falls back to A4', [prog], 'handout', { paper: 'B5' });
  add('numbered tickets cut and stack both ends', [card], 'cards', { backs: 'none', numbered: true, numberCount: 45, cutStack: true, numberAt: 'both-ends', size: 'ticket' });
  add('numbered cards with backs top right from 101', [card], 'cards', { numbered: true, numberFrom: 101, numberAt: 'top-right', size: 'A7', numberDigits: 4, numberPrefix: '#' });
  add('numbered from the programme, no panel, in order', [prog], 'cards', { numbered: true, numberCount: 9, numberPanel: false, numberAt: 'top-left', numberSize: 14 });
  add('numbered fill two sheets turned cards', [card], 'cards', { backs: 'none', numbered: true, copies: 2, size: 'A6', numberPrefix: '', numberDigits: 0 });
  add('turns given as text', [prog], 'booklet', {}, { order: ['0:0', '0:1', '0:2', '0:3'], turns: { '0:1': '90' } });
  fs.writeFileSync(path.join(ROOT, 'tests', 'fixtures', 'cases.json'), JSON.stringify(cases, null, 1));
  console.log(cases.length + ' cases written');
}
main().catch((e) => { console.error(e); process.exit(1); });
