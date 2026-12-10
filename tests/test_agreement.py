"""The Python companion must agree with the app's model, exactly.

Cuts the model out of the built app (app/index.html, between the MODEL START
and MODEL END markers), runs it in Node.js through tests/js_runner.js, runs
the Python port on the same input, and compares a summary of everything the
two produce: tables read, stages, the bridge, every pair, the checks, both
forecasts and the full text of every export.

Build the app first:  python3 tools/build_app.py
"""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'companion'))

from whatmoved import model as wm  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'sample')
APP = os.path.join(ROOT, 'app', 'index.html')
NODE = shutil.which('node')


def read_text(*parts):
    """A sample file's text exactly as stored (no newline translation)."""
    with open(os.path.join(SAMPLE, *parts), 'rb') as f:
        return f.read().decode('utf-8')


def sample_file(*parts):
    return {'name': parts[-1], 'text': read_text(*parts)}


def weekly(n=None):
    names = sorted(x for x in os.listdir(os.path.join(SAMPLE, 'weekly')) if x.endswith('.csv'))
    if n:
        names = names[-n:]
    return [sample_file('weekly', x) for x in names]


def model_text():
    if not os.path.exists(APP):
        raise AssertionError('app/index.html is missing; run python3 tools/build_app.py first')
    with open(APP, encoding='utf-8') as f:
        html = f.read()
    start, end = html.find('/* MODEL START */'), html.find('/* MODEL END */')
    if start < 0 or end < start:
        raise AssertionError('app/index.html has no MODEL START / MODEL END markers; run tools/build_app.py')
    return html[start:end + len('/* MODEL END */')]


# ------------------------------------------------------------ hand-made inputs

def make_xlsx(sheets):
    """A small but real .xlsx: shared strings, inline strings, numbers and booleans, deflated.

    A row may be {'r': N, 'cells': [...]} to jump to row N, or {'r': N} for a
    self-closing empty row; a string starting 'rawsi:' goes into the shared
    strings as raw XML.
    """
    shared, index = [], {}

    def sst(s):
        if s not in index:
            index[s] = len(shared)
            shared.append(s)
        return index[s]

    def esc(s):
        return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
    sheet_xml = []
    for _name, rows in sheets:
        out = []
        number = 0
        for item in rows:
            number = item['r'] if isinstance(item, dict) else number + 1
            if isinstance(item, dict) and 'cells' not in item:
                out.append('<row r="%d"/>' % number)
                continue
            row = item['cells'] if isinstance(item, dict) else item
            cells = []
            for ci, v in enumerate(row):
                ref = chr(65 + ci) + str(number)
                if v is None:
                    continue
                if isinstance(v, bool):
                    cells.append('<c r="%s" t="b"><v>%d</v></c>' % (ref, v))
                elif isinstance(v, (int, float)):
                    cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                elif v.startswith('inline:'):
                    cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, esc(v[7:])))
                else:
                    cells.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sst(v)))
            out.append('<row r="%d" spans="1:%d">%s</row>' % (number, len(row), ''.join(cells)))
        sheet_xml.append('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.'
                         'openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>' % ''.join(out))
    wb = ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (esc(n), i + 1, i + 1) for i, (n, _) in enumerate(sheets))
    rels = ''.join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   'worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(sheets)))
    sst_xml = ''.join('<si>%s</si>' % s[6:] if s.startswith('rawsi:') else '<si><t xml:space="preserve">%s</t></si>' % esc(s)
                      for s in shared)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types/>')
        z.writestr('xl/workbook.xml', '<?xml version="1.0"?><workbook xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets>%s</sheets></workbook>' % wb)
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0"?><Relationships>%s</Relationships>' % rels)
        z.writestr('xl/sharedStrings.xml', '<?xml version="1.0"?><sst count="%d">%s</sst>' % (len(shared), sst_xml))
        for i, x in enumerate(sheet_xml):
            z.writestr('xl/worksheets/sheet%d.xml' % (i + 1), x)
    return buf.getvalue()


XLSX_HEADER = ['Deal ID', 'Deal Name', 'Company', 'Owner', 'Stage', 'Amount', 'Close Date', 'Created', 'Won']
XLSX_WEEK1 = [
    ['Pipeline export', None, None], XLSX_HEADER,
    ['X-1', 'Kite Labs - pilot', 'Kite Labs', 'Ann Lee', 'Proposal', 12000, 46371, 46280, False],
    ['X-2', 'Orbit & Co - training', 'Orbit & Co', 'Bob Ray', 'inline:Qualified', 4500.5, 46380, 46200, False],
    ['X-3', 'Pine Ltd - licence', 'Pine Ltd', 'Ann Lee', 'Negotiation', '£7,250', '2027-02-01', '2026-09-01', False],
    ['X-4', 'Quill - retainer', 'Quill', 'Bob Ray', 'Proposal', 3000, 46360, 46300, False],
]
XLSX_WEEK2 = [
    XLSX_HEADER,
    ['X-1', 'Kite Labs - pilot', 'Kite Labs', 'Ann Lee', 'Closed won', 12000, 46364, 46280, True],
    ['X-2', 'Orbit & Co - training', 'Orbit & Co', 'Bob Ray', 'Proposal', 5000, 46400, 46200, False],
    ['X-3', 'Pine Ltd - licence', 'Pine Ltd', 'Ann Lee', 'Negotiation', '£7,250', '2026-12-20', '2026-09-01', False],
    ['X-5', 'Rook - new deal', 'Rook', None, 'Qualified', 900, 46385, 46360, False],
]

