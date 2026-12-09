#!/usr/bin/env python3
"""Make the sample study shipped with In their words.

Everything here is invented: the researcher, the eight managers, their
organisations, the e-mail address and the phone number (07700 900xxx is a
range Ofcom keeps for drama). The interviews are written by hand below; the
script turns them into the export formats real tools produce (Microsoft Teams
and Zoom WebVTT, a Teams Word transcript, an Otter-style text export, SubRip,
a Google Meet text transcript, a typed-up transcript and Markdown notes) and
writes the researcher's coding and a second coder's coding.

The second coder stands for a chat assistant asked to code the same
transcripts. A seeded random generator decides which of the researcher's
excerpts it also finds, which it copies word for word, which it tidies or
paraphrases, and which code it gives them, so the file is the same on every
run. Three of its quotes are invented outright, the way assistants sometimes
"quote" things nobody said.

Run:  python tools/make_sample.py          (writes sample/ and templates/)
"""

import csv
import io
import os
import random
import uuid
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "sample")
TEMPLATES = os.path.join(ROOT, "templates")
SEED = 20261209

INTERVIEWER = "Sam Ellery"

# ---------------------------------------------------------------------------
# Codebook: theme, code, definition, include, exclude, keywords
# ---------------------------------------------------------------------------
CODEBOOK = [
    ("Value nobody could show", "Benefits hard to measure",
     "The benefit is described as real but nobody could put a figure on it that the people paying would accept.",
     "Time saved that never shows up in a budget; soft benefits; no agreed measure of success.",
     "A clear, agreed measure that was simply disappointing.",
     "measure; quantify; ROI; return; worth; number on it; prove; cashable; saving"),
    ("Value nobody could show", "No baseline before the pilot",
     "Nobody recorded how the work performed before the pilot, so there was nothing to compare against.",
     "Missing before figures; measures started after the tool was switched on.",
     "A baseline that existed but was disputed.",
     "baseline; beforehand; before the pilot; compare; comparing; starting point; write down"),
    ("Value nobody could show", "Strategy written after the pilots",
     "The organisation's AI strategy or plan was written after experiments had already started, often to explain them.",
     "Strategies that describe pilots already run; plans that caught up later.",
     "A strategy written first that was later revised.",
     "strategy; caught up; afterwards; after the pilot"),
    ("Nobody owns it after the pilot", "No owner after the pilot",
     "When the pilot ended, no part of the business took the tool on, so it stopped or drifted.",
     "Hand-overs that never happened; pilots run by innovation or IT teams; tools nobody claims.",
     "A sponsor leaving (use Sponsor moved on).",
     "owner; owns; own it; ownership; hand over; pick it up; whose; drifted; nobody"),
    ("Nobody owns it after the pilot", "Sponsor moved on",
     "The senior person who backed the pilot left, changed role or lost interest, and support went with them.",
     "Departures, restructures and new leaders with other priorities.",
     "Lack of an owner from the start.",
     "sponsor; champion; sponsored; left; replacement; redundancy; restructure"),
    ("Nobody owns it after the pilot", "Funding cycle mismatch",
     "The pilot was paid for from one-off money, and running it for real needed a budget line the annual cycle did not provide.",
     "Innovation or transformation funds; waiting for the next budget round; no running-cost line.",
     "General complaints about cost.",
     "budget; funded; funding; financial year; budget round; pot; running costs"),
    ("Data and systems", "Data not ready",
     "The data the tool needed was incomplete, inconsistent, out of date or split across systems and had to be fixed first.",
     "Cleaning, duplicates, missing fields, spreadsheets that do not match the main system.",
     "Connecting systems (use Hard to connect to existing systems).",
     "data; clean; cleaning; mess; messy; spreadsheet; duplicate; out of date; postcodes"),
    ("Data and systems", "Hard to connect to existing systems",
     "The tool worked on its own but connecting it to the organisation's core systems was slow, costly or a separate project.",
     "Supplier interfaces, integration work, copying and pasting between windows.",
     "Data quality problems.",
     "integration; interface; connecting; connect; platform; system; copying and pasting"),
    ("People and trust", "Staff double-check everything",
     "People did not trust the output, so they checked or redid the work and the time saving shrank or vanished.",
     "Reading the whole source anyway; rewriting drafts; running two systems at once.",
     "Checks the person is required to make and that the tool did not change.",
     "trust; trusted; check; checked; checking; overriding; rewrote; read the whole"),
    ("People and trust", "Skills and confidence gap",
     "Staff lacked the skills or confidence to use the tool well, such as knowing when to override it.",
     "Too little training; not knowing when the tool is wrong; new skills such as editing drafts.",
     "Worries about jobs.",
     "training; skills; confident; confidence; comfortable; coaching; session"),
    ("People and trust", "Worries about jobs",
     "Staff worried the tool would replace them or reduce their role.",
     "Direct questions about redundancy; resistance explained by fear for jobs.",
     "General dislike of change.",
     "replace; replaced; job; jobs; getting rid; anxiety"),
    ("Risk and sign-off", "Slow legal or risk sign-off",
     "Approval from legal, compliance, risk or governance boards took longer than the pilot, or held up the roll-out.",
     "Risk committees, compliance officers, insurers' questions, governance boards.",
     "Data protection worries with no approval step (use Data protection concerns).",
     "sign-off; sign it off; approve; approval; committee; compliance; governance board; insurers"),
    ("Risk and sign-off", "Data protection concerns",
     "Worries about personal or confidential data: where it goes, who sees it and whether it is lawful.",
     "GDPR, DPIAs, client confidentiality, data stored abroad.",
     "Data quality (use Data not ready).",
     "personal; GDPR; DPIA; data protection; confidentiality; confidential; privacy; stored"),
    ("What got it over the line", "Started small and measurable",
     "The pilot began with one narrow use and one agreed measure, recorded before the tool went live.",
     "One process, one site or one product; an agreed measure with a before figure.",
     "Small pilots with no measure.",
     "one type; one depot; one measure; started with; only the; recorded"),
    ("What got it over the line", "Business owner from day one",
     "A named person in the part of the business that would use the tool owned the pilot from the start.",
     "Operational leads running pilots; owners reporting results to executives.",
     "Wishing there had been an owner (use No owner after the pilot).",
     "from day one; owned it; first week; whose it was; reporting on it"),
]

