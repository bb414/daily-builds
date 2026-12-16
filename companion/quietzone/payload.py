"""What goes in the code: links, Wi-Fi, contacts, events, messages and payments,
each written the way phones expect, and read back again. Every builder returns
a Payload. Problems stop the code being made; notes are worth knowing before it
goes to print. Both are lists of {"id", "say"}."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from .browser import SPACE, SPACES, cut, percent_decoded, percent_encoded, to_fixed, trim, units, utf8, web_address
from .encode import TooLong, make_code

KINDS = ("link", "wifi", "contact", "event", "pay", "message", "email", "phone", "text")

# Services that stand between the code and the page. If the service stops, or
# the account lapses, the printed code stops with it.
MIDDLEMEN = set("bit.ly tinyurl.com t.co ow.ly buff.ly is.gd v.gd cutt.ly rebrand.ly rb.gy shorturl.at tiny.cc goo.gl bl.ink "
                "short.io t.ly qrco.de q-r.to qrcodes.pro l.ead.me me-qr.com qr.page flow.page scan.page qrs.ly lnk.bio".split())
TRACKERS = re.compile(
    "utm_[a-z_]+|fbclid|gclid|gbraid|wbraid|dclid|msclkid|yclid|igsh|igshid|mc_cid|mc_eid|_ga|_gl|_hsenc|_hsmi|mkt_tok|vero_id|"
    "twclid|ttclid|li_fat_id|oly_anon_id|oly_enc_id|__s|s_cid|trk|trkInfo|si")
LINKISH = re.compile("(https?|mailto|tel|sms|geo|ftp|intent|market|whatsapp|facetime|webcal):", re.I)
WIDE = "¡-\U0010ffff"
BARE_LINK = re.compile(rf"(www\.)?([a-z0-9{WIDE}](?:[a-z0-9{WIDE}-]*[a-z0-9{WIDE}])?\.)+[a-z{WIDE}]{{2,}}(:[0-9]+)?([/?#][^{SPACE}]*)?", re.I)
SCHEME = re.compile("[a-z][a-z0-9+.-]*:", re.I)
EMAIL = re.compile(rf"[^{SPACE}@]+@[^{SPACE}@]+\.[^{SPACE}@]+")
MONTHS = "January February March April May June July August September October November December".split()


@dataclass
class Payload:
    text: str
    notes: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    rules: dict = field(default_factory=dict)

    def note(self, name, say, **more):
        self.notes.append({"id": name, "say": say, **more})

    def problem(self, name, say):
        self.problems.append({"id": name, "say": say})


@dataclass
class Meaning:
    """What a phone will do with a code: kind, a sentence, and its parts as
    (label, value) pairs."""
    kind: str
    does: str
    lines: list
    notes: list = field(default_factory=list)
    fields: dict | None = None


def tidy_text(s):
    s = "" if s is None else str(s)
    return trim(re.sub("[​‎‏﻿]", "", s).replace(" ", " "))


# ---- links ----

_WRAPPERS = {"safelinks.protection.outlook.com": "url", "www.google.com": "q", "www.google.co.uk": "q", "l.facebook.com": "u",
             "lm.facebook.com": "u", "l.instagram.com": "u", "www.youtube.com": "q"}


def _unwrap_link(u):
    """Links copied out of Outlook, Gmail or Facebook arrive wrapped in another."""
    for host, key in _WRAPPERS.items():
        if u.host != host and not u.host.endswith("." + host):
            continue
        if host.startswith("www.google") and u.path != "/url" or host == "www.youtube.com" and u.path != "/redirect":
            continue
        inner = u.value(key)
        if inner and re.match("https?:", inner, re.I):
            try:
                web_address(inner)
            except ValueError:
                continue
            return inner
    return None


def without_trackers(link):
    m = re.fullmatch(r"([^?#]*)\?([^#]*)(#.*)?", link)
    if not m:
        return link
    keep = [p for p in m[2].split("&") if p and not TRACKERS.fullmatch(percent_decoded(p.split("=")[0]))]
    return m[1] + ("?" + "&".join(keep) if keep else "") + (m[3] or "")


def looks_like_link(s):
    return bool(LINKISH.match(s) if SCHEME.match(s) else BARE_LINK.fullmatch(s))


def _bare_link(s):
    """Takes off quotes and brackets round a link, but not one that belongs to
    it, as in /wiki/Bath_(city)."""
    s = s.lstrip("<\"'(")
    while s.endswith((">", '"', "'")) or s.endswith(")") and s.count(")") > s.count("("):
        s = s[:-1]
    return s


def inspect_link(raw, clean=True):
    """Tidies a link and says what it found. clean drops tracking."""
    s = _bare_link(tidy_text(raw))
    out = Payload(s)
    if not s:
        out.problem("empty", "Type or paste the link.")
        return out
    if SPACES.search(s):
        s = SPACES.sub("%20", re.sub(rf"[\r\n]+[{SPACE}]*", "", s))
        out.note("spaces", "The link had spaces in it. They are closed up where a line had broken and written as %20 elsewhere.")
    out.text = s
    if not SCHEME.match(s) or re.match(r"[a-z0-9.-]+\.[a-z]{2,}:[0-9]", s, re.I):
        if not looks_like_link(s):
            out.notes.clear()
            out.problem("not-link", f"“{cut(tidy_text(raw), 60)}” does not look like a web address. Choose “show some words” above if you want the code to show text.")
            return out
        out.text = s = "https://" + s
        out.note("added-https", "Added https:// so phones open it as a page.")
    try:
        u = web_address(s)
    except ValueError:
        out.problem("not-link", "That address is not complete, so a phone could not open it.")
        return out
    if u.scheme not in ("http", "https"):
        return out
    inner = _unwrap_link(u)
    if inner:
        wrapper, s, u = re.sub(r"^.*\.(?=safelinks)", "", u.host), inner, web_address(inner)
        out.note("unwrapped", f"This was a copy of the link wrapped by {wrapper}. The code goes straight to {u.host}.")
    bare = without_trackers(s)
    if bare != s:
        spare = units(s) - units(bare)
        if clean:
            out.note("trackers-off", f"Left out {spare} characters of tracking, which makes the code simpler.", full=s)
            s = bare
        else:
            out.note("trackers", f"The link carries {spare} characters of tracking.", bare=bare)
    out.text = s
    _known_traps(out, u, u.host.removeprefix("www."))
    return out


def _known_traps(out, u, host):
    if u.scheme == "http":
        out.note("http", "This is an http link. Most sites now use https, and some phones warn people before opening http.")
    if host in MIDDLEMEN:
        out.note("middleman", f"{host} forwards people to the real page. If that service or account stops, every printed copy stops too. Use the full address if you can.")
    if host in ("docs.google.com", "drive.google.com") and re.search("/forms/.*/edit", u.path):
        out.problem("edit-link", "This is the editing link for your Google Form, so people would be asked to sign in or see nothing. In Forms, choose Send, then copy the link that ends in viewform.")
    elif host == "docs.google.com" and re.search("/(document|spreadsheets|presentation)/.*/edit", u.path):
        out.note("edit-view", "This opens the Google file in editing mode. Check that sharing is set to “Anyone with the link”, or people will be asked to sign in.")
    elif re.search(r"(^|\.)forms\.(office|microsoft|cloud\.microsoft)", host) and re.search("design", u.path, re.I):
        out.problem("edit-link", "This is the editing page for your Microsoft Form. In Forms, choose Collect responses and copy that link instead.")
    elif re.search(r"(^|\.)canva\.com\Z", host) and re.search("/design/.*/edit", u.path):
        out.problem("edit-link", "This is the editing link for your Canva design. Choose Share, then a public view link.")
    if re.match(r"(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)", host) or host.endswith(".local"):
        out.problem("private", f"{host} only works on your own network, so nobody else’s phone can open it.")
    if host == "chat.whatsapp.com":
        out.note("group", "Anyone who scans this can ask to join the WhatsApp group, including people who photograph the poster.")


# ---- Wi-Fi ----

def _wifi_escape(s):
    return re.sub(r'([;,":\\])', r"\\\1", s)


def build_wifi(f):
    out = Payload("")
    ssid, password = (re.sub("[\r\n]", "", str(f.get(k) or "")) for k in ("ssid", "password"))
    kind = f.get("security") if f.get("security") in ("nopass", "WEP") else "WPA"
    if not trim(ssid):
        out.problem("empty", "Type the network name, exactly as phones show it.")
    if len(utf8(ssid)) > 32:
        out.problem("ssid-long", "Network names are at most 32 characters, so this is not one a router could use.")
    if ssid != trim(ssid) or password != trim(password):
        out.note("edge-space", "There is a space at the start or end. Wi-Fi treats that as part of the name or password, so take it out unless you meant it.")
    if kind == "WPA" and trim(ssid):
        if not password:
            out.problem("no-pass", "Type the password, or choose “No password” for an open network.")
        elif units(password) < 8:
            out.problem("short-pass", f"Wi-Fi passwords are at least 8 characters. This one is {units(password)}, so something is missing.")
        elif units(password) > 64:
            out.problem("long-pass", "Wi-Fi passwords are at most 63 characters.")
    if password and kind != "nopass":
        out.note("secret", "Anyone who can photograph this code has the password. Use a guest network for a public wall.")
    secret = "" if kind == "nopass" else f"P:{_wifi_escape(password)};"
    out.text = f"WIFI:T:{kind};S:{_wifi_escape(ssid)};{secret}{'H:true;' if f.get('hidden') else ''};"
    return out


# ---- phone numbers ----

def phone_number(raw, country="44"):
    """The number in full, whether it could be a real one, and whether its
    country had to be guessed."""
    code = country or "44"
    s = re.sub("^tel:", "", tidy_text(raw), flags=re.I)
    if not s:
        return "", False, False
    plus = re.match(rf"[{SPACE}]*(\+|00)", s)
    s = re.sub("[^0-9]", "", s.replace("(0)", ""))
    if plus:
        s = s.removeprefix("00")
    elif s.startswith("0"):
        s = code + s.lstrip("0")
    elif s.startswith(code) and len(s) >= len(code) + 9:
        pass  # The country code is there, just without its plus.
    elif len(s) >= 7:
        return "+" + code + s, 8 <= len(code + s) <= 15, True
    else:
        return s, len(s) >= 3, False
    return "+" + s, 8 <= len(s) <= 15, False


def _note_number(out, number, ok, guessed, country):
    """What will really be dialled, so a wrong guess is easy to spot."""
    if not ok or not number.startswith("+"):
        return
    if guessed:
        out.note("country", f"This goes to {number}. There was no country code, so +{country or '44'} was added. If that is wrong, type the number with a + and its own code.")
    else:
        out.note("number", f"This goes to {number}.")


# ---- contacts (vCard 3.0) ----

def _card_escape(s):
    return re.sub("\r?\n", r"\\n", re.sub(r"([;,\\])", r"\\\1", s))


def build_contact(f):
    out = Payload("")
    name, org, email, address = (tidy_text(f.get(k)) for k in ("name", "org", "email", "address"))
    if not name and not org:
        out.problem("empty", "Give a name or an organisation, or phones will save a blank contact.")
    parts = SPACES.split(name)
    last = parts.pop() if len(parts) > 1 else ""
    card = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_card_escape(last)};{_card_escape(' '.join(parts))};;;", "FN:" + _card_escape(name or org)]

    def add(key, value):
        if tidy_text(value):
            card.append(f"{key}:{_card_escape(tidy_text(value))}")

    add("ORG", org)
    add("TITLE", f.get("title"))
    for key, value in (("TEL;TYPE=CELL", f.get("phone")), ("TEL;TYPE=WORK", f.get("workPhone"))):
        if tidy_text(value):
            number, ok, guessed = phone_number(value, f.get("country"))
            if not ok:
                out.problem("phone", f"“{tidy_text(value)}” is not a complete phone number.")
            if guessed:
                _note_number(out, number, ok, guessed, f.get("country"))
            card.append(f"{key}:{number}")
    if email and not EMAIL.fullmatch(email):
        out.problem("email", f"“{email}” is not a complete email address.")
    add("EMAIL", email)
    if tidy_text(f.get("url")):
        card.append("URL:" + inspect_link(f["url"]).text)
    if address:
        card.append(f"ADR:;;{_card_escape(address)};;;;")
    add("NOTE", f.get("note"))
    out.text = "\n".join([*card, "END:VCARD"])
    return out


# ---- events (iCalendar) ----

def _day(text):
    try:
        return date.fromisoformat(text) if re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", text or "") else None
    except ValueError:
        return None


def _stamp(day, time=None):
    if not day:
        return None
    t = re.match("([0-9]{1,2}):([0-9]{2})", time or "")
    return day.isoformat().replace("-", "") + (f"T{t[1]:0>2}{t[2]}00" if t else "")


def build_event(f):
    out = Payload("")
    title, start, end = tidy_text(f.get("title")), f.get("start"), f.get("end")
    if not title:
        out.problem("empty", "Give the event a name.")
    first = _day(f.get("date"))
    last = _day(f.get("endDate")) if f.get("endDate") else first
    begins, ends = _stamp(first, start), None
    if not begins:
        out.problem("date", "Choose the date.")
    elif not last:
        out.problem("end-date", "The last day is not a real date.")
    elif start:
        ends = _stamp(last, end) if end else None
        if ends and ends <= begins:
            if last == first:
                ends = _stamp(first + timedelta(1), end)
                out.note("overnight", "It ends earlier in the day than it starts, so it is set to finish the next morning.")
            else:
                out.problem("order", "It ends before it starts.")
    elif last < first:
        out.problem("order", "It ends before it starts.")
    else:
        ends = _stamp(last + timedelta(1))
    whole_day = "" if start else ";VALUE=DATE"
    lines = ["BEGIN:VEVENT", "SUMMARY:" + _card_escape(title)]
    lines += [f"{key}{whole_day}:{when}" for key, when in (("DTSTART", begins), ("DTEND", ends)) if when]
    lines += [f"{key}:{_card_escape(tidy_text(f[name]))}" for key, name in (("LOCATION", "place"), ("DESCRIPTION", "notes")) if tidy_text(f.get(name))]
    out.text = "\n".join([*lines, "END:VEVENT"])
    return out


# ---- messages, email, calls ----

def build_message(f):
    number, ok, guessed = phone_number(f.get("number"), f.get("country"))
    body = tidy_text(f.get("body"))
    if f.get("app") == "sms":
        out = Payload(f"SMSTO:{number}:{body}")
    else:
        out = Payload(f"https://wa.me/{number.replace('+', '')}" + ("?text=" + percent_encoded(body) if body else ""))
    _note_number(out, number, ok, guessed, f.get("country"))
    if not number:
        out.problem("empty", "Type the number the message should go to.")
    elif not ok:
        out.problem("phone", "That is not a complete phone number.")
    return out


def build_email(f):
    to = tidy_text(f.get("to"))
    extra = "&".join(f"{k}={percent_encoded(tidy_text(f[k]))}" for k in ("subject", "body") if tidy_text(f.get(k)))
    out = Payload("mailto:" + to + ("?" + extra if extra else ""))
    if not to:
        out.problem("empty", "Type the address it should go to.")
    elif not EMAIL.fullmatch(to):
        out.problem("email", "That is not a complete email address.")
    return out


def build_phone(f):
    number, ok, guessed = phone_number(f.get("number"), f.get("country"))
    out = Payload("tel:" + number)
    _note_number(out, number, ok, guessed, f.get("country"))
    if not ok:
        out.problem("phone" if number else "empty", "That is not a complete phone number." if number else "Type the number to call.")
    return out


# ---- payments ----

def iban_ok(s):
    if not re.fullmatch("[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}", s):
        return False
    return int("".join(str(int(ch, 36)) for ch in s[4:] + s[:4])) % 97 == 1


def _czech_iban(s):
    """A Czech account number as an IBAN, "" if it is wrong, None if it is not
    one at all."""
    m = re.fullmatch("(?:([0-9]{1,6})-)?([0-9]{2,10})/([0-9]{4})", s)
    if not m:
        return None
    front, main = (m[1] or "").zfill(10), m[2].zfill(10)
    if any(sum(int(c) * w for c, w in zip(part, (6, 3, 7, 9, 10, 5, 8, 4, 2, 1))) % 11 for part in (front, main)):
        return ""
    body = m[3] + front[4:] + main
    return f"CZ{98 - int(body + '123500') % 97:02d}{body}"


def _amount_of(raw):
    """1,234.56 and 1.234,56 and 1234,5 all mean what they look like. None if
    nothing was given, 0 if it makes no sense."""
    said = re.sub(rf"[.,][{SPACE}]*[-\u2013]+\Z", "", tidy_text(raw))
    if not said:
        return None
    s = re.sub("[^0-9.,]", "", said)
    if not re.search("[0-9]", s) or re.search("[-\u2212]", said):
        return 0
    last = max(s.rfind("."), s.rfind(","))
    after = len(s) - last - 1 if last >= 0 else 0
    plain = re.sub("[.,]", "", s)
    if last >= 0 and after <= 2:
        pence = s[last + 1:]
        plain = plain[:len(plain) - len(pence)] + "." + pence
    elif last >= 0 and (after != 3 or re.match("0*[.,]", s)):
        return 0  # More than two decimals is not an amount of money.
    try:
        value = float(plain)
    except ValueError:
        return 0
    return value if value < 1e21 else 0


def _plain_letters(s):
    return re.sub("[̀-ͯ]", "", unicodedata.normalize("NFD", s))


def crc16(s):
    c = 0xFFFF
    for b in utf8(s):
        c ^= b << 8
        for _ in range(8):
            c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return f"{c:04X}"


def build_pay(f):
    out = Payload("", rules={"level": "M", "boost": False})
    amount = _amount_of(f.get("amount"))
    if amount == 0:
        out.problem("amount", "That is not an amount of money above zero.")
    if amount is None:
        out.note("open-amount", "No amount given, so the person paying types it in.")
    account = re.sub(rf"[{SPACE}.]", "", tidy_text(f.get("account")).upper())
    scheme = {"cz": _pay_czech, "paynow": _pay_paynow}.get(f.get("scheme"), _pay_sepa)
    if not account:
        out.problem("empty", "Type the UEN or mobile number the money should go to." if scheme is _pay_paynow else "Type the account the money should go to.")
    scheme(out, f, tidy_text(f.get("name")), tidy_text(f.get("reference")), account, amount)
    return out


def _pay_sepa(out, f, name, ref, account, amount):
    if account and not iban_ok(account):
        out.problem("iban", "That IBAN does not add up. One character is probably wrong.")
    if account.startswith("GB"):
        out.note("gb", "UK banking apps do not read this kind of code. It is for people paying in euros from European banks.")
    if not name:
        out.problem("name", "European banks need the name of the account holder.")
    if amount and amount > 999999999.99:
        out.problem("amount", "That is more than this kind of payment allows.")
    if units(ref) > 140:
        out.problem("ref", "The message can be at most 140 characters.")
    euros = "EUR" + to_fixed(amount, 2) if amount else ""
    out.text = "\n".join(["BCD", "002", "1", "SCT", tidy_text(f.get("bic")).upper(), cut(name, 70), account, euros, "", "", ref]).rstrip("\n")
    out.rules["max_version"] = 13


def _pay_czech(out, f, name, ref, account, amount):
    own = _czech_iban(account)
    iban = own or account
    if account and (own == "" or not iban_ok(iban)):
        out.problem("iban", "That account number does not add up. Check it against a statement.")
    symbol = SPACES.sub("", tidy_text(f.get("symbol")))
    if symbol and not re.fullmatch("[0-9]{1,10}", symbol):
        out.problem("vs", "The variable symbol is up to 10 digits.")
    if units(ref) > 60:
        out.note("ref-cut", "Banks show the first 60 characters of the message.")

    def clean(s):
        return SPACES.sub(" ", _plain_letters(s).upper().replace("%", "%25").replace("*", "%2A"))

    bits = ["SPD", "1.0", "ACC:" + iban, amount and "AM:" + to_fixed(amount, 2), "CC:CZK", name and "RN:" + clean(cut(name, 35)),
            ref and "MSG:" + clean(cut(ref, 60)), symbol and "X-VS:" + symbol]
    out.text = "*".join(b for b in bits if b) + "*"


def _tlv(name, value):
    return f"{name}{len(utf8(value)):02d}{value}"


def _plain_name(s, n):
    return trim(re.sub(r"[^\x20-\x7e]", "", _plain_letters(s))[:n])


def _pay_paynow(out, f, name, ref, account, amount):
    proxy, kind = re.sub("[^A-Z0-9+]", "", account), "2"
    if re.fullmatch(r"(\+?65)?[89][0-9]{7}", proxy):
        proxy, kind = "+65" + proxy[-8:], "0"
    elif account and not re.fullmatch("([0-9]{8}[A-Z]|[0-9]{9}[A-Z]|[TSR][0-9]{2}[A-Z]{2}[0-9]{4}[A-Z])[A-Z0-9]{0,3}", proxy):
        out.problem("uen", "That is neither a UEN (such as 201812345K) nor a Singapore mobile number.")
    expiry = _stamp(_day(f.get("expiry")))
    inner = _tlv("00", "SG.PAYNOW") + _tlv("01", kind) + _tlv("02", proxy) + _tlv("03", "0" if amount else "1")
    if expiry:
        inner += _tlv("04", expiry)
    body = _tlv("00", "01") + _tlv("01", "12" if amount else "11") + _tlv("26", inner) + _tlv("52", "0000") + _tlv("53", "702")
    if amount:
        body += _tlv("54", to_fixed(amount, 2))
    body += _tlv("58", "SG") + _tlv("59", _plain_name(name, 25) or "NA") + _tlv("60", "Singapore")
    if ref:
        if units(ref) > 25:
            out.note("ref-cut", "PayNow keeps the first 25 characters of the reference.")
        body += _tlv("62", _tlv("01", _plain_name(ref, 25)))
    body += "6304"
    out.text = body + crc16(body)
    out.rules = {"level": "M"}


# ---- one way in for every kind ----

def _build_text(f):
    text = trim(str(f.get("text") or "").replace("\r\n", "\n"))
    out = Payload(text)
    if units(text) > 300:
        out.note("long", "That is a lot of text for one code. A link to a page would be easier to scan.")
    if not text:
        out.problem("empty", "Type the words the code should show.")
    return out


def build_payload(kind, fields):
    builders = {"wifi": build_wifi, "contact": build_contact, "event": build_event, "message": build_message,
                "email": build_email, "phone": build_phone, "pay": build_pay}
    if kind == "link":
        return inspect_link(fields.get("url"), fields.get("clean") is not False)
    return builders.get(kind, _build_text)(fields)


def code_for(payload, level="M", **options):
    """Payload in, code out, with each payment scheme's own rules respected."""
    options = {"level": level, **options, **payload.rules}
    most = options.pop("max_version", 40)
    code = make_code(payload.text, **options)
    if code.version > most:
        raise TooLong("That is more than this kind of payment code may hold. Shorten the message.")
    return code