DECIMAL_COMMA_A = (
    'Deal - ID;Deal - Title;Deal - Organization;Deal - Owner;Deal - Stage;Deal - Status;Deal - Value;Deal - Currency;'
    'Deal - Expected close date;Deal - Deal created\r\n'
    '1;Alpha – Projekt;Alpha GmbH;Jo Brandt;Proposal Made;open;12.500,00;EUR;15.12.2026;01.10.2026\r\n'
    '2;Beta Rollout;Beta SA;Jo Brandt;Negotiations Started;open;1.250,5;EUR;20.12.2026;02.10.2026\r\n'
    '3;Gamma Lizenz;Gamma BV;Lena Vogel;Qualified;open;€ 3.000;EUR;01.11.2026;03.10.2026\r\n'
    '4;Delta Schulung;Delta AG;Lena Vogel;Contact Made;open;750;EUR;30.12.2026;04.10.2026\r\n'
)
DECIMAL_COMMA_B = (
    'Deal - ID;Deal - Title;Deal - Organization;Deal - Owner;Deal - Stage;Deal - Status;Deal - Value;Deal - Currency;'
    'Deal - Expected close date;Deal - Deal created\r\n'
    '1;Alpha – Projekt;Alpha GmbH;Jo Brandt;Negotiations Started;open;13.000,00;EUR;15.12.2026;01.10.2026\r\n'
    '2;Beta Rollout;Beta SA;Jo Brandt;Negotiations Started;lost;1.250,5;EUR;20.12.2026;02.10.2026\r\n'
    '3;Gamma Lizenz;Gamma BV;Lena Vogel;Qualified;open;€ 3.000;EUR;10.01.2027;03.10.2026\r\n'
    '5;Epsilon;Epsilon KG;Jo Brandt;Proposal Made;open;2.000,75 €;EUR;18.12.2026;03.12.2026\r\n'
)

US_A = (
    'Deal Name,Account,Owner,Stage,Amount,Close Date,Created,Last Activity,Next Activity Date\n'
    'Alpha deal,Alpha Inc,Sam Lee,Proposal,"$5,000",12/31/2026,10/15/2026,11/20/2026,\n'
    'Bravo deal,Bravo LLC,Sam Lee,Demo,"$12,500.50",11/03/2026,09/01/2026,11/25/2026,\n'
    'Charlie deal,Charlie Co,Kim Park,Negotiation,$800,01/15/2027,10/20/2026,11/02/2026,\n'
    'Delta deal,Delta Corp,Kim Park,Qualified,"$2,000",12/05/2026,11/01/2026,,\n'
    'Foxtrot deal,Foxtrot Inc,Sam Lee,Closed Lost,"$4,000",11/20/2026,08/01/2026,11/20/2026,\n'
)
US_B = (
    'Deal Name,Account,Owner,Stage,Amount,Close Date,Created,Last Activity,Next Activity Date\n'
    'Alpha deal,Alpha Inc,Sam Lee,Negotiation,"$5,500",12/31/2026,10/15/2026,12/04/2026,12/10/2026\n'
    'Bravo deals,Bravo LLC,Sam Lee,Closed Won,"$12,500.50",12/02/2026,09/01/2026,12/02/2026,\n'
    'Charlie deal,Charlie Co,Kim Park,Negotiation,$800,12/15/2026,10/20/2026,11/02/2026,\n'
    'Echo deal,Echo Ltd,Kim Park,Proposal,"$3,000",12/20/2026,12/03/2026,12/03/2026,\n'
    'Foxtrot deal,Foxtrot Inc,Sam Lee,Proposal,"$4,000",12/22/2026,08/01/2026,12/01/2026,12/01/2026\n'
    'Golf deal,Golf Co,Kim Park,Qualified,"$1,000",03/01/2028,12/01/2026,12/01/2026,\n'
)

CURRENCIES_A = (
    'Deal,Account,Owner,Stage,Amount,Currency,Close date\n'
    'Deal one,One Co,Ann Lee,Proposal,1000,USD,2026-12-15\n'
    'Deal two,Two Co,Ann Lee,Proposal,"£2,000",,2026-12-16\n'
    'Deal three,Three Co,Bob Ray,Demo,3000,EUR,2026-12-17\n'
    'Deal four,Four Co,Bob Ray,Demo,1234.565,USD,2026-12-18\n'
    'Deal five,Five Co,Bob Ray,Demo,£999.99,GBP,2026-12-19\n'
    'Deal six,Six Co,Ann Lee,Demo,GBP 10.5k,,2026-11-19\n'
)
CURRENCIES_B = (
    'Deal,Account,Owner,Stage,Amount,Currency,Close date\n'
    'Deal one,One Co,Ann Lee,Negotiation,1100,USD,2026-12-15\n'
    'Deal two,Two Co,Ann Lee,Proposal,"£2,000",,2027-01-16\n'
    'Deal three,Three Co,Bob Ray,Demo,3000,EUR,2026-12-17\n'
    'Deal four,Four Co,Bob Ray,Demo,"1,234.565",USD,2026-12-18\n'
    'Deal five,Five Co,Bob Ray,Demo,(999.99),GBP,2026-12-19\n'
    'Deal seven,Seven Co,Ann Lee,Proposal,US$ 2.5k,,2026-12-29\n'
)

