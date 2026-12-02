"""Write the sample inputs for Final call.

Everything here is invented: the universities, programmes, the applicant and the
referees. The pages are written the way real programme pages are laid out (saved
web pages, text pasted from a browser, a Markdown copy) so the reader has real
work to do. A fixed seed picks the small variations (navigation junk, phrasing,
row order), so running this again gives the same files.

    python3 tools/make_sample.py
"""
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data", "sample")
MESSY = os.path.join(ROOT, "data", "messy")
SEED = 20261202
rng = random.Random(SEED)


def pick(options):
    return rng.choice(options)


def write(path, text, bom=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
        fh.write(text)


NAV = ["Skip to main content", "Menu", "Search", "Study", "Research", "About us", "Apply now"]
COOKIE = pick([
    "We use cookies to give you the best experience. Accept all cookies | Reject all",
    "This site uses cookies. Accept all cookies",
])


def html_page(title, body_html, canonical):
    nav = "".join("<li><a href='#'>%s</a></li>" % n for n in NAV[: rng.randint(4, 7)])
    return (
        "<!DOCTYPE html>\n<html lang='en'><head><meta charset='utf-8'>\n"
        "<title>%s</title>\n<link rel='canonical' href='%s'>\n"
        "<style>body{font-family:sans-serif}.nav{display:flex}</style>\n"
        "<script>window.dataLayer=window.dataLayer||[];function track(){}</script>\n"
        "</head><body>\n<div class='cookie'>%s</div>\n<nav><ul class='nav'>%s</ul></nav>\n"
        "<main>\n%s\n</main>\n<footer><p>&copy; 2026. Privacy | Accessibility | Modern slavery statement</p></footer>\n"
        "</body></html>\n" % (title, canonical, COOKIE, nav, body_html)
    )


# ---------------------------------------------------------------- 1. Aldermoor (UK, saved web page)
aldermoor = html_page(
    "MSc Artificial Intelligence for Business | Aldermoor University",
    """<p class='crumb'>Home &gt; Study &gt; Postgraduate &gt; Business</p>
<h1>MSc Artificial Intelligence for Business</h1>
<p>Aldermoor Business School, Aldermoor University, United Kingdom</p>
<h2>Entry requirements</h2>
<p>A minimum upper second-class (2:1) honours degree in business, economics, computer science or a related subject.</p>
<p>English language: IELTS 7.0 overall with no less than 6.5 in each component, or equivalent. Applicants who have completed a degree in the UK within the last two years are exempt.</p>
<h2>Application deadlines</h2>
<p>We review applications in three rounds. %s</p>
<table>
<tr><th>Round</th><th>Deadline</th></tr>
<tr><td>Round 1</td><td>10 December 2026</td></tr>
<tr><td>Round 2</td><td>28 January 2027</td></tr>
<tr><td>Round 3</td><td>25 March 2027</td></tr>
</table>
<p>All deadlines are at 12:00 noon UK time. Places are limited and later rounds may close early if the programme fills.</p>
<h2>Scholarships</h2>
<p>Applicants who submit by the Round 2 deadline are automatically considered for the Aldermoor Future Leaders Scholarship (&pound;10,000).</p>
<h2>How to apply</h2>
<p>Apply online through the Aldermoor applicant portal. You will need:</p>
<ul>
<li>your CV;</li>
<li>a personal statement of no more than 1,000 words;</li>
<li>transcripts of your degree to date;</li>
<li>two references, at least one of which must be academic.</li>
</ul>
<p>Your referees will be emailed a link to upload their reference once you submit their details. References must be received by the round deadline for your application to be reviewed in that round.</p>
<p>Your personal statement should answer these questions.</p>
<ul>
<li>Why do you want to study AI for business at Aldermoor?</li>
<li>What experience has prepared you for this programme?</li>
<li>What do you hope to do after graduating?</li>
</ul>
<p>There is no application fee.</p>
<h2>Fees</h2>
<p>Tuition fees 2027/28: Home &pound;14,950; International &pound;31,200.</p>
<p>The programme starts in September 2027.</p>"""
    % pick(["Decisions are usually made within six weeks of each round.", "We aim to make decisions within six weeks of each round closing."]),
    "https://www.aldermoor.example.ac.uk/study/msc-ai-business",
)

# ---------------------------------------------------------------- 2. Rhinemark (Germany, pasted text with a table)
rhinemark = "\n".join([
    pick(NAV), "",
    "Rhinemark Graduate School of Management",
    "MSc Management and Digital Transformation",
    "Rhinemark, Germany",
    "",
    "Key dates",
    "Application period for the 2027 intake:\t1 October 2026 to 15 January 2027, 23:59 CET",
    "Merit Scholarship deadline:\t15 December 2026 (23:59 CET)",
    "",
    "Applicants who wish to be considered for the Rhinemark Merit Scholarship must submit their complete application by the scholarship deadline above.",
    "",
    "Required documents",
    "CV (max. 2 pages); motivation letter (max. 4,000 characters including spaces); certified copies of your transcripts (certified translations if not in English or German); two letters of recommendation (one academic, one professional), submitted directly by your recommenders through our online system; GMAT or GRE score (optional, but recommended for applicants without quantitative coursework); copy of your passport.",
    "",
    "Your motivation letter should address: your motivation for the programme, your career goals, and how your experience will contribute to the class.",
    "",
    "Academic requirements",
    "A bachelor's degree with above-average results (GPA 3.0/4.0 or equivalent).",
    "",
    "English",
    "C1 level required (IELTS 7.0, TOEFL iBT 95, or Cambridge C1 Advanced). Applicants whose bachelor's degree was taught entirely in English are exempt.",
    "",
    "Application fee: €80 (non-refundable).",
    "Selected applicants will be invited to an online interview within three weeks of the deadline.",
    "The programme starts on 1 September 2027.",
    "",
    "Questions? Write to admissions@rhinemark.example.de",
]) + "\n"

# ---------------------------------------------------------------- 3. Strathlinn (UK, rolling, scholarship needs an offer)
strathlinn = html_page(
    "MSc Business Analytics - Strathlinn University",
    """<h1>MSc Business Analytics</h1>
<p class='lead'>Strathlinn University, Scotland, UK. Full-time, one year.</p>
<h2>When to apply</h2>
<p>We consider applications on a rolling basis and recommend you apply early, as popular programmes may close before the published deadline.</p>
<p>Closing dates: international applicants 30 June 2027; home applicants 31 July 2027.</p>
<h2>Funding</h2>
<p>Strathlinn Excellence Scholarship deadline: Friday 5 February 2027, 5pm UK time. You must hold an offer of a place before you apply for the scholarship.</p>
<p>Offers usually take three to four weeks from the date you apply.</p>
<h2>Entry requirements</h2>
<p>A 2:1 honours degree or above. Quantitative modules are recommended.</p>
<p>IELTS 6.5 (no component below 6.0). If you are studying a degree in the UK, you may not need to provide an English test.</p>
<h2>What to include</h2>
<p>A personal statement (up to 2 pages) explaining your interest in analytics and your career goals, your CV and a transcript.</p>
<p>One reference, ideally academic. We will contact your referee by email after you submit.</p>
<p>%s</p>
<p>Tuition fees 2027/28: Home &pound;12,900; International &pound;27,450.</p>
<p>The programme starts in September 2027.</p>"""
    % pick(["There is no application fee.", "There is no fee to apply."]),
    "https://www.strathlinn.example.ac.uk/pg/business-analytics",
)

# ---------------------------------------------------------------- 4. Lowmont (Switzerland, application window)
lowmont = "\n".join([
    "Lowmont Institute of Technology",
    "MSc Management, Technology and Economics",
    "Zurich, Switzerland",
    "",
    "Application window",
    "Applications open 1 November and close 16 December 2026 (23:59 Swiss time). Late applications cannot be considered.",
    "",
    "Admission requirements",
    "An excellent academic record: typically within the top 10% of your class (first-class honours or equivalent).",
    "English: IELTS 7.0 or TOEFL iBT 100. Applicants with a bachelor's degree taught in English from a majority English-speaking country are exempt.",
    "GRE General Test: recommended for applicants holding a degree from a university outside Switzerland.",
    "",
    "Documents",
    "- Statement of purpose (two pages maximum)",
    "- CV",
    "- Transcripts and degree certificates (officially certified copies)",
    "- Two letters of recommendation, uploaded by your referees via the online portal no later than 22 December 2026.",
    "",
    "Application fee: CHF 150.",
    "Programme start: mid-September 2027.",
]) + "\n"

# ---------------------------------------------------------------- 5. Harbourline (Singapore, scholarship round first)
harbourline = html_page(
    "MSc Applied Artificial Intelligence | Harbourline University Singapore",
    """<h1>MSc Applied Artificial Intelligence</h1>
<p>Harbourline University, Singapore. Intake: August 2027.</p>
<h2>Deadlines</h2>
<p>Application deadline: 31 January 2027, 11:59 pm (Singapore time, GMT+8).</p>
<p>To be considered for the Harbourline Graduate Scholarship, submit your application by 9 December 2026, 5.00 pm (Singapore time).</p>
<h2>Statement of purpose</h2>
<p>Statement of purpose: up to 500 words. Tell us why you want to study applied AI, which problems you want to work on, and how your background has prepared you.</p>
<h2>References</h2>
<p>Two referee reports. Referees will receive an email from our system after you submit; reports must be received within 14 days of the application deadline.</p>
<h2>Requirements</h2>
<p>A good bachelor's degree (at least second class upper honours or equivalent) in a quantitative or business discipline.</p>
<p>English: IELTS Academic 7.0 overall with at least 6.5 in writing, or TOEFL iBT 100. Test results must be no more than two years old at the time of application.</p>
<p>Shortlisted candidates may be interviewed online in February 2027.</p>
<p>Application fee: S$50.</p>""",
    "https://www.harbourline.example.edu.sg/msc-applied-ai",
)

# ---------------------------------------------------------------- 6. Halvorsen (United States, US date style)
halvorsen = "\n".join([
    "Halvorsen University School of Engineering and Management",
    "MS in Technology Management | Admissions",
    "",
    "Deadlines",
    "Priority deadline: January 5, 2027 at 11:59 p.m. ET (applicants submitting by the priority deadline receive full consideration for merit fellowships).",
    "Final deadline: March 1, 2027 at 11:59 p.m. ET.",
    "Decisions are released by March 15 for priority applicants.",
    "Admitted students must submit an enrollment deposit of $500 by April 15, 2027.",
    "",
    "Application materials",
    "Resume; statement of purpose (1,000 words maximum) addressing your professional goals and why Halvorsen is the right fit; unofficial transcripts (official transcripts required upon admission); three letters of recommendation.",
    "Recommenders will receive a link by email once you list them in the application.",
    "GRE/GMAT: not required.",
    "TOEFL 100 or IELTS 7.0; waived for applicants who earned a degree from an institution where English is the primary language of instruction.",
    "Application fee: $90. Fee waivers are available for applicants with financial need.",
    "",
    "Halvorsen University, Boston, USA.",
]) + "\n"

# ---------------------------------------------------------------- 7. Wealdbridge (UK, Markdown copy)
wealdbridge = "\n".join([
    "# MA AI Policy and Governance",
    "",
    "**Wealdbridge University**, Department of Politics, UK",
    "",
    "## How to apply",
    "",
    "Applications close at 12 noon on Friday 26 February 2027.",
    "",
    "You do not need to provide references for this programme.",
    "",
    "Personal statement (750 words maximum):",
    "",
    "- Why does AI governance matter to you?",
    "- Tell us about any relevant study, work or volunteering.",
    "- What do you hope to do next?",
    "",
    "A writing sample (an essay of up to 3,000 words) is required.",
    "",
    "## Entry requirements",
    "",
    "A 2:1 in any discipline. IELTS 7.0 (7.0 in writing, 6.5 elsewhere). Applicants who have studied a degree in a majority English-speaking country are not required to provide a test.",
    "",
    "## Funding",
    "",
    "Wealdbridge Postgraduate Bursary applications are open until 12 March 2027.",
    "",
    "No application fee. The programme starts in late September 2027.",
]) + "\n"

PAGES = [
    ("aldermoor-msc-ai-for-business.html", aldermoor),
    ("rhinemark-msc-digital-transformation.txt", rhinemark),
    ("strathlinn-msc-business-analytics.html", strathlinn),
    ("lowmont-msc-management-technology.txt", lowmont),
    ("harbourline-msc-applied-ai.html", harbourline),
    ("halvorsen-ms-technology-management.txt", halvorsen),
    ("wealdbridge-ma-ai-policy.md", wealdbridge),
]

# ---------------------------------------------------------------- the applicant's own tracker (Google Sheets export)
tracker_rows = [
    ["Aldermoor", "MSc AI for Business", "10/12/2026", "Drafting", "", "https://www.aldermoor.example.ac.uk/study/msc-ai-business", "round 1 or 2? scholarship"],
    ["Rhinemark GSM", "MSc Management & Digital Transformation", "15 Jan 2027", "not started", "€80", "", "motivation letter in characters!"],
    ["Strathlinn", "MSc Business Analytics", "30/06/2027", "Offer (conditional 2:1)", "", "", "applied 12 Oct, rolling; reply by 15/01/2027"],
    ["Lowmont Inst. of Technology", "MSc Management, Technology and Economics", "16/12/2026", "In progress", "CHF 150", "", "need certified transcript"],
    ["Harbourline University", "MSc Applied AI", "31/01/2027", "Drafting", "S$50", "", "Singapore"],
    ["Halvorsen", "MS Technology Management", "01/03/2027", "", "$90", "", "3 refs"],
    ["Wealdbridge", "MA AI Policy and Governance", "26/02/2027", "Submitted 28/11", "", "", "writing sample = dissertation chapter"],
]
rng.shuffle(tracker_rows)
tracker = "Uni,Course,Deadline,Status,Fee,Link,Notes\n" + "\n".join(
    ",".join('"%s"' % c.replace('"', '""') if ("," in c or '"' in c) else c for c in r) for r in tracker_rows
) + "\n"

referees = "\n".join([
    "Name,Role,Type,Email,Time zone,Notice (days)",
    "Dr Priya Raman,Dissertation supervisor,Academic,p.raman@example.ac.uk,Europe/London,28",
    "Prof. Tom Ellery,Personal tutor and module convenor,Academic,t.ellery@example.ac.uk,Europe/London,21",
    "Hana Nováková,Internship manager (summer 2026),Professional,hana.novakova@example.com,Europe/Prague,14",
]) + "\n"

profile = {
    "name": "Jordan Pell",
    "timeZone": "Europe/London",
    "homeCountry": "Czechia",
    "needFunding": True,
    "aim": "last-safe",
    "rollingDays": 28,
    "degree": {"classification": "2:1", "percent": 68, "gpa": "", "predicted": True, "englishTaught": True, "country": "United Kingdom", "subject": "BSc Business and Management"},
    "english": {"test": "IELTS", "overall": 7.5, "components": {"listening": 8.0, "reading": 8.0, "writing": 6.5, "speaking": 7.5}, "date": "2024-05-20"},
    "tests": {},
    "busy": [{"from": "2027-01-11", "to": "2027-01-22", "label": "January exams"}],
}

# ---------------------------------------------------------------- statement drafts
ALDERMOOR = """Two summers ago I spent a week helping a family bakery choose between three ordering apps that all promised to cut waste with AI. Each one ran a free pilot. None of them was still in use three months later, and nobody could say whether any of them had worked. That week is why I want to study AI for business at Aldermoor: I want to understand why so many sensible AI projects in small firms stall after the pilot, and how to build ones that last.

My degree in Business and Management has given me the foundations. I have taken modules in operations management, business analytics and organisational change, and I am on track for a 2:1 overall, with first-class marks in the two quantitative modules. My dissertation looks at how independent retailers adopt demand-forecasting tools. I interviewed eleven shop owners and found that the tools rarely failed on accuracy. They failed because nobody had agreed in advance what success would look like, so the pilot ended in a shrug rather than a decision. Writing it taught me to design interviews, code qualitative data carefully and present findings to people who did not ask for them.

My experience outside the classroom has prepared me in a more practical way. Last summer I worked as an operations intern at a logistics company in Prague, where I built a dashboard that brought together delivery times from three warehouse systems. The technical part took two weeks. Getting the warehouse leads to trust the numbers took the rest of the summer: I learned to sit with them, show them where each figure came from and change the design when they pointed out what I had missed. By the end, two of the three sites were using it in their morning meeting. I also founded my university's consulting society, which now has sixty members and has run projects for four local charities, and I teach a weekly workshop on spreadsheets and data for first-year students.

Aldermoor's programme fits what I want to learn next. Machine Learning for Managers would give me a working understanding of the models I have so far only seen from the outside. AI Strategy and Governance speaks directly to the questions from my dissertation about who decides whether a pilot has succeeded. Above all, the applied project with an industry partner would let me test those ideas on a real organisation rather than in a case study. I was also struck, at the online open day, by how many of the current cohort had come from small businesses and charities rather than large corporates: that is the world I want to work in.

The problems I most want to work on are about measurement. Small firms cannot afford a data science team, so they rely on vendors to tell them whether a tool is working. I would like to understand how a manager with no technical background can set a fair test before a pilot starts, read the evidence honestly at the end, and walk away when a tool is not helping. I would also like to explore how staff use AI suggestions day to day, and when they rely on them too much or ignore them completely.

After graduating, I hope to join a consultancy or a technology company that helps small and medium-sized firms adopt AI, working on the space between the product and the people who have to use it. In the longer term I would like to lead that kind of work myself, perhaps by building tools that let owners run their own pilots properly. Whichever route I take, I want my work to be judged by whether the tools are still in use a year later.

I would bring to the cohort the habits of someone who has had to make data useful to people who are busy and sceptical. Running the consulting society has taught me to organise a team, keep a project on schedule and give honest feedback to friends, which is harder than it sounds. I enjoy explaining technical ideas in plain language, and I would be glad to share that through study groups and the student societies at Aldermoor.

I know the programme is demanding, and I am ready for it. Over the past year I have taught myself Python through an online course and used it in my dissertation to clean and analyse survey data, so I would arrive with the basics in place. I am used to balancing study with work and society commitments, and I plan my time carefully.

I would be grateful for the chance to study at Aldermoor and to contribute to the cohort. Thank you for considering my application.
"""

HARBOURLINE = """Two summers ago I spent a week helping a family bakery choose between three ordering apps that all promised to cut waste with AI. Each one ran a free pilot, and none of them was still in use three months later. That week is why I want to study applied AI at [programme name]: I want to understand why so many sensible AI projects in small firms stall after the pilot, and how to build tools that last.

The problems I most want to work on are about measurement and trust. Small firms rely on vendors to tell them whether a tool is working. I would like to understand how a manager with no technical background can set a fair test before a pilot starts, read the evidence honestly at the end, and walk away when a tool is not helping. I am also interested in how staff use AI suggestions day to day, and when they rely on them too much.

My background has prepared me well. My degree in Business and Management has covered operations, business analytics and organisational change, with first-class marks in the quantitative modules. My dissertation studies how independent retailers adopt demand-forecasting tools. I interviewed eleven shop owners and found that tools rarely failed on accuracy; they failed because nobody had agreed what success would look like. I have taught myself Python and used it to clean and analyse my survey data.

Last summer I worked as an operations intern at a logistics company in Prague, where I built a dashboard that brought together delivery times from three warehouse systems. The technical work took two weeks. Getting the warehouse leads to trust the numbers took the rest of the summer, and by the end two of the three sites were using it every morning. I also founded my university's consulting society, which has run projects for four local charities, and I teach a weekly data workshop for first-year students.

I am also interested in the human side of these tools. In my internship I watched experienced staff accept a dashboard's figures without question on busy days and ignore them entirely on quiet ones. I would like to study how people decide when to trust an AI suggestion, and how a tool can make its own uncertainty visible, so that the people using it keep their judgement sharp rather than handing it over.

I am excited by the applied focus of the programme, especially the capstone project with an industry partner and the modules on machine learning in practice and responsible AI. Like the applied project at Aldermoor, it would let me test ideas on a real organisation rather than in a case study. Studying in Singapore, among firms that are adopting AI quickly, would show me how these questions play out in a different market.

After graduating I hope to work with small and medium-sized firms on AI adoption, between the product and the people who use it. In the longer term I would like to build tools that let owners run their own pilots properly and judge them fairly.

I would bring the habits of someone who has made data useful to busy, sceptical people, and the organisation that comes from running a society while studying. I would be grateful for the chance to join the programme. Thank you for considering my application.
"""

RHINEMARK = """Dear Admissions Committee,

Re: MSc Management and Digital Transformation, 2027 intake

I am applying for the MSc Management and Digital Transformation because I want to understand why so many digital projects stall after the pilot, and how managers can lead them to last.

My motivation comes from experience. Two summers ago I helped a family bakery choose between three AI ordering apps; none of them was still in use three months later. My dissertation in Business and Management followed the same question into independent retail. After interviews with eleven shop owners I found that tools rarely failed on accuracy. They failed because nobody had agreed in advance what success would mean. Rhinemark's focus on change management alongside technology is exactly the combination I am missing.

What I am missing is a structured understanding of how organisations change. I can build a dashboard and I can interview a shop owner, but I do not yet know how to design a transformation programme that survives a change of manager, a bad quarter or a sceptical team. The modules on change leadership, digital business models and data-driven decision making would give me that, and the consulting project in the second semester would let me practise it with a real company. I am also drawn to the international mix of the class: digital transformation looks very different in a German family firm, a Czech logistics company and a British high street, and I would like to learn from people who have seen all three.

My academic preparation is solid. Alongside the core of my degree I chose business analytics, operations management and organisational change, and I achieved first-class marks in both quantitative modules. For my dissertation I designed an interview study, coded the transcripts systematically and taught myself enough Python to clean and analyse a follow-up survey. I would arrive ready for the quantitative parts of the programme and keen to deepen them, particularly in experimentation and the measurement of business value.

My career goal is to help small and medium-sized firms adopt AI and digital tools in a way that lasts. In the first years after graduating I would like to work in a consultancy or a technology company on implementation, close to the people who use the tools. Later I hope to lead transformation projects myself, and perhaps to build tools that help owners run fair pilots.

I believe my experience will contribute to the class. As an operations intern at a logistics company in Prague I built a dashboard that combined delivery times from three warehouse systems, and spent most of the summer helping the warehouse leads trust it. I learned that the hardest part of digital change is people, not code. I founded my university's consulting society, which has run projects for four charities, and I teach a weekly workshop on data for first-year students. I would bring this practical, people-first view to group work, and the experience of working across Czech and British teams.

I also bring languages and a habit of working between cultures. I grew up speaking Czech at home and English at school, and I can work in Slovak and get by in German, which I would like to improve during my studies. In Prague I translated between the British head office and the local warehouse teams, and I saw how much of a project's success depends on people understanding why a change is happening, not only what it is.

Outside work and study I have learned to lead without authority. The consulting society runs on volunteers, so I have had to agree goals with people who could walk away at any time, give feedback that is honest without being discouraging, and keep projects moving through exam seasons. I expect the group projects at Rhinemark to ask for the same skills, and I would be a reliable and constructive team member.

I would be glad to bring my energy to Rhinemark, and to learn from classmates with very different backgrounds. Thank you for considering my application.

Yours faithfully,
Jordan Pell
"""


def pasted_html():
    return (
        "<html><head><meta charset='utf-8'><title>MSc Data Science and Society \u2013 Eastreach University</title></head><body>"
        "<h1>MSc Data Science and Society</h1><p>Eastreach University, Ireland</p>"
        "<h2>Closing dates</h2><table><tr><th>Round</th><th>Deadline</th></tr>"
        "<tr><td>First round</td><td>15 January 2027</td></tr><tr><td>Second round</td><td>15 March 2027</td></tr></table>"
        "<p>All deadlines are 17:00 Irish time.</p>"
        "<p>Two references are required, at least one of which must be academic. Please upload your reference letters with your application.</p>"
        "<p>Personal statement: between 600 and 900 words. Tell us why you want to study data science, and what you would bring to the class.</p>"
        "<p>Application fee \u20ac35. Caf\u00e9 and library access included \u2013 see campus pages.</p></body></html>"
    )


def mhtml_of(html, url):
    import quopri
    body = quopri.encodestring(html.encode("utf-8")).decode("ascii")
    boundary = "----MultipartBoundary--FinalCallSample2026----"
    return "\r\n".join([
        "From: <Saved by Blink>",
        "Snapshot-Content-Location: " + url,
        "Subject: MSc Data Science and Society - Eastreach University",
        "Date: Tue, 1 Dec 2026 18:04:11 -0000",
        "MIME-Version: 1.0",
        'Content-Type: multipart/related; type="text/html"; boundary="%s"' % boundary,
        "", "",
        "--" + boundary,
        "Content-Type: text/html",
        "Content-ID: <frame-1@mhtml.blink>",
        "Content-Transfer-Encoding: quoted-printable",
        "Content-Location: " + url,
        "",
        body.replace("\n", "\r\n"),
        "",
        "--" + boundary,
        "Content-Type: text/css",
        "Content-Transfer-Encoding: quoted-printable",
        "Content-Location: cid:css-1@mhtml.blink",
        "",
        "body { font-family: sans-serif; }",
        "",
        "--" + boundary + "--",
        "",
    ])


def exam_ics():
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sample student portal//Exams//EN"]
    exams = [("20270112", "0930", "1130", "Exam: Business Analytics (MN301)"),
             ("20270114", "1400", "1600", "Exam: Organisational Change (MN305)"),
             ("20270119", "0930", "1230", "Exam: Strategy in Practice (MN310)"),
             ("20270121", "1000", "1200", "Assessment: Operations presentation")]
    for i, (d, s, e, title) in enumerate(exams):
        lines += ["BEGIN:VEVENT", "UID:exam-%d@example.ac.uk" % i, "DTSTAMP:20261120T090000Z",
                  "DTSTART;TZID=Europe/London:%sT%s00" % (d, s), "DTEND;TZID=Europe/London:%sT%s00" % (d, e),
                  "SUMMARY:" + title, "LOCATION:Sports Hall", "END:VEVENT"]
    lines += ["BEGIN:VEVENT", "UID:break@example.ac.uk", "DTSTAMP:20261120T090000Z", "DTSTART;VALUE=DATE:20261219",
              "DTEND;VALUE=DATE:20270104", "SUMMARY:Winter vacation", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


STRATHLINN_DOCX = [
    "Personal statement: MSc Business Analytics",
    "My interest in analytics began with a problem rather than a tool. Two summers ago I helped a family bakery choose between three ordering apps that promised to cut waste. None of them was still in use three months later, and nobody could say whether any of them had worked.",
    "My degree in Business and Management has given me a grounding in operations, analytics and organisational change, with first-class marks in the quantitative modules. My dissertation studies how independent retailers adopt forecasting tools.",
    "At Strathlinn I want to build the technical depth to match: the modules in machine learning, optimisation and data visualisation, and the applied project with an industry partner.",
    "After graduating I hope to work as an analyst helping small firms measure whether their tools are working, and in the longer term to lead that work.",
]


def write_docx(path, paragraphs):
    import zipfile
    from xml.sax.saxutils import escape
    body = "".join("<w:p><w:r><w:t xml:space=\"preserve\">%s</w:t></w:r></w:p>" % escape(p) for p in paragraphs)
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % body)
    types = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [("[Content_Types].xml", types), ("_rels/.rels", rels), ("word/document.xml", document)]:
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)


