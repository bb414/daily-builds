"""Word (.docx) templates: Word's own merge fields, typed placeholders and content controls."""
import re
import unicodedata
from dataclasses import dataclass, field

from .fields import field_key, make_ref, names_a_column, typed_fields, virtual_kind
from .jslike import LINE_ENDS, number_text, rx, sub, sub1, test, to_number, trim
from .templates import Context, FieldCollector, Segment, Template, context_snippet, repeat_rows, replace_across, set_text, tidy_gaps
from .textio import Encrypted, UserError, from_utf8, read_zip, utf8, write_zip
from .values import format_date, parse_date, parse_number
from .xmltree import (El, attr, child, children, clone, find_all, is_el, keep, parse_xml, remove_attr, serialize_xml,
                      set_attr, text_of)

INLINE_CONTAINERS = {'w:hyperlink', 'w:smartTag', 'w:customXml', 'w:ins', 'w:moveTo', 'w:bdo', 'w:dir', 'w:fldSimple'}
# fields Word works out for itself when the letter is opened
KEEP_FIELDS = set('PAGE NUMPAGES SECTIONPAGES SECTION TOC TC REF PAGEREF HYPERLINK SEQ STYLEREF NOTEREF INCLUDEPICTURE '
                  'SYMBOL EQ AUTHOR TITLE FILENAME DOCPROPERTY CREATEDATE SAVEDATE PRINTDATE INDEX XE LISTNUM AUTONUM '
                  'AUTONUMLGL AUTONUMOUT BARCODE DISPLAYBARCODE FORMTEXT FORMCHECKBOX FORMDROPDOWN USERNAME USERINITIALS '
                  'USERADDRESS ADVANCE GOTOBUTTON MACROBUTTON PRINT QUOTE ='.split())


@dataclass
class Token:
    """A run (or a simple field) of a paragraph, and the element it sits in."""
    node: El
    parent: El
    simple: bool = False


def inline_tokens(p):
    """The runs and simple fields of a paragraph in reading order, without going into text boxes or deleted text."""
    out = []

    def walk(node):
        for x in node.c:
            if not is_el(x):
                continue
            if x.n in ('w:r', 'w:fldSimple'):
                out.append(Token(x, node, x.n == 'w:fldSimple'))
            elif x.n == 'w:sdt':
                content = child(x, 'w:sdtContent')
                if content:
                    walk(content)
            elif x.n in INLINE_CONTAINERS:
                walk(x)
    walk(p)
    return out


def run_text(run):
    marks = {'w:tab': '\t', 'w:br': '\n', 'w:cr': '\n'}
    return ''.join(text_of(c) if c.n == 'w:t' else marks.get(c.n, '') for c in run.c if is_el(c))


# ---------------------------------------------------------------- field instructions

@dataclass
class Instruction:
    """MERGEFIELD Name \\* Upper: its type, its words and its switches."""
    type: str = ''
    switches: dict = field(default_factory=dict)
    args: list = field(default_factory=list)


def describe_instr(instr):
    words = []      # (text, quoted)
    for m in rx(r'"((?:[^"\\]|\\.)*)"|“([^”]*)”|(\S+)').finditer(instr):
        words.append((sub(r'\\(.)', r'\1', m[1]) if m[1] is not None else m[2] if m[2] is not None else m[3], m[3] is None))
    if not words:
        return Instruction()
    out = Instruction(words[0][0].upper())
    i = 1
    while i < len(words):
        text, quoted = words[i]
        i += 1
        if quoted or not test(r'^\\[*@#bfmvlcedx]$', text, 'i'):
            out.args.append(text)
            continue
        k = text[1].lower()
        if k in 'mvd':
            out.switches[k] = True
            continue
        value = words[i][0] if i < len(words) else ''
        i += 1
        if k == '*':
            out.switches.setdefault('*', []).append(value)
        else:
            out.switches[k] = value
    return out


ADDRESS_TOKENS = {
    '_TITLE0_': 'Title', '_FIRST0_': 'First name', '_LAST0_': 'Last name', '_SUFFIX0_': 'Suffix', '_NICK0_': 'Nickname',
    '_COURTESY0_': 'Title', '_COMPANY_': 'Organisation', '_STREET1_': 'Address 1', '_STREET2_': 'Address 2',
    '_CITY_': 'Town', '_STATE_': 'County', '_POSTAL_': 'Postcode', '_COUNTRY_': 'Country', '_FULL0_': 'Full name',
}
DEFAULT_ADDRESS = ('<<_TITLE0_ >><<_FIRST0_>><< _LAST0_>><< _SUFFIX0_>>\n<<_COMPANY_\n>><<_STREET1_\n>><<_STREET2_\n>>'
                   '<<_CITY_>><<\n_STATE_>><<\n_POSTAL_>><<\n_COUNTRY_>>')
DEFAULT_GREETING = '<<_BEFORE_ Dear >><<_FIRST0_>><< _AFTER_ ,>>'
ADDRESS_TOKEN = '_[A-Z]+[0-9]?_'


def address_fields(fmt):
    names = [ADDRESS_TOKENS[t] for t in re.findall(ADDRESS_TOKEN, fmt) if t in ADDRESS_TOKENS]
    return list(dict.fromkeys(names))


def fill_address_format(fmt, value_of):
    """Fill Word's <<...>> groups: a group's own words appear only when its field has a value."""
    found = []

    def group(m):
        tm = re.search(ADDRESS_TOKEN, m[1])
        if not tm:
            return m[1]
        if tm.group() in ('_BEFORE_', '_AFTER_'):
            return m[1].replace(tm.group(), '', 1).removeprefix(' ')
        name = ADDRESS_TOKENS.get(tm.group())
        value = value_of(name) if name else ''
        if not value:
            return ''
        found.append(name)
        return m[1].replace(tm.group(), value, 1)
    return re.sub(r'(?s)<<(.*?)>>', group, fmt), bool(found)


