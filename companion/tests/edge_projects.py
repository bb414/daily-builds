"""Small invented projects that reach the parts of the model the sample data does
not: hand-entered corrections, column mappings, overrides, odd characters, each
reader's less common rows, and the tax rules for years outside the table.

test_agreement.py runs each of them through both the JavaScript and the Python
model and compares the whole result."""

AS_OF = '2026-12-04'

GENERIC = '\r\n'.join([
    'Date,Type,Ticker,ISIN,Name,Quantity,Price,Currency,Fees,Fee (GBP),Total,Ratio,Account,Reference',
    '03/04/2024,Buy,ABCD,GB00B0000001,Example Holdings plc,100,4.125,GBP,7.06,,,,General account,R1',
    '03/04/2024,Buy,ABCD,GB00B0000001,Example Holdings plc,100,4.125,GBP,7.06,,,,General account,R1',
    '15/04/2024,Buy,WXYZ,,EXAMPLE CORP,10,182.40,USD,1.50,0.80,,,General account,R2',
    '16/04/2024,Buy,WXYZ,,EXAMPLE CORP,5,180,USD,,,,,Stocks and Shares ISA,R3',
    '20/05/2024,Split,WXYZ,,Example Corp,,,,,,,4:1,General account,',
    '22/05/2024,Split,WXYZ,,Example Corp,,,,,,,4 for 1,General account,',
    '01/06/2024,Buy,PENC,,Pence Things plc,1000,123.4p,,,,,,General account,R4',
    '02/06/2024,Buy,GBXX,,Gbx Things plc,500,250,GBX,,,,,General account,R5',
    '03/06/2024,Sell,ABCD,GB00B0000001,Example Holdings plc,40,5.02,GBP,5.95,,,,General account,R6',
    '03/06/2024,Buy,ABCD,GB00B0000001,Example Holdings plc,10,5.00,GBP,1.00,,,,General account,R7',
    '10/06/2024,Dividend,ABCD,GB00B0000001,Example Holdings plc,,,,,,12.34,,General account,',
    '11/06/2024,Transfer in,ABCD,GB00B0000001,Example Holdings plc,5,,,,,,,General account,',
    '12/06/2024,Transfer out,PENC,,Pence Things plc,10,,,,,,,General account,',
    '13/06/2024,Vest,RSUX,,Rsu Example Inc,20,10,GBP,,,,,General account,',
    '14/06/2024,ESPP,RSUX,,Rsu Example Inc,5,8,GBP,,,,,General account,',
    '15/06/2024,Reward,BTC,,Bitcoin,0.001,50000,GBP,,,,,General account,',
    '16/06/2024,Buy,,,,5,1,GBP,,,,,General account,',
    '17/06/2024,Sell,NOPE,,Never Bought plc,7,3,GBP,,,,,General account,',
    '18/06/2024,Buy,TOTL,,Total Only plc,10,,,,,"£1,234.50",,General account,',
    '19/06/2024,Sell,TOTL,,Total Only plc,4,,USD,2,,600,,General account,',
    '20/06/2024,Sell,TOTL,,Total Only plc,1,,,,,USD 150,,General account,',
    '21/06/2024,Buy,FEES,,Fees Larger plc,1,1,GBP,,,0.5,,General account,',
    '22/06/2024,Sell,FEES,,Fees Larger plc,1,,GBP,5,,1,,General account,',
    '23/06/2024,Mystery,ABCD,,Example Holdings plc,1,1,GBP,,,,,General account,',
    '24/06/2024,Split,ABCD,,Example Holdings plc,,,,,,,0:1,General account,',
    '25/06/2024,Deposit,,,Cash,,,,,,100,,General account,',
    'not a date,Buy,ABCD,,Example Holdings plc,1,1,GBP,,,,,General account,',
    'Total,,,,,,,,,,,,,',
    '01/09/2024,Sell,WXYZ,,Example Corp,8,50,USD,1,,,,General account,R8',
    '01/03/2025,Sell,WXYZ,,EXAMPLE CORP,8,55,EUR,1,,,,General account,R9',
    '01/07/2025,Buy,ABCD,GB00B0000001,Example Holdings plc,30,(4.50),GBP,,,,,General account,R10',
    '02/07/2025,Sell,ABCD,GB00B0000001,Example Holdings plc,1000,6,GBP,,,,,General account,R11',
]) + '\r\n'

RATES = '\r\n'.join([
    'Country/Territories,Currency,Currency Code,Currency Units per £1,Start date,End date',
    'USA,Dollar,USD,1.2500,01/04/2024,30/04/2024',
    'USA,Dollar,USD,1.2600,01/09/2024,30/09/2024',
    'Eurozone,Euro,EUR,bad,01/03/2025,31/03/2025',
]) + '\r\n'

