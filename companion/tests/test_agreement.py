"""The Python model must agree with src/model.js field by field.

Runs `node ../tests/dump_model.js`, builds the same dump in Python from the same
inputs (tests/sample_inputs.js, the messy case and the second applicant in
tests/fixtures/second-applicant, with and without funding) and compares them.
Skipped when Node.js is not installed.
"""

import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.dirname(HERE)
ROOT = os.path.dirname(COMPANION)
sys.dont_write_bytecode = True  # keep companion/ free of __pycache__
sys.path.insert(0, COMPANION)

from final_call import model as FC  # noqa: E402


def read(*parts: str) -> str:
    """A data file exactly as Node's readFileSync(..., 'utf8') gives it (line ends untouched)."""
    with open(os.path.join(ROOT, *parts), encoding='utf-8', newline='') as fh:
        return fh.read()


def sample_inputs() -> dict:
    """The bundled sample, read the way tests/sample_inputs.js reads it."""
    manifest = json.loads(read('data', 'sample', 'manifest.json'))
    return {
        'asOf': manifest['asOf'],
        'pages': [{'name': n, 'text': read('data', 'sample', 'pages', n)} for n in manifest['pages']],
        'tracker': read('data', 'sample', 'my-tracker.csv'),
        'referees': read('data', 'sample', 'referees.csv'),
        'profile': json.loads(read('data', 'sample', 'profile.json')),
        'drafts': [{'name': n, 'text': read('data', 'sample', 'drafts', n), 'programmes': keys} for n, keys in manifest['drafts'].items()],
        'done': manifest['done'],
    }


def messy_inputs() -> dict:
    """The messy case from tests/dump_model.js (messyInputs)."""
    s = sample_inputs()
    return {
        'asOf': '2026-12-20T18:30',
        'pages': [{'name': 'page-pasted-from-browser.txt', 'text': read('data', 'messy', 'page-pasted-from-browser.txt')},
                  {'name': 'eastreach-saved-as-single-file.mhtml', 'text': read('data', 'messy', 'eastreach-saved-as-single-file.mhtml')}] + s['pages'][:4],
        'tracker': read('data', 'messy', 'tracker-excel-semicolons.csv'),
        'referees': 'Dr Jane Example - dissertation supervisor - jane@example.ac.uk\nSam Boss; line manager at my internship; America/New_York\nProf. Lee Wong, module convenor',
        'profile': {'name': 'Alex Test', 'timeZone': 'America/New_York', 'homeCountry': 'United Kingdom', 'needFunding': False, 'aim': 'earliest', 'rollingDays': 14,
                    'degree': {'classification': '', 'percent': 64, 'gpa': '', 'predicted': False, 'englishTaught': False, 'country': 'India'},
                    'english': {'test': 'IELTS', 'overall': 6.5, 'components': {'listening': 7, 'reading': 6.5, 'writing': 6, 'speaking': 6.5}, 'date': '2025-11-01'},
                    'tests': {'gre': True}, 'busy': []},
        'drafts': [{'name': 'eastreach.md', 'text': s['drafts'][0]['text'].replace('Aldermoor', 'Eastreach'), 'programmes': ['eastreach', 'rhinemark']}],
        'done': ['lowmont:referees'],
    }


DOCX_XML = ('<w:p><w:r><w:t>Dear</w:t></w:r><w:r><w:t xml:space="preserve"> committee,</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>A&amp;B</w:t><w:tab/><w:t>c</w:t><w:br/><w:t>d</w:t></w:r></w:p>')


def extras() -> dict:
    """The functions added in the refinement loops, on the fixed inputs of extras() in tests/dump_model.js."""
    as_of = {'y': 2026, 'm': 12, 'd': 2}
    before = FC.read_programme({'name': 'aldermoor-msc-ai-for-business.html', 'text': read('data', 'sample', 'pages', 'aldermoor-msc-ai-for-business.html')}, as_of, {'userZone': 'Europe/London'})
    after = FC.read_programme({'name': 'aldermoor-msc-ai-for-business-resaved.html', 'text': read('data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html')}, as_of, {'userZone': 'Europe/London'})
    before['status'] = 'drafting'
    sample = FC.build_project(sample_inputs())['project']
    return {
        'busy': FC.busy_from_ics(read('data', 'sample', 'exam-timetable.ics')),
        'busyUtc': FC.busy_from_ics('BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20270114T233000Z\nDTEND:20270115T013000Z\nSUMMARY:Online exam\nEND:VEVENT\nEND:VCALENDAR', 'Asia/Singapore'),
        'docx': FC.docx_xml_to_text(DOCX_XML),
        'utf8': FC.utf8_decode([0x43, 0x61, 0x66, 0xc3, 0xa9, 0xff, 0xe2, 0x82, 0x41, 0xf0, 0x9f, 0x8e, 0x93]),
        'same': [FC.same_programme(before, after), FC.same_programme(before, before)],
        'compare': FC.compare_programs(before, after),
        'reread': FC.apply_reread(before, after, '2026-12-20'),
        'tailor': [FC.tailor_plan(sample['drafts'][0]['text'], p, sample['programmes']) for p in sample['programmes']],
        'paragraphs': [FC.paragraphs_of('one\ntwo'), FC.paragraphs_of('one\n\ntwo\nmore'), FC.paragraphs_of('  ')],
    }


