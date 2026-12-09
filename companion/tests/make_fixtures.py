"""Write the messy fixture folders used by the parity and unit tests.

Run from the repository root: python3 companion/tests/make_fixtures.py
The files are kept in the repository; this script documents how they were
made and lets them be rebuilt. Each folder stresses awkward real-world input:
byte order marks, Windows line endings, Windows-1252 bytes, quoted CSV
fields with commas and line breaks, a Word file, labels typed several ways,
Q:/A: labels, a CSV transcript, text with no speaker labels, quotes with
ellipses or in the wrong transcript, and code names nobody else uses.
"""

import io
import os
import shutil
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, 'fixtures')
STAMP = (2026, 3, 1, 12, 0, 0)


def write(folder, name, data):
    path = os.path.join(FIX, folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(data if isinstance(data, bytes) else data.encode('utf-8'))


def crlf(s):
    return s.replace('\n', '\r\n')


def docx(paragraphs):
    """A small Word file; each paragraph is raw run XML."""
    body = ''.join(p if p.startswith('<w:p') else '<w:p><w:r><w:t xml:space="preserve">' + p + '</w:t></w:r></w:p>'
                   for p in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats'
           '.org/wordprocessingml/2006/main"><w:body>' + body + '</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, text in (('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                            'package/2006/content-types"/>'), ('word/document.xml', doc)):
            info = zipfile.ZipInfo(name, date_time=STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, text)
    return buf.getvalue()


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, text in files:
            info = zipfile.ZipInfo(name, date_time=STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, text)
    return buf.getvalue()


