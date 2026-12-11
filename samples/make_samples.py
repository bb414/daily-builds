"""Write Háček's sample input files and the worked sample deck.

Everything here is synthetic: the word lists are ordinary textbook vocabulary,
laid out the way each tool really exports them, and the learner whose three
weeks of drills fill the sample deck is invented.

    python samples/make_samples.py

Step 1 writes the input files below (no randomness involved).
Step 2 imports them with the companion model and replays 24 days of drills by
an invented learner (seeded, so the result is identical on every run), then
saves samples/sample-deck.hacek.json, which the app opens with.

Files written:
  quizlet-czech-lessons.txt   Quizlet export: term TAB definition, one per line
  pleco-hsk1.txt              Pleco flashcard export: //categories, headword[traditional] TAB pinyin with tone numbers TAB definition
  google-translate-saved.csv  Google Translate saved phrases: from-language, to-language, text, translation
  slovicka-excel.csv          A class handout saved from Czech Excel: semicolons, Windows-1250 encoding, messy rows
  notebook-paste.txt          Words typed into a notes app: headings, numbering, mixed separators
  anki-notes-export.txt       Anki "Notes in Plain Text" export with HTML, sound tags, deck and tag columns
  messy-vocab-tracker.csv     A deliberately messy sheet export: BOM, quoted commas and line breaks, reordered and extra columns
  hsk-list.ods                A LibreOffice or Google Sheets workbook: two sheets, Chinese headers, repeated cells and rows
  pleco-flashcards.xml        Pleco's XML flashcard export, with simplified and traditional headwords and categories
"""
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "companion"))

AS_AT = "2026-12-11"

CZECH = [
    ("Lekce 1", [
        ("ahoj", "hi; bye (informal)"), ("dobrý den", "hello; good day"), ("dobrý večer", "good evening"),
        ("na shledanou", "goodbye"), ("děkuji", "thank you"), ("prosím", "please"), ("promiňte", "excuse me; sorry"),
        ("ano", "yes"), ("ne", "no"), ("jak se máte?", "how are you? (formal)"), ("mám se dobře", "I'm fine"),
        ("těší mě", "nice to meet you"), ("jmenuji se", "my name is"),
    ]),
    ("Lekce 2", [
        ("jeden", "one"), ("dva", "two"), ("tři", "three"), ("čtyři", "four"), ("pět", "five"), ("šest", "six"),
        ("sedm", "seven"), ("osm", "eight"), ("devět", "nine"), ("deset", "ten"), ("dvacet", "twenty"), ("sto", "hundred"),
    ]),
    ("Lekce 3", [
        ("pondělí", "Monday"), ("úterý", "Tuesday"), ("středa", "Wednesday"), ("čtvrtek", "Thursday"),
        ("sobota", "Saturday"), ("neděle", "Sunday"), ("dnes", "today"), ("zítra", "tomorrow"), ("včera", "yesterday"),
        ("týden", "week"), ("měsíc", "month"), ("rok", "year"), ("ráno", "morning"), ("večer", "evening"),
    ]),
    ("Lekce 4", [
        ("chléb", "bread"), ("voda", "water"), ("pivo", "beer"), ("káva", "coffee"), ("čaj", "tea"), ("mléko", "milk"),
        ("maso", "meat"), ("ryba", "fish"), ("sýr", "cheese"), ("jablko", "apple"), ("polévka", "soup"),
        ("knedlík", "dumpling"), ("snídaně", "breakfast"), ("oběd", "lunch"), ("večeře", "dinner"), ("účet", "bill"),
        ("hospoda", "pub"),
    ]),
    ("Lekce 5", [
        ("nádraží", "railway station"), ("vlak", "train"), ("jízdenka", "ticket"), ("letiště", "airport"),
        ("řeka", "river"), ("most", "bridge"), ("náměstí", "square"), ("ulice", "street"), ("hrad", "castle"),
        ("kostel", "church"), ("obchod", "shop"), ("lékárna", "pharmacy"), ("nemocnice", "hospital"),
        ("vlevo", "on the left"), ("vpravo", "on the right"), ("rovně", "straight on"), ("daleko", "far"), ("blízko", "near"),
    ]),
    ("Lekce 6", [
        ("přítel", "friend (male); boyfriend"), ("přítelkyně", "friend (female); girlfriend"), ("rodina", "family"),
        ("bratr", "brother"), ("sestra", "sister"), ("muž", "man"), ("žena", "woman"), ("dítě", "child"),
        ("krásný", "beautiful"), ("velký", "big"), ("malý", "small"), ("dobrý", "good"), ("špatný", "bad"),
        ("mluvit", "to speak"), ("rozumět", "to understand"), ("psát", "to write"), ("číst", "to read"),
        ("jíst", "to eat"), ("pít", "to drink"), ("jít", "to go (on foot)"), ("jet", "to go (by vehicle)"),
        ("kůň", "horse"), ("dům", "house"), ("stůl", "table"), ("růže", "rose"), ("kůže", "skin"), ("být", "to be"),
        ("ruka", "hand; arm"),
    ]),
]

