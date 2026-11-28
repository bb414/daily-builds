"""Make the synthetic sample data in data/ (seeded, so every run writes the same files).

Everything here is invented: Kettlewick Bakehouse (ten shops, a bakehouse and a head office), its staff and their
ideas, the two pilots' time logs and usage exports, and Marrowby Garden Centre (a student consulting team's client).

    python tools/make_samples.py

Writes:
  data/kettlewick-ideas-form.csv        the staff survey export from a forms tool (long question headers, ISO timestamps)
  data/kettlewick-shop-workshop.csv     a deliberately messy second export (byte order mark, UK dates, other column order and
                                        wording, extra questions, blank rows, an empty response and unreadable answers)
  data/pilot-order-timelog.csv          pilot A time log (start and finish times, no phase column, outliers, unreadable rows)
  data/pilot-replies-timelog.csv        pilot B time log (phase column, mm:ss durations)
  data/pilot-order-usage.csv            pilot A usage export, one row per action
  data/pilot-replies-usage.csv          pilot B usage export, sessions per person per day
  data/marrowby-workshop.tsv            a student team's workshop table, tab-separated as if pasted from a spreadsheet
  data/sample-project.json              the bakery's project, worked through: merged, scored, two pilots run, one decided
  data/marrowby-project.json            the student workshop as a project
  data/exports/*.csv                    three department exports for the companion's merge command
  data/timelogs/*.csv                   the two pilot logs, named by idea, for the companion's logs command
  data/templates/*                      the idea template, form questions, time-log and usage templates
"""

import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

import proofofvalue.model as m  # noqa: E402

DATA = os.path.join(ROOT, 'data')
ORG = 'Kettlewick Bakehouse'

Q = {f[0]: f[2] for f in m.FIELDS}
MAIN_COLS = ['submitted', 'email', 'name', 'dept', 'site', 'title', 'process', 'help', 'volume', 'minutes', 'share', 'errRate', 'errCost', 'revenue',
             'dataOwner', 'dataWhere', 'systems', 'customer', 'personal', 'people', 'owner', 'notes']