def rnd(x):
    return x if x is None else FC.js_round(x * 1000) / 1000


def dump(inputs: dict) -> dict:
    """The same structure as dump() in tests/dump_model.js."""
    built = FC.build_project(inputs)
    project, report = built['project'], built['report']
    a = FC.analyse(project)

    def draft_check(c):
        out = {'words': c['words'], 'chars': c['chars'], 'charsNoSpaces': c['charsNoSpaces'], 'limitState': c['limitState'], 'over': rnd(c['over'])}
        if 'measure' in c:
            out['measure'] = rnd(c['measure'])
        out.update({k: c[k] for k in ('leftovers', 'placeholders', 'mentionsOwn', 'topics', 'missingTopics')})
        return out
    return FC.jsonable({
        'report': report,
        'programmes': project['programmes'],
        'referees': project['referees'],
        'drafts': [{'id': d['id'], 'name': d['name'], 'programmeIds': d['programmeIds']} for d in project['drafts']],
        'offers': [{'programmeId': o['programmeId'], 'arrival': o['arrival']} for o in FC.compare_offers(a)],
        'chaseMails': [FC.decision_chase_email(it['p'], it['arrival'], project['profile']) for it in a['items'] if it['arrival']],
        'items': [{
            'arrival': it['arrival'],
            'id': it['p']['id'], 'bindingMs': it['bindingMs'], 'kind': it['deadline']['kind'], 'short': it['deadline']['short'], 'reason': it['deadline']['reason'], 'audience': it['deadline']['audience'],
            'alternatives': [x['ms'] for x in it['deadline']['alternatives']], 'fundingSeparate': [x['ms'] for x in it['deadline']['fundingSeparate']],
            'checks': [{'key': c['key'], 'level': c['level'], 'text': c['text']} for c in it['checks']], 'refIds': it['refIds'], 'refShort': it['refShort'], 'refDueMs': it['refDueMs'],
            'tasks': [{k: t[k] for k in ('id', 'day', 'title', 'detail', 'done', 'overdue')} for t in it['tasks']],
            'drafts': [draft_check(d['check']) for d in it['drafts']],
        } for it in a['items']],
        'summary': a['summary'],
        'weeks': a['weeks'],
        'refPlans': [{'id': r['referee']['id'], 'load': r['load'], 'late': r['late'], 'entries': r['entries']} for r in a['referees']],
        'letters': FC.referee_letters(a, project['profile']),
        'statements': a['statements'],
        'documents': [{'key': r['key'], 'needed': r['needed'], 'have': r['have'], 'cells': sorted(r['cells'])} for r in a['documents']],
        'ics': FC.to_ics(project, a)['text'],
        'trackerCSV': FC.tracker_csv(project, a),
        'tasksCSV': FC.tasks_csv(project, a),
        'documentsCSV': FC.documents_csv(project, a),
        'digest': FC.week_digest(project, a, 7),
        'markdown': FC.pack_markdown(project, a),
        'eml': FC.to_eml({'name': 'Hana Nov\u00e1kov\u00e1', 'email': 'h@example.com'}, 'Reference request', 'Dear Hana,\nThanks'),
        'extras': extras(),
    })


SECOND = ('tests', 'fixtures', 'second-applicant')


def second_inputs(need_funding: bool) -> dict:
    """The second applicant (tests/fixtures/second-applicant), built as secondInputs() in tests/dump_model.js builds it."""
    profile = json.loads(read(*SECOND, 'profile.json'))
    profile['needFunding'] = need_funding
    pages = [{'name': f, 'text': read(*SECOND, 'pages', f)} for f in sorted(os.listdir(os.path.join(ROOT, *SECOND, 'pages')))]
    return {'asOf': '2026-12-02T09:00', 'pages': pages, 'tracker': read(*SECOND, 'applications.csv'), 'referees': read(*SECOND, 'referees.csv'), 'profile': profile}


def docx_fixture_text(*parts: str) -> str:
    with zipfile.ZipFile(os.path.join(ROOT, *parts)) as z:
        return FC.docx_xml_to_text(z.read('word/document.xml').decode('utf-8'))


SUBJECTS = ['Master of Science in Environmental Economics', 'Master of Data Science', 'MSc Behavioural Science', 'MPhil in Development Studies (full time)', 'MSc',
            "Master's in Public Policy", 'MA (Hons) History of Art', 'M.Sc. Physics', 'PGCert. Teaching and Learning', 'Master of Business Administration (MBA)', 'MSc in  Applied\nStatistics', '', None,
            'Master of Public Health', 'Master of Science', 'Masters in Law and Finance', 'M.A. English Literature', 'MSc.Finance', 'Master of Arts in Arts', 'MEd Education Leadership', 'Masters']
