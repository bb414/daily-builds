// Tests for the browser app's model, run in Node.js: node --test tests/*.test.js
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { loadModel } = require('./load_model');

const M = loadModel();
const SAMPLES = path.join(__dirname, '..', 'samples');
const bytesOf = (...p) => new Uint8Array(fs.readFileSync(path.join(SAMPLES, ...p)));
const read = (...p) => M.readSubtitleBytes(bytesOf(...p), p[p.length - 1]);
const pcmOf = name => { const w = M.readWav(bytesOf(name)); return M.speechActivity(w.samples, w.sampleRate); };
const SOUND = pcmOf('Low.Tide.2026.wav');

test('times are written and read in every style', () => {
  assert.equal(M.fmtTime(3723456, 'srt'), '01:02:03,456');
  assert.equal(M.fmtTime(3723456, 'vtt'), '01:02:03.456');
  assert.equal(M.fmtTime(3723456, 'ass'), '1:02:03.46');
  assert.equal(M.fmtTime(65432, 'lrc'), '01:05.43');
  assert.equal(M.fmtTime(-50, 'srt'), '00:00:00,000');
  assert.equal(M.parseTimeInput('-2.5'), -2500);
  assert.equal(M.parseTimeInput('1:02.5'), 62500);
  assert.equal(M.parseTimeInput('1:02:03,25'), 3723250);
  assert.equal(M.parseTimeInput('00:00:01:12', 25), 1480);
  assert.equal(M.parseTimeInput('1m 2s'), 62000);
  assert.equal(M.parseTimeInput('+800ms'), 800);
  assert.equal(M.parseTimeInput('banana'), null);
  assert.equal(M.fmtSpan(2470), '2.47 s');
  assert.equal(M.fmtSpan(125000), '2 min 5 s');
});

test('UTF-8, UTF-16 and old Windows code pages are told apart', () => {
  const cs = read('Low.Tide.2026.cs.srt');
  assert.equal(cs.encoding.encoding, 'windows-1250');
  assert.equal(cs.encoding.confidence, 'likely');
  assert.equal(cs.lang.code, 'cs');
  assert.ok(cs.cues.some(c => c.text.includes('Pořád je uvázaný')));
  const teams = read('awkward', 'committee-meeting.teams.vtt');
  assert.equal(teams.encoding.encoding, 'utf-16le');
  const en = read('Low.Tide.2026.en.srt');
  assert.equal(en.encoding.encoding, 'utf-8');
  const ascii = M.readSubtitleBytes(M.encodeUtf8('1\n00:00:01,000 --> 00:00:02,000\nHello\n'), 'a.srt');
  assert.match(ascii.encoding.label, /ASCII/);
  // Russian in Windows-1251 is not mistaken for a Central European file
  const ru = M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nПривет, как дела? Это я.\n', 'windows-1251');
  assert.equal(M.readSubtitleBytes(ru, 'ru.srt').encoding.encoding, 'windows-1251');
  // a choice made by hand wins
  const forced = M.readSubtitleBytes(bytesOf('Low.Tide.2026.cs.srt'), 'x.srt', { encoding: 'windows-1252' });
  assert.equal(forced.encoding.encoding, 'windows-1252');
  assert.ok(forced.cues[0].text.includes('zav\u00f8eno'));
});

test('text garbled by an earlier wrong conversion is turned back', () => {
  const g = read('awkward', 'garbled-twice.cs.srt');
  assert.equal(g.cues[0].text, 'Máme zavřeno.');
  assert.ok(g.warnings.some(w => w.kind === 'mojibake'));
  assert.equal(M.fixMojibake('Nothing wrong here, café.').lines, 0);
});