# The staff survey: (when, name, team, site, idea, task today, help, volume, minutes, share, mistakes per 100, cost of a mistake, extra sales,
# data owner, where the data lives, systems, customers see it, personal data, decisions about people, pilot owner, notes)
MAIN = [
    ('2026-07-14 08:41:12', 'Joanne Pike', 'Shops', 'Market Street', "Tomorrow's order from today's leftovers",
     'Every evening the shop manager counts what is left on the shelves, writes it on the waste sheet, then works out tomorrow\'s order for the bakehouse from memory and last week\'s sheet. On busy days the order is a guess.',
     'Forecast or plan; Pull details out of documents or forms', '300', '25', 'Half or more', '6', '18', '', 'Callum Reid (area manager)', 'In one system',
     'Till and sales; Ordering and stock', 'No', 'No', 'No', 'Joanne Pike', 'Happy to trial it at Market Street first.'),
    ('2026-07-14 09:15:40', 'Callum Reid', 'Shops', 'Head office', 'Rota builder from footfall',
     'Building the weekly rota for each shop from the footfall counts and who is available. Area managers lose most of Monday morning to it.',
     'Forecast or plan', '43', '90', 'About a quarter to a half', '10', '45', '', 'HR', 'Spread across spreadsheets or emails', 'Rota and payroll; Till and sales',
     'No', 'Yes', 'Yes', '', ''),
    ('2026-07-14 10:02:03', 'Dev Malhotra', 'Bakehouse', 'The Bakehouse', 'Allergen questions at the counter',
     'Customers ask whether a product contains nuts, sesame or gluten. Staff check the allergen folder behind the counter, which is slow when there\'s a queue, and new starters are nervous about "getting it wrong".',
     'Answer questions', 'about 1,200', '3', 'Half or more', '1 in 200', '250', '', 'Technical manager', 'Mostly on paper', 'Production or job sheets',
     'Yes', 'No', 'No', 'Dev Malhotra', 'Must never guess: a wrong answer could make someone ill.'),
    ('2026-07-14 11:30:55', 'Sian Holloway', 'Shops', 'Abbey Parade', 'Cake orders into the production sheet',
     'Celebration cake orders come in by phone, email and on paper slips in the shop. Someone at the bakehouse retypes them into the production sheet each morning, and details (names to pipe, dates, "no nuts please") get lost.',
     'Pull details out of documents or forms; Turn speech into notes', '260', '8', 'Half or more', '4', '35', '', 'Bakehouse office',
     'Spread across spreadsheets or emails', 'Email; Production or job sheets', 'No', 'Yes', 'No', 'Sian Holloway', ''),
    ('2026-07-15 07:58:21', 'Ravi Shah', 'Shops', 'Mill Lane', 'Till upsell prompts',
     'Suggest an add-on at the till (a coffee with a pastry before 10am, a card with a cake) from what is already in the basket.',
     'Spot patterns or problems', '18000', '', '', '', '', '500-1,200', 'Callum Reid', 'In one system', 'Till and sales', 'Yes', 'No', 'No', '', ''),
    ('2026-07-15 22:14:09', 'Marek Novak', 'Production', 'The Bakehouse', 'Production plan from shop orders',
     'The night bakery turns the ten shop orders into batch sizes and an oven schedule by hand on a whiteboard at 10pm.',
     'Forecast or plan', '30', '45', 'About a quarter to a half', '5', '60', '', 'Production manager', 'Mostly on paper',
     'Ordering and stock; Production or job sheets', 'No', 'No', 'No', 'Marek Novak', ''),
    ('2026-07-16 13:20:44', 'Dev Malhotra', 'Production', 'The Bakehouse', 'Label checks against recipe sheets',
     'Before a new or changed product goes out we check the printed label (ingredients, allergens in bold, weight) against the recipe sheet by eye. Two people sign it off.',
     'Summarise or read documents; Check images or photos', '60', '20', 'Half or more', '3', '400', '', 'Technical manager', 'Spread across spreadsheets or emails',
     'Production or job sheets', 'No', 'No', 'No', 'Dev Malhotra', ''),
    ('2026-07-16 15:05:10', 'Lena Varga', 'Production', 'The Bakehouse', 'Oven fault early warning',
     'Spot when an oven is starting to run hot or slow from the temperature logs, before a whole batch is ruined.',
     'Spot patterns or problems', '', '', 'Not sure', '2', '300', '', '', 'Not sure', '', 'No', 'No', 'No', '', 'No idea how often, it just happens.'),
    ('2026-07-17 09:44:30', 'Aileen Ward', 'Finance', 'Head office', 'Supplier invoice matching',
     'Matching supplier invoices to delivery notes and purchase orders before paying. Flour, dairy and packaging invoices arrive as PDFs, emails and paper.',
     'Pull details out of documents or forms', '420', '6', 'Half or more', '2', '40', '', 'Aileen Ward (finance manager)', 'Spread across spreadsheets or emails',
     'Accounts; Email', 'No', 'No', 'No', 'Aileen Ward', ''),
    ('2026-07-17 10:12:02', 'Aileen Ward', 'Finance', 'Head office', 'Weekly cash forecast',
     'Every Friday I build a 13-week cash forecast from the bank balance, wage dates and supplier payment runs.',
     'Forecast or plan', '4', '180', 'About a quarter to a half', '', '', '', 'Finance manager', 'Spread across spreadsheets or emails', 'Accounts',
     'No', 'No', 'No', 'Aileen Ward', ''),
    ('2026-07-17 16:40:18', 'Hamid Rahimi', 'Finance', 'Head office', 'Expense receipts from photos',
     'Shop managers photograph petty-cash receipts and I type them into the accounts, one by one.',
     'Pull details out of documents or forms; Check images or photos', '150', '4', 'Half or more', '3', '10', '', 'Finance', 'Mostly on paper', 'Accounts',
     'No', 'No', 'No', '', ''),
    ('2026-07-18 08:05:51', 'Hamid Rahimi', 'Finance', 'Head office', 'Chasing late wholesale payments',
     'Draft polite reminder emails to the cafes and farm shops that buy wholesale and pay late.',
     'Draft or write text', '80', '10', 'Half or more', '', '', '', 'Finance', 'In one system', 'Accounts; Email', 'Yes', 'Not sure', 'No', '', ''),
    ('2026-07-20 11:11:11', 'Priya Ashdown', 'HR', 'Head office', 'Shortlisting seasonal applications',
     'At Christmas we get 300+ applications for temporary shop staff. Shortlisting by reading every CV takes days.',
     'Summarise or read documents; Sort, tag or route things', '300 a year', '6', 'Half or more', '', '', '', 'HR manager', 'Spread across spreadsheets or emails',
     'Email', 'No', 'Yes', 'Yes', 'Priya Ashdown', ''),
    ('2026-07-20 14:32:07', 'Priya Ashdown', 'HR', 'Head office', 'Staff handbook questions',
     'Answer staff questions about holiday, sick pay, uniform and shift swaps from the staff handbook, any time of day.',
     'Answer questions', '200', '5', 'Half or more', '5', '15', '', 'HR manager', 'In one system', 'None', 'No', 'No', 'No', 'Priya Ashdown', ''),
    ('2026-07-21 09:27:45', 'Owen Pryce', 'HR', 'Head office', 'New starter training quiz',
     'Turn the food hygiene and allergen training into short quizzes for new starters, and mark them.',
     'Draft or write text', '15', '60', 'About a quarter to a half', '', '', '', 'HR', 'In one system', 'None', 'No', 'No', 'No', '', ''),
    ('2026-07-21 12:50:39', 'Ellie Brandt', 'Marketing', 'Head office', 'Social posts from the day\'s specials',
     'Write the morning Instagram and Facebook posts from the specials board photo each shop sends in.',
     'Draft or write text; Check images or photos', '120', '15', 'Half or more', '2', '5', '300', 'Marketing', 'Spread across spreadsheets or emails',
     'Website or online shop', 'Yes', 'No', 'No', 'Ellie Brandt', ''),
    ('2026-07-21 15:18:02', 'Ellie Brandt', 'Marketing', 'Head office', 'Replying to online reviews',
     'Draft replies to online reviews, especially the unhappy ones, in our own voice.',
     'Draft or write text', '90', '8', 'Half or more', '3', '20', '', 'Marketing', 'In one system', 'None', 'Yes', 'Yes - reviewer names', 'No', 'Ellie Brandt', ''),
    ('2026-07-22 10:03:58', 'Tasha Moore', 'Marketing', 'Head office', 'Loyalty offers by what people buy',
     'Pick which loyalty members get which offer each month, based on what they buy.',
     'Sort, tag or route things; Spot patterns or problems', '1', '240', 'About a quarter to a half', '', '', '300-800', 'Marketing', 'In one system',
     'Customer records; Email', 'Yes', 'Yes', 'Not sure', '', ''),
    ('2026-07-22 13:45:26', 'Grace Okafor', 'Customer service', 'Head office', 'Draft replies to customer emails',
     'The info@ inbox gets order queries, complaints and allergen questions. We type every reply from scratch, or hunt for an old one to copy and paste.',
     'Draft or write text; Sort, tag or route things', '650', '6', 'About a quarter to a half', '4', '12', '', 'Customer service lead', 'In one system',
     'Email; Customer records', 'Yes', 'Yes', 'No', 'Grace Okafor', 'Replies must still be checked by a person before they go.'),
    ('2026-07-23 09:09:09', 'Grace Okafor', 'Customer service', 'Head office', 'Phone order notes',
     'Take notes from phone orders automatically so the order slip is right first time.',
     'Turn speech into notes', '300', '5', 'About a quarter to a half', '6', '25', '', 'Customer service lead', 'Mostly on paper', 'Production or job sheets',
     'Yes', 'Yes', 'No', '', ''),
    ('2026-07-23 11:36:14', 'Femi Adeyemi', 'Customer service', 'Head office', 'Complaint tagging and trends',
     'Tag every complaint by product, shop and cause, and give a monthly summary of what is going wrong.',
     'Sort, tag or route things; Summarise or read documents', '140', '4', 'Half or more', '', '', '', 'Customer service lead', 'In one system', 'Email',
     'No', 'Yes', 'No', 'Grace Okafor', ''),
    ('2026-07-24 16:22:48', 'Femi Adeyemi', 'Customer service', 'Head office', 'Refund decision helper',
     'Suggest whether to refund, replace or apologise for each complaint, so it is the same answer in every shop.',
     'Sort, tag or route things', '140', '3', 'A little (under a quarter)', '', '', '', 'Customer service lead', 'In one system', 'Email; Till and sales',
     'Yes', 'Yes', 'Yes', '', ''),
]