# tables: a two-column list of facts, a table with a header row, a blank line inside a table, and rounds with their dates (TABLES in tests/dump_model.js)
TABLES = [
    '# MSc Test Studies\nKelda University, Leeds, United Kingdom\n\n| References | Two academic references |\n| Deadline | 15 January 2027 |\n| Decision | by 1 March 2027 |\n',
    'MSc Example Studies\nExample University, United Kingdom\n\n| Requirement | Detail |\n|---|---|\n| Degree | Upper second-class honours (2:1) |\n| English | IELTS 6.5 overall with 6.0 in each part |\n'
    '| References | Two academic references |\n| Statement | Personal statement of up to 800 words |\n| Deadline | 15 January 2027 |',
    'MSc Gap Studies\nGap University, United Kingdom\n\nRound | Closes | Offers released\nPriority | 8 January 2027 | 5 February 2027\n\nMain | 31 March 2027 | 30 April 2027\nApply online.\nFunding | Scholarship deadline\nAward | 15 December 2026',
    'MSc Rounds\nRound University, Canada\n\n| Round | Closes |\n| Priority | 8 January 2027 |\n| Decision | 5 March 2027 |\n| Interview | 20 February 2027 |\n| Start | 6 September 2027 |',
]
LETTER = ('Dear Admissions Committee,\n\nPersonal statement: MSc Applied AI\n\nI want to build tools that help small charities.\n\nAt Aldermoor I led a data project for a food bank.\n\n'
          'My career goal is to lead an analytics team.\n\nThank you for considering my application.\n\nYours faithfully,\n\nAlex Morrow')


def drafting(inputs: dict) -> dict:
    """Linking drafts to programmes and cut plans that keep greetings, titles and sign-offs (drafting() in tests/dump_model.js)."""
    progs = FC.build_project(inputs)['project']['programmes']
    soi = read(*SECOND, 'drafts', 'coldwater-statement-of-intent.txt')
    docx = docx_fixture_text(*SECOND, 'drafts', 'tavistrand-personal-statement.docx')
    sample = FC.build_project(sample_inputs())['project']['programmes']
    return FC.jsonable({
        'subjects': [FC.subject_of(t) for t in SUBJECTS] + [FC.subject_of(p['title']) for p in progs],
        'guesses': [FC.guess_draft_programmes(n, t, progs) for n, t in [('coldwater-statement-of-intent.txt', soi), ('my statement.txt', soi), ('tavistrand-personal-statement.docx', docx),
                                                                         ('draft.docx', docx), ('notes.txt', 'Nothing about any of them.'), ('', ''), ('PENNOCK final.md', ''),
                                                                         ('statement.txt', 'Environmental Economics, environmental economics and Data Science.')]],
        'tailor': [[FC.tailor_plan(soi, p, progs), FC.tailor_plan(docx, p, progs)] for p in progs],
        'tables': [FC.read_programme({'name': 'table.md', 'text': text}, {'y': 2026, 'm': 12, 'd': 2}, {'userZone': 'Europe/London'}) for text in TABLES],
        'frames': [FC.tailor_plan(LETTER, sample[0], sample), FC.tailor_plan('Title only\n\nAnother short line', sample[0], sample),
                   FC.tailor_plan('To whom it may concern,\n\nOne real sentence here.', sample[1], sample),
                   FC.tailor_plan('Kind regards, and thanks again for all your help with the application this year.\n\nBody text ends here.\n\nBest\n\nA. Morrow', sample[2], sample)],
    })


THIRD = ('tests', 'fixtures', 'third-applicant')


def third_profile(need_funding) -> dict:
    profile = json.loads(read(*THIRD, 'profile.json'))
    if need_funding is not None:
        profile['needFunding'] = need_funding
    return profile


def third_inputs(need_funding) -> dict:
    """The third applicant (tests/fixtures/third-applicant), as thirdInputs() in tests/dump_model.js."""
    pages = [{'name': f, 'text': read(*THIRD, 'pages', f)} for f in sorted(os.listdir(os.path.join(ROOT, *THIRD, 'pages')))]
    return {'asOf': '2026-12-02T09:00', 'pages': pages, 'tracker': read(*THIRD, 'tracker.csv'), 'referees': read(*THIRD, 'referees.csv'), 'profile': third_profile(need_funding)}


def third_variant_inputs(need_funding) -> dict:
    return {'asOf': '2026-12-02T09:00', 'pages': [{'name': 'brindlewood-priority-dec15.html', 'text': read(*THIRD, 'variants', 'brindlewood-priority-dec15.html')}],
            'profile': third_profile(need_funding)}


