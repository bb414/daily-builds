#!/usr/bin/env node
// Writes, as JSON on stdout, what the browser app's model makes of every
// sample file and of a set of small made-up inputs, so that
// tests/test_agreement.py can check the Python port gives the same results.
// Inputs that are not sample files travel in the JSON (as base64), so both
// versions read exactly the same bytes. Run: node tests/dump_model.js
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const { loadModel } = require('./load_model');

const M = loadModel();
const SAMPLES = path.join(__dirname, '..', 'samples');
const b64 = bytes => Buffer.from(bytes).toString('base64');
const utf8 = s => M.encodeUtf8(s);
const latin = s => new Uint8Array(Buffer.from(s, 'latin1'));

// ------------------------------------------------------------ one subtitle file, every way

function analyse(bytes, name, opts) {
  const res = M.readSubtitleBytes(bytes, name, opts);
  const out = { read: res };
  if (!res.ok) return out;
  const lang = res.lang.code;
  out.checks = {};
  Object.keys(M.PRESETS).forEach(p => { out.checks[p] = M.checkCues(res.cues, p, { lang }); });
  out.checks.late = M.checkCues(res.cues, 'streaming', { lang, mediaEnd: 20000 });
  out.checks.anyLang = M.checkCues(res.cues, 'tv', {});
  out.fixes = {
    defaults: M.fixCues(res.cues, 'streaming', M.FIX_DEFAULTS, lang),
    split: M.fixCues(res.cues, 'streaming', Object.assign({}, M.FIX_DEFAULTS, { split: true }), lang),
    tv: M.fixCues(res.cues, 'tv', Object.assign({}, M.FIX_DEFAULTS, { removeHI: true, removeAds: false, split: true }), lang),
    social: M.fixCues(res.cues, 'social', { split: true, removeHI: true, dedupe: false }, ''),
    nothing: M.fixCues(res.cues, 'relaxed', { removeAds: false, ocr: false, reflow: false, overlaps: false, gaps: false, extend: false, dedupe: false, removeEmpty: false }, lang)
  };
  const title = name.replace(/\.[^.]+$/, '');
  const fps = res.meta && res.meta.fps ? res.meta.fps : 23.976;
  out.writes = {}; out.writesPlain = {}; out.writesFixed = {};
  Object.keys(M.OUTPUTS).forEach(fmt => {
    const meta = res.format === fmt || (res.format === 'ssa' && fmt === 'ass') ? res.meta : (fmt === 'ass' ? null : res.meta);
    out.writes[fmt] = M.writeSubtitles(res.cues, fmt, { lang, fps, title }, meta);
    out.writesPlain[fmt] = M.writeSubtitles(res.cues, fmt, { speakers: true, stamps: true, crlf: true, cleanSettings: true, dropSpeakerTags: true }, res.meta);
    out.writesFixed[fmt] = M.writeSubtitles(out.fixes.split.cues, fmt, { lang, fps: 25, title }, meta);
  });
  out.names = {};
  Object.keys(M.OUTPUTS).forEach(fmt => { out.names[fmt] = M.outputName(name, fmt, { lang }); });
  out.names.video = M.outputName(name, 'srt', { lang, videoName: 'Low Tide (2026).mkv' });
  out.names.tagged = M.outputName(name, 'vtt', { lang, tag: 'synced' });
  out.names.bare = M.outputName(name, 'ass');
  out.encoded = {};
  Object.keys(M.ENCODING_LABELS).forEach(enc => {
    out.encoded[enc] = { bytes: b64(M.encodeText(out.writes.srt, enc)), unencodable: M.unencodable(out.writes.srt, enc) };
  });
  out.moved = M.applyLinear(res.cues, M.fpsRatio(25, 23.976), -1234.5, 1, 3);
  out.project = M.projectFile({ files: [Object.assign({}, res, { original: res.cues, history: [] })], settings: { preset: 'tv' }, saved: '2026-12-18' });
  out.reopened = M.readProject(out.project);
  return out;
}

function analyseZip(bytes) {
  const z = M.readZip(bytes);
  const out = { zip: { ok: z.ok, why: z.why }, members: {} };
  if (!z.ok) return out;
  out.zip.entries = z.entries.map(e => ({ name: e.name, method: e.method, size: e.size, encrypted: e.encrypted, error: e.error, data: e.data ? b64(e.data) : undefined }));
  z.entries.forEach(e => {
    if (e.error || e.encrypted || (e.method !== 0 && e.method !== 8)) return;
    const data = e.method === 8 ? new Uint8Array(zlib.inflateRawSync(Buffer.from(e.data))) : e.data;
    out.members[e.name] = analyse(data, e.name.split('/').pop());
  });
  return out;
}

// ------------------------------------------------------------ the sample files

const files = {};
['', 'awkward'].forEach(dir => {
  fs.readdirSync(path.join(SAMPLES, dir)).sort().forEach(name => {
    const full = path.join(SAMPLES, dir, name);
    if (fs.statSync(full).isDirectory()) return;
    const bytes = new Uint8Array(fs.readFileSync(full));
    const key = dir ? dir + '/' + name : name;
    files[key] = analyse(bytes, name);
    if (files[key].read.zip) files[key].unzipped = analyseZip(bytes);
  });
});

// ------------------------------------------------------------ made-up files

function stl(opts) {
  const gsi = Buffer.alloc(1024, 0x20);
  gsi.write('850', 0, 'latin1'); gsi.write(opts.dfc || 'STL25.01', 3, 'latin1'); gsi.write(opts.cct || '00', 12, 'latin1');
  const blocks = opts.rows.map((r, i) => {
    const b = Buffer.alloc(128, 0x8F);
    b[0] = 0; b.writeUInt16LE(i + 1, 1); b[3] = r.ebn === undefined ? 0xFF : r.ebn; b[4] = 0;
    [[r.start, 5], [r.end, 9]].forEach(([tc, at]) => { b[at] = tc[0]; b[at + 1] = tc[1]; b[at + 2] = tc[2]; b[at + 3] = tc[3]; });
    b[13] = r.vp === undefined ? 20 : r.vp; b[14] = 2; b[15] = r.comment ? 1 : 0;
    Buffer.from(r.text).copy(b, 16, 0, Math.min(r.text.length, 112));
    return b;
  });
  return new Uint8Array(Buffer.concat([gsi].concat(blocks)));
}

