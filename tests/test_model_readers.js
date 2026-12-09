// Reading transcripts: each export format, speakers and roles, P numbers, messy and huge input.
'use strict';
const { describe, test } = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const { ITW, project, roles, said, read, docx, rng } = require('./model_helpers');

const TYPED = [
  '﻿Fenwright interview - typed up from recording',
  'Interview 5     Date: 14/10/2026',
  'Present: Interviewer (SE), Aisha Karim (practice manager)',
  '',
  '(00:00:02) Interviewer: Thanks Aisha. Can you tell me a little about your role?',
  '',
  'Aisha: I run the practice.',
  'So everything lands on my desk, basically.',
  '',
  'Int: And the AI pilot?',
  '',
  '[00:00:29] AISHA KARIM: It drifted.',
  'One thing: the data was bad.',
  '',
  'Interviewer: What happened next?',
  '[crosstalk]',
  'Aisha Karim: Nobody owned it. [inaudible 00:06:12] and that was that.',
  '',
  'Int: Anything else?',
  'Aisha: No.',
  '',
  'END OF RECORDING',
].join('\r\n');

describe('WebVTT captions', () => {
  test('Teams voice tags, NOTE and STYLE blocks, classes, entities and cues that carry the speaker over', () => {
    const t = read('teams.vtt', ['WEBVTT', '', 'NOTE This is a comment', 'spanning two lines', '', 'STYLE', '::cue { color: yellow }', '',
      'a1/1-0', '00:00:01.000 --> 00:00:03.500 align:start', '<v Sam Ellery>Thanks for joining. How did</v>', '',
      'a1/1-1', '00:00:03.500 --> 00:00:05.000', '<v Sam Ellery>it go?</v>', '',
      '00:00:06.200 --> 00:00:09.000', '<v.loud Priya Lund>Fine &amp; fast,</v>', 'on two lines.', '',
      '00:00:09.000 --> 00:00:10.000', 'And no tag here.', '',
      '00:01:10.000 --> 00:01:12.000', '<v Sam Ellery>Why was that?</v>', '',
      '00:01:13.000 --> 00:01:15.000', '<v Priya Lund>No owner.</v>'].join('\n'));
    assert.equal(t.format, 'vtt');
    assert.deepEqual(roles(t), [['Sam Ellery', 'interviewer'], ['Priya Lund', 'participant']]);
    assert.deepEqual(said(t), [['Sam Ellery', 'Thanks for joining. How did it go?'], ['Priya Lund', 'Fine & fast, on two lines. And no tag here.'],
      ['Sam Ellery', 'Why was that?'], ['Priya Lund', 'No owner.']]);
    assert.deepEqual(t.turns.map((u) => u.start), [1, 6.2, 70, 73]);
    assert.equal(t.lastTime, 73);
    assert.deepEqual(t.warnings, []);
  });
  test('Zoom "Name:" prefixes, short mm:ss.ttt timings and cues without a name', () => {
    const t = read('zoom.vtt', 'WEBVTT\n\n1\n00:02.438 --> 00:08.125\nSam Ellery: Thanks, Tom. What is your role?\n\n2\n00:09.499 --> 00:13.459\nTom Achebe: I lead digital\n\n' +
      '3\n00:13.459 --> 00:17.859\ntransformation at the council.\n\n4\n00:20.000 --> 00:22.000\nSam Ellery: Why?\n\n5\n00:23.000 --> 00:24.000\nTom Achebe: Money.');
    assert.deepEqual(said(t), [['Sam Ellery', 'Thanks, Tom. What is your role?'], ['Tom Achebe', 'I lead digital transformation at the council.'], ['Sam Ellery', 'Why?'], ['Tom Achebe', 'Money.']]);
    assert.equal(t.turns[0].start, 2.438);
  });
  test('captions with no names at all are one unknown speaker, with a warning', () => {
    const t = read('meet.vtt', 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello there.\n\n00:00:02.000 --> 00:00:03.000\nHi.');
    assert.deepEqual(said(t), [['Unknown speaker', 'Hello there. Hi.']]);
    assert.match(t.warnings[0].reason, /No speaker names in the captions/);
  });
  test('a carried-over cue with a colon in it is not a new speaker', () => {
    const t = read('zoom.vtt', 'WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\nSam: Hello there, how are you?\n\n2\n00:00:02.000 --> 00:00:04.000\nPriya: Fine thanks.\n\n' +
      '3\n00:00:04.000 --> 00:00:06.000\nand one more point: the data was bad.\n\n4\n00:00:06.000 --> 00:00:08.000\nSam: Right, why was that?');
    assert.deepEqual(roles(t).map((r) => r[0]), ['Sam', 'Priya']);
    assert.equal(said(t)[1][1], 'Fine thanks. and one more point: the data was bad.');
  });
  test('caption files without the WEBVTT header or SubRip numbers are still read as captions', () => {
    const t = read('noheader.vtt', '00:00:01.000 --> 00:00:02.000\nSam: Hello there?\n\n00:00:02.000 --> 00:00:04.000\nPriya: Fine thanks.\n\n00:00:04.000 --> 00:00:06.000\nSam: Why?\n\n00:00:06.000 --> 00:00:08.000\nPriya: Because.');
    assert.equal(t.format, 'vtt');
    assert.ok(!t.turns.some((u) => /-->|->/.test(u.text)), JSON.stringify(said(t)));
    assert.equal(t.turns[1].start, 2);
    assert.equal(read('n.txt', 'Notes\n00:00:01,000 --> 00:00:02,000\nSam: Hello?\n\n00:00:02,000 --> 00:00:03,000\nPriya: Hi.').format, 'srt');
  });
  test('Zoom display names typed in lower case are still speakers', { todo: 'RE_CUE_NAME wants every word capitalised, so "sam ellery: ..." and "iPhone: ..." are never names and the whole file is one unknown speaker' }, () => {
    const t = read('z.vtt', 'WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\nsam ellery: Hello, how was it?\n\n2\n00:00:02.000 --> 00:00:03.000\npriya: Fine.\n\n3\n00:00:03.000 --> 00:00:04.000\nsam ellery: Why?\n\n4\n00:00:04.000 --> 00:00:05.000\npriya: Money.');
    assert.deepEqual(said(t).map((x) => x[0]), ['sam ellery', 'priya', 'sam ellery', 'priya']);
  });
  test('a carried-over cue starting with a capitalised phrase and a colon is not a new speaker', { todo: 'RE_CUE_NAME accepts any run of capitalised words, so "Bottom Line: it failed." becomes a speaker' }, () => {
    const t = read('z.vtt', 'WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\nSam: Hello, how was it?\n\n2\n00:00:02.000 --> 00:00:03.000\nPriya: Fine.\n\n3\n00:00:03.000 --> 00:00:04.000\nBottom Line: it failed.');
    assert.deepEqual(roles(t).map((r) => r[0]), ['Sam', 'Priya']);
  });
});

describe('other caption and meeting formats', () => {
  test('SubRip with comma milliseconds, wrapped lines and carried-over cues', () => {
    const t = read('call.srt', '1\r\n00:00:04,315 --> 00:00:06,748\r\nSam Ellery: Thanks for your time.\r\n\r\n2\r\n00:00:06,748 --> 00:00:09,668\r\nWhat is your role?\r\n\r\n' +
      '3\r\n00:00:11,225 --> 00:00:16,727\r\nDaniel Osei: I am IT Director at the\r\ncouncil, which covers\r\ninfrastructure.\r\n\r\n4\r\n00:00:18,230 --> 00:00:21,429\r\nSam Ellery: Tell me about the pilot?\r\n\r\n5\r\n00:00:23,372 --> 00:00:28,890\r\nDaniel Osei: It ran for five months.');
    assert.equal(t.format, 'srt');
    assert.deepEqual(said(t), [['Sam Ellery', 'Thanks for your time. What is your role?'], ['Daniel Osei', 'I am IT Director at the council, which covers infrastructure.'],
      ['Sam Ellery', 'Tell me about the pilot?'], ['Daniel Osei', 'It ran for five months.']]);
    assert.equal(t.turns[0].start, 4.315);
  });
  test('Otter "Name  0:03" headings, with a clock time inside speech left alone', () => {
    const t = read('otter.txt', 'Sam Ellery  0:03\nHello. How was it?\n\nPriya Lund  0:10\nFine. We met at 10:30 to talk.\n\nSam Ellery  1:03\nWhy?\n\nPriya Lund  1:02:10\nBecause.');
    assert.equal(t.format, 'speaker-time');
    assert.deepEqual(said(t)[1], ['Priya Lund', 'Fine. We met at 10:30 to talk.']);
    assert.deepEqual(t.turns.map((u) => u.start), [3, 10, 63, 3730]);
  });
  test('Otter\u2019s "Transcribed by https://otter.ai" footer is not speech', { todo: 'RE_FOOTER does not know it, so it ends the last answer and the link is listed as an identifier' }, () => {
    const t = read('otter.txt', 'Sam Ellery  0:03\nHello. How was it?\n\nPriya Lund  0:10\nFine.\n\nSam Ellery  1:03\nWhy?\n\nPriya Lund  1:10\nBecause.\n\nTranscribed by https://otter.ai\n');
    assert.equal(said(t)[3][1], 'Because.');
  });
  test('Teams Word transcript (.docx) with header and "started transcription" lines', () => {
    const bytes = docx(['Interview 9 - Transcript', '13 October 2026, 10:02AM', '2m 37s', 'Sam Ellery started transcription',
      ['Sam Ellery   0:05', 'Thanks for speaking to me. What’s your role?'], ['Marcus Feld   0:11', 'I run customer service & complaints.'],
      ['Sam Ellery   0:21', 'Tell me about the pilot?'], ['Marcus Feld   0:26', 'We started small.'], 'Sam Ellery stopped transcription']);
    const t = read('Interview 9 - Transcript.docx', bytes);
    assert.equal(t.format, 'docx');
    assert.equal(t.reader, 'speaker-time');
    assert.deepEqual(t.skipped.map((s) => s.text), ['Interview 9 - Transcript', '13 October 2026, 10:02AM', '2m 37s', 'Sam Ellery started transcription', 'Sam Ellery stopped transcription']);
    assert.deepEqual(said(t), [['Sam Ellery', 'Thanks for speaking to me. What’s your role?'], ['Marcus Feld', 'I run customer service & complaints.'],
      ['Sam Ellery', 'Tell me about the pilot?'], ['Marcus Feld', 'We started small.']]);
    assert.deepEqual(roles(t), [['Sam Ellery', 'interviewer'], ['Marcus Feld', 'participant']]);
  });
  test('Google Meet text with hh:mm:ss lines between turns', () => {
    const t = read('meet.txt', 'Meeting notes\n00:00:00\nSam Ellery: Hello. How was it?\nPriya Lund: Fine.\n00:01:10\nSam Ellery: Why?\nPriya Lund: Because.\n');
    assert.equal(t.format, 'timestamped');
    assert.deepEqual(t.turns.map((u) => u.start), [0, null, 70, null]);
    assert.deepEqual(t.skipped.map((s) => s.text), ['Meeting notes']);
  });
});

describe('typed transcripts', () => {
  test('labels written several ways, bracketed times, continuation lines, header lines, noise and notes', () => {
    const t = read('fenwright typed up FINAL v2.txt', TYPED);
    assert.equal(t.format, 'labelled');
    assert.deepEqual(t.speakers.map((s) => [s.label, s.aliases, s.role]), [['Interviewer', ['Int'], 'interviewer'], ['Aisha Karim', ['AISHA KARIM', 'Aisha'], 'participant']]);
    assert.deepEqual(t.decisions, ['Read “Int” as the same person as “Interviewer”.', 'Read “AISHA KARIM” and “Aisha” as the same person as “Aisha Karim”.']);
    assert.deepEqual(t.skipped.map((s) => s.text), ['Fenwright interview - typed up from recording', 'Interview 5     Date: 14/10/2026',
      'Present: Interviewer (SE), Aisha Karim (practice manager)', 'END OF RECORDING']);
    assert.deepEqual(said(t), [
      ['Interviewer', 'Thanks Aisha. Can you tell me a little about your role?'], ['Aisha Karim', 'I run the practice. So everything lands on my desk, basically.'],
      ['Interviewer', 'And the AI pilot?'], ['Aisha Karim', 'It drifted. One thing: the data was bad.'], ['Interviewer', 'What happened next? [crosstalk]'],
      ['Aisha Karim', 'Nobody owned it. [inaudible 00:06:12] and that was that.'], ['Interviewer', 'Anything else?'], ['Aisha Karim', 'No.']]);
    assert.deepEqual(t.turns.map((u) => u.start), [2, null, null, 29, null, null, null, null]);
    assert.deepEqual(t.noise, { inaudible: 1, crosstalk: 1, lines: 1 });
  });
  test('Markdown **Name:** labels and a heading before the first speaker', () => {
    const t = read('notes.md', '# Interview 8: Rob Tanner\n\n_Notes typed during the call._\n\n**Sam:** Thanks Rob. What is your role?\n\n**Rob:** I run operations.\n\n**Sam**: How did it go?\n\n- **Rob:** Waste went down.');
    assert.deepEqual(said(t), [['Sam', 'Thanks Rob. What is your role?'], ['Rob', 'I run operations.'], ['Sam', 'How did it go?'], ['Rob', 'Waste went down.']]);
    assert.equal(t.skipped.length, 2);
  });
  test('Q: and A: labels set the roles', () => {
    const t = read('qa.txt', 'Q: How was it?\nA: Bad.\nQ: Why?\nA: No owner.');
    assert.deepEqual(roles(t), [['Q', 'interviewer'], ['A', 'participant']]);
  });
  test('a CSV of turns, with any sensible column names', () => {
    const t = read('turns.csv', 'Speaker,Start,Text\nSam,00:00:01,"Hello, how was it?"\nPriya,00:00:05,"Fine, thanks."\nSam,,\nSam,0:09,Why?\nPriya,0:12,No owner.\n');
    assert.equal(t.format, 'csv');
    assert.deepEqual(said(t), [['Sam', 'Hello, how was it?'], ['Priya', 'Fine, thanks.'], ['Sam', 'Why?'], ['Priya', 'No owner.']]);
    assert.deepEqual(t.turns.map((u) => u.start), [1, 5, 9, 12]);
    assert.deepEqual(t.warnings.map((w) => [w.line, w.reason]), [[4, 'No text in this row']]);
    const u = read('turns.csv', 'Name;Time;Words\nSam;0:01;Hello?\nPriya;0:05;Fine.\n');
    assert.deepEqual(said(u), [['Sam', 'Hello?'], ['Priya', 'Fine.']]);
  });
  test('plain text with no labels is one unknown speaker, with a warning', () => {
    const t = read('p.txt', 'First paragraph here.\n\nSecond one.');
    assert.equal(t.format, 'plain');
    assert.deepEqual(said(t), [['Unknown speaker', 'First paragraph here. Second one.']]);
    assert.match(t.warnings[0].reason, /No speaker labels found/);
  });
  test('Windows-1252 bytes are read with curly quotes and accents, with a warning', () => {
    const bytes = new Uint8Array(Buffer.from('Sam: Don\x92t you think so?\nPriya: Caf\xe9 \x93quote\x94 \x96 fine\x85\nSam: Why?\nPriya: Because.', 'latin1'));
    const t = read('w.txt', bytes);
    assert.deepEqual(t.turns.map((u) => u.text), ['Don’t you think so?', 'Café “quote” – fine…', 'Why?', 'Because.']);
    assert.match(t.warnings[0].reason, /Windows-1252/);
    assert.equal(ITW.decodeBytes(new Uint8Array([0xef, 0xbb, 0xbf, 0x68, 0x69])).text, 'hi', 'a UTF-8 byte order mark is dropped');
  });
  test('an empty file gives no speakers and one warning', () => {
    [read('e.txt', ''), read('e.txt', new Uint8Array(0)), read('e.vtt', 'WEBVTT\n\n')].forEach((t) => {
      assert.deepEqual(t.speakers, []);
      assert.deepEqual(t.turns, []);
      assert.deepEqual(t.warnings.map((w) => w.reason), ['No speech found in this file.']);
    });
  });
  test('a time written right after the label, as the app\u2019s own transcript template shows', () => {
    const t = read('t.txt', 'Interviewer: (00:02:10) How was it?\nAisha: [00:02:15] Fine.\nInterviewer: Good?\n(00:03:00) Aisha: (00:09:09) Yes.');
    assert.deepEqual(t.turns.map((u) => [u.start, u.text]), [[130, 'How was it?'], [135, 'Fine.'], [null, 'Good?'], [180, '(00:09:09) Yes.']]);
  });
  test('"Interviewer: Sam Ellery" and "Participant: Aisha Karim" header lines set roles and are skipped', () => {
    const t = read('t.txt', 'Interviewer: Sam Ellery\nParticipant: Aisha Karim\nDate: 14/10/2026\n\nSam: Thanks for joining.\nAisha: Badly? Why ask?\nSam: Fine.\nAisha: No owner? Really?');
    assert.deepEqual(said(t).map((x) => x[0]), ['Sam', 'Aisha', 'Sam', 'Aisha']);
    assert.deepEqual(roles(t), [['Sam', 'interviewer'], ['Aisha', 'participant']], 'the header wins over who asks the questions');
    assert.deepEqual(t.skipped.map((x) => [x.text, x.reason]), [['Interviewer: Sam Ellery', 'Says who is who; not speech'], ['Participant: Aisha Karim', 'Says who is who; not speech'], ['Date: 14/10/2026', 'Header line before the first speaker']]);
  });
  test('header lines that add a note after the name are not speech either', { todo: 'RE_BARE_NAME only accepts bare names, so "Interviewer: Sam Ellery (SE)" becomes a turn and Sam is left a participant' }, () => {
    const t = read('h.txt', 'Interviewer: Sam Ellery (SE)\nParticipant: Aisha Karim, practice manager\n\nSam: How was it?\nAisha: Badly.\nSam: Why?\nAisha: No owner.');
    assert.deepEqual(roles(t), [['Sam', 'interviewer'], ['Aisha', 'participant']]);
  });
  test('a short answer that is a proper name, later in a Q and A transcript, is still speech', { todo: 'any role-word label followed by a bare name is taken as a header, wherever it is, so "A: Kestrelmoor Mutual" is dropped' }, () => {
    const t = read('qa.txt', 'Q: Where do you work?\nA: Kestrelmoor Mutual\nQ: And before?\nA: Northwold Housing, for years.');
    assert.deepEqual(said(t), [['Q', 'Where do you work?'], ['A', 'Kestrelmoor Mutual'], ['Q', 'And before?'], ['A', 'Northwold Housing, for years.']]);
  });
  test('a Markdown heading between turns is skipped', () => {
    const t = read('t.md', '**Sam:** Hello. How was it?\n\n**Rob:** Fine.\n\n## Part 2: Challenges\n\n**Sam:** Any problems?\n\n**Rob:** Some.');
    assert.equal(said(t)[1][1], 'Fine.');
    assert.deepEqual(t.skipped.map((x) => [x.text, x.reason]), [['## Part 2: Challenges', 'A heading, not speech']]);
  });
  test('a participant who speaks only once after a role-word interviewer is still a speaker', () => {
    const t = read('t.txt', 'Interviewer: What happened?\nPriya Lund: We ran a pilot. It stalled. Nobody owned it.');
    assert.deepEqual(roles(t), [['Interviewer', 'interviewer'], ['Priya Lund', 'participant']]);
  });
  test('recording-tool footers such as "Meeting ended after 00:02:04" are skipped', () => {
    const t = read('i.txt', '00:00:00\nSam: How was it?\nElena: Fine.\nSam: Why?\nElena: It worked.\nRecording stopped\nEnd of transcript\n\nMeeting ended after 00:02:04');
    assert.equal(said(t)[3][1], 'It worked.');
    assert.deepEqual(t.skipped.map((x) => x.reason), ['A note from the recording tool, not speech', 'A note from the recording tool, not speech', 'A note from the recording tool, not speech']);
    const o = read('o.txt', 'Sam Ellery  0:03\nHow?\n\nPriya Lund  0:10\nFine.\n\nSam Ellery  0:20\nWhy?\n\nPriya Lund  0:30\nBecause.\nMeeting ended after 00:00:40');
    assert.equal(said(o)[3][1], 'Because.');
  });
  test('UTF-16 text with a byte order mark, either way round, without the Windows-1252 warning', () => {
    const text = 'Sam: Hello?\nPriya: Caf\u00e9.\nSam: Why?\nPriya: No.';
    const le = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from(text, 'utf16le')]);
    const be = Buffer.from(le); be.swap16();
    [le, be].forEach((b) => {
      const t = read('u.txt', new Uint8Array(b));
      assert.deepEqual(said(t), [['Sam', 'Hello?'], ['Priya', 'Caf\u00e9.'], ['Sam', 'Why?'], ['Priya', 'No.']]);
      assert.deepEqual(t.warnings, []);
    });
    assert.equal(ITW.decodeBytes(new Uint8Array(le)).encoding, 'utf-16');
  });
  test('a text file whose first bytes are "PK" (speaker initials) is not taken for a zip', () => {
    const t = read('notes.txt', ITW.utf8Encode('PK: How was it?\nAB: Fine.\nPK: Why?\nAB: No owner.'));
    assert.equal(t.turns.length, 4);
  });
});

