"""Rates and thresholds, copied from src/model.js.

Sources: GOV.UK "Rates and thresholds for employers" 2024 to 2025, 2025 to
2026 and 2026 to 2027; gov.scot Scottish income tax rates and bands; HMRC
"Specification for PAYE tax table routines" v24; GOV.UK National Minimum Wage
rates; DWP automatic enrolment review.
"""
INF = float('inf')

RATES = {
    '2024-25': {
        'label': '2024 to 2025', 'start': '2024-04-06', 'end': '2025-04-05',
        'pa': 12570,
        'bands': {'rUK': [[37700, 20], [125140, 40], [INF, 45]],
                  'S': [[2306, 19], [13991, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]]},
        'ni': {'lel': {'w': 123, 'm': 533, 'y': 6396}, 'pt': {'w': 242, 'm': 1048, 'y': 12570},
               'uel': {'w': 967, 'm': 4189, 'y': 50270}},
        'loans': {'plan1': 24990, 'plan2': 27295, 'plan4': 31395, 'pgl': 21000},
        'ae': {'trigger': 10000, 'low': 6240, 'high': 50270},
    },
    '2025-26': {
        'label': '2025 to 2026', 'start': '2025-04-06', 'end': '2026-04-05',
        'pa': 12570,
        'bands': {'rUK': [[37700, 20], [125140, 40], [INF, 45]],
                  'S': [[2827, 19], [14921, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]]},
        'ni': {'lel': {'w': 125, 'm': 542, 'y': 6500}, 'pt': {'w': 242, 'm': 1048, 'y': 12570},
               'uel': {'w': 967, 'm': 4189, 'y': 50270}},
        'loans': {'plan1': 26065, 'plan2': 28470, 'plan4': 32745, 'pgl': 21000},
        'ae': {'trigger': 10000, 'low': 6240, 'high': 50270},
    },
    '2026-27': {
        'label': '2026 to 2027', 'start': '2026-04-06', 'end': '2027-04-05',
        'pa': 12570,
        'bands': {'rUK': [[37700, 20], [125140, 40], [INF, 45]],
                  'S': [[3967, 19], [16956, 20], [31092, 21], [62430, 42], [125140, 45], [INF, 48]]},
        'ni': {'lel': {'w': 129, 'm': 559, 'y': 6708}, 'pt': {'w': 242, 'm': 1048, 'y': 12570},
               'uel': {'w': 967, 'm': 4189, 'y': 50270}},
        'loans': {'plan1': 26900, 'plan2': 29385, 'plan4': 33795, 'plan5': 25000, 'pgl': 21000},
        'ae': {'trigger': 10000, 'low': 6240, 'high': 50270},
    },
}
YEARS = list(RATES.keys())

# National Minimum Wage and National Living Wage, pence per hour, by the date the
# rate starts. Age bands: 21 and over, 18 to 20, under 18, apprentice.
NMW = [
    {'from': '2024-04-01', 'a21': 1144, 'a18': 860, 'u18': 640, 'app': 640},
    {'from': '2025-04-01', 'a21': 1221, 'a18': 1000, 'u18': 755, 'app': 755},
    {'from': '2026-04-01', 'a21': 1271, 'a18': 1085, 'u18': 800, 'app': 800},
    {'from': '2027-04-01', 'a21': 1321, 'a18': 1127, 'u18': 831, 'app': 831},
]

# Employee Class 1 NI by category letter: [rate between PT and UEL, rate above UEL]
# in hundredths of a per cent (800 = 8%). Nil categories pay nothing.
NI_LETTERS = {
    'A': [800, 200], 'F': [800, 200], 'H': [800, 200], 'M': [800, 200], 'N': [800, 200], 'V': [800, 200],
    'B': [185, 200], 'E': [185, 200], 'I': [185, 200],
    'D': [200, 200], 'J': [200, 200], 'L': [200, 200], 'Z': [200, 200],
    'C': [0, 0], 'K': [0, 0], 'S': [0, 0], 'X': [0, 0],
}
NI_LETTER_NOTES = {
    'A': 'the standard letter for most employees aged 21 to state pension age',
    'M': 'employees under 21 (you pay the same as letter A; only the employer pays less)',
    'H': 'apprentices under 25 (you pay the same as letter A; only the employer pays less)',
    'V': 'veterans in their first civilian job (same employee rate as A)',
    'F': 'Freeport workers (same employee rate as A)', 'N': 'Investment Zone workers (same employee rate as A)',
    'B': 'married women and widows with a reduced-rate election (1.85%)',
    'E': 'married women and widows with a reduced-rate election (1.85%)',
    'I': 'married women and widows with a reduced-rate election (1.85%)',
    'J': 'people with another job who have deferred NI (2%)', 'D': 'deferred NI (2%)', 'L': 'deferred NI (2%)',
    'Z': 'under 21 with deferred NI (2%)',
    'C': 'people over state pension age (no employee NI)', 'K': 'over state pension age (no employee NI)',
    'S': 'over state pension age (no employee NI)',
    'X': 'people who do not pay NI, such as under-16s',
}

LOAN_LABEL = {'none': 'No student loan', 'plan1': 'Plan 1', 'plan2': 'Plan 2', 'plan4': 'Plan 4',
              'plan5': 'Plan 5', 'pgl': 'Postgraduate loan'}

FREQ = {
    'weekly': {'label': 'weekly', 'perYear': 52, 'weeks': 1, 'unit': 'week', 'base': 'w'},
    'fortnightly': {'label': 'fortnightly', 'perYear': 26, 'weeks': 2, 'unit': 'fortnight', 'base': 'w'},
    'fourweekly': {'label': 'four-weekly', 'perYear': 13, 'weeks': 4, 'unit': 'four weeks', 'base': 'w'},
    'monthly': {'label': 'monthly', 'perYear': 12, 'weeks': 0, 'unit': 'month', 'base': 'm'},
}

# Automatic enrolment thresholds for one pay period, in pence.
AE_PERIOD = {
    'weekly': {'low': 12000, 'high': 96700, 'trigger': 19200},
    'fortnightly': {'low': 24000, 'high': 193400, 'trigger': 38400},
    'fourweekly': {'low': 48000, 'high': 386700, 'trigger': 76800},
    'monthly': {'low': 52000, 'high': 418900, 'trigger': 83300},
}

HOLIDAY_RATE = 12.07  # per cent of hours worked, for irregular-hours workers

TOL_OK, TOL_CLOSE = 2, 100  # pence


def freq_info(freq):
    """FREQ[freq] || FREQ.monthly"""
    return FREQ.get(freq) or FREQ['monthly']