WIDE_RATES = 'Date,XUDLUSS,XUDLERS,Spot rate in euro\r\n14 Jun 2024,1.27,1.18,1.19\r\n,,\r\nnope,1,2,3\r\n'

SEMICOLONS = ('Date;Product;ISIN;Quantity;Price;Ccy;Value;Exchange rate;Fees\n'
              '03-02-2025;KESTREL;US4985731045;1.000;87,02;USD;-3480,80;1,3096;2,00\n'
              '14-10-2025;KESTREL;US4985731045;-15;30,94;USD;464,10;;\n')

IBKR = '\r\n'.join([
    'Statement,Header,Field Name,Field Value',
    'Account Information,Header,Field Name,Field Value',
    'Account Information,Data,Account Type,Stocks and Shares ISA',
    'Financial Instrument Information,Header,Asset Category,Symbol,Description,Security ID',
    'Financial Instrument Information,Data,Stocks,OSTR,OSTLER ROBOTICS CORP,US6884401083',
    'Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,T. Price,Comm/Fee',
    'Trades,Data,Order,Stocks,GBP,OSTR,"2024-01-16, 17:27:18",10,105.92,-1.00',
    'Trades,Data,SubTotal,Stocks,GBP,OSTR,,,,',
    'Trades,Data,Order,Forex,GBP,GBP.USD,"2024-01-16, 17:27:18",10,1,0',
    'Trades,Data,Order,Equity and Index Options,USD,OSTR 240119C,"2024-01-16, 17:27:18",1,1,0',
    'Trades,Data,Order,Stocks,USD,OSTR,"not a date",1,1,0',
    'Trades,Data,Order,Crypto,USD,BTC,"2024-02-16, 10:00:00",0.5,40000,-2',
    'Corporate Actions,Header,Asset Category,Currency,Report Date,Date/Time,Description',
    'Corporate Actions,Data,Stocks,USD,2024-03-01,"2024-03-01, 20:25:00",OSTR(US6884401083) Split 4 for 1 (OSTR.OLD),',
    'Corporate Actions,Data,Stocks,USD,2024-03-05,"2024-03-05, 20:25:00",OSTR(US6884401083) Cash Dividend 0.1',
]) + '\r\n'

HL = '\r\n'.join([
    'Trade date,Settle date,Reference,Description,Unit cost (p),Quantity,Value (£)',
    '05/01/2024,05/01/2024,FPC,Card web deposit,,,"2,000.00"',
    '14/03/2024,16/03/2024,B1,Bought 1,000 Fenwick Water plc Ordinary 50p @ 72.0p,72.003,1000,"-720.03"',
    '15/03/2024,16/03/2024,B2,Purchase 10 Acme Units,,10,',
    '16/03/2024,16/03/2024,B3,Buy 0 Fenwick Water plc,10,,10',
    '01/08/2024,01/08/2024,DIV,Dividend on Fenwick Water plc,,,48.75',
    '22/07/2025,24/07/2025,S1,Sold 400 Fenwick Water plc Ordinary 50p,724.00,400,"2,884.05"',
]) + '\r\n'

COINBASE = '\r\n'.join([
    'ID,Timestamp,Transaction Type,Asset,Quantity Transacted,Price Currency,Price at Transaction,Subtotal,Total,Fees and/or Spread,Notes',
    'a1,2024-03-06T19:38:55Z,Buy,ETH,1.5,GBP,2000,3000,3010,10,',
    'a2,2024-05-06T19:38:55Z,Convert,ETH,-0.5,GBP,2100,1050,1050,5,Converted 0.5 ETH to 0.02 BTC',
    'a3,2024-05-07T19:38:55Z,Convert,ETH,-0.1,GBP,2100,210,210,1,swapped some',
    'a4,2024-06-06T19:38:55Z,Rewards Income,SOL,2,GBP,,,,,',
    'a5,2024-06-07T19:38:55Z,Receive,BTC,0.01,GBP,50000,,,,',
    'a6,2024-06-08T19:38:55Z,Withdrawal,ETH,-0.1,GBP,2000,,,,',
    'a7,2024-06-09T19:38:55Z,Advanced Trade Sell,ETH,-0.2,USD,2500,,,1,',
    'a8,2024-06-10T19:38:55Z,Learning Reward,,1,GBP,1,1,1,0,',
    'a9,2024-06-11T19:38:55Z,Sell,ETH,,GBP,1,1,1,0,',
    'a10,2024-06-12T19:38:55Z,Inflation Reward,ETH,0.1,GBP,1,1,1,0,',
    'a11,2024-06-13T19:38:55Z,Sell,ETH,-0.3,GBP,,,,,',
]) + '\r\n'