# ---- reading it back: what will a phone do with this? ----

def _pieces(s, keep_escapes=False):
    """Splits on semicolons, except those with a backslash in front."""
    parts = re.findall(r"((?:\\.|[^;\\]|\\\Z)*)(?:;|\Z)", s, re.S)[:-1] or [""]
    return [p for p in parts if p] if keep_escapes else [re.sub(r"\\(.)", r"\1", p, flags=re.S) for p in parts]


def _raw_fields(text):
    """The KEY:value parts of a Wi-Fi or MECARD code."""
    out = []
    for part in _pieces(text, keep_escapes=True):
        m = re.fullmatch("([A-Z0-9]+):(.*)", part, re.I | re.S)
        if m:
            out.append((m[1].upper(), _pieces(m[2])[0]))
    return out


class _Card:
    """The lines of a vCard or calendar entry."""

    def __init__(self, text):
        self.lines = []
        for line in re.split("\r?\n", re.sub("\r\n[ \t]", "", text)):
            m = re.fullmatch("([A-Za-z-]+)((?:;[^:]*)?):([^\r\u2028\u2029]*)", line)
            if m:
                value = re.sub(r"\\([\\;,:n])", lambda e: "\n" if e[1] in "nN" else e[1], m[3], flags=re.I)
                self.lines.append((m[1].upper(), m[2].upper(), value))

    def get(self, key):
        return next((value for name, _, value in self.lines if name == key), "")