@dataclass
class Result:
    """What a Word field turns into."""
    text: str
    empty: bool = False
    counts: bool = True     # a blank one can empty its line


def evaluate_field(instr, nested, ctx):
    """Work out one field. nested holds the values of fields inside it, marked in the instruction.

    Returns None for a field that stays as it is.
    """
    def resolve(s):
        return re.sub('\ue000([0-9]+)\ue001', lambda m: nested[int(m[1])], s)

    raw = describe_instr(instr)
    kind = re.sub('\ue000[0-9]+\ue001', '', raw.type)
    args = [resolve(a) for a in raw.args]
    sw = {k: [resolve(x) for x in v] if isinstance(v, list) else resolve(v) if isinstance(v, str) else v for k, v in raw.switches.items()}
    if kind == 'MERGEFIELD':
        ref = make_ref(trim(' '.join(args)), 'mergefield', sw.get('@') or sw.get('#') or '')
        for s in sw.get('*', []):
            if s.lower() in ('upper', 'lower', 'caps', 'firstcap'):
                ref.case = s.lower()
        r = ctx.value(ref)
        return Result(sw.get('b', '') + r.text + sw.get('f', '') if r.text else '', not r.text)
    if kind in ('MERGEREC', 'MERGESEQ'):
        return Result(number_text(ctx.number()))
    if kind in ('DATE', 'TIME'):
        d = parse_date(ctx.date())
        picture = sw.get('@') or ('HH:mm' if kind == 'TIME' else 'dd/MM/yyyy')
        return Result(format_date(d, picture) if d else ctx.date(), counts=False)
    if kind == 'NEXT':
        ctx.next()
        return Result('', counts=False)
    if kind in ('NEXTIF', 'SKIPIF'):
        ctx.note(f'{kind} fields are not supported; it was left out.')
        return Result('')
    if kind == 'IF':
        return _evaluate_if(args)
    if kind == 'ADDRESSBLOCK':
        return _address_block(sw, ctx)
    if kind == 'GREETINGLINE':
        text, found = fill_address_format(sw.get('f') or DEFAULT_GREETING, lambda name: ctx.value(make_ref(name, 'greeting')).text)
        if not found:
            return Result(sw.get('e') or 'Dear Sir or Madam,')
        return Result(trim(sub(r'\s+', ' ', sub(r'\s+,', ',', text))))
    if kind in ('FILLIN', 'ASK'):
        ctx.note(f'{kind} fields ask a question while merging in Word; it was left as it is.')
    return None


COMPARE = {'=': lambda c: c == 0, '<>': lambda c: c != 0, '<': lambda c: c < 0, '>': lambda c: c > 0,
           '<=': lambda c: c <= 0, '>=': lambda c: c >= 0}


def _evaluate_if(a):
    if len(a) >= 4 and a[1] in COMPARE:
        left, op, right, yes = a[:4]
        no = a[4] if len(a) > 4 else ''
        ln, rn = parse_number(left), parse_number(right)
        if ln is not None and rn is not None and not re.search('[*?]', right):
            true = COMPARE[op]((ln > rn) - (ln < rn))
        elif op in ('=', '<>'):
            true = _same_text(left, right) == (op == '=')
        else:
            lk, rk = collation_key(left), collation_key(right)
            true = COMPARE[op]((lk > rk) - (lk < rk))
    elif len(a) >= 2:
        # IF value "yes" "no": true when the value is not empty
        true, yes, no = a[0] not in ('', '0'), a[1], a[2] if len(a) > 2 else ''
    else:
        return None
    text = yes if true else no
    return Result(text, not text)


def _same_text(left, right):
    """Word's comparison: capitals do not matter, * stands for anything and ? for one character."""
    def fold(s):
        # one character at a time, never turning an accented letter into a plain one
        return ''.join(u if len(u := ch.upper()) == 1 and not (ch >= '\x80' > u) else ch for ch in s)
    one = f'[^{LINE_ENDS}]'
    pattern = ''.join({'*': one + '*', '?': one}.get(ch, re.escape(ch)) for ch in fold(right))
    return re.fullmatch(pattern, fold(left)) is not None


# the order dictionaries sort signs in, ahead of digits and letters
_SIGNS = '_-,;:!?.\'"()[]{}@*/\\&#%`^+<=>|~$'


def collation_key(s):
    """Dictionary order: signs, digits, letters; then accents; then small letters before capitals."""
    base, accents, case = [], [], []
    for ch in unicodedata.normalize('NFD', s):
        if unicodedata.combining(ch) and base:
            accents[-1] += ch
            continue
        low = ch.lower()
        rank = 0 if ch.isspace() else 1 if ch in _SIGNS else 3 if ch.isdigit() else 4 if ch.isalpha() else 2
        base.append((rank, _SIGNS.find(ch) if rank == 1 else 0, low))
        accents.append('')
        case.append(ch != low)
    return base, accents, case


def _address_block(sw, ctx):
    exclude = trim(sw.get('e', '')).lower()

    def value_of(name):
        if name == 'Organisation' and sw.get('c') == '0':
            return ''
        v = ctx.value(make_ref(name, 'address')).text
        return '' if name == 'Country' and exclude and trim(v).lower() == exclude else v
    text, _ = fill_address_format(re.sub('\r\n|\r', '\n', sw.get('f') or DEFAULT_ADDRESS), value_of)
    lines = [l for l in (trim(sub(r'\s+', ' ', line)) for line in text.split('\n')) if l]
    return Result('\n'.join(lines), not lines)


# ---------------------------------------------------------------- fields in a paragraph