LONG = 'X' * 59 + '\U0001F680 tail'
MESSY_A = (
    'Acme Pipeline Report\n'
    'Generated: 01/12/2026 09:15\n'
    'Filtered by: Region = UK\n'
    '\n'
    'Opportunity Owner,Opportunity ID,Account Name,Opportunity Name,Stage,Amount,Probability (%),Close Date,'
    'Created Date,Last Activity,Next Step,Forecast Category,Days in Stage,Push Count,Loss Reason\n'
    '"Reid, Callum",OPP-1,Acme Ltd,Acme Ltd - renewal,Proposal/Price Quote,"£12,500",75%,15/12/2026,01/10/2026,'
    '25/11/2026,Send quote,Commit,12,0,\n'
    ',OPP-2,Bravo & Sons,Bravo & Sons - training,Negotiation/Review,"£1,200",90%,20/12/2026,05/10/2026,02/11/2026,,'
    'Best Case,40,2,\n'
    ',OPP-3,Café Crème,Café Crème - workshop,Prospecting,£800,10%,03/01/2027,20/11/2026,28/11/2026,Call,Pipeline,,,\n'
    'Subtotal,,,,,"£14,500",,,,,,,,,\n'
    'Aisha Kamara,OPP-4,Zeta Group,！Wow deal,Value Proposition,"£5,000",50%,10/12/2026,01/09/2026,30/11/2026,'
    'Demo,,,,\n'
    'Aisha Kamara,OPP-5,Zeta Group,\U0001F680 Rocket deal,Value Proposition,"£5,000",50%,11/12/2026,01/09/2026,'
    '30/11/2026,Demo,,,,\n'
    'Aisha Kamara,OPP-6,Old Mill,Old Mill - coaching,Closed Won,"£3,000",100%,25/11/2026,01/08/2026,25/11/2026,,,,,\n'
    'aisha.kamara@example.com,OPP-7,Yard Co,Yard Co - licence,Needs Analysis,"£9,999.995",20%,01/12/2026,01/07/2026,'
    '01/08/2026,,Omitted,,,\n'
    'Aisha Kamara,OPP-1,Acme Ltd,' + LONG + ',Proposal/Price Quote,"£12,500",75%,15/12/2026,01/10/2026,25/11/2026,'
    ',,,,\n'
    'Subtotal,,,,,"£23,000",,,,,,,,,\n'
    'Grand Totals (7 records),,,,,"£37,500"\n'
    'Confidential Information - Do Not Distribute\n'
)
MESSY_B = (
    'Acme Pipeline Report\n'
    'Generated: 08/12/2026 09:15\n'
    '\n'
    'Opportunity Owner,Opportunity ID,Account Name,Opportunity Name,Stage,Amount,Probability (%),Close Date,'
    'Created Date,Last Activity,Next Step,Forecast Category,Days in Stage,Push Count,Loss Reason\n'
    'Callum Reid,OPP-1,Acme Ltd,Acme Ltd - renewal,Negotiation/Review,"£15,000",90%,22/01/2027,01/10/2026,'
    '07/12/2026,Send contract,Commit,3,1,\n'
    ',OPP-2,Bravo & Sons,Bravo & Sons - training,Closed Lost,"£1,200",0%,05/12/2026,05/10/2026,05/12/2026,,,,,\n'
    ',OPP-3,Café Crème,Café Crème - workshop,Id. Decision Makers,£800,60%,03/01/2027,20/11/2026,06/12/2026,Call,'
    'Pipeline,,,\n'
    'Subtotal,,,,,"£17,000",,,,,,,,,\n'
    'Aisha Kamara,OPP-4,Zeta Group,！Wow deal,Value Proposition,"£5,000",50%,10/12/2026,01/09/2026,30/11/2026,'
    'Demo,,,,\n'
    'Aisha Kamara,OPP-5,Zeta Group,\U0001F680 Rocket deal,Value Proposition,"£5,000",50%,11/12/2026,01/09/2026,'
    '30/11/2026,Demo,,,,\n'
    'Aisha Kamara,OPP-6,Old Mill,Old Mill - coaching,Closed Won,"£3,000",100%,25/11/2026,01/08/2026,25/11/2026,,,,,\n'
    'Aisha Kamara,OPP-8,Yard Co,Yard Co licence,Needs Analysis,"£9,999.995",20%,01/12/2026,01/07/2026,'
    '01/08/2026,,,,,\n'
    'Aisha Kamara,OPP-9,Zeta Group,！Wow deals,Perception Analysis,"£5,000",70%,12/12/2026,05/12/2026,06/12/2026,'
    'Demo,Commit,,,\n'
    'Tom Whitlock,,Nowhere Ltd,Nowhere - test,,,,,,,,,,,\n'
    'Tom Whitlock,OPP-10,Nowhere Ltd,Nowhere - big one,Prospecting,"£2,000",80%,18/12/2026,07/12/2026,07/12/2026,'
    'Call,,,,\n'
    'Subtotal,,,,,"£23,000",,,,,,,,,\n'
    'Grand Totals (8 records),,,,,"£40,000"\n'
)

TRACKER_UNDATED = (
    'Company,Value,Status,Lead,Expected by\n'
    'Somewhere,£500,Proposal sent,Mei,05 Jan 2027\n'
)
TRACKER_DATED = (
    'Company,Value,Status,Lead,Expected by,Last contact\n'
    'Somewhere,£500,Agreed,Mei,02 Dec 2026,02/12/2026\n'
    'Elsewhere,"£1,500",Meeting booked,Jonah,Dec 20th 2026,03/12/2026\n'
    'Anywhere,,To contact,Mei,Monday 21 December 2026,\n'
)


MILLBROOK_RETAINER = 'id:18240062937'  # Millbrook Brewing - AI coaching retainer in the sample exports
with open(os.path.join(SAMPLE, 'agreed-2026-11-30.json'), encoding='utf-8') as _f:
    AGREED_SAMPLE = json.load(_f)['agreed']  # what the sample review on 30 Nov agreed, as the app loads it