THEME_COLOURS = {
    "Value nobody could show": "yellow",
    "Nobody owns it after the pilot": "pink",
    "Data and systems": "blue",
    "People and trust": "green",
    "Risk and sign-off": "violet",
    "What got it over the line": "lime",
}

SHORT = {  # short keys used in the interview scripts below
    "roi": "Benefits hard to measure",
    "base": "No baseline before the pilot",
    "strat": "Strategy written after the pilots",
    "owner": "No owner after the pilot",
    "sponsor": "Sponsor moved on",
    "budget": "Funding cycle mismatch",
    "data": "Data not ready",
    "integ": "Hard to connect to existing systems",
    "trust": "Staff double-check everything",
    "skills": "Skills and confidence gap",
    "jobs": "Worries about jobs",
    "legal": "Slow legal or risk sign-off",
    "dp": "Data protection concerns",
    "small": "Started small and measurable",
    "biz": "Business owner from day one",
}

# ---------------------------------------------------------------------------
# The interviews. "I" lines are the interviewer; participant answers are
# lists of (sentence, code key or None).
# ---------------------------------------------------------------------------
PEOPLE = [
    dict(pid="P01", name="Priya Lund", file="interview-01-priya-lund.vtt", fmt="teams-vtt",
         role="Head of Operations", sector="Insurance", size="Large (1,000+)", outcome="Stalled",
         date="2026-10-06", org="Kestrelmoor Mutual"),
    dict(pid="P02", name="Tom Achebe", file="interview-02-northwold.vtt", fmt="zoom-vtt",
         role="Digital Transformation Lead", sector="Housing", size="Medium (250-999)", outcome="Partly scaled",
         date="2026-10-08", org="Northwold Housing"),
    dict(pid="P03", name="Hannah Weir", file="Hannah Weir interview (otter).txt", fmt="otter",
         role="Finance Director", sector="Manufacturing", size="Medium (250-999)", outcome="Stalled",
         date="2026-10-09", org="Brindlewick Components"),
    dict(pid="P04", name="Marcus Feld", file="Interview 4 Marcus Feld - Transcript.docx", fmt="teams-docx",
         role="Head of Customer Service", sector="Retail", size="Large (1,000+)", outcome="Scaled",
         date="2026-10-13", org="Lumenhall Retail"),
    dict(pid="P05", name="Aisha Karim", file="fenwright typed up FINAL v2.txt", fmt="typed",
         role="Practice Manager", sector="Legal services", size="Small (under 250)", outcome="Stalled",
         date="2026-10-14", org="Fenwright & Pask"),
    dict(pid="P06", name="Daniel Osei", file="interview-06-wexcombe.srt", fmt="srt",
         role="IT Director", sector="Local government", size="Large (1,000+)", outcome="Stalled",
         date="2026-10-16", org="Wexcombe Borough Council"),
    dict(pid="P07", name="Elena Novak", file="Interview 7 - Transcript.txt", fmt="meet",
         role="Innovation Manager", sector="Logistics", size="Large (1,000+)", outcome="Scaled",
         date="2026-10-21", org="Calderway Freight"),
    dict(pid="P08", name="Rob Tanner", file="interview-08-sugarloft-notes.md", fmt="markdown",
         role="Operations Manager", sector="Retail", size="Small (under 250)", outcome="Partly scaled",
         date="2026-10-23", org="Sugarloft Confectioners"),
]