def messy_one():
    f = 'messy-one'
    write(f, 'codebook.csv', '\ufeff' + crlf(
        'Theme,Code,Definition,Include when,Exclude when,Keywords,Colour\n'
        'Money,Cost of the tool,"Licence, set-up and running costs, as the participant describes them.",'
        '"Prices; quotes; ""too expensive""",Cost of staff time,cost; price; licence; expensive; money,Pink\n'
        'Money,Budget cycle,"Money arriving in the wrong year.\nSpans two lines.",,,budget; financial year; next round,purple\n'
        'Money,Cost of the tool,Duplicate row,,,,\n'
        ',,,,,,\n'
        'People,Trust in the output,People checking or not believing what the tool produced.,,,'
        'trust; check; checked; double-check; believe,\n'
        ',People/Fear of job loss,,,,jobs; replace; redundancy,\n'
        'Leadership,Sponsor left,The senior backer moved on.,,,sponsor; left; champion,Blue\n'
        'Leadership,Constructors on site,Builders and constructors mentioned.,,,constructors; builders,\n'))
    write(f, 'participants.csv', crlf(
        'Name;Role;Interview date;2024\n'
        'Jo Bloggs;Head of estates;3 March 2026;yes\n'
        'P2;Housing officer;2026-03-05;no\n'
        'Interview 3;IT lead;07/03/26;yes\n'
        'Ana Sousa;Data lead;10.03.2026;\n'
        'Raj;Finance director;12 Mar 2026;no\n'
        '"Nobody, Unknown";Ghost;1/1/2026;\n'))
    one = crlf(
        'Interview with Jo Bloggs\n'
        'Date: 3 March 2026\n'
        '\n'
        'Interviewer: Thanks for agreeing to talk, Jo. Could you start by telling me about your role?\n'
        'Jo Bloggs: I\u2019m head of estates at Harlow & Pike Partners, we look after about forty buildings. '
        'My manager, Priyanka, set up the AI pilot last year.\n'
        '\n'
        'JO BLOGGS: Honestly, the licence cost was the first problem\u2026 It was \u201ctoo expensive\u201d for what it did. '
        'Dr. Patel signed it off anyway, e.g. for the first year. We were no. 3 on the supplier\u2019s list. '
        'No. It wasn\u2019t cheap.\n'
        'Interviewer: Don\'t you think the price was worth it in the end?\n'
        'Jo: Not really. J. Smith from finance said the same. We hired a constructor. Then the builders checked '
        'everything twice.\n'
        'PHONE RINGS IN BACKGROUND\n'
        'Interviewer: And how did the team react, and what did the board think about the numbers when they finally '
        'saw them in the spring report?\n'
        'JB: The team didn\u2019t trust it, they double-checked every output, they rang the supplier, they rang IT, they '
        'asked me, they asked each other, and in the end they kept their own spreadsheets running alongside the tool '
        'for months, which meant nobody saved any time at all, and the board, when they saw the numbers in the spring, '
        'just asked why we were paying for two systems when one of them was a spreadsheet that cost nothing.\n'
        '[inaudible 00:04:10]\n'
        'Interviewer: That\'s really interesting, because a lot of people I\'ve spoken to have said something similar '
        'about running things in parallel, about not trusting the output, and I wonder whether part of the problem is '
        'that the pilot was set up without anyone asking the team what they actually needed from it in the first '
        'place. Would you say that was true for you?\n'
        'Jo Bloggs: Partly. You can email me at jo.bloggs@harlowpike.example or ring 01632 960 123. Our office is at '
        'SW1A 1AA. See www.harlowpike.example/estates. The caf\u00e9 downstairs is where we met. Odd byte here: \x81.\n')
    write(f, 'transcripts/Interview 1 - Jo Bloggs.txt', _cp1252(one))
    write(f, 'transcripts/p2 q and a.txt', '\ufeff' + crlf(
        'Participant 2 \u2013 typed notes\n'
        '\n'
        '00:00:05\n'
        'Q: What does your organisation do?\n'
        'A: We\u2019re a housing association with 3,000 homes. I joined Brookfield Housing in 2019.\n'
        '(00:01:10) Q: How was the pilot funded?\n'
        'A: From a one-off innovation pot. The budget ran out at the end of the financial year, so it stopped.\n'
        '> Q: Who owned it afterwards?\n'
        '> A: Nobody, really... the sponsor left in May and his replacement wasn\u2019t interested.\n'
        '- Q: Wouldn\u2019t you say that was the main reason?\n'
        '- A: It\u2019s one reason. Mr. Jones, our chair, would say cost.\n'
        '[crosstalk]\n'
        'Q: Anything else?\n'
        'A: No.\n'))
    write(f, 'transcripts/interview-03.csv', crlf(
        'Speaker,Start time,Text\n'
        'Researcher,0:00:04,"Thanks for coming. First, what\'s your job?"\n'
        '7,0:00:09,"I run the IT service desk, mostly incidents, changes and, these days, the AI chatbot."\n'
        'Researcher,0:00:20,"Tell me about the chatbot, then.\nTake your time."\n'
        '7,0:00:31,"It answered password resets. Our colleague Marek built it, he\'s left now, and nobody else '
        'understands it."\n'
        'Researcher,,\n'
        '7,1:02,"The licence renewal is next month; the budget isn\'t there."\n'
        'Researcher,1:15,Is there anything you\'d change?\n'
        '7,1:20,"Yes, I\'d ask the team first."\n'))
    run = '<w:r><w:t xml:space="preserve">{}</w:t></w:r>'
    write(f, 'transcripts/focus group notes.docx', docx([
        'Focus group notes (Kingsmere site)',
        'Moderator: Welcome, everyone. What happened with the scheduling tool?',
        '<w:p><w:r><w:t>Sam Patel: It kept double-booking rooms.</w:t></w:r><w:r><w:tab/></w:r>'
        '<w:r><w:t>Twice in one week.</w:t></w:r></w:p>',
        'Lee Wong: We stopped trusting it &amp; went back to the paper diary.',
        '<w:p/>',
        '<w:p><w:r><w:t>Moderator: Why?</w:t></w:r><w:r><w:br/></w:r><w:r><w:t>Take a moment.</w:t></w:r></w:p>',
        'Sam: Because nobody owned it &#8211; the sponsor &quot;moved on&quot; &lt;again&gt;.',
        '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">Lee Wong: '
        '</w:t></w:r>' + run.format('Exactly. I&apos;d add that the data wasn&#39;t clean either.') + '</w:p>',
        'Sam Patel: And the licence was dear.',
        'Moderator: Thank you both.']))
    write(f, 'transcripts/memo from site visit.txt',
          'Notes from the site visit, typed up afterwards.\n\nThe team said the tool was hard to trust. They checked\n'
          'every output by hand, which took longer than before.\n\n\nNobody could say who owned it after the pilot '
          'ended. The sponsor had left!\n')
    write(f, 'transcripts/interview 6.vtt',
          'WEBVTT\nKind: captions\n\nNOTE This was exported from a meeting tool.\n\n1\n00:00:01.000 --> 00:00:04.000\n'
          'Interviewer: Hello and thanks for joining.\n\n2\n00:00:04.500 --> 00:00:09.000\n'
          'Ana Sousa: Thanks. I&apos;m the &quot;data lead&quot; here.\n\n3\n00:00:09.000 --> 00:00:12.000\n'
          'I look after reporting.\n\n4\n00:00:12.500 --> 00:00:15.000 align:start\n<v Interviewer>What went wrong with '
          'the pilot?</v>\n\n5\n00:00:15.000 --> 00:00:19.250\n<v.loud Ana Sousa>The data wasn\'t ready, honestly.</v>'
          ' We had to clean it first.\n\n6\n00:00:20.000 --> 00:00:21.000\n<v Interviewer><c.yellow>Thanks.</c></v>\n')
    write(f, 'transcripts/Interview 7.srt', crlf(
        '1\n00:00:01,000 --> 00:00:03,500\nSo what happened next?\n\n2\n00:00:04,000 --> 00:00:08,000\n'
        'We ran out of money, basically.\nThen it stopped.\n\n3\n00:00:09,000 --> 00:00:10,000\n\n'))
    write(f, 'transcripts/otter export 8.txt',
          'Kim Lowe started transcription\n\nKim Lowe  0:02\nShall we begin? What\'s your role?\n\nRaj Mehta  0:05\n'
          'I\'m the finance director. We trialled an invoice tool.\n\nKim Lowe  0:15\nAnd did it work?\n\n'
          'Raj Mehta  1:02:03\nPartly. The CFO, Daniel, liked it, but it needed a budget line we didn\'t have.\n\n'
          'Kim Lowe stopped transcription\n')
    write(f, 'bundle.zip', zipped([('inside/extra interview.txt', 'Interviewer: Hello?\nPat: Hi.\nInterviewer: Bye.\n'
                                    'Pat: Bye.\n')]))
    write(f, 'coding.csv', '\ufeff' + crlf(
        'Transcript,Code,Quote,Memo\n'
        'Interview 1 - Jo Bloggs.txt,Cost of the tool,"\u201cHonestly, the licence cost was the first problem\u2026 It was '
        '\u201ctoo expensive\u201d for what it did.\u201d",Strong quote\n'
        'P1,Trust in the output; Fear of job loss,"The team didn\u2019t trust it, they double-checked every output",\n'
        'p2 q and a.txt,Budget cycle,"From a one-off innovation pot... so it stopped.",ellipsis\n'
        'Interview 3,Sponsor left,"the sponsor left in May and his replacement wasn\'t interested",wrong transcript\n'
        'interview-03.csv,"Cost of the tool,Budget cycle","The licence renewal is next month; the budget isn\'t there.",\n'
        'P05,Trust in the output,"We stopped trusting it and went back to the paper diary",paraphrase\n'
        'P06,Data quality,"The data wasn\'t ready, honestly.",new code\n'
        ',Brand new code,"This sentence appears nowhere at all in any transcript whatsoever.",missing\n'
        'P07,,"We ran out of money, basically.",\n'
        'P08,Budget cycle,,\n'))
    write(f, 'second.csv', crlf(
        'Participant,Theme,Code,Supporting quote\n'
        'Interview 1,Money,Cost,"Honestly, the licence cost was the first problem"\n'
        'Interview 1,People,Trust issues,"The team didn\'t trust it, they double-checked every output, they rang the '
        'supplier"\n'
        'Interview 2,Money,Budget timing,"The budget ran out at the end of the financial year, so it stopped."\n'
        'Interview 3,Leadership,Sponsor departure,"the sponsor left in May"\n'
        'Interview 5,People,Staff stopped trusting the tool,"We stopped trusting it & went back to the paper diary."\n'
        'Interview 6,Data,Dirty data,"The data wasn\'t ready \u2026 We had to clean it first."\n'
        'Interview 8,Mystery,Totally unrelated thing,"Partly. The CFO liked it but there was no budget line"\n'
        'Interview 8,Leadership,Constructor problems,"We hired a constructor"\n'
        'Interview 4,People,Fear of losing jobs,This quote was invented and is not in any transcript at all.\n'))


