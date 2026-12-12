"""Paid right companion: the browser app's model (src/model.js) in Python.

The functions keep the model's behaviour exactly, with snake_case names, and work
on the same data (dicts with the model's keys, such as 'payDate', 'items',
'totals' and 'ytd'), so a check saved by the browser app opens here and the
other way round. Money is whole pence throughout.
"""
from .checks import check_slip, hours_for_job, hours_paid, slip_period, slip_period_dates, slip_taxable, verdict_for
from .csvio import find_header, parse_csv, to_csv
from .dates import add_days, add_months, age_on, days_between, nice_date, parse_date, period_for, tax_month, \
    tax_week, tax_year_key, uk_offset_minutes, year_end, year_start
from .deductions import loan_deduction, loan_threshold, ni_employee, ni_thresholds, nmw_rate, pension_deduction
from .money import clean, money, parse_money, parse_number, plain
from .outputs import checks_csv, ledger_csv, make_eml, make_ics, reminders, shifts_csv, verdict_word
from .paye import annual_tax, paye_tax, tax_on_taxable, week1_value
from .payslips import find_labels, finish_slip, import_payslip_csv, item_amount, new_slip, parse_freq, \
    parse_payslip_text, slip_gross
from .project import add_shifts, add_slips, build_project, empty_project, import_file, job_by_id, latest_date, \
    load_project, match_job, name_from_file, new_job, save_project, sniff_file
from .rates import FREQ, NMW, RATES, YEARS
from .shifts import fmt_hours, fmt_time, import_shifts_csv, parse_break, parse_duration, parse_ics, parse_rota_text, \
    parse_time
from .taxcode import explain_code, parse_tax_code
from .year import BANK_HOLIDAYS, analyse, build_actions, hmrc_message, is_working_day, next_paydays, next_payslip, \
    payday_pattern, payroll_message, slc_message, year_summary

VERSION = '1.0'