AGREED_SPEC = {
    MILLBROOK_RETAINER: {'on': '2026-11-30', 'close': '2027-01-29', 'nextStep': 'Call FD'},
    'id:18240065830': {'on': '2026-12-07', 'close': '2027-02-26', 'note': 'x'},  # Pennant Housing - Team workshop day
    'id:does-not-exist': {'on': '2026-11-30', 'close': '2027-01-01', 'name': 'Ghost deal'},
}
AGREED_MIXED = {
    'id:18240038196': {'on': '2026-11-30', 'close': '2027-01-29', 'nextStep': 'pilot session'},
    'id:18240059994': {'on': '2026-11-30', 'close': '2027-01-11', 'stage': 'Proposal', 'amount': '30000'},
    'id:18240032267': {'on': '2026-11-23', 'note': 'chase'},
    'id:18240065830': {'on': '2026-11-30', 'note': 'call'},
    'id:18240066702': {'on': '2026-11-30', 'nextStep': 'x', 'was': {'nextStep': 'Old step'}},
    'id:18240068575': {'on': '2026-11-30', 'amount': 'abc'},
    'id:18240073840': {'on': '2026-12-01', 'stage': 'presentation scheduled'},
    'id:18240068608': {'on': '2026-11-30', 'amount': 1, 'close': '2026-12-24', 'nextStep': 'Sign'},
    'id:gone-too': {'on': '2026-11-30', 'owner': 'Ann Other'},
    'id:not-yet-agreed': {'close': '2027-03-01'},
}

OWNERS_A = (
    'Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date\n'
    '1,Alpha,Alpha Ltd,Priya Natarajan,Proposal,1000,2026-12-15\n'
    '2,Beta,Beta Ltd,P Natarajan,Proposal,2000,2026-12-16\n'
    '3,Gamma,Gamma Ltd,Priya N,Negotiation,3000,2026-12-17\n'
    '4,Delta,Delta Ltd,Tom,Proposal,4000,2026-12-18\n'
    '5,Echo,Echo Ltd,Tom Whitlock,Proposal,5000,2026-12-19\n'
    '6,Foxtrot,Foxtrot Ltd,Priya,Demo,6000,2026-12-20\n'
)
OWNERS_B = (
    'Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date\n'
    '1,Alpha,Alpha Ltd,Priya Natarajan,Negotiation,1000,2026-12-15\n'
    '2,Beta,Beta Ltd,"Natarajan, Priya",Proposal,2500,2026-12-16\n'
    '3,Gamma,Gamma Ltd,Priya N,Closed Won,3000,2026-12-04\n'
    '4,Delta,Delta Ltd,Tom,Proposal,4000,2027-01-18\n'
    '5,Echo,Echo Ltd,Tom Whitlock,Proposal,5000,2026-12-19\n'
    '6,Foxtrot,Foxtrot Ltd,Priya,Demo,6000,2026-12-20\n'
    '7,Golf,Golf Ltd,T Whitlock,Proposal,700,2026-12-22\n'
)

PIPES_HEADER = 'Record ID,Deal Name,Deal Stage,Amount,Close Date,Create Date,Deal owner,Associated Company,Pipeline\n'
PIPES_A = PIPES_HEADER + (
    '101,Alpha - licence,Contract sent,1000,2026-12-15,2026-10-01,Ann Lee,Alpha,Sales Pipeline\n'
    '102,Alpha - renewal,Renewal due,2000,2026-12-16,2026-10-01,Ann Lee,Alpha,Renewals\n'
    '103,Beta - renewal,Renewal quoted,3000,2026-12-20,2026-09-01,Bob Ray,Beta,Renewals\n'
    '104,Gamma - pilot,Appointment scheduled,4000,2026-12-05,2026-11-01,Bob Ray,Gamma,Sales Pipeline\n'
    '105,Delta - renewal,Renewal due,500,2026-12-28,2026-11-01,Bob Ray,Delta,\n'
)
PIPES_B = PIPES_HEADER + (
    '101,Alpha - licence,Closed won,1000,2026-12-03,2026-10-01,Ann Lee,Alpha,Sales Pipeline\n'
    '102,Alpha - renewal,Renewal due,2000,2027-01-20,2026-10-01,Ann Lee,Alpha,Renewals\n'
    '103,Beta - renewal,Closed won,3000,2026-12-04,2026-09-01,Bob Ray,Beta,Renewals\n'
    '104,Gamma - pilot,Qualified to buy,4500,2026-12-05,2026-11-01,Bob Ray,Gamma,Sales Pipeline\n'
    '105,Delta - renewal,Renewal quoted,500,2026-12-28,2026-11-01,Bob Ray,Delta,\n'
    '106,Echo - renewal,Renewal due,1500,2026-12-30,2026-12-02,Ann Lee,Echo,Renewals\n'
)

XLSX_GAPS_WEEK1 = [
    ['Pipeline export'], XLSX_HEADER,
    ['X-1', 'Kite Labs - pilot', 'Kite Labs', 'Ann Lee', 'Proposal', 12000, 46371, 46280, False],
    {'r': 6, 'cells': ['X-2', 'rawsi:<t>Rocket &#128640; deal &#1114112;</t>',
                       'rawsi:<r><t>Kyoto Tea</t></r><rPh sb="0" eb="2"><t>KYOTO</t></rPh>', 'Bob Ray', 'Qualified',
                       4500, 46380, 46200, False]},
    {'r': 7},
    ['X-3', 'Pine Ltd - licence', 'Pine Ltd', 'Ann Lee', 'Negotiation', '£7,250', '2027-02-01', '2026-09-01', False],
]
XLSX_GAPS_WEEK2 = [
    XLSX_HEADER,
    {'r': 4, 'cells': ['X-1', 'Kite Labs - pilot', 'Kite Labs', 'Ann Lee', 'Closed won', 12000, 46364, 46280, True]},
    {'r': 5},
    ['X-2', 'rawsi:<t>Rocket &#128640; deal &#1114112;</t>',
     'rawsi:<r><t>Kyoto Tea</t></r><rPh sb="0" eb="2"><t>KYOTO</t></rPh>', 'Bob Ray', 'Proposal', 5000, 46400, 46200, False],
    {'r': 9, 'cells': ['X-6', 'Wren - new', 'Wren', 'Ann Lee', 'Proposal', 800, 46375, 46360, False]},
]

