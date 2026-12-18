#!/usr/bin/env node
// Writes every sample file in samples/ from a fixed seed, using the app's own
// model so the files match what the page loads. Run: node tools/make_samples.js
// Everything here is invented: the film "Low Tide", its dialogue, the
// committee meeting and the names in it.
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { loadModel } = require('../tests/load_model');

const M = loadModel();
const ROOT = path.join(__dirname, '..', 'samples');
const AWK = path.join(ROOT, 'awkward');
fs.mkdirSync(AWK, { recursive: true });

function put(dir, name, data) {
  fs.writeFileSync(path.join(dir, name), data);
  console.log('wrote', path.relative(path.join(__dirname, '..'), path.join(dir, name)), (data.length / 1024).toFixed(1) + ' KB');
}

// ------------------------------------------------------------- the sample film
const s = M.sampleFiles(7);
put(ROOT, s.english.name, Buffer.from(M.encodeUtf8(s.english.text)));
put(ROOT, s.czech.name, Buffer.from(M.encodeText(s.czech.text, 'windows-1250')));
put(ROOT, s.cut.name, Buffer.from(M.encodeUtf8(s.cut.text)));
const audio = M.sampleAudio(7);
put(ROOT, s.sound.name, Buffer.from(M.writeWav(audio.pcm, audio.sampleRate)));
const NAMES = { M: 'Mara', T: 'Tomas', R: 'Radio' };
put(ROOT, 'Low.Tide.2026.script.txt', Buffer.from(M.sampleTimeline(7).lines.filter(l => l.who !== 'H').map(l => NAMES[l.who] + ': ' + M.plain(l.en).replace(/\n/g, ' ')).join('\n') + '\n'));
put(ROOT, 'template.csv', Buffer.from('start,end,speaker,text\n00:00:01.000,00:00:03.500,,"First line, as it should appear"\n00:00:04.000,00:00:06.200,Sam,"A second line\\non two lines"\n'));

// ------------------------------------------------------------- awkward files
const tl = M.sampleTimeline(7);
const L = tl.lines;

// 1. A meeting recording's captions as Teams saves them: UTF-16 with a byte
//    order mark, speaker voice tags and cue ids.
const teams = ['WEBVTT', ''];
[['Priya Shah', 'Okay, shall we start with the budget?'], ['Tom Okafor', 'Yes. We spent four hundred and twelve pounds on the careers night.'],
  ['Priya Shah', 'Against a budget of?'], ['Tom Okafor', 'Three fifty. The room hire went up & nobody told us.'],
  ['Mei Lin', 'I can ask the union whether they will cover the difference.'], ['Priya Shah', 'Please do. Next item: the spring case competition.'],
  ['Mei Lin', 'Twelve teams have signed up so far, and we have three judges.'], ['Tom Okafor', 'We need at least four judges for two rounds.']].forEach((r, i) => {
  const st = 1230 + i * 4100, en = st + 3600;
  teams.push('6d1c' + (1000 + i) + '-a7f2-4c1e-9b0e-' + (200000 + i) + '/' + (i + 11) + '-0', M.fmtTime(st, 'vtt') + ' --> ' + M.fmtTime(en, 'vtt'), '<v ' + r[0] + '>' + r[1].replace(/&/g, '&amp;') + '</v>', '');
});
const teamsText = teams.join('\r\n');
const teamsBytes = Buffer.alloc(2 + teamsText.length * 2);
teamsBytes[0] = 0xFF; teamsBytes[1] = 0xFE;
for (let i = 0; i < teamsText.length; i++) teamsBytes.writeUInt16LE(teamsText.charCodeAt(i), 2 + i * 2);
put(AWK, 'committee-meeting.teams.vtt', teamsBytes);

// 2. Automatic captions as a downloader saves them: word timings in tags and
//    each caption repeating the line before.
const auto = ['WEBVTT', 'Kind: captions', 'Language: en', '',
  '00:00:01.040 --> 00:00:03.270 align:start position:0%', 'we<00:00:01.360><c> are</c><00:00:01.680><c> closed</c>', '',
  '00:00:03.270 --> 00:00:03.280 align:start position:0%', 'we are closed', '',
  '00:00:03.280 --> 00:00:06.110 align:start position:0%', 'we are closed', 'the<00:00:03.600><c> sign</c><00:00:03.900><c> says</c><00:00:04.200><c> the</c><00:00:04.500><c> last</c><00:00:04.800><c> ferry</c>', '',
  '00:00:06.110 --> 00:00:08.400 align:start position:0%', 'the sign says the last ferry', 'goes<00:00:06.500><c> at</c><00:00:06.900><c> ten</c>', ''];
put(AWK, 'auto-captions.youtube.vtt', Buffer.from(auto.join('\n')));