# Pleco: (headword, traditional or None, pinyin with tone numbers, definition, category)
MANDARIN = [
    ("HSK 1/Greetings", [
        ("你好", None, "ni3 hao3", "hello"), ("谢谢", "謝謝", "xie4 xie5", "thank you"),
        ("不客气", "不客氣", "bu4 ke4 qi5", "you're welcome"), ("对不起", "對不起", "dui4 bu5 qi3", "sorry"),
        ("没关系", "沒關係", "mei2 guan1 xi5", "it doesn't matter; never mind"), ("再见", "再見", "zai4 jian4", "goodbye"),
        ("请", "請", "qing3", "please; to invite"),
    ]),
    ("HSK 1/People", [
        ("朋友", None, "peng2 you5", "friend"), ("学生", "學生", "xue2 sheng5", "student"), ("老师", "老師", "lao3 shi1", "teacher"),
        ("医生", "醫生", "yi1 sheng1", "doctor"), ("我们", "我們", "wo3 men5", "we; us"), ("名字", None, "ming2 zi5", "name"),
        ("家", None, "jia1", "home; family"),
    ]),
    ("HSK 1/Things", [
        ("水", None, "shui3", "water"), ("茶", None, "cha2", "tea"), ("米饭", "米飯", "mi3 fan4", "cooked rice"),
        ("苹果", "蘋果", "ping2 guo3", "apple"), ("水果", None, "shui3 guo3", "fruit"), ("杯子", None, "bei1 zi5", "cup; glass"),
        ("桌子", None, "zhuo1 zi5", "table; desk"), ("椅子", None, "yi3 zi5", "chair"), ("衣服", None, "yi1 fu5", "clothes"),
        ("电影", "電影", "dian4 ying3", "film; movie"), ("电脑", "電腦", "dian4 nao3", "computer"), ("钱", "錢", "qian2", "money"),
        ("猫", "貓", "mao1", "cat"), ("狗", None, "gou3", "dog"), ("飞机", "飛機", "fei1 ji1", "aeroplane"),
        ("出租车", "出租車", "chu1 zu1 che1", "taxi"),
    ]),
    ("HSK 1/Verbs and words", [
        ("喜欢", "喜歡", "xi3 huan5", "to like"), ("认识", "認識", "ren4 shi5", "to know (a person); to recognise"),
        ("吃", None, "chi1", "to eat"), ("喝", None, "he1", "to drink"), ("去", None, "qu4", "to go"), ("来", "來", "lai2", "to come"),
        ("看", None, "kan4", "to look; to watch; to read"), ("听", "聽", "ting1", "to listen"), ("说", "說", "shuo1", "to speak; to say"),
        ("写", "寫", "xie3", "to write"), ("买", "買", "mai3", "to buy"), ("想", None, "xiang3", "to want; to think"),
        ("很", None, "hen3", "very"), ("不", None, "bu4", "not; no"), ("一点儿", "一點兒", "yi1 dian3 r5", "a little"),
        ("哪儿", "哪兒", "na3 r5", "where"), ("什么", "什麼", "shen2 me5", "what"), ("今天", None, "jin1 tian1", "today"),
        ("明天", None, "ming2 tian1", "tomorrow"), ("现在", "現在", "xian4 zai4", "now"), ("下雨", None, "xia4 yu3", "to rain"),
        ("天气", "天氣", "tian1 qi4", "weather"), ("漂亮", None, "piao4 liang5", "pretty; beautiful"),
        ("高兴", "高興", "gao1 xing4", "happy; glad"), ("中国", "中國", "Zhong1 guo2", "China"), ("北京", None, "Bei3 jing1", "Beijing"),
    ]),
]