SCRIPTS = {
"P01": [
 ("I", "Thanks for making time today, Priya. To start, could you tell me about your role and where AI came into it?"),
 ("P", [("Of course.", None),
        ("I'm Head of Operations at Kestrelmoor Mutual, so claims, the contact centre and the back office all report to me.", None),
        ("About eighteen months ago we piloted a tool that drafted a summary of each claim file for the handler.", None),
        ("It ran with twelve handlers in the motor team for about four months.", None)]),
 ("I", "How did the pilot go?"),
 ("P", [("On the floor, people liked it, genuinely.", None),
        ("The summaries were decent and the handlers said it saved them reading time.", None),
        ("But when we got to the steering group, the first question was what it had saved in pounds, and we couldn't really answer it.", "roi"),
        ("Saving ten minutes a claim sounds great, but nobody's budget actually goes down by ten minutes.", "roi")]),
 ("I", "How did you judge whether it worked, then?"),
 ("P", [("Honestly, mostly by asking the handlers.", None),
        ("We never measured how long a file review took before the pilot started, so what were we comparing against?", "base"),
        ("By the time someone asked for the before figure, the before had gone.", "base")]),
 ("I", "What happened when it came to rolling it out more widely?"),
 ("P", [("That's where it stalled.", None),
        ("The pilot was run by our innovation team, and when the four months were up they moved on to the next thing.", "owner"),
        ("Claims assumed innovation would keep running it, innovation assumed claims would pick it up, and in the end nobody did.", "owner"),
        ("And the pilot had been paid for out of a one-off innovation fund, so there was no budget line to carry it into the next financial year.", "budget")]),
 ("I", "Were there any legal or risk hurdles along the way?"),
 ("P", [("Quite a few.", None),
        ("Our risk committee only meets every other month, and getting sign-off for the wider roll-out took longer than the pilot itself.", "legal"),
        ("There were also real questions about customer data, because claim files are full of personal details, and the data protection team wanted a full DPIA before anything went further.", "dp")]),
 ("I", "How did staff respond to the summaries day to day?"),
 ("P", [("Mixed.", None),
        ("Some of the more experienced handlers didn't trust the summaries, so they read the whole file anyway and then checked the summary against it.", "trust"),
        ("Which, if you think about it, means it cost them time rather than saving it.", "trust"),
        ("The newer handlers used it more, I think because they had less to compare it with.", None)]),
 ("I", "Looking back, what would you do differently?"),
 ("P", [("Measure first, definitely.", None),
        ("And agree up front who in claims would own it if it worked, with a name against it.", None)]),
 ("I", "Is there anything else you'd like to add?"),
 ("P", [("Only that the tool was never the problem.", None),
        ("Everything around it was.", None)]),
],
"P02": [
 ("I", "Thanks for joining, Tom. Could you tell me about your role and how AI came into your work?"),
 ("P", [("Yeah, I lead digital transformation at Northwold Housing, we're a housing association with about nine thousand homes.", None),
        ("My job is basically getting our services online and making the back office less painful.", None)]),
 ("I", "What was the pilot?"),
 ("P", [("We piloted a tool that read repair requests from tenants and sorted them by trade and urgency.", None),
        ("So a leaking boiler goes to the heating contractor as urgent, a sticking door goes into the routine list, that kind of thing.", None)]),
 ("I", "How did you judge whether it had worked?"),
 ("P", [("That's the awkward bit.", None),
        ("Everyone could see it was faster, but turning faster into a figure the board would accept was really hard.", "roi"),
        ("Our board wanted a cashable saving, and what we had was staff spending less time on triage and more time on the phone with tenants.", "roi")]),
 ("I", "Was the pilot part of a wider plan?"),
 ("P", [("Not at first, no.", None),
        ("We actually wrote our AI strategy about six months after the pilot started, partly to explain the pilot to the board.", "strat"),
        ("So the strategy ended up describing what we'd already done rather than deciding what we should do.", "strat")]),
 ("I", "What about the data and systems side?"),
 ("P", [("The data was a real problem.", None),
        ("Repair histories were split across our old housing system and a spreadsheet the contractors kept, and the property records didn't match.", "data"),
        ("We spent more time cleaning addresses than we did on the AI itself.", "data"),
        ("And connecting it to the housing management system meant going through the supplier, who quoted us twelve weeks for the interface.", "integ")]),
 ("I", "So what happened when it came to rolling it out more widely?"),
 ("P", [("It's live for one area, the north patch, but not across the whole organisation.", None),
        ("Once the project team was stood down, there wasn't an obvious owner in repairs to take it on.", "owner"),
        ("The repairs manager was supportive, but she had three hundred open jobs and it wasn't her project.", "owner")]),
 ("I", "How did staff respond to it?"),
 ("P", [("Some of the customer service team weren't confident overriding the tool when it got the urgency wrong.", "skills"),
        ("We'd given them a one-hour session, and that wasn't enough to build that kind of judgement.", "skills")]),
 ("I", "Is there anything else you'd like to add, for other organisations?"),
 ("P", [("Get the data sorted before you get excited about the model.", None)]),
],
"P03": [
 ("I", "Thanks, Hannah. Before we start, just to say again that everything is anonymised, you can stop at any time, and if there's anything you'd rather I didn't quote, just tell me. I'm interested in AI projects that started well but didn't spread, and I'm talking to people in different sectors about what happened, so there are no right or wrong answers here and I'm really just interested in your experience. So, to start, could you tell me about your role and how AI came into it?"),
 ("P", [("Sure.", None),
        ("I'm Finance Director at Brindlewick Components, we make precision parts for the automotive and aerospace trade, about four hundred people.", None),
        ("I look after finance, purchasing and, for my sins, IT.", None)]),
 ("I", "What was the AI pilot?"),
 ("P", [("We trialled a tool to match supplier invoices against purchase orders and goods received notes.", None),
        ("Accounts payable spend a huge amount of time on mismatches, so it seemed an obvious place to start.", None)]),
 ("I", "How did it go?"),
 ("P", [("Technically, fine.", None),
        ("But our purchase order data is a mess, with free-text descriptions and part numbers typed five different ways, so the matching rate was much lower than the demo.", "data"),
        ("We had to clean six months of orders before it was any use.", "data")]),
 ("I", "How did you judge whether it worked?"),
 ("P", [("Badly, if I'm honest.", None),
        ("I can tell you the team felt less stretched, but I can't put a number on it that would survive an audit.", "roi"),
        ("We hadn't timed the matching process beforehand, so we had no starting point.", "base")]),
 ("I", "I see, and that's interesting because a few other people have said similar things about measuring, about having nothing to compare it against, which seems to come up quite a lot, and I wonder whether that's partly because pilots are set up quickly, often by enthusiastic people who want to get going rather than spend a month measuring. Would you say that was the case for you, or was it something else?"),
 ("P", [("Partly, we wanted to get going.", None),
        ("But the managing director who championed it left in the spring, and his replacement had different priorities.", "sponsor"),
        ("After that, every conversation about the tool started from scratch.", "sponsor")]),
 ("I", "What about funding?"),
 ("P", [("The pilot came out of a small discretionary pot.", None),
        ("Scaling it meant a licence for the whole team and some integration work, and that had to wait for the next budget round, which was nine months away.", "budget"),
        ("By the time the budget round came, the momentum had gone.", "budget")]),
 ("I", "How did the accounts payable staff respond to it?"),
 ("P", [("There was some anxiety.", None),
        ("Two of the team asked me straight out whether it was going to replace them.", "jobs"),
        ("I said no, and I meant it, but I'm not sure they believed me.", "jobs")]),
 ("I", "Anything else you'd add?"),
 ("P", [("Only that finance people want evidence, and we didn't give ourselves any.", None)]),
],
"P04": [
 ("I", "Thanks for speaking to me, Marcus. Could you tell me about your role and how AI came into your work?"),
 ("P", [("I run customer service for Lumenhall Retail, so about a hundred and twenty advisers across email, chat and phone.", None)]),
 ("I", "Tell me about the pilot."),
 ("P", [("We piloted suggested replies for the email team, so the tool drafts a reply and the adviser edits it and sends it.", None),
        ("We started with one type of email only, where's my order, because it's a third of our volume and the answers are fairly standard.", "small"),
        ("We had one measure, handling time per email, and we'd recorded it for two months before we switched anything on.", "small")]),
 ("I", "Who ran it?"),
 ("P", [("Me, from day one.", "biz"),
        ("It wasn't an IT project or an innovation project, it was a customer service project, and I was the one reporting on it to the exec.", "biz"),
        ("That made the later conversations much easier, because there was never a question about whose it was.", "biz")]),
 ("I", "How did you judge whether it had worked?"),
 ("P", [("Less than most, I think.", None),
        ("Handling time dropped by about a fifth, which was easy to show.", None),
        ("The harder part was the softer stuff, like adviser morale and complaint quality, which we never really quantified.", "roi")]),
 ("I", "How did your staff respond to the tool?"),
 ("P", [("At first a lot of them rewrote every draft from scratch, because they didn't trust it.", "trust"),
        ("We had to show them the quality scores before they'd let the drafts stand.", "trust"),
        ("We also ran short coaching sessions on how to edit a draft quickly, because that's a different skill from writing one.", "skills")]),
 ("I", "What about the data and systems it needed?"),
 ("P", [("The integration with our email platform took longer than the pilot did.", "integ"),
        ("During the pilot advisers were copying and pasting between two windows, which was fine for twelve people but not for a hundred and twenty.", "integ")]),
 ("I", "What happened when it came to rolling it out more widely?"),
 ("P", [("Live across the whole email team, and we're extending it to chat in the new year.", None)]),
],
"P05": [
 ("I", "Thanks Aisha. Can you tell me a little about your role and how AI came into it?"),
 ("P", [("I'm the practice manager at Fenwright and Pask, we're a firm of about forty people, mostly residential property and private client work.", None),
        ("So everything that isn't fee earning lands on my desk, basically.", None)]),
 ("I", "What was the AI pilot?"),
 ("P", [("One of our partners, Graham, was keen on a tool that summarises leases and flags unusual clauses.", None),
        ("We tried it on about sixty leases over the summer.", None)]),
 ("I", "How did you judge whether it worked?"),
 ("P", [("That's the problem, we couldn't really.", None),
        ("Fee earners bill by the hour, so if the tool saves an hour, in a funny way that's an hour we don't bill.", "roi"),
        ("Nobody could agree what a good result even looked like.", "roi")]),
 ("I", "What happened when it came to rolling it out more widely?"),
 ("P", [("It sort of drifted.", None),
        ("Graham ran it, but he's a partner with a full caseload, and once the trial period ended nobody had the job of taking it further.", "owner")]),
 ("I", "Were there legal or compliance hurdles?"),
 ("P", [("Lots.", None),
        ("Our insurers asked what we were doing with client documents, and our compliance officer wouldn't sign it off until we'd answered about twenty questions.", "legal"),
        ("Client confidentiality is everything for us, so the idea of documents going to a supplier's servers made people very nervous.", "dp"),
        ("[inaudible 00:06:12] and the supplier couldn't tell us which country the data was stored in.", "dp")]),
 ("I", "How did staff respond to the summaries?"),
 ("P", [("They checked every single one against the lease, which, to be fair, they have to do professionally.", "trust"),
        ("So the saving was smaller than the sales demo suggested.", "trust"),
        ("A couple of the older partners also just weren't comfortable with it, they didn't know how to tell when it was wrong.", "skills")]),
 ("I", "Anything else?"),
 ("P", [("No, I think that's everything.", None),
        ("You can reach me on 07700 900412 or aisha.karim@fenwrightpask.example if you need anything after.", None)]),
],
"P06": [
 ("I", "Thanks for your time, Daniel. Could you tell me about your role at the council and how AI came into it?"),
 ("P", [("I'm IT Director at Wexcombe Borough Council, which covers infrastructure, applications and, increasingly, data.", None)]),
 ("I", "Tell me about the pilot."),
 ("P", [("We piloted a chatbot on the council tax pages to answer the common questions, things like how to set up a direct debit or apply for a single person discount.", None),
        ("It ran for five months.", None)]),
 ("I", "Wouldn't you say the real problem was the budget?"),
 ("P", [("It was one of them.", None),
        ("Pilots get funded from transformation money, but running costs have to come out of a service budget, and no service had that line.", "budget"),
        ("So the pilot was funded and the live service wasn't.", "budget")]),
 ("I", "How did it fit with the council's plans?"),
 ("P", [("Our digital strategy was rewritten after the pilot to include AI, so the pilot came first and the strategy caught up.", "strat")]),
 ("I", "Did you have trouble showing the benefit, and did the managers back it?"),
 ("P", [("Showing the benefit was hard because calls to the contact centre go up and down with the billing cycle anyway, so we couldn't say how many the chatbot had stopped.", "roi"),
        ("The director who sponsored it took voluntary redundancy in the restructure, and after that it didn't have a champion at the top.", "sponsor")]),
 ("I", "Don't you think the IT side was the bigger issue?"),
 ("P", [("Not really, though it was a factor.", None),
        ("The chatbot couldn't see anyone's account, because connecting it to the revenues system was a whole separate project.", "integ"),
        ("And the information on the website was out of date in places, so the bot gave out old answers.", "data")]),
 ("I", "Were there legal or risk hurdles?"),
 ("P", [("Our information governance board had to approve the privacy notice and the retention rules, and that took three months.", "legal")]),
 ("I", "Who owns it now?"),
 ("P", [("Nobody, really.", "owner"),
        ("IT thinks revenues should own it, revenues thinks it's an IT system, and it's been switched off since the summer.", "owner")]),
],
"P07": [
 ("I", "Thanks for joining, Elena. Could you tell me about your role and how AI came into your work?"),
 ("P", [("I'm Innovation Manager at Calderway Freight, so I run our trials of new technology, from telematics to AI.", None)]),
 ("I", "Tell me about the pilot that worked."),
 ("P", [("We piloted an AI tool that suggests delivery routes to depot planners in the morning.", None),
        ("We picked one depot and one measure, miles per drop, and agreed that before anything else.", "small"),
        ("We'd been recording miles per drop for years, so we had a clean baseline to compare against.", "small")]),
 ("I", "How did you judge whether it had worked?"),
 ("P", [("Miles per drop at the pilot depot fell by about seven per cent against the same months the year before, and the finance team agreed the method in advance.", None),
        ("So nobody argued about the number.", None)]),
 ("I", "Has it always gone that smoothly?"),
 ("P", [("No, our earlier pilots were a different story.", None),
        ("My team used to run pilots and then try to hand them to operations at the end, and they'd just sit there, because operations never asked for them.", "owner"),
        ("This time the depot manager owned it from the first week, and my team supported her.", "biz"),
        ("That was the biggest single difference.", "biz")]),
 ("I", "What about the data and systems it needed?"),
 ("P", [("The address data from customers was poor, lots of missing postcodes and duplicate sites, and we had to fix that first.", "data")]),
 ("I", "What happened when it came to rolling it out more widely?"),
 ("P", [("It's in eleven of our fourteen depots, and the last three go live in March.", None)]),
],
"P08": [
 ("I", "Thanks Rob. Could you tell me about your role and how AI came into your work?"),
 ("P", [("I'm operations manager at Sugarloft Confectioners, we've got six shops and a small warehouse.", None),
        ("I do the ordering, the rotas and whatever else needs doing.", None)]),
 ("I", "Tell me about the AI pilot."),
 ("P", [("We tried a forecasting tool that suggests how much of each line to order for each shop.", None),
        ("We started with two shops and only the fresh fudge, because that's what goes out of date and costs us money.", "small")]),
 ("I", "How did it go?"),
 ("P", [("Waste on fudge went down, I'm fairly sure of that.", None),
        ("But we didn't write down the waste figures properly before, they were on scraps of paper in each shop, so I can't prove how much.", "base"),
        ("And the owner asked me what it was worth a year and I genuinely couldn't tell him.", "roi")]),
 ("I", "What about the data?"),
 ("P", [("All our sales were in the till system but the stock counts were in my spreadsheet, and they never quite lined up.", "data")]),
 ("I", "How did the shop staff respond to it?"),
 ("P", [("One of the shop managers thought it was the first step to getting rid of her job.", "jobs"),
        ("She kept overriding the order with her own numbers, so for her shop we were running two systems at once.", "trust")]),
 ("I", "What happened when it came to rolling it out more widely?"),
 ("P", [("We use it for fudge in all six shops now, but not for anything else yet.", None)]),
],
}