// 3. An ASS script with two styles, a sign placed on screen, a drawing, a
//    commented-out line and events out of time order.
const ass = ['[Script Info]', '; written by hand for the On cue samples', 'Title: Low Tide', 'ScriptType: v4.00+', 'PlayResX: 1920', 'PlayResY: 1080', '',
  '[V4+ Styles]', 'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
  'Style: Default,Arial,64,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,80,80,60,1',
  'Style: Radio,Arial,58,&H0000FFFF,&H000000FF,&H00000000,&H80000000,0,1,0,0,100,100,0,0,1,3,1,8,80,80,60,1', '',
  '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text',
  'Dialogue: 0,' + M.fmtTime(L[0].start + 2400, 'ass') + ',' + M.fmtTime(L[0].end + 2400, 'ass') + ',Default,Mara,0,0,0,,' + 'We\u2019re closed.',
  'Dialogue: 0,' + M.fmtTime(L[2].start + 2400, 'ass') + ',' + M.fmtTime(L[2].end + 2400, 'ass') + ',Default,Mara,0,0,0,,The sign is {\\i1}very{\\i0} optimistic.',
  'Dialogue: 0,' + M.fmtTime(L[1].start + 2400, 'ass') + ',' + M.fmtTime(L[1].end + 2400, 'ass') + ',Default,Tomas,0,0,0,,The sign says the last ferry\\Ngoes at ten.',
  'Comment: 0,' + M.fmtTime(L[3].start + 2400, 'ass') + ',' + M.fmtTime(L[3].end + 2400, 'ass') + ',Default,,0,0,0,,check this line against the script',
  'Dialogue: 0,' + M.fmtTime(L[3].start + 2400, 'ass') + ',' + M.fmtTime(L[3].end + 2400, 'ass') + ',Default,Tomas,0,0,0,,So it\u2019s gone?',
  'Dialogue: 1,0:00:02.00,0:00:05.00,Default,,0,0,0,,{\\pos(960,200)\\fs90}HARBOUR OFFICE',
  'Dialogue: 2,0:00:02.00,0:00:05.00,Default,,0,0,0,,{\\p1}m 0 0 l 100 0 100 100 0 100{\\p0}',
  'Dialogue: 0,' + M.fmtTime(L[14].start + 2400, 'ass') + ',' + M.fmtTime(L[14].end + 2400, 'ass') + ',Radio,,0,0,0,,{\\an8}Coastguard to all vessels,\\Nfog expected after midnight.'];
put(AWK, 'low-tide.styled.ass', Buffer.from(ass.join('\n') + '\n'));

// 4. MicroDVD counts frames; this one says it was made at 25 frames a second.
const mdvd = ['{1}{1}25'].concat(L.slice(0, 6).map(l => '{' + Math.round(l.start / 40) + '}{' + Math.round(l.end / 40) + '}' + l.en.replace(/\n/g, '|').replace(/<\/?i>/g, '')));
mdvd.push('{' + Math.round(L[14].start / 40) + '}{' + Math.round(L[14].end / 40) + '}{y:i}Coastguard to all vessels,|{y:i}fog expected after midnight.');
put(AWK, 'low-tide.microdvd.sub', Buffer.from(mdvd.join('\r\n') + '\r\n'));

// 5. SubViewer 2, with its header block and [br] line breaks.
const sv = ['[INFORMATION]', '[TITLE]Low Tide', '[AUTHOR]', '[SOURCE]', '[PRG]', '[FILEPATH]', '[DELAY]0', '[CD TRACK]0', '[COMMENT]', '[END INFORMATION]', '[SUBTITLE]', '[COLF]&HFFFFFF,[STYLE]bd,[SIZE]18,[FONT]Arial'];
L.slice(0, 5).forEach(l => { sv.push(M.fmtTime(l.start, 'sub2') + ',' + M.fmtTime(l.end, 'sub2'), M.plain(l.en).replace(/\n/g, '[br]'), ''); });
put(AWK, 'low-tide.subviewer.sub', Buffer.from(sv.join('\r\n')));

// 6. Timed Text in ticks, as streaming portals deliver it, with a style for
//    italics and a region at the top of the picture.
const ticks = ms => Math.round(ms * 10000) + 't';
const dfxp = ['<?xml version="1.0" encoding="utf-8"?>',
  '<tt xmlns="http://www.w3.org/ns/ttml" xmlns:tts="http://www.w3.org/ns/ttml#styling" xmlns:ttp="http://www.w3.org/ns/ttml#parameter" ttp:tickRate="10000000" ttp:timeBase="media" xml:lang="en">',
  '<head><styling><style xml:id="s1" tts:fontStyle="italic"/></styling><layout><region xml:id="topRegion" tts:origin="10% 5%" tts:extent="80% 20%" tts:displayAlign="before"/><region xml:id="bottomRegion" tts:origin="10% 75%" tts:extent="80% 20%" tts:displayAlign="after"/></layout></head>',
  '<body><div>'];