SLOVAK = [
    ("thank you", "ďakujem"), ("please", "prosím"), ("good morning", "dobré ráno"), ("hello; good day", "dobrý deň"),
    ("goodbye", "dovidenia"), ("yes", "áno"), ("no", "nie"), ("excuse me", "prepáčte"),
    ("how much does it cost?", "koľko to stojí?"), ("where is the station?", "kde je stanica?"),
    ("the bill, please", "účet, prosím"), ("a beer, please", "pivo, prosím"), ("I don't understand", "nerozumiem"),
    ("meat", "mäso"), ("bread", "chlieb"), ("five", "päť"), ("nine", "deväť"), ("horse", "kôň"), ("my", "môj"),
    ("Sunday", "nedeľa"), ("Thursday", "štvrtok"), ("tomorrow", "zajtra"), ("beautiful", "krásny"),
    ("friend", "priateľ"), ("ticket", "lístok"), ("breakfast", "raňajky"), ("dinner", "večera"),
    ("to speak", "hovoriť"), ("nice to meet you", "teší ma"),
]

EXCEL_ROWS = [
    ("Česky", "Anglicky", "Lekce", "Poznámka"),
    ("dekuji", "thank you", "1", ""),
    ("prosím", "you're welcome", "1", ""),
    ("uvidíme se", "see you", "1", ""),
    ("dobrou noc", "good night", "1", ""),
    ("čas", "time", "3", ""),
    ("hodina", "hour; lesson", "3", "also a school lesson"),
    ("příští", "next", "3", ""),
    ("Friday", "pátek", "3", ""),
    ("mäso", "meat", "4", "slovensky"),
    ("rohlík", "bread roll", "4", ""),
    ("brambory", "potatoes", "4", "pl."),
    ("zmrzlina", "ice cream", "4", ""),
    ("cukr", "sugar", "4", ""),
    ("pivo", "beer", "4", ""),
    ("", "", "", ""),
    ("nádraží", "", "5", ""),
    ("dveře", "door", "5", "pomn."),
    ("řidič", "driver", "5", ""),
    ("přijet", "to arrive (by vehicle)", "5", "pf."),
    ("tramvaj", "tram", "5", ""),
    ("byt", "flat; apartment", "6", ""),
    ("hezký / pěkný", "nice; pretty", "6", ""),
    ("stůl (m.)", "table", "6", ""),
    ("kočka", "cat", "6", ""),
    ("pes", "dog", "6", ""),
    ("šťastný", "happy", "6", ""),
    ("ještě", "still; yet", "6", ""),
    ("ďábel", "devil", "6", ""),
    ("nůž", "knife", "7", ""),
]

NOTEBOOK = """LEKCE 7 - v restauraci
1. jídelní lístek - menu
2. číšník = waiter
3. objednat si (pf.) - to order
4. Zaplatím. - I'll pay
5. Na zdraví! - cheers!
6. dezert -> dessert
7. vidlička – fork
8. lžíce: spoon
9. sklenice - glass
- talíř - plate
* hořký - bitter
* sladký - sweet
spicy - pálivý
slaný - salty
kyselý sour
## Slovensky
raňajky - breakfast
čučoriedka - blueberry
"""

ANKI = """#separator:tab
#html:true
#notetype column:1
#deck column:2
#tags column:5
Basic (and reversed card)\tCzech::Slovesa\t<b>dělat / udělat</b>\tto do; to make\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tkupovat / koupit\tto buy\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tvidět / uvidět [sound:videt.mp3]\tto see\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tčekat / počkat\tto wait\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tučit se / naučit se\tto learn<br><i>učit = to teach</i>\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tzapomenout\tto forget&nbsp;(pf.)\tverbs
Basic (and reversed card)\tCzech::Slovesa\tvracet se / vrátit se\tto come back; to return\tverbs aspect
Basic (and reversed card)\tCzech::Slovesa\tbydlet\tto live (somewhere)\tverbs
Basic (and reversed card)\tCzech::Slovesa\tpracovat\tto work\tverbs
Basic (and reversed card)\tCzech::Slovesa\tpotřebovat\tto need\tverbs
Basic (and reversed card)\tCzech::Slovesa\tzačít\t\tverbs
"""