# Loop 8 readings on small inputs (LOOP8_PAGES, ZONE_CSV and loop8() in tests/dump_model.js)
LOOP8_PAGES = [
    'MSc Test Finance\nTest University, Galway, Ireland\nApplications close 15 March 2027 at 17:00 IST.\nFAQ\nQ: How many references do I need?\nA: Two.\nHow do I apply?\n'
    'Late applications may be considered until 30 June 2027 if places remain.',
    'Master of Public Policy\nTest College, Ohio\nThe office is closed for the holiday on November 26, 2026.\nApplications are due February 1, 2027 at 11:59 pm central time.\n'
    'The final closing date for all applicants is March 1, 2027.\nStatement of purpose: two pages, double-spaced. Describe the problem you want to work on.',
    'MSc Policy\nWelcome to Test University home\nOpen evening: 20 November 2026, 6pm GMT.\nApply for the MSc by 12 February 2027 and complete the studentship form by 26 February 2027.\n'
    'Studentship: a stipend of \u00a319,000 a year plus tuition fees \u00a311,750 (home), \u00a324,900 (international).\nApplicants with degrees from the UK, Ireland, the USA or Canada are welcome.',
    'Master of Environmental Management\nTest University, New Zealand\nDomestic applicants may apply until 31 January 2027 for Trimester 1 and 15 June 2027 for Trimester 2.\n'
    'International applicants: 1 November 2026 for Trimester 1 and 1 May 2027 for Trimester 2.\nThe programme starts 22 February 2027.',
    'MSc Dates\nDay University, Netherlands\nDeadline: 15-01-2027 23:59 CET.\nScholarship deadline: 03-04-2027.\nReferences: two letters.\nUpload the letters yourself with your application.',
    '<h1>MSc Lists</h1><p>List University, Utrecht, Netherlands</p><dl><dt>Application deadline (non-EU/EEA students):</dt><dd>15 January 2027</dd><dt>EU/EEA students</dt><dd>1 May 2027</dd></dl>',
    # tuition audiences written after the amount, and audience headings (the last test in tests/third-applicant.test.js)
    'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition fees 2027/28: \u00a313,950 for home students, \u00a329,400 for international students.',
    'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition fees: GBP 13,950 (home), GBP 29,400 (overseas).',
    'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition 2027/28: Home \u00a311,750; International \u00a324,900.',
    'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition: \u00a39,000 per year (home) and \u00a321,000 per annum for overseas students; scholarships of \u00a35,000 for EU students.',
    'MSc Test\nTest University home\nApplication deadline: 15 January 2027.',
    'MSc Test\nTest University, Leeds, UK\n\nInternational applicants\nApply by 15 January 2027.\n\nHome applicants\nApply by 30 June 2027.',
    'MSc Test\nTest University, Leeds, UK\n\nKey dates for overseas students\nApply by 15 January 2027 or 1 March 2027.',
]
ZONE_CSV = 'University,Programme,Deadline,Time,Time zone\n' + '\n'.join([
    'A Uni,MSc A,15/01/2027,17:00,US Central', 'B Uni,MSc B,15/01/2027,17:00,Asia/Tokyo', 'C Uni,MSc C,15/01/2027,17:00,Singapore',
    'D Uni,MSc D,15/01/2027,17:00,NZ time', 'E Uni,MSc E,15/01/2027,17:00,Pacific time', 'F Uni,MSc F,15/01/2027,17:00,Irish time', 'G Uni,MSc G,15/01/2027,17:00,Eastern',
    'H Uni,MSc H,15/01/2027,17:00,Mars time', 'I Uni,MSc I,15/01/2027,17:00,(CET)', 'J Uni,MSc J,15/01/2027,17:00,los angeles', 'K Uni,MSc K,15/01/2027,17:00,Central Standard Time',
    'L Uni,MSc L,1/2/27,,'])


def loop8() -> dict:
    as_of = {'y': 2026, 'm': 12, 'd': 2}
    return FC.jsonable({
        'times': [FC.find_time(t) for t in ['12:00 midnight CET', '12 noon', '12:00 noon', '12 a.m. midnight', 'midnight', '12.00 midnight', 'by 12 midnight on 3 May']],
        'zones': [[FC.find_zone(t), FC.find_zone(t, {'irish': True})] for t in ['17:00 IST', '5pm IST (Irish time)', 'IST', 'Indian Standard Time', 'central time', 'Eastern time',
                                                                              'pacific standard time', 'mountain time', 'Central European Time']],
        'limits': [[[l, FC.words_equivalent(l)] for l in FC.find_limits(t)] for t in ['two pages, double-spaced', '(2 pages, 1.5-spaced)', '3 pages single spaced', 'up to 500 words (max)',
                                                                                        '1,000 words, double-spaced)', 'four sides (double spaced']],
        'dates': [FC.find_dates(t) for t in ['Trimester 1 and 15 June 2027', 'Round 2 - 9 March 2027', '1-15 April 2027', 'Intake 3 and 4 May 2027', 'Year 2 and 20 June', 'term 1 - 6 January 2027']],
        'html': FC.html_to_text('<dl><dt>Deadline:</dt><dd>15 January 2027</dd><dt>Fee</dt> <dd class="x">EUR 100</dd></dl>'),
        'tracker': FC.import_tracker(ZONE_CSV, as_of, 'Europe/London'),
        'pages': [FC.read_programme({'name': 'loop8-%d%s' % (i, '.html' if text.startswith('<') else '.txt'), 'text': text}, as_of, {'userZone': 'Europe/London'}) for i, text in enumerate(LOOP8_PAGES)],
    })


FOURTH = ('tests', 'fixtures', 'fourth-applicant')


def fourth_inputs(profile_file: str, need_funding: bool) -> dict:
    """The fourth applicant (tests/fixtures/fourth-applicant), as fourthInputs() in tests/dump_model.js."""
    profile = json.loads(read(*FOURTH, profile_file))
    profile['needFunding'] = need_funding
    pages = [{'name': f, 'text': read(*FOURTH, 'pages', f)} for f in sorted(os.listdir(os.path.join(ROOT, *FOURTH, 'pages')))]
    return {'asOf': '2026-12-02T09:00', 'pages': pages, 'referees': read(*FOURTH, 'referees.csv'), 'profile': profile}


def dutch_for_germany(need_funding: bool) -> dict:
    profile = json.loads(read(*FOURTH, 'profile-germany.json'))
    profile['needFunding'] = need_funding
    return {'asOf': '2026-12-02T09:00', 'pages': [{'name': 'zuiderhaven-msc-urban-water.html', 'text': read(*THIRD, 'pages', 'zuiderhaven-msc-urban-water.html')}], 'profile': profile}