# ---------------------------------------------------------------------------
# The second coder (a chat assistant). Its own names for the codes.
# ---------------------------------------------------------------------------
ASSISTANT_NAMES = {
    "roi": ("Measuring value", "ROI / benefits unclear"),
    "base": ("Measuring value", "No baseline measurement"),
    "strat": ("Strategy", "Strategy came later"),
    "owner": ("Ownership", "Lack of ownership post-pilot"),
    "sponsor": ("Ownership", "Loss of executive sponsor"),
    "budget": ("Funding", "Budget and funding timing"),
    "data": ("Data", "Data quality and access"),
    "integ": ("Technology", "Integration with legacy systems"),
    "trust": ("People", "Low trust / over-checking"),
    "skills": ("People", "Skills gap"),
    "jobs": ("People", "Job security fears"),
    "legal": ("Governance", "Legal & compliance delays"),
    "dp": ("Governance", "GDPR and confidentiality"),
    "small": ("Success factors", "Start small with a clear metric"),
    "biz": ("Success factors", "Business ownership"),
}

# Codes the assistant tends to reach for instead (a plausible confusion).
CONFUSIONS = {"trust": "skills", "base": "roi", "budget": "sponsor", "integ": "data", "legal": "dp",
              "owner": "sponsor", "small": "biz", "roi": "base", "jobs": "trust"}