MESSY = [
    ["Date added", "Meaning", "Word", "Pinyin", "Starred", "Notes", "Lesson"],
    ["11/12/2026", "to rain", "下雨", "xia4yu3", "yes", "", "HSK 1"],
    ["11/12/2026", "\"to like, to be fond of\"", "喜欢", "xǐhuan", "", "", "HSK 1"],
    ["", "", "", "", "", "", ""],
    ["2026-12-04", "happy", "šťastný", "", "", "\"formal\nalso: lucky\"", "Lekce 6"],
    ["2026-12-04", "  river ", "řeka ", "", "yes", "", "Lekce 5"],
    ["04/12/2026", "teacher", "老师", "lao3 shi1", "", "same as in Pleco", "HSK 1"],
    ["04/12/2026", "", "", "", "", "", ""],
    ["04/12/2026", "the bill", "", "", "", "word missing", "Lekce 4"],
    ["05/12/2026", "\"one, two, three\"", "\"jedna, dva, tři\"", "", "", "counting", "Lekce 2"],
    ["05/12/2026", "bicycle", "kolo", "", "", "", "Lekce 5"],
    ["05/12/2026", "bicycle", "kolo", "", "", "", "Lekce 5"],
    [",,,,,,"],
]


ODS_SHEETS = [
    ("HSK 2", [["生词", "拼音", "意思"], ["旅游", "lǚyóu", "to travel"], ["火车站", "huo3che1zhan4", "railway station"],
               ["机场", "jīchǎng", "airport"], ["房间", "fáng jiān", "room"], ["", "", ""], ["咖啡", "kāfēi", "coffee"]]),
    ("Slovenčina", [["slovo", "význam", "poznámka"], ["vlak", "train", "m."], ["stanica", "station", ""], ["lístok", "ticket", ""],
                    ["rýchlik", "express train", "m."]]),
]

PLECO_XML_CARDS = [
    ("学习", "學習", "xue2xi2", "to study; to learn", "HSK 2/Verbs"),
    ("考试", "考試", "kao3shi4", "exam; to take an exam", "HSK 2/Verbs"),
    ("问题", "問題", "wen4ti2", "question; problem", "HSK 2/Nouns"),
    ("意思", None, "yi4si5", "meaning", "HSK 2/Nouns"),
    ("", None, "kong4", "", "HSK 2/Nouns"),
]