def _read_stamp(v):
    m = re.match("([0-9]{4})([0-9]{2})([0-9]{2})(?:T([0-9]{2})([0-9]{2}))?", v)
    if not m:
        return v
    month = MONTHS[int(m[2]) - 1] if 1 <= int(m[2]) <= 12 else m[2]
    return f"{int(m[3])} {month} {m[1]}" + (f" at {m[4]}:{m[5]}" if m[4] else "") + (" UTC" if v.endswith("Z") else "")


def _read_tlv(s):
    out, i = {}, 0
    while i + 4 <= len(s):
        if not re.fullmatch("[0-9]{4}", s[i:i + 4]) or i + 4 + int(s[i + 2:i + 4]) > len(s):
            return {}
        size = int(s[i + 2:i + 4])
        out[s[i:i + 2]] = s[i + 4:i + 4 + size]
        i += 4 + size
    return out


def explain(text):
    """What a phone will do with a code that says this."""
    for pattern, reader in _READERS:
        if re.match(pattern, text, re.I):
            kind, does, lines, *more = reader(text)
            return Meaning(kind, does, [(label, value) for label, value in lines if value], *more)
    if looks_like_link(text):
        return Meaning("text", f"Shows “{cut(text, 60)}” as text. Some phones will not open it, because https:// is missing.",
                       [("Text", text)], [{"id": "bare-link", "say": "Add https:// so every phone opens it as a page."}])
    shown = "a piece of text" if units(text) > 60 else f"“{text}”"
    return Meaning("text", f"Shows {shown}.", [("Text", text)] if text else [])


