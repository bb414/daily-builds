"""Make the sample files that ship with Paid right.

Everything here is invented: Jordan Ellery, Fernside Leisure Centre and the
Northgate Tap Room do not exist. The files are laid out the way real ones are
(text copied out of a PDF payslip, a payroll portal's CSV export, a rota app's
timesheet export and a phone calendar), so the sample exercises the same
readers your own files go through.

Run:  python samples/make_samples.py
The output is the same every time (the random generator is seeded).
"""
import datetime as dt
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
RNG = random.Random(20261212)

# Rates for 2026 to 2027 (GOV.UK "Rates and thresholds for employers 2026 to 2027").
NI_PT_WEEK, NI_PT_MONTH = 242_00, 1048_00
FREE_PAY_MONTH_1257 = 1048_26  # HMRC tables: code 1257, month 1


def money(p):
    neg = p < 0
    s = f"{abs(p) // 100:,}.{abs(p) % 100:02d}"
    return ("-" if neg else "") + s


def ni(pay, pt):
    raw = max(0, pay - pt) * 8 / 100
    f = math.floor(raw)
    return f + 1 if raw - f > 0.5 + 1e-9 else f


def ensure(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def write(path, text, bom=False):
    with open(ensure(os.path.join(HERE, path)), "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(text)


# --------------------------------------------------------------------------
# Job 1: Fernside Leisure Centre, monthly, paid on the 25th for hours from the
# 16th of the previous month to the 15th. Payslips copied out of PDFs.
# --------------------------------------------------------------------------
FERNSIDE_RATE = 11_40
FERNSIDE_HOURS = [52, 48, 60, 118, 124, 66, 54, 50]  # April to November
FERNSIDE_CODES = ["1257L", "1257L", "1257L", "1257L M1", "1257L M1", "1257L", "1257L", "1257L"]


# Bank holidays in England and Wales that fall on a sample payday.
BANK_HOLIDAYS = {dt.date(2026, 5, 25), dt.date(2026, 8, 31), dt.date(2026, 12, 25), dt.date(2026, 12, 28)}


def pay_day(year, month, day=25):
    d = dt.date(year, month, day)
    while d.weekday() >= 5 or d in BANK_HOLIDAYS:  # roll back to the working day before
        d -= dt.timedelta(days=1)
    return d


def fernside():
    slips = []
    cum_pay = cum_tax = 0
    for i, hours in enumerate(FERNSIDE_HOURS):
        month_no = i + 1
        cal_month = 4 + i
        pdate = pay_day(2026, cal_month)
        gross = hours * FERNSIDE_RATE
        code = FERNSIDE_CODES[i]
        if code.endswith("M1"):
            taxable = max(0, gross - FREE_PAY_MONTH_1257) // 100
            tax = taxable * 20
        else:
            free = FREE_PAY_MONTH_1257 * month_no
            t = (cum_pay + gross - free) // 100
            due = max(0, t) * 20
            tax = due - cum_tax
        cum_pay += gross
        cum_tax += tax
        n = ni(gross, NI_PT_MONTH)
        net = gross - tax - n
        start = dt.date(2026, cal_month - 1, 16)
        end = dt.date(2026, cal_month, 15)
        slips.append(dict(month=month_no, date=pdate, hours=hours, gross=gross, tax=tax, ni=n, net=net,
                          code=code, cum_pay=cum_pay, cum_tax=cum_tax, start=start, end=end))
    for s in slips:
        text = f"""FERNSIDE LEISURE CENTRE
Payslip
Employee: Jordan Ellery          Employee No: 30417          Department: Pool and Lessons
NI Number: QQ 12 34 56 C
Tax Code   NI Letter   Pay Date   Tax Period
{s['code']}   A   {s['date'].strftime('%d/%m/%Y')}   Month {s['month']}
Period: {s['start'].strftime('%d %b %Y')} to {s['end'].strftime('%d %b %Y')}

Payments                 Units     Rate      Amount
Basic Hours              {s['hours']:.2f}     {FERNSIDE_RATE / 100:.2f}     {money(s['gross'])}

Deductions                         Amount
PAYE Tax                           {money(s['tax'])}
National Insurance                 {money(s['ni'])}

Total Gross Pay      {money(s['gross'])}
Total Deductions     {money(s['tax'] + s['ni'])}
Net Pay              {money(s['net'])}

Taxable Pay To Date   {money(s['cum_pay'])}
Tax Paid To Date      {money(s['cum_tax'])}
Employer Pension      0.00
Payment method: BACS
"""
        write(f"payslips/fernside-2026-{s['date'].month:02d}.txt", text)
    return slips


# --------------------------------------------------------------------------
# Job 2: Northgate Tap Room, weekly, Monday to Sunday, paid the next Friday.
# Code BR because the starter checklist said "I have another job".
# --------------------------------------------------------------------------
BAR_RATE = 11_50
SUNDAY_PREMIUM = 1_00


def bar():
    first_monday = dt.date(2026, 8, 31)
    weeks = []
    shifts = []
    for w in range(14):
        mon = first_monday + dt.timedelta(days=7 * w)
        days = sorted(RNG.sample(range(7), RNG.choice([3, 3, 4])))
        if 6 not in days and RNG.random() < 0.55:
            days[-1] = 6
            days = sorted(set(days))
        week_shifts = []
        for d in days:
            date = mon + dt.timedelta(days=d)
            if d in (4, 5):  # Friday, Saturday: late
                start, length = (18, 0), RNG.choice([6.5, 7.0, 7.5])
            elif d == 6:
                start, length = (12, 0), RNG.choice([6.0, 6.5])
            else:
                start, length = (17, 0), RNG.choice([5.0, 5.5, 6.0])
            brk = 30 if length >= 6 else 0
            week_shifts.append(dict(date=date, start=start, length=length, brk=brk))
        if w == 10:  # week of 9 to 15 November: an extra Thursday shift the payslip misses
            extra = dict(date=mon + dt.timedelta(days=3), start=(18, 0), length=4.0, brk=30)
            if all(s['date'] != extra['date'] for s in week_shifts):
                week_shifts.append(extra)
        week_shifts.sort(key=lambda s: s['date'])
        worked = sum(s['length'] - s['brk'] / 60 for s in week_shifts)
        sunday = sum(s['length'] - s['brk'] / 60 for s in week_shifts if s['date'].weekday() == 6)
        paid = worked - (3.5 if w == 10 else 0)
        weeks.append(dict(monday=mon, worked=worked, paid=paid, sunday=sunday, pay=mon + dt.timedelta(days=11)))
        shifts.extend(week_shifts)
    cum_pay = cum_tax = 0
    rows = []
    for i, wk in enumerate(weeks):
        basic = round(wk['paid'] * BAR_RATE)
        prem = round(wk['sunday'] * SUNDAY_PREMIUM)
        gross = basic + prem
        cum_pay += gross
        due = (cum_pay // 100) * 20
        tax = due - cum_tax
        cum_tax += tax
        n = ni(gross, NI_PT_WEEK)
        other = 12_40 if i == 12 else 0
        net = gross - tax - n - other
        tax_week = (wk['pay'] - dt.date(2026, 4, 6)).days // 7 + 1
        rows.append(dict(date=wk['pay'], week=tax_week, hours=wk['paid'], sunday=wk['sunday'], basic=basic, prem=prem,
                         gross=gross, tax=tax, ni=n, other=other, net=net, cum_pay=cum_pay, cum_tax=cum_tax,
                         start=wk['monday'], end=wk['monday'] + dt.timedelta(days=6)))
    return rows, shifts


def bar_files(rows, shifts):
    head = ["Pay Date", "Period", "Period Start", "Period End", "Tax Code", "NI Letter", "Hours", "Rate", "Basic Pay",
            "Sunday Premium", "Gross Pay", "Taxable Pay", "PAYE Tax", "Employee NI", "Other Deductions",
            "Deduction Description", "Net Pay", "Taxable Pay YTD", "Tax YTD"]
    lines = [",".join(head)]
    for r in rows:
        lines.append(",".join([
            r['date'].isoformat(), f"Week {r['week']}", r['start'].isoformat(), r['end'].isoformat(), "BR", "A",
            f"{r['hours']:.2f}", f"{BAR_RATE / 100:.2f}", f"{r['basic'] / 100:.2f}", f"{r['prem'] / 100:.2f}",
            f"{r['gross'] / 100:.2f}", f"{r['gross'] / 100:.2f}", f"{r['tax'] / 100:.2f}", f"{r['ni'] / 100:.2f}",
            f"{r['other'] / 100:.2f}", "Staff tab" if r['other'] else "", f"{r['net'] / 100:.2f}",
            f"{r['cum_pay'] / 100:.2f}", f"{r['cum_tax'] / 100:.2f}"]))
    write("payslips/northgate-payslips-export.csv", "\r\n".join(lines) + "\r\n")

    # Timesheet export from a rota app
    t = ["Employee,Location,Date,Start,End,Break (mins),Total Hours,Status"]
    for s in shifts:
        h, m = s['start']
        start = dt.datetime.combine(s['date'], dt.time(h, m))
        end = start + dt.timedelta(hours=s['length'])
        total = s['length'] - s['brk'] / 60
        t.append(f"Jordan Ellery,Northgate Tap Room,{s['date'].strftime('%d/%m/%Y')},{start.strftime('%H:%M')},{end.strftime('%H:%M')},{s['brk']},{total:.2f},Approved")
    # a declined swap the app should skip, and shifts after the last payslip
    t.append("Jordan Ellery,Northgate Tap Room,05/12/2026,18:00,00:30,30,6.00,Declined")
    for d, st, ln in [(dt.date(2026, 12, 7), (17, 0), 5.5), (dt.date(2026, 12, 11), (18, 0), 7.0)]:
        start = dt.datetime.combine(d, dt.time(*st))
        end = start + dt.timedelta(hours=ln)
        t.append(f"Jordan Ellery,Northgate Tap Room,{d.strftime('%d/%m/%Y')},{start.strftime('%H:%M')},{end.strftime('%H:%M')},30,{ln - 0.5:.2f},Approved")
    write("shifts/northgate-timesheet.csv", "\r\n".join(t) + "\r\n")

    # The same payslips as a messy spreadsheet someone keeps by hand
    m = ["Northgate Tap Room - my payslips", "Copied from the staff app; ignore the blank rows", "",
         "Week,Employee ID,Paid on,Tax code,Hours worked,Gross,Tax,NI,Take home,Notes"]
    for i, r in enumerate(rows):
        date = r['date'].strftime('%d/%m/%Y') if i % 3 else r['date'].strftime('%a %d %b %Y')
        gross = f"\"£{r['gross'] / 100:,.2f}\""
        note = "\"short, check rota\"" if r['hours'] != round(r['hours']) and i == 10 else ""
        m.append(f"{r['week']},E-2291,{date},BR,{r['hours']:.1f},{gross},£{r['tax'] / 100:.2f},{r['ni'] / 100:.2f},£{r['net'] / 100:.2f},{note}")
        if i == 5:
            m.append(",,,,,,,,,")
    m.append(f"{rows[3]['week']},E-2291,{rows[3]['date'].strftime('%d/%m/%Y')},BR,{rows[3]['hours']:.1f},\"£{rows[3]['gross'] / 100:,.2f}\",£{rows[3]['tax'] / 100:.2f},{rows[3]['ni'] / 100:.2f},£{rows[3]['net'] / 100:.2f},pasted twice by mistake")
    m.append("99,E-2291,TBC,BR,6,69.00,13.80,0.00,55.20,next week")
    m.append(f"Total,,,,,\"£{sum(r['gross'] for r in rows) / 100:,.2f}\",,,,")
    write("messy/northgate-payslips-by-hand.csv", "\r\n".join(m) + "\r\n", bom=True)


def fernside_calendar(slips):
    """Lifeguard shifts in a phone calendar, 16 September to 10 December."""
    targets = {(2026, 10): 54, (2026, 11): 50}
    events = []
    period_starts = [(dt.date(2026, 9, 16), dt.date(2026, 10, 15), 54), (dt.date(2026, 10, 16), dt.date(2026, 11, 15), 50),
                     (dt.date(2026, 11, 16), dt.date(2026, 12, 10), 30)]
    for start, end, hours in period_starts:
        days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
        pool = [d for d in days if d.weekday() in (1, 3, 5, 6)]
        RNG.shuffle(pool)
        left = hours
        chosen = []
        for d in pool:
            if left <= 0:
                break
            ln = 6 if left >= 6 else left
            chosen.append((d, ln))
            left -= ln
        for d, ln in sorted(chosen):
            h0 = 7 if d.weekday() in (5, 6) else 15
            events.append((d, h0, ln))
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sample phone calendar//EN", "X-WR-CALNAME:Jordan",
           "BEGIN:VTIMEZONE", "TZID:Europe/London", "END:VTIMEZONE"]
    for i, (d, h0, ln) in enumerate(events):
        st = dt.datetime.combine(d, dt.time(h0, 0))
        en = st + dt.timedelta(hours=ln)
        out += ["BEGIN:VEVENT", f"UID:fls-{i}@sample", "DTSTAMP:20261210T090000Z",
                f"DTSTART;TZID=Europe/London:{st.strftime('%Y%m%dT%H%M%S')}",
                f"DTEND;TZID=Europe/London:{en.strftime('%Y%m%dT%H%M%S')}",
                "SUMMARY:Lifeguard shift", "LOCATION:Fernside Leisure Centre", "END:VEVENT"]
    out += ["BEGIN:VEVENT", "UID:other-1@sample", "DTSTAMP:20261210T090000Z", "DTSTART;VALUE=DATE:20261205",
            "SUMMARY:Mum's birthday", "END:VEVENT",
            "BEGIN:VEVENT", "UID:other-2@sample", "DTSTAMP:20261210T090000Z", "DTSTART;TZID=Europe/London:20261103T140000",
            "DTEND;TZID=Europe/London:20261103T160000", "SUMMARY:Seminar: business law", "END:VEVENT"]
    out.append("END:VCALENDAR")
    write("shifts/fernside-calendar.ics", "\r\n".join(out) + "\r\n")


def templates():
    write("templates/payslips-template.csv",
          "Employer,Pay date,Period,Tax code,NI letter,Hours,Rate,Basic pay,Overtime,Holiday pay,Gross pay,Taxable pay,Tax,NI,Student loan,Pension,Other deductions,Other deduction description,Net pay,Taxable pay YTD,Tax YTD\r\n"
          "Example Cafe,28/11/2026,Month 8,1257L,A,40,12.71,508.40,,,508.40,508.40,0.00,0.00,0.00,0.00,0.00,,508.40,,\r\n")
    write("templates/shifts-template.csv",
          "Employer,Date,Start,End,Break (mins),Hours\r\nExample Cafe,21/11/2026,09:00,15:30,30,\r\nExample Cafe,22/11/2026,,,,6.5\r\n")
    write("templates/rota-lines-example.txt",
          "Fri 20 Nov 18:00-00:30 (30 min break) Northgate Tap Room\nSat 21 Nov 6pm - 1am, 30 min break\nSun 22 Nov 12:00-18:00 break 30\n")


if __name__ == "__main__":
    f = fernside()
    rows, shifts = bar()
    bar_files(rows, shifts)
    fernside_calendar(f)
    templates()
    print("Fernside payslips:", len(f), "| Northgate payslips:", len(rows), "| bar shifts:", len(shifts))
    print("Bar gross so far:", money(sum(r['gross'] for r in rows)), "tax:", money(sum(r['tax'] for r in rows)))