# November: the survey was opened again. A forms tool's export is cumulative, so the July rows come back with four new ones.
NOVEMBER = [
    ('2026-11-03 10:22:41', 'Lena Varga', 'Production', 'The Bakehouse', 'Fridge temperature log summaries',
     'Every fridge and freezer is checked twice a day and written on a sheet; the technical manager reads the sheets on Friday to spot problems for the food safety file.',
     'Summarise or read documents; Spot patterns or problems', '600', '2', 'Half or more', '1', '150', '', 'Technical manager', 'Mostly on paper', 'None',
     'No', 'No', 'No', 'Lena Varga', ''),
    ('2026-11-04 15:10:09', 'Femi Adeyemi', 'Customer service', 'Head office', 'Cake collection reminders',
     'Text customers the day before their celebration cake is ready, so fewer cakes are left uncollected.',
     'Draft or write text', '260', '2', 'Half or more', '3', '28', '', 'Customer service lead', 'In one system', 'Customer records', 'Yes', 'Yes', 'No', '',
     'About 8 cakes a month are never collected.'),
    ('2026-11-09 09:41:57', 'Aileen Ward', 'Finance', 'Head office', 'Supplier price change alerts',
     'Flour, butter and packaging prices change without much warning. I compare each new price list with the last one by hand to update recipe costs.',
     'Pull details out of documents or forms; Spot patterns or problems', '20', '35', 'Half or more', '8', '120', '', 'Aileen Ward', 'Spread across spreadsheets or emails',
     'Accounts; Email', 'No', 'No', 'No', 'Aileen Ward', ''),
    ('2026-11-12 18:05:30', 'Sian Holloway', 'Shops', 'Abbey Parade', 'Shift handover notes',
     'At the end of each shift we write what ran out, what was wasted and any customer issues in a notebook for the next shift; half of it never gets read.',
     'Summarise or read documents', '300', '5', 'About a quarter to a half', '', '', '', 'Shop managers', 'Mostly on paper', 'None', 'No', 'No', 'No', 'Sian Holloway', ''),
]

# The shop workshop export: other wording, other order, extra questions, UK dates.
MESSY_HEAD = ['Date submitted', 'Which shop are you based at?', 'Name', 'Team / department', 'Idea', 'Describe the task as it is done today',
              'Tasks per month (approx)', 'Mins per task', 'Time AI could save', 'Mistakes per 100', 'Cost of a mistake (\u00a3)', 'Extra sales per month (\u00a3)',
              'Data owner', 'Where the data is kept', 'Systems involved', 'Customer facing?', 'Personal data?', 'Decides things about people?', 'Pilot lead',
              'How did you hear about this survey?', 'Would you like feedback on your idea?', 'Anything else']