AMOUNTS_A = (
    'Deal,Account,Owner,Stage,Amount,Close date\n'
    'Dollar deal,Dollar Co,Ann Lee,Proposal,"US$1,200",2026-12-15\n'
    'Maple deal,Maple Co,Ann Lee,Proposal,CA$300,2026-12-16\n'
    'Lion deal,Lion Co,Bob Ray,Demo,S$50,2026-12-17\n'
    'Odd deal,Odd Co,Bob Ray,Demo,"1.234,567,89",2026-12-18\n'
    'Plain deal,Plain Co,Bob Ray,Demo,£500,2026-12-19\n'
    'Kiwi deal,Kiwi Co,Ann Lee,Demo,A$75,2026-12-20\n'
)
AMOUNTS_B = (
    'Deal,Account,Owner,Stage,Amount,Close date\n'
    'Dollar deal,Dollar Co,Ann Lee,Negotiation,"US$1,500",2026-12-15\n'
    'Maple deal,Maple Co,Ann Lee,Proposal,CA$ 300,2027-01-16\n'
    'Lion deal,Lion Co,Bob Ray,Demo,SGD 50,2026-12-17\n'
    'Odd deal,Odd Co,Bob Ray,Demo,"1.234,56",2026-12-18\n'
    'Plain deal,Plain Co,Bob Ray,Demo,£500,2026-12-19\n'
    'Kiwi deal,Kiwi Co,Ann Lee,Demo,NZ$75,2026-12-20\n'
)


def review_case():
    """The six sample weeks with the sample review, some checks marked as the app marks them."""
    files = weekly(6) + [sample_file('targets-2026-q4.csv')]
    ids = [i['id'] for i in wm.analyse({'files': files, 'agreed': AGREED_SAMPLE})['issues']]
    review = {ids[0]: 'discussed', ids[2]: 'fixed', ids[4]: 'ok', ids[5]: '', 'no-such@id:1': 'ok'}
    return {'files': files, 'settings': {}, 'agreed': AGREED_SAMPLE, 'review': review}


def text_file(name, text, **extra):
    f = {'name': name, 'text': text}
    f.update(extra)
    return f