# Hand-written paraphrases for a few excerpts (participant, first words).
PARAPHRASES = {
    ("P02", "Everyone could see"): "Everyone could see it was quicker, but it was very hard to turn that into a number the board would accept.",
    ("P03", "Two of the team"): "Two people in the team asked me directly if it would replace them.",
    ("P06", "IT thinks revenues"): "IT thought revenues should own it and revenues saw it as an IT system, so it was switched off in the summer.",
    ("P07", "My team used to run"): "Earlier pilots were handed to operations at the end and then just sat there because operations never asked for them.",
    ("P01", "There were also real"): "Claim files are full of personal details so the data protection team insisted on a full DPIA first.",
}

# Quotes the assistant attributed to people who never said them.
FABRICATED = [
    ("P01", "Ownership", "Lack of ownership post-pilot",
     "Honestly, the innovation team saw it as their baby and wouldn't let claims anywhere near it."),
    ("P03", "Measuring value", "ROI / benefits unclear",
     "Our auditors told us the savings figure was basically made up."),
    ("P07", "Data", "Data quality and access",
     "We spent the first three months of the pilot just cleaning the telematics feed."),
]

# Extra codings the assistant adds where the researcher coded nothing.
EXTRAS = [
    ("P01", "And agree up front who in claims", "biz"),
    ("P02", "Get the data sorted", "data"),
    ("P03", "Only that finance people want evidence", "base"),
    ("P07", "Miles per drop at the pilot depot", "roi"),
    ("P01", "Measure first, definitely.", "base"),
    ("P04", "Handling time dropped by about a fifth", "small"),
    ("P06", "It was one of them.", "budget"),
    ("P05", "That's the problem, we couldn't really.", "roi"),
]