function wav(opts) {
  const ch = opts.ch, bits = opts.bits, n = opts.samples.length / ch, bps = bits / 8;
  const data = Buffer.alloc(n * ch * bps);
  opts.samples.forEach((v, i) => {
    const o = i * bps;
    if (opts.tag === 3) data.writeFloatLE(v, o);
    else if (bits === 8) data[o] = Math.round(v * 127 + 128);
    else if (bits === 16) data.writeInt16LE(Math.round(v * 32767), o);
    else if (bits === 24) data.writeIntLE(Math.round(v * 8388607), o, 3);
    else data.writeInt32LE(Math.round(v * 2147483647), o);
  });
  const fmt = Buffer.alloc(24);
  fmt.write('fmt ', 0, 'latin1'); fmt.writeUInt32LE(16, 4); fmt.writeUInt16LE(opts.tag || 1, 8); fmt.writeUInt16LE(ch, 10);
  fmt.writeUInt32LE(opts.rate, 12); fmt.writeUInt32LE(opts.rate * ch * bps, 16); fmt.writeUInt16LE(ch * bps, 20); fmt.writeUInt16LE(bits, 22);
  const extra = opts.list ? Buffer.concat([Buffer.from('LIST', 'latin1'), Buffer.from([3, 0, 0, 0, 1, 2, 3, 0])]) : Buffer.alloc(0);
  const dh = Buffer.alloc(8); dh.write('data', 0, 'latin1'); dh.writeUInt32LE(opts.claim || data.length, 4);
  const body = Buffer.concat([Buffer.from('WAVE', 'latin1'), extra, fmt, dh, data]);
  const head = Buffer.alloc(8); head.write('RIFF', 0, 'latin1'); head.writeUInt32LE(body.length, 4);
  return new Uint8Array(Buffer.concat([head, body]));
}

const wave = (n, f, rate) => Array.from({ length: n }, (_, i) => Math.round(Math.sin(i * f / rate * 2 * Math.PI) * 1000) / 1000);
const CRLF = s => s.replace(/\n/g, '\r\n');