L.slice(0, 6).forEach(l => dfxp.push('<p begin="' + ticks(l.start) + '" end="' + ticks(l.end) + '" region="bottomRegion">' + M.plain(l.en).replace(/&/g, '&amp;').replace(/\n/g, '<br/>') + '</p>'));
dfxp.push('<p begin="' + ticks(L[14].start) + '" end="' + ticks(L[14].end) + '" region="topRegion"><span style="s1">Coastguard to all vessels,<br/>fog expected after midnight.</span></p>');
dfxp.push('</div></body></tt>');
put(AWK, 'low-tide.streaming.dfxp', Buffer.from(dfxp.join('\n')));

// 7. SAMI holding two languages; the reader takes the first.
const smi = ['<SAMI>', '<HEAD><TITLE>Low Tide</TITLE><STYLE TYPE="text/css"><!--', '.ENCC { Name: English; lang: en-GB; }', '.CSCC { Name: Czech; lang: cs-CZ; }', '--></STYLE></HEAD>', '<BODY>'];
L.slice(0, 4).forEach(l => {
  smi.push('<SYNC Start=' + l.start + '><P Class=ENCC>' + M.plain(l.en).replace(/\n/g, '<br>'));
  smi.push('<SYNC Start=' + l.start + '><P Class=CSCC>' + M.plain(l.cs).replace(/\n/g, '<br>'));
  smi.push('<SYNC Start=' + l.end + '><P Class=ENCC>&nbsp;');
});
smi.push('</BODY>', '</SAMI>');
put(AWK, 'low-tide.two-languages.smi', Buffer.from(smi.join('\r\n')));

// 8. Lyrics with an offset tag and one line sung twice.
put(AWK, 'sea-shanty.lrc', Buffer.from(['[ti:Low Tide shanty]', '[ar:Nobody in particular]', '[offset:+250]', '[00:01.00]The tide goes out, the tide comes in', '[00:05.20][00:21.20]And the ferry waits for no one', '[00:09.40]The sign says ten, the sign is wrong', '[00:13.60]So put the kettle on', '[00:17.00]'].join('\n') + '\n'));

// 9. Czech that was saved as UTF-8, read back as Windows-1252 by some tool
//    and saved again: "Máme" has become "MÃ¡me".
const garbleLine = t => Array.from(Buffer.from(t, 'utf8')).map(b => b < 128 ? String.fromCharCode(b) : M.CODEPAGES['windows-1252'][b - 128]).join('');
const garbled = L.slice(0, 6).map((l, i) => (i + 1) + '\n' + M.fmtTime(l.start, 'srt') + ' --> ' + M.fmtTime(l.end, 'srt') + '\n' + garbleLine(l.cs)).join('\n\n') + '\n';
put(AWK, 'garbled-twice.cs.srt', Buffer.from(M.encodeUtf8(garbled)));

// 10. A download page saved with a subtitle name.
put(AWK, 'not-really-subtitles.srt', Buffer.from('<!DOCTYPE html>\n<html><head><title>Download</title></head><body><h1>Your download will start shortly</h1><p>Please wait 30 seconds.</p></body></html>\n'));

// 11. Nothing at all.
put(AWK, 'empty.srt', Buffer.alloc(0));

// 12. A zip from a subtitle site: deflated files, a readme and macOS clutter.
function deflateZip(entries) {
  const parts = [], central = []; let off = 0;
  entries.forEach(e => {
    const name = Buffer.from(e.name, 'utf8'), raw = Buffer.from(e.data), comp = zlib.deflateRawSync(raw), crc = M.crc32(new Uint8Array(raw));
    const h = Buffer.alloc(30); h.writeUInt32LE(0x04034b50, 0); h.writeUInt16LE(20, 4); h.writeUInt16LE(0x0800, 6); h.writeUInt16LE(8, 8); h.writeUInt32LE(crc, 14); h.writeUInt32LE(comp.length, 18); h.writeUInt32LE(raw.length, 22); h.writeUInt16LE(name.length, 26);
    parts.push(h, name, comp);
    const c = Buffer.alloc(46); c.writeUInt32LE(0x02014b50, 0); c.writeUInt16LE(20, 4); c.writeUInt16LE(20, 6); c.writeUInt16LE(0x0800, 8); c.writeUInt16LE(8, 10); c.writeUInt32LE(crc, 16); c.writeUInt32LE(comp.length, 20); c.writeUInt32LE(raw.length, 24); c.writeUInt16LE(name.length, 28); c.writeUInt32LE(off, 42);
    central.push(c, name); off += 30 + name.length + comp.length;
  });
  const cd = Buffer.concat(central), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(entries.length, 8); end.writeUInt16LE(entries.length, 10); end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(off, 16);
  return Buffer.concat(parts.concat([cd, end]));
}
put(AWK, 'subtitles-pack.zip', deflateZip([
  { name: 'Low.Tide.2026.en.srt', data: M.encodeUtf8(s.english.text) },
  { name: 'Low.Tide.2026.cs.srt', data: M.encodeText(s.czech.text, 'windows-1250') },
  { name: 'readme.nfo', data: Buffer.from('Enjoy the film.\r\n') },
  { name: '__MACOSX/._Low.Tide.2026.en.srt', data: Buffer.from([0, 5, 22, 7]) }
]));

