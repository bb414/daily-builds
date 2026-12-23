"""What every kind of template has in common, and the context a merge runs in."""
import copy
import re
from dataclasses import dataclass, field

from .fields import has_each
from .jslike import head_units, sub1, tail_units, units
from .xmltree import clone, find_all, is_el, text_of


@dataclass
class Template:
    """A letter, slide, PDF or email. Only the parts for its kind are filled in."""
    kind: str
    name: str
    notes: list = field(default_factory=list)
    fields: list = None
    id: str = ''
    label: str = ''
    use: bool = True
    known_columns: list = None
    scanned_for: str = None
    # Word and PowerPoint: XML parts as text, everything else as bytes
    parts: dict = None
    binary: dict = None
    main_path: str = ''
    related: list = None
    settings_path: str = None
    slides: list = None
    has_next: bool = False
    has_each: bool = False
    # PDF
    data: bytes = None
    boxes: list = None
    form: list = None
    pdf: object = None      # a pdf.PdfTemplate
    flatten: bool = True
    # email
    subject: str = ''
    to: str = ''
    cc: str = ''
    bcc: str = ''
    reply_to: str = ''
    text: str = ''
    html: str = ''
    attach: list = None


@dataclass
class FieldUse:
    """A field a template uses: how often, written how, with what around it."""
    name: str
    key: str
    count: int = 0
    syntaxes: list = field(default_factory=list)
    snippets: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    formats: list = field(default_factory=list)
    bare: bool = False          # some use has no fallback wording
    plain: bool = False         # some use is outside an IF test
    group: str = None           # Address block or Greeting line


class FieldCollector:
    """Gathers the fields a template uses, once each."""

    def __init__(self):
        self.by_key = {}
        self.has_each = False

    def add(self, ref, snippet, part, group=None, conditional=False):
        if not ref.key:
            return
        if ref.key == 'each':
            self.has_each = True
            return
        f = self.by_key.setdefault(ref.key, FieldUse(ref.name, ref.key))
        f.count += 1
        f.bare = f.bare or not ref.fallback
        if ref.syntax not in f.syntaxes:
            f.syntaxes.append(ref.syntax)
        if ref.format and ref.format not in f.formats:
            f.formats.append(ref.format)
        if snippet and len(f.snippets) < 3:
            f.snippets.append(snippet)
        if part not in f.parts:
            f.parts.append(part)
        f.group = group or f.group
        # used in the wording itself, not only in an address block or an IF test
        f.plain = f.plain or not (conditional or group)

    def list(self):
        return list(self.by_key.values())


class Context:
    """The callbacks a merge or a scan runs with. Scans set scan and found."""
    scan = False
    rows = None

    def __init__(self, **parts):
        self.__dict__.update(parts)

    def but(self, **changes):
        other = copy.copy(self)
        other.__dict__.update(changes)
        return other


def context_snippet(text, start, end):
    """Up to 60 characters either side of a placeholder, cut at a word."""
    head, rest = text[:start].replace('\x02', ' '), text[end:].replace('\x02', ' ')
    before, after = tail_units(head, 60), head_units(rest, 60)
    if units(head) > 60:
        before = '…' + sub1(r'^\S*\s', '', before)
    if units(rest) > 60:
        after = sub1(r'\s\S*$', '', after) + '…'
    return {'before': before, 'after': after}


@dataclass(eq=False)
class Segment:
    """One piece of text in a paragraph, and where it starts in the whole."""
    node: object
    run: object
    start: int
    text: str


def set_text(seg, value):
    seg.text = value
    seg.node.c = [value] if value else []


def replace_across(segs, start, end, value, write):
    """Put a value where a placeholder was, however many runs it was spread over.

    The value takes the look of the run the placeholder started in. Returns
    that segment.
    """
    first = next((s for s in segs if s.start <= start < s.start + len(s.text)), None)
    if first is None:
        return None
    k = segs.index(first)
    last = k
    while last + 1 < len(segs) and segs[last + 1].start < end:
        last += 1
    for seg in reversed(segs[k:last + 1]):
        after = seg.text[min(len(seg.text), end - seg.start):]
        write(seg, seg.text[:max(0, start - seg.start)] + value + after if seg is first else after)
    return first


def tidy_gaps(segs, write, at_end=False):
    """Close up the spaces left either side of an empty field."""
    segs = [s for s in segs if s.text]
    after_space = True
    for seg in segs:
        t = re.sub(' {2,}', ' ', seg.text)
        if after_space:
            t = t.lstrip(' ')
        if at_end and seg is segs[-1]:
            t = t.rstrip(' ')
        if t != seg.text:
            write(seg, t)
        if t:
            after_space = t.endswith(' ')


def repeat_rows(node, text_tag, repeats, rows, fill):
    """Repeat each table row, or line on its own, that holds {{each}}: one filled copy for every row the person has."""
    out = []
    for x in node.c:
        if is_el(x) and repeats(x) and has_each(''.join(map(text_of, find_all(x, text_tag)))):
            out += [fill(clone(x), row) for row in rows]
            continue
        if is_el(x):
            repeat_rows(x, text_tag, repeats, rows, fill)
        out.append(x)
    node.c = out
