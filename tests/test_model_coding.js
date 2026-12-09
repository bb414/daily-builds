// Codebooks, coding, suggestions, anonymising, references and finding quotes.
'use strict';
const { describe, test } = require('node:test');
const assert = require('node:assert/strict');
const { ITW, project, withCodebook, tidOf, pidOf, sampleProject } = require('./model_helpers');

const cb = (text) => { const r = ITW.parseCodebook(text); return { themes: r.codebook.themes.map((t) => [t.name, t.colour]), codes: r.codebook.codes.map((c) => [c.name, r.codebook.themes.find((t) => t.id === c.theme).name]), raw: r.codebook, warnings: r.warnings.map((w) => w.reason) }; };
const QA = (n) => Array.from({ length: n }, (_, i) => 'Sam: Question ' + i + ' about the pilot?\nPriya: Answer ' + i + ' one. Answer ' + i + ' two. Answer ' + i + ' three.').join('\n');

describe('codebooks', () => {
  test('CSV with any column names, colours, keywords and duplicate rows', () => {
    const r = cb('Category,Node,Description,Use when,Search terms,Color\nMoney,Benefits hard,"Hard, to say",Soft benefits,"ROI; return, worth|cashable",pink\n' +
      'Money,No baseline,,,baseline,purple\nPeople,Trust,,,,\n,Orphan,,,,\nMoney,benefits HARD,,,,\n');
    assert.deepEqual(r.themes, [['Money', 'pink'], ['People', 'pink'], ['Ungrouped', 'blue']]);
    assert.deepEqual(r.codes, [['Benefits hard', 'Money'], ['No baseline', 'Money'], ['Trust', 'People'], ['Orphan', 'Ungrouped']]);
    const c = r.raw.codes[0];
    assert.deepEqual([c.id, c.definition, c.include, c.keywords], ['c-benefits-hard', 'Hard, to say', 'Soft benefits', ['ROI', 'return', 'worth', 'cashable']]);
    assert.deepEqual(r.warnings, ['This code appears twice; the second row was skipped']);
  });
  test('a CSV with no code column is refused with a warning', () => {
    assert.deepEqual(cb('Theme,Definition\nPeople,Trust and skills\n').warnings, ['No column that looks like code names (Code, Name or Label).']);
    assert.deepEqual(cb('').codes, []);
    assert.deepEqual(cb('Code name;Meaning\nTrust;x\n').codes, [['Trust', 'Ungrouped']]);
  });
  test('a CSV whose headers are other known names (Tag, Group, Description) is still read as a table', { todo: 'parseCodebook only treats the file as CSV if the first line has one of a few header words, so "Tag,Group,Description" rows become codes such as "Trust,People,Staff trust", with no warning' }, () => {
    assert.deepEqual(cb('Tag,Group,Description\nTrust,People,Staff trust\n').codes, [['Trust', 'People']]);
    assert.deepEqual(cb('Nodes,Description\nTrust,Staff trust\n').codes, [['Trust', 'Ungrouped']]);
  });
  test('a CSV with unrecognised headers gives a warning rather than codes named after whole rows', { todo: '"Foo,Bar\\n1,2" now becomes the codes "Foo,Bar" and "1,2" with no warning' }, () => {
    assert.equal(cb('Foo,Bar\n1,2\n').warnings.length, 1);
  });
  test('a pasted list with "Theme:" lines and bulleted or indented codes', () => {
    const r = cb('Value:\n  Benefits hard to measure\n\tNo baseline\nPeople:\n- Staff double-check\n• Trust\n');
    assert.deepEqual(r.codes, [['Benefits hard to measure', 'Value'], ['No baseline', 'Value'], ['Staff double-check', 'People'], ['Trust', 'People']]);
  });
  test('"Theme > Code" lines', () => {
    assert.deepEqual(cb('Value > Benefits hard to measure\nValue > No baseline\nPeople > Trust > deep').codes,
      [['Benefits hard to measure', 'Value'], ['No baseline', 'Value'], ['Trust > deep', 'People']]);
  });
  test('a pasted list with plain theme lines and indented or numbered codes', () => {
    assert.deepEqual(cb('Value\n  1. Benefits\n  2) Baseline\nPeople\n+ Trust\nLoose code\n').codes, [['Benefits', 'Value'], ['Baseline', 'Value'], ['Trust', 'People'], ['Loose code', 'People']]);
    assert.deepEqual(cb('Value nobody could show\n  Benefits hard to measure\n  No baseline\nPeople and trust\n  Staff double-check\n').codes,
      [['Benefits hard to measure', 'Value nobody could show'], ['No baseline', 'Value nobody could show'], ['Staff double-check', 'People and trust']]);
  });
  test('a pasted Markdown list with "## Theme" headings', () => {
    assert.deepEqual(cb('## Value\n- Benefits\n- Baseline\n## People\n- Trust\n').codes, [['Benefits', 'Value'], ['Baseline', 'Value'], ['Trust', 'People']]);
  });
  test('a pasted list whose first theme has a comma in its name', () => {
    assert.deepEqual(cb('Money, time and value:\n  Benefits hard to measure\n  No baseline\n').codes, [['Benefits hard to measure', 'Money, time and value'], ['No baseline', 'Money, time and value']]);
  });
  test('codebookFromRows splits a code into theme and code only on " > ", never on "/"', () => {
    assert.deepEqual(cb('Code,Definition\nROI / benefits unclear,Hard to show value\nData/GDPR,x\nValue > No baseline,y\n').codes,
      [['ROI / benefits unclear', 'Ungrouped'], ['Data/GDPR', 'Ungrouped'], ['No baseline', 'Value']]);
  });
  test('a one-column CSV headed "Code" does not make a code called "Code"', () => {
    assert.deepEqual(cb('Code\nData not ready\nNo owner\n').codes.map((c) => c[0]), ['Data not ready', 'No owner']);
  });
  test('mergeCodebook adds by name, keeps what exists and fills blanks', () => {
    const p = ITW.newProject();
    assert.equal(ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code,Keywords\nT1,A,k1\nT1,B,\nT2,C,k3\n').codebook), 3);
    assert.equal(ITW.mergeCodebook(p, ITW.parseCodebook('Theme,Code,Definition,Keywords\nT1,a,Def A,k9\nT3,D,,\nt1,B,Def B,kb\n').codebook), 1);
    assert.deepEqual(p.codebook.themes.map((t) => t.id), ['th-t1', 'th-t2', 'th-t3']);
    assert.deepEqual(p.codebook.codes.map((c) => [c.id, c.theme, c.definition, c.keywords]),
      [['c-a', 'th-t1', 'Def A', ['k1']], ['c-b', 'th-t1', 'Def B', ['kb']], ['c-c', 'th-t2', '', ['k3']], ['c-d', 'th-t3', '', []]]);
  });
  test('addCode, mergeCodes, deleteCode and deleteTheme', () => {
    const p = project([['interview-01.txt', QA(5)]]);
    const tid = p.transcripts[0].id;
    const a = ITW.addCode(p, '  Cost  ');
    assert.deepEqual([a.id, a.name, p.codebook.themes.map((t) => t.name)], ['c-cost', 'Cost', ['Ungrouped']]);
    assert.equal(ITW.addCode(p, 'Cost').id, 'c-cost-2');
    const th = ITW.addTheme(p, 'Owners');
    const b = ITW.addCode(p, 'Owner', th.id);
    b.keywords = ['owner']; a.keywords = ['cost'];
    ITW.addCoding(p, tid, 12, 12, b.id, 'me', 'b memo');
    ITW.addCoding(p, tid, 13, 13, a.id, 'me', 'a memo');
    ITW.importSecondCoder(p, 'Code,Quote\nOwner,Answer 3 one.\n', 'Colleague');
    assert.equal(p.second.codeMap.Owner, b.id);
    ITW.mergeCodes(p, b.id, a.id);
    assert.deepEqual(p.segments.map((s) => [s.from, s.to, s.code, s.memo]), [[12, 13, 'c-cost', 'b memo / a memo']]);
    assert.deepEqual(a.keywords, ['cost', 'owner']);
    assert.equal(p.second.codeMap.Owner, 'c-cost');
    ITW.deleteCode(p, 'c-cost');
    assert.deepEqual([p.segments, p.second.codeMap.Owner], [[], null]);
    assert.equal(ITW.deleteTheme(p, 'th-ungrouped'), true);
    assert.equal(ITW.codeById(p, 'c-cost-2').theme, 'th-owners');
    assert.equal(ITW.deleteTheme(p, 'th-owners'), false, 'the last theme cannot go');
  });
});

describe('coding', () => {
  const setup = () => withCodebook(project([['interview-01.txt', QA(5)]]), 'Theme,Code\nT1,A\nT1,B\nT2,C\n');
  const segs = (p) => p.segments.map((s) => [s.from, s.to, s.code, s.memo, s.star, s.origin]);
  test('addCoding joins overlapping and touching ranges, swaps a reversed range and keeps memos and stars', () => {
    const p = setup(), tid = p.transcripts[0].id;
    ITW.addCoding(p, tid, 2, 3, 'c-a', 'me', 'first');
    ITW.addCoding(p, tid, 5, 4, 'c-a', 'imported', 'second');
    assert.deepEqual(segs(p), [[2, 5, 'c-a', 'first / second', false, 'me']]);
    ITW.addCoding(p, tid, 8, 9, 'c-a', 'suggested');
    p.segments[1].star = true;
    ITW.addCoding(p, tid, 6, 7, 'c-a', 'suggested', 'first');
    assert.deepEqual(segs(p), [[2, 9, 'c-a', 'first / second', true, 'me']]);
  });
  test('a gap of one sentence or a different code keeps segments apart', () => {
    const p = setup(), tid = p.transcripts[0].id;
    ITW.addCoding(p, tid, 2, 3, 'c-a', 'imported');
    ITW.addCoding(p, tid, 5, 6, 'c-a', 'suggested');
    ITW.addCoding(p, tid, 3, 4, 'c-b');
    assert.deepEqual(segs(p), [[2, 3, 'c-a', '', false, 'imported'], [3, 4, 'c-b', '', false, 'me'], [5, 6, 'c-a', '', false, 'suggested']]);
  });
  test('removeCoding splits a segment, keeping memo and star on both halves', () => {
    const p = setup(), tid = p.transcripts[0].id;
    ITW.addCoding(p, tid, 2, 9, 'c-a', 'me', 'note');
    p.segments[0].star = true;
    ITW.removeCoding(p, tid, 6, 5, 'c-a');
    assert.deepEqual(segs(p), [[2, 4, 'c-a', 'note', true, 'me'], [7, 9, 'c-a', 'note', true, 'me']]);
    ITW.removeCoding(p, tid, 2, 4, 'c-b');
    assert.equal(p.segments.length, 2, 'another code is left alone');
    ITW.removeCoding(p, tid, 0, 20, 'c-a');
    assert.deepEqual(p.segments, []);
  });
  test('normaliseSegments orders by transcript, then first sentence, then codebook order', () => {
    const p = withCodebook(project([['interview-02.txt', QA(2)], ['interview-01.txt', QA(2)]]), 'Theme,Code\nT,A\nT,B\n');
    const [t1, t2] = p.transcripts.map((t) => t.id);
    p.segments = [{ tid: t2, from: 1, to: 1, code: 'c-a' }, { tid: t1, from: 3, to: 3, code: 'c-b' }, { tid: t1, from: 1, to: 2, code: 'c-b' }, { tid: t1, from: 1, to: 1, code: 'c-a' }];
    ITW.normaliseSegments(p);
    assert.deepEqual(p.segments.map((s) => [pidOf(p, s.tid), s.from, s.to, s.code, s.origin]), [['P01', 1, 1, 'c-a', 'me'], ['P01', 1, 3, 'c-b', 'me'], ['P02', 1, 1, 'c-a', 'me']]);
  });
  test('segmentText joins the sentences of a segment', () => {
    const p = setup(), tid = p.transcripts[0].id;
    assert.equal(ITW.segmentText(p, { tid, from: 1, to: 2 }), 'Answer 0 one. Answer 0 two.');
    assert.equal(ITW.segmentText(p, { tid: 'gone', from: 1, to: 2 }), '');
  });
  test('a memo that happens to be part of another memo survives a merge, and the same memo is not repeated', () => {
    const p = setup(), tid = p.transcripts[0].id;
    ITW.addCoding(p, tid, 2, 3, 'c-a', 'me', 'Took ages');
    ITW.addCoding(p, tid, 3, 4, 'c-a', 'me', 'ok');
    ITW.addCoding(p, tid, 4, 5, 'c-a', 'me', 'ok');
    ITW.addCoding(p, tid, 1, 1, 'c-a', 'me', '');
    assert.deepEqual(segs(p), [[1, 5, 'c-a', 'Took ages / ok', false, 'me']]);
  });
});

describe('code suggestions', () => {
  const setup = () => withCodebook(project([['interview-01.txt', 'Sam: How did the budget go?\nPriya: The budgets were tight. Nobody owned it after the pilot. We had no number on it at all. We measured nothing. Our owners left.\nSam: And?\nPriya: Nothing else.']]),
    'Theme,Code,Keywords\nT,Money,budget; funding\nT,Owner,owner; own it; nobody\nT,Measure,number on it; measure\nT,Both,budget; owner\n');
  test('keywords and phrases match through stemming, best code first, participant sentences only', () => {
    const p = setup();
    assert.deepEqual(ITW.suggestions(p).map((s) => [s.s, s.code, s.terms]), [[1, 'c-money', ['budget']], [2, 'c-owner', ['owner', 'own it', 'nobody']],
      [3, 'c-measure', ['number on it']], [4, 'c-measure', ['measure']], [5, 'c-owner', ['owner']]]);
    assert.equal(ITW.suggestions(p, 'nope').length, 0);
  });
  test('a rejected suggestion makes way for the next code, and coded sentences get none', () => {
    const p = setup(), tid = p.transcripts[0].id;
    ITW.rejectSuggestion(p, tid, 2, 'c-owner');
    assert.deepEqual(ITW.suggestions(p).find((s) => s.s === 2).code, 'c-both');
    ITW.acceptSuggestion(p, tid, 3, 'c-measure');
    assert.deepEqual(p.segments.map((s) => [s.from, s.code, s.origin]), [[3, 'c-measure', 'suggested']]);
    assert.ok(!ITW.suggestions(p).some((s) => s.s === 3));
  });
  test('stem', () => {
    const cases = { measured: 'measur', measuring: 'measur', measurement: 'measur', measures: 'measur', owners: 'own', owned: 'own', companies: 'company', trusted: 'trust', "Priya's": 'priya', data: 'data' };
    Object.entries(cases).forEach(([w, s]) => assert.equal(ITW.stem(w), s, w));
  });
});

describe('anonymising', () => {
  const TEXT = ['Sam Ellery: Thanks Priya. Could you tell me about your work?',
    'Priya Lund: I work at Kestrelmoor Mutual and before that for Fenwright and Pask. My manager, Graham, and my colleague Siobhan helped. Email priya.lund@kestrel.example or call 07700 900412 or +44 20 7946 0018. We are at SW1A 1AA. See https://kestrel.example/about, or www.kestrel.example.',
    'Sam Ellery: Did Priya\'s team agree? What about PRIYA LUND herself?',
    'Priya Lund: Tomorrow we see. I joined Northwold Housing at Christmas and Easter. Samples were fine.'].join('\n');
  test('findIdentifiers finds names, their parts, organisations, contacts, postcodes and links', () => {
    const p = project([['interview-01.txt', TEXT]]);
    assert.deepEqual(p.redactions.map((r) => [r.text, r.kind, r.replacement]), [
      ['Sam Ellery', 'speaker', 'Interviewer'], ['Sam', 'speaker', 'Interviewer'], ['Ellery', 'speaker', 'Interviewer'], ['Priya Lund', 'speaker', 'P01'], ['Priya', 'speaker', 'P01'], ['Lund', 'speaker', 'P01'],
      ['priya.lund@kestrel.example', 'email', '[email]'], ['07700 900412', 'phone', '[phone]'], ['+44 20 7946 0018', 'phone', '[phone]'], ['https://kestrel.example/about', 'link', '[link]'],
      ['www.kestrel.example', 'link', '[link]'], ['SW1A 1AA', 'postcode', '[postcode]'], ['Kestrelmoor Mutual', 'organisation', '[organisation]'], ['Fenwright and Pask', 'organisation', '[organisation]'],
      ['Graham', 'name', '[colleague]'], ['Siobhan', 'name', '[colleague]'], ['Northwold Housing', 'organisation', '[organisation]']]);
    assert.equal(p.redactions.find((r) => r.text === 'Priya').count, 3, 'as written twice and once in capitals; the lower-case e-mail address is not a name');
    assert.ok(p.redactions.every((r) => r.reviewed === false && r.on));
  });
  test('redact: possessives, names as written or in capitals, longest match first, never inside other words', () => {
    const p = project([['interview-01.txt', TEXT]]);
    const out = p.transcripts[0].turns.map((u) => ITW.redact(p, u.text));
    assert.deepEqual(out, ['Thanks P01. Could you tell me about your work?',
      'I work at [organisation] and before that for [organisation]. My manager, [colleague], and my colleague [colleague] helped. Email [email] or call [phone] or [phone]. We are at [postcode]. See [link], or [link].',
      'Did P01\'s team agree? What about P01 herself?', 'Tomorrow we see. I joined [organisation] at Christmas and Easter. Samples were fine.']);
    assert.equal(ITW.redact(p, ''), '');
    assert.equal(ITW.redact(p, 'PRIYA, priya, Priya and PRIYA.LUND@KESTREL.EXAMPLE'), 'P01, priya, P01 and [email]', 'names as written or in capitals; addresses in any case');
    p.redactions.forEach((r) => { r.on = false; });
    assert.equal(ITW.redact(p, 'Priya'), 'Priya', 'switched-off entries are ignored');
  });
  test('addRedaction adds a custom entry or switches on and edits an existing one, and refreshes keep edits', () => {
    const p = project([['interview-01.txt', TEXT]]);
    assert.equal(ITW.addRedaction(p, '  ', 'x'), null);
    const e = ITW.addRedaction(p, 'the  motor team', '[team]');
    assert.deepEqual([e.text, e.kind, e.custom, e.reviewed, e.count], ['the motor team', 'custom', true, true, 0]);
    assert.equal(ITW.redact(p, 'Ask the motor team or THE MOTOR TEAM.'), 'Ask [team] or [team].');
    const g = p.redactions.find((r) => r.text === 'Graham');
    g.on = false;
    assert.equal(ITW.addRedaction(p, 'graham', '[boss]'), g);
    assert.deepEqual([g.on, g.edited, ITW.redact(p, 'Graham said')], [true, true, '[boss] said']);
    p.redactions = ITW.mergeRedactions(p.redactions, ITW.findIdentifiers(p));
    assert.equal(g.replacement, '[boss]');
    assert.equal(p.redactions.filter((r) => r.text.toLowerCase() === 'graham').length, 1);
  });
  test('a phrase you add in lower case is also hidden where it is capitalised', { todo: 'custom entries are matched case-sensitively like names, so adding "the motor team" leaves "the Motor Team" visible' }, () => {
    const p = project([['interview-01.txt', TEXT]]);
    ITW.addRedaction(p, 'the motor team', '[team]');
    assert.equal(ITW.redact(p, 'Ask the Motor Team.'), 'Ask [team].');
  });
  test('names from speaker labels typed in lower case are hidden where they are capitalised', { todo: 'label "priya lund" gives no name parts (they must start with a capital) and is matched only as written, so "Priya" and "Lund" in the text stay visible' }, () => {
    const p = project([['interview-01.txt', 'sam: How was it?\npriya lund: Fine. Priya thinks so. Ask Lund.\nsam: Why?\npriya lund: No.']]);
    assert.equal(ITW.redact(p, 'Priya thinks so. Ask Lund.'), 'P01 thinks so. Ask P01.');
  });
  test('two participants in one transcript are told apart in the text, as they are in the speaker labels', { todo: 'every participant name in a transcript is replaced by the same P number, while speakerName gives P01-1 and P01-2' }, () => {
    const p = project([['interview-01.txt', 'Sam: How was it? Tell me.\nPriya: Fine.\nTom: Me too.\nSam: Why? Really?\nPriya: Because.\nTom: Yes.']]);
    assert.equal(ITW.redact(p, 'Priya and Tom'), 'P01-1 and P01-2');
  });
  test('speakerName with and without anonymising', () => {
    const p = project([['interview-01.txt', 'Sam: How was it? Tell me.\nPriya: Fine.\nTom: Me too.\nSam: Why? Really?\nPriya: Because.\nTom: Yes.']]);
    const t = p.transcripts[0];
    assert.deepEqual(t.speakers.map((s) => ITW.speakerName(p, t, s.id, true)), ['Interviewer', 'P01-1', 'P01-2']);
    ITW.setSpeakerRole(p, t.id, 's3', 'other');
    assert.deepEqual(t.speakers.map((s) => [ITW.speakerName(p, t, s.id, true), ITW.speakerName(p, t, s.id, false)]), [['Interviewer', 'Sam'], ['P01', 'Priya'], ['Other speaker', 'Tom']]);
    assert.equal(ITW.speakerName(p, t, 's9', true), '');
  });
  test('an organisation at the start of a sentence after "At"', () => {
    const p = project([['interview-01.txt', 'Sam: How was it?\nPriya: At Brindlewick Components we failed.\nSam: Why?\nPriya: Money.']]);
    assert.ok(p.redactions.some((r) => r.text === 'Brindlewick Components'));
  });
  test('a name that is also a common word is only replaced where it is a name', () => {
    const p = project([['interview-01.txt', 'Sam: How is it, Will? Anything?\nWill Hughes: I will check. Will thinks so.\nSam: Why?\nWill Hughes: Because.']]);
    assert.equal(ITW.redact(p, p.transcripts[0].turns[1].text), 'I will check. P01 thinks so.');
  });
  test('two-letter first names are replaced', () => {
    const p = project([['interview-01.txt', 'Sam: How is it? Tell me.\nJo Fraser: Jo here. Fine.\nSam: OK? Why?\nJo Fraser: Fine.']]);
    assert.equal(ITW.redact(p, 'Jo here.'), 'P01 here.');
  });
  test('names with apostrophes, hyphens or inner capitals are replaced on their own', () => {
    const p = project([['interview-01.txt', "Sam: How is it? Tell me.\nAnne-Marie O'Brien: Fine.\nSam: OK? Why?\nAnne-Marie O'Brien: Fine."], ['interview-02.txt', 'Sam: How is it? Tell me.\nEwan McDonald: Fine.\nSam: OK? Why?\nEwan McDonald: Fine.']]);
    assert.equal(ITW.redact(p, "Ask O'Brien, Anne-Marie or McDonald, or O'BRIEN."), 'Ask P01, P01 or P02, or P01.');
  });
});

describe('references and participant details', () => {
  const p = sampleProject();
  test('resolveRef by file name, P number, participant or interview number and name', () => {
    const cases = { 'interview-01-priya-lund.vtt': 'P01', 'interview-01-priya-lund': 'P01', 'INTERVIEW-02-NORTHWOLD.VTT': 'P02', 'Interview 7 - Transcript': 'P07', P01: 'P01', p1: 'P01',
      'Participant 1': 'P01', 'Interview 3': 'P03', 'Case 2': 'P02', Priya: 'P01', 'priya lund': 'P01', 'Hannah Weir': 'P03', 'Rob Tanner': 'P08', 'Tom Achebe (P02)': 'P02' };
    Object.entries(cases).forEach(([ref, pid]) => assert.equal(pidOf(p, ITW.resolveRef(p, ref)), pid, ref));
    ['Sam Ellery', 'nobody', '', '   ', 'Interview 99'].forEach((ref) => assert.equal(ITW.resolveRef(p, ref), null, ref));
  });
  test('parseAttributes reads the participants sheet', () => {
    assert.deepEqual(p.attributes.names, ['Role', 'Sector', 'Organisation size', 'Pilot outcome', 'Interview date']);
    assert.deepEqual(p.transcripts[0].attrs, { Role: 'Head of Operations', Sector: 'Insurance', 'Organisation size': 'Large (1,000+)', 'Pilot outcome': 'Stalled', 'Interview date': '06/10/2026' });
    const q = project([['interview-01.txt', 'Sam: How?\nPriya Lund: Fine.\nSam: Why?\nPriya Lund: No.']]);
    const r = ITW.parseAttributes(q, 'Notes,Name,Sector\nx,Priya,Retail\ny,Somebody Else,Housing\nz,,Retail\n');
    assert.deepEqual([r.matched, r.warnings.map((w) => [w.line, w.text])], [1, [[3, 'Somebody Else'], [4, '(blank)']]]);
    assert.deepEqual(q.transcripts[0].attrs, { Notes: 'x', Sector: 'Retail' });
    assert.equal(ITW.parseAttributes(q, '').warnings[0].reason, 'The file is empty');
  });
});

describe('finding quotes and importing coding', () => {
  const p = sampleProject();
  const L = (q, ref) => { const r = ITW.locateQuote(p, q, ref ? tidOf(p, ref) : null); return [r.status, r.tid && pidOf(p, r.tid), r.from, r.to, r.elsewhere]; };
  test('exact quotes, with curly apostrophes and bracketed notes ignored', () => {
    assert.deepEqual(L('Measure first, definitely.', 'P01'), ['exact', 'P01', 30, 30, false]);
    assert.deepEqual(L('nobody’s budget actually goes down', 'P01'), ['exact', 'P01', 10, 10, false]);
    assert.deepEqual(L('[inaudible] and the supplier couldn\'t tell us', 'P05'), ['exact', 'P05', 17, 17, false]);
  });
  test('ellipsis-joined parts are found in order', () => {
    assert.deepEqual(L('Measure first ... with a name against it', 'P01'), ['exact', 'P01', 30, 31, false]);
    assert.deepEqual(L('Measure first… with a name against it', 'P01'), ['exact', 'P01', 30, 31, false]);
  });
  test('near-verbatim, paraphrased and missing quotes', () => {
    const near = ITW.locateQuote(p, 'Everyone could see it was faster, but turning faster into a number the board would accept was really hard.', tidOf(p, 'P02'));
    assert.deepEqual([near.status, near.score, near.from, near.to], ['near', 0.9474, 9, 9]);
    const para = ITW.locateQuote(p, 'Everyone could see it was quicker, but it was very hard to turn that into a number the board would accept.', tidOf(p, 'P02'));
    assert.deepEqual([para.status, para.score, pidOf(p, para.tid)], ['paraphrase', 0.6, 'P02']);
    const miss = ITW.locateQuote(p, 'Our auditors told us the savings figure was basically made up.', tidOf(p, 'P03'));
    assert.deepEqual([miss.status, miss.tid, miss.from, miss.elsewhere], ['missing', null, null, false]);
    assert.equal(ITW.locateQuote(p, '...', null).status, 'missing');
  });
  test('a quote found in a different transcript than the one referenced', () => {
    assert.deepEqual(L('Get the data sorted before you get excited about the model.', 'P05'), ['exact', 'P02', 28, 28, true]);
    assert.deepEqual(L('Get the data sorted before you get excited about the model.'), ['exact', 'P02', 28, 28, false]);
  });
  test('an ellipsis does not join words from opposite ends of an interview', () => {
    const r = ITW.locateQuote(p, 'Thanks for making time today ... Everything around it was.', tidOf(p, 'P01'));
    assert.notEqual(r.status, 'exact');
  });
  test('mapCodeName matches exactly, then by words, theme and keywords', () => {
    const m = (n, th) => ITW.mapCodeName(p, n, th);
    assert.deepEqual(m('NO BASELINE before the pilot!'), { code: 'c-no-baseline-before-the-pilot', score: 1, weak: false });
    assert.equal(m('No baseline measurement').code, 'c-no-baseline-before-the-pilot');
    assert.equal(m('Job security fears').code, 'c-worries-about-jobs');
    assert.equal(m('Integration with legacy systems', 'Technology').code, 'c-hard-to-connect-to-existing-systems');
    assert.deepEqual(m('Vendor lock-in'), { code: null, score: 0, weak: false });
    assert.deepEqual(m('the and of'), { code: null, score: 0, weak: false });
    assert.deepEqual(ITW.mapCodeName(ITW.newProject(), 'Anything'), { code: null, score: 0, weak: false });
  });
  test('mapCodeName flags a match on one shared word as weak, and ignores words most codes share', () => {
    ['Staff morale', 'Union concerns', 'Job security fears', 'No baseline measurement'].forEach((n) => assert.equal(ITW.mapCodeName(p, n).weak, true, n));
    assert.equal(ITW.mapCodeName(p, 'Integration with legacy systems').weak, false);
    assert.deepEqual(ITW.mapCodeName(p, 'Pilot design'), { code: null, score: 0, weak: false }, '"pilot" is in most codes, so it says nothing');
    assert.deepEqual(p.second.codeNames.filter((c) => c.weak).map((c) => c.name), ['Lack of ownership post-pilot', 'GDPR and confidentiality', 'Data quality and access',
      'Start small with a clear metric', 'Integration with legacy systems', 'Strategy came later']);
  });
  test('importOwnCoding places exact and near quotes, creates missing codes and reports the rest', () => {
    const q = withCodebook(project([['interview-01.txt', 'Sam: How was it?\nPriya: The data was a mess. Nobody owned it. Cost was high.\nSam: Why?\nPriya: Time and money, mostly.']]), 'Theme,Code\nT,Data not ready\nT,No owner\n');
    const r = ITW.importOwnCoding(q, 'Transcript,Theme,Code,Quote,Memo\nP01,,"Data not ready,No owner","The data was a mess. Nobody owned it.",m\nP01,Money,Cost,Time and money mostly,\n' +
      'P01,,No owner,Something nobody said in this interview at all,\nP01,,Cost,,\n');
    assert.deepEqual(r.results.map((x) => [x.line, x.code, x.status]), [[2, 'c-data-not-ready', 'exact'], [2, 'c-no-owner', 'exact'], [3, 'c-cost', 'exact'], [4, 'c-no-owner', 'missing']]);
    assert.equal(r.added, 3);
    assert.deepEqual(r.warnings.map((w) => [w.line, w.reason]), [[5, 'No quote in this row']]);
    assert.equal(ITW.themeById(q, ITW.codeById(q, 'c-cost').theme).name, 'Money');
    assert.deepEqual(q.segments.map((s) => [s.from, s.to, s.code, s.memo, s.origin]), [[1, 2, 'c-data-not-ready', 'm', 'imported'], [1, 2, 'c-no-owner', 'm', 'imported'], [5, 5, 'c-cost', '', 'imported']]);
  });
  test('a coding file with no quote column is refused with a warning', () => {
    const q = project([['interview-01.txt', 'Sam: How?\nPriya: Fine.']]);
    const r = ITW.importOwnCoding(q, 'Transcript,Code,Memo\nP01,Data,\n');
    assert.deepEqual([r.added, r.results, r.warnings[0].reason], [0, [], 'Needs a column of quotes and a column of codes (for example Quote and Code).']);
    assert.equal(ITW.parseCodingFile('').warnings[0].reason, 'The file is empty');
  });
  test('a coding file with no quote column is refused, not quietly read as a codebook', () => {
    const q = ITW.buildFromFiles([{ name: 'interview-01.txt', data: 'Sam: How?\nPriya: Fine.' }, { name: 'coding.csv', data: 'Transcript,Code,Memo\nP01,Data,\n' }], 'S');
    assert.deepEqual(q.codebook.codes, []);
    assert.deepEqual([q.log[1].kind, q.log[1].note, q.log[1].warnings[0].reason], ['coding', '0 excerpts placed', 'Needs a column of quotes and a column of codes (for example Quote and Code).']);
  });
  test('splitCodes keeps names from the codebook whole and splits lists of known codes', () => {
    const q = withCodebook(ITW.newProject(), 'Theme,Code\nT,Cost\nT,Owner\nT,"Cost, time and effort"\n');
    const cases = [['Cost, Owner', ['Cost', 'Owner']], ['Cost,Owner', ['Cost', 'Owner']], ['Cost; Owner', ['Cost', 'Owner']], ['Cost, time and effort', ['Cost, time and effort']],
      ['Cost | Owner\nNew one', ['Cost', 'Owner', 'New one']], ['Alpha, Beta', ['Alpha, Beta']], ['', []], ['  ', []]];
    cases.forEach(([cell, out]) => assert.deepEqual(ITW.splitCodes(q, cell), out, cell));
    assert.deepEqual(ITW.splitCodes(null, 'Cost, Owner; Data'), ['Cost, Owner', 'Data'], 'with no codebook only ; | and new lines split');
  });
  test('a second coder\u2019s cell listing two of your codes with a comma gives two codes', { todo: 'importSecondCoder calls parseCodingFile with no project, so "Cost, Owner" stays one code name and one of the two codes is lost' }, () => {
    const q = withCodebook(project([['interview-01.txt', 'Sam: How?\nPriya: Cost was high.\nSam: Why?\nPriya: No.']]), 'Theme,Code\nT,Cost\nT,Owner\n');
    ITW.importSecondCoder(q, 'Participant,Code,Quote\nP01,"Cost, Owner",Cost was high.\n', 'C');
    assert.deepEqual(q.second.items.map((i) => i.theirCode), ['Cost', 'Owner']);
  });
  test('a code name with a comma in it is not split when it is in the codebook', () => {
    const q = withCodebook(project([['interview-01.txt', 'Sam: How was it?\nPriya: Cost was high.\nSam: Why?\nPriya: No.']]), 'Theme,Code\nT,"Cost, time and effort"\n');
    ITW.importOwnCoding(q, 'Transcript,Code,Quote\nP01,"Cost, time and effort",Cost was high.\n');
    assert.deepEqual(q.codebook.codes.map((c) => c.name), ['Cost, time and effort']);
  });
  test('importSecondCoder keeps every quote with where it was found and maps their codes', () => {
    const s = p.second;
    assert.equal(s.name, 'Second coder');
    assert.equal(s.items.length, 43);
    assert.deepEqual(ITW.quoteCheck(p), { exact: 34, near: 2, paraphrase: 4, missing: 3, elsewhere: 0, total: 43 });
    assert.equal(Object.keys(s.codeMap).length, 14);
    assert.ok(Object.values(s.codeMap).every(Boolean));
    assert.equal(s.codeMap['Loss of executive sponsor'], 'c-sponsor-moved-on');
    const first = s.items[0];
    assert.deepEqual([first.line, first.ref, pidOf(p, first.refTid), first.theirCode, first.status, pidOf(p, first.tid)], [2, 'Interview 1', 'P01', 'No baseline measurement', 'exact', 'P01']);
    assert.equal(s.items.find((it) => it.quote.startsWith('Our auditors')).status, 'missing');
  });
});
