"""The browser model (run in Node from app/index.html) and the Python companion must give identical answers.

Each case compares everything: what was read and every message, the scores and reasons, the plan and why each idea was
left out, the charters, the verdicts with their intervals, and every exported file byte for byte. Most cases are seeded
random exports, projects and pilot logs, so the two versions are checked well beyond the sample. Skipped without Node.
"""

import json
import os
import random
import unittest

import helpers as h

m = h.m

HEADER_CHOICES = {
    'submitted': ['Timestamp', 'Date submitted', 'Completion time', 'Submitted at'],
    'name': ['Your name', 'Name', 'Full name'],
    'email': ['Email address', 'E-mail'],
    'dept': ['Which team are you in?', 'Team / department', 'Department'],
    'title': ['Give your idea a short name', 'Idea', 'Idea title'],
    'process': ['What task or process would AI help with? Describe what happens today.', 'Describe the task as it is done today', 'Problem'],
    'help': ['What kind of help do you have in mind? (tick all that apply)', 'Type of AI help'],
    'volume': ['Roughly how many times a month is this task done (across the whole business)?', 'Tasks per month (approx)', 'Volume'],
    'minutes': ['Roughly how many minutes does it take each time?', 'Mins per task', 'Minutes each'],
    'share': ['How much of that time could AI save?', 'Time AI could save'],
    'errRate': ['How often does it go wrong today? (mistakes per 100 times)', 'Mistakes per 100', 'Error rate'],
    'errCost': ['Roughly what does one mistake cost to put right? (\u00a3)', 'Cost of a mistake (\u00a3)'],
    'revenue': ['Could it bring in extra sales? If so, roughly how much a month (\u00a3)?', 'Extra sales per month (\u00a3)'],
    'dataOwner': ['Who owns or looks after the data it would need?', 'Data owner'],
    'dataWhere': ['Where does that data live today?', 'Where the data is kept'],
    'systems': ['Which systems would it need to work with? (tick all that apply)', 'Systems involved'],
    'customer': ['Would customers see it or talk to it?', 'Customer facing?'],
    'personal': ['Would it use personal information about customers or staff?', 'Personal data?'],
    'people': ['Would it help make decisions about people (for example hiring, rotas, pay or refunds)?', 'Decides things about people?'],
    'owner': ['Who would be willing to run a small pilot?', 'Pilot lead'],
    'notes': ['Anything else we should know?', 'Comments'],
}
EXTRA_HEADERS = ['How did you hear about this survey?', 'Would you like feedback?', 'Shoe size', '']
WORDS = ['order', 'waste', 'shop', 'label', 'recipe', 'invoice', 'email', 'reply', 'rota', 'stock', 'count', 'forecast', 'customer', 'allergen', 'bread',
         'cake', 'van', 'route', 'quiz', 'photo', 'complaint', 'refund', 'caf\u00e9', 'na\u00efve', 'Zo\u00eb', 'r\u00e9sum\u00e9', 'tomorrow', 'evening', 'sheet']
TEAMS = ['Shops', 'shop floor', 'Bakery', 'Customer services', 'HR', 'People team', 'Finance', 'Marketing', 'Ops', 'Night bakery', 'Logistics / vans', '', 'R&D lab']
VOLUMES = ['300', '200-300', 'about 50 a week', '10 a day', '1,200', '~40', '300 a year', 'loads', '', 'n/a', '0', '1.5k', 'twice a day', '45-30', '5 to 10', '7 or 8']
MINUTES = ['25', '20-30', '2 hours', '90 seconds', '1h 30m', 'half an hour', '4:30', '', 'not sure', '0.5', '45 mins', '1.25 hrs', '3-4 mins', 'ages']
SHARES = ['Half or more', 'About a quarter to a half', 'A little (under a quarter)', 'Not sure', '40%', '30-50%', 'most', '', 'none of it', '150%']
RATES = ['2', '2 in 100', '1 in 50', '0.5%', 'never', 'rarely', '', '5-10', '3 out of 40', '12%']
MONEY = ['15', '\u00a315', '\u00a320-\u00a340', '\u00a31.2k', 'no', 'none', '', '400', 'about \u00a3300', '1,000-2,500', 'dunno']
YESNO = ['Yes', 'No', 'Not sure', 'yes - customer names', 'n', 'maybe', '', 'N/A']
WHERE = ['In one system', 'Spread across spreadsheets or emails', 'Mostly on paper', 'Not sure', 'till system', 'in the driver\'s head', '']
HELP = ['Draft or write text; Summarise or read documents', 'Forecast or plan', 'Sort, tag or route things', 'Answer questions, Draft or write text', '',
        'Check images or photos;Spot patterns or problems', 'Something else']