test('a messy SRT is read and every oddity reported', () => {
  const cs = read('Low.Tide.2026.cs.srt');
  assert.equal(cs.cues.length, 47);
  const kinds = cs.warnings.map(w => w.kind);
  assert.ok(kinds.includes('dot'));
  assert.ok(kinds.includes('numbers'));
  const cut = read('awkward', 'cut-short.srt');
  assert.equal(cut.cues.length, 5);
  assert.ok(cut.warnings.some(w => w.kind === 'broken-time'));
  assert.ok(!cut.cues[4].text.includes('-->'));
  const tricky = M.parseSRT('1\n00:00:01,0 --> 00:00:02,5\n{\\an8}<i>Top line</i>\n\n2\n0:00:03.250 --> 0:00:04.000\n1984\nwas a year\n\n3\n00:00:05,000 --> 00:00:06,000\n<b>unclosed\n');
  assert.equal(tricky.cues.length, 3);
  assert.equal(tricky.cues[0].start, 1000); assert.equal(tricky.cues[0].end, 2500);
  assert.equal(tricky.cues[0].pos, 'top');
  assert.equal(tricky.cues[0].text, '<i>Top line</i>');
  assert.equal(tricky.cues[1].text, '1984\nwas a year');
  assert.equal(tricky.cues[2].text, '<b>unclosed</b>');
});

test('WebVTT: voices, settings, karaoke timings and entities', () => {
  const teams = read('awkward', 'committee-meeting.teams.vtt');
  assert.equal(teams.cues.length, 8);
  assert.equal(teams.cues[0].speaker, 'Priya Shah');
  assert.equal(teams.cues[3].text, 'Three fifty. The room hire went up & nobody told us.');
  const auto = read('awkward', 'auto-captions.youtube.vtt');
  assert.equal(auto.cues[0].text, 'we are closed');
  assert.ok(auto.warnings.some(w => w.kind === 'karaoke'));
  const top = M.parseVTT('WEBVTT\n\nNOTE a note\n\nid1\n00:01.000 --> 00:02.000 line:0\nTop\n');
  assert.equal(top.cues[0].pos, 'top');
  assert.equal(top.cues[0].start, 1000);
});

test('ASS: styles kept, signs marked, drawings and comments left out', () => {
  const a = read('awkward', 'low-tide.styled.ass');
  assert.equal(a.format, 'ass');
  assert.equal(a.cues.length, 6);
  assert.ok(a.cues.some(c => c.sign && c.text === 'HARBOUR OFFICE'));
  const radio = a.cues.find(c => c.style === 'Radio');
  assert.equal(radio.pos, 'top');
  assert.equal(radio.text, 'Coastguard to all vessels,\nfog expected after midnight.');
  assert.equal(a.cues.find(c => /optimistic/.test(c.text)).text, 'The sign is <i>very</i> optimistic.');
  const kinds = a.warnings.map(w => w.kind);
  assert.ok(kinds.includes('comments') && kinds.includes('drawings') && kinds.includes('signs'));
  // a timing-only change keeps every override tag when written back as ASS
  const moved = M.applyLinear(a.cues, 1, 1000);
  const out = M.writeSubtitles(moved, 'ass', {}, a.meta);
  assert.ok(out.includes('{\\pos(960,200)\\fs90}HARBOUR OFFICE'));
  assert.ok(out.includes('Style: Radio,Arial'));
  assert.equal(M.parseASS(out).cues.length, 6);
});