const cases = [
  ['tricky.srt', utf8('1\n00:00:01,0 --> 00:00:02,5\n{\\an8}<i>Top line</i>\n\n2\n0:00:03.250 --> 0:00:04.000\n1984\nwas a year\n\n3\n00:00:05,000 --> 00:00:06,000\n<b>unclosed\n')],
  ['odd.srt', utf8('\uFEFFDownloaded from somewhere\nEnjoy\n\n7\n00:00:02,000 --> 00:00:04,500 X1:100 X2:200 Y1:10 Y2:40\n<FONT COLOR="#ff0000">Red</font> and <font color=yellow>yellow</font> &amp; <weird>tag</weird>\n\n9\n00:00:01,000 --> 00:00:01,800\n{\\a6}Top by the old code\n\n10\n00:00:05.000 --> 00:00:09,250\nLine one\n\nline two after a blank\n\n11\n-00:00:01,000 --> 00:00:00,500\nBefore zero\n\n12\n00:00:10,000 --> 00:00:09,000\nBackwards\n\n13\n00:00:12,000 --> 00:0\n\n14\n00:00:13,000 --> 00:00:15,000\n&constructor; and &#x263A; &#9731; &hellip; &nosuch;\n\n15\n00:00:15,500 --> 00:00:16,000\n<i><b>nested</i> close\n\n16\n00:00:16,050 --> 00:00:16,400\n<i></i>\n\n00:20,000 --> 00:22,500\nShort times\n')],
  ['slips.srt', utf8('1\n00:00:01,000 --> 00:00:03,000\nl\'m sure he wiII come. AII of us.\n\n2\n00:00:03,010 --> 00:00:05,000\nWel I, l think | was there. lt is.\n\n3\n00:00:04,500 --> 00:00:06,000\n[DOOR SLAMS]\nMARA: (SIGHS) Fine.\n\n4\n00:00:06,020 --> 00:00:08,000\n- Are you coming?\n- In a minute, I said in a minute!\n\n5\n00:00:08,100 --> 00:00:08,900\n\u266a la la la \u266a\n\n6\n00:00:09,000 --> 00:00:09,500\n\u266a la la la \u266a\n\n7\n00:00:12,000 --> 00:00:16,000\nThis line is far too long to fit on one line of a television screen, surely.\n\n8\n00:00:16,050 --> 00:00:20,100\nForty one characters spread over four sec\n\n9\n00:00:21,000 --> 00:00:31,000\nSubtitles by Somebody, see www.example.com for more of the same and better.\n\n10\n00:00:31,000 --> 00:00:33,000\n(laughs) (in french) (on phone) (door opens) (phone rings) (indistinct chatter)\n\n11\n00:00:33,000 --> 00:00:35,000\n<i>- One</i>\n<i>- Two</i>\n\n12\n00:00:35,000 --> 00:00:37,000\n-\n')],
  ['emoji.srt', utf8('1\n00:00:01,000 --> 00:00:02,000\n\ud83d\ude00 Smile, \ud83d\ude00 smile, \ud83d\ude00 smile and smile again until the cows come home.\n\n2\n00:00:03,000 --> 00:00:05,000\nSee \ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00 at www.emoji.example.com right now please, thank you, bye \ud83d\ude00\n\n3\n00:00:05,500 --> 00:00:08,000\nTwo \ud83d\udc4b\ud83c\udffd words\n')],
  ['crlf.srt', utf8(CRLF('1\n00:00:01,000 --> 00:00:02,000\nWindows line ends\n\n2\n00:00:02,000 --> 00:00:03,000\nand a lone\rcarriage return\n'))],
  ['notes.vtt', utf8('WEBVTT - with a title\nKind: captions\nLanguage: en\nX-TIMESTAMP-MAP=MPEGTS:900000,LOCAL:00:00:00.000\n\nNOTE this is a note\nover two lines\n\nSTYLE\n::cue { color: yellow }\n\nREGION\nid:fred width:40%\n\nintro\n00:01.000 --> 00:02.500 line:0 align:start\n<v.loud Bob>Hello &amp; welcome</v>\n\n00:00:03.000 --> 00:00:04.000 line:10%\n<c.yellow>Yellow</c> <ruby>\u6f22<rt>kan</rt></ruby> <lang en>words</lang>\n\n3\n00:00:05.000 --> 00:00:06.000 line:-1\n<00:00:05.000><c>karaoke</c><00:00:05.500><c> words</c>\n\nnot a cue at all\n\n00:00:07.000 --> 00:0x:08.000\nbad time\n\n00:00:09.000 --> 00:00:10.000 line:50%\n<v Ann>Plain speaker</v> <b>bold</b> 2 > 1 < 3\n')],
  ['no-header.vtt', utf8('00:01.000 --> 00:02.000\nNo header here\n\n00:03.000 --> 00:04.000\nStill none\n')],
  ['styled.ssa', utf8('[Script Info]\nTitle: Old style\nScriptType: v4.00\n\n[V4 Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Default,Arial,20\n\n[Events]\nFormat: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: Marked=0,0:00:01.00,0:00:03.00,Default,Ann,0,0,0,,{\\b700}Bold{\\b0} and {\\i}open {\\u1}under{\\u0}\\Nsecond\\hline\nComment: Marked=0,0:00:02.00,0:00:03.00,Default,,0,0,0,,hidden\nDialogue: Marked=0,0:00:04.00,0:00:05.00,Default\nDialogue: Marked=0,0:00:x4.00,0:00:05.00,Default,,0,0,0,,bad time\nDialogue: Marked=0,0:00:06.5,0:00:07.25,Default,Bob, Smith,0,0,0,,{\\c&H0000FF&}Red, with, commas\n\n[Fonts]\nfontname: a.ttf\nAAAA\n\n[Graphics]\n\nimage.png\n')],
  ['no-format.ass', utf8('[Script Info]\n; a comment\nTitle: x\n\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\\an7}Top left\nDialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,{\\move(1,2,3,4)\\blur3\\bord2}Moving sign\nDialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,{\\p2}m 0 0 l 1 1{\\p0}\nDialogue: 0,0:00:07.00,0:00:08.00,Default,,0,0,0,,{no backslash here}Plain {\\a2}bottom\nDialogue: 0,0:00:00.50,0:00:01.50,Default,,0,0,0,,Earlier than the first\n')],
  ['times.sbv', utf8('0:00:01.000,0:00:02.500\nFirst[br]second\n\n0:00:03.000,0:00:04.000\nThird\n\n0:00:05.000,0:00:06.000\n<i>Fourth\n')],
  ['frames.sub', utf8('{24}{48}{Y:i}All italic|second\n{60}{}{y:b}Bold line|/italic by slash\n{100}{150}{C:$0000ff}{y:I}Coloured|{Y:b}{y:i}both\nnot a subtitle line\n{200}{}Last with no end\n')],
  ['header.sub', utf8('{1}{1}29.97\n{30}{60}One\n{90}{120}Two|Three\n')],
  ['frames-opts.sub', utf8('{25}{50}Twenty-five\n'), { fps: 25 }],
  ['old.sub', utf8('[INFORMATION]\n[TITLE]Old\n[AUTHOR]\n[END INFORMATION]\n[SUBTITLE]\n[DELAY]0\n00:00:01.50,00:00:03.00\nFirst[br]line\n00:00:04.00,00:00:05.00\nSecond\nthird line\n\n00:00:06.00,00:00:07.00\n')],
  ['frames.ttml', utf8('<?xml version="1.0"?>\n<!-- a comment -->\n<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttp="http://www.w3.org/ns/ttml#parameter" xmlns:tts="http://www.w3.org/ns/ttml#styling" ttp:frameRate="30" ttp:frameRateMultiplier="1000 1001">\n<head><styling><style xml:id="it" tts:fontStyle="italic"/><style xml:id="ul" tts:textDecoration="underline"/><style id="bd" tts:fontWeight="bold"/></styling>\n<layout><region xml:id="up" tts:origin="10% 10%"/><region xml:id="down" tts:origin="10% 80%" tts:displayAlign="after"/><region xml:id="before" tts:displayAlign="before"/></layout></head>\n<body><div begin="10s">\n<p begin="00:00:01:15" end="00:00:02:00.5" region="up" ttm:agent="Ann">Frames &amp; <span style="it ul">styled</span><br/>second <span tts:fontWeight="bold">bold</span></p>\n<p begin="1.5s" dur="500ms" region="before" style="bd">Duration <span style="bd">already bold</span></p>\n<p begin="2m" region="down"><![CDATA[Raw <b>cdata</b>]]></p>\n<p begin="0.001h" end="25f">Hours and frames</p>\n<p begin="00:00:04.25" end="00:00:05,5">Comma\n\t time</p>\n<p begin="x" end="y">Bad times</p>\n<p begin="9s" end="10s"/>\n<p begin="11s" end="12s">   </p>\n</div></body></tt>\n')],
  ['prefixed.xml', utf8('<tt:tt xmlns:tt="http://www.w3.org/ns/ttml" ttp:tickRate="1000"><tt:body><tt:div><tt:p begin="1000t" end="2500t">Ticks<tt:br/>two</tt:p><tt:p begin="3000t" end="4000t" tts:fontStyle="italic">Lean</tt:p></tt:div></tt:body></tt:tt>')],
  ['rootless.ttml', utf8('<tt ><body><p begin="1s" end="2s">rooted after all</p></body></tt>')],
  ['classes.smi', utf8('<SAMI><BODY>\n<sync start=1000><P Class=12>Number class first\n<SYNC Start="1500"><P Class="KRCC">Korean line<br>second\n<SYNC Start=2000><P Class=12>&nbsp;\n<SYNC Start=2500><P Class=12>Tom &amp; Jerry<BR/>again\n<SYNC Start=4000><p class=12>Last line\n</BODY></SAMI>\n')],
  ['words.lrc', utf8('[ti:Words]\n[offset:-500]\n[00:01.00]<00:01.20>Word <00:01.50>by word\n[00:02:50][00:09.5]Twice over\n[1:05.123]Odd stamp\n[00:12.00]\n[00:15.00]Last\n')],
  ['dialogue.tsv', utf8('In\tOut\tCharacter\tDialogue\n00:00:01:12\t00:00:03:00\tAnn\tHello there\n00:00:04;00\t00:00:05;12\tBob\t"Quoted\ttab"\n00:00:06:00\t\t\tNo end\n')],
  ['durations.csv', utf8('start;duration;text\n1,5;2;Semicolons and seconds\n4;1,25;"Quote ""inside"" here"\n7;;missing duration\n;;\n9;x;bad duration\n'), { format: 'csv' }],
  ['millis.csv', utf8('1000,3000,first line\n40000,42000,second line\n43000,41000,ends before\n50000,52000,"comma, inside"\n'), { format: 'csv' }],
  ['headerless.csv', utf8('0:01,0:02.5,one\\ntwo,extra\n0:03,0:04,three,more\n0:05,0:06,four,x\n')],
  ['empty-table.csv', utf8('start,end,text\n'), { format: 'csv' }],
  ['no-times.csv', utf8('name,words\nAnn,hello\n'), { format: 'csv', fps: 30 }],
  ['otter.txt', utf8('Ann Smith  0:03\nHello and welcome to the show.\nIt is good to see you.\n\nBob  1:02\nThanks for having me.\n[01:05] - Narrator: The end.\n(1:10) Back again\n')],
  ['sparse.txt', utf8('0:01\nfirst\n0:02\n\n0:04\nfourth\n')],
  ['ru.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\n\u041f\u0440\u0438\u0432\u0435\u0442, \u043a\u0430\u043a \u0434\u0435\u043b\u0430? \u042d\u0442\u043e \u044f.\n', 'windows-1251')],
  ['el.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\n\u039a\u03b1\u03bb\u03b7\u03bc\u03ad\u03c1\u03b1, \u03c4\u03b9 \u03ba\u03ac\u03bd\u03b5\u03b9\u03c2;\n', 'windows-1253')],
  ['tr.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nG\u00fcnayd\u0131n, nas\u0131ls\u0131n\u0131z? \u015eimdi \u00e7ay i\u00e7elim.\n', 'windows-1254')],
  ['lt.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nLaba diena, \u0161iandien \u017eiema, \u010dia \u0161alta.\n', 'windows-1257')],
  ['pl.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nNie wiem, co si\u0119 sta\u0142o. Ju\u017c jest p\u00f3\u017ano.\n', 'iso-8859-2')],
  ['de.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nIch wei\u00df nicht, was das ist. Sch\u00f6n und gr\u00fcn.\n', 'windows-1252')],
  ['fr.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nJe ne sais pas o\u00f9 est la for\u00eat. \u00c7a va tr\u00e8s bien.\n', 'iso-8859-15')],
  ['hu.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nNem tudom, mi t\u00f6rt\u00e9nt. \u0150 egy k\u00f6lt\u0151.\n', 'windows-1250')],
  ['junk.srt', new Uint8Array(Buffer.concat([Buffer.from('1\n00:00:01,000 --> 00:00:02,000\n'), Buffer.from([0x81, 0x8d, 0x90, 0x9d, 0x41, 0xa4, 0xa6, 0x0a])]))],
  ['utf16be.srt', new Uint8Array(Buffer.from('1\n00:00:01,000 --> 00:00:02,000\nNo marker, big end first\n', 'utf16le').swap16())],
  ['utf16le.srt', new Uint8Array(Buffer.from('1\n00:00:01,000 --> 00:00:02,000\nNo marker, little end first\n', 'utf16le'))],
  ['utf16be-bom.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nMarked big end \u017e\n', 'utf-16be')],
  ['forced-utf8.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nP\u0159\u00edli\u0161 \u017elu\u0165ou\u010dk\u00fd k\u016f\u0148\n', 'windows-1250'), { encoding: 'utf-8' }],
  ['forced-utf16.srt', M.encodeText('1\n00:00:01,000 --> 00:00:02,000\nForced\n', 'utf-16le'), { encoding: 'utf-16be' }],
  ['forced-format.txt', utf8('1\n00:00:01,000 --> 00:00:02,000\nForced to SRT\n'), { format: 'srt' }],
  ['forced-unknown.txt', utf8('whatever'), { format: 'html' }],
  ['broadcast30.stl', stl({ dfc: 'STL30.01', rows: [
    { start: [0, 0, 1, 15], end: [0, 0, 3, 0], text: latin('Top of the screen') , vp: 2 },
    { start: [0, 0, 1, 15], end: [0, 0, 3, 0], text: latin(' continued'), ebn: 0x01 },
    { start: [0, 0, 4, 0], end: [0, 0, 5, 0], text: latin('Hidden comment'), comment: true },
    { start: [0, 0, 6, 0], end: [0, 0, 7, 0], text: latin('User data'), ebn: 0xFE },
    { start: [0, 0, 8, 0], end: [0, 0, 9, 0], text: new Uint8Array([0xC8, 0x61, 0x20, 0xA9, 0x71, 0xB9, 0x20, 0xC3, 0x65, 0x20, 0xE8, 0x20, 0xFF, 0x80, 0x49, 0x8A, 0x81, 0x20, 0x20, 0x20, 0x7A]) },
    { start: [0, 0, 10, 0], end: [0, 0, 11, 0], text: latin('   ') }
  ] })],
  ['latin.stl', stl({ dfc: 'STL24.01', cct: '01', rows: [{ start: [10, 0, 1, 0], end: [10, 0, 2, 12], text: new Uint8Array([0x43, 0x61, 0x66, 0xE9, 0xA4]) }] })],
  ['header-only.stl', stl({ rows: [] })],
  ['short.stl', latin('850STL25.01\x31')],
  ['speeds.srt', utf8('1\n00:00:01,000 --> 00:00:05,000\nForty one characters spread over 4 secs\n\n2\n00:00:05,005 --> 00:00:07,005\nTwelve and a half\n\n3\n00:00:07,125 --> 00:00:07,125\nNo time at all\n')],
  ['dialogue.srt', utf8('1\n00:00:01,000 --> 00:00:04,000\n- Did you see the ferry leave this morning?\n- No, I was asleep until well after ten.\n\n2\n00:00:04,500 --> 00:00:09,000\nOne two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty.\n\n3\n00:00:09,500 --> 00:00:13,000\n<i>Tagged words cannot be split, however long this line turns out to be.</i>\n\n4\n00:00:13,000 --> 00:00:16,000\nA line with a\nvery short\nthird line and a fourth\nline here\n')],
  ['pdf.srt', latin('%PDF-1.7 something')],
  ['archive.rar', latin('Rar!\x1a\x07\x00')],
  ['archive.7z', new Uint8Array([0x37, 0x7A, 0xBC, 0xAF, 0x27, 0x1C])],
  ['packed.gz', new Uint8Array([0x1F, 0x8B, 0x08, 0x00])],
  ['picture.png', new Uint8Array([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A])],
  ['photo.jpg', new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0])],
  ['bluray.sup', new Uint8Array([0x50, 0x47, 0, 0, 0, 0, 0, 0, 0, 0, 0x16, 0, 0, 0, 0])],
  ['film.mp4', new Uint8Array([0, 0, 0, 0x18, 0x66, 0x74, 0x79, 0x70, 0x6D, 0x70, 0x34, 0x32])],
  ['film.mkv', new Uint8Array([0x1A, 0x45, 0xDF, 0xA3, 0x01])],
  ['sound.ogg', latin('OggS\x00\x02')],
  ['tagged.mp3', latin('ID3\x04\x00')],
  ['frame.mp3', new Uint8Array([0xFF, 0xFB, 0x90, 0x64])],
  ['frame.srt', new Uint8Array([0xFF, 0xFB, 0x90, 0x64])],
  ['index.idx', utf8('# VobSub index file, v7 (do not modify this line!)\nsize: 720x576\n')],
  ['notes.txt', utf8('just some notes\nnothing timed here\n')],
  ['broken.zip', new Uint8Array([0x50, 0x4B, 0x03, 0x04, 1, 2, 3])]
];