def loop9() -> dict:
    """loop9() in tests/dump_model.js: a page with no zone that follows yours, PDF text, nth weekdays, US zones after p.m., headings with academic years."""
    profile = json.loads(read(*FOURTH, 'profile-india.json'))
    profile['timeZone'] = 'Europe/London'
    project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [{'name': 'a.txt', 'text': read(*FOURTH, 'variants', 'ardencairn-msc-data-journalism.txt')}], 'profile': profile})['project']

    def view(a):
        return [{'bindingMs': it['bindingMs'], 'kind': it['deadline']['kind'], 'reason': it['deadline']['reason'], 'tasks': [[t['day'], t['title']] for t in it['tasks']]} for it in a['items']]
    london = view(FC.analyse(project))
    london_plan = json.loads(json.dumps(FC.jsonable(project['programmes'])))
    project['profile']['timeZone'] = 'Asia/Kolkata'
    kolkata = view(FC.analyse(project))
    return FC.jsonable({
        'follow': {'london': london, 'londonPlan': london_plan, 'kolkata': kolkata, 'kolkataPlan': project['programmes']},
        'clean': [FC.clean_text(t) for t in [
            'A very long line of prospectus text that runs on past the margin and\ncontinues here. Another long line that also runs on without stopping at\nthe end of it. '
            'A third long line that keeps going and going without any\nfull stop. And a fourth long line of text that wraps onto the next one\nhere. Then an equiv-\nalent word.',
            'Postgraduate virtual open evening: Wednesday 20 January 2027 at six. Book\nMSc Marine Policy', 'due 8 January (UTC\u22125)',
            'Line one of a long prospectus page that keeps running on and on and\n12\nthen continues after a page number without stopping at all and\n- a bullet that stays\n'
            'and another long line that also runs on without stopping here and\nthere | a table row\nfinal long line of this page with no stop at its end at all, really\nend.']],
        'dates': [FC.find_dates(t) for t in ['the first Friday in February 2027', 'the last Monday of May 2027', 'the second Tuesday in March 2027', 'the 4th Sunday of December',
                                             'by the last Friday in January', 'Round 2: 16 January 2027 - 31 March 2027']],
        'zones': [FC.find_zone(t) for t in ['5 p.m. Eastern', '(Eastern time)', '5 p.m. Central European Time', '5pm Central', '11:59 p.m. Pacific', 'p.m. Central Europe']],
        'segs': FC.segment('Fees 2027/28\nHome students pay more\n15 January 2027\nKey dates 2026-27\nApplication deadline'),
    })


OVER = ('tests', 'fixtures', 'over-eager')
OVER_FILES = [d + '/' + f for d in ('pages', 'variants') for f in sorted(os.listdir(os.path.join(ROOT, *OVER, d)))]


def over_eager_inputs(profile_file: str, need_funding: bool) -> dict:
    """Every over-eager page and variant in one plan, as overEagerInputs() in tests/dump_model.js."""
    profile = json.loads(read(*OVER, profile_file))
    profile['needFunding'] = need_funding
    return {'asOf': '2026-12-02T09:00', 'pages': [{'name': os.path.basename(f), 'text': read(*OVER, *f.split('/'))} for f in OVER_FILES], 'profile': profile}


LOOP10_PAGES = [
    'MSc Start Test\nStart University, Leeds, United Kingdom\nThe final deadline for September 2027 start: 31 March 2027.\nThe programme starts 20 September 2027.',
    'MSc Event Test\nEvent University, Leeds, United Kingdom\nInformation session: 9 December 2026, 14:00 GMT.\nOpen day 16 January 2027.\nApplications close 28 February 2027.',
    'MSc Window Test\nWindow University, Leeds, United Kingdom\nInterviews: 3 March 2027 - 7 March 2027.\nOffers released 1 April 2027 to 30 April 2027.\nApply by 15 January 2027.',
    'MSc Round Test\nRound University, Singapore\nRound 1: 15 January 2027. Round 2: 31 March 2027.\nRound 2 is open to all applicants, but priority goes to citizens.\nRound 1 is open to Singapore citizens and is the only round with scholarships.',
    'MSc Late Test\nLate University, Leeds, United Kingdom\nClosing date: 30 April 2027. Late applications will not be considered.\nApplications received after 30 April 2027 are late applications.',
]