MESSY = [
    ['29/07/2026 14:05', 'Mill Lane', 'Ravi Shah', 'Shop', 'Predict how much bread each shop needs',
     'At close the manager counts the leftovers onto the waste sheet and guesses tomorrow\'s order. We bake too much on quiet days and run out of sourdough by 11 on Saturdays. Something that looks at what sold and suggests the order would save the evening count.',
     '10 a day', '20-30', 'most', '5', '\u00a315', '', 'Callum Reid', 'till system', 'Till and sales; Ordering and stock', 'no', 'no', 'no', 'Ravi Shah',
     'Shop meeting', 'Yes', ''],
    ['29/07/2026 14:20', 'The Bakehouse', 'Lena Varga', 'Bakery', 'Check labels match the recipe',
     'Checking the printed label against the recipe sheet by eye for every new product: ingredients, allergens, weight.',
     '50-70', 'about 20', 'half', '2 in 100', '400', '', 'Technical manager', 'spreadsheets', 'Production or job sheets', 'No', 'No', 'No', '',
     'Staff newsletter', 'Yes', ''],
    [],
    ['29/07/2026 14:31', 'Harbour Row', 'Kofi Mensah', 'Shop floor', 'HR FAQ bot',
     'Staff keep asking about holiday, sick pay and shift swaps; a bot could answer from the staff handbook.',
     'loads', '', '', '', '', '', '', '', '', 'No', 'No', 'No', '', 'Shop meeting', 'No', ''],
    ['30/07/2026 09:02', 'Head office', 'Nadia Costa', 'Customer services', 'Suggested replies for the info@ inbox',
     'Suggest replies to customer emails in the info@ inbox so we are not typing them from scratch.',
     '150 a week', '5', 'quarter to half', '', '', '', 'Customer service lead', 'one system', 'Email', 'Yes', 'yes', 'No', '', 'Staff newsletter', 'Yes', ''],
    ['', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', ''],
    ['30/07/2026 10:47', 'Head office', 'Tom Ferrier', 'Logistics / vans', 'Delivery van route planning',
     'Planning the morning van routes to the ten shops and the wholesale drops. It lives in the driver\'s head and a printed map.',
     '26', '2 hours', 'About a quarter to a half', '', '', '', '', 'on paper / in the driver\'s head', 'None', 'No', 'No', 'No', 'Tom Ferrier', 'Shop meeting', 'Yes', ''],
    ['last Tuesday', 'Riverside', 'Megan Doyle', 'Shops', 'Stock-take counts from photos',
     'Monthly stock-take: count every shelf and the back store by hand.\nCould AI count from photos?',
     '10', '180', 'not sure', '8', '\u00a320-\u00a340', '', '', 'Not sure', 'Ordering and stock', 'No', 'No', 'No', '', 'Shop meeting', 'No', 'Takes the whole evening, twice if the numbers don\'t add up'],
    ['31/07/2026 08:15', 'Castle Street', 'Ben', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', 'Staff newsletter', '', ''],
    ['31/07/2026 12:30', 'Head office', 'Nadia Costa', 'Customer service', 'Wedding cake quotes',
     'Write up wedding cake quotes from the tasting notes, with "the usual" options priced in.',
     '12', '45', 'Half or more', '1 in 20', '\u00a350', '', 'Cake team', 'notebook', 'Email', 'Yes - goes to the couple', 'Yes', 'No', 'Nadia Costa',
     'Staff newsletter', 'Yes', ''],
    [],
]
EXPECTED_MERGES = [('I01', 'I23'), ('I07', 'I24'), ('I14', 'I25'), ('I19', 'I26')]

STUDENT = [
    ['Idea', 'Area', 'What happens now', 'Times per month', 'Minutes each', 'Share AI could save', 'Mistakes per 100', 'Cost per mistake', 'Data owner', 'Data kept in',
     'Systems', 'Customers see it?', 'Personal data?', 'Decisions about people?', 'Owner'],
    ['Plant care answers', 'Shop floor', 'Customers ask staff how to look after a plant they are buying; staff look it up on their phones.', '600', '3', 'Half or more', '',
     '', 'Shop manager', 'Not sure', 'None', 'Yes', 'No', 'No', 'Alice (shop manager)'],
    ['Reorder from the till', 'Buying', 'The buyer walks the beds each week and writes the reorder list by hand.', '4', '150', 'About a quarter to a half', '8', '60', 'Buyer',
     'In one system', 'Till and sales; Ordering and stock', 'No', 'No', 'No', 'Graham (buyer)'],
    ['Cafe waste forecast', 'Cafe', 'The cafe guesses how many scones and sandwiches to make each morning.', '30', '20', 'About a quarter to a half', '12', '15', 'Cafe manager',
     'In one system', 'Till and sales', 'No', 'No', 'No', 'Zara (cafe)'],
    ['Social media posts', 'Marketing', 'Write the weekly posts about what is in flower.', '8', '45', 'Half or more', '', '', 'Owner', 'Spread across spreadsheets or emails',
     'Website or online shop', 'Yes', 'No', 'No', ''],
    ['Supplier invoices', 'Office', 'Type supplier invoices into the accounts.', '90', '5', 'Half or more', '3', '20', 'Bookkeeper', 'Mostly on paper', 'Accounts', 'No', 'No',
     'No', 'Pat (bookkeeper)'],
    ['Staff rota', 'Office', 'Build the weekend rota around the volunteers and part-timers.', '4', '120', 'About a quarter to a half', '', '', 'Owner',
     'Spread across spreadsheets or emails', 'Rota and payroll', 'No', 'Yes', 'Yes', ''],
    ['Event bookings', 'Events', 'Answer emails about the workshops and Christmas wreath evenings and take bookings.', '60', '10', 'About a quarter to a half', '5', '30',
     'Events lead', 'In one system', 'Email; Website or online shop', 'Yes', 'Yes', 'No', 'Sam (events)'],
    ['Plant photo labels', 'Shop floor', 'Print and write care labels for new stock.', '200', '2', 'A little (under a quarter)', '2', '5', 'Shop manager', 'Mostly on paper',
     'None', 'No', 'No', 'No', ''],
    ['Loyalty card offers', 'Marketing', 'Choose which members get which seasonal offer.', '1', '180', 'Not sure', '', '', 'Owner', 'In one system', 'Customer records; Email',
     'Yes', 'Yes', 'Not sure', ''],
]

# Four student consultants each estimated the garden centre's ideas on the estimates sheet (one sheet each).
STUDENTS = ['Aisha', 'Tom', 'Mei', 'Kacper']
STUDENT_GUESSES = {
    'Plant care answers': [('600', '3', '50%', '', '', '', '2', '4'), ('500', '2', '40%', '', '', '', '2', '5'), ('800', '5', '60%', '', '', '', '3', '4'), ('600', '10', '50%', '', '', '', '2', '4')],
    'Reorder from the till': [('4', '150', '30%', '8', '60', '', '4', '3'), ('4', '120', '25%', '10', '60', '', '4', '3'), ('4', '180', '35%', '6', '80', '', '5', '3'), ('', '', '', '', '', '', '', '')],
    'Cafe waste forecast': [('30', '20', '30%', '12', '15', '', '4', '3'), ('30', '15', '40%', '15', '12', '', '4', '2'), ('30', '25', '35%', '10', '20', '', '3', '3'), ('26', '20', '30%', '12', '15', '', '4', '3')],
    'Social media posts': [('8', '45', '60%', '', '', '', '3', '4'), ('8', '60', '50%', '', '', '', '3', '4'), ('8', '40', 'half', '', '', '', '3', '5'), ('8', '45', '60%', '', '', '', '3', '4')],
    'Supplier invoices': [('90', '5', '60%', '3', '20', '', '2', '4'), ('120', '6', '50%', '3', '25', '', '1', '4'), ('90', '5', '60%', 'lots', '20', '', '2', '4'), ('90', '4', '60%', '2', '20', '', '2', '4')],
    'Event bookings': [('60', '10', '30%', '5', '30', '', '4', '3'), ('60', '12', '30%', '5', '30', '', '4', '3'), ('60', '10', '35%', '5', '40', '', '4', '3'), ('50', '10', '30%', '5', '30', '', '6', '3')],
}


def estimates_sheet(student_index):
    head = ['Idea ID', 'Idea', 'Rater', 'Times a month', 'Minutes each', 'Time AI could save %', 'Mistakes per 100', 'Cost of a mistake GBP',
            'Extra sales GBP a month', 'Data readiness (1-5)', 'Change for staff (1-5)']
    rows = [head]
    for title, guesses in STUDENT_GUESSES.items():
        g = guesses[student_index]
        if not any(g):
            continue
        rows.append(['', title, STUDENTS[student_index]] + list(g[:6]) + [g[6], g[7]])
    if student_index == 2:
        rows.append(['', 'Gift card upsell', 'Mei', '40', '', '', '', '', '200', '', ''])
    return m.to_csv(rows)


TIMELOG_TEMPLATE = 'Date,Person,Phase,Minutes,Mistake?,Notes\r\n2026-09-01,Sam Example,Before,24.5,No,\r\n2026-09-15,Sam Example,Pilot,11,No,used the suggestion\r\n'
USAGE_TEMPLATE = 'Date,User,Uses\r\n2026-09-15,sam@example.org,3\r\n2026-09-15,alex@example.org,1\r\n'
SALES_TEMPLATE = 'Date,Shop,Group,Add-on sales (\u00a3)\r\n2026-09-01,High Street,Pilot,42.50\r\n2026-09-01,Station Road,Comparison,38.10\r\n'
SHOPS = ['Market Street', 'Mill Lane', 'Harbour Row', 'Abbey Parade', 'Castle Street', 'Riverside', 'Station Road']

PILOT_SHOPS = ['Market Street', 'Mill Lane', 'Harbour Row', 'Abbey Parade']
MANAGERS = {'Market Street': 'Joanne Pike', 'Mill Lane': 'Ravi Shah', 'Harbour Row': 'Kofi Mensah', 'Abbey Parade': 'Sian Holloway'}
AGENTS = ['Grace Okafor', 'Nadia Costa', 'Femi Adeyemi', 'Ines Barros', 'Will Hartley', 'Rosa Quint']


def write(path, text, bom=False):
    full = os.path.join(DATA, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w', encoding='utf-8', newline='') as f:
        f.write(('\ufeff' if bom else '') + text)


def main_export(rows):
    out = [[Q[k] if k != 'email' else 'Email address' for k in MAIN_COLS]]
    for r in rows:
        when, name, dept, site = r[0], r[1], r[2], r[3]
        email = name.split(' ')[0].lower() + '.' + name.split(' ')[-1].lower() + '@kettlewick.example'
        out.append([when, email, name, dept, site] + list(r[4:]))
    return m.to_csv(out)


def messy_export():
    lines = []
    for r in [MESSY_HEAD] + MESSY:
        lines.append(','.join(m.csv_cell(c) for c in r))
    return '\n'.join(lines) + '\n'


def clock(sec):
    return '%02d:%02d' % (sec // 3600, sec // 60 % 60)


def order_log(rng, start, end_day, base_mean, after_mean):
    """Pilot A: shop managers time the evening count and order, from start and finish times; the phase comes from the date."""
    rows = [['Date', 'Shop', 'Manager', 'Started', 'Finished', 'Mistake found next morning?', 'Notes']]
    days = list(range(start - 14, start)) + list(range(start + 14, end_day + 1))
    for d in days:
        for shop in PILOT_SHOPS:
            before = d < start
            mean = base_mean if before else after_mean
            mins = max(4.0, rng.lognormvariate(0, 0.28) * mean)
            st = 20 * 3600 + rng.randint(0, 50) * 60
            fin = st + int(mins * 60)
            err = rng.random() < (0.07 if before else 0.03)
            if before and rng.random() < 0.05:
                continue
            c = m.civil_from_days(d)
            rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), shop, MANAGERS[shop], clock(st), clock(fin), 'Yes' if err else 'No', ''])
    # A timer left running, a slip of the finger and rows that cannot be read.
    c = m.civil_from_days(start - 9)
    rows.insert(12, ['%02d/%02d/%04d' % (c[2], c[1], c[0]), 'Mill Lane', 'Ravi Shah', '20:05', '23:01', 'No', 'forgot to stop the timer'])
    c = m.civil_from_days(start + 20)
    rows.insert(60, ['%02d/%02d/%04d' % (c[2], c[1], c[0]), 'Harbour Row', 'Kofi Mensah', '20:40', '20:41', 'No', ''])
    rows.insert(30, ['31/09/2026', 'Market Street', 'Joanne Pike', '20:10', '20:22', 'No', 'date typed wrong'])
    rows.insert(75, ['%02d/%02d/%04d' % (m.civil_from_days(start + 25)[2], m.civil_from_days(start + 25)[1], 2026), 'Mill Lane', 'Ravi Shah', '20:15', '??', 'No', 'phone died'])
    return m.to_csv(rows)


def replies_log(rng, start, end_day, base_mean, after_mean, n_before, n_after):
    """Pilot B: the customer service team logs reply times with a phase column and mm:ss durations."""
    rows = [['Logged at', 'Agent', 'Phase', 'Email type', 'Duration (mm:ss)', 'Needed correcting?']]
    kinds = ['Order query', 'Complaint', 'Allergen question', 'Wholesale', 'Other']
    for phase, n, mean, d0, span, perr in [('Baseline', n_before, base_mean, start - 14, 14, 0.03), ('Pilot', n_after, after_mean, start + 21, end_day - start - 20, 0.05)]:
        for i in range(n):
            d = d0 + rng.randrange(span)
            secs = max(60, int(rng.lognormvariate(0, 0.42) * mean))
            c = m.civil_from_days(d)
            t = 9 * 3600 + rng.randint(0, 7 * 60) * 60
            rows.append(['%04d-%02d-%02d %s' % (c[0], c[1], c[2], clock(t)), rng.choice(AGENTS[:4] if phase == 'Pilot' else AGENTS), phase, rng.choice(kinds),
                         '%d:%02d' % (secs // 60, secs % 60), 'Yes' if rng.random() < perr else ('No' if rng.random() < 0.93 else '')])
    rows.insert(20, ['2026-09-30 11:20', 'Nadia Costa', 'Pilot', 'Complaint', 'ten mins?', 'No'])
    rows.insert(41, ['2026-09-10 10:05', 'Femi Adeyemi', 'Baseline', 'Order query', '1:57:12', 'No'])
    return m.to_csv(rows)


def order_usage(rng, start, end_day):
    rows = [['Timestamp', 'User email', 'Workspace', 'Action']]
    users = ['joanne.pike@kettlewick.example', 'ravi.shah@kettlewick.example', 'kofi.mensah@kettlewick.example', 'sian.holloway@kettlewick.example',
             'callum.reid@kettlewick.example']
    for d in range(start, end_day + 1):
        for u in users:
            p = 0.85 if u != users[4] else 0.25
            if u == users[2] and d > end_day - 12:
                p = 0.5
            if rng.random() < p:
                c = m.civil_from_days(d)
                for _ in range(rng.randint(1, 3)):
                    t = 19 * 3600 + rng.randint(0, 180) * 60
                    rows.append(['%04d-%02d-%02dT%s:00Z' % (c[0], c[1], c[2], clock(t)), u, 'Shop ordering', rng.choice(['suggest_order', 'edit_order', 'submit_order'])])
    return m.to_csv(rows)


def replies_usage(rng, start, end_day):
    rows = [['Date', 'User', 'Sessions']]
    users = ['Grace Okafor', 'Nadia Costa', 'Femi Adeyemi', 'Ines Barros', 'Will Hartley', 'Rosa Quint']
    keen = {'Grace Okafor': 0.9, 'Nadia Costa': 0.8, 'Femi Adeyemi': 0.6, 'Ines Barros': 0.7, 'Will Hartley': 0.15, 'Rosa Quint': 0.0}
    for d in range(start, end_day + 1):
        if m.weekday(d) >= 5:
            continue
        for u in users:
            p = keen[u]
            if u == 'Will Hartley' and d > end_day - 14:
                p = 0.0
            if rng.random() < p:
                c = m.civil_from_days(d)
                rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), u, str(rng.randint(1, 9))])
    rows.insert(15, ['', 'Grace Okafor', '4'])
    return m.to_csv(rows)


def upsell_sales_log(rng, start, end_day):
    """An example daily add-on sales log for the till upsell idea once it is agreed: four pilot shops and three comparison shops,
    two weeks before and six during, with closed days and a couple of unreadable rows."""
    rows = [['Date', 'Shop', 'Group', 'Add-on sales (\u00a3)']]
    for d in range(start - 21, end_day + 1):
        c = m.civil_from_days(d)
        season = 1.0 + 0.10 * (1 if d >= start else 0)
        for k, shop in enumerate(SHOPS):
            pilot = k < 4
            if m.weekday(d) == 6 and k % 3 == 0:
                rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), shop, 'Pilot' if pilot else 'Comparison', '0'])
                continue
            base = 44.0 + 3 * k
            amount = rng.gauss(base * season + (4.5 if pilot and d >= start else 0), 5.0)
            rows.append(['%02d/%02d/%04d' % (c[2], c[1], c[0]), shop, 'Pilot' if pilot else 'Comparison', '\u00a3%.2f' % max(0.5, amount)])
    rows.insert(30, ['%02d/%02d/%04d' % tuple(reversed(m.civil_from_days(start + 3))), 'Mill Lane', 'Pilot', 'till down'])
    rows.insert(80, ['31/02/2027', 'Riverside', 'Comparison', '\u00a340.00'])
    return m.to_csv(rows)