const caseOut = cases.map(([name, bytes, opts]) => {
  const one = { name, input: b64(bytes), opts: opts || null, result: analyse(bytes, name, opts) };
  if (one.result.read.zip) one.zip = analyseZip(bytes);
  return one;
});

// ------------------------------------------------------------ small functions

const units = {};
const TIMES = [-50, 0, 1, 4.5, 5, 999, 999.5, 1000, 59999, 60000, 61005, 3599999, 3600000, 3723456, 36000000, 123456789, 1234.5, 99999.5, 5995, 5994.9];
units.fmtTime = TIMES.map(t => ['srt', 'vtt', 'sbv', 'ass', 'sub2', 'lrc', 'clock', 'default'].map(s => M.fmtTime(t, s)));
units.fmtSpan = [0, 1, 0.4, 0.5, 499.5, 999, 999.5, 1000, 1004, 1005, 2470, 9994, 9995, 9999, 10000, 59949, 59950, 59999, 60000, 89500, 119500, 125000, 3600000, 3659500, -2470, -60000].map(M.fmtSpan);
const TIME_INPUTS = ['-2.5', '1:02.5', '1:02:03,25', '00:00:01:12', '00:00:01;12', '1m 2s', '+800ms', 'banana', '', '  ', '\u22121.5', '2h', '1.5h 2m', '3M', '90S', '1m30', '1:2:3', '12:34:56.789', '0:59.9', '62,5', '1H 2M 3S 4MS', '5ms', '1ms2', '01:02:03:04', '+', '-', '1:60', '100:00:00'];
units.parseTimeInput = TIME_INPUTS.map(s => [M.parseTimeInput(s), M.parseTimeInput(s, 30), M.parseTimeInput(s, 23.976)]);
units.rng = [1, 7, 12345, 4294967295].map(seed => { const r = M.rng(seed); return Array.from({ length: 12 }, () => r()); });
const TEXTS = ['<i>Hello</i>\n<b>there</b>', 'plain', '<font color="#ff0000">Red</font> <u>u</u>', '\ud83d\ude00 x', '<I>Caps</I> <FONT COLOR=red>x</FONT>', '', '\n\n', 'a\u00a0b'];
units.text = TEXTS.map(t => ({ plain: M.plain(t), visible: M.visibleLength(t), lines: M.lineLengths(t), cps: M.cps({ start: 0, end: 1500, text: t }), tidy: M.tidyTags(t) }));
units.tidyTags = ['<i>open', '</i>close', '<b><i>x</b></i>', '<font>no colour</font>', '<font color=\'#abc\'>c</font>', '<span>gone</span> <br/> <x-y z="1">', '<i></i><b></b><u>u</u>', '<i>a<i>b</i>c</i>', '<ÿ>keep?</ÿ>', '<\nnot a tag>'].map(M.tidyTags);
units.codepages = {};
Object.keys(M.CODEPAGES).forEach(enc => {
  const all = new Uint8Array(256).map((_, i) => i);
  const text = M.decodeSingle(all, enc);
  units.codepages[enc] = { decoded: text, encoded: b64(M.encodeText(text, enc)), probe: b64(M.encodeText('Ř\u20ac\u0151\u0424\u03a9\u011f\u0105\u00ff\ud83d\ude00\u2014', enc)), unencodable: M.unencodable('Ř\u20ac\u0151\u0424\u03a9\u011f\u0105\u00ff\ud83d\ude00\u2014Ř', enc) };
});
units.utf = ['utf-8', 'utf-8-bom', 'utf-16le', 'utf-16be'].map(enc => b64(M.encodeText('a\u00e9\u20ac\ud83d\ude00', enc)));
units.decodeUtf8 = [[0xC3, 0xA9], [0xED, 0xA0, 0x80], [0xE0, 0x80, 0x80], [0xF4, 0x90, 0x80, 0x80], [0xF0, 0x9F, 0x98, 0x80], [0xC0, 0xAF], [0xE2, 0x82], [0x80], [0xEF, 0xBB, 0xBF, 0x41]].map(b => M.decodeUtf8(new Uint8Array(b)));
units.mojibake = ['Nothing wrong here, caf\u00e9.', 'M\u00c3\u00a1me zav\u00c5\u2122eno.', 'P\u0102\u0159\u0102\u00ad', 'mixed \u00c3\u00a9 and \u4e00', 'Ji\u00c5\u2122\u00c3\u00ad\nsecond \u00c3\u00a1', 'The Society\u00e2\u20ac\u2122s \u00e2\u20ac\u0153fa\u00c3\u00a7ade\u00e2\u20ac\u009d \u00e2\u20ac\u201c \u00c2\u00a35\u00e2\u20ac\u00a6'].map(M.fixMojibake);
units.sniff = [[], [0x50, 0x4B], [0x50, 0x47], [0xFF], [0xFF, 0xE0], [0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45]].map(b => [M.sniffBinary(new Uint8Array(b), 'x.mp3'), M.sniffBinary(new Uint8Array(b), 'x.srt')]);
units.detectFormat = ['WEBVTT\n', '\uFEFF  WEBVTT', '# VobSub index file', '[Script Info]\nScriptType: v4.00\n', '[V4 Styles]\n', 'Dialogue: 0,0:00:01.00,0:00:02.00,,,,,,,x', 'Dialogue: Marked=0,x', '<sami>', '<SYNC Start=1>', '<tt><p>x</p></tt>', '<tt>no paragraph', '<!DOCTYPE html>', '<head></head><body>', '{1}{2}x', '{1}{}x', '[INFORMATION]', '00:00:01.00,00:00:02.00', '0:00:01.000,0:00:02.000', '1:02:03,4 -> 1:02:04', '01:02.500 --> 01:03.000', '[00:01.00]a\n[00:02]b', '[00:01.00] only one', 'start,end,text\n0:01,0:02,x\n0:03,0:04,y', '0:01 hello\n0:02 there', 'nothing', '\u2028WEBVTT'].map(t => [M.detectFormat(t, 'x.srt'), M.detectFormat(t, 'x.doc')]);
units.reflow = [['Does the tide decide when the ferry leaves?', 42, 2], ['Does the tide decide when the ferry leaves?', 20, 2], ['- Yes.\n- No.', 42, 2], ['- Yes, that is how it is and always has been.\n- No, it is not, and it never was, not once.', 20, 2], ['a b c d e f g h i j k l m n o p q r s t u v w x y z', 9, 3], ['Supercalifragilisticexpialidocious', 10, 2], ['The end. And then a new start, of a kind, in the', 20, 2], ['one two', 3, 2], ['x', 1, 4], ['one two three four five six seven', 10, 4]].map(a => M.reflow(a[0], a[1], a[2]));
units.splitCue = [['One two three four. Five six seven eight.', 83], ['One, two three four five six', 0], ['Too few words', 40], ['<i>Tagged words here now</i>', 40], ['\ud83d\ude00 \ud83d\ude00 \ud83d\ude00 \ud83d\ude00 wide', 41]].map(a => M.splitCue({ start: 1000, end: 4001, text: a[0], speaker: 'S', pos: 'top', style: 'x', ass: { fields: {}, raw: 'r', plain: 'p' } }, a[1]));
units.ocr = ["l'm sure he wiII.", 'lt is.', 'l think | was right', 'AII good. Wel I. WelI. wellI', "l\u2019ll go", 'I\'II be', 'the lsland'].map(t => [M.ocrFix(t), M.ocrFix(t, 'cs'), M.ocrFix(t, 'en')]);
units.hi = ['[DOOR SLAMS]', 'MARA: (SIGHS) Fine.', '- [GASPS] What?\n- MARA: Nothing.', '<i>(on radio) Mayday</i>', '(Mr. Smith) Hello', '\u266a # \u266a', 'JOHN-PAUL: Yes\nANN: No'].map(M.hiRemove);
units.fps = { pairs: M.FPS_PAIRS, ratios: M.FPS_PAIRS.map(p => M.fpsRatio(p.from, p.to)), describe: [1, 1.0000005, 1.001, 1.0427, M.fpsRatio(25, 23.976), M.fpsRatio(29.97, 30), 0.96, 1.013].map(M.describeRatio) };
units.twoPoint = [M.twoPoint({ was: 10000, now: 12000 }, { was: 110000, now: 116280 }), M.twoPoint({ was: 5, now: 1 }, { was: 5, now: 2 }), M.twoPoint({ was: 1000, now: 500 }, { was: 3000, now: 2500 })];
units.outputName = [['Low.Tide.2026.cs.srt', 'srt', { lang: 'cs' }], ['Low.Tide.2026.cs.srt', 'vtt', { lang: 'cs', videoName: 'Low Tide (2026).mp4' }], ['episode.srt', 'ass', {}], ['subs.en.forced.srt', 'srt', { lang: 'en' }], ['film.pt-BR.sdh.srt', 'srt', { lang: 'pt' }], ['the.end.srt', 'srt', {}], ['site.com.srt', 'smi', {}], ['', 'srt', {}], [null, 'csv', { tag: 'x' }], ['noext', 'subviewer', {}], ['a.b.c.d.toolong', 'txt', {}], ['dir/x.srt', 'weird', {}], ['.srt', 'srt', { lang: 'en' }], ['film.en.synced.en.fixed.en.ass', 'srt', { lang: 'en', tag: 'fixed' }], ['Low.Tide.2026.cs.utf8.srt', 'srt', { lang: 'cs' }], ['Mad.Max.srt', 'srt', {}], ['x.EN.Synced.srt', 'vtt', {}]].map(a => M.outputName(a[0], a[1], a[2]));
units.sample = { timeline7: M.sampleTimeline(7), timeline3: M.sampleTimeline(3), english: M.sampleEnglishCues(7), czech: M.sampleCzechCues(7), messy: M.messySRT(M.sampleCzechCues(7)), files: M.sampleFiles(7) };
const made = M.makeZip([{ name: 'a.srt', data: utf8('hello') }, { name: '\u010d.txt', data: utf8('sv\u011bt') }]);
const hacked = new Uint8Array(made); hacked[made.length - 22 + 16] = 0xFF;
const cut = new Uint8Array(made); new DataView(cut.buffer).setUint32(made.length - 22 - 51 + 42, 9999, true);
const zipView = z => ({ ok: z.ok, why: z.why, entries: z.entries && z.entries.map(e => ({ name: e.name, method: e.method, size: e.size, encrypted: e.encrypted, error: e.error, data: e.data ? b64(e.data) : undefined })) });
units.zip = { crc: ['', '123456789', 'sv\u011bt'].map(s => M.crc32(utf8(s))), made: b64(made), back: zipView(M.readZip(made)), truncated: zipView(M.readZip(made.subarray(0, 40))), hacked: zipView(M.readZip(hacked)), cut: zipView(M.readZip(cut)), tiny: zipView(M.readZip(new Uint8Array(10))) };
const WAVS = {
  stereo16: wav({ ch: 2, bits: 16, rate: 44100, samples: wave(882, 440, 44100), list: true }),
  mono24: wav({ ch: 1, bits: 24, rate: 22050, samples: wave(300, 300, 22050) }),
  mono32: wav({ ch: 1, bits: 32, rate: 48000, samples: wave(300, 1000, 48000) }),
  float32: wav({ ch: 3, bits: 32, tag: 3, rate: 16000, samples: wave(300, 200, 16000) }),
  mono8: wav({ ch: 1, bits: 8, rate: 6000, samples: wave(120, 100, 6000) }),
  claimsMore: wav({ ch: 1, bits: 16, rate: 8000, samples: wave(100, 50, 8000), claim: 100000 }),
  notWav: utf8('not a wav')
};
units.wavs = {};
Object.keys(WAVS).forEach(k => { const w = M.readWav(WAVS[k]); units.wavs[k] = { input: b64(WAVS[k]), read: w && { sampleRate: w.sampleRate, channels: w.channels, bits: w.bits, samples: Array.from(w.samples) }, down: w && Array.from(M.downsampleTo8k(w.samples, w.sampleRate)) }; });
units.writeWav = b64(M.writeWav(new Int16Array([0, 1, -1, 32767, -32768, 1234]), 8000));
units.downsample = [44100, 48000, 22050, 11025, 6000, 8000, 32000, 7999].map(rate => Array.from(M.downsampleTo8k(Float64Array.from(wave(257, 333, rate)), rate)));
const burst = rate => { const x = new Float64Array(rate * 6); for (let i = 0; i < x.length; i++) { const t = i / rate; x[i] = ((t > 1 && t < 2.2) || (t > 3 && t < 3.05) || (t > 4 && t < 5.5) ? 0.4 * Math.sin(2 * Math.PI * 700 * t) * Math.sin(2 * Math.PI * 3 * t) : 0) + 0.001 * Math.sin(2 * Math.PI * 90 * t); } return x; };
units.speech = [8000, 16000, 44100].map(rate => { const s = M.speechActivity(burst(rate), rate); return { rate, frames: Array.from(s.frames).join(''), floor: s.floor, level: s.level, weak: s.weak, speechShare: s.speechShare, durationMs: s.durationMs, energy: Array.from(s.energy) }; });
units.silence = (() => { const s = M.speechActivity(new Float64Array(8000 * 3), 8000); return { frames: Array.from(s.frames).join(''), floor: s.floor, level: s.level, weak: s.weak, speechShare: s.speechShare }; })();
units.fft = (() => { const re = Float64Array.from([1, 2, 3, 4, 0, -1, 0.5, 2]), im = new Float64Array(8); M.fft(re, im, false); const f = { re: Array.from(re), im: Array.from(im) }; M.fft(re, im, true); return { forward: f, back: { re: Array.from(re), im: Array.from(im) } }; })();
const ref = M.sampleEnglishCues(7);
const refAct = M.referenceActivity(ref.slice(0, 30));
units.referenceSync = {
  activity: { frames: Array.from(refAct.frames).join(''), durationMs: refAct.durationMs },
  shifted: M.findSync(M.applyLinear(ref.slice(0, 30), 1, 3000), refAct),
  stretched: M.findSync(M.applyLinear(ref.slice(0, 30), 1 / M.fpsRatio(24, 25), -700), refAct),
  noRatios: M.findSync(M.applyLinear(ref.slice(0, 30), 1 / M.fpsRatio(24, 25), -700), refAct, { ratios: false }),
  nearby: M.findSync(M.applyLinear(ref.slice(0, 30), 1, 40000), refAct, { maxShiftMs: 5000 }),
  signs: M.findSync([{ start: 0, end: 1000, text: 'x', sign: true }], refAct),
  tooShort: M.findSync(ref, { frames: new Uint8Array(20) }),
  describe: [M.describeSync({ ok: true, a: 1, b: 30 }, ref), M.describeSync({ ok: true, a: 1, b: -2400 }, ref), M.describeSync({ ok: true, a: 1.0427, b: 100, fps: M.describeRatio(M.fpsRatio(25, 24)) }, ref), M.describeSync({ ok: true, a: 0.99, b: 0 }, ref), M.describeSync({ ok: false }, ref), M.describeSync(null, ref)],
  agreement: [M.agreement(refAct.frames, ref.slice(0, 30), 1, 0), M.agreement(refAct.frames, ref.slice(0, 30), 1.001, -200), M.agreement(refAct.frames, ref.slice(40), 1, 99999999)],
  presence: Array.from(M.presenceFrames([{ start: -500, end: 120, text: 'a' }, { start: 300, end: 99999, text: 'b' }, { start: 50, end: 60, text: 's', sign: true }], 1.5, -10, 40)).join(''),
  linear: M.applyLinear(ref.slice(0, 4), 1.5, 0.5)
};
units.projects = {
  bad: M.readProject('not json'), other: M.readProject('{"app":"Something else"}'), notObject: M.readProject('[1,2]'), nan: M.readProject('{"app":"On cue","files":[NaN]}'),
  odd: M.readProject(JSON.stringify({ app: 'On cue', files: [{ name: 'x.srt', format: 'srt', encoding: 'windows-1250', lang: 'cs', original: [], history: [{ label: 'h' }], meta: { fps: 25 }, cues: [{ start: 1, end: 2, text: 'a', speaker: 'S', pos: 'top', style: 'st', sign: 1 }, { start: '1', end: 2, text: 'b' }, { start: 1, end: 3 }, { start: 2, end: 4, text: 7 }, { start: 3, end: 5, text: [1, null, 'x'] }, { start: 4, end: 6, text: { a: 1 } }] }, { cues: [] }], settings: { preset: 'tv', out: { format: 'vtt' } } })),
  written: M.projectFile({ files: [{ name: 'n\u0159.srt', format: 'srt', encoding: { encoding: 'utf-8' }, lang: { code: 'cs' }, original: [{ start: 0, end: 1, text: 'o' }], cues: [{ start: 0.5, end: 1e-7, text: '"q"\\\u0007\u2028\ud800', speaker: 'S', sign: true }, { start: 1e21, end: 123456789012, text: '' }], meta: { header: 'WEBVTT', n: [1.5, -0, 2.25e-7] } }, { cues: [] }], settings: {} })
};

