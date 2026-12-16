"""Visiting the addresses in a list or on a poster, to see whether they answer
and where people really end up. The only part of Quiet zone that goes online,
and only when asked."""

import re
import ssl
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.client import HTTPException
from urllib.parse import quote, urlsplit, urlunsplit

from .browser import counted, web_address
from .payload import inspect_link
from .table import write_csv

AGENT = "QuietZone/1.0 (checking links before printing)"
SIGN_IN = re.compile("login|signin|sign-in|accounts\\.google\\.com|login\\.microsoftonline", re.I)


@dataclass
class Visit:
    """What happened at one address. findings are {"level", "id", "say"}."""
    link: str
    status: int | None = None
    final: str = ""
    hops: list = field(default_factory=list)
    findings: list = field(default_factory=list)

    def add(self, level, name, say):
        self.findings.append({"level": level, "id": name, "say": say})

    @property
    def wrong(self):
        return any(f["level"] == "fix" for f in self.findings)


class _Follow(urllib.request.HTTPRedirectHandler):
    """Follows forwards and keeps a note of each."""

    def __init__(self):
        self.hops = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.hops.append(newurl)
        return urllib.request.Request(plain_address(newurl), headers=dict(req.header_items()), method=req.get_method())

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


def plain_address(link):
    """The address in plain letters, as it has to travel."""
    parts = urlsplit(link)
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit((parts.scheme, web_address(link).host + port, quote(parts.path, "/%:@!$&'()*+,;=~"),
                       quote(parts.query, "/?%:@!$&'()*+,;=~"), ""))


def _ask(link, method, timeout):
    """Returns the status, where it landed and the forwards on the way."""
    follow = _Follow()
    request = urllib.request.Request(plain_address(link), method=method, headers={"User-Agent": AGENT, "Accept": "*/*"})
    try:
        with urllib.request.build_opener(follow).open(request, timeout=timeout) as answer:
            return answer.status, answer.url, follow.hops
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.url, follow.hops


def visit(link, timeout=10):
    """Goes to one address, unless it plainly cannot work for strangers."""
    out = Visit(link)
    for n in inspect_link(link, clean=False).problems:
        out.add("fix", n["id"], n["say"])
    if out.findings:
        return out
    try:
        out.status, out.final, out.hops = _ask(link, "HEAD", timeout)
        # Some sites only answer properly when asked for the whole page.
        if out.status >= 400:
            out.status, out.final, out.hops = _ask(link, "GET", timeout)
    except (OSError, HTTPException, ValueError) as e:
        _no_answer(out, getattr(e, "reason", e), timeout)
        return out
    judge_visit(out)
    return out


def _no_answer(out, reason, timeout):
    if isinstance(reason, ssl.SSLError):
        why = getattr(reason, "verify_message", "") or "it could not be checked"
        out.add("fix", "certificate", f"The site’s security certificate has a problem ({why}), so phones will warn people not to go on.")
    elif isinstance(reason, TimeoutError):
        out.add("fix", "slow", f"No answer within {counted(timeout, 'second', 'seconds')}.")
    else:
        out.add("fix", "no-answer", "Nothing answers at this address. Check the spelling, and that the site is up.")


def judge_visit(out):
    """Adds findings to a Visit that got an answer."""
    start, end = web_address(out.link), web_address(out.final)
    if out.status in (404, 410):
        out.add("fix", "gone", "The site answers, but this page is not there.")
    elif out.status == 401 or SIGN_IN.search(out.final):
        out.add("fix", "sign-in", "It ends at a sign-in page, so strangers will not get in. Share it publicly or use another address.")
    elif out.status in (403, 429, 503):
        out.add("note", "refused", f"The site would not answer this check (code {out.status}). Try it by hand on a phone that is not signed in.")
    elif 300 <= out.status < 400:
        out.add("fix", "circle", "It forwards in circles and never arrives.")
    elif out.status >= 400:
        out.add("fix", "fault", f"The site answered with a fault (code {out.status}).")
    if len(out.hops) > 2:
        out.add("note", "forwards", f"It is forwarded {len(out.hops)} times on the way, which is slow on a phone.")
    if start.scheme == "http" and end.scheme == "https":
        out.add("note", "to-https", "It starts as http and is moved to https. Print the https address.")
    elif start.scheme == "https" and end.scheme == "http":
        out.add("fix", "to-http", "It starts as https but is moved to http, so phones may warn people.")
    if start.host.removeprefix("www.") != end.host.removeprefix("www."):
        out.add("note", "elsewhere", f"It ends up on {end.host}, not {start.host}.")


def visit_all(links, timeout=10, at_once=4):
    """Visits each address, a few at a time, and yields them in order."""
    with ThreadPoolExecutor(max_workers=at_once) as pool:
        yield from pool.map(lambda link: visit(link, timeout), links)


def as_csv(visits, places):
    rows = [["Address", "Found at", "Code", "Ends at", "Forwards", "To fix", "Worth knowing"]]
    for v in visits:
        said = [" ".join(f["say"] for f in v.findings if f["level"] == level) for level in ("fix", "note")]
        rows.append([v.link, "; ".join(places.get(v.link, [])), v.status, v.final, len(v.hops), *said])
    return write_csv(rows)