SYSTEMS = ['Till and sales; Ordering and stock', 'Email', 'None', '', 'Accounts; Email; Rota and payroll; Website or online shop', 'our own app']
DATES = ['2026-07-14 09:12:45', '14/07/2026 09:12', '7/29/2026', '29 Jul 2026', '46217', 'last Tuesday', '', '2026-07-15T10:00:00Z']


def rand_text(rng, n):
    return ' '.join(rng.choice(WORDS) for _ in range(n))


def fuzz_export(seed):
    """A random but realistic forms export: shuffled and reworded columns, extras, quoting, blank rows, a byte order mark."""
    rng = random.Random(seed)
    fields = [k for k in HEADER_CHOICES if rng.random() < 0.85 or k in ('title', 'volume', 'minutes')]
    rng.shuffle(fields)
    heads = [rng.choice(HEADER_CHOICES[k]) for k in fields]
    extras = rng.sample(EXTRA_HEADERS, rng.randint(0, 2))
    heads += extras
    pools = {'submitted': DATES, 'dept': TEAMS, 'volume': VOLUMES, 'minutes': MINUTES, 'share': SHARES, 'errRate': RATES, 'errCost': MONEY, 'revenue': MONEY,
             'customer': YESNO, 'personal': YESNO, 'people': YESNO, 'dataWhere': WHERE, 'help': HELP, 'systems': SYSTEMS}
    rows = [heads]
    for i in range(rng.randint(3, 30)):
        if rng.random() < 0.08:
            rows.append([''] * len(heads))
            continue
        row = []
        for k in fields:
            if k in pools:
                row.append(rng.choice(pools[k]))
            elif k == 'title':
                row.append(rand_text(rng, rng.randint(1, 5)).capitalize() if rng.random() < 0.9 else '')
            elif k == 'process':
                t = rand_text(rng, rng.randint(4, 22))
                if rng.random() < 0.3:
                    t += ', and "quoted", with a\nline break'
                row.append(t)
            elif k == 'email':
                row.append('person%d@example.org' % rng.randint(1, 9))
            elif k == 'name':
                row.append(rng.choice(['Ann Lee', 'Bo Chen', 'Cat Ross', 'Dev Rao', 'Zo\u00eb Haas', '']))
            else:
                row.append(rand_text(rng, rng.randint(0, 3)))
        row += [rng.choice(['Newsletter', 'Meeting', '']) for _ in extras]
        if rng.random() < 0.05:
            row.append('stray cell')
        rows.append(row)
    delim = rng.choice([',', ',', ',', '\t', ';'])

    def cell(c):
        if delim in c or '"' in c or '\n' in c or rng.random() < 0.1:
            return '"' + c.replace('"', '""') + '"'
        return c
    text = (('Survey responses export\n\n') if rng.random() < 0.2 else '') + '\n'.join(delim.join(cell(c) for c in r) for r in rows) + rng.choice(['\n', '\r\n', ''])
    if rng.random() < 0.3:
        text = '\ufeff' + text
    if rng.random() < 0.3:
        text = text.replace('\n', '\r\n')
    return text