SHARE_PLAN = '\r\n'.join([
    'Date,Action,Symbol,Quantity,Price,Fair Market Value,Fees & Commissions,Currency,Award ID',
    '02/28/2024,Purchase,LRKS,25,$71.94,$87.13,,,ESPP-1',
    '03/15/2024,Release,LRKS,60,,£84.59,,GBP,RS-1',
    '03/16/2024,Release,LRKS,60,,,,GBP,RS-2',
    '03/17/2024,Sale,LRKS,27,,,$0.11,USD,RS-3',
    '03/18/2024,Buy,LRKS,5,,,,USD,B-1',
    '03/19/2024,Forfeited,LRKS,5,,,,USD,F-1',
    '03/20/2024,Gift,LRKS,5,1,,,USD,G-1',
    '03/21/2024,Sell to cover,LRKS,,,1,,USD,S-0',
]) + '\r\n'

T212_SPLITS = '\r\n'.join([
    'Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),Exchange rate,Total,Currency (Total),Stamp duty reserve tax,ID',
    'Market buy,2024-05-10 10:44:51,GB00BHRBR106,HBRL,Harbour Rail plc,300,451.54,GBX,100.00,1361.39,GBP,6.77,E1',
    'Stock split open,2024-06-16 06:07:15,GB00BHRBR106,HBRL,Harbour Rail plc,600,,,,,,,S2',
    'Stock split close,2024-06-16 06:49:58,GB00BHRBR106,HBRL,Harbour Rail plc,300,,,,,,,S1',
    'Market buy,2024-06-16 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,10,2.30,GBP,1.00,,,,E2',
    'Stock split open,2024-07-16 06:07:15,US0000000001,ONEL,One Line Inc,4,,,,,,,S3',
    'Market sell,2024-08-01 10:00:00,US0000000002,USDX,Dollar Thing Inc,5,20,USD,1.25,,,,E3',
    'Market sell,2024-08-02 10:00:00,US0000000003,NOFX,No Rate Inc,5,20,CHF,,,,,E4',
    'Market buy,2024-08-03 10:00:00,US0000000003,NOFX,No Rate Inc,0,20,CHF,,,,,E5',
    'Dividend (Ordinary),2024-08-04 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,,,,,4.20,GBP,,D1',
    'Interest on cash,2024-08-05 10:00:00,,,,,,,,0.10,GBP,,I1',
    'Limit order,2024-08-06 10:00:00,,,,,,,,0.10,GBP,,X1',
    'Market buy,2024-08-07 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,3,,,,,,,E6',
]) + '\r\n'

# Odd characters: a byte order mark, a non-breaking space, an emoji in a name,
# a quoted cell with a line break and a total line.
ODD = ('\ufeffDate,Action,Ticker,Name,Quantity,Price\n'
       '01/02/2025,Buy,EMJ,"Rocket \U0001F680 Holdings\u00a0plc",10,1.50\n'
       '05/02/2025,Buy,EMJ,"Rocket \U0001F680 Holdings plc, the\nsecond line",10,1.60\n'
       '06/02/2025,Sell,EMJ,Rocket \U0001F680 Holdings plc,5,2\n'
       'Grand total,,,,,\n')

# Line ends of a lone CR (old Mac): the JavaScript parser reads this as one row.
CR_ONLY = 'Date,Type,Ticker,Quantity,Price\r01/02/2025,Buy,ABC,10,1.5\r05/02/2025,Sell,ABC,5,2\r'

LONG_RATES = 'Date,Currency,Rate\r\n2024-04-12,USD,1.2400\r\n2024-08-30,USD,1.3100\r\n2024-08-30,EUR,1.1800\r\n2024-08-30,XXX,0\r\n'
PERIOD_RATES = 'Period,Ccy,Exchange rate\r\n01/02/2025,US Dollar,1.2500\r\n01/03/2025,EUR,1.19\r\n'

# A Trading 212 export with the older 'Total (GBP)' column, and a split with a
# purchase on the same day followed by a statement.
T212_OLD = ('Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),Exchange rate,Total (GBP)\r\n'
            'Market buy,2024-05-10 10:44:51,GB00BHRBR106,HBRL,Harbour Rail plc,300,4.5154,GBP,1.00,1361.39\r\n')
SPLIT_DAY = ('Date,Type,Ticker,Quantity,Price,Ratio,Fee (GBP),Commission,Currency\r\n2024-01-10,Buy,ABC,100,1,,,,GBP\r\n'
             '2024-06-03,Split,ABC,,,2:1,,,\r\n2024-06-03,Buy,ABC,10,0.5,,,,GBP\r\n2024-08-30,Buy,USDF,10,100,,2,5,USD\r\n')