describe('speakers and roles', () => {
  test('short, long, initial and capitalised forms of one name merge', () => {
    const t = read('a.txt', 'Sam Ellery: How was it?\nPriya: Fine.\nSE: Why?\nPRIYA LUND: Because.\nSam: Really?\nPriya Lund: Yes.\nSE: And?\nPriya Lund: No.\nSam Ellery: Thanks.');
    assert.deepEqual(t.speakers.map((s) => [s.label, s.aliases]), [['Sam Ellery', ['Sam', 'SE']], ['Priya Lund', ['PRIYA LUND', 'Priya']]]);
    assert.equal(t.turns.length, 9);
    const caps = read('b.txt', 'AISHA KARIM: Hello.\nINT: How?\nAISHA KARIM: Fine.\nINT: Why?');
    assert.equal(caps.speakers[0].label, 'Aisha Karim');
    assert.deepEqual(caps.speakers[0].aliases, ['AISHA KARIM']);
  });
  test('a first name shared by two full names is left alone', () => {
    const t = read('a.txt', 'Sam Ellery: How?\nSam Patel: Fine.\nSam: Hm.\nSam Ellery: Why?\nSam Patel: Because.\nSam: Ok.');
    assert.deepEqual(t.speakers.map((s) => s.label), ['Sam Ellery', 'Sam Patel', 'Sam']);
  });
  test('the interviewer is whoever asks the most questions, and only with two or more turns', () => {
    assert.deepEqual(roles(read('a.txt', 'Priya: I am fine.\nSam: How was it?\nPriya: Good.\nSam: And why?')), [['Priya', 'participant'], ['Sam', 'interviewer']]);
    assert.deepEqual(roles(read('b.txt', 'Priya: I am fine.\nSam: Good.\nPriya: Good.\nSam: Ok.')), [['Priya', 'participant'], ['Sam', 'participant']]);
    assert.deepEqual(roles(read('c.txt', 'Interviewer: Tell me.\nTom: Why? How? What?\nInterviewer: Go on.\nTom: Who? When?')), [['Interviewer', 'interviewer'], ['Tom', 'participant']]);
  });
  test('a known interviewer is applied to later transcripts', () => {
    const p = project([['interview-01.txt', 'Sam Ellery: How was it?\nPriya: Fine.\nSam Ellery: Why?\nPriya: Because.'],
      ['interview-02.txt', 'Sam: Tell me more.\nTom: Fine.\nSam: Go on.\nTom: Because.']]);
    assert.deepEqual(roles(p.transcripts[1]), [['Sam', 'interviewer'], ['Tom', 'participant']]);
    assert.equal(p.transcripts[1].name, 'Tom');
  });
  test('a participant who asks questions back does not stay an interviewer next to a known one', { todo: 'still open: applyKnownInterviewers builds its list from every detected interviewer, including Hannah in P03 itself, so P03 ends with two interviewers and no participant' }, () => {
    const p = project([['interview-01.txt', 'Sam: How was it?\nPriya: Fine.\nSam: Why?\nPriya: Because.'], ['interview-02.txt', 'Sam: How was it?\nTom: Fine.\nSam: Why?\nTom: Because.'],
      ['interview-03.txt', 'Sam: Tell me about it.\nHannah: What do you mean? Is this recorded?\nSam: Yes, it is recorded.\nHannah: Fine. Shall I start? Where?\nSam: From the start.\nHannah: OK.']]);
    assert.deepEqual(roles(p.transcripts[2]), [['Sam', 'interviewer'], ['Hannah', 'participant']]);
  });
  test('setSpeakerRole fixes a role, renames the transcript and is not undone by later files', () => {
    const p = project([['interview-01.txt', 'Sam: I see.\nPriya: Fine?\nSam: OK.\nPriya: Because?']]);
    const t = p.transcripts[0];
    assert.deepEqual(roles(t), [['Sam', 'participant'], ['Priya', 'interviewer']]);
    assert.equal(t.name, 'Sam');
    ITW.setSpeakerRole(p, t.id, 's1', 'interviewer');
    ITW.setSpeakerRole(p, t.id, 's2', 'participant');
    assert.equal(t.name, 'Priya');
    ITW.addTranscript(p, 'interview-02.txt', 'Priya Lund: How was it?\nTom: Fine.\nPriya Lund: Why?\nTom: Because.');
    assert.deepEqual(roles(t), [['Sam', 'interviewer'], ['Priya', 'participant']]);
    ITW.setSpeakerRole(p, 'nope', 's1', 'other'); // unknown transcript: nothing happens
  });
  test('a role set by hand is used for later transcripts', () => {
    const p = project([['interview-01.txt', 'Sam: I see.\nPriya: Fine?\nSam: OK.\nPriya: Because?']]);
    ITW.setSpeakerRole(p, p.transcripts[0].id, 's1', 'interviewer');
    ITW.addTranscript(p, 'interview-02.txt', 'Sam: Right. Go on.\nTom: Fine.\nSam: OK.\nTom: Because.');
    assert.deepEqual(roles(p.transcripts[1]), [['Sam', 'interviewer'], ['Tom', 'participant']]);
  });
});