def fuzz_timelog(seed, start_iso, with_phase):
    rng = random.Random(seed)
    start = m.from_iso(start_iso)
    head = ['Date', 'Person', 'Minutes', 'Mistake?'] if not with_phase else ['Logged at', 'Agent', 'Phase', 'Duration (mm:ss)', 'Needed correcting?']
    rows = [head]
    base, after = rng.uniform(4, 30), None
    after = base * rng.uniform(0.4, 1.1)
    for i in range(rng.randint(2, 70)):
        before = rng.random() < 0.5
        d = start - rng.randint(1, 14) if before else start + rng.randint(0, 40)
        mins = max(0.2, rng.lognormvariate(0, 0.4) * (base if before else after))
        if rng.random() < 0.03:
            mins *= 9
        err = rng.choice(['Yes', 'No', 'No', 'No', '', '1', 'maybe'])
        c = m.civil_from_days(d)
        if with_phase:
            secs = int(mins * 60)
            rows.append(['%04d-%02d-%02d 10:00' % tuple(c), 'A', rng.choice(['Baseline', 'Pilot', 'before', 'with AI', 'Pilot']) if not before else 'Baseline',
                         '%d:%02d' % (secs // 60, secs % 60) if rng.random() > 0.04 else 'ten mins?', err])
        else:
            rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), rng.choice(['A', 'B', 'C']), ('%.1f' % mins) if rng.random() > 0.04 else '??', err])
    return m.to_csv(rows)


def fuzz_saleslog(seed, start_iso):
    rng = random.Random(seed)
    start = m.from_iso(start_iso)
    control = rng.random() < 0.6
    rows = [['Date', 'Shop'] + (['Group'] if control or rng.random() < 0.3 else []) + ['Takings (\u00a3)']]
    with_group = len(rows[0]) == 4
    for d in range(start - rng.randint(3, 20), start + rng.randint(3, 45)):
        c = m.civil_from_days(d)
        for shop in range(rng.randint(1, 5)):
            amount = rng.choice(['%.2f' % rng.uniform(5, 300), '\u00a3%.2f' % rng.uniform(5, 300), '%d' % rng.randint(1, 400), '0', '', 'shut', '1,250.50'])
            grp = rng.choice(['Pilot', 'Pilot', 'Comparison', 'control', 'yes', 'no', 'maybe']) if with_group else None
            date = rng.choice(['%02d/%02d/%04d' % (c[2], c[1], c[0]), '%04d-%02d-%02d' % tuple(c)]) if rng.random() > 0.02 else '32/13/2026'
            rows.append([date, 'S%d' % shop] + ([grp] if with_group else []) + [amount])
    return m.to_csv(rows)


def fuzz_usage(seed, start_iso):
    rng = random.Random(seed)
    start = m.from_iso(start_iso)
    rows = [['Date', 'User', 'Uses']]
    for i in range(rng.randint(0, 60)):
        c = m.civil_from_days(start + rng.randint(0, 50))
        rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), rng.choice(['ann', 'bo', 'cat', 'dev', 'Ann']), str(rng.randint(0, 6)) if rng.random() > 0.05 else 'x'])
    return m.to_csv(rows)