SPLIT_DAY_POSITIONS = 'Ticker,Quantity\r\nABC,210\r\nUSDF,10\r\n'

MAPPED = 'Trade Date,Symbol,How many,Each,What,Charge\r\n02/04/2025,HBRL,10,4.10,B,1\r\n09/05/2025,HBRL,4,4.40,S,1\r\n'

POSITIONS_NAMES = '\r\n'.join([
    'Name,Units held,As at',
    'Example Holdings plc,95,30/11/2026',
    'Fenwick Water,600,30/11/2026',
    'Something Else Entirely,3,30/11/2026',
    'Total,98,',
    'Broken Line,,30/11/2026',
]) + '\r\n'

OLD_AND_FUTURE = '\r\n'.join([
    'Date,Type,Ticker,Name,Quantity,Price,Fees',
    '2018-05-01,Buy,OLDY,Old Year plc,100,1.00,0',
    '2019-01-10,Sell,OLDY,Old Year plc,50,30.00,0',
    '2019-12-01,Sell,OLDY,Old Year plc,10,0.10,0',
    '2027-05-01,Sell,OLDY,Old Year plc,10,500,0',
    '2027-05-01,Buy,OLDY,Old Year plc,10,450,0',
]) + '\r\n'

BIG_2024 = '\r\n'.join([
    'Date,Type,Ticker,Name,Quantity,Price,Fees',
    '2023-01-10,Buy,BIGG,Big Gains plc,10000,1.00,0',
    '2024-05-01,Sell,BIGG,Big Gains plc,2000,9.00,0',
    '2024-11-15,Sell,BIGG,Big Gains plc,3000,10.00,0',
    '2024-12-01,Sell,BIGG,Big Gains plc,100,0.50,0',
    '2025-04-01,Sell,BIGG,Big Gains plc,1000,0.40,0',
    '2025-05-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-06-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-07-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-08-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-09-02,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-10-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-11-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2025-12-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-01-02,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-02-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-03-02,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-04-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-05-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-06-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-07-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-08-03,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-09-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-10-01,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-11-02,Buy,BIGG,Big Gains plc,10,1,0',
    '2026-11-09,Vest,BIGG,Big Gains plc,1,1,0',
    '2026-11-16,Vest,BIGG,Big Gains plc,1,1,0',
    '2026-11-23,Vest,BIGG,Big Gains plc,1,1,0',
    '2026-11-30,Vest,BIGG,Big Gains plc,1,1,0',
]) + '\r\n'

UNKNOWN = 'When,What,Thing,How many,Each\r\n02/04/2025,B,HBRL,10,4.10\r\n09/05/2025,S,HBRL,10,4.40\r\n05/13/2025,B,HBRL,1,4\r\n'

NAMES_ONLY = '\r\n'.join([
    'Date,Action,Description,Quantity,Price',
    '2024-02-01,Buy,Fenwick Water,600,7.00',
    '2024-02-02,Buy,Example Holdings,5,4.00',
    '2024-02-03,Buy,Meridian Global Index,5,3.00',
    '2024-02-04,Buy,The plc Ord,5,3.00',
]) + '\r\n'


def _f(name, text):
    return {'name': name, 'text': text}