FILLERS = ["Honestly, ", "really ", "basically", "sort of ", "just ", "actually "]
CONTRACTIONS = [("didn't", "did not"), ("couldn't", "could not"), ("wasn't", "was not"), ("weren't", "were not"),
                ("it's", "it is"), ("we'd", "we had"), ("we'll", "we will"), ("can't", "cannot"), ("don't", "do not"),
                ("that's", "that is"), ("there's", "there is"), ("I'm", "I am")]


def tidy(rng, text):
    """Make a near-verbatim copy: the kind of light tidying an assistant does."""
    out = text
    for f in FILLERS:
        if f.strip() and f in out and rng.random() < 0.8:
            out = out.replace(f, "", 1)
    for a, b in CONTRACTIONS:
        if a in out and rng.random() < 0.7:
            out = out.replace(a, b, 1)
    out = out.replace("  ", " ").strip()
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    if out == text:  # make sure something changed
        out = out.rstrip(".?!") + "."
        if out == text:
            out = out[:-1]
    return out


# ---------------------------------------------------------------------------
# Turn the scripts into utterances with times
# ---------------------------------------------------------------------------

def build_turns(rng, person):
    turns = []
    t = rng.uniform(2.0, 6.0)
    for who, content in SCRIPTS[person["pid"]]:
        if who == "I":
            text = content
            sents = [(content, None)]
            speaker = INTERVIEWER
        else:
            sents = content
            text = " ".join(s for s, _ in sents)
            speaker = person["name"]
        words = len(text.split())
        dur = words / rng.uniform(2.3, 2.9) + rng.uniform(0.4, 1.6)
        turns.append(dict(speaker=speaker, start=t, end=t + dur, text=text, sents=sents, who=who))
        t += dur + rng.uniform(0.5, 2.2)
    return turns


def ts(sec, comma=False, hours=True):
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    whole = int(s)
    ms = int(round((s - whole) * 1000))
    if ms == 1000:
        whole, ms = whole + 1, 0
    sep = "," if comma else "."
    return f"{h:02d}:{m:02d}:{whole:02d}{sep}{ms:03d}"