def loop10() -> dict:
    """loop10() in tests/dump_model.js: each over-eager page alone, their time from the binding date's zone, leftovers and small readings."""
    binds = []
    for f in OVER_FILES:
        row = []
        for pf, fund in (('profile-uk.json', True), ('profile-uk.json', False), ('profile-india.json', True), ('profile-india.json', False)):
            profile = json.loads(read(*OVER, pf))
            profile['needFunding'] = fund
            project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [{'name': os.path.basename(f), 'text': read(*OVER, *f.split('/'))}], 'profile': profile})['project']
            it = FC.analyse(project)['items'][0]
            row.append([it['bindingMs'], it['bindingZone'], it['deadline']['kind'], it['deadline']['multiIntake']])
        binds.append(row)
    project = FC.build_project({'asOf': '2026-12-02T09:00', 'pages': [{'name': 'w.html', 'text': read(*FOURTH, 'pages', 'weserbergland-msc-renewable-energy.html')}],
                                'profile': json.loads(read(*FOURTH, 'profile-india.json'))})['project']
    a = FC.analyse(project)
    progs = [FC.read_programme({'name': os.path.basename(f), 'text': read(*OVER, *f.split('/'))}, {'y': 2026, 'm': 12, 'd': 2}, {})
             for f in ('pages/saint-vale-msc-data-science.md', 'pages/glenmoray-msc-coastal-engineering.txt')]
    glen = next(p for p in progs if 'Glenmoray' in p['institution'])
    return FC.jsonable({
        'binds': binds,
        'aoe': {'bindingZone': a['items'][0]['bindingZone'], 'headline': a['summary']['first'], 'tracker': FC.tracker_csv(project, a), 'ics': FC.to_ics(project, a)['text'],
                'refs': [r['entries'] for r in a['referees']]},
        'leftovers': FC.check_draft(read(*OVER, 'drafts', 'glenmoray-personal-statement.txt'), glen, progs)['leftovers'],
        'names': [p['institution'] for p in progs],
        'clean': FC.clean_text(read(*OVER, 'pages', 'glenmoray-msc-coastal-engineering.txt')),
        'dates': [FC.find_dates(t) for t in ['sessions run every second Tuesday in March 2027', 'each first Monday of May 2027', 'on the last Friday in June 2027', 'by the last Friday in June 2027']],
        'pages': [FC.read_programme({'name': 'loop10-%d.txt' % i, 'text': text}, {'y': 2026, 'm': 12, 'd': 2}, {'userZone': 'Europe/London'}) for i, text in enumerate(LOOP10_PAGES)],
    })


PLAIN = ('tests', 'fixtures', 'plain-pages')


def plain_inputs(profile_file: str, need_funding: bool) -> dict:
    """The five plain pages in one plan, as plainInputs() in tests/dump_model.js."""
    profile = json.loads(read(*PLAIN, profile_file))
    profile['needFunding'] = need_funding
    pages = [{'name': f, 'text': read(*PLAIN, 'pages', f)} for f in sorted(os.listdir(os.path.join(ROOT, *PLAIN, 'pages')))]
    return {'asOf': '2026-12-02T09:00', 'pages': pages, 'profile': profile}


CASES = {'sample': sample_inputs, 'messy': messy_inputs, 'second': lambda: second_inputs(True), 'secondNoFunding': lambda: second_inputs(False),
         'plainUk': lambda: plain_inputs('profile-uk.json', True), 'plainUkNoFunding': lambda: plain_inputs('profile-uk.json', False),
         'plainIndia': lambda: plain_inputs('profile-india.json', True), 'plainIndiaNoFunding': lambda: plain_inputs('profile-india.json', False),
         'overEagerUk': lambda: over_eager_inputs('profile-uk.json', True), 'overEagerUkNoFunding': lambda: over_eager_inputs('profile-uk.json', False),
         'overEagerIndia': lambda: over_eager_inputs('profile-india.json', True), 'overEagerIndiaNoFunding': lambda: over_eager_inputs('profile-india.json', False),
         'fourth': lambda: fourth_inputs('profile-india.json', True), 'fourthNoFunding': lambda: fourth_inputs('profile-india.json', False),
         'fourthGermany': lambda: fourth_inputs('profile-germany.json', True), 'fourthGermanyNoFunding': lambda: fourth_inputs('profile-germany.json', False),
         'dutchForGermany': lambda: dutch_for_germany(False), 'dutchForGermanyFunding': lambda: dutch_for_germany(True),
         'third': lambda: third_inputs(True), 'thirdNoFunding': lambda: third_inputs(False), 'thirdVariant': lambda: third_variant_inputs(None),
         'thirdVariantNoFunding': lambda: third_variant_inputs(False)}


def js_dump():
    node = shutil.which('node')
    if not node:
        return None
    out = subprocess.run([node, os.path.join(ROOT, 'tests', 'dump_model.js')], cwd=COMPANION, capture_output=True, text=True, encoding='utf-8', check=True)
    return json.loads(out.stdout)