def projects():
    """[(label, project)]: each project in the shape the app uses."""
    from section104.model import template_csv
    out = []
    out.append(('edge-generic', {
        'files': [_f('isa-and-general.csv', GENERIC), _f('hmrc-rates.csv', RATES), _f('boe-wide.csv', WIDE_RATES), _f('long-rates.csv', LONG_RATES),
                  _f('period-rates.csv', PERIOD_RATES)],
        'manual': {'openings': [{'name': 'Fenwick Water plc', 'date': '2019-09-16', 'qty': 250, 'cost': 1172.73},
                                {'ticker': 'NOPE', 'date': '2024-01-01', 'qty': '3', 'cost': None, 'id': 7},
                                {'ticker': 'BAD', 'date': '2024-01-01', 'qty': 3},
                                {'asset': 'I:GB00B0000001', 'date': '2024-01-02', 'qty': 1, 'cost': '2.5', 'account': 'Old broker', 'note': 'by hand'}],
                   'splits': [{'ticker': 'PENC', 'date': '2024-07-01', 'ratio': '2'}, {'ticker': 'X', 'ratio': 0}, {'asset': 'T:GBXX', 'date': '2024-07-02', 'ratio': 0.5, 'id': 'g'}],
                   'merges': [['T:RSUX', 'T:TOTL', 'Totals'], ['T:NONE', 'T:RSUX']], 'separate': [], 'ignore': {'isa-and-general.csv#9': True},
                   'fx': {'EUR': '1.15', 'CHF': 'abc'}, 'names': {'T:PENC': '  Pence Things (renamed) '}},
        'person': {'income': '110000', 'bandExtension': '1000', 'lossesBefore': 'x'},
        'plan': {'sales': [{'asset': 'I:GB00B0000001', 'date': '2026-12-10', 'qty': '20', 'price': 6.1, 'fee': '5', 'pct': 0.01},
                           {'asset': 'I:GB00B0000001', 'date': '2026-01-10', 'qty': 1, 'price': 6},
                           {'asset': 'T:NOPE', 'date': '2026-12-10', 'qty': 1, 'price': 0},
                           {'asset': '', 'date': '2026-12-10', 'qty': 1, 'price': 1},
                           {'asset': 'T:MISSING', 'date': '2026-12-11', 'qty': 1, 'price': 1}]},
        'accounts': {'boe-wide.csv': {'type': 'ISA'}}, 'settings': {}}))
    out.append(('edge-readers', {
        'files': [_f('ibkr-isa.csv', IBKR), _f('hl-statement.csv', HL), _f('coins.csv', COINBASE), _f('share-plan.csv', SHARE_PLAN),
                  _f('t212-general-2024.csv', T212_SPLITS), _f('odd.csv', ODD), _f('semicolons.csv', SEMICOLONS), _f('positions.csv', POSITIONS_NAMES),
                  _f('names-only-general.csv', NAMES_ONLY), _f('mac.csv', CR_ONLY), _f('t212-old.csv', T212_OLD)],
        'manual': {'separate': [['N:example holdings', 'I:GB00B0000001']], 'merges': [], 'fx': {'USD': 1.3}},
        'person': {'income': 50270, 'lossesBefore': 1000},
        'plan': {'sales': []},
        'accounts': {'ibkr-isa.csv': {'type': 'GIA', 'label': 'IB taxable'}, 'positions.csv': {'matches': ''}, 'coins.csv': {'label': 'Wallet'}},
        'settings': {}}))
    out.append(('edge-years', {
        'files': [_f('old-and-future.csv', OLD_AND_FUTURE), _f('big-2024.csv', BIG_2024)],
        'manual': {}, 'person': {'income': 20000, 'lossesBefore': 2500.5},
        'plan': {'sales': [{'asset': 'T:BIGG', 'date': '2026-12-08', 'qty': 100, 'price': 2}]}, 'accounts': {}, 'settings': {}}))
    out.append(('edge-mapping', {
        'files': [_f('unknown-columns.csv', UNKNOWN), _f('unknown-again.csv', UNKNOWN), _f('mapped.csv', MAPPED), _f('split-day.csv', SPLIT_DAY),
                  _f('split-day-positions-2024-09-30.csv', SPLIT_DAY_POSITIONS), _f('boe.csv', WIDE_RATES.replace('14 Jun 2024', '30 Aug 2024')),
                  _f('forced-layout.csv', T212_OLD)],
        'manual': {}, 'person': {'income': ''}, 'plan': {},
        'accounts': {'forced-layout.csv': {'type': 'SIPP'}, 'mapped.csv': {'type': 'GIA'}}, 'settings': {'files': {
            'forced-layout.csv': {'layout': 'generic'},
            'unknown-columns.csv': {'mapping': {'date': 'When', 'side': 'What', 'asset': 'Thing', 'qty': 'How many', 'price': 'Each'}, 'dateOrder': 'mdy'},
            'unknown-again.csv': {'mapping': {'date': 'When', 'asset': 'Thing', 'qty': 'How many', 'price': 'Each', 'fees': 'Nope'}},
            'mapped.csv': {'mapping': {'qty': 'How many', 'price': 'Each', 'side': 'What', 'fees': 'Charge'}, 'dateOrder': 'dmy'}}}}))
    out.append(('edge-template', {
        'files': [_f('template.csv', template_csv())], 'manual': {}, 'person': {}, 'plan': {}, 'accounts': {}, 'settings': {}}))
    out.extend(fix_projects())
    return out


# ---- One small project for each fix made to the JavaScript model -------------

T212_HEAD = 'Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),Exchange rate,Total,Currency (Total),ID\r\n'
T212_BUY = T212_HEAD + 'Market buy,2025-05-01 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,10,5.00,GBP,1.00,50.00,GBP,E1\r\n'
T212_PRICE_ONLY = (T212_HEAD + 'Market buy,2025-05-01 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,10,250,GBX,100,,,E1\r\n'
                   'Market buy,2025-05-02 10:00:00,US0000000002,USDX,Dollar Thing Inc,5,20,USD,1.25,,,E2\r\n')