CASES = [
    ('sample six weeks with targets', lambda: {'files': weekly(6) + [sample_file('targets-2026-q4.csv')], 'settings': {}}),
    ('messy Salesforce report', lambda: {'files': [sample_file('messy', 'report-2026-11-30.csv'),
                                                   sample_file('messy', 'report-2026-12-07.csv')], 'settings': {}}),
    ('Pipedrive EU export', lambda: {'files': [sample_file('messy', 'pipedrive-eu-2026-11-30.csv'),
                                               sample_file('messy', 'pipedrive-eu-2026-12-07.csv')], 'settings': {}}),
    ('sponsor tracker, all open', lambda: {'files': [sample_file('sponsors', 'sponsor-tracker-2026-11-30.csv'),
                                                     sample_file('sponsors', 'sponsor-tracker-2026-12-07.csv')],
                                           'settings': {'window': {'mode': 'all'}}}),
    ('all 28 weeks, financial year from April', lambda: {'files': weekly(), 'settings': {'window': {'mode': 'year'},
                                                                                         'fyStart': 4}}),
    ('empty file and header only', lambda: {'files': [text_file('empty.csv', ''),
                                                      text_file('header-only.csv', 'Deal,Amount,Close date\r\n')],
                                            'settings': {}}),
    ('empty file beside real exports', lambda: {'files': [text_file('empty.csv', '')] + weekly(2), 'settings': {}}),
    ('decimal commas', lambda: {'files': [text_file('pipedrive-2026-11-30.csv', DECIMAL_COMMA_A),
                                          text_file('pipedrive-2026-12-07.csv', DECIMAL_COMMA_B)], 'settings': {}}),
    ('US dates', lambda: {'files': [text_file('us-export-2026-11-30.csv', US_A),
                                    text_file('us-export-2026-12-07.csv', US_B)], 'settings': {}}),
    ('two currencies and a rate', lambda: {'files': [text_file('fx-2026-11-30.csv', CURRENCIES_A),
                                                     text_file('fx-2026-12-07.csv', CURRENCIES_B)],
                                           'settings': {'rates': {'USD': 0.8}}}),
    ('messy grouped report with odd rows', lambda: {'files': [text_file('acme-a.csv', MESSY_A),
                                                              text_file('acme-b.csv', MESSY_B)],
                                                    'settings': {'staleDays': 14}}),
    ('saved stages, aliases, team target, custom window', lambda: {
        'files': [text_file('acme-a.csv', MESSY_A), text_file('acme-b.csv', MESSY_B)],
        'settings': {'window': {'mode': 'custom', 'start': '2026-12-01', 'end': '2027-01-31'},
                     'stages': [{'name': 'Negotiation/Review', 'kind': 'open', 'prob': 0.85},
                                {'name': 'Proposal/Price Quote', 'prob': 0.6}],
                     'ownerAliases': {'Callum Reid': 'Cal Reid'},
                     'targets': {'_team': 120000, 'Callum Reid': 50000.5, 'Aisha Kamara': 30000}}}),
    ('trackers with and without a date', lambda: {'files': [text_file('tracker.csv', TRACKER_UNDATED),
                                                            text_file('tracker-latest.csv', TRACKER_DATED)],
                                                  'settings': {'window': {'mode': 'next-quarter'}}}),
    ('one export only, month window', lambda: {'files': weekly(1), 'settings': {'window': {'mode': 'month'}}}),
    ('chosen from and to, half year', lambda: {'files': weekly(4), 'settings': {
        'from': 'deals-2026-11-16.csv', 'to': 'deals-2026-11-30.csv', 'window': {'mode': 'half'}, 'fyStart': 4}}),
    ('same date twice, dates set by hand', lambda: {'files': [
        dict(sample_file('weekly', 'deals-2026-12-07.csv'), name='this-week.csv', date='2026-12-07'),
        dict(sample_file('weekly', 'deals-2026-11-30.csv'), name='last-week.csv', date='2026-12-07', order='mdy')],
        'settings': {}}),
    ('xlsx workbook with two sheets', lambda: {'files': [
        {'name': 'pipeline.xlsx', 'xlsx': base64.b64encode(make_xlsx([('2026-11-30', XLSX_WEEK1),
                                                                     ('2026-12-07', XLSX_WEEK2)])).decode('ascii')}],
        'settings': {}}),
    ('(a) six weeks with the sample review agreed', lambda: {
        'files': weekly(6) + [sample_file('targets-2026-q4.csv')], 'settings': {}, 'agreed': AGREED_SAMPLE,
        'reviewDate': '2026-11-30'}),
    ('(a) six weeks with what was agreed', lambda: {
        'files': weekly(6) + [sample_file('targets-2026-q4.csv')], 'settings': {}, 'agreed': AGREED_SPEC}),
    ('(a) every kind of promise', lambda: {'files': weekly(6), 'settings': {}, 'agreed': AGREED_MIXED}),
    ('(b) one person written several ways', lambda: {
        'files': [text_file('team-2026-11-30.csv', OWNERS_A), text_file('team-2026-12-07.csv', OWNERS_B)],
        'settings': {'ownerKeep': ['Tom'], 'targets': {'P Natarajan': 50000, 'Tom': 10000, 'Tom Whitlock': 20000}}}),
    ('(c) two pipelines, renewals only', lambda: {
        'files': [text_file('hubspot-2026-11-30.csv', PIPES_A), text_file('hubspot-2026-12-07.csv', PIPES_B)],
        'settings': {'pipelines': ['Renewals']}}),
    ('(c) two pipelines, empty choice', lambda: {
        'files': [text_file('hubspot-2026-11-30.csv', PIPES_A), text_file('hubspot-2026-12-07.csv', PIPES_B)],
        'settings': {'pipelines': []}}),
    ('(c) a pipeline nobody uses', lambda: {
        'files': [text_file('hubspot-2026-11-30.csv', PIPES_A.replace(',\n', ',Sales Pipeline\n')),
                  text_file('hubspot-2026-12-07.csv', PIPES_B.replace(',\n', ',Sales Pipeline\n'))],
        'settings': {'pipelines': ['Nope']}}),
    ('(c) sample renewals only', lambda: {'files': weekly(6), 'settings': {'pipelines': ['Renewals']}}),
    ('(d) xlsx with missing and self-closing rows', lambda: {'files': [
        {'name': 'gaps.xlsx', 'xlsx': base64.b64encode(make_xlsx([('2026-11-30', XLSX_GAPS_WEEK1),
                                                                 ('2026-12-07', XLSX_GAPS_WEEK2)])).decode('ascii')}],
        'settings': {}}),
    ('checks marked in the review', review_case),
    ('US dates in the file names', lambda: {'files': [text_file('us-export 11-30-2026.csv', US_A),
                                                      text_file('us-export 12-07-2026.csv', US_B)], 'settings': {}}),
    ('exports nine weeks apart', lambda: {'files': [sample_file('weekly', 'deals-2026-10-05.csv'),
                                                    sample_file('weekly', 'deals-2026-12-07.csv')], 'settings': {}}),
    ('a promise on a dollar deal', lambda: {
        'files': [text_file('fx-2026-11-30.csv', CURRENCIES_A), text_file('fx-2026-12-07.csv', CURRENCIES_B)],
        'settings': {'rates': {'USD': 0.8}},
        'agreed': {'nm:deal one|one': {'on': '2026-11-30', 'amount': 1200, 'close': '16/12/2026'},
                   'nm:deal two|two': {'on': '2026-12-07', 'close': '20 Jan 2027'}}}),
    ('(e) dollar marks and a doubtful amount', lambda: {
        'files': [text_file('amounts-2026-11-30.csv', AMOUNTS_A), text_file('amounts-2026-12-07.csv', AMOUNTS_B)],
        'settings': {'base': 'GBP', 'rates': {'USD': 0.8, 'CAD': 0.6}}}),
]


# ------------------------------------------------------------ the Python side

def py_files(input_):
    """Expands xlsx entries into one file of rows per sheet, as js_runner.js does."""
    files = []
    for f in input_['files']:
        if f.get('xlsx'):
            sheets = wm.read_xlsx(base64.b64decode(f['xlsx']))
            for s in sheets:
                name = f['name']
                if len(sheets) > 1:
                    name = name[:-5] + ' (' + s['name'] + ').xlsx'
                files.append({'name': name, 'rows': s['rows']})
        else:
            files.append(f)
    return files


TABLE_KEYS = ['name', 'kind', 'date', 'dateSource', 'layout', 'order', 'dateStyle', 'decimalComma', 'rowsRead', 'notes', 'skipped',
              'missing', 'mapping', 'auto', 'headers', 'preamble', 'deals', 'targets']