def _cp1252(s):
    """Windows-1252 bytes, letting the undefined byte 0x81 through as itself."""
    return b''.join(bytes([0x81]) if c == '\x81' else c.encode('cp1252') for c in s)


def messy_two():
    f = 'messy-two'
    write(f, 'codes.csv', 'Codes:\nBarriers:\n  - Cost\n  - Time pressure\n  * Old systems\nEnablers > Leadership\n'
                          'Enablers > Training, support and coaching\n\u2022 Peer support\n#Other\nUnsorted thing\n')
    write(f, 'people.csv', 'ID,Gender,Sector\nP12,F,Retail\nInterview 6,M,Health\nTom Reed,M,Finance\n'
                           'Maria,F,Health\nJo Fry,F,Insurance\n\u00dcnal,M,Retail\n')
    write(f, 'participant_12 interview.md',
          '# Interview with participant 12\n\n**Interviewer:** Thanks for joining. What\'s your role?\n\n'
          '**Tom Reed:** I manage the call centre at Fenwick Mutual. It\'s about 200 staff.\n\n## Part two\n\n'
          '**Interviewer:** What got in the way?\n\n**Tom Reed:** Cost, mostly! The quote was \u00a340k a year... and '
          'time. Nobody had time to learn it.\n\n__Interviewer__: Anything else?\n\n- **Tom Reed:** Old systems. Our CRM '
          'is from 2009 (seriously).\n\n> **Interviewer:** Thank you.\n')
    write(f, 'interview 12 (copy).txt',
          'Speaker 1: OK, recording now. Can you hear me?\nSpeaker 2: Yes. Fine.\nSpeaker 1: Tell me about the pilot, '
          'and did it work, and what would you change?\nSpeaker 2: It worked for a while. Then the champion left, and it '
          'drifted.\nSpeaker 1: Presumably the cost was a factor?\nSpeaker 2: Not really. Time was the issue; nobody had '
          'any. That was \U0001f44d honest.\n')
    write(f, 'meet-recording 3.txt',
          'Meeting recording 3\n00:00:00\n\nAlex Kerr: Hi Jo, shall we start?\nJo Fry: Sure. I lead the claims team at '
          'Northgate Insurance.\n00:01:30\n\nAlex Kerr: What happened with the pilot?\nJo Fry: The AI summaries were fine, '
          'but the risk committee took four months to sign it off. Then the budget had gone.\nAlex Kerr: Wouldn\'t you '
          'agree that\'s mostly a governance problem, right?\nJo Fry: Mostly, yes.\n')
    write(f, 'transcript_P4.txt',
          'I: How did the rollout go?\nR: Badly. Cost was the main issue.\nI: Why?\nR: The supplier doubled the price. '
          'I was furious, and I said so.\nI: Did anyone check the contract?\nR: No.\n')
    write(f, 'p5.vtt',
          'WEBVTT\n\n00:01.000 --> 00:03.000\n<v.first.loud Maria Gomez>Hi, I\'m Maria &amp; I run the clinic.</v>\n\n'
          '00:03.500 --> 00:06.000\n<v Interviewer>What held the pilot back?</v>\n\n00:06.000 --> 00:12.000\n'
          '<v Maria Gomez>Time. Old systems. Training, too \U0001f642 if I\'m honest.</v>\n\n'
          '00:12.000 --> 00:13.000\n<v Interviewer>Thanks.</v>\n')
    write(f, 'Interview 6 notes.txt', crlf(
        'Int: Thanks, Sarah. What is your role?\n'
        'Dr Sarah Ng: I lead the outpatient service at St. Aldric\'s Hospital.\n'
        'Interviewer: And the pilot?\n'
        'SARAH NG: It was a triage tool. Leadership backed it at first.\n'
        'Interviewer: What changed?\n'
        'Sarah: Our chief executive left. The new one wanted savings, e.g. fewer agency staff.\n'
        'Interviewer: Did training help?\n'
        'SN: Some.\n'
        'Dr Sarah Ng: Peer support helped more than training, honestly.\n'))
    write(f, 'blank.txt', '\r\n   \r\n')
    write(f, 'Interview 2 \u2013 \u00dcnal \u015eahin.txt',
          'Interviewer: Could you describe your role?\n\u00dcnal \u015eahin: I run a small chain of shops. '
          'Old systems everywhere.\nInterviewer: Did the tool help?\n\u00dcNAL \u015eAH\u0130N: Not much. The cost was '
          'too high, and time was short.\n')
    write(f, 'a-my-coding.csv',
          'File;Node;Coded text;Comments\n'
          'participant_12 interview.md;Cost;"Cost, mostly! The quote was \u00a340k a year... and time.";\n'
          'participant_12 interview.md;Old systems;"Old systems. Our CRM is from 2009";\n'
          'meet-recording 3.txt;Leadership;"the risk committee took four months to sign it off";\n'
          'transcript_P4.txt;Cost;"The supplier doubled the price.";memo with; semicolon\n'
          'p5.vtt;Time pressure|Old systems;Time. Old systems.;\n'
          'Interview 6 notes.txt;Peer support;Peer support helped more than training, honestly.;\n'
          'Interview 6 notes.txt;Leadership;Our chief executive left.;\n'
          'Interview 2;Cost;The cost was too high, and time was short.;\n'
          'interview 12 (copy).txt;Leadership;Then the champion left, and it drifted.;\n')
    write(f, 'b-colleague.csv',
          'Case,Category,Sub theme,Extract\n'
          'P12,Barriers,cost,"Cost, mostly!"\n'
          'Interview 3,Barriers,Costs,"risk committee took four months"\n'
          'Interview 4,Barriers,Pricing,"The supplier doubled the price. I was furious"\n'
          'Interview 5,Barriers,Old IT,"Time. Old systems. Training, too"\n'
          'Interview 6,Enablers,Leaders,"Our chief executive left"\n'
          'Interview 6,Enablers,Colleagues helping,"Peer support helped more than training"\n'
          '\u00dcnal,Barriers,Cost,"cost was too high"\n'
          'Interview 9,Barriers,Weather,"It rained a lot that year"\n')