describe('P numbers', () => {
  const pidFor = (file) => project([[file, 'Sam: How?\nA: Fine.']]).transcripts[0].pid;
  test('numbers come from file names', () => {
    const cases = { 'interview-03.txt': 'P03', 'Interview 7 - Transcript.txt': 'P07', 'P12 call notes.txt': 'P12', 'participant_05.vtt': 'P05', 'Interview #4.txt': 'P04', 'int-9.txt': 'P09' };
    Object.entries(cases).forEach(([f, pid]) => assert.equal(pidFor(f), pid, f));
  });
  test('digits after p inside other words, and dates, are not participant numbers', () => {
    ['Group 3 interview.txt', 'MP3 export.txt', 'Shop 4.txt', 'interview 2026-10-14.txt', 'help12.txt'].forEach((f) => assert.equal(pidFor(f), 'P01', f));
  });
  test('gaps are filled in order and transcripts are sorted by P number', () => {
    const p = project(['notes.txt', 'interview-03.txt', 'other.txt', 'Interview 7.txt'].map((n) => [n, 'Sam: How?\nA: Fine.']));
    assert.deepEqual(p.transcripts.map((t) => [t.file, t.pid]), [['notes.txt', 'P01'], ['other.txt', 'P02'], ['interview-03.txt', 'P03'], ['Interview 7.txt', 'P07']]);
  });
  test('a number used by two files is given to neither, and every P number stays unique', () => {
    const p = project(['interview-05 a.txt', 'interview-05 b.txt', 'interview-02.txt'].map((n) => [n, 'Sam: How?\nA: Fine.']));
    const pids = p.transcripts.map((t) => t.pid);
    assert.equal(new Set(pids).size, 3);
    assert.equal(p.transcripts.find((t) => t.file === 'interview-02.txt').pid, 'P02');
    assert.ok(!['interview-05 a.txt', 'interview-05 b.txt'].some((f) => p.transcripts.find((t) => t.file === f).pid === 'P05'));
  });
  test('a hundred or more transcripts get three-digit numbers', () => {
    const p = project(Array.from({ length: 100 }, (_, i) => ['interview-' + (i + 1) + '.txt', 'Sam: How?\nPerson' + i + ' Name: Fine.']));
    assert.deepEqual([p.transcripts[0].pid, p.transcripts[8].pid, p.transcripts[99].pid], ['P001', 'P009', 'P100']);
  });
});