def summarise(input_):
    """The same summary as summarise() in tests/js_runner.js."""
    settings = input_.get('settings') or {}
    given = input_.get('agreed') or {}
    r = wm.analyse({'files': py_files(input_), 'settings': settings, 'agreed': given})
    tables = [{k: t.get(k) for k in TABLE_KEYS} for t in r['tables']]
    if not r['ok']:
        return {'ok': False, 'warnings': r['warnings'], 'tables': tables, 'pipelines': r.get('pipelines')}

    def keys(lst):
        return [(x['p'] if 'p' in x and 'a' not in x else x)['key'] for x in lst]
    review = input_.get('review') or {}
    agreed = {}
    choices = [{'close': '2027-01-15', 'note': 'Agreed in the review'}, {'stage': 'Proposal', 'amount': 12000},
               {'nextStep': 'Call the buyer, "soon"'}, {'note': ''}]
    for i, d in enumerate(r['B']['deals'][:4]):
        agreed[d['key']] = choices[i]
    messages = {o: wm.owner_message(r, o, review) for o in r['owners']}
    h = wm.headline(r)
    cmp = r['cmp']
    return {
        'ok': True, 'tables': tables, 'warnings': r['warnings'],
        'A': {'name': r['A']['name'], 'date': r['A']['date']} if r['A'] else None,
        'B': {'name': r['B']['name'], 'date': r['B']['date']},
        'window': r['window'], 'base': r['base'], 'currencies': r['currencies'],
        'stages': [{k: s[k] for k in ('name', 'kind', 'prob', 'order', 'key', 'probSource', 'count', 'openIndex')}
                   for s in r['stages']],
        'bridge': cmp['bridge'], 'counts': cmp['counts'], 'days': cmp['days'],
        'pairs': sorted(({k: p[k] for k in ('key', 'flow', 'delta', 'how', 'text', 'changes')} for p in cmp['pairs']),
                        key=lambda p: wm._u16(p['key'])),
        'lists': {k: keys(cmp[k]) for k in ('slips', 'pulls', 'stageMoves', 'won', 'lost', 'created', 'valueChanges',
                                            'ownerChanges')},
        'dealsB': r['B']['deals'],
        'histB': [r['hist'].get(id(d)) for d in r['B']['deals']],
        'issues': [{k: i[k] for k in ('id', 'code', 'severity', 'text', 'question', 'owner')} for i in r['issues']],
        'forecastA': r['forecastA'], 'forecastB': r['forecastB'],
        'owners': r['owners'], 'targets': r['targets'],
        'headline': h['text'] if h else None,
        'headlineParts': {k: h[k] for k in ('from', 'to', 'change', 'biggestOut', 'biggestIn')} if h else None,
        'movementsCSV': wm.movements_csv(r),
        'issuesCSV': wm.issues_csv(r, review),
        'forecastCSV': wm.forecast_csv(r),
        'dealsCSV': wm.deals_csv(r['B']),
        'summaryMarkdown': wm.summary_markdown(r, review),
        'ownerMessages': messages,
        'eml': wm.eml_draft('', 'Pipeline review ' + r['window']['label'] + ': deals to look at',
                            messages[r['owners'][0]]) if r['owners'] else None,
        'crmUpdate': wm.crm_update_csv(r, agreed),
        'crmUpdateGiven': wm.crm_update_csv(r, given),
        'promises': [{'key': it['key'], 'on': it['on'], 'name': it['name'], 'owner': it['owner'], 'status': it['status'],
                      'fields': it['fields'], 'dealKey': it['deal']['key'] if it['deal'] else None,
                      'text': wm.promise_text(it, r['base'])} for it in r['promises']],
        'weekly': r['weekly'],
        'merges': r['merges'],
        'pipelines': r['pipelines'],
        'followUpsICS': wm.follow_ups_ics(r, given, '20261210T090000Z'),
        'followUpsMade': wm.follow_ups_ics(r, agreed),
        'projectJSON': wm.project_json({'files': [f for f in input_['files'] if not f.get('xlsx')], 'settings': settings,
                                        'reviewDate': input_.get('reviewDate'), 'agreed': given}),
        'helpers': {
            'fnv1a': [wm.fnv1a(d['key']) for d in r['B']['deals']],
            'validIso': [wm.valid_iso(v) for v in ('2026-12-07', '2026-02-30', '2026-12-7', ' 2026-12-07', 20261207, None, 'soon')],
            'icsFold': [wm.ics_fold('SUMMARY:' + d['name'] + ' £ – \U0001F680 ' + d['name'] + ' ' + d['account'])
                        for d in r['B']['deals'][:5]],
            'exportDate': [wm.export_date(iso, style) for iso, style in (
                ('2027-01-29', 'iso'), ('2027-01-29', 'dmy'), ('2027-01-29', 'mdy'), ('2027-01-29', None), ('soon', 'dmy'),
                ('', 'mdy'))],
            'snapshotDateFromName': [wm.snapshot_date_from_name(*(n.split('|') + [None])[:2]) for n in (
                'x 03-04-2026.csv', 'x 03-04-2026.csv|mdy', 'x 13-04-2026.csv|mdy', 'x 04-13-2026.csv', 'x 31.12.2026.csv',
                'x 12_31_2026.csv|dmy', 'x 2026-12-07.csv|mdy', 'x 32-01-2026.csv')],
        },
    }