def fuzz_job(seed):
    """A whole random project: files read, some merges and edits, settings, a round, pilots agreed with evidence and decisions."""
    rng = random.Random(seed)
    files = [{'name': 'f%d.csv' % k, 'text': fuzz_export(seed * 10 + k)} for k in range(rng.randint(1, 3))]
    job = {'op': 'build', 'files': files, 'stamp': '2026-11-28', 'date': '2026-11-20', 'round': {'start': '2026-09-07', 'capacity': rng.randint(3, 30),
           'budget': rng.randint(0, 12) * 50000, 'maxPilots': rng.randint(1, 5), 'objective': rng.choice(['score', 'value']), 'includeFlagged': rng.random() < 0.7}}
    job['settings'] = {'spread': rng.choice([10, 25, 40]), 'riskPenalty': rng.choice([0, 0, 5]), 'level': rng.choice([80, 90, 95]),
                       'weights': {'value': rng.randint(0, 80), 'ease': rng.randint(0, 50), 'speed': rng.randint(0, 40)}}
    # Find the ids this build will have, using the Python side only to plan the job (both sides then run it).
    p = m.new_project()
    for f in files:
        r = m.read_ideas(f['text'], f['name'])
        if not r['error']:
            m.add_ideas(p, r, '2026-11-20')
    ids = [x['id'] for x in p['ideas']]
    dups = m.find_duplicates(p)
    job['merges'] = [[d['a'], d['b']] for d in dups[:2]]
    merged_away = set(b for a, b in job['merges'])
    live = [i for i in ids if i not in merged_away]
    edits = []
    for i in rng.sample(live, min(len(live), 4)):
        e = {'id': i, 'set': {}, 'fields': {}}
        if rng.random() < 0.5:
            e['set']['feasData'] = rng.randint(1, 5)
        if rng.random() < 0.4:
            e['set']['effort'] = rng.randint(1, 9)
        if rng.random() < 0.3:
            e['fields']['volume'] = [None, rng.randint(1, 900), None]
        if rng.random() < 0.3:
            e['fields']['minutes'] = [rng.randint(10, 50), rng.randint(50, 200), rng.randint(200, 400)]
        edits.append(e)
    job['edits'] = edits
    agree = [i for i in rng.sample(live, min(len(live), rng.randint(0, 3)))]
    job['agree'] = [{'id': i, 'date': '2026-08-14'} for i in agree]
    sales_ids = [i for i in agree if rng.random() < 0.4]
    for i in sales_ids:
        job['edits'].append({'id': i, 'set': {'measure': 'sales'}, 'fields': {'revenue': [None, rng.randint(1000, 500000), None]}})
    job['evidence'] = []
    for k, i in enumerate(agree):
        if rng.random() < 0.85:
            use = {'name': 'use.csv', 'text': fuzz_usage(seed * 3 + k, '2026-09-07')} if rng.random() < 0.6 else None
            if i in sales_ids:
                ev = {'timelog': None, 'errorlog': None, 'usage': use, 'saleslog': {'name': 'sales.csv', 'text': fuzz_saleslog(seed * 11 + k, '2026-09-07')}}
            else:
                ev = {'timelog': {'name': 'log.csv', 'text': fuzz_timelog(seed * 7 + k, '2026-09-07', rng.random() < 0.5)}, 'errorlog': None, 'usage': use, 'saleslog': None}
            job['evidence'].append({'id': i, 'evidence': ev})
    if rng.random() < 0.6:
        job['snapshot'] = rng.choice(['2026-08-14', '2026-11-01'])
        job['later'] = [{'name': 'later.csv', 'text': fuzz_export(seed * 13 + 5)}] if rng.random() < 0.7 else []
        if rng.random() < 0.3:
            job['settings']['weights'] = {'value': rng.randint(0, 80), 'ease': rng.randint(0, 50), 'speed': rng.randint(0, 40)}
    job['decide'] = []
    if agree and rng.random() < 0.6:
        job['decide'].append({'id': agree[0], 'verdict': rng.choice(['scale', 'extend', 'stop']), 'date': '2026-10-27', 'by': 'Ann', 'note': rng.choice(['', 'because, "reasons"'])})
    return job