// ------------------------------------------------------------ sync against the sample sound

const wavBytes = new Uint8Array(fs.readFileSync(path.join(SAMPLES, 'Low.Tide.2026.wav')));
const w = M.readWav(wavBytes);
const act = M.speechActivity(w.samples, w.sampleRate);
const docs = {
  'Low.Tide.2026.en.srt': files['Low.Tide.2026.en.srt'].read,
  'Low.Tide.2026.cs.srt': files['Low.Tide.2026.cs.srt'].read
};
const parts = {};
['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'Low.Tide.2026.directors-cut.en.srt'].forEach(name => {
  const cues = files[name].read.cues, r = M.findSyncParts(cues, act);
  parts[name] = { sound: r, describe: M.describeParts(r, cues), applied: M.applyParts(cues, r).map(c => [c.start, c.end]), narrow: M.findSyncParts(cues, act, { rangeBlocks: 200 }) };
});
const sync = {};
Object.keys(docs).forEach(name => {
  const other = docs[name === 'Low.Tide.2026.en.srt' ? 'Low.Tide.2026.cs.srt' : 'Low.Tide.2026.en.srt'];
  const cues = docs[name].cues;
  const r = M.findSync(cues, act);
  const otherSound = M.findSync(other.cues, act);
  sync[name] = {
    sound: r,
    describe: M.describeSync(r, cues),
    applied: M.applyLinear(cues, r.a, r.b).map(c => [c.start, c.end]),
    reference: M.findSync(cues, M.referenceActivity(other.cues)),
    referenceSynced: M.findSync(cues, M.referenceActivity(M.applyLinear(other.cues, otherSound.a, otherSound.b))),
    noRatios: M.findSync(cues, act, { ratios: false }),
    shortReach: M.findSync(cues, act, { maxShiftMs: 1000 }),
    agreement: M.agreement(act.frames, cues, 1, 0),
    check: M.checkCues(M.applyLinear(cues, r.a, r.b), 'streaming', { lang: docs[name].lang.code, mediaEnd: act.durationMs })
  };
});