def _explain_link(t):
    try:
        u = web_address(t)
    except ValueError:
        return "text", "Shows text that looks like a link, but the address is not complete.", []
    if u.host == "wa.me":
        return "message", "Opens WhatsApp with a message ready to send.", [("Address", t)]
    look = inspect_link(t, clean=False)
    return "link", f"Opens {u.host.removeprefix('www.')} in the browser.", [("Address", t)], look.notes + look.problems


def _explain_wifi(t):
    f = dict(_raw_fields(t[5:]))
    kind, name = f.get("T", ""), f.get("S", "")
    fields = {"ssid": name, "password": f.get("P", ""), "security": kind if kind in ("nopass", "WEP") else "WPA",
              "hidden": f.get("H", "").lower() == "true"}
    lines = [("Network", name), ("Password", f.get("P")), ("Security", "None" if kind in ("nopass", "") else kind)]
    return "wifi", f"Joins the Wi-Fi network “{name}”.", lines, [], fields


def _explain_contact(t):
    card = _Card(t)
    lines = [("Name", card.get("FN")), ("Organisation", card.get("ORG").rstrip(";")), ("Role", card.get("TITLE"))]
    lines += [("Work phone" if "WORK" in opts else "Phone", value) for key, opts, value in card.lines if key == "TEL"]
    lines += [("Email", card.get("EMAIL")), ("Website", card.get("URL")),
              ("Address", ", ".join(p for p in card.get("ADR").split(";") if p)), ("Note", card.get("NOTE"))]
    return "contact", f"Offers to save {card.get('FN') or 'a contact'} to contacts.", lines