@unittest.skipIf(h.NODE is None, 'Node is not installed')
class AgreementTest(unittest.TestCase):
    maxDiff = None

    def compare(self, jobs, label):
        js = h.run_bridge(jobs)
        for i, (job, res) in enumerate(zip(jobs, js)):
            py = h.run_python(job)
            diff = h.first_difference(py, res)
            self.assertIsNone(diff, '%s case %d (%s): %s' % (label, i, job['op'], diff))
            if job['op'] == 'build':
                for name, text in py['files'].items():
                    self.assertEqual(text.encode('utf-8'), res['files'][name].encode('utf-8'), '%s case %d: the %s file differs' % (label, i, name))

    def test_sample_project_and_every_file(self):
        self.compare([h.sample_build_job()], 'sample')

    def test_sample_exports_read_and_built_from_scratch(self):
        job = {'op': 'build', 'files': [{'name': 'kettlewick-ideas-form.csv', 'text': h.sample_text('kettlewick-ideas-form.csv')},
                                        {'name': 'kettlewick-shop-workshop.csv', 'text': h.sample_text('kettlewick-shop-workshop.csv')}],
               'merges': [['I01', 'I23'], ['I07', 'I24'], ['I14', 'I25'], ['I19', 'I26']], 'round': {'start': '2027-01-11'}}
        student = {'op': 'build', 'project': h.sample_text('marrowby-project.json')}
        sales = {'op': 'build', 'project': h.sample_text('sample-project.json'), 'agree': [{'id': 'I05', 'date': '2026-12-01'}],
                 'evidence': [{'id': 'I05', 'evidence': {'timelog': None, 'errorlog': None, 'usage': None,
                                                         'saleslog': {'name': 's.csv', 'text': h.sample_text('example-upsell-sales-log.csv')}}}],
                 'decide': [{'id': 'I05', 'verdict': 'extend', 'date': '2027-03-01', 'by': 'R', 'note': ''}]}
        strong = ['Date,Shop,Group,Sales']
        rng = random.Random(9)
        for d in range(m.from_iso('2027-01-11') - 21, m.from_iso('2027-01-11') + 42):
            for shop in range(6):
                lift = 900 if shop < 3 and d >= m.from_iso('2027-01-11') else 0
                strong.append('%s,S%d,%s,%.2f' % (m.iso(d), shop, 'Pilot' if shop < 3 else 'Comparison', (4000 + lift + rng.randint(-300, 300)) / 100))
        strong_job = json.loads(json.dumps(sales))
        strong_job['evidence'][0]['evidence']['saleslog'] = {'name': 'strong.csv', 'text': '\n'.join(strong) + '\n'}
        strong_job['evidence'][0]['evidence']['usage'] = {'name': 'u.csv', 'text': 'Date,User\n2027-02-15,a\n2027-02-16,b\n2027-02-17,c\n2027-02-18,d\n'}
        strong_job['decide'] = []
        self.assertEqual(h.run_python(strong_job)['analysis']['verdicts']['I05']['verdict'], 'scale')
        self.compare([job, student, sales, strong_job, {'op': 'readIdeas', 'text': h.sample_text('marrowby-workshop.tsv'), 'name': 'm.tsv'}], 'sample exports')

    def test_random_projects(self):
        jobs = [fuzz_job(seed) for seed in range(1, 61)]
        for start in range(0, len(jobs), 15):
            self.compare(jobs[start:start + 15], 'random projects %d' % start)

    def test_random_exports_with_columns_chosen_by_hand(self):
        jobs = []
        for seed in range(100, 140):
            text = fuzz_export(seed)
            t = m.read_table(text)
            rng = random.Random(seed)
            override = [rng.choice(m.FIELD_KEYS + ['', '']) for _ in t['headers']] if t['headers'] else None
            jobs.append({'op': 'readIdeas', 'text': text, 'name': 'x.csv', 'override': override})
        self.compare(jobs, 'overrides')

    def test_workshop_estimates(self):
        sheets = [{'name': n + '.csv', 'text': h.sample_text('marrowby-estimates/%s.csv' % n)} for n in ('aisha', 'tom', 'mei', 'kacper')]
        base = m.new_project()
        m.add_ideas(base, m.read_ideas(h.sample_text('marrowby-workshop.tsv'), 'm.tsv'), '2026-11-21')
        jobs = [{'op': 'ratings', 'project': m.project_json(base, None), 'sheets': sheets}]
        rng = random.Random(21)
        bakery = h.sample_text('sample-project.json')
        ideas = [x['title'] for x in m.read_project(bakery)['project']['ideas']]
        for k in range(10):
            head = ['Idea ID', 'Idea', 'Rater', 'Times a month', 'Mins each', 'Time saved', 'Mistakes per 100', 'Cost of a mistake GBP', 'Data readiness (1-5)', 'Change']
            rows = [head]
            for _ in range(rng.randint(1, 40)):
                t = rng.choice(ideas)
                rows.append([rng.choice(['', 'I%02d' % rng.randint(1, 35), 'I7']), rng.choice([t, t.lower(), t + ' idea', 'Unknown thing', '']), rng.choice(['A', 'B', 'C', 'D', '']),
                             rng.choice(VOLUMES), rng.choice(MINUTES), rng.choice(SHARES), rng.choice(RATES), rng.choice(MONEY), rng.choice(['1', '3', '5', '6', 'x', '']),
                             rng.choice(['2', '4', ''])])
            jobs.append({'op': 'ratings', 'project': bakery, 'sheets': [{'name': 's%d.csv' % k, 'text': m.to_csv(rows)}]})
        self.compare(jobs, 'workshop estimates')

    def test_answer_readers_on_awkward_values(self):
        values = sorted(set(VOLUMES + MINUTES + SHARES + RATES + MONEY + YESNO + WHERE + TEAMS + [
            '', ' ', '\u00a0', '200\u2014300', '200\u2013300', '\u00a3', '1,2,3', '1.2.3', '-5', '5-', 'one hundred', 'a dozen', 'a couple of hours',
            '1e3', '0x10', '\u0663\u0664', '\uff2d\uff4f\uff52\uff45', '12:00:00', '99:99', '1 in 0', '5 in 2', '100%', 'n/a ', 'YES!', 'customer care team', 'IT', 'it',
            'R\u00e9sum\u00e9 screening', 'caf\u00e9 \U0001f370 orders', 'tab\there', 'line\nbreak', 'x' * 300]))
        self.compare([{'op': 'readers', 'values': values}], 'readers')

    def test_dates(self):
        values = DATES + ['31/09/2026', '29/02/2028', '29/02/2027', '1/2/26 9:05 pm', '12/13/2026', '2026/1/2', '2026-13-01', '00/01/2026', '1 Sept 2026',
                          'Monday, 3rd August 2026 10:15', '19999', '80001', '46217.5', '2026-07-14T09:12:45+01:00', '14.07.2026 9.12']
        self.compare([{'op': 'parseWhen', 'values': values}], 'dates')

    def test_seeded_bootstrap_and_search(self):
        rng = random.Random(5)
        jobs = []
        for k in range(12):
            before = [rng.randint(30, 3000) for _ in range(rng.randint(2, 300))]
            after = [rng.randint(30, 3000) for _ in range(rng.randint(2, 300))]
            jobs.append({'op': 'bootstrap', 'before': before, 'after': after, 'level': rng.choice([80, 90, 95]), 'seed': rng.randint(0, 2 ** 32 - 1)})
        for k in range(12):
            items = [{'obj': rng.randint(0, 100), 'weeks': rng.randint(1, 10), 'spend': rng.randint(0, 8) * 10000} for _ in range(rng.randint(0, 25))]
            items.sort(key=lambda x: -x['obj'])
            jobs.append({'op': 'search', 'items': items, 'cap': rng.randint(0, 30), 'budget': rng.randint(0, 10) * 10000, 'maxN': rng.randint(0, 6)})
        self.compare(jobs, 'bootstrap and search')

    def test_csv_round_trips_and_templates(self):
        rows = [['a', 'b,c', 'd"e', 'f\ng', '=1+1', '+x', '@y', '-z', '', None, 12, 'caf\u00e9']]
        jobs = [{'op': 'csv', 'text': '\ufeffa,b\r\n"x,1","y\r\nz"\r\n\r\n', 'rows': rows},
                {'op': 'csv', 'text': 'a;b;c\n1;2;3\n', 'rows': []},
                {'op': 'csv', 'text': 'PK\u0003\u0004binary', 'rows': []},
                {'op': 'templates'}]
        self.compare(jobs, 'csv')

    def test_odd_and_malformed_inputs(self):
        hdr = 'Idea,Team,Times per month,Minutes each,How much could AI save?,Mistakes per 100,Who owns the data,Where the data lives'
        odd = ['', '\ufeff', hdr, hdr + '\r\n\r\n,,,\r\n', 'Ideas\nChatbot\nMinutes\n', 'Idea;Team;Times per month;Minutes each\nOrder;Shops;300;12,5\n',
               'sep=;\nIdea;Team\nOrder;Shops\n', hdr + '\n"Order,Shops,300,25\nRota,HR,43,90\n', hdr + '\n"Order\nforecast",Shops,300,25,Half,6,C,"one\nsystem"\n',
               hdr + '\nCaf\u00e9 \U0001F35E\u200d,Sh\u00f6ps,\u0661\u0662,25,\u00bd,6,\u05d3,x\n', hdr + '\rOrder,Shops,300,25,Half,6,C,x\r',
               'Idea,Idea,Team,Team\nA,B,Shops,HR\n', hdr + '\n=HYPERLINK("x"),+Shops,@300,-25+3,Half,6,=1+1,-\n',
               hdr + '\nBig,Shops,99999999999999999999,1e308,500%,-5,S,x\n', ',,,,\n,,,,\n', '<html><table><tr><td>Idea</td></tr></table></html>',
               hdr + '\nOrder\x00,Shops\n', 'Idea\n' + 'x' * 200000 + '\n']
        jobs = [{'op': 'build', 'files': [{'text': t, 'name': 'odd-%d.csv' % i}], 'stamp': '2026-11-28'} for i, t in enumerate(odd)]
        base = json.loads(h.sample_text('sample-project.json'))['pilots'][1]
        tl = 'Date,Phase,Minutes\n'
        logs = ['', tl, tl + '2026-09-01,before,5\n2026-10-01,during,4\n', tl + '2026-09-01,before,5\n2026-10-01,during,5\n' * 30,
                tl + '2026-09-01,before,0\n2026-10-01,during,-4\n' * 30, tl + '2026-09-01,before,999999\n2026-10-01,during,1\n' * 30,
                tl + '2026-09-01,before,ages\n2026-10-01,during,a while\n' * 30, 'Person,Minutes\nA,5\n', 'Phase,Duration\n' + 'before,1:05:00\nduring,0:45\n' * 30,
                'Phase,Minutes\n' + 'Usual,9\nDuring,"5\n' * 3]
        for t in logs:
            c = dict(base, evidence={'timelog': {'name': 't', 'text': t}, 'usage': {'name': 'u', 'text': t}, 'errorlog': {'name': 'e', 'text': t}})
            jobs.append({'op': 'judge', 'charter': c})
            s = dict(base, measure='sales', salesTarget=5000, salesMinimum=2000, margin=50, evidence={'saleslog': {'name': 's', 'text': t}})
            jobs.append({'op': 'judge', 'charter': s})
        self.compare(jobs, 'odd inputs')

    def test_a_full_tray(self):
        text = 'Idea,Team,Times per month,Minutes each\n' + ''.join('Idea %d about the %s,Shops,%d,%d\n' % (i, ('rota', 'orders', 'labels')[i % 3], i % 400 + 1, i % 50 + 1) for i in range(5004))
        self.compare([{'op': 'build', 'files': [{'text': text, 'name': 'big.csv'}], 'later': [{'text': 'Idea,Team\nOne more,HR\n', 'name': 'one.csv'}], 'stamp': '2026-11-28'}], 'a full tray')

    def test_popular_ideas_sent_in_by_many_people(self):
        def export(n, copies):
            rows = ['Idea,Your name,Team,What task would AI help with,Times per month,Minutes each']
            for i in range(n):
                if i < copies:
                    rows.append('Chatbot for the website,Person %d,Shops,Answer customer questions about opening hours allergens and cake orders on the website,100,5' % i)
                else:
                    rows.append('Idea %d rota,Person %d,HR,Plan the rota number %d for shop %d,100,5' % (i, i, i, i % 10))
            return '\n'.join(rows) + '\n'
        self.compare([{'op': 'build', 'files': [{'text': export(300, 60), 'name': 'popular.csv'}], 'stamp': '2026-11-28'},
                      {'op': 'build', 'files': [{'text': export(2600, 2500), 'name': 'copies.csv'}], 'stamp': '2026-11-28'}], 'popular ideas')

    def test_review_findings(self):
        """Loop 7: the cases the independent review found, run through both versions."""
        practice = ('Your idea,Your name,Which part of the practice do you work in?,What happens today?,Which kinds of AI help would suit it?,Times a month,Minutes each,'
                    'How much could AI save?,Where is that data held today?,Would clients see the output or talk to it?,Who would be willing to lead a small pilot?\n'
                    'Read receipts and code them to the ledger,Ann Lee,Bookkeeping,Typing receipts into the ledger,Pull details out of documents or forms,900,4,Half or more,In one system,No,Ann Lee\n'
                    'Reading receipts and coding them,Ann Lee,Bookkeeping,Sorry if this is a duplicate,Pull details out of documents or forms,800,5,Half or more,In one system,No,\n'
                    'Year-end pack,Ola Ade,Partners,Pulling the year-end pack together,Draft or write text,6,240,About a quarter to a half,Spread across spreadsheets or emails,Yes,\n'
                    'Payroll queries,Sam Fox,Payroll,Answering staff payroll questions,Answer questions,120,8,Half or more,In one system,No,Sam Fox\n')
        jobs = [
            {'op': 'build', 'project': h.sample_text('sample-project.json'), 'agree': [{'id': 'I14', 'date': '2026-11-28'}, {'id': 'I17', 'date': '2026-11-28'}, {'id': 'I05', 'date': '2026-11-28'}],
             'stamp': '2026-11-28'},
            {'op': 'build', 'files': [{'text': practice, 'name': 'practice.csv'}], 'merges': [['I01', 'I02']], 'later': [{'text': practice, 'name': 'practice.csv'}],
             'settings': {'hourly': [['Partners', 9000], ['Finance', 2350], ['Other', 1800]]}, 'round': {'start': '2027-02-01'}, 'snapshot': '2027-01-25', 'stamp': '2027-01-25'},
        ]
        pl = json.loads(h.sample_text('sample-project.json'))['pilots'][1]
        jobs.append({'op': 'judge', 'charter': dict(pl, evidence={'timelog': {'name': 't', 'text': 'Date,Phase,Minutes\n32/12/2026,before,5\n' * 3 + '2026-10-01,during,4\n' * 3}})})
        self.compare(jobs, 'review findings')
        res = h.run_python(jobs[1])
        self.assertEqual(res['later'][0]['added'], [], 'merged rows are not added back')

    def test_a_housing_cooperative(self):
        """Loop 8: a third kind of organisation, read and judged the same way by both versions."""
        fx = lambda n: open(os.path.join(h.ROOT, 'tests', 'fixtures', n), encoding='utf-8', newline='').read()
        ideas, timelog, usage = fx('coop-ideas.csv'), fx('coop-timelog.csv'), fx('coop-usage.csv')
        jobs = [{'op': 'readIdeas', 'text': ideas, 'name': 'coop-ideas.csv'},
                {'op': 'build', 'files': [{'text': ideas, 'name': 'coop-ideas.csv'}], 'merges': [['I01', 'I09']], 'round': {'start': '2027-03-01'},
                 'agree': [{'id': 'I01', 'date': '2027-01-20'}], 'evidence': [{'id': 'I01', 'evidence': {'timelog': {'name': 't', 'text': timelog},
                                                                                                     'usage': {'name': 'u', 'text': usage}, 'errorlog': None, 'saleslog': None}}],
                 'stamp': '2027-04-20'},
                {'op': 'parseWhen', 'values': ['3/4/2027', '13/4/2027', '4/13/2027', '1/14/27 9:02:11']},
                {'op': 'readers', 'values': ['monthly', 'fortnightly', '4 a year', '2 days', '3 weeks', 'rarely', 'a lot', '1,5 hrs']}]
        self.compare(jobs, 'housing co-operative')

    def test_damaged_project_files(self):
        base = json.loads(h.sample_text('sample-project.json'))
        variants = ['', 'null', '[]', '{}', '{"app": "other"}', 'not json', '{"ideas": "x"}', '\ufeff' + h.sample_text('sample-project.json')]
        b2 = json.loads(json.dumps(base))
        b2['ideas'][0]['volume'] = ['a', 5, None]
        b2['ideas'][1]['id'] = 'I1'
        b2['ideas'][2]['set'] = {'feasData': 9, 'effort': -3, 'start': 'soon', 'prevent': [1, 2, 3]}
        b2['ideas'].append(dict(b2['ideas'][3]))
        b2['pilots'][0]['level'] = 85
        b2['pilots'][1]['start'] = ''
        b2['settings']['weights'] = [1, 2]
        b2['settings']['hourly'] = [['Shops', 'x'], ['', 3], ['Finance', 99999999]]
        b2['round']['pinned'] = ['I03', 'I99', 7]
        b2['decisions'].append({'verdict': 'maybe', 'saving': 'x'})
        b2['saved'] = 12
        variants.append(json.dumps(b2))
        b3 = json.loads(json.dumps(base))
        b3['settings']['fullMarks'] = 1.0
        b3['settings']['level'] = 95.0
        b3['ideas'][0]['n'] = 1.5
        b3['ideas'][0]['title'] = 42
        b3['ideas'][1]['title'] = 1e20
        b3['ideas'][2]['volume'] = [1e3, 2e3, True]
        variants.append(json.dumps(b3))
        self.compare([{'op': 'readProject', 'text': v} for v in variants], 'damaged projects')


if __name__ == '__main__':
    unittest.main()