test('frame-based, broadcast and table formats', () => {
  const md = read('awkward', 'low-tide.microdvd.sub');
  assert.equal(md.meta.fps, 25);
  assert.equal(md.cues[6].text, '<i>Coastguard to all vessels,</i>\n<i>fog expected after midnight.</i>');
  const assumed = M.readSubtitleBytes(M.encodeUtf8('{24}{48}One|Two\n{60}{}Three\n'), 'x.sub');
  assert.ok(assumed.warnings.some(w => w.kind === 'fps-assumed'));
  assert.equal(assumed.cues[0].text, 'One\nTwo');
  assert.equal(assumed.cues[1].end, assumed.cues[1].start + 3000);
  const sv = read('awkward', 'low-tide.subviewer.sub');
  assert.equal(sv.format, 'subviewer'); assert.equal(sv.cues.length, 5);
  const tt = read('awkward', 'low-tide.streaming.dfxp');
  const tl = M.sampleTimeline(7).lines;
  assert.equal(tt.cues[0].start, tl[0].start);
  assert.equal(tt.cues[6].pos, 'top');
  assert.equal(tt.cues[6].text, '<i>Coastguard to all vessels,\nfog expected after midnight.</i>');
  const smi = read('awkward', 'low-tide.two-languages.smi');
  assert.equal(smi.cues.length, 4);
  assert.ok(smi.warnings.some(w => w.kind === 'languages'));
  const lrc = read('awkward', 'sea-shanty.lrc');
  assert.equal(lrc.cues[0].start, 750);
  assert.equal(lrc.cues.filter(c => /ferry waits/.test(c.text)).length, 2);
  const stl = read('awkward', 'broadcast.stl');
  assert.equal(stl.cues[0].start, Math.floor(tl[0].start / 1000) * 1000 + Math.round((tl[0].start % 1000) / 40) * 40);
  assert.equal(stl.cues[1].text, 'The sign says the last ferry\ngoes at ten.');
  assert.ok(stl.cues[2].text.endsWith('Café?'));
  assert.equal(stl.cues[3].text, '<i>Coastguard to all vessels,</i>\n<i>fog expected after midnight.</i>');
  const csv = read('awkward', 'script-timings.csv');
  assert.equal(csv.cues.length, 8);
  assert.equal(csv.cues[0].speaker, 'Mara');
  assert.equal(csv.cues[0].start, Math.round(tl[0].start / 40) * 40);
  const tr = read('awkward', 'copied-transcript.txt');
  assert.equal(tr.format, 'transcript'); assert.equal(tr.cues.length, 8);
  assert.ok(tr.cues[0].end <= tr.cues[1].start);
});

test('files that are not subtitles are refused with a reason', () => {
  assert.match(read('awkward', 'not-really-subtitles.srt').why, /web page/);
  assert.match(read('awkward', 'empty.srt').why, /empty/);
  assert.match(read('awkward', 'dvd-pictures.sub').why, /pictures/);
  assert.ok(read('awkward', 'subtitles-pack.zip').zip);
  assert.ok(M.readSubtitleBytes(bytesOf('Low.Tide.2026.wav'), 'x.wav').media);
  assert.match(M.readSubtitleBytes(M.encodeUtf8('just some notes\nnothing timed here\n'), 'notes.srt').why, /no times/i);
});