@dataclass
class WordField:
    """A field and the tokens it covers. parts mixes instruction text with the fields nested in it."""
    start: int
    end: int = 0
    parts: list = field(default_factory=list)
    result_runs: list = field(default_factory=list)
    in_result: bool = False

    def instruction(self):
        return describe_instr(''.join(p for p in self.parts if isinstance(p, str)))

    def result_text(self):
        return ''.join(map(run_text, self.result_runs))


def paragraph_fields(tokens):
    """The fields of one paragraph, nested ones inside their parents, and whether one is left open.

    Fields that carry on into another paragraph are left alone.
    """
    top, stack = [], []

    def finish(f):
        if not stack:
            top.append(f)
        elif not stack[-1].in_result:
            stack[-1].parts.append(f)

    for i, t in enumerate(tokens):
        if t.simple:
            finish(WordField(i, i, [attr(t.node, 'w:instr') or ''], children(t.node, 'w:r')))
            continue
        for c in t.node.c:
            if is_el(c, 'w:fldChar'):
                kind = attr(c, 'w:fldCharType')
                if kind == 'begin':
                    stack.append(WordField(i))
                elif kind == 'separate' and stack:
                    stack[-1].in_result = True
                elif kind == 'end' and stack:
                    f = stack.pop()
                    f.end = i
                    finish(f)
            elif is_el(c, 'w:instrText') and stack and not stack[-1].in_result:
                stack[-1].parts.append(text_of(c))
            elif is_el(c, 'w:t') and stack and stack[-1].in_result and t.node not in stack[-1].result_runs:
                stack[-1].result_runs.append(t.node)
    return top, bool(stack)


def evaluate_complex(f, ctx):
    values, instr = [], ''
    for part in f.parts:
        if isinstance(part, str):
            instr += part
        else:
            r = evaluate_complex(part, ctx)
            instr += f'\ue000{len(values)}\ue001'
            values.append(r.text if r else part.result_text())
    return evaluate_field(instr, values, ctx)


def _field_label(f):
    d = f.instruction()
    if d.type == 'MERGEFIELD':
        return '«' + trim(' '.join(d.args)) + '»'
    labels = {'ADDRESSBLOCK': '«Address block»', 'GREETINGLINE': '«Greeting line»', 'IF': '«IF …»', 'NEXT': ''}
    return labels[d.type] if d.type in labels else f.result_text()


def display_text(tokens, fields):
    """A paragraph as it reads with each Word field shown as «Name», and where each one is."""
    text, spans, i = '', {}, 0
    while i < len(tokens):
        fi = next((k for k, f in enumerate(fields) if f.start == i), None)
        if fi is not None:
            label = _field_label(fields[fi])
            spans[fi] = (len(text), len(text) + len(label))
            text += label
            i = fields[fi].end + 1
            continue
        if not tokens[i].simple and not any(is_el(c, 'w:fldChar') or is_el(c, 'w:instrText') for c in tokens[i].node.c):
            text += run_text(tokens[i].node)
        i += 1
    return re.sub('[\t\n]', ' ', text), spans


def word_run(props, text):
    """A run holding text, with line breaks and tabs turned into Word's own."""
    r = El('w:r', [], [clone(props)] if props else [])
    for part in re.split('(\n|\t)', text):
        if part in ('\n', '\t'):
            r.c.append(El('w:br' if part == '\n' else 'w:tab'))
        elif part:
            r.c.append(El('w:t', [['xml:space', 'preserve']], [part]))
    return r


def _remove_node(parent, node):
    if node in parent.c:
        parent.c.remove(node)


SEGMENT_BREAKS = {'w:tab', 'w:br', 'w:cr', 'w:fldChar', 'w:instrText', 'w:drawing'}


def text_segments(tokens):
    """The w:t pieces of a paragraph, to map a typed placeholder back onto the runs it spans."""
    segs, text = [], ''
    for t in tokens:
        if t.simple:
            continue
        for c in t.node.c:
            if is_el(c, 'w:t'):
                s = text_of(c)
                segs.append(Segment(c, t.node, len(text), s))
                text += s
            elif is_el(c) and c.n in SEGMENT_BREAKS:
                text += '\x02'
    return segs, text


def _set_word_text(seg, value):
    set_text(seg, value)
    if test(r'^\s|\s$|  ', value):
        set_attr(seg.node, 'xml:space', 'preserve')


def _split_breaks(run):
    """Turn newlines written into a w:t into Word line breaks."""
    out = []
    for c in run.c:
        if not is_el(c, 'w:t') or '\n' not in text_of(c):
            out.append(c)
            continue
        for i, piece in enumerate(text_of(c).split('\n')):
            if i:
                out.append(El('w:br'))
            if piece:
                out.append(El('w:t', [['xml:space', 'preserve']], [piece]))
    run.c = out


def _fill_row(x, row, ctx):
    """One copy of a repeated line or table row, filled from one of the person's rows."""
    holder, drops = El('#document', [], [x]), []
    process_part(holder, ctx.but(rows=None, value=lambda ref: ctx.value(ref, row), drop=drops.append))
    drop_paragraphs(holder, [p for p in drops if p is not x])
    return holder.c[0]


def process_part(root, ctx):
    """Fill (or, with ctx.scan, just find) every field in one XML part."""
    if ctx.rows and not ctx.scan:
        repeat_rows(root, 'w:t', lambda x: x.n == 'w:p' or x.n == 'w:tr' and not find_all(x, 'w:tbl'), ctx.rows(), lambda x, row: _fill_row(x, row, ctx))
    for sdt in find_all(root, 'w:sdt'):
        _content_control(sdt, ctx)
    for p in find_all(root, 'w:p'):
        if ctx.scan:
            _scan_paragraph(p, ctx)
        else:
            _fill_paragraph(p, ctx)