def main():
    for name, text in PAGES:
        write(os.path.join(SAMPLE, "pages", name), text)
    write(os.path.join(SAMPLE, "my-tracker.csv"), tracker)
    write(os.path.join(SAMPLE, "referees.csv"), referees)
    write(os.path.join(SAMPLE, "profile.json"), json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
    write(os.path.join(SAMPLE, "drafts", "aldermoor-personal-statement.txt"), ALDERMOOR)
    write(os.path.join(SAMPLE, "drafts", "harbourline-statement-of-purpose.txt"), HARBOURLINE)
    write(os.path.join(SAMPLE, "drafts", "rhinemark-motivation-letter.txt"), RHINEMARK)
    manifest = {
        "asOf": "2026-12-02T09:00",
        "seed": SEED,
        "pages": [n for n, _ in PAGES],
        "drafts": {
            "aldermoor-personal-statement.txt": ["aldermoor"],
            "harbourline-statement-of-purpose.txt": ["harbourline"],
            "rhinemark-motivation-letter.txt": ["rhinemark"],
        },
        "done": ["lowmont:transcript", "rhinemark:transcript"],
    }
    write(os.path.join(SAMPLE, "manifest.json"), json.dumps(manifest, indent=2) + "\n")

    # ------------------------------------------------------------ deliberately messy files
    messy_tracker = "\r\n".join([
        "My masters applications 2027;;;;;;;",
        "last updated 30 Nov;;;;;;;",
        "University;Programme name;Closing date;Time;Where I am;Application fee;Website;Comments;Priority",
        "Aldermoor University;MSc AI for Business;10.12.2026;12:00;drafting;none;;\"round 1, maybe round 2\";1",
        ";;;;;;;;",
        "Rhinemark GSM;MSc Management and Digital Transformation;15/01/2027;23:59 CET;not started;€ 80;;\"letter is in characters; 4000 incl spaces\";2",
        "University of Eastreach;MSc Data Science;next spring;;idea;;;check if they do January start;3",
        ";Some programme I saw on Instagram;;;;;;;",
        ";;;;;;;remember to email Dr Raman about the second reference;",
        "Halvorsen University;MS Technology Management;03/01/2027;;;$90;;priority round;2",
        "Lowmont Institute of Technology;MSc MTE;16 Dec;23:59;IN PROGRESS;CHF 150;https://www.lowmont.example.ch/mte;;1",
    ]) + "\r\n"
    write(os.path.join(MESSY, "tracker-excel-semicolons.csv"), messy_tracker, bom=True)

    pasted = "\n".join([
        "Skip to main content", COOKIE, "Home > Courses > Postgraduate", "",
        "MSc Data Science and Society", "Eastreach University, Ireland", "",
        "Key information  ", "Duration\t1 year full-time", "Start date\tSeptember 2027", "",
        "Closing dates", "Round\tDeadline\tDecision by",
        "First round\t15/01/2027\t26/02/2027", "Second round\t15/03/2027\t30/04/2027", "",
        "All deadlines are 17:00 Irish time.", "",
        "Two references are required, at least one of which must be academic. Please upload your reference letters with your application.",
        "Personal statement: between 600 and 900 words. Tell us why you want to study data science, and what you would bring to the class.",
        "Application fee €35. ", "Apply now", "Back to top",
    ]) + "\n"
    write(os.path.join(MESSY, "page-pasted-from-browser.txt"), pasted)
    write(os.path.join(MESSY, "not-a-page.bin"), "PK\x03\x04 this is not text\x00\x01")

    # a page saved by Chrome as "Webpage, single file" (.mhtml, quoted-printable)
    write(os.path.join(MESSY, "eastreach-saved-as-single-file.mhtml"), mhtml_of(pasted_html(), "https://www.eastreach.example.ie/pg/data-science"))
    # the same Aldermoor page saved again a few weeks later, after the university changed it
    resaved = (aldermoor.replace("28 January 2027", "4 February 2027")
               .replace("no more than 1,000 words", "no more than 800 words")
               .replace("two references, at least one of which must be academic", "two academic references"))
    write(os.path.join(MESSY, "aldermoor-msc-ai-for-business-resaved.html"), resaved)
    # an exam timetable exported from a student portal
    write(os.path.join(SAMPLE, "exam-timetable.ics"), exam_ics())
    # a statement draft written in Word
    write_docx(os.path.join(MESSY, "strathlinn-personal-statement.docx"), STRATHLINN_DOCX)

    template = "University,Programme,Deadline,Time,Time zone,Status,Application fee,Link,Notes\nExample University,MSc Example,15/01/2027,12:00,UK time,Not started,£0,https://www.example.ac.uk/apply,\n"
    write(os.path.join(ROOT, "data", "template-tracker.csv"), template)
    write(os.path.join(ROOT, "data", "template-referees.csv"), "Name,Role,Type,Email,Time zone,Notice (days)\nDr A. Example,Dissertation supervisor,Academic,a.example@example.ac.uk,Europe/London,28\n")
    print("Wrote %d pages, tracker, referees, profile, 3 drafts and messy samples." % len(PAGES))


if __name__ == "__main__":
    main()