def ods_bytes():
    """A minimal OpenDocument spreadsheet, laid out the way LibreOffice writes one."""
    import io
    import zipfile
    from xml.sax.saxutils import escape, quoteattr

    def cell(v):
        if not v:
            return '<table:table-cell/>'
        return '<table:table-cell office:value-type="string" calcext:value-type="string"><text:p>' + escape(v) + '</text:p></table:table-cell>'
    tables = []
    for name, rows in ODS_SHEETS:
        body = ['<table:table-column table:number-columns-repeated="3"/>']
        for r in rows:
            body.append('<table:table-row>' + ''.join(cell(v) for v in r) + '<table:table-cell table:number-columns-repeated="1021"/></table:table-row>')
        body.append('<table:table-row table:number-rows-repeated="1048570"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>')
        tables.append('<table:table table:name=' + quoteattr(name) + '>' + ''.join(body) + '</table:table>')
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
               'xmlns:calcext="urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0" office:version="1.3">'
               '<office:body><office:spreadsheet>' + ''.join(tables) + '</office:spreadsheet></office:body></office:document-content>')
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
                '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        info = zipfile.ZipInfo('mimetype', date_time=(2026, 12, 1, 0, 0, 0))
        z.writestr(info, 'application/vnd.oasis.opendocument.spreadsheet', compress_type=zipfile.ZIP_STORED)
        for n, data in (('content.xml', content), ('META-INF/manifest.xml', manifest)):
            z.writestr(zipfile.ZipInfo(n, date_time=(2026, 12, 1, 0, 0, 0)), data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def pleco_xml():
    from xml.sax.saxutils import escape, quoteattr
    cards = []
    for sc, tc, pron, defn, cat in PLECO_XML_CARDS:
        heads = (f'<headword charset="sc">{escape(sc)}</headword>' if sc else '') + (f'<headword charset="tc">{escape(tc or sc)}</headword>' if sc else '')
        cards.append(f'<card language="chinese"><entry>{heads}<pron type="hypy" tones="numbers">{pron}</pron><defn>{escape(defn)}</defn></entry>'
                     f'<dictref dictid="PACE" entryid="1"/><catassign category={quoteattr(cat)}/></card>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<plecoflash formatversion="2" creator="Pleco User" generator="Pleco 2.0" platform="iOS" created="1764547200">\n'
            '<categories><category name="HSK 2"/><category name="HSK 2/Verbs"/><category name="HSK 2/Nouns"/></categories>\n<cards>\n'
            + '\n'.join(cards) + '\n</cards>\n</plecoflash>\n')


def write_inputs():
    out = {}
    out["hsk-list.ods"] = ods_bytes()
    out["pleco-flashcards.xml"] = pleco_xml().encode("utf-8")
    lines = []
    for _, words in CZECH:
        for term, meaning in words:
            lines.append(f"{term}\t{meaning}")
    out["quizlet-czech-lessons.txt"] = ("\n".join(lines) + "\n").encode("utf-8")

    lines = []
    for cat, words in MANDARIN:
        lines.append("//" + cat)
        for head, trad, pin, definition in words:
            hw = f"{head}[{trad}]" if trad else head
            lines.append(f"{hw}\t{pin.replace(' ', '')}\t{definition}")
    out["pleco-hsk1.txt"] = ("\n".join(lines) + "\n").encode("utf-8")

    def q(s):
        return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n') else s
    lines = [",".join(["English", "Slovak", q(en), q(sk)]) for en, sk in SLOVAK]
    lines.append(",".join(["Slovak", "English", q("ďakujem pekne"), q("thank you very much")]))
    lines.append(",".join(["English", "Czech", q("railway station"), q("nádraží")]))
    out["google-translate-saved.csv"] = ("\r\n".join(lines) + "\r\n").encode("utf-8")

    def qs(s):
        return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ';"\n') else s
    lines = [";".join(qs(c) for c in row) for row in EXCEL_ROWS]
    out["slovicka-excel.csv"] = ("\r\n".join(lines) + "\r\n").encode("cp1250")

    out["notebook-paste.txt"] = NOTEBOOK.encode("utf-8")
    out["anki-notes-export.txt"] = ANKI.encode("utf-8")

    rows = []
    for row in MESSY:
        rows.append(",".join(row))
    out["messy-vocab-tracker.csv"] = ("﻿" + "\r\n".join(rows) + "\r\n").encode("utf-8")

    for name, data in out.items():
        (HERE / name).write_bytes(data)
    return list(out)


# ---------------------------------------------------------------- the invented learner

# How often the invented learner drops or confuses each mark when they otherwise know the word.
SLIP = {"ř": 0.30, "ů": 0.20, "ě": 0.16, "č": 0.06, "š": 0.05, "ž": 0.07, "í": 0.10, "ý": 0.10, "á": 0.06,
        "é": 0.08, "ú": 0.08, "ň": 0.10, "ť": 0.12, "ď": 0.12, "ó": 0.05, "ä": 0.25, "ô": 0.20, "ľ": 0.18}
SWAP = {"ů": "ú", "ú": "ů", "ě": "é", "ý": "í"}
BASE = {"ř": "r", "ů": "u", "ě": "e", "č": "c", "š": "s", "ž": "z", "í": "i", "ý": "y", "á": "a", "é": "e",
        "ú": "u", "ň": "n", "ť": "t", "ď": "d", "ó": "o", "ä": "a", "ô": "o", "ľ": "l"}