def messy_three():
    """UTF-16 files, header lines saying who is who, footers and headings, cue
    files with no header, hex entities, newer date forms, pasted codebooks,
    comma-separated codes, a table with codes but no quotes, weak matches."""
    f = 'messy-three'
    write(f, 'interview 1 utf16.txt', b'\xff\xfe' + (
        'Interviewer: Sam Ellery\nParticipant: Priya Lund\n\nSam Ellery: Thanks for joining. What went wrong?\n'
        'Priya Lund: (00:00:12) The pilot ended and nobody owned it. Did I. Smith help? No.\n## Part two\n'
        'Sam Ellery: And the money?\nPriya Lund: The budget had gone by October. \u0100dam from finance agreed.\n'
        'Meeting ended after 12 minutes\n').encode('utf-16-le'))
    write(f, 'interview 2 utf16be.txt', b'\xfe\xff' + (
        'Q: (00:01:05) Who paid for it?\nA: (00:01:09) Innovation money, etc. Then it ran out.\n'
        'Q: Did you get a second year?\nA: No, and I\u2019m still annoyed about it.\nEnd of transcript.\n')
          .encode('utf-16-be'))
    write(f, 'captions 3.txt', '1\n00:00:01,000 --> 00:00:04,000\nLee Wong: The licence cost too much.\n\n'
                               '2\n00:00:04,000 --> 00:00:08,000\nand one more point: the data was a mess.\n\n'
                               '3\n00:00:08,500 --> 00:00:10,000\nModerator: Thanks?\n\n'
                               '4\n00:00:10,000 --> 00:00:12,000\nLee Wong: Fine.\n')
    write(f, 'captions 4.txt', '00:00:01.000 --> 00:00:03.000\nJo Fry: We started with one depot.\n\n'
                               '00:00:03.000 --> 00:00:06.000\nnote to self: check the dates.\n')
    write(f, 'notes 5.docx', docx([
        'Interviewer: What did the team say&#x3F;',
        'Ana O&#x2019;Brien: It was &#x201C;fine&#x201D; &#128512; but slow &#1114112; and &#x110000; too.',
        'Interviewer: Anything else?',
        'Ana O&#x2019;Brien: Will McDonald and Anne-Marie Cole ran it. I will check with Jo. Email ANA@NORTH.EXAMPLE.',
        'Interviewer: Thanks.']))
    write(f, 'interview6.md', '# Interview 6\n\nInterviewer: How did it start?\n\nInterviewer: Take your time.\n\n'
                              'Dana Whitfield: At Harlow Logistics we started small. I joined Brook & Vale later.\n\n'
                              '### Notes\n\nInterviewer: Thanks.\n')
    write(f, 'blank-pk.txt', b'PK\x03\x04 this is text that happens to start like a zip\n')
    write(f, 'codes.csv', 'Codes\n## Barriers\n1. Cost\n2) Time pressure\nEnablers\n  - Leadership\n'
                          '+ Training, support and coaching\nPeople:\nTrust\nPeople > Fear of job loss\n')
    write(f, 'participants.csv', 'Name,Interview date,Sector\nPriya Lund,14th October 2026,Health\n'
                                 'P2,"October 15, 2026",Retail\nLee Wong,10/25/2026,Retail\nJo Fry,31/02/2026,Health\n'
                                 'Ana,2026-13-01,Retail\nDana Whitfield,3 Sept. 2026,Health\nUnknown,1/1/2026,None\n')
    write(f, 'coding.csv', 'Transcript,Code,Quote,Memo\n'
                           'P1,"Cost, Time pressure","The budget had gone by October.",first\n'
                           'P1,Cost; Leadership,"The budget had gone by October.",second\n'
                           'P2,"Training, support and coaching","Innovation money, etc.",\n'
                           'P1,Leadership,"Thanks for joining ... nobody owned it",far gap\n'
                           'P6,Leadership,"At Harlow Logistics we started small.",\n')
    write(f, 'second.csv', 'Participant,Theme,Code,Supporting quote\n'
                           'P1,Barriers,"Cost, Time pressure","The budget had gone by October."\n'
                           'P1,Enablers,Ownership,"The pilot ended and nobody owned it."\n'
                           'P2,Barriers,Money,"Innovation money"\n'
                           'P6,Enablers,Leading from the top,"we started small"\n')
    write(f, 'z-codes-only.csv', 'Transcript,Code\nP1,Cost\nP2,Leadership\n')
    # An interview guide as a table: a row with no question, a question with
    # a comma in it, and one asked in different words in each interview.
    write(f, 'topic_guide.csv', crlf('Section,Question,Notes\nOpening,What went wrong with the pilot?,\n'
                                     'Money,"Who paid for it, and for how long?",probe the second year\n'
                                     'Money,,ask only if time\nPeople,What did the team say about it?,\n'
                                     'Start,How did the work start?,\nClose,Is there anything else?,\n'))


