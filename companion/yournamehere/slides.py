"""PowerPoint (.pptx) templates.

Certificates and name badges are often designed as slides. Placeholders are
typed into the text; each person gets their own filled copy of the slides.
"""
import re

from .fields import has_each, names_a_column, typed_fields
from .jslike import test, to_number
from .templates import Context, FieldCollector, Segment, Template, context_snippet, replace_across, set_text
from .textio import UserError, from_utf8, read_zip
from .word import CONTENT_TYPES, DOC_REL, first, open_package, pack_office, part_rels, rels_path
from .xmltree import El, attr, child, children, clone, find_all, is_el, keep, parse_xml, serialize_xml, text_of

MAIN = 'ppt/presentation.xml'


def _segments(p):
    segs, text = [], ''
    for r in p.c:
        if is_el(r, 'a:r'):
            for t in children(r, 'a:t'):
                s = text_of(t)
                segs.append(Segment(t, r, len(text), s))
                text += s
        elif is_el(r, 'a:br') or is_el(r, 'a:fld'):
            text += '\x02'
    return segs, text


def _expand_each(root, ctx, rows):
    def filled(x, row):
        holder = El('#document', [], [clone(x)])
        process_slide(holder, ctx.but(rows=None, value=lambda ref: ctx.value(ref, row)))
        return holder.c[0]

    def walk(node):
        out = []
        for x in node.c:
            if is_el(x) and x.n in ('a:tr', 'a:p') and has_each(''.join(map(text_of, find_all(x, 'a:t')))):
                out += [filled(x, row) for row in rows]
                continue
            if is_el(x):
                walk(x)
            out.append(x)
        node.c = out
    walk(root)


def process_slide(root, ctx):
    """Fill (or, with ctx.scan, just find) the placeholders on one slide."""
    if ctx.rows and not ctx.scan:
        _expand_each(root, ctx, ctx.rows())
    for p in find_all(root, 'a:p'):
        segs, text = _segments(p)
        matches = [(m, ref) for m, ref in typed_fields(text) if ref.syntax != 'square' or ctx.is_known(ref.name)]
        if ctx.scan:
            for m, ref in matches:
                ctx.found(ref, context_snippet(text, m.start(), m.end()))
            continue
        blanks = 0
        for m, ref in reversed(matches):
            r = ctx.value(ref)
            blanks += r.empty
            replace_across(segs, m.start(), m.end(), r.text, set_text)
        if blanks:
            _tidy_gaps(segs)
        for s in segs:
            if '\n' in s.text:
                _split_run(p, s)


def _tidy_gaps(segs):
    after_space = True
    for s in segs:
        t = re.sub(' {2,}', ' ', s.text)
        if after_space:
            t = t.lstrip(' ')
        if t != s.text:
            set_text(s, t)
        if t:
            after_space = t.endswith(' ')


def _split_run(p, seg):
    """Line breaks inside a value become PowerPoint's own."""
    props = child(seg.run, 'a:rPr')
    out = []
    for i, piece in enumerate(seg.text.split('\n')):
        if i:
            out.append(El('a:br', [], [clone(props)] if props else []))
        out.append(El('a:r', [], ([clone(props)] if props else []) + [El('a:t', [], [piece] if piece else [])]))
    at = p.c.index(seg.run)
    p.c[at:at + 1] = out


def read_pptx_template(name, data):
    zf, parts, binary = open_package(name, data, 'Remove the password in PowerPoint and save a copy.')
    if not parts.get(MAIN):
        raise UserError(f'{name} is cut short or damaged. Save it again from where it came from.' if zf.damaged
                        else f'{name} is not a PowerPoint file this page can read.')
    if zf.damaged:
        raise UserError(f'{name} is cut short or damaged: parts of the slides are missing. Save it again from where it came from.')
    rels = {r.id: r.full for r in reversed(part_rels(parts, MAIN))}
    paths = [rels.get(attr(s, 'r:id')) for s in find_all(parse_xml(parts[MAIN]), 'p:sldId')]
    tpl = Template('pptx', name, parts=parts, binary=binary, main_path=MAIN, data=data, slides=[p for p in paths if p and parts.get(p)])
    if not tpl.slides:
        raise UserError(f'{name} has no slides in it.')
    if len(tpl.slides) > 1:
        tpl.notes.append(f'Everyone gets all {len(tpl.slides)} slides. Take out any that are not part of the certificate or badge.')
    tpl.fields = scan_pptx(tpl)
    return tpl


def scan_pptx(tpl):
    found = FieldCollector()
    for path in tpl.slides:
        process_slide(parse_xml(tpl.parts[path]), Context(
            scan=True, is_known=lambda n: names_a_column(n, tpl.known_columns or []),
            found=lambda ref, snippet: found.add(ref, snippet, 'slide')))
    tpl.has_each = found.has_each
    return found.list()


def merge_slide(tpl, path, ctx):
    root = parse_xml(tpl.parts[path])
    process_slide(root, ctx)
    return serialize_xml(root)


def merge_pptx(tpl, ctx):
    return pack_office(tpl, {**tpl.parts, **{path: merge_slide(tpl, path, ctx) for path in tpl.slides}})


def combine_pptx(tpl, contexts):
    """One deck with everyone's slides in order.

    The template's slides become the first person's; the rest are added as new
    slides sharing its pictures.
    """
    parts = dict(tpl.parts)
    pres, ct, rel_root = (parse_xml(parts[p]) for p in (MAIN, CONTENT_TYPES, rels_path(MAIN)))
    slide_list, types, rel_list = first(pres, 'p:sldIdLst'), first(ct, 'Types'), first(rel_root, 'Relationships')
    next_id = max([256] + [int(to_number(attr(s, 'id'))) for s in find_all(slide_list, 'p:sldId')]) + 1
    # sections name slides by id, which would no longer add up
    keep(pres, lambda x: not (is_el(x, 'p:ext') and find_all(x, 'p14:sectionLst')))
    for i, ctx in enumerate(contexts):
        for s, path in enumerate(tpl.slides):
            if i == 0:
                parts[path] = merge_slide(tpl, path, ctx)
                continue
            file = f'ppt/slides/slide-p{i + 1}-{s + 1}.xml'
            parts[file] = merge_slide(tpl, path, ctx)
            own = tpl.parts.get(rels_path(path))
            if own:
                r = parse_xml(own)
                holder = first(r, 'Relationships')
                holder.c = [x for x in holder.c if not (is_el(x, 'Relationship') and test(r'\/(notesSlide|comments)$', attr(x, 'Type') or ''))]
                parts[rels_path(file)] = serialize_xml(r)
            rid = f'rIdYnh{i + 1}x{s + 1}'
            rel_list.c.append(El('Relationship', [['Id', rid], ['Type', f'{DOC_REL}/slide'], ['Target', file.removeprefix('ppt/')]]))
            types.c.append(El('Override', [['PartName', '/' + file], ['ContentType', 'application/vnd.openxmlformats-officedocument.presentationml.slide+xml']]))
            slide_list.c.append(El('p:sldId', [['id', str(next_id)], ['r:id', rid]]))
            next_id += 1
    parts[MAIN], parts[CONTENT_TYPES], parts[rels_path(MAIN)] = map(serialize_xml, (pres, ct, rel_root))
    return pack_office(tpl, parts)


def pptx_paragraphs(data):
    """The text of each slide's paragraphs, for checks."""
    return [''.join(map(text_of, find_all(p, 'a:t'))) for name, body in read_zip(data).entries
            if test(r'^ppt\/slides\/[^/]+\.xml$', name) for p in find_all(parse_xml(from_utf8(body)), 'a:p')]