describe('messy and huge input', () => {
  test('random garbage bytes never crash the readers', () => {
    const r = rng(12345), odd = {};
    for (let i = 0; i < 150; i++) {
      const b = new Uint8Array(Math.floor(r() * 3000));
      for (let k = 0; k < b.length; k++) b[k] = Math.floor(r() * 256);
      if (b.length > 2 && b[0] === 0x50 && b[1] === 0x4b) b[0] = 0;
      const s = Array.from({ length: Math.floor(r() * 400) }, () => ' \n\r\t,;":.?!AaZz0123[]()<>-*#’“…﻿'[Math.floor(r() * 34)]).join('');
      for (const f of [() => read('g.txt', b), () => read('g.vtt', b), () => read('g.csv', b), () => read('x.txt', s), () => read('x.vtt', 'WEBVTT\n\n' + s),
        () => ITW.parseCodebook(s), () => ITW.parseCodingFile(s), () => ITW.splitSentences(s)]) {
        try { f(); } catch (e) { odd[e.message] = true; }
      }
    }
    assert.deepEqual(Object.keys(odd), []);
  });
  test('broken Word files are reported in the import log, not thrown', () => {
    const p = ITW.buildFromFiles([{ name: 'junk.docx', data: new Uint8Array([0x50, 0x4b, 3, 4, 9, 9]) }, { name: 'random.docx', data: new Uint8Array([1, 2, 3]) },
      { name: 'junk.bin', data: new Uint8Array([1, 2, 3]) }, { name: 'ok.txt', data: 'Sam: How?\nPriya: Fine.' }], 'G');
    assert.deepEqual(p.log.map((l) => [l.file, l.kind]), [['junk.docx', 'error'], ['random.docx', 'error'], ['ok.txt', 'transcript'], ['junk.bin', 'unknown']]);
    assert.match(p.log[0].note, /zip or Word/);
    assert.equal(p.transcripts.length, 1);
  });
  test('a 2 MB typed transcript is read in a few seconds', () => {
    const lines = [];
    let size = 0;
    for (let i = 0; size < 2e6; i++) { const l = (i % 2 ? 'Priya Lund: ' : 'Sam Ellery: ') + 'Sentence ' + i + ' about the budget and the owner, and it goes on. Another one? Yes.\n'; lines.push(l); size += l.length; }
    const t0 = Date.now();
    const p = project([['interview-01.txt', lines.join('')]]);
    assert.ok(Date.now() - t0 < 5000, 'took ' + (Date.now() - t0) + ' ms');
    assert.equal(p.transcripts[0].turns.length, lines.length);
    assert.equal(p.transcripts[0].sentences.length, lines.length * 3);
  });
  test('a 2 MB caption file with no speaker names is read in a few seconds', () => {
    const script = 'const ITW=require(' + JSON.stringify(path.join(__dirname, 'load_model')) + ');let v=["WEBVTT",""],s=0,k=0;' +
      'while(s<2e6){const c=(k+1)+"\\n00:00:"+String(k%60).padStart(2,"0")+".000 --> 00:00:"+String(k%60).padStart(2,"0")+".500\\nThis is caption number "+k+" and it carries on\\n";v.push(c);s+=c.length;k++;}' +
      'ITW.parseTranscript("lecture.vtt",v.join("\\n"));';
    const res = spawnSync(process.execPath, ['-e', script], { timeout: 5000 });
    assert.equal(res.status, 0, 'did not finish within 5 s');
  });
});