// 13. EBU STL, the broadcast exchange format: binary, timecodes from
//     10:00:00:00, italics codes and accents written before their letter.
function stl() {
  const gsi = Buffer.alloc(1024, 0x20);
  gsi.write('850', 0, 'latin1'); gsi.write('STL25.01', 3, 'latin1'); gsi.write('1', 11, 'latin1'); gsi.write('00', 12, 'latin1'); gsi.write('09', 14, 'latin1');
  gsi.write('Low Tide', 16, 'latin1');
  const rows = [
    [L[0].start, L[0].end, Buffer.from('We\'re closed.', 'latin1')],
    [L[1].start, L[1].end, Buffer.concat([Buffer.from('The sign says the last ferry', 'latin1'), Buffer.from([0x8A, 0x8A]), Buffer.from('goes at ten.', 'latin1')])],
    [L[2].start, L[2].end, Buffer.concat([Buffer.from('The sign is very optimistic. Caf', 'latin1'), Buffer.from([0xC2]), Buffer.from('e?', 'latin1')])],
    [L[14].start, L[14].end, Buffer.concat([Buffer.from([0x80]), Buffer.from('Coastguard to all vessels,', 'latin1'), Buffer.from([0x81, 0x8A, 0x8A, 0x80]), Buffer.from('fog expected after midnight.', 'latin1'), Buffer.from([0x81])])]
  ];
  const tti = rows.map((r, i) => {
    const b = Buffer.alloc(128, 0x8F);
    b[0] = 0; b.writeUInt16LE(i + 1, 1); b[3] = 0xFF; b[4] = 0;
    const tc = (ms, at) => { const t = ms + 36000000; b[at] = Math.floor(t / 3600000); b[at + 1] = Math.floor(t / 60000) % 60; b[at + 2] = Math.floor(t / 1000) % 60; b[at + 3] = Math.round((t % 1000) / 40); };
    tc(r[0], 5); tc(r[1], 9);
    b[13] = 20; b[14] = 2; b[15] = 0;
    r[2].copy(b, 16, 0, Math.min(r[2].length, 112));
    return b;
  });
  gsi.write(String(rows.length).padStart(5, '0'), 238, 'latin1');
  return Buffer.concat([gsi].concat(tti));
}
put(AWK, 'broadcast.stl', stl());

// 14. A spreadsheet of lines: byte order mark, frame timecodes at 25 frames a
//     second, a blank row, commas inside quoted text, a speaker column.
const tc25 = ms => { const f = Math.round(ms / 40); const fr = f % 25, sec = Math.floor(f / 25); return [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, sec % 60, fr].map(n => String(n).padStart(2, '0')).join(':'); };
const csvRows = ['Speaker,Start,End,Text'];
L.slice(0, 8).forEach((l, i) => { csvRows.push((l.who === 'M' ? 'Mara' : l.who === 'T' ? 'Tomas' : '') + ',' + tc25(l.start) + ',' + tc25(l.end) + ',"' + M.plain(l.en).replace(/\n/g, ' ').replace(/"/g, '""') + '"'); if (i === 3) csvRows.push(',,,'); });
put(AWK, 'script-timings.csv', Buffer.concat([Buffer.from([0xEF, 0xBB, 0xBF]), Buffer.from(csvRows.join('\r\n') + '\r\n')]));

// 15. A transcript copied from a video page: a time on one line, words on the next.
put(AWK, 'copied-transcript.txt', Buffer.from(L.slice(0, 8).map(l => M.fmtTime(l.start, 'clock') + '\n' + M.plain(l.en).replace(/\n/g, ' ')).join('\n') + '\n'));

// 16. DVD picture subtitles: refused with the reason.
put(AWK, 'dvd-pictures.sub', Buffer.concat([Buffer.from([0x00, 0x00, 0x01, 0xBA]), Buffer.alloc(60, 0x44)]));

// 17. Cut short in the middle of a line.
const full = M.writeSubtitles(M.sampleEnglishCues(7).slice(0, 6), 'srt', {});
put(AWK, 'cut-short.srt', Buffer.from(full.slice(0, full.lastIndexOf('-->') + 8)));