def build_project(main_text, messy_text):
    p = m.new_project()
    p['settings']['org'] = ORG
    r1 = m.read_ideas(main_text, 'kettlewick-ideas-form.csv')
    m.add_ideas(p, r1, '2026-07-27')
    r2 = m.read_ideas(messy_text, 'kettlewick-shop-workshop.csv')
    m.add_ideas(p, r2, '2026-07-31')
    dups = [(d['a'], d['b']) for d in m.find_duplicates(p)]
    if dups != EXPECTED_MERGES:
        raise SystemExit('Unexpected near-duplicates: %r' % dups)
    for keep, drop in EXPECTED_MERGES:
        m.merge_ideas(p, keep, drop)
    # What the workshop changed after talking it through.
    m.find_idea(p, 'I19')['set'].update({'pilotUsers': 6, 'start': '2026-09-21'})
    m.find_idea(p, 'I01')['set'].update({'start': '2026-09-07', 'pilotUsers': 5})
    m.find_idea(p, 'I06')['set'].update({'feasData': 2})
    m.find_idea(p, 'I09')['set'].update({'feasIntegration': 3})
    p['notDuplicates'] = []
    return p


def tune_pilots(p):
    """Agree the two first-round pilots and make their evidence: the order pilot clearly passes, the email pilot is borderline."""
    a = m.analyse(p)
    m.agree_pilot(p, a, 'I01', '2026-08-14')
    m.agree_pilot(p, a, 'I19', '2026-08-14')
    # The project was saved after the charters were agreed: that save is the checkpoint the next quarter is compared with.
    m.take_snapshot(p, m.analyse(p), m.from_iso('2026-08-14'))
    pa, pb = m.find_pilot(p, 'I01'), m.find_pilot(p, 'I19')
    da, db = m.charter_dates(pa), m.charter_dates(pb)
    for seed in range(1, 400):
        rng = random.Random(1000 + seed)
        pa['evidence'] = {'timelog': {'name': 'pilot-order-timelog.csv', 'text': order_log(rng, da['start'], da['end'], 26.0, 13.0)}, 'errorlog': None,
                          'usage': {'name': 'pilot-order-usage.csv', 'text': order_usage(rng, da['start'], da['end'])}}
        target = pb['minimum'] / 100.0
        pb['evidence'] = {'timelog': {'name': 'pilot-replies-timelog.csv',
                                      'text': replies_log(rng, db['start'], db['end'], 360.0, 360.0 * (1 - target - 0.02), 44, 46)}, 'errorlog': None,
                          'usage': {'name': 'pilot-replies-usage.csv', 'text': replies_usage(rng, db['start'], db['end'])}}
        va, vb = m.judge_pilot(pa), m.judge_pilot(pb)
        if va['verdict'] != 'scale' or vb['verdict'] != 'extend':
            continue
        s = vb['saving']
        if not (s['lo'] < pb['minimum'] * 100 - 300 and s['hi'] > pb['minimum'] * 100 + 300 and s['lo'] > 0):
            continue
        if not vb['errors'] or vb['errors']['diff'] <= pb['errorGuard'] or va['errors']['diff'] >= 0:
            continue
        if min(va['errors']['errorsBefore'], va['errors']['errorsAfter'], vb['errors']['errorsBefore'], vb['errors']['errorsAfter']) == 0:
            continue
        if len(va['log']['excluded']) < 2 or not vb['log']['excluded']:
            continue
        return seed
    raise SystemExit('No seed gave the intended verdicts')