test('zips: subtitle-site archives open, and the zips the app writes are valid', () => {
  const z = M.readZip(bytesOf('awkward', 'subtitles-pack.zip'));
  assert.ok(z.ok);
  assert.deepEqual(z.entries.map(e => e.name), ['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'readme.nfo']);
  const en = zlib.inflateRawSync(Buffer.from(z.entries[0].data));
  assert.equal(M.readSubtitleBytes(new Uint8Array(en), 'a.srt').cues.length, 47);
  const made = M.makeZip([{ name: 'a.srt', data: M.encodeUtf8('hello') }, { name: 'č.txt', data: M.encodeUtf8('svět') }]);
  const back = M.readZip(made);
  assert.equal(back.entries.length, 2);
  assert.equal(back.entries[1].name, 'č.txt');
  assert.equal(M.decodeUtf8(back.entries[1].data), 'svět');
  assert.equal(M.crc32(M.encodeUtf8('123456789')), 0xCBF43926);
  assert.match(M.readZip(made.subarray(0, 40)).why, /damaged/);
});

test('every writer round-trips through its own reader', () => {
  const src = read('Low.Tide.2026.en.srt').cues;
  for (const fmt of ['srt', 'vtt', 'ass', 'sbv', 'ttml', 'subviewer', 'smi']) {
    const text = M.writeSubtitles(src, fmt, { lang: 'en' });
    const back = M.readSubtitleBytes(M.encodeUtf8(text), 'x.' + M.OUTPUTS[fmt].ext);
    assert.ok(back.ok, fmt);
    assert.equal(back.cues.length, src.length, fmt);
    const tol = fmt === 'ass' || fmt === 'subviewer' ? 5 : 0;
    back.cues.forEach((c, i) => {
      assert.ok(Math.abs(c.start - src[i].start) <= tol, fmt + ' start ' + i);
      assert.equal(M.plain(c.text), M.plain(src[i].text), fmt + ' text ' + i);
    });
  }
  const sub = M.writeSubtitles(src, 'sub', { fps: 25 });
  const sb = M.readSubtitleBytes(M.encodeUtf8(sub), 'x.sub');
  assert.equal(sb.meta.fps, 25);
  sb.cues.forEach((c, i) => assert.ok(Math.abs(c.start - src[i].start) <= 20));
  const csv = M.writeSubtitles(src, 'csv', {});
  assert.match(csv.split('\n')[0], /^number,start,end/);
  const txt = M.writeSubtitles(src, 'txt', { stamps: true });
  assert.match(txt, /^\[0:07\] We’re closed\./);
  assert.ok(M.writeSubtitles(src, 'srt', { crlf: true }).includes('\r\n'));
});

test('saving in an old code page warns about letters it cannot hold', () => {
  assert.deepEqual(M.unencodable('Řekl, že ano', 'windows-1252').sort(), ['Ř'].sort());
  assert.deepEqual(M.unencodable('Řekl, že ano', 'windows-1250'), []);
  const b = M.encodeText('Ří', 'windows-1250');
  assert.deepEqual(Array.from(b), [0xD8, 0xED]);
  assert.equal(M.encodeText('x', 'utf-8-bom')[0], 0xEF);
  assert.deepEqual(Array.from(M.encodeText('A', 'utf-16le')), [0xFF, 0xFE, 0x41, 0x00]);
});

test('checks find what the sample file gets wrong', () => {
  const en = read('Low.Tide.2026.en.srt');
  const chk = M.checkCues(en.cues, 'streaming', { lang: 'en' });
  assert.deepEqual(chk.counts, { fast: 2, short: 1, long_line: 5, hi: 3, gap: 1, overlap: 1, ocr: 2, lines: 1, ad: 1 });
  const relaxed = M.checkCues(en.cues, 'relaxed', { lang: 'en' });
  assert.ok(!relaxed.counts.lines && relaxed.counts.long_line < chk.counts.long_line && !relaxed.counts.gap);
});

test('fixes mend the sample and leave nothing worse', () => {
  const en = read('Low.Tide.2026.en.srt');
  const fixed = M.fixCues(en.cues, 'streaming', M.FIX_DEFAULTS, 'en');
  const kinds = fixed.log.map(l => l.kind);
  assert.ok(kinds.includes('ad') && kinds.includes('ocr') && kinds.includes('reflow') && kinds.includes('overlap') && kinds.includes('gap'));
  assert.equal(fixed.cues.length, en.cues.length - 1);
  const after = M.checkCues(fixed.cues, 'streaming', { lang: 'en' });
  assert.ok(!after.counts.overlap && !after.counts.gap && !after.counts.ad && !after.counts.ocr);
  assert.ok((after.counts.long_line || 0) < 5);
  assert.ok(fixed.cues.find(c => /I.m starting/.test(c.text)));
  assert.ok(fixed.cues.find(c => /He will want/.test(c.text)));
  for (let i = 1; i < fixed.cues.length; i++) assert.ok(fixed.cues[i].start >= fixed.cues[i - 1].end, 'no overlap at ' + i);
  const split = M.fixCues(en.cues, 'streaming', Object.assign({}, M.FIX_DEFAULTS, { split: true }), 'en');
  assert.ok(split.log.some(l => l.kind === 'split'));
  assert.equal(M.hiRemove('[DOOR SLAMS]').text, '');
  assert.equal(M.hiRemove('MARA: (SIGHS) Fine.').text, 'Fine.');
  assert.equal(M.ocrFix("l'm sure he wiII.").text, "I'm sure he will.");
  assert.equal(M.ocrFix('lt is.', 'cs').count, 0);
  assert.equal(M.reflow('Does the tide decide when the ferry leaves?', 42, 2).text, 'Does the tide decide\nwhen the ferry leaves?');
});

test('the speech finder hears the sample\u2019s voices', () => {
  assert.ok(SOUND.speechShare > 0.4 && SOUND.speechShare < 0.7);
  assert.ok(!SOUND.weak);
  const tl = M.sampleTimeline(7);
  const pres = M.presenceFrames(tl.lines.filter(l => l.who !== 'H').map(l => ({ start: l.start, end: l.end, text: 'x' })), 1, 0, SOUND.frames.length);
  let both = 0, speech = 0;
  for (let i = 0; i < pres.length; i++) { if (SOUND.frames[i]) { speech++; if (pres[i]) both++; } }
  assert.ok(both / speech > 0.85, 'most speech found falls inside a spoken line');
});

test('sync finds the English file 2.4 s late and puts every line within 100 ms', () => {
  const en = read('Low.Tide.2026.en.srt');
  const r = M.findSync(en.cues, SOUND);
  assert.equal(r.a, 1);
  assert.equal(r.confidence, 'high');
  const truth = M.sampleTimeline(7).lines;
  const fixed = M.applyLinear(en.cues, r.a, r.b);
  truth.forEach((l, i) => assert.ok(Math.abs(fixed[i].start - l.start) <= 100, 'line ' + i));
  assert.ok(r.agreementAfter > r.agreementBefore + 0.15);
  assert.match(M.describeSync(r, en.cues), /^Every line was 2\.\d+ s late\.$/);
});

test('sync spots the 25 to 23.976 frame-rate drift in the Czech file', () => {
  const cs = read('Low.Tide.2026.cs.srt');
  const r = M.findSync(cs.cues, SOUND);
  assert.ok(Math.abs(r.a - M.fpsRatio(25, 23.976)) < 1e-9);
  assert.equal(r.fps.from, 25);
  const truth = M.sampleTimeline(7).lines;
  const fixed = M.applyLinear(cs.cues, r.a, r.b);
  truth.forEach((l, i) => assert.ok(Math.abs(fixed[i].start - l.start) <= 150, 'line ' + i));
  // lining up against another subtitle file gives the same answer
  const en = read('Low.Tide.2026.en.srt');
  const enFixed = M.applyLinear(en.cues, 1, M.findSync(en.cues, SOUND).b);
  const r2 = M.findSync(cs.cues, M.referenceActivity(enFixed));
  assert.ok(Math.abs(r2.a - r.a) < 1e-9);
  assert.ok(Math.abs(r2.b - r.b) <= 150);
  assert.ok(r2.agreementAfter > 0.9);
});

test('sync admits when there is nothing to go on', () => {
  const silence = M.speechActivity(new Float64Array(8000 * 20), 8000);
  assert.ok(silence.weak);
  const r = M.findSync(read('Low.Tide.2026.en.srt').cues.slice(0, 5), silence);
  assert.equal(r.confidence, 'low');
  assert.equal(M.findSync([], SOUND).ok, false);
});

test('subtitles made for another cut are lined up in parts', () => {
  const cut = read('Low.Tide.2026.directors-cut.en.srt');
  const r = M.findSyncParts(cut.cues, SOUND);
  assert.ok(r.better);
  assert.deepEqual(r.parts.map(p => [p.from, p.to]), [[0, 20], [21, 45]]);
  const truth = M.sampleTimeline(7).lines;
  M.applyParts(cut.cues, r).forEach((c, i) => assert.ok(Math.abs(c.start - truth[i].start) <= 250, 'line ' + i));
  assert.deepEqual(M.describeParts(r, cut.cues).map(p => p.text), ['Lines 1 to 21: 1.1 s late', 'Lines 22 to 46: 10.8 s late']);
  // files that need one shift are left as one part
  for (const name of ['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt']) {
    const one = M.findSyncParts(read(name).cues, SOUND);
    assert.equal(one.parts.length, 1, name);
    assert.equal(one.better, false, name);
  }
});

test('a script is cut into captions that fit the style', () => {
  const pieces = M.splitScript('Mara: We\u2019re closed. Twenty minutes ago, the tide was going out and nobody, not even the man who drives the ferry, could have stopped it.\r\nTomas: Oh.\n\nNo name on this one.', 'social');
  assert.equal(pieces[0].speaker, 'Mara');
  assert.ok(pieces.every(p => M.lineLengths(p.text).every(n => n <= 32) && p.text.split('\n').length <= 2));
  assert.ok(pieces.some(p => p.speaker === 'Tomas' && p.text === 'Oh.'));
  assert.equal(pieces[pieces.length - 1].speaker, '');
  const groups = new Set(pieces.filter(p => p.speaker === 'Mara').map(p => p.group));
  assert.ok(groups.size >= 2 && groups.size < pieces.length);
  assert.deepEqual(M.splitScript('   \n\n  ', 'social'), []);
});

test('script captions are timed to the talking: the sample within half a second', () => {
  const tl = M.sampleTimeline(7).lines.filter(l => l.who !== 'H'), names = { M: 'Mara', T: 'Tomas', R: 'Radio' };
  const script = fs.readFileSync(path.join(SAMPLES, 'Low.Tide.2026.script.txt'), 'utf8');
  assert.equal(script.trim().split('\n').length, tl.length);
  for (const pre of ['streaming', 'social']) {
    const pieces = M.splitScript(script, pre), r = M.timeScript(pieces, SOUND, pre);
    assert.ok(r.fromSound);
    let k = 0; const errs = [];
    tl.forEach(l => { errs.push(Math.abs(r.cues[k].start - l.start)); k += M.splitScript(names[l.who] + ': ' + M.plain(l.en).replace(/\n/g, ' '), pre).length; });
    errs.sort((a, b) => a - b);
    assert.ok(errs[errs.length >> 1] <= 250, pre + ' median ' + errs[errs.length >> 1]);
    assert.ok(errs.filter(e => e <= 500).length >= 34, pre + ' within half a second');
    assert.ok(errs[errs.length - 1] <= 2000, pre + ' worst ' + errs[errs.length - 1]);
    for (let i = 1; i < r.cues.length; i++) assert.ok(r.cues[i].start >= r.cues[i - 1].end, pre + ' overlap at ' + i);
  }
  // with no sound they are laid out at reading pace
  const flat = M.timeScript(M.splitScript('One. Two.', 'social'), null, 'social', { startMs: 5000 });
  assert.equal(flat.fromSound, false);
  assert.equal(flat.cues[0].start, 5000);
});

test('steady sound such as music is not taken for talking when timing a script', () => {
  const kept = M.speechRuns(SOUND.frames, 120, SOUND.energy), all = M.speechRuns(SOUND.frames, 120);
  const music = all.filter(r => !kept.some(k => k.s === r.s));
  assert.equal(music.length, 1);
  assert.ok(music[0].s > 78000 && music[0].e < 92000, 'the music sting before the kettle scene');
});

test('rolling automatic captions become whole lines', () => {
  const auto = read('awkward', 'auto-captions.youtube.vtt');
  assert.ok(M.isRolling(auto.cues));
  assert.ok(!M.isRolling(read('Low.Tide.2026.en.srt').cues));
  const lines = M.unroll(auto.cues, 'social');
  assert.deepEqual(lines.map(c => c.text), ['we are closed', 'the sign says the last ferry', 'goes at ten']);
  assert.deepEqual(lines.map(c => c.start), [1040, 3280, 6110]);
  for (let i = 1; i < lines.length; i++) assert.ok(lines[i].start > lines[i - 1].end);
});

test('drift is not claimed from a file shorter than a minute', () => {
  const short = read('Low.Tide.2026.cs.srt').cues.slice(0, 8);
  const r = M.findSync(short, SOUND);
  assert.equal(r.a, 1);
  assert.equal(r.tried.length, 1);
});

test('two languages are lined up, paired and written as one', () => {
  const en = read('Low.Tide.2026.en.srt').cues, cs = read('Low.Tide.2026.cs.srt').cues;
  const prep = M.prepareDual(en, cs);
  assert.match(prep.note, /25 frames-a-second/);
  assert.equal(prep.a.length, 46); assert.equal(prep.b.length, 46);
  const pc = M.pairCues(prep.a, prep.b);
  assert.deepEqual([pc.both, pc.onlyA, pc.onlyB], [46, 0, 0]);
  pc.pairs.forEach((p, i) => assert.deepEqual([p.a, p.b], [[i], [i]]));
  const srt = M.writeSubtitles(M.dualCues(prep.a, prep.b, pc, {}), 'srt', {});
  assert.ok(srt.includes('We\u2019re closed.\n<i>M\u00e1me zav\u0159eno.</i>'));
  const top = M.dualCues(prep.a, prep.b, pc, { layout: 'top' });
  assert.equal(top.length, 92); assert.equal(top.filter(c => c.pos === 'top').length, 46);
  const ass = M.writeDualASS(prep.a, prep.b, pc, { layout: 'top' });
  assert.equal(M.parseASS(ass).cues.length, 92);
  assert.ok(/Style: Second,Arial,52,.*,8,80,80,50,1/.test(ass));
  const sheet = M.studySheet(prep.a, prep.b, pc, { names: ['English', 'Czech'], title: 'Low Tide' });
  assert.ok(sheet.includes('<td>We\u2019re closed.</td><td>M\u00e1me zav\u0159eno.</td>'));
  assert.ok(!/<script|src=|href=/.test(sheet));
  assert.match(M.pairsCSV(prep.a, prep.b, pc, ['English', 'Czech']), /^number,start,end,English,Czech\n1,/);
  // a missing line shows as a line of its own
  const fewer = M.pairCues(prep.a, prep.b.filter((c, i) => i !== 10));
  assert.deepEqual([fewer.both, fewer.onlyA, fewer.onlyB], [45, 1, 0]);
  // subtitles for another cut are lined up in parts before pairing
  const cut = M.prepareDual(cs, read('Low.Tide.2026.directors-cut.en.srt').cues);
  assert.match(cut.note, /in 2 parts/);
  assert.equal(M.pairCues(cut.a, cut.b).both, 46);
});

test('found in the audit: odd files stay quick and readable', () => {
  // a wall of text is re-broken in milliseconds, not hours
  let t = Date.now();
  const r = M.reflow('word '.repeat(20000), 47, 3);
  assert.ok(Date.now() - t < 1000);
  assert.equal(r.fits, false);
  t = Date.now();
  assert.ok(M.splitCue({ start: 0, end: 1000, text: 'word '.repeat(20000) }, 83));
  assert.ok(Date.now() - t < 1000);
  // a line left on screen for 50 hours does not swamp the sync
  const cues = read('Low.Tide.2026.en.srt').cues.slice(0, 20);
  cues[4] = Object.assign({}, cues[4], { end: 180000000 });
  t = Date.now();
  const s = M.findSync(cues, SOUND);
  assert.ok(Date.now() - t < 1500, 'sync took ' + (Date.now() - t) + ' ms');
  assert.ok(Math.abs(s.b + 2400) <= 120, "offset " + s.b);
  // a one-line lyrics file and times past 99 hours read back
  assert.equal(M.readSubtitleBytes(M.encodeUtf8('[00:01.00]Only line\n'), 'one.lrc').cues.length, 1);
  const longSbv = M.writeSubtitles([{ start: 360000000, end: 360002000, text: 'late' }], 'sbv', {});
  assert.equal(M.readSubtitleBytes(M.encodeUtf8(longSbv), 'x.sbv').cues[0].start, 360000000);
});

test('two lines heard by ear set offset and speed', () => {
  const tp = M.twoPoint({ was: 10000, now: 12000 }, { was: 110000, now: 116280 });
  assert.ok(Math.abs(tp.a - 1.0428) < 1e-4);
  assert.equal(Math.round(tp.a * 10000 + tp.b), 12000);
  assert.equal(M.twoPoint({ was: 5, now: 1 }, { was: 5, now: 2 }), null);
  assert.equal(M.describeRatio(M.fpsRatio(25, 23.976)).from, 25);
  assert.equal(M.describeRatio(1.013), null);
});

test('WAV files are read in 16-bit and resampled to 8 kHz', () => {
  const w = M.readWav(bytesOf('Low.Tide.2026.wav'));
  assert.equal(w.sampleRate, 8000);
  assert.equal(w.channels, 1);
  const up = new Float64Array(44100); for (let i = 0; i < up.length; i++) up[i] = Math.sin(i / 10);
  assert.equal(M.downsampleTo8k(up, 44100).length, 8000);
  assert.equal(M.readWav(M.encodeUtf8('not a wav')), null);
});

test('file names follow the film so players pick them up', () => {
  assert.equal(M.outputName('Low.Tide.2026.cs.srt', 'srt', { lang: 'cs' }), 'Low.Tide.2026.cs.srt');
  assert.equal(M.outputName('Low.Tide.2026.cs.srt', 'vtt', { lang: 'cs', videoName: 'Low Tide (2026).mp4' }), 'Low Tide (2026).cs.vtt');
  assert.equal(M.outputName('episode.srt', 'ass', {}), 'episode.ass');
  assert.equal(M.outputName('subs.en.forced.srt', 'srt', { lang: 'en' }), 'subs.en.srt');
  assert.equal(M.outputName('Mad.Max.srt', 'srt', { lang: 'en' }), 'Mad.Max.en.srt');
  assert.equal(M.outputName('Star.Wars.Episode.IV.pt-BR.srt', 'srt', { lang: 'pt' }), 'Star.Wars.Episode.IV.pt.srt');
});

test('fixes found by porting the model to Python stay fixed', () => {
  assert.equal(M.parseTTML('<tt xmlns="http://www.w3.org/ns/ttml"><body><div><p begin="1s" end="2s">Tom &amp; Jerry</p></div></body></tt>').cues[0].text, 'Tom & Jerry');
  assert.equal(M.parseSRT('1\n00:00:01,000 --> 00:00:02,000\n&constructor; &amp;\n').cues[0].text, '&constructor; &');
  // a 32-bit float WAV in the extensible layout is read as float, not noise
  const n = 8, buf = Buffer.alloc(68 + n * 4);
  buf.write('RIFF', 0); buf.writeUInt32LE(60 + n * 4, 4); buf.write('WAVE', 8); buf.write('fmt ', 12); buf.writeUInt32LE(40, 16);
  buf.writeUInt16LE(0xFFFE, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(8000, 24); buf.writeUInt32LE(32000, 28); buf.writeUInt16LE(4, 32); buf.writeUInt16LE(32, 34);
  buf.writeUInt16LE(22, 36); buf.writeUInt16LE(32, 38); buf.writeUInt32LE(4, 40); buf.writeUInt16LE(3, 44); buf.write('data', 60); buf.writeUInt32LE(n * 4, 64);
  for (let i = 0; i < n; i++) buf.writeFloatLE(i / 10, 68 + i * 4);
  const w = M.readWav(new Uint8Array(buf));
  assert.ok(Math.abs(w.samples[5] - 0.5) < 1e-6);
  // too little sound to compare against: no claim of a clear match
  const short = M.speechActivity(new Float64Array(8000 * 1.5).map((_, i) => (Math.floor(i / 2000) % 2) * Math.sin(i)), 8000);
  const r = M.findSync([{ start: 0, end: 500, text: 'a' }, { start: 1000, end: 1400, text: 'b' }], short);
  assert.notEqual(r.confidence, 'high');
});

test('a project file saves and reopens every file', () => {
  const en = read('Low.Tide.2026.en.srt');
  const f = Object.assign({}, en, { original: en.cues, history: [] });
  const txt = M.projectFile({ files: [f], settings: { preset: 'tv' } });
  const back = M.readProject(txt);
  assert.ok(back.ok);
  assert.equal(back.files[0].cues.length, 47);
  assert.equal(back.settings.preset, 'tv');
  assert.equal(M.readProject('{"app":"Something else"}').ok, false);
  assert.equal(M.readProject('not json').ok, false);
});

test('the hero on the page matches what the model computes', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  const en = read('Low.Tide.2026.en.srt');
  const r = M.findSync(en.cues, SOUND);
  const late = -(r.b + (r.a - 1) * en.cues[0].start);
  assert.ok(html.includes('<strong id="heroValue">' + (Math.round(late / 100) / 10).toFixed(1) + '</strong>'));
  assert.ok(html.includes('<span id="heroWord">seconds late</span>'));
});

test('the page makes no outside requests and has no em dashes', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
  assert.ok(!/<script[^>]+src=/i.test(html));
  assert.ok(!/<link[^>]+href="http/i.test(html));
  assert.ok(!/url\(\s*['"]?http/i.test(html));
  assert.ok(!html.includes('\u2014'));
});