def _explain_mecard(t):
    names = {"N": "Name", "TEL": "Phone", "EMAIL": "Email", "URL": "Website", "ADR": "Address", "ORG": "Organisation", "NOTE": "Note"}
    return "contact", "Offers to save a contact.", [(names.get(k, k), v) for k, v in _raw_fields(t[7:])]


def _explain_event(t):
    card = _Card(t)
    lines = [("Event", card.get("SUMMARY")), ("Starts", _read_stamp(card.get("DTSTART"))), ("Ends", _read_stamp(card.get("DTEND"))),
             ("Place", card.get("LOCATION")), ("Notes", card.get("DESCRIPTION"))]
    return "event", f"Offers to add “{card.get('SUMMARY') or 'an event'}” to the calendar.", lines


def _explain_email(t):
    to, extra = [*t[7:].split("?"), ""][:2]
    lines = [("To", percent_decoded(to))]
    for part in extra.split("&"):
        key, value = [*part.split("="), ""][:2]
        lines.append(({"subject": "Subject", "body": "Message"}.get(key.lower(), key), percent_decoded(value)))
    return "email", f"Starts an email to {percent_decoded(to)}.", lines


def _explain_text_message(t):
    m = re.fullmatch("smsto:([^:]*):?(.*)", t, re.I | re.S) or re.fullmatch(r"sms:([^?]*)(?:\?body=(.*))?", t, re.I | re.S)
    number, body = (m[1], m[2] or "") if m else ("", "")
    return "message", f"Starts a text message to {number or 'a number'}.", [
        ("Number", number), ("Message", percent_decoded(body) if t[3] == ":" else body)]