def _content_control(sdt, ctx):
    """A content control named after a column."""
    pr = child(sdt, 'w:sdtPr')
    tag = attr(child(pr, 'w:tag'), 'w:val') or attr(child(pr, 'w:alias'), 'w:val')
    if not tag or not ctx.is_known(tag):
        return
    ref = make_ref(tag, 'control')
    if ctx.scan:
        ctx.found(ref, {'before': '', 'after': ''})
        return
    r = ctx.value(ref)
    content = child(sdt, 'w:sdtContent')
    if not content:
        return
    # linked to a document property, it would change back when the file opens;
    # and the grey of "click to enter text" is not for the finished letter
    was_prompt = child(pr, 'w:showingPlcHdr')
    pr.c = [x for x in pr.c if not (is_el(x) and x.n in ('w:showingPlcHdr', 'w:dataBinding', 'w15:dataBinding'))]
    paras = find_all(content, 'w:p')
    holder = paras[0] if paras else content
    runs = find_all(holder, 'w:r')
    props = child(runs[0], 'w:rPr') if runs else None
    if props and was_prompt:
        props = El('w:rPr', props.a, [x for x in props.c if not (is_el(x, 'w:rStyle') or is_el(x, 'w:color'))])
    for parent in [holder] + find_all(holder, 'w:hyperlink'):
        parent.c = [x for x in parent.c if x not in runs]
    holder.c.append(word_run(props, r.text))
    drop_paragraphs(content, paras[1:])


def _typed_matches(p, tokens, still_open, ctx):
    """Typed placeholders, outside any Word field that is still there."""
    skip = set()
    for f in paragraph_fields(tokens)[0]:
        skip.update(t.node for t in tokens[f.start:f.end + 1])
    if still_open:
        inside = False
        for t in tokens:
            inside = inside or not t.simple and any(is_el(c, 'w:fldChar') and attr(c, 'w:fldCharType') == 'begin' for c in t.node.c)
            if inside:
                skip.add(t.node)
    segs, text = text_segments([t for t in tokens if t.node not in skip])
    matches = [(m, ref) for m, ref in typed_fields(text)
               if not (ref.syntax == 'square' and not ctx.is_known(ref.name)) and ref.name.lower() not in ('next record', 'nextrecord')]
    return segs, text, matches


OPEN_FIELD = ('a Word field (such as IF) runs over more than one paragraph, which this page cannot follow. Everyone gets the wording that was '
              'showing when the letter was saved. Put the field on one paragraph, or use line breaks inside it.')


def _scan_paragraph(p, ctx):
    tokens = inline_tokens(p)
    fields, still_open = paragraph_fields(tokens)
    if still_open:
        ctx.note(OPEN_FIELD)
    if fields:
        text, spans = display_text(tokens, fields)
        for i, f in enumerate(fields):
            ctx.scan_field(f, f.instruction(), context_snippet(text, *spans[i]))
    _, text, matches = _typed_matches(p, tokens, still_open, ctx)
    for m, ref in matches:
        ctx.found(ref, context_snippet(text, m.start(), m.end()))


def _fill_paragraph(p, ctx):
    tokens = inline_tokens(p)
    fields, still_open = paragraph_fields(tokens)
    if still_open:
        ctx.note(OPEN_FIELD)
    results = [None if f.instruction().type in KEEP_FIELDS else evaluate_complex(f, ctx) for f in fields]
    count = blanks = 0
    # last first, so earlier positions stay valid
    for f, r in reversed(list(zip(fields, results))):
        if r is None:
            continue
        if r.counts:
            count += 1
            blanks += r.empty
        first = tokens[f.start]
        props = child(f.result_runs[0], 'w:rPr') if f.result_runs else None
        props = props or child(child(first.node, 'w:r') if first.simple else first.node, 'w:rPr')
        new = word_run(props, r.text)
        at = first.parent.c.index(first.node) if first.node in first.parent.c else -1
        for t in reversed(tokens[f.start:f.end + 1]):
            _remove_node(t.parent, t.node)
        if r.text:
            first.parent.c.insert(at, new)
    tokens = inline_tokens(p)
    segs, _, matches = _typed_matches(p, tokens, still_open, ctx)
    for m, ref in reversed(matches):
        r = ctx.value(ref)
        count += 1
        blanks += r.empty
        seg = replace_across(segs, m.start(), m.end(), r.text, _set_word_text)
        if seg and '\n' in r.text:
            _split_breaks(seg.run)
    if blanks:
        tidy_gaps(text_segments(inline_tokens(p))[0], _set_word_text, at_end=True)
    # a line made only of fields that all came out empty is left out,
    # the way Word leaves blank address lines out
    if count and blanks == count:
        rest = ''.join(run_text(t.node) for t in inline_tokens(p) if not t.simple)
        if not sub(r'[\s,;:\-–·|/]+', '', rest) and not _has_visible_content(p):
            ctx.drop(p)


def _has_visible_content(p):
    return any(find_all(p, n) for n in ('w:drawing', 'w:pict', 'w:object', 'w:footnoteReference', 'w:endnoteReference', 'w:sectPr'))


MUST_KEEP_ONE = {'w:tc', 'w:txbxContent', 'w:sdtContent', 'w:footnote', 'w:endnote', 'w:hdr', 'w:ftr', 'w:comment'}


def drop_paragraphs(root, dropped):
    if not dropped:
        return
    dropped = set(dropped)

    def walk(node):
        paras = [x for x in node.c if is_el(x, 'w:p')]
        if node.n in MUST_KEEP_ONE and paras and all(p in dropped for p in paras):
            # a table cell or text box must keep one paragraph
            paras[-1].c = [y for y in paras[-1].c if is_el(y, 'w:pPr')]
            node.c = [x for x in node.c if x not in dropped or x is paras[-1]]
        else:
            node.c = [x for x in node.c if x not in dropped]
        for x in node.c:
            if is_el(x):
                walk(x)
    walk(root)