def main():
    main_text = main_export(MAIN)
    messy_text = messy_export()
    write('kettlewick-ideas-form.csv', main_text)
    write('kettlewick-shop-workshop.csv', messy_text, bom=True)
    p = build_project(main_text, '\ufeff' + messy_text)
    seed = tune_pilots(p)
    pa, pb = m.find_pilot(p, 'I01'), m.find_pilot(p, 'I19')
    for pl in (pa, pb):
        for key in ('timelog', 'usage'):
            write(pl['evidence'][key]['name'], pl['evidence'][key]['text'])
    m.decide(p, 'I01', 'scale', '2026-10-27', 'Rhona Patel', 'Roll out to all ten shops from November; keep the time log going in two shops for a month.')
    november = main_export(MAIN + NOVEMBER)
    write('kettlewick-ideas-november.csv', november)
    m.add_ideas(p, m.read_ideas(november, 'kettlewick-ideas-november.csv'), '2026-11-27')
    # The operations director pinned the till prompts into the round: a sales pilot, judged on a daily sales log.
    p['round'].update({'name': 'Spring 2027', 'start': '2027-01-11', 'capacity': 16, 'budget': 600000, 'maxPilots': 3, 'pinned': ['I05']})
    write('sample-project.json', m.project_json(p, m.from_iso('2026-11-28')))

    student = '\r\n'.join('\t'.join(r) for r in STUDENT) + '\r\n'
    write('marrowby-workshop.tsv', student)
    sp = m.new_project()
    sp['settings']['org'] = 'Marrowby Garden Centre'
    sp['settings']['hourly'] = [['Shops', 1250], ['Buying', 1600], ['Cafe', 1200], ['Marketing', 1500], ['Office', 1500], ['Events', 1350], ['Other', 1300]]
    m.add_ideas(sp, m.read_ideas(student, 'marrowby-workshop.tsv'), '2026-11-21')
    ratings = []
    for k in range(len(STUDENTS)):
        sheet = estimates_sheet(k)
        write('marrowby-estimates/%s.csv' % STUDENTS[k].lower(), sheet)
        ratings.extend(m.read_ratings(sheet, sp, STUDENTS[k].lower() + '.csv')['ratings'])
    m.combine_ratings(sp, ratings)
    sp['round'].update({'name': 'First pilots', 'start': '2027-02-01', 'capacity': 8, 'budget': 250000, 'maxPilots': 2})
    write('marrowby-project.json', m.project_json(sp, m.from_iso('2026-11-28')))

    # Department exports for the companion's merge command: the survey split two ways, plus the shop workshop.
    rows = MAIN
    write('exports/shops-and-production.csv', main_export([r for r in rows if r[2] in ('Shops', 'Production', 'Bakehouse')]))
    write('exports/office-teams.csv', main_export([r for r in rows if r[2] not in ('Shops', 'Production', 'Bakehouse')]))
    write('exports/shop-workshop.csv', messy_text, bom=True)
    write('timelogs/I01-order-timelog.csv', pa['evidence']['timelog']['text'])
    write('timelogs/I19-replies-timelog.csv', pb['evidence']['timelog']['text'])

    write('templates/ideas-template.csv', m.template_csv())
    write('templates/form-questions.txt', m.form_questions())
    write('templates/time-log-template.csv', TIMELOG_TEMPLATE)
    write('templates/usage-template.csv', USAGE_TEMPLATE)
    write('templates/sales-log-template.csv', SALES_TEMPLATE)
    an = m.analyse(p)
    up = m.charter_for(an['byId']['I05'], m.find_idea(p, 'I05'), p)
    d = m.charter_dates(up)
    write('example-upsell-sales-log.csv', upsell_sales_log(random.Random(2027), d['start'], d['end']))
    print('Wrote the sample data (pilot seed %d).' % seed)


if __name__ == '__main__':
    main()