// ------------------------------------------------------------ captions from a script

const NAMES = { M: 'Mara', T: 'Tomas', R: 'Radio' };
const scriptText = M.sampleTimeline(7).lines.filter(l => l.who !== 'H').map(l => NAMES[l.who] + ': ' + M.plain(l.en).replace(/\n/g, ' ')).join('\n');
const oddScript = 'Welcome back\u2026 This is the bit where we talk for a very long time without stopping or using any punctuation at all because that is how people speak in videos\r\n\r\nSAM: "Short." Yes!\r\nNo label here, just words; and a clause, then another clause, and so on until the end of the line.\n\n\n   \nLast.';
const script = { runs: M.speechRuns(act.frames, 120, act.energy), runsPlain: M.speechRuns(act.frames, 150), odd: M.splitScript(oddScript, 'social'), presets: {} };
Object.keys(M.PRESETS).forEach(pre => {
  const pieces = M.splitScript(scriptText, pre);
  script.presets[pre] = { pieces, timed: M.timeScript(pieces, act, pre), noSound: M.timeScript(pieces, null, pre, { startMs: 1000 }), window: M.timeScript(pieces, act, pre, { startMs: 30000, endMs: 120000 }) };
});
script.oddTimed = M.timeScript(script.odd, act, 'social');
script.rolling = {};
Object.keys(files).forEach(name => { const r = files[name].read; if (r && r.cues) script.rolling[name] = M.isRolling(r.cues); });
script.unrolled = M.unroll(files['awkward/auto-captions.youtube.vtt'].read.cues, 'social');
script.unrolledTv = M.unroll(files['awkward/auto-captions.youtube.vtt'].read.cues, 'tv');
script.accents = M.splitScript('Mrs Okafor: Hello there.\nZo\u00eb: Hi.\nJi\u0159\u00ed: Ahoj.\nNote that 10: thing\nTom\u00e1\u0161 Nov\u00e1k ml.: Dobr\u00fd den.\n\u00c9mile: Oui.\nthe end: no\nSpeaker 2: Yes.\nZoe\u0308: Decomposed.\nnote 3: lower\nGuard 1: Halt.\nStep 2: Open it.\nOld Man 2: Hm.', 'streaming');
// talking that hardly pauses (one long run) and talking in two short runs
const flatFrames = [], flatEnergy = [];
for (let k = 0; k < 3000; k++) { flatFrames.push(k >= 100 && k < 2900 ? 1 : 0); flatEnergy.push(-20 - (k % 25 >= 20 ? 12 : 0) - (k % 7) * 0.5); }
const fewFrames = flatFrames.map((v, k) => (k >= 200 && k < 300) || (k >= 500 && k < 600) ? 1 : 0);
const hardScript = Array.from({ length: 24 }, (v, k) => 'Line number ' + (k + 1) + ' is said ' + 'quite '.repeat(k % 5) + 'fast.').join('\n');
script.hard = { split: M.timeScript(M.splitScript(hardScript, 'streaming'), { frames: flatFrames, energy: flatEnergy }, 'streaming'),
  shared: M.timeScript(M.splitScript(hardScript, 'streaming'), { frames: fewFrames, energy: flatEnergy }, 'streaming'),
  spread: M.timeScript(M.splitScript(hardScript.split('\n').slice(0, 20).join('\n'), 'streaming'), { frames: flatFrames.map((v, k) => k % 500 >= 100 && k % 500 < 200 ? 1 : 0), energy: flatEnergy }, 'streaming'),
  runs: M.speechRuns(flatFrames, 120, flatEnergy) };