def messy_four():
    """For searching: an emoji before a match (offsets in UTF-16 units),
    sentences long enough to be shortened either side, names inside the
    context, curly apostrophes, accents, word endings, phrases across case,
    interviewer turns that match, and coding already on some hits."""
    f = 'messy-four'
    write(f, 'interview 1.txt',
          'Interviewer: How was the budget at the start of the pilot, and who held it?\n'
          'Dana Whitfield: Honestly \U0001F600 the budget was small. The business case was written after we had '
          'already spent most of the money on licences, consultants and a very long procurement exercise, which '
          'Dana Whitfield still regrets, and the BUDGET never recovered from that.\n'
          'Interviewer: And the funding after that?\n'
          'Dana Whitfield: Funding came from Harlow Logistics for one year only. We measured nothing; '
          'measurement was an afterthought and measuring later was impossible.\n')
    write(f, 'interview 2.md',
          '**Interviewer:** Did the board trust the data?\n\n'
          '**Zo\u00eb Hart:** The board\u2019s trust was low. Zo\u00eb\u2019s team trusted the data more than the '
          'board did, because the data-driven reports were checked twice.\n\n'
          '**Interviewer:** What was the business case?\n\n'
          '**Zo\u00eb Hart:** Our Business Case\u2019s numbers were rough. The caf\u00e9 budgets, the '
          'r\u00e9sum\u00e9 of costs and the 2026 data all came late.\n')
    write(f, 'interview 3.vtt',
          'WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v Sam Ellery>What about measuring the benefits?\n\n'
          '00:01:05.000 --> 00:01:09.000\n<v Lee Wong>We measure everything now: data, budgets, '
          'trust. Data first. Database second.\n\n'
          '00:02:10.000 --> 00:02:20.000\n<v Lee Wong>Nothing here matches any of the searches at all, so this '
          'sentence should never come back.\n')
    write(f, 'codebook.csv', 'Theme,Code,Keywords\nMoney,Funding,budget; funding\nEvidence,No baseline,measure\n'
                             'Trust,Trust in data,trust; data\n')
    write(f, 'coding.csv', 'Transcript,Code,Quote\nP1,Funding,the budget was small\n'
                           'P2,Trust in data,The board\u2019s trust was low.\n'
                           'P3,No baseline,We measure everything now\n')


def main():
    for folder in ('messy-one', 'messy-two', 'messy-three', 'messy-four'):
        shutil.rmtree(os.path.join(FIX, folder), ignore_errors=True)
    messy_one()
    messy_two()
    messy_three()
    messy_four()


if __name__ == '__main__':
    main()