def first_difference(a, b, path='') -> str:
    """Where two JSON values first differ, for a readable failure message."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return '%s.%s: only on one side (js=%r, py=%r)' % (path, k, a.get(k, '<missing>'), b.get(k, '<missing>'))
            d = first_difference(a[k], b[k], path + '.' + str(k))
            if d:
                return d
        return ''
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_difference(x, y, '%s[%d]' % (path, i))
            if d:
                return d
        return '' if len(a) == len(b) else '%s: lengths differ (js=%d, py=%d)' % (path, len(a), len(b))
    if isinstance(a, str) and isinstance(b, str) and a != b:
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        return '%s: strings differ at %d:\n  js: %r\n  py: %r' % (path, i, a[max(0, i - 60):i + 60], b[max(0, i - 60):i + 60])
    same = (a is b) if isinstance(a, bool) or isinstance(b, bool) else a == b
    return '' if same else '%s: js=%r py=%r' % (path, a, b)


class AgreementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = js_dump()

    def setUp(self):
        if self.js is None:
            self.skipTest('Node.js is not installed, so the JavaScript model cannot be run for comparison.')

    def check_case(self, name):
        js = self.js[name]
        py = dump(CASES[name]())
        if name == 'second':
            py['drafting'] = drafting(CASES[name]())
        if name == 'third':
            py['loop8'] = loop8()
        if name == 'fourth':
            py['loop9'] = loop9()
        if name == 'overEagerUk':
            py['loop10'] = loop10()
        self.assertEqual(sorted(js), sorted(py), 'the dumps have different fields')
        for field in js:
            with self.subTest(case=name, field=field):
                diff = first_difference(js[field], py[field], field)
                self.assertEqual(diff, '', diff)

    def test_sample(self):
        self.check_case('sample')

    def test_messy(self):
        self.check_case('messy')

    def test_second_applicant_with_funding(self):
        """Tables by round and applicant type, Markdown tables, other currencies, letter grades, draft linking and frames."""
        self.check_case('second')
        self.assertEqual(len(self.js['second']['items']), 4, 'three pages and one tracker-only row')
        self.assertEqual(self.js['second']['drafting']['guesses'][:2], [[self.js['second']['programmes'][0]['id']]] * 2, 'the Coldwater statement, by file name and by text')

    def test_second_applicant_without_funding(self):
        self.check_case('secondNoFunding')

    def test_third_applicant_with_funding(self):
        """Definition lists, two intakes, Irish IST, a page saved with its menus, late windows, tracker time zones, plus small loop 8 readings."""
        self.check_case('third')
        self.assertEqual(len(self.js['third']['items']), 6, 'five pages and one tracker-only row')

    def test_third_applicant_without_funding(self):
        self.check_case('thirdNoFunding')

    def test_fourth_applicant_in_india(self):
        """PDF text, an AoE scholarship, two intakes, a round for citizens, an nth weekday, a table of several programmes, plus a page that follows your zone."""
        self.check_case('fourth')
        self.check_case('fourthNoFunding')
        self.assertNotEqual(self.js['fourth']['loop9']['follow']['london'][0]['bindingMs'], self.js['fourth']['loop9']['follow']['kolkata'][0]['bindingMs'])

    def test_fourth_applicant_in_germany(self):
        self.check_case('fourthGermany')
        self.check_case('fourthGermanyNoFunding')
        self.check_case('dutchForGermany')
        self.check_case('dutchForGermanyFunding')

    def test_over_eager_pages(self):
        """Every over-eager page and variant in one plan for both applicants, plus each page on its own and small loop 10 readings."""
        for name in ('overEagerUk', 'overEagerUkNoFunding', 'overEagerIndia', 'overEagerIndiaNoFunding'):
            self.check_case(name)
        self.assertEqual(self.js['overEagerUk']['loop10']['aoe']['bindingZone'], 'AoE')

    def test_plain_pages(self):
        """Five ordinary pages: home and international dates in one sentence, a fellowship date, EU/EEA columns, two intakes, Irish time."""
        for name in ('plainUk', 'plainUkNoFunding', 'plainIndia', 'plainIndiaNoFunding'):
            self.check_case(name)

    def test_priority_round_still_ahead_on_its_own(self):
        self.check_case('thirdVariant')
        self.check_case('thirdVariantNoFunding')


# ------------------------------------------------------------------ loop 6 cases the sample does not reach
EDGE_TRACKER = ('University,Programme,Deadline\nHarbourline University Singapore,MSc Applied AI,31/01/2027\nLowmont Institute of Technology,MSc MTE,16/12/2026\n'
                'Same University,MSc Beta,02/02/2027\nSame University,MSc Alpha,01/02/2027\nOther Place,MSc Applied AI,01/03/2027\nOther Place,MSc Applied AI,02/03/2027\n')
EDGE_PAGES = [('h.txt', 'MSc Applied Artificial Intelligence\nHarbourline University Singapore\nApplication deadline: 31 January 2027.'),
              ('l.txt', 'MSc Management, Technology and Economics\nLowmont Institute of Technology\nApplication deadline: 16 December 2026.'),
              ('a.txt', 'MSc Alpha\nSame University\nApplication deadline: 1 February 2027.'),
              ('clock.txt', 'MSc Clock\nClock University, United Kingdom\nApplication deadline: 28 March 2027 at 01:30 UK time.'),
              ('fall.txt', 'MSc Fall\nFall University, United States\nApplication deadline: November 7, 2027 at 1:30 a.m. ET.')]
# every clock change in 2026 and 2027 for the four rules in the zone table
CLOCK_DAYS = [[2026, 3, 29], [2026, 10, 25], [2027, 3, 28], [2027, 10, 31], [2026, 3, 8], [2026, 11, 1], [2027, 3, 14], [2027, 11, 7],
              [2026, 4, 5], [2026, 10, 4], [2027, 4, 4], [2027, 10, 3], [2026, 9, 27], [2027, 9, 26]]
CLOCK_ZONES = ['Europe/London', 'Europe/Paris', 'Europe/Helsinki', 'America/New_York', 'America/Los_Angeles', 'Australia/Sydney', 'Pacific/Auckland', 'Asia/Singapore', 'UTC+5:30', 'AoE']
# the hand-edited plan from the last test in tests/edge.test.js (None for null)
BROKEN_PLAN = {
    'programmes': [None, 5, {'title': 'MSc Thin', 'dates': [{'date': 'soon'}, {'date': '2027-01-10', 'category': 'weird', 'zone': 'Mars/Base'}],
                             'documents': {'cv': None}, 'fees': [], 'status': 'whatever', 'zone': 'Nowhere'}],
    'profile': {'tests': None, 'degree': 'first', 'english': None, 'busy': [{'from': 'x'}, {'from': '2027-01-11', 'to': '2027-01-12'}], 'timeZone': 'Moon'},
    'referees': [{'name': 'Dr X', 'timeZone': 'Atlantis'}, None], 'drafts': [{'text': 'hello'}, 7], 'assignments': [], 'done': None,
}
EDGE_JS = '''
const FC = require(%(model)s);
const ASOF = { y: 2026, m: 12, d: 2 };
const pages = %(pages)s.map(([name, text]) => FC.readProgramme({ name, text }, ASOF, { userZone: 'Europe/London' }));
const tracker = FC.importTracker(%(tracker)s, ASOF, 'Europe/London');
const merged = FC.mergeTracker(pages.slice(0, 3), tracker.programmes);
const clocks = [];
for (const zone of %(zones)s) for (const [y, m, d] of %(days)s) for (let mins = 0; mins < 240; mins += 15) {
  const ms = FC.localToUtc(zone, y, m, d, Math.floor(mins / 60), mins %% 60);
  const l = FC.utcToLocal(zone, ms);
  clocks.push([ms, l.h, l.mi, l.abbr]);
}
const broken = FC.loadProject(%(broken)s);
const brokenText = JSON.stringify(broken);
const brokenSummary = FC.analyse(broken, FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0)).summary;
process.stdout.write(JSON.stringify({ merged, clocks, instants: pages.slice(3).map((p) => FC.dateInstant(p.dates[0])), broken: brokenText, brokenSummary }));
'''


def edge_cases() -> dict:
    """The same cases in Python (merging with acronyms, every clock change, the hand-edited plan)."""
    as_of = {'y': 2026, 'm': 12, 'd': 2}
    pages = [FC.read_programme({'name': n, 'text': t}, as_of, {'userZone': 'Europe/London'}) for n, t in EDGE_PAGES]
    tracker = FC.import_tracker(EDGE_TRACKER, as_of, 'Europe/London')
    clocks = []
    for zone in CLOCK_ZONES:
        for y, m, d in CLOCK_DAYS:
            for mins in range(0, 240, 15):
                ms = FC.local_to_utc(zone, y, m, d, mins // 60, mins % 60)
                l = FC.utc_to_local(zone, ms)
                clocks.append([ms, l['h'], l['mi'], l['abbr']])
    broken = FC.load_project(json.dumps(BROKEN_PLAN))
    broken_text = json.dumps(FC.jsonable(FC.deep(broken, FC.from_js)), ensure_ascii=False, separators=(',', ':'))
    broken_summary = FC.analyse(broken, FC.local_to_utc('Europe/London', 2026, 12, 2, 9, 0))['summary']
    return FC.jsonable({'merged': FC.merge_tracker(pages[:3], tracker['programmes']), 'clocks': clocks, 'instants': [FC.date_instant(p['dates'][0]) for p in pages[3:]],
                        'broken': broken_text, 'brokenSummary': broken_summary})


def js_edge_cases():
    script = EDGE_JS % {'model': json.dumps(os.path.join(ROOT, 'src', 'model.js')), 'pages': json.dumps(EDGE_PAGES), 'tracker': json.dumps(EDGE_TRACKER),
                        'zones': json.dumps(CLOCK_ZONES), 'days': json.dumps(CLOCK_DAYS), 'broken': json.dumps(json.dumps(BROKEN_PLAN))}
    out = subprocess.run([shutil.which('node'), '-'], input=script, cwd=COMPANION, capture_output=True, text=True, encoding='utf-8', check=True)
    return json.loads(out.stdout)


class EdgeAgreement(unittest.TestCase):
    """Merging tracker rows (acronyms, two programmes at one university), every clock change and a repaired hand-edited plan, against the JavaScript model."""

    def setUp(self):
        if not shutil.which('node'):
            self.skipTest('Node.js is not installed, so the JavaScript model cannot be run for comparison.')

    def test_merge_and_clock_changes_agree(self):
        js, py = js_edge_cases(), edge_cases()
        for field in ('merged', 'clocks', 'instants'):
            with self.subTest(field=field):
                diff = first_difference(js[field], py[field], field)
                self.assertEqual(diff, '', diff)
        report = py['merged']['report']
        self.assertEqual(len(report['matched']), 3, 'Applied AI, MTE and Alpha match their pages')
        self.assertEqual(len(report['added']), 3, 'Beta and the two Other Place rows stay separate')
        self.assertEqual(len(py['clocks']), len(CLOCK_ZONES) * len(CLOCK_DAYS) * 16)

    def test_a_hand_edited_plan_is_repaired_the_same_way(self):
        js, py = js_edge_cases(), edge_cases()
        diff = first_difference(json.loads(js['broken']), json.loads(py['broken']), 'plan')
        self.assertEqual(diff, '', diff)
        self.assertEqual(js['broken'], py['broken'], 'the repaired plan saves to the same text, key order included')
        diff = first_difference(js['brokenSummary'], py['brokenSummary'], 'summary')
        self.assertEqual(diff, '', diff)
        self.assertEqual(py['brokenSummary']['count'], 1)


if __name__ == '__main__':
    unittest.main()