def _explain_sepa(t):
    parts = [*re.split("\r?\n", t), *[""] * 8]
    notes = [] if iban_ok(parts[6]) else [{"id": "iban", "say": "The IBAN in this code does not add up."}]
    return "pay", f"Fills in a bank transfer in euros to {parts[5] or 'an account'}.", [
        ("Pay", parts[5]), ("IBAN", parts[6]), ("Amount", re.sub("^EUR", "€", parts[7])), ("Message", parts[10] or parts[9])], notes


def _explain_czech(t):
    f = {}
    for part in t.split("*")[2:]:
        key, colon, value = part.partition(":")
        if key and colon:
            f[key] = percent_decoded(value)
    account = f.get("ACC", "")
    notes = [] if iban_ok(account.split("+")[0]) else [{"id": "iban", "say": "The account in this code does not add up."}]
    amount = f.get("AM") and f"{f['AM']} {f.get('CC') or 'CZK'}"
    return "pay", "Fills in a Czech bank payment.", [
        ("Account", account), ("Amount", amount), ("Name", f.get("RN")), ("Variable symbol", f.get("X-VS")),
        ("Message", f.get("MSG")), ("Due", _read_stamp(f.get("DT", "")))], notes


def _explain_merchant(t):
    f = _read_tlv(t)
    notes = [] if crc16(t[:-4]) == t[-4:].upper() else [
        {"id": "crc", "say": "The checksum at the end is wrong, so banking apps will refuse it."}]
    slot = next((k for k in sorted(f) if "26" <= k <= "51" and re.search(r"SG\.PAYNOW", f[k], re.I)), None)
    to = _read_tlv(f[slot]) if slot else {}
    amount = f.get("54") and ("S$" if f.get("53") == "702" else "") + f["54"]
    does = "Fills in a PayNow payment in Singapore." if slot else "Fills in a payment in a banking app (merchant-presented format)."
    return "pay", does, [
        ("Pay to", f.get("59")), ("Mobile" if to.get("01") == "0" else "UEN", to.get("02")), ("Amount", amount),
        ("Reference", _read_tlv(f.get("62", "")).get("01")), ("Valid until", _read_stamp(to.get("04", "")))], notes


_READERS = [
    ("https?://", _explain_link),
    ("WIFI:", _explain_wifi),
    ("BEGIN:VCARD", _explain_contact),
    ("MECARD:", _explain_mecard),
    (r"[\s\S]*BEGIN:VEVENT", _explain_event),
    ("mailto:", _explain_email),
    ("tel:", lambda t: ("phone", f"Offers to call {t[4:]}.", [("Number", t[4:])])),
    ("sms(to)?:", _explain_text_message),
    ("geo:", lambda t: ("place", "Opens a map.", [("Place", t[4:])])),
    (r"(?-i:BCD)\r?\n00[12]", _explain_sepa),
    (r"(?-i:SPD)\*", _explain_czech),
    (r"000201[\s\S]*6304[0-9A-F]{4}\Z", _explain_merchant),
]