CR_QUOTED = 'Date,Type,Ticker,Quantity,Price,Note\r2025-02-01,Buy,ABC,10,1.5,"two\rlines"\r2025-02-05,Sell,ABC,5,2,\r'
USD_TRADE = 'Date,Type,Ticker,Quantity,Price,Currency\r\n2025-02-10,Buy,ABC,10,13.103,USD\r\n'
CCY_AFTER = 'Date,Type,Ticker,Quantity,Price,,Fee,\r\n2025-02-10,Buy,XYZ,10,13.103,USD,1,GBP\r\n'
HAND_LOG = 'Date,Type,Ticker,ISIN,Quantity,Price\r\n2025-05-01,Buy,HBRL,GB00BHRBR106,10,5\r\n'
CONSTRUCTOR = 'Date,Constructor\r\n2025-01-01,x\r\n'
T212_SPLIT_PAIR = (T212_HEAD + 'Stock split close,2025-06-16 06:49:58,US4985731045,KSMI,Kestrel Semiconductor Inc,26,,,,,,SPL1\r\n'
                   'Stock split open,2025-06-16 06:07:15,US4985731045,KSMI,Kestrel Semiconductor Inc,104,,,,,,SPL2\r\n')
TWO_SALES = 'Date,Type,Ticker,Quantity,Price\r\n2025-05-01,Buy,ABC,1000,10\r\n2025-06-02,Sell,ABC,500,{p}\r\n2025-07-01,Sell,ABC,500,{p}\r\n'
UNKNOWN_MAPPING = {'mapping': {'date': 'When', 'side': 'What', 'asset': 'Thing', 'qty': 'How many', 'price': 'Each'}}


FUND_TRADES = ('Date,Type,ISIN,Name,Quantity,Price,Total\r\n2024-01-08,Buy,GB00B0000009,Accumulator Fund Acc,1000,1,\r\n'
               '2025-05-02,Accumulation income,GB00B0000009,Accumulator Fund Acc,,,12.50\r\n2025-06-02,Sell,GB00B0000009,Accumulator Fund Acc,1000,1.2,\r\n')
FUND_DISTRIBUTIONS = ('Fund,ISIN,Type,XD date,Distribution (pence per unit)\r\nAccumulator Fund Acc,GB00B0000009,Accumulation,10/04/2025,2.5\r\n'
                      'Accumulator Fund Inc,GB00B0000010,Income,10/04/2025,2.5\r\nAccumulator Fund Acc,GB00B0000009,Accumulation,01/12/2023,1.0\r\n')
HAND_FUND = 'Date,Type,Ticker,Quantity,Price\r\n2024-01-08,Buy,FUND,1000,1\r\n2025-06-02,Sell,FUND,1000,1.2\r\n'
EXCHANGES = ('Date,Type,Ticker,Quantity,Price\r\n2024-01-08,Buy,OLD,100,2\r\n2025-03-03,Sell,NEW,30,1.5\r\n2024-02-01,Buy,REN,10,5\r\n'
             '2024-03-01,Buy,EAR,10,1\r\n2024-03-02,Buy,LATE,5,1\r\n')


T212_RESULT = ('Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),Exchange rate,Result,Currency (Result),Total,Currency (Total),'
               'Stamp duty reserve tax,ID\r\nMarket buy,2025-04-10 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,100,5.00,GBP,1.00,,,502.50,GBP,2.50,B1\r\n'
               'Market sell,2025-07-01 10:00:00,GB00BHRBR106,HBRL,Harbour Rail plc,40,6.00,GBP,1.00,40.00,GBP,240.00,GBP,,S1\r\n')
IBKR_PL = ('Statement,Header,Field Name,Field Value\r\nTrades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,T. Price,Comm/Fee,Realized P/L\r\n'
           'Trades,Data,Order,Stocks,USD,OSTR,"2025-04-10, 15:00:00",10,100,-1,0\r\nTrades,Data,Order,Stocks,USD,OSTR,"2025-07-01, 15:00:00",-10,120,-1,198\r\n')
GENERIC_PL_GBP = ('Date,Type,Ticker,Quantity,Price,Fees,Realised P/L (£)\r\n2025-04-10,Buy,ABC,100,2,5,\r\n2025-08-01,Sell,ABC,50,3,5,47.50\r\n'
                  '2025-08-20,Buy,ABC,20,2.5,0,\r\n')
GENERIC_PL_USD = ('Date,Type,Ticker,Quantity,Price,Currency,Realised P/L\r\n2025-04-10,Buy,XYZ,10,100,USD,\r\n2025-07-01,Sell,XYZ,10,130,USD,$300\r\n'
                  '2025-04-10,Buy,CHFX,10,1,GBP,\r\n2025-07-01,Sell,CHFX,10,1.5,GBP,CHF 5\r\n2025-04-10,Buy,EURX,10,1,GBP,\r\n2025-07-01,Sell,EURX,10,1.5,GBP,EUR 6\r\n')