def short_ts(sec):
    m = int(sec // 60)
    s = int(sec % 60)
    if m >= 60:
        return f"{m // 60}:{m % 60:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def chunks(text, rng, size_lo, size_hi, sentence_breaks=True):
    """Split a turn into caption-sized pieces, as transcription tools do."""
    words = text.split()
    out, cur = [], []
    limit = rng.randint(size_lo, size_hi)
    for w in words:
        cur.append(w)
        end_sentence = sentence_breaks and w[-1:] in ".?!" and len(cur) >= 4
        if len(cur) >= limit or end_sentence:
            out.append(" ".join(cur))
            cur = []
            limit = rng.randint(size_lo, size_hi)
    if cur:
        out.append(" ".join(cur))
    return out


def timed_chunks(turn, pieces):
    total = sum(len(p.split()) for p in pieces) or 1
    t = turn["start"]
    span = turn["end"] - turn["start"]
    out = []
    for p in pieces:
        d = span * len(p.split()) / total
        out.append((t, t + d, p))
        t += d
    return out


def write_teams_vtt(rng, person, turns):
    gid = str(uuid.UUID(int=rng.getrandbits(128)))
    lines = ["WEBVTT", ""]
    n = 0
    for i, turn in enumerate(turns):
        for k, (a, b, p) in enumerate(timed_chunks(turn, chunks(turn["text"], rng, 9, 16))):
            lines += [f"{gid}/{14 + i}-{k}", f"{ts(a)} --> {ts(b)}", f"<v {turn['speaker']}>{p}</v>", ""]
            n += 1
    return "\n".join(lines)


def write_zoom_vtt(rng, person, turns):
    lines = ["WEBVTT", ""]
    n = 1
    for turn in turns:
        for a, b, p in timed_chunks(turn, chunks(turn["text"], rng, 7, 12, sentence_breaks=False)):
            lines += [str(n), f"{ts(a)} --> {ts(b)}", f"{turn['speaker']}: {p}", ""]
            n += 1
    return "\n".join(lines)


def wrap42(text):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > 42:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines


def write_srt(rng, person, turns):
    lines = []
    n = 1
    for turn in turns:
        for k, (a, b, p) in enumerate(timed_chunks(turn, chunks(turn["text"], rng, 10, 15))):
            body = f"{turn['speaker']}: {p}" if k == 0 else p
            lines += [str(n), f"{ts(a, comma=True)} --> {ts(b, comma=True)}"] + wrap42(body) + [""]
            n += 1
    return "\r\n".join(lines)


def write_otter(rng, person, turns):
    out = []
    for turn in turns:
        out.append(f"{turn['speaker']}  {short_ts(turn['start'])}")
        out.append(turn["text"])
        out.append("")
    return "\n".join(out)


def write_meet(rng, person, turns):
    out = ["Interview 7 - Transcript", "00:00:00", " "]
    next_mark = 300
    for turn in turns:
        while turn["start"] >= next_mark:
            out += [ts(next_mark)[:8], " "]
            next_mark += 300
        out.append(f"{turn['speaker']}: {turn['text']}")
    out.append("")
    out.append("Meeting ended after " + ts(turns[-1]["end"])[:8])
    return "\n".join(out)


def write_typed(rng, person, turns):
    """A typed-up transcript: BOM, Windows line endings, labels typed three
    different ways, a wrapped line with no label, timestamps on some turns,
    header lines and noise markers."""
    out = ["Fenwright interview - typed up from recording",
           "Interview 5     Date: 14/10/2026",
           "Present: Interviewer (SE), Aisha Karim (practice manager)",
           ""]
    plabels = ["Aisha", "AISHA KARIM", "Aisha", "Aisha Karim", "Aisha", "AISHA KARIM", "Aisha"]
    ilabels = ["Interviewer", "Int", "Interviewer", "Interviewer", "Int", "Interviewer", "Interviewer"]
    pi = ii = 0
    for k, turn in enumerate(turns):
        stamp = f"({ts(turn['start'])[:8]}) " if k % 3 == 0 else ""
        if turn["who"] == "I":
            out.append(f"{stamp}{ilabels[ii % len(ilabels)]}: {turn['text']}")
            ii += 1
        else:
            label = plabels[pi % len(plabels)]
            pi += 1
            sents = [s for s, _ in turn["sents"]]
            if len(sents) >= 2 and pi == 1:
                # wrapped onto a second line without a label
                out.append(f"{stamp}{label}: {sents[0]}")
                out.append(" ".join(sents[1:]))
            else:
                out.append(f"{stamp}{label}: {turn['text']}")
        out.append("")
        if k == 6:
            out.append("[crosstalk]")
            out.append("")
    out.append("END OF RECORDING")
    return "﻿" + "\r\n".join(out)


def write_markdown(rng, person, turns):
    first = {INTERVIEWER: "Sam", person["name"]: person["name"].split()[0]}
    out = [f"# Interview 8: {person['name']}, {person['role']}", "",
           f"_Notes typed during the call on {person['date']}, checked against the recording._", ""]
    for turn in turns:
        out.append(f"**{first[turn['speaker']]}:** {turn['text']}")
        out.append("")
    return "\n".join(out)


def docx_bytes(paragraphs):
    body = []
    for p in paragraphs:
        runs = []
        for i, part in enumerate(p.split("\n")):
            if i:
                runs.append("<w:r><w:br/></w:r>")
            runs.append(f'<w:r><w:t xml:space="preserve">{escape(part)}</w:t></w:r>')
        body.append("<w:p>" + "".join(runs) + "</w:p>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + "<w:sectPr/></w:body></w:document>")
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("[Content_Types].xml", ct), ("_rels/.rels", rels), ("word/document.xml", doc)):
            info = zipfile.ZipInfo(name, date_time=(2026, 10, 13, 10, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return buf.getvalue()


def write_teams_docx(rng, person, turns):
    secs = int(turns[-1]["end"])
    paras = ["Interview 4 Marcus Feld - Transcript", "13 October 2026, 10:02AM", f"{secs // 60}m {secs % 60}s",
             f"{INTERVIEWER} started transcription"]
    for turn in turns:
        paras.append(f"{turn['speaker']}   {short_ts(turn['start'])}\n{turn['text']}")
    paras.append(f"{INTERVIEWER} stopped transcription")
    return docx_bytes(paras)


WRITERS = {"teams-vtt": write_teams_vtt, "zoom-vtt": write_zoom_vtt, "otter": write_otter,
           "teams-docx": write_teams_docx, "typed": write_typed, "srt": write_srt,
           "meet": write_meet, "markdown": write_markdown}


def csv_text(rows, bom=False):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    return ("﻿" if bom else "") + buf.getvalue()


def excerpts(person):
    """The researcher's coding: runs of consecutive sentences with one code."""
    out = []
    for who, content in SCRIPTS[person["pid"]]:
        if who != "P":
            continue
        run, code = [], None
        for sent, c in content + [("", None)]:
            if c != code and run:
                out.append((code, " ".join(run)))
                run = []
            code = c
            if c:
                run.append(sent)
    return out


def main():
    rng = random.Random(SEED)
    tdir = os.path.join(SAMPLE, "transcripts")
    os.makedirs(tdir, exist_ok=True)
    os.makedirs(TEMPLATES, exist_ok=True)

    for person in PEOPLE:
        turns = build_turns(rng, person)
        data = WRITERS[person["fmt"]](rng, person, turns)
        mode = "wb" if isinstance(data, bytes) else "w"
        kw = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": ""}
        with open(os.path.join(tdir, person["file"]), mode, **kw) as fh:
            fh.write(data)

    # Codebook
    rows = [["Theme", "Code", "Definition", "Include when", "Exclude when", "Keywords", "Colour"]]
    for theme, code, d, inc, exc, kw in CODEBOOK:
        rows.append([theme, code, d, inc, exc, kw, THEME_COLOURS[theme]])
    with open(os.path.join(SAMPLE, "codebook.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text(rows))

    # Participants
    rows = [["Participant", "Role", "Sector", "Organisation size", "Pilot outcome", "Interview date"]]
    for p in PEOPLE:
        d = p["date"].split("-")
        rows.append([p["name"], p["role"], p["sector"], p["size"], p["outcome"], f"{d[2]}/{d[1]}/{d[0]}"])
    with open(os.path.join(SAMPLE, "participants.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text(rows))

    # The researcher's own coding
    rows = [["Transcript", "Code", "Quote", "Memo"]]
    for p in PEOPLE:
        for code, quote in excerpts(p):
            rows.append([p["file"], SHORT[code], quote, ""])
    rows[3][3] = "Steering group wanted pounds, not minutes."
    with open(os.path.join(SAMPLE, "my-coding.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text(rows))

    # The assistant's coding
    arng = random.Random(SEED + 1)
    rows = [["Participant", "Theme", "Code", "Supporting quote"]]
    for idx, p in enumerate(PEOPLE):
        ref = p["name"] if idx % 3 else f"Interview {idx + 1}"
        for code, quote in excerpts(p):
            if arng.random() < 0.3:
                continue  # missed
            use = code
            if code in CONFUSIONS and arng.random() < 0.4:
                use = CONFUSIONS[code]
            theme, name = ASSISTANT_NAMES[use]
            para = next((v for (pid, start), v in PARAPHRASES.items() if pid == p["pid"] and quote.startswith(start)), None)
            r = arng.random()
            if para:
                text = para
            elif r < 0.62:
                text = quote
            else:
                text = tidy(arng, quote)
            rows.append([ref, theme, name, text])
        for fpid, theme, name, text in FABRICATED:
            if fpid == p["pid"]:
                rows.insert(len(rows) - 1 if len(rows) > 2 else len(rows), [ref, theme, name, text])
        for pid, start, code in EXTRAS:
            if pid != p["pid"]:
                continue
            for who, content in SCRIPTS[pid]:
                if who == "P":
                    for sent, _ in content:
                        if sent.startswith(start):
                            theme, name = ASSISTANT_NAMES[code]
                            rows.append([ref, theme, name, sent])
    with open(os.path.join(SAMPLE, "assistant-coding.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text(rows, bom=True))

    # Templates
    with open(os.path.join(TEMPLATES, "codebook-template.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text([["Theme", "Code", "Definition", "Include when", "Exclude when", "Keywords", "Colour"],
                           ["Barriers", "Example code", "What this code captures, in one sentence.",
                            "Passages that clearly show it", "Near misses that belong elsewhere",
                            "word; another word; a phrase", "yellow"]]))
    with open(os.path.join(TEMPLATES, "coding-template.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text([["Transcript", "Code", "Quote", "Memo"],
                           ["interview-01.vtt", "Example code", "The words exactly as they appear in the transcript.", "Optional note"]]))
    with open(os.path.join(TEMPLATES, "participants-template.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(csv_text([["Participant", "Role", "Sector", "Organisation size", "Pilot outcome", "Interview date"],
                           ["Name as it appears in the transcript, or P01", "", "", "", "", "dd/mm/yyyy"]]))
    with open(os.path.join(TEMPLATES, "interview-guide-template.txt"), "w", encoding="utf-8", newline="") as fh:
        fh.write("Interview guide for my study\n\n"
                 "1. Could you tell me about your role?\n"
                 "2. What happened when you first tried it?\n"
                 "   Prompt: indented lines like this one are follow-up prompts and are ignored.\n"
                 "3. Is there anything else you would like to add?\n")
    with open(os.path.join(TEMPLATES, "transcript-template.txt"), "w", encoding="utf-8", newline="") as fh:
        fh.write("Interviewer: Thanks for joining. Could you start by telling me about your role?\n\n"
                 "Participant name: Each turn starts with the speaker's name and a colon.\n"
                 "A line with no label carries on the turn above it.\n\n"
                 "Interviewer: (00:02:10) A time in brackets is optional.\n")
    print("Wrote", len(PEOPLE), "transcripts, codebook, participants, two codings and templates.")


if __name__ == "__main__":
    main()
