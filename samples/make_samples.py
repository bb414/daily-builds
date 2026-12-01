"""Make the sample inputs that ship with Ghost deck.

Everything here is invented: the company (Wrenbury Wheels), the case, the
survey and every figure. The decks are written by the companion's own
standard-library .pptx writer, so this script needs nothing beyond Python.

    python3 samples/make_samples.py

It writes, into samples/:
  case-deck-v1.pptx       a case competition deck with the usual problems
  case-deck-v2.pptx       the same deck after one round of fixes
  canva-export.pptx       titles in plain text boxes, as Canva and some
                          templates export them
  messy-outline.md        a pasted outline with mixed bullets and notes
  messy-ghost-deck.csv    a spreadsheet ghost deck: Windows-1252, a BOM-less
                          header in a different order, quoted commas, blank
                          and duplicate rows

The output is the same every run (fixed dates and a fixed seed for the
section IDs), so the tests can rely on it.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "companion"))

from ghostdeck.pptx_writer import build_pptx  # noqa: E402

SEED = 20261201

MARKET_CHART = {
    "type": "bar", "title": "UK e-bike subscription revenue, £m",
    "categories": ["2023", "2024", "2025", "2026"],
    "series": [{"name": "Revenue (£m)", "values": [300, 340, 380, 420]}],
}
SUBSCRIBER_CHART = {
    "type": "line", "title": "Subscribers, thousands",
    "categories": ["2023", "2024", "2025", "2026"],
    "series": [{"name": "Subscribers (000s)", "values": [140, 165, 190, 214]}],
}
REASONS_PIE = {
    "type": "pie", "title": "Main reason to subscribe",
    "categories": ["Cost", "Convenience", "Sustainability"],
    "series": [{"name": "Share of respondents (%)", "values": [41, 33, 19]}],
}
PAYBACK_CHART = {
    "type": "bar", "title": "Cumulative cash per bike, £",
    "categories": ["Month 0", "Month 6", "Month 12", "Month 18"],
    "series": [{"name": "Cash per bike (£)", "values": [-1190, -800, -370, 60]}],
}
CITY_TABLE = [
    ["City", "Students", "Hilly routes", "Council support", "Score"],
    ["Brighton", "38,000", "Some", "Yes", "8.4"],
    ["Bristol", "52,000", "Many", "Yes", "7.1"],
    ["Leeds", "64,000", "Some", "Unclear", "6.8"],
    ["Nottingham", "61,000", "Few", "No", "6.5"],
]
SEGMENT_TABLE = [
    ["Segment", "Share", "Monthly spend"],
    ["Commuting students", "46%", "£22"],
    ["Leisure riders", "31%", "£15"],
    ["Staff and postgraduates", "23%", "£28"],
]


def v1():
    slides = [
        {"layout": "title", "title": "Wrenbury Wheels: a student e-bike subscription",
         "subtitle": "Case competition, team 4, 1 December 2026",
         "notes": "Good afternoon. We are team four and we have been asked whether Wrenbury Wheels should launch a student e-bike subscription."},
        {"layout": "content", "title": "Agenda",
         "bullets": ["Market", "Customers", "Launch city", "Economics", "Next steps"],
         "notes": "We will cover the market, the customers, where to launch, the economics and the next steps."},
        {"layout": "section", "title": "Market"},
        {"layout": "content", "title": "Market overview",
         "bullets": ["UK e-bike subscription market worth £420m by 2027", "Students are 18% of subscribers today",
                     "Subscriptions are the fastest growing way to get an e-bike"],
         "chart": SUBSCRIBER_CHART, "source": "Source: Team analysis of industry reports, 2026",
         "notes": "Let me start with the market. Subscriptions are now the fastest growing way for people in the UK to get an e-bike, "
                  "and the market is on course to be worth four hundred and twenty million pounds by 2027. Students are already about "
                  "eighteen percent of subscribers even though nobody markets to them directly. The line on the right shows subscribers "
                  "rising every year since 2023, from a hundred and forty thousand to over two hundred thousand. That gives us a large "
                  "and growing pool, and a segment that is underserved. The question is whether Wrenbury can win that segment profitably. We have sized the market from the top down using industry reports and checked it from the bottom up using the number of students in each target city and our survey's take-up rate, and the two approaches land within ten percent of each other, which gives us some confidence in the figure."},
        {"layout": "content", "title": "The market grew 25% a year since 2023",
         "bullets": ["Revenue rose every year", "Growth driven by commuters and students"],
         "chart": MARKET_CHART, "source": "Source: Team analysis of industry reports, 2026",
         "notes": "Revenue has risen every single year since 2023. Commuters drove the early growth, and students have been joining "
                  "faster than any other group over the last eighteen months. If we extrapolate the trend, the market keeps growing "
                  "at a healthy rate through to the end of the decade, which matters because the payback on a fleet is more than a year. "
                  "We are confident that the growth is structural rather than a post-pandemic bounce, because the subscriber numbers "
                  "and the revenue tell the same story. To put that in context, the market has added roughly forty million pounds of revenue every year, and the big national brands are now competing for space on campuses because they see the same opportunity. Price per subscriber has been broadly flat, so this is growth in the number of people riding rather than in what each of them pays."},
        {"layout": "section", "title": "Customers"},
        {"layout": "content", "title": "Students Want Flexible, Cheap Transport",
         "bullets": ["62% of 410 students surveyed would pay up to £25 a month",
                     "Cost is the main reason, ahead of convenience"],
         "chart": REASONS_PIE, "source": "Source: Team survey of 410 students, November 2026",
         "notes": "We surveyed four hundred and ten students across three campuses. Sixty two percent said they would pay up to "
                  "twenty five pounds a month for a bike with maintenance and theft cover included. When we asked why, cost came out "
                  "on top, followed by convenience and then sustainability. Students told us bus fares and the cost of a decent bike "
                  "are the two things that stop them cycling. A subscription takes away the upfront cost and the hassle of repairs, "
                  "which is exactly the problem they described. We ran the survey online over two weeks in November and weighted the answers by year of study, because first years were over-represented. We also ran six short interviews to understand what would make students cancel, and the answer was almost always theft or a bike that is out of action for repairs for more than a day or two. That is why theft cover and fast repairs sit at the heart of the offer rather than being optional extras."},
        {"layout": "content", "title": "Customer Segments and Their Spend",
         "bullets": ["Three groups with different needs"], "table": SEGMENT_TABLE,
         "notes": "The survey splits into three groups. Commuting students are the biggest at forty six percent and spend about "
                  "twenty two pounds a month on transport. Leisure riders are a third and spend less. Staff and postgraduates are "
                  "smaller but spend the most, which makes them a good second wave."},
        {"layout": "section", "title": "Launch city"},
        {"layout": "content",
         "title": "Brighton is the best place to launch first because it has the most students per square mile, flatter routes and a council that wants it",
         "table": CITY_TABLE, "source": "Source: Published student numbers and team scoring, 2026",
         "notes": "We scored four candidate cities on the number of students, how hilly the main routes are and whether the "
                  "council supports cycle schemes. Brighton comes out on top with a score of eight point four. Bristol has more "
                  "students but far more hills, which pushes up battery and maintenance costs. Leeds and Nottingham are large but "
                  "the council position is unclear or negative. Each criterion was scored out of ten and weighted, with student density weighted most heavily because it drives how many subscribers each bike station can reach. We tested the weights and Brighton stays on top unless council support is given almost no weight at all. Bristol is the natural second city once the model has been proven, because it has a large student population and a strong cycling culture, but the hills mean the batteries and brakes wear out faster."},
        {"layout": "title-only", "title": "Competition", "title_as_textbox": True, "small_text": True, "body_as_textbox": True,
         "bullets": [
             "Three national ebike subscription brands operate in the UK today, and two of them already advertise on campuses in the north of England, mostly through freshers fairs and student union partnerships that give them an early foothold",
             (1, "The largest raised $12m last year and is expanding into the south coast"),
             (2, "It offers a student discount of 10% but only on annual plans"),
             (2, "Its bikes are heavier and its app is rated poorly"),
             (1, "The second focuses on cargo bikes for families"),
             "Local bike shops offer hire by the day but not subscriptions",
             "Dockless schemes compete for short trips but are expensive for daily use",
             "None of them bundles theft cover, which students rank highly"],
         "notes": ""},
        {"layout": "section", "title": "Economics"},
        {"layout": "content", "title": "Subscriptions could pay back in 14 months",
         "bullets": ["Each bike costs £1,150 and earns £23 a month at 70% utilisation",
                     "CAC of £40 per subscriber through campus marketing",
                     "We target 3% of a £450m market by year three",
                     "Fleet of 600 bikes needs £0.7mn of funding"],
         "chart": PAYBACK_CHART, "source": "Source: Team model, assumptions in the appendix",
         "notes": "Each bike costs one thousand one hundred and fifty pounds once you include the lock, the tracker and the first "
                  "service. At twenty three pounds a month after servicing costs, and forty pounds to acquire each subscriber "
                  "through campus marketing, the cash per bike turns positive in the second year. We think three percent of the "
                  "market by year three is achievable. A first fleet of six hundred bikes needs about seven hundred thousand pounds "
                  "of funding, which Wrenbury can cover from its existing facility. The chart shows cumulative cash per bike, starting at minus one thousand one hundred and ninety pounds when the bike is bought and climbing every month as the subscription comes in. We have assumed seventy percent utilisation through term time and a summer pause for half of subscribers. We have also assumed that one bike in twenty is stolen each year, which is in line with what the insurers told us, and that each bike needs a full service twice a year. On those assumptions the payback is comfortably inside the life of the bike."},
        {"layout": "content", "title": "We recommend launching in Brighton in September 2027",
         "bullets": ["Start with 600 bikes across two campuses", "Price at £22 a month with theft cover included",
                     "Review after one term before adding Bristol"],
         "notes": "So our recommendation is to launch in Brighton in September 2027, in time for the new academic year. Start with "
                  "six hundred bikes across the two main campuses, price at twenty two pounds a month with theft cover included, "
                  "and review after one full term before adding Bristol as the second city. This keeps the first investment small "
                  "and gives Wrenbury real data on demand, theft and utilisation before it commits more capital. The ask today is for agreement in principle and a budget for the pilot. If the first term goes well, the same model can be rolled out to Bristol a year later and to Leeds the year after, and each new city reuses the app, the insurance arrangement and the supplier contract we will have already negotiated for Brighton. The pilot is designed so that a disappointing first term costs very little to unwind."},
        {"layout": "section", "title": "Risks"},
        {"layout": "content", "title": "Key risks",
         "bullets": ["Theft could add XX% to costs", "Low utilization in the summer holidays",
                     "A competitor could undercut on price"],
         "notes": "There are three main risks. Theft is the biggest and we have not yet got a firm number for it. Utilisation will "
                  "drop in the summer holidays, so we would offer a summer pause. And a competitor could undercut us on price, "
                  "which is why the theft cover matters as a point of difference."},
        {"layout": "content", "title": "Thank you", "bullets": ["Questions welcome"],
         "notes": "Thank you. We are happy to take questions."},
        {"layout": "content", "title": "Likely challenges and our answers",
         "bullets": ["What if theft is higher than planned?", "Why not partner with the university?"],
         "notes": "These are the questions we expect, with short answers ready."},
        {"layout": "section", "title": "Appendix"},
        {"layout": "content", "title": "Survey method",
         "bullets": ["410 responses across three campuses", "Online, November 2026", "Weighted by year of study"],
         "source": "Source: Team survey, November 2026"},
        {"layout": "content", "title": "Earlier pricing idea", "hidden": True,
         "bullets": ["A pay-per-ride option at £1 per trip", "Dropped after the survey"]},
    ]
    return {"title": "Wrenbury Wheels: student e-bike subscription", "slides": slides}


def v2():
    slides = [
        {"layout": "title", "title": "Wrenbury Wheels: a student e-bike subscription",
         "subtitle": "Case competition, team 4, 8 December 2026",
         "notes": "Good afternoon. We are team four. Our answer: launch a student e-bike subscription in Brighton next September."},
        {"layout": "content", "title": "Executive summary",
         "bullets": ["Launch a £22 a month student e-bike subscription in Brighton in September 2027",
                     "The UK e-bike subscription market will be worth £420m by 2027",
                     "62% of students surveyed would pay up to £25 a month",
                     "Each bike pays back in 18 months",
                     "Partner with the students' union for marketing"],
         "notes": "In one sentence: launch a twenty two pound a month student e-bike subscription in Brighton next September. "
                  "The market is large and growing, students want it, Brighton is the best first city and each bike pays back "
                  "in about eighteen months. The rest of the deck shows the evidence for each of those points. We have kept the economics deliberately cautious: the pilot needs about seven hundred thousand pounds, and if utilisation falls short the fleet can be sold on at a modest loss."},
        {"layout": "content", "title": "Agenda",
         "bullets": ["Market", "Customers", "Launch city", "Economics", "Risks"],
         "notes": "We will take each of those in turn."},
        {"layout": "section", "title": "Market"},
        {"layout": "content", "title": "The UK e-bike subscription market will be worth £420m by 2027",
         "bullets": ["Students are 18% of subscribers today", "Subscribers rose 53% between 2023 and 2026"],
         "chart": SUBSCRIBER_CHART, "source": "Source: Team analysis of industry reports, 2026",
         "notes": "The market is on course to be worth four hundred and twenty million pounds by 2027. Subscribers have risen by "
                  "more than half since 2023, and students are already eighteen percent of them even though nobody targets them. We sized it from the top down using industry reports and checked it from the bottom up using student numbers in our four candidate cities and the take-up rate from our survey, and the two approaches land within ten percent of each other. The subscriber line on the chart shows the growth is coming from more people riding rather than higher prices."},
        {"layout": "content", "title": "Revenue grew 40% from 2023 to 2026, about 12% a year",
         "bullets": ["Growth driven by commuters and students"],
         "chart": MARKET_CHART, "source": "Source: Team analysis of industry reports, 2026",
         "notes": "Revenue grew forty percent over three years, about twelve percent a year. The growth is steady rather than a "
                  "one-off bounce, which matters because a bike takes more than a year to pay back. The national brands are now competing for space on campuses because they see the same opportunity, which tells us the window to establish a student brand is open now but will not stay open for long."},
        {"layout": "section", "title": "Customers"},
        {"layout": "content", "title": "62% of students surveyed would pay up to £25 a month",
         "bullets": ["254 of 410 respondents (62%) would pay up to £25 a month", "Cost is the main reason, ahead of convenience"],
         "chart": {"type": "pie", "title": "Main reason to subscribe",
                   "categories": ["Cost", "Convenience", "Sustainability", "Other"],
                   "series": [{"name": "Share of respondents (%)", "values": [41, 33, 19, 7]}]},
         "source": "Source: Team survey of 410 students, November 2026",
         "notes": "Sixty two percent of the four hundred and ten students we surveyed would pay up to twenty five pounds a month. "
                  "Cost is the main reason, then convenience. Theft cover came up again and again in the comments. We ran the survey online over two weeks and weighted the answers by year of study. In six follow-up interviews, the reasons students gave for cancelling were almost always theft or a bike that is off the road for repairs, which is why theft cover and fast repairs are at the heart of the offer."},
        {"layout": "content", "title": "Commuting students are the biggest segment and spend £22 a month",
         "table": SEGMENT_TABLE, "source": "Source: Team survey of 410 students, November 2026",
         "notes": "Commuting students are forty six percent of the market and spend about twenty two pounds a month on transport, "
                  "which is where our price comes from. Leisure riders spend less and are more seasonal. Staff and postgraduates spend the most and are a good second wave once the service is running smoothly on campus."},
        {"layout": "section", "title": "Launch city"},
        {"layout": "content", "title": "Brighton is the best first city: most students per mile and a supportive council",
         "table": CITY_TABLE, "source": "Source: Published student numbers and team scoring, 2026",
         "notes": "Brighton scores eight point four out of ten, ahead of Bristol, Leeds and Nottingham. It has the densest student "
                  "population, gentler routes than Bristol, and a council that wants cycle schemes. We tested the weights and Brighton stays on top unless council support is given almost no weight. Bristol is the natural second city once the model is proven."},
        {"layout": "content", "title": "Competitors are national brands with no theft cover",
         "bullets": ["Three national brands, two already on northern campuses", "The largest raised £9.5m last year",
                     "None bundles theft cover, which students rank highly"],
         "source": "Source: Company websites and press, November 2026",
         "notes": "The competition is three national brands. None of them bundles theft cover, which is the gap we exploit. The largest raised nine and a half million pounds last year and is expanding south, but it only offers a student discount on annual plans, which students told us they do not want."},
        {"layout": "section", "title": "Economics"},
        {"layout": "content", "title": "Each bike pays back in 18 months",
         "bullets": ["Each bike costs £1,150 and earns £23 a month after servicing",
                     "Customer acquisition cost (CAC) of £40 per subscriber",
                     "We target 3% of the £420m market by year three"],
         "chart": PAYBACK_CHART, "source": "Source: Team model, assumptions in the appendix",
         "notes": "Each bike costs one thousand one hundred and fifty pounds and earns twenty three pounds a month after servicing. "
                  "Cash per bike turns positive at about eighteen months. A first fleet of six hundred bikes needs about seven "
                  "hundred thousand pounds. The chart shows cumulative cash per bike, starting at minus one thousand one hundred and ninety pounds and turning positive just before month eighteen. We assume one bike in twenty is stolen each year and two full services a year."},
        {"layout": "content", "title": "Each bike pays back in 18 months at 70% utilisation",
         "bullets": ["Payback is 18 months if bikes are used 70% of term-time days", "Utilisation below 55% pushes payback past two years"],
         "notes": "The payback depends on utilisation. At seventy percent it is eighteen months; below fifty five percent it slips "
                  "past two years, which is why the summer pause matters."},
        {"layout": "section", "title": "Risks"},
        {"layout": "content", "title": "Theft is the biggest risk and adds about 8% to costs",
         "bullets": ["Trackers and theft cover keep losses to about 8% of costs", "A summer pause protects utilisation",
                     "Bundled theft cover protects against price cutting"],
         "source": "Source: Insurer quotes, November 2026",
         "notes": "Theft is the biggest risk. With trackers and insurance it adds about eight percent to costs. A summer pause "
                  "protects utilisation over the holidays. The second risk is price cutting by a national brand, and our answer is the bundle: theft cover and fast repairs are hard to copy quickly. The third is the summer, and the pause option keeps subscribers from cancelling outright."},
        {"layout": "content", "title": "Next steps: decide by 31 January to launch in September",
         "bullets": ["Agree the Brighton pilot budget by 31 January", "Sign a supplier for 600 bikes by March",
                     "Recruit campus ambassadors over the summer term"],
         "notes": "To launch in September the board needs to agree the pilot budget by the end of January, so the bikes can be "
                  "ordered in March. We will report back after the first term with utilisation, theft and cancellation figures, and a recommendation on Bristol."},
        {"layout": "content", "title": "Thank you", "bullets": ["Questions welcome"]},
        {"layout": "section", "title": "Appendix"},
        {"layout": "content", "title": "Survey method",
         "bullets": ["410 responses across three campuses", "Online, November 2026", "Weighted by year of study"],
         "source": "Source: Team survey, November 2026"},
    ]
    sections = [
        {"name": "Opening", "slides": [1, 2, 3]},
        {"name": "Market", "slides": [4, 5, 6]},
        {"name": "Customers", "slides": [7, 8, 9]},
        {"name": "Launch city", "slides": [10, 11, 12]},
        {"name": "Economics", "slides": [13, 14, 15]},
        {"name": "Risks", "slides": [16, 17, 18, 19]},
        {"name": "Appendix", "slides": [20, 21]},
    ]
    return {"title": "Wrenbury Wheels: student e-bike subscription", "slides": slides, "sections": sections}


def canva():
    slides = [
        {"layout": "blank", "title": "Freshers' fair stall plan", "title_as_textbox": True,
         "bullets": ["Committee planning deck"], "body_as_textbox": True},
        {"layout": "blank", "title": "Footfall peaks between 11am and 2pm", "title_as_textbox": True,
         "bullets": ["Last year's sign-ups by hour show two thirds before 2pm"], "body_as_textbox": True},
        {"layout": "blank", "title": "Stall rota", "title_as_textbox": True,
         "bullets": ["Two people per hour", "A lead for each shift"], "body_as_textbox": True},
        {"layout": "blank", "title": "We need 14 volunteers across two days", "title_as_textbox": True,
         "bullets": ["Seven shifts a day, two people each"], "body_as_textbox": True},
    ]
    return {"title": "Freshers' fair stall plan", "slides": slides}


OUTLINE = """# Consulting society: autumn term review