BROKER_RATES = 'Date,XUDLUSS\r\n10 Apr 2025,1.25\r\n01 Jul 2025,1.35\r\n'


# A file in your own layout whose Account column says the same on every row, with a fee synonym, a charges column
# that is not read (and two columns that are not costs), a crypto sale from the pool and a file name that gives the
# period it covers.
OWN_ACCOUNT = ('Date,Type,Ticker,Quantity,Price,Fees comm,Cost basis,Comments,Platform charge,Account\r\n'
               '2025-01-06,Buy,ABC,100,1,5,,first,0.25,Main dealing\r\n2025-02-03,Buy,BTC,0.5,20000,0,,,0,Main dealing\r\n'
               '2025-03-03,Sell,ABC,50,2,0,52.50,,0,Main dealing\r\n2025-06-02,Sell,BTC,0.1,30000,0,4000,,0,Main dealing\r\n')
OWN_PENSION = 'Date,Type,Ticker,Quantity,Price,Account\r\n2025-01-06,Buy,GHI,10,5,Family pension\r\n2025-02-03,Buy,GHI,10,6,Family pension\r\n'
OWN_MIXED = ('Date,Type,Ticker,Quantity,Price,Commissions and fees,Stamp duty (SDRT),Account\r\n2025-01-06,Buy,JKL,10,5,1,0.25,Alpha\r\n'
             '2025-02-03,Buy,JKL,10,6,1,0.30,Beta\r\n')
# A sale matched under the 30-day rule, then a later sale from the pool it left behind, each with the broker's own result.
RULES_THEN_POOL = ('Date,Type,Ticker,Quantity,Price,Result\r\n2025-01-06,Buy,DEF,100,1,\r\n2025-03-03,Sell,DEF,50,2,50\r\n'
                   '2025-03-10,Buy,DEF,50,3,\r\n2025-08-01,Sell,DEF,50,2,0\r\n')
# A monthly purchase on the 16th, and a large gain earlier in 2026-27 with no income given.
MONTHLY = ('Date,Type,Ticker,Quantity,Price\r\n' + ''.join('2026-%02d-16,Buy,FUND,100,1\r\n' % m for m in range(6, 12))
           + '2025-05-01,Buy,GROW,10000,1\r\n2026-05-01,Sell,GROW,10000,2\r\n')

# Two price lists: pence in the heading, an ISIN in the ticker column, a name alone, a price for nothing held and a row
# with no price; the second list gives a later price for ABC and the coin's price.
PRICE_TRADES = ('Date,Type,Ticker,ISIN,Name,Quantity,Price\r\n2025-01-06,Buy,ABC,,Alpha Holdings plc,10,1\r\n'
                '2025-01-06,Buy,,GB00B0000001,Gamma Group plc,10,1\r\n2025-01-06,Buy,BTC,,Bitcoin,0.1,30000\r\n'
                '2025-01-06,Buy,DEF,,Delta Mining plc,10,2\r\n')
PRICE_LIST = 'Ticker,Name,Price (p)\r\nABC,,610\r\nGB00B0000001,,75\r\n,Delta Mining,250\r\nZZZ,,100\r\nQQQ,,\r\n'
PRICE_LIST_LATER = 'Symbol,Price\r\nABC,6.5\r\nBTC,"£71,000"\r\n'


def _sample_with_plan_date(date):
    """The sample project with its planned sale moved to another day."""
    import json
    import os
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'sample')
    with open(os.path.join(folder, 'manifest.json'), encoding='utf-8') as fh:
        man = json.load(fh)
    files = []
    for n in man['files']:
        with open(os.path.join(folder, n), 'rb') as fh:
            files.append(_f(n, fh.read().decode('utf-8')))
    plan = json.loads(json.dumps(man['plan']))
    plan['sales'][0]['date'] = date
    return _p(files, manual=man['manual'], person=man['person'], plan=plan)


def _messy(name):
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'messy', name), 'rb') as fh:
        return fh.read().decode('utf-8', 'replace')


def _p(files, **extra):
    p = {'files': files, 'manual': {}, 'person': {}, 'plan': {}, 'accounts': {}, 'settings': {}}
    p.update(extra)
    return p