def learner_answer(rng, card, direction, knows):
    from hacek import model as M
    if direction == "recall":
        if knows:
            return M.meaning_alts(card["meaning"])[0]
        return rng.choice(["", "no idea", "to see", "table", "week", "good"])
    if not knows:
        return rng.choice(["", "nevim", "ne"]) if card["lang"] != "zh" else rng.choice(["", "bu4", "hao3"])
    if card["lang"] == "zh":
        p = M.parse_pinyin(card["reading"])
        out = []
        for s in p["syllables"]:
            tone = s["tone"] or 5
            if tone in (2, 3) and rng.random() < 0.22:
                tone = 5 - tone
            elif tone == 4 and rng.random() < 0.06:
                tone = 1
            elif tone != 5 and rng.random() < 0.04:
                tone = 0
            out.append(s["base"] + (str(tone) if tone not in (0, 5) else ""))
        return " ".join(out)
    word = M.term_alts(card["term"])[0]
    chars = []
    for ch in word:
        lo = ch.lower()
        if lo in SLIP and rng.random() < SLIP[lo]:
            chars.append(SWAP[lo] if lo in SWAP and rng.random() < 0.45 else BASE[lo])
        elif lo == "y" and rng.random() < 0.03:
            chars.append("i")
        else:
            chars.append(ch)
    return "".join(chars)


def write_deck():
    from hacek import model as M
    rng = random.Random(20261211)
    start = M.add_days(AS_AT, -24)
    project = M.empty_project(start)
    order = ["quizlet-czech-lessons.txt", "pleco-hsk1.txt", "google-translate-saved.csv", "slovicka-excel.csv",
             "notebook-paste.txt", "anki-notes-export.txt"]
    first_day = {"quizlet-czech-lessons.txt": 0, "pleco-hsk1.txt": 0, "google-translate-saved.csv": 6,
                 "slovicka-excel.csv": 10, "notebook-paste.txt": 15, "anki-notes-export.txt": 19}
    # The learner keeps new words to 8 a day and skips a few days.
    project["settings"]["newPerDay"] = 8
    for day in range(24):
        today = M.add_days(start, day)
        for name in order:
            if first_day[name] == day:
                data = (HERE / name).read_bytes()
                dec = M.decode_bytes(data)
                M.import_text(project, name, dec["text"], {"today": today, "encoding": dec["encoding"]})
        if day in (5, 12, 13, 20):
            continue
        queue = M.build_queue(project, today)
        pending = list(queue)
        shown = {}
        while pending:
            item = pending.pop(0)
            key = item["id"] + item["dir"]
            shown[key] = shown.get(key, 0) + 1
            card = next(c for c in project["cards"] if c["id"] == item["id"])
            st = M.get_state(project, item["id"], item["dir"])
            r = M.retrievability(st, today) if st else None
            p_know = 0.55 if r is None else 0.25 + 0.7 * r
            if st and st["st"] in ("learning", "relearning"):
                p_know = 0.8
            if item["dir"] == "produce":
                p_know -= 0.08
            knows = rng.random() < p_know
            typed = learner_answer(rng, card, item["dir"], knows)
            mark = M.mark_answer(project, card, item["dir"], typed)
            if mark["retry"]:
                mark = M.mark_answer(project, card, item["dir"], M.term_alts(card["term"])[0])
            grade = mark["grade"]
            if grade == 3 and rng.random() < 0.08:
                grade = 4
            res = M.grade_item(project, item, grade, today, mark, typed)
            # Like the app: a word comes back later in the session, at most three times.
            if res["requeue"] and shown[key] < 3:
                pending.insert(min(len(pending), 4), item)
    project["settings"]["newPerDay"] = 10
    project["asAt"] = AS_AT  # the sample is "as at" the day after its last drill
    (HERE / "sample-deck.hacek.json").write_text(M.serialise_project(project), encoding="utf-8")
    return project


def main():
    names = write_inputs()
    print("wrote", ", ".join(names))
    if "--inputs-only" in sys.argv:
        return
    project = write_deck()
    print(f"wrote sample-deck.hacek.json: {len(project['cards'])} cards, {len(project['log'])} answers")


if __name__ == "__main__":
    main()