script.aligned = M.alignRuns([10, 4, 30, 8], [800, 200, 2500, 300, 900], 70, [100, 900, 1500, 50, 0]);

// ------------------------------------------------------------ two languages

const dual = {};
[['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt'], ['Low.Tide.2026.cs.srt', 'Low.Tide.2026.directors-cut.en.srt'], ['Low.Tide.2026.en.srt', 'awkward/script-timings.csv']].forEach(([x, y]) => {
  const a = files[x].read.cues, b = files[y].read.cues, prep = M.prepareDual(a, b), paired = M.pairCues(prep.a, prep.b);
  dual[x + ' + ' + y] = {
    prep, paired, raw: M.pairCues(a, b), noAlign: M.prepareDual(a, b, { align: false }).note,
    stack: M.dualCues(prep.a, prep.b, paired, {}), yellow: M.dualCues(prep.a, prep.b, paired, { second: 'yellow' }), top: M.dualCues(prep.a, prep.b, paired, { layout: 'top' }),
    srt: M.writeSubtitles(M.dualCues(prep.a, prep.b, paired, {}), 'srt', {}), ass: M.writeDualASS(prep.a, prep.b, paired, { layout: 'top', title: 'T' }), assStack: M.writeDualASS(prep.a, prep.b, paired, {}),
    csv: M.pairsCSV(prep.a, prep.b, paired, ['English', 'Czech']), sheet: M.studySheet(prep.a, prep.b, paired, { names: ['A & B', 'C'], title: 'Low <Tide>' })
  };
});

process.stdout.write(JSON.stringify({
  version: M.VERSION,
  files,
  cases: caseOut,
  units,
  wav: { sampleRate: w.sampleRate, channels: w.channels, bits: w.bits, length: w.samples.length, head: Array.from(w.samples.subarray(0, 64)) },
  speech: { frames: Array.from(act.frames).join(''), floor: act.floor, level: act.level, weak: act.weak, speechShare: act.speechShare, durationMs: act.durationMs, frameMs: act.frameMs },
  sync,
  parts,
  script,
  dual
}));