def fix_projects():
    """[(label, project)] for test_fixes.py; test_agreement.py compares them too."""
    return [
        ('fix-cr-line-ends', _p([_f('mac.csv', CR_ONLY), _f('mac-quoted.csv', CR_QUOTED)])),
        ('fix-hmrc-rates', _p([_f('hmrc-monthly-rates.csv', _messy('hmrc-monthly-rates.csv')), _f('usd.csv', USD_TRADE), _f('ccy-after.csv', CCY_AFTER),
                               _f('us-dates-signed-quantities.csv', _messy('us-dates-signed-quantities.csv'))])),
        ('fix-mapping', _p([_f('unknown-columns.csv', _messy('unknown-columns.csv')), _f('european.csv', _messy('european-broker-semicolons.csv'))],
                           settings={'files': {'unknown-columns.csv': UNKNOWN_MAPPING}})),
        ('fix-t212', _p([_f('t212-old.csv', T212_OLD), _f('t212-price-only.csv', T212_PRICE_ONLY), _f('t212-split.csv', T212_SPLIT_PAIR)])),
        ('fix-split-day', _p([_f('split-day.csv', SPLIT_DAY), _f('split-day-positions-2024-09-30.csv', SPLIT_DAY_POSITIONS),
                              _f('boe.csv', WIDE_RATES.replace('14 Jun 2024', '30 Aug 2024'))])),
        ('fix-dup-same-account', _p([_f('t212-a.csv', T212_BUY), _f('t212-b.csv', T212_BUY)])),
        ('fix-dup-two-accounts', _p([_f('t212-a.csv', T212_BUY), _f('t212-b.csv', T212_BUY)], accounts={'t212-b.csv': {'label': 'Second broker'}})),
        ('fix-dup-hand-log', _p([_f('my-log.csv', HAND_LOG), _f('t212-a.csv', T212_BUY)])),
        ('fix-dup-keep', _p([_f('t212-a.csv', T212_BUY), _f('t212-b.csv', T212_BUY)], manual={'keep': {'t212-b.csv#2': True}})),
        ('fix-constructor', _p([_f('constructor.csv', CONSTRUCTOR)])),
        ('fix-income-file', _p([_f('fund-trades.csv', FUND_TRADES), _f('fund-distributions.csv', FUND_DISTRIBUTIONS),
                                _f('fund-distributions-copy.csv', FUND_DISTRIBUTIONS.split('\r\n')[0] + '\r\n' + FUND_DISTRIBUTIONS.split('\r\n')[1] + '\r\n')])),
        ('fix-income-manual-total', _p([_f('trades.csv', HAND_FUND)], manual={'income': [{'asset': 'T:FUND', 'date': '2024-08-01', 'amount': 25}]})),
        ('fix-income-manual-per-unit', _p([_f('trades.csv', HAND_FUND)], manual={'income': [{'asset': 'T:FUND', 'date': '2024-08-01', 'perUnit': 0.031},
                                                                                            {'asset': 'T:FUND', 'date': '2024-09-01'}]})),
        ('fix-exchange', _p([_f('trades.csv', EXCHANGES)], manual={'reorgs': [
            {'from': 'T:OLD', 'toTicker': 'NEW', 'toName': 'New Holdings plc', 'date': '2025-01-06', 'ratio': 0.5},
            {'from': 'T:GONE', 'date': '2025-01-06', 'ratio': 2},
            {'from': 'T:REN', 'toTicker': 'RNW', 'date': '2025-02-01', 'ratio': 1},
            {'from': 'T:EAR', 'to': 'T:LATE', 'date': '2025-01-10', 'ratio': 2}]})),
        ('fix-broker', _p([_f('t212-general.csv', T212_RESULT), _f('ibkr-general.csv', IBKR_PL), _f('pl-pounds.csv', GENERIC_PL_GBP),
                           _f('pl-dollars.csv', GENERIC_PL_USD), _f('boe-usd.csv', BROKER_RATES)], manual={'fx': {'EUR': 1.2}})),
        ('fix-headline-no-income', _p([_f('trades.csv', TWO_SALES.format(p=30))])),
        ('fix-headline-losses', _p([_f('trades.csv', TWO_SALES.format(p=15))], person={'income': 30000, 'lossesBefore': 4000})),
        ('fix-own-accounts', _p([_f('export_from_2025-01-01_to_2025-12-31.csv', OWN_ACCOUNT), _f('family.csv', OWN_PENSION),
                                 _f('two-accounts.csv', OWN_MIXED), _f('rules-then-pool.csv', RULES_THEN_POOL)])),
        ('fix-plan-regular', _p([_f('monthly.csv', MONTHLY)], plan={'sales': [{'asset': 'T:FUND', 'date': '2026-12-08', 'qty': 100, 'price': 0.9},
                                                                {'asset': 'T:FUND', 'date': '2026-12-17', 'qty': 100, 'price': 0.9}]})),
        ('fix-price-list', _p([_f('trades.csv', PRICE_TRADES), _f('prices.csv', PRICE_LIST), _f('prices-later.csv', PRICE_LIST_LATER)])),
        ('fix-release-day', _sample_with_plan_date('2026-12-15')),
        ('fix-release-next-day', _sample_with_plan_date('2026-12-16')),
    ]