## Where we are

### Membership doubled to 240 this term
• 120 members in September, 240 by December
• Freshers' fair brought in 96 sign-ups
Notes: thank the freshers' fair team.

### Events
- Six events, average attendance 54
- Case workshop with a partner firm was the best attended
    - 88 people, waiting list of 30
        - Room capacity was the limit
> Say which events we would repeat.

## What we learned

### Turnout falls when events clash with deadlines
1. Week 7 event drew 21 people
2. Week 4 event drew 76

### Sponsorship
| Sponsor | Amount | Status |
| --- | --- | --- |
| Partner firm A | £1,500 | Paid |
| Partner firm B | £800 | Invoiced |

Source: committee records, December 2026

## Next term

### We should run fewer, bigger events in spring
- Four flagship events instead of six
- Avoid weeks 7 and 11

### Next steps
- Book rooms by 15 January
- Agree sponsor packages TBC
"""

CSV_ROWS = [
    ["Speaker", "Action title", "Slide #", "Notes", "Section", "Body", "Colour"],
    ["Ava", "Executive summary", "2", "Start with the answer.", "", "Hire a part-time coordinator; Cut costs by £3,000; Run four flagship events", "red"],
    ["Ava", "Society finances: a review", "1", "", "", "Treasurer's report, December 2026", ""],
    ["", "", "", "", "", "", ""],
    ["Ben", "Costs rose 18% while income stayed flat", "3", "Costs went up, income did not.", "Money", "Room hire up £1,200; Catering up £900, mostly at socials", "blue"],
    ["Ben", "Income", "4", "", "Money", "Membership £4,800; Sponsorship £2,300", ""],
    ["Ben", "", "5", "", "Money", "", ""],
    ["Cara", "Volunteers are stretched: 3 people ran 70% of events", "6", "", "People", "\"Burnout risk, especially in exam season\"", ""],
    ["Cara", "We recommend hiring a part-time coordinator for £2,000 a year", "7", "Ask for a decision today.", "Plan", "Funded by sponsorship; Saves 6 hours a week of committee time", ""],
    ["Cara", "Next steps: vote at the January meeting", "7", "", "Plan", "Draft the role by 10 January", ""],
]


def write_csv(path):
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    for row in CSV_ROWS:
        w.writerow(row)
    with open(path, "wb") as f:
        f.write(buf.getvalue().encode("cp1252"))


def main():
    out = HERE
    build_pptx(v1(), os.path.join(out, "case-deck-v1.pptx"), seed=SEED)
    build_pptx(v2(), os.path.join(out, "case-deck-v2.pptx"), seed=SEED)
    build_pptx(canva(), os.path.join(out, "canva-export.pptx"), seed=SEED)
    with open(os.path.join(out, "messy-outline.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(OUTLINE)
    write_csv(os.path.join(out, "messy-ghost-deck.csv"))
    print("Wrote the sample decks, outline and CSV to", out)


if __name__ == "__main__":
    main()