# ---------------------------------------------------------------- the package around the letter

DOC_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT_TYPES = '[Content_Types].xml'
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NO_TYPES = (XML_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/%s" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
NO_RELS = (XML_HEAD + f'<Relationships xmlns="{PACKAGE_REL}"><Relationship Id="rId1" '
           f'Type="{DOC_REL}/officeDocument" Target="%s"/></Relationships>')


@dataclass
class Rel:
    id: str
    type: str       # the last word of the relationship's type, such as header
    full: str       # the part it points to


def _folder(path):
    return path[:path.rfind('/') + 1]


def rels_path(path):
    folder = _folder(path)
    return f'{folder}_rels/{path[len(folder):]}.rels'


def resolve_path(folder, target):
    if target.startswith('/'):
        return target[1:]
    out = []
    for p in (folder + target).split('/'):
        if p == '..':
            out = out[:-1]
        elif p != '.':
            out.append(p)
    return '/'.join(out)


def _last_word(rel):
    return (attr(rel, 'Type') or '').rpartition('/')[2]


def part_rels(parts, path):
    xml = parts.get(rels_path(path))
    out = []
    for r in find_all(parse_xml(xml), 'Relationship') if xml else []:
        target = attr(r, 'Target') or ''
        full = target if attr(r, 'TargetMode') == 'External' else resolve_path(_folder(path), target)
        out.append(Rel(attr(r, 'Id'), _last_word(r), full))
    return out


def first(root, name):
    return next(iter(find_all(root, name)), None)


LOST_NAMES = {'header': 'header', 'footer': 'footer', 'styles': 'styles', 'numbering': 'numbering (lists)', 'image': 'pictures',
              'footnotes': 'footnotes', 'endnotes': 'endnotes', 'fontTable': 'font list', 'theme': 'theme', 'settings': 'settings'}


def accept_changes(node):
    """Turn tracked changes into the text as it would be with all of them accepted."""
    out = []
    for x in node.c:
        if is_el(x) and test(r'^w:(del|moveFrom|moveFromRangeStart|moveFromRangeEnd|moveToRangeStart|moveToRangeEnd|[a-zA-Z]+Change)$', x.n):
            continue
        # a paragraph or table row deleted as a whole goes, mark and all
        row_gone = is_el(x, 'w:tr') and child(child(x, 'w:trPr'), 'w:del')
        para_gone = is_el(x, 'w:p') and child(child(child(x, 'w:pPr'), 'w:rPr'), 'w:del')
        if is_el(x):
            accept_changes(x)
        if row_gone or para_gone and not find_all(x, 'w:r'):
            continue
        out += x.c if is_el(x, 'w:ins') or is_el(x, 'w:moveTo') else [x]
    node.c = out


def repair_package(parts, binary, main_path):
    """After a cut-short download: drop links to parts that did not survive.

    Also rebuilds the package files Word cannot open without. Returns the
    names of what was lost.
    """
    if not parts.get(CONTENT_TYPES):
        parts[CONTENT_TYPES] = NO_TYPES % main_path
    if not parts.get('_rels/.rels'):
        parts['_rels/.rels'] = NO_RELS % main_path
    dropped = []        # (source, id, type)
    for path in [p for p in parts if p.endswith('.rels')]:
        source = sub1(r'_rels\/([^/]*)\.rels$', r'\1', path)
        root = parse_xml(parts[path])
        rels = first(root, 'Relationships')
        if not rels:
            continue

        def survives(x):
            if not is_el(x, 'Relationship') or attr(x, 'TargetMode') == 'External':
                return True
            full = resolve_path('' if path == '_rels/.rels' else _folder(source), attr(x, 'Target') or '')
            if full in parts or full in binary:
                return True
            dropped.append((source, attr(x, 'Id'), _last_word(x)))
            return False
        rels.c = [x for x in rels.c if survives(x)]
        parts[path] = serialize_xml(root)
    if dropped:
        ids = {i for source, i, _ in dropped if source == main_path}
        root = parse_xml(parts[main_path])
        keep(root, lambda x: not (is_el(x) and x.n in ('w:headerReference', 'w:footerReference') and attr(x, 'r:id') in ids))
        for b in find_all(root, 'a:blip'):
            if attr(b, 'r:embed') in ids:
                remove_attr(b, 'r:embed')
        parts[main_path] = serialize_xml(root)
    ct = parse_xml(parts[CONTENT_TYPES])
    types = first(ct, 'Types')
    if types:
        named = {**parts, **binary}
        types.c = [x for x in types.c if not (is_el(x, 'Override') and (attr(x, 'PartName') or '').removeprefix('/') not in named)]
    parts[CONTENT_TYPES] = serialize_xml(ct)
    return list(dict.fromkeys(LOST_NAMES[t] for _, _, t in dropped if t in LOST_NAMES))


def open_package(name, data, how):
    """Unzip an Office file into its XML parts and everything else."""
    try:
        zf = read_zip(data)
    except Encrypted:
        raise UserError(f'{name} is password-protected. {how}') from None
    parts, binary = {}, {}
    for n, body in zf.entries:
        if test(r'\.(xml|rels)$', n, 'i'):
            parts[n] = from_utf8(body)
        else:
            binary[n] = body
    return zf, parts, binary


def read_docx_template(name, data):
    zf, parts, binary = open_package(name, data, 'Open it in Word, remove the password (File, Info, Protect Document) and save a copy.')
    notes = []
    office = next((r for r in part_rels(parts, '') if r.type.endswith('officeDocument')), None)
    main_path = office.full if office else 'word/document.xml'
    if not parts.get(main_path):
        if zf.damaged:
            raise UserError(f'{name} is cut short or damaged: the letter itself is missing from it. If it came from a download or an email, save it again from there.')
        if zf.get('xl/workbook.xml'):
            raise UserError(f'{name} is an Excel workbook, so it goes in as the list rather than the letter.')
        if zf.get('ppt/presentation.xml'):
            raise UserError(f'{name} is a PowerPoint file. Bring it in with its .pptx ending.')
        raise UserError(f'{name} is not a Word document this page can read.')
    if zf.damaged:
        lost = repair_package(parts, binary, main_path)
        named = ' and '.join(filter(None, [', '.join(lost[:-1]), *lost[-1:]]))
        notes.append(f'{name} is cut short or damaged. The letter itself survived and was used'
                     + (f", but its {named} {'was' if len(lost) == 1 else 'were'} lost" if lost else '')
                     + '. Check the result carefully, or save the file again from where it came from.')
    types = parts.get(CONTENT_TYPES) or ''
    if name.lower().endswith('.dotx') or 'template.main+xml' in types:
        notes.append('This is a Word template (.dotx); the letters are saved as ordinary Word documents.')
    if 'macroEnabled' in types:
        notes.append('The macros in this file are not copied into the letters.')
    rels = part_rels(parts, main_path)
    tpl = Template('docx', name, notes, parts=parts, binary=binary, main_path=main_path, data=data)
    tpl.related = [r.full for r in rels if r.type in ('header', 'footer', 'footnotes', 'endnotes') and parts.get(r.full)]
    tpl.settings_path = next((r.full for r in rels if r.type == 'settings'), None)
    settings = parts.get(tpl.settings_path) or ''
    if '<w:mailMerge' in settings:
        ds = re.search('Data Source=([^;"]+)', settings)
        notes.append(f"Word had this letter linked to {ds[1].replace('&amp;', '&') if ds else 'a data source'}; that link is taken out of the letters so Word does not ask for it when they open.")
    tracked = [p for p in [main_path] + tpl.related if test(r'<w:(ins|del|moveFrom|moveTo|rPrChange|pPrChange)[ >]', parts[p])]
    for path in tracked:
        root = parse_xml(parts[path])
        accept_changes(root)
        parts[path] = serialize_xml(root)
    if tracked:
        notes.append('The tracked changes in this file are accepted in the letters, so deleted words and reviewers’ names do not go out with them.')
    if first(parse_xml(parts[main_path]), 'w:commentReference'):
        notes.append('The comments in this file are taken out of the letters.')
    tpl.fields = scan_fields(tpl)
    return tpl


def scan_fields(tpl):
    """List the fields a template uses, where, and what is around them."""
    found = FieldCollector()
    tpl.has_next = False
    tpl.warnings = []
    for path in [tpl.main_path] + tpl.related:
        label = ('header' if 'header' in path else 'footer' if 'footer' in path
                 else 'notes' if test('footnotes|endnotes', path) else 'body')

        def scan_field(f, d, snippet):
            if d.type == 'MERGEFIELD':
                found.add(make_ref(trim(' '.join(d.args)), 'mergefield', d.switches.get('@') or d.switches.get('#') or ''), snippet, label)
            elif d.type in ('NEXT', 'NEXTIF'):
                tpl.has_next = True
            elif d.type == 'ADDRESSBLOCK':
                for n in address_fields(d.switches.get('f') or DEFAULT_ADDRESS):
                    found.add(make_ref(n, 'address'), None, label, group='Address block')
            elif d.type == 'GREETINGLINE':
                for n in address_fields(d.switches.get('f') or DEFAULT_GREETING):
                    found.add(make_ref(n, 'greeting'), None, label, group='Greeting line')
            for part in f.parts:
                if isinstance(part, str):
                    continue
                inner = part.instruction()
                if d.type == 'IF' and inner.type == 'MERGEFIELD':
                    # a field tested by IF is often blank on purpose
                    found.add(make_ref(trim(' '.join(inner.args)), 'mergefield'), snippet, label, conditional=True)
                else:
                    scan_field(part, inner, snippet)

        columns = tpl.known_columns
        process_part(parse_xml(tpl.parts[path]), Context(
            scan=True, scan_field=scan_field, note=lambda m: None if m in tpl.warnings else tpl.warnings.append(m),
            is_known=lambda n: columns is not None and (names_a_column(n, columns) or bool(virtual_kind(field_key(n)))),
            found=lambda ref, snippet: found.add(ref, snippet, label)))
    tpl.has_each = found.has_each
    return found.list()


# ---------------------------------------------------------------- filling a template

COMMENT_MARKS = ('w:commentRangeStart', 'w:commentRangeEnd')


def _strip_comments(root):
    keep(root, lambda x: not (is_el(x) and (x.n in COMMENT_MARKS or x.n == 'w:r' and child(x, 'w:commentReference'))))


def _fill(root, ctx):
    drops = []
    process_part(root, ctx.but(drop=drops.append))
    drop_paragraphs(root, drops)


def merge_docx_parts(tpl, ctx):
    """The files that make up a Word document after one person's fields are filled."""
    out = dict(tpl.parts)
    for path in [tpl.main_path] + tpl.related:
        root = parse_xml(tpl.parts[path])
        _fill(root, ctx)
        _strip_comments(root)
        out[path] = serialize_xml(root)
    _finish_package(out, tpl)
    return out


def _rewrite(parts, path, name, wanted):
    """Keep only the wanted children of one element of a part."""
    root = parse_xml(parts[path])
    holder = first(root, name)
    if holder:
        holder.c = [x for x in holder.c if wanted(x)]
    parts[path] = serialize_xml(root)


def _finish_package(out, tpl):
    """Remove what should not travel with each letter: the data source link and the comments."""
    if tpl.settings_path and out.get(tpl.settings_path):
        _rewrite(out, tpl.settings_path, 'w:settings', lambda x: not (is_el(x, 'w:mailMerge') or is_el(x, 'w:attachedTemplate')))
    if tpl.settings_path and out.get(rels_path(tpl.settings_path)):
        _rewrite(out, rels_path(tpl.settings_path), 'Relationships', lambda x: not (
            is_el(x, 'Relationship') and test('mailMergeSource|attachedTemplate|recipientData', attr(x, 'Type') or '')))
    comments = [r for r in part_rels(out, tpl.main_path) if test('comments|commentsExtended|commentsIds|commentsExtensible|people', r.type)]
    if not comments:
        return
    ids, paths = {r.id for r in comments}, {'/' + r.full for r in comments}
    _rewrite(out, rels_path(tpl.main_path), 'Relationships', lambda x: not (is_el(x, 'Relationship') and attr(x, 'Id') in ids))
    for r in comments:
        out.pop(r.full, None)
    if out.get(CONTENT_TYPES):
        _rewrite(out, CONTENT_TYPES, 'Types', lambda x: not (is_el(x, 'Override') and attr(x, 'PartName') in paths))


def pack_office(tpl, parts):
    order = sorted(parts, key=lambda n: n != CONTENT_TYPES)
    files = [(n, utf8(parts[n]), False) for n in order]
    files += [(n, body, test(r'\.(png|jpe?g|gif|emf|wmf|bin)$', n, 'i')) for n, body in tpl.binary.items()]
    return write_zip(files)


def merge_docx(tpl, ctx):
    return pack_office(tpl, merge_docx_parts(tpl, ctx))


# ---------------------------------------------------------------- everyone in one file

NOTE_KINDS = {'footnotes': 'w:footnote', 'endnotes': 'w:endnote'}


@dataclass
class _Notes:
    """The footnotes or endnotes part of the combined file, being filled letter by letter."""
    path: str
    tag: str
    root: El
    originals: list
    next_id: int = 1000


def _start_on_new_page(sect):
    sect.c = [x for x in sect.c if not is_el(x, 'w:type')]
    ahead = [i for i, x in enumerate(sect.c) if is_el(x) and x.n in ('w:headerReference', 'w:footerReference', 'w:footnotePr', 'w:endnotePr')]
    sect.c.insert(ahead[-1] + 1 if ahead else 0, El('w:type', [['w:val', 'nextPage']]))


class _Numbering:
    """Makes numbered lists start again at 1 in every letter: each letter after the first uses its own copy of the list."""

    def __init__(self, path, xml):
        self.path, self.root = path, parse_xml(xml)
        self.holder = first(self.root, 'w:numbering')
        self.lists = {attr(n, 'w:numId'): n for n in reversed(children(self.holder, 'w:num'))}
        self.next_id = max([0] + [int(to_number(i)) for i in self.lists]) + 1

    def _start_of(self, num, level):
        own = next((o for o in children(num, 'w:lvlOverride') if attr(o, 'w:ilvl') == str(level)), None)
        if child(own, 'w:startOverride'):
            return attr(child(own, 'w:startOverride'), 'w:val')
        abstract = attr(child(num, 'w:abstractNumId'), 'w:val')
        found = next((a for a in children(self.holder, 'w:abstractNum') if attr(a, 'w:abstractNumId') == abstract), None)
        lvl = next((l for l in children(found, 'w:lvl') if attr(l, 'w:ilvl') == str(level)), None)
        return attr(child(lvl, 'w:start'), 'w:val') or '1'

    def restart(self, letter):
        copies = {}
        for ref in find_all(letter, 'w:numId'):
            old = attr(ref, 'w:val')
            num = self.lists.get(old)
            if not num:
                continue
            if old not in copies:
                copies[old] = str(self.next_id)
                self.next_id += 1
                levels = [El('w:lvlOverride', [['w:ilvl', str(i)]], [El('w:startOverride', [['w:val', self._start_of(num, i)]])]) for i in range(9)]
                last = max(i for i, x in enumerate(self.holder.c) if is_el(x, 'w:num'))
                self.holder.c.insert(last + 1, El('w:num', [['w:numId', copies[old]]], [clone(child(num, 'w:abstractNumId')), *levels]))
            set_attr(ref, 'w:val', copies[old])


def combine_docx(tpl, contexts):
    """One Word file with everyone's letters, each starting on a new page.

    If the header or footer has fields, each letter gets its own copy of them.
    """
    parts = dict(tpl.parts)
    main_root = parse_xml(tpl.parts[tpl.main_path])
    body = first(main_root, 'w:body')
    sections = [x for x in body.c if is_el(x, 'w:sectPr')]
    final_sect = sections[-1] if sections else None
    rels = part_rels(tpl.parts, tpl.main_path)
    rels_at = rels_path(tpl.main_path)
    own_headers = [r for r in rels if r.type in ('header', 'footer') and parts.get(r.full) and any(r.type in f.parts for f in tpl.fields)]
    rel_root = parse_xml(tpl.parts.get(rels_at) or f'<Relationships xmlns="{PACKAGE_REL}"/>')
    ct_root = parse_xml(tpl.parts[CONTENT_TYPES])
    notes = _open_notes(tpl, rels)
    numbering = next((_Numbering(r.full, parts[r.full]) for r in rels if r.type == 'numbering' and parts.get(r.full)), None)
    new_body = []
    doc_pr = bookmark_base = 0
    for idx, ctx in enumerate(contexts):
        root = parse_xml(tpl.parts[tpl.main_path])
        _fill(root, ctx)
        _strip_comments(root)
        letter = El('#document', [], [x for x in first(root, 'w:body').c if not is_el(x, 'w:sectPr')])
        # ids that must stay unique across the combined document
        for d in find_all(letter, 'wp:docPr'):
            doc_pr += 1
            set_attr(d, 'id', str(doc_pr))
        for bm in find_all(letter, 'w:bookmarkStart') + find_all(letter, 'w:bookmarkEnd'):
            set_attr(bm, 'w:id', number_text(to_number(attr(bm, 'w:id')) + bookmark_base))
        bookmark_base += 10000
        for node in find_all(letter, 'w:p') + find_all(letter, 'w:tr'):
            remove_attr(node, 'w14:paraId')
            remove_attr(node, 'w14:textId')
        for np in notes:
            _copy_notes(np, letter, ctx)
        new_ids = {}
        for r in own_headers:
            new_ids[r.id] = _copy_header(tpl, r, idx + 1, ctx, parts, first(rel_root, 'Relationships'), first(ct_root, 'Types'))
        sect = clone(final_sect) if final_sect else El('w:sectPr')
        for s in find_all(letter, 'w:sectPr') + [sect]:
            for ref in children(s, 'w:headerReference') + children(s, 'w:footerReference'):
                if attr(ref, 'r:id') in new_ids:
                    set_attr(ref, 'r:id', new_ids[attr(ref, 'r:id')])
        if idx:
            # a section's type says how it starts, so it is each letter's first
            # section that has to begin on a new page
            _start_on_new_page(first(letter, 'w:sectPr') or sect)
            if numbering:
                numbering.restart(letter)
        new_body += letter.c
        if idx < len(contexts) - 1:
            new_body.append(El('w:p', [], [El('w:pPr', [], [sect])]))
        else:
            new_body.append(sect)
    if not contexts and final_sect:
        new_body.append(clone(final_sect))
    body.c = new_body
    _strip_comments(main_root)
    parts[tpl.main_path] = serialize_xml(main_root)
    if tpl.parts.get(rels_at):
        parts[rels_at] = serialize_xml(rel_root)
    parts[CONTENT_TYPES] = serialize_xml(ct_root)
    for np in notes + ([numbering] if numbering else []):
        parts[np.path] = serialize_xml(np.root)
    _finish_package(parts, tpl)
    return pack_office(tpl, parts)


def _open_notes(tpl, rels):
    """The template's own notes are taken out, to be replaced by each letter's filled copies."""
    found = {r.type: r.full for r in rels if r.type in NOTE_KINDS and tpl.parts.get(r.full)}
    out = []
    for kind, tag in NOTE_KINDS.items():
        if kind not in found:
            continue
        root = parse_xml(tpl.parts[found[kind]])
        holder = first(root, 'w:' + kind)
        originals = find_all(parse_xml(tpl.parts[found[kind]]), tag)
        if holder:
            holder.c = [n for n in holder.c if not is_el(n, tag) or test('separator|continuation', attr(n, 'w:type') or '', 'i')]
        out.append(_Notes(found[kind], tag, root, originals))
    return out


def _copy_notes(np, letter, ctx):
    holder = first(np.root, np.tag + 's')
    for ref in find_all(letter, np.tag + 'Reference'):
        original = next((n for n in np.originals if attr(n, 'w:id') == attr(ref, 'w:id')), None)
        if not original:
            continue
        copy = clone(original)
        process_part(copy, ctx.but(drop=lambda p: None))
        set_attr(copy, 'w:id', str(np.next_id))
        set_attr(ref, 'w:id', str(np.next_id))
        np.next_id += 1
        holder.c.append(copy)


def _copy_header(tpl, r, number, ctx, parts, rel_list, types):
    """A header or footer filled for one letter; returns the id the letter refers to it by."""
    root = parse_xml(tpl.parts[r.full])
    _fill(root, ctx)
    path = sub1(r'\.xml$', f'-{number}.xml', r.full)
    parts[path] = serialize_xml(root)
    own_rels = tpl.parts.get(rels_path(r.full))
    if own_rels:
        parts[rels_path(path)] = own_rels
    new_id = f'rIdYnh{r.type[0]}{number}x{r.id}'
    rel_list.c.append(El('Relationship', [['Id', new_id], ['Type', f'{DOC_REL}/{r.type}'], ['Target', path.removeprefix('word/')]]))
    types.c.append(El('Override', [['PartName', '/' + path], [
        'ContentType', f'application/vnd.openxmlformats-officedocument.wordprocessingml.{r.type}+xml']]))
    return new_id


# ---------------------------------------------------------------- reading text back

def docx_paragraphs(data):
    """The paragraphs of a Word file as plain text: the body, then headers, footers and notes.

    Any link address that still holds a placeholder comes last.
    """
    entries = read_zip(data).entries
    out = []
    for pattern in (r'^word\/document\.xml$', r'^word\/(header|footer|footnotes|endnotes)[^/]*\.xml$'):
        for name, body in entries:
            if test(pattern, name):
                out += [''.join(map(run_text, find_all(p, 'w:r'))) for p in find_all(parse_xml(from_utf8(body)), 'w:p')]
    for name, body in entries:
        if test(r'^word\/_rels\/.*\.rels$', name):
            targets = [attr(r, 'Target') or '' for r in find_all(parse_xml(from_utf8(body)), 'Relationship')]
            out += [re.sub('(?i)%7B', '{', re.sub('(?i)%7D', '}', t)).replace('%20', ' ') for t in targets if test(r'%7B%7B|\{\{', t, 'i')]
    return out


def labels_per_sheet(tpl):
    """How many people one label sheet takes: one more than its Next Record fields."""
    root = parse_xml(tpl.parts[tpl.main_path])
    return 1 + sum(1 for p in find_all(root, 'w:p') for f in paragraph_fields(inline_tokens(p))[0] if f.instruction().type == 'NEXT')