describe('building and changing a study', () => {
  test('classify sorts dropped files by name and first line', () => {
    const cases = [['a.json', '', 'project'], ['a.vtt', '', 'transcript'], ['a.docx', '', 'transcript'], ['notes.md', '', 'transcript'], ['notes.txt', 'hello', 'transcript'],
      ['codebook.csv', 'Theme,Code\n', 'codebook'], ['coding.csv', 'Code,Quote\n', 'coding'], ['coding.txt', 'Code,Supporting quote\nA,b\n', 'coding'], ['turns.csv', 'Speaker,Text\n', 'transcript'],
      ['people.csv', 'Participant,Role\n', 'participants'], ['x.csv', 'Only\n', 'unknown'], ['a.pdf', '', 'unknown'],
      ['coding.csv', 'Transcript,Code,Memo\n', 'coding'], ['codebook.csv', 'Theme,Code,Definition\n', 'codebook']];
    cases.forEach(([n, t, k]) => assert.equal(ITW.classify(n, t), k, n));
  });
  test('buildFromFiles reads transcripts first whatever the order, and a second coding file is the second coder', () => {
    const p = ITW.buildFromFiles([{ name: 'theirs.csv', data: 'Transcript,Code,Quote\nP01,Cost,The budget was tight.\n' }, { name: 'mine.csv', data: 'Transcript,Code,Quote\nP01,Cost,The budget was tight.\n' },
      { name: 'codebook.csv', data: 'Theme,Code\nMoney,Cost\n' }, { name: 'interview-01.txt', data: 'Sam: How?\nPriya: The budget was tight.\nSam: Why?\nPriya: No owner.' },
      { name: 'old.json', data: '{}' }, { name: 'forced.txt', data: 'Theme,Code\nMoney,Owner\n', kind: 'codebook' }], 'S');
    assert.deepEqual(p.log.map((l) => [l.file, l.kind]), [['old.json', 'project'], ['interview-01.txt', 'transcript'], ['codebook.csv', 'codebook'], ['forced.txt', 'codebook'], ['theirs.csv', 'coding'], ['mine.csv', 'second coder']]);
    assert.equal(p.second.name, 'mine');
    assert.deepEqual(p.codebook.codes.map((c) => c.name), ['Cost', 'Owner']);
  });
  test('removeTranscript drops its coding and marks the second coder’s quotes in it as missing', () => {
    const p = ITW.buildFromFiles([{ name: 'interview-01.txt', data: 'Sam: How?\nPriya: The budget was tight.\nSam: Why?\nPriya: No owner.' }, { name: 'codebook.csv', data: 'Theme,Code\nMoney,Cost\n' },
      { name: 'mine.csv', data: 'Transcript,Code,Quote\nP01,Cost,The budget was tight.\n' }, { name: 'theirs.csv', data: 'Transcript,Code,Quote\nP01,Cost,No owner.\n', role: 'second' }], 'S');
    const tid = p.transcripts[0].id;
    p.done[tid] = true;
    ITW.removeTranscript(p, tid);
    assert.deepEqual([p.transcripts, p.segments, p.done], [[], [], {}]);
    assert.deepEqual(p.second.items.map((it) => [it.tid, it.status]), [[null, 'missing']]);
  });
  test('removeTranscript clears notes and rejected suggestions, and ids are never reused', () => {
    const p = project([['interview-01.txt', 'Sam: How?\nPriya: The budget was tight.\nSam: Why?\nPriya: No owner.'], ['interview-02.txt', 'Sam: How?\nTom: The budget was fine.\nSam: Why?\nTom: Owner left.']]);
    ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code,Keywords\nT,Money,budget\n').codebook);
    const old = p.transcripts[1].id;
    p.notes[old + '|th-t'] = 'Tom was positive about money.';
    ITW.rejectSuggestion(p, old, 1, 'c-money');
    ITW.removeTranscript(p, old);
    const t = ITW.addTranscript(p, 'interview-03.txt', 'Sam: How?\nHannah: The budget was gone.\nSam: Why?\nHannah: Nobody.');
    assert.equal(t.id, 't3');
    assert.deepEqual([p.notes, p.rejected, p.seq], [{}, {}, 3]);
    assert.equal(ITW.suggestions(p, t.id).length, 1);
  });
  test('ids are not reused after saving and opening the study either', { todo: 'fromJson does not copy p.seq, so after a reload the removed transcript\u2019s id "t2" is handed out again' }, () => {
    const p = project([['a.txt', 'Sam: How?\nPriya: Fine.'], ['b.txt', 'Sam: How?\nTom: Fine.']]);
    ITW.removeTranscript(p, 't2');
    const q = ITW.fromJson(ITW.toJson(p));
    assert.equal(ITW.addTranscript(q, 'c.txt', 'Sam: How?\nHannah: Fine.').id, 't3');
  });
});