@unittest.skipUnless(NODE, 'node is not installed, so the JavaScript side cannot run')
class AgreementTest(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.model_path = os.path.join(cls.tmp.name, 'model.js')
        with open(cls.model_path, 'w', encoding='utf-8') as f:
            f.write(model_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_js(self, input_):
        proc = subprocess.run([NODE, os.path.join(HERE, 'js_runner.js'), self.model_path],
                              input=json.dumps(input_).encode('utf-8'), capture_output=True, timeout=120)
        if proc.returncode != 0:
            self.fail('js_runner.js failed: ' + proc.stderr.decode('utf-8', 'replace'))
        # Every JavaScript number is a double: read them as floats so a large one compares by value.
        return json.loads(proc.stdout.decode('utf-8'), parse_int=float)

    def check(self, name, make):
        input_ = make()
        js = self.run_js(input_)
        # Written as JSON.stringify would write it (NaN as null), then read back the same way as the JavaScript's.
        py = json.loads(wm.js_json(summarise(input_)), parse_int=float)
        self.assertEqual(sorted(py), sorted(js), name + ': different summary sections')
        for key in js:
            self.assertEqual(py[key], js[key], '%s: %s differs' % (name, key))
        return js

    def test_every_case_agrees(self):
        for name, make in CASES:
            with self.subTest(case=name):
                self.check(name, make)

    def test_sample_headline_is_the_known_one(self):
        js = self.check('sample', CASES[0][1])
        self.assertEqual(js['headline'], 'Since Monday 30 Nov, Q4 2026 pipeline went from £411,750 to £157,000: '
                                         '£192,500 pushed out, £67,000 won and £20,750 new.')
        self.assertTrue(js['bridge']['balanced'])

    def test_edge_cases_reach_the_paths_they_are_for(self):
        """Guards against a hand-made case quietly testing nothing."""
        empty = self.check('empty', CASES[5][1])
        self.assertFalse(empty['ok'])
        fx = self.check('fx', CASES[9][1])
        self.assertEqual(fx['base'], 'GBP')
        self.assertIn('EUR', fx['currencies'])
        self.assertTrue(any(d['unpriced'] for d in fx['dealsB']))
        us = self.check('us', CASES[8][1])
        self.assertEqual(us['tables'][0]['order'], 'mdy')
        dc = self.check('decimal comma', CASES[7][1])
        self.assertTrue(dc['tables'][0]['decimalComma'])
        xl = self.check('xlsx', CASES[16][1])
        self.assertEqual([t['name'] for t in xl['tables']], ['pipeline (2026-11-30).xlsx', 'pipeline (2026-12-07).xlsx'])
        messy = self.check('messy', CASES[10][1])
        reasons = [s['reason'] for s in messy['tables'][0]['skipped']]
        self.assertTrue(any(r.startswith('Same ID as row') for r in reasons))
        self.assertIn('Totals or footer row', reasons)

    def test_audit_cases_reach_their_paths(self):
        cases = dict(CASES)
        marked = self.check('review', cases['checks marked in the review'])
        plain = self.check('plain', cases['(a) six weeks with the sample review agreed'])
        self.assertNotEqual(marked['summaryMarkdown'], plain['summaryMarkdown'])
        self.assertIn('*To sort out*: %d checks open' % (len(plain['issues']) - 3), marked['summaryMarkdown'])
        us = self.check('us names', cases['US dates in the file names'])
        self.assertEqual([t['date'] for t in us['tables']], ['2026-11-30', '2026-12-07'])
        self.assertEqual(us['tables'][0]['dateStyle'], 'mdy')
        apart = self.check('apart', cases['exports nine weeks apart'])
        self.assertTrue(any('are 63 days apart' in w for w in apart['warnings']))
        dollars = self.check('dollars', cases['a promise on a dollar deal'])
        self.assertIn('amount $1,200 (the CRM says $1,100)', dollars['promises'][0]['text'])
        self.assertIn('close date 16 Dec 2026', dollars['promises'][0]['text'])
        self.assertIn('2027-01-20', dollars['crmUpdateGiven']['csv'])  # an ISO export gets ISO dates back
        messy = self.check('messy', cases['messy grouped report with odd rows'])
        self.assertIn('15/01/2027', messy['crmUpdate']['csv'])  # a UK export gets UK dates back
        self.assertIn('X-WR-CALNAME:Dates to watch\\, ', plain['followUpsICS']['ics'])

    def test_new_cases_reach_their_paths(self):
        cases = dict(CASES)
        review = self.check('sample review', cases['(a) six weeks with the sample review agreed'])
        self.assertEqual([p['status'] for p in review['promises']], ['not yet', 'kept', 'kept', 'closed'])
        self.assertIn('"reviewDate":"2026-11-30"', review['projectJSON'])
        nobody = self.check('no pipeline', cases['(c) a pipeline nobody uses'])
        self.assertFalse(nobody['ok'])
        self.assertEqual([p['on'] for p in nobody['pipelines']], [False, False])
        agreed = self.check('agreed', cases['(a) six weeks with what was agreed'])
        self.assertEqual([(p['key'], p['status']) for p in agreed['promises']],
                         [(MILLBROOK_RETAINER, 'not yet'), ('id:does-not-exist', 'gone')])
        self.assertIn('not-updated@' + MILLBROOK_RETAINER, [i['id'] for i in agreed['issues']])
        self.assertEqual(agreed['crmUpdateGiven']['rows'], 1)  # only the entry agreed on the export's own date
        self.assertGreater(agreed['followUpsICS']['events'], 0)
        self.assertEqual(len(agreed['weekly']['weeks']), 5)
        mixed = self.check('mixed', cases['(a) every kind of promise'])
        self.assertEqual({p['status'] for p in mixed['promises']}, {'not yet', 'partly', 'gone', 'kept', 'closed', 'noted'})
        owners = self.check('owners', cases['(b) one person written several ways'])
        self.assertEqual(sorted(m['key'] for m in owners['merges']), ['p natarajan', 'priya', 'priya n', 't whitlock'])
        self.assertIn('Tom', owners['owners'])
        pipes = self.check('pipelines', cases['(c) two pipelines, renewals only'])
        self.assertEqual([(p['name'], p['on']) for p in pipes['pipelines']], [('Renewals', True), ('Sales Pipeline', False)])
        self.assertEqual(sorted(d['id'] for d in pipes['dealsB']), ['102', '103', '105', '106'])
        gaps = self.check('gaps', cases['(d) xlsx with missing and self-closing rows'])
        self.assertEqual([d['line'] for d in gaps['tables'][0]['deals']], [3, 6, 8])
        self.assertEqual(gaps['tables'][0]['deals'][1]['account'], 'Kyoto Tea')
        money = self.check('amounts', cases['(e) dollar marks and a doubtful amount'])
        self.assertEqual([d['currency'] for d in money['tables'][0]['deals']], ['USD', 'CAD', 'SGD', None, 'GBP', 'AUD'])
        self.assertEqual(money['tables'][0]['deals'][3]['problems'], ['amount "1.234,567,89" is not a number'])


if __name__ == '__main__':
    unittest.main()
