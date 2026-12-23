"""The run: who is in and why, what every field becomes for every person, and what would go wrong."""
import datetime
import json
import re
from collections import Counter
from dataclasses import dataclass, field

from .fields import (ValueContext, format_value, field_key, has_each, make_ref, match_fields, match_score, parse_typed_field,
                     resolve_value, has_source, virtual_kind)
from .jslike import head_units, number_text, sub, sub1, test, trim, units
from .layout import box_text, font_label, layout_text, missing_chars
from .lists import apply_edits, build_list, fold_accents, read_list_file, tidy_people, valid_email
from .mail import fill_text, parse_address_list, render_email, scan_text_fields
from .slides import combine_pptx, merge_pptx, scan_pptx
from .templates import Context, FieldUse
from .textio import UserError, b64decode, from_utf8
from .values import parse_number
from .word import combine_docx, labels_per_sheet, merge_docx, scan_fields
from .xmltree import decode_entities


def template_label(name):
    s = sub(r'[-_]+', ' ', sub1(r'\.[a-z0-9]+$', '', name or 'document', 'i'))
    return trim(sub(r'\s+', ' ', s))


def default_settings():
    return {
        'tidyNames': True, 'tidyEmails': True, 'dropTests': True, 'dropDuplicates': True,
        'dateOrder': 'dmy', 'date': datetime.date.today().isoformat(),
        'pattern': '{{Name}} - {{Document}}', 'layout': 'by-document', 'emailFrom': '',
        'filter': None, 'groupBy': None, 'skip': None,
    }


class Run:
    """A list, its templates and the choices made about them."""

    def __init__(self, people_list, templates, settings=None, overrides=None, include=None, edits=None):
        self.list = apply_edits(people_list, edits)
        self.templates = templates
        self.settings = {**default_settings(), **(settings or {})}
        self.overrides = overrides or {}
        self.include = include or {}
        self.tidy = tidy_people(self.list, self.settings)
        self.columns = self.list.column_names()


@dataclass
class CollectedField:
    """A field across all the templates that use it."""
    name: str
    key: str
    templates: list = field(default_factory=list)
    snippets: list = field(default_factory=list)
    count: int = 0
    optional: bool = True
    bare: bool = False
    group: str = None


@dataclass
class Entry:
    """What happens to one row of the list."""
    id: int
    person: object
    included: bool
    reason: str
    number: int = 0
    issues: list = field(default_factory=list)
    values: dict = field(default_factory=dict)
    files: list = field(default_factory=list)       # {template, folder, name}
    email: dict = None                              # {to, ok, subject}


@dataclass
class Plan:
    mapping: dict
    fields: list
    templates: list
    roles: object
    people: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    proof: list = field(default_factory=list)
    uses_each: bool = False

    def included(self):
        return [e for e in self.people if e.included]

    def email_template(self):
        return next((t for t in self.templates if t.kind == 'email'), None)

    def documents(self):
        return [t for t in self.templates if t.kind != 'email']


# ---------------------------------------------------------------- fields

def fields_of(tpl, columns):
    """Fields of one template, scanned again when the list's columns change.

    Square brackets and content controls only count when they name a column.
    """
    key = '\x01'.join(columns)
    if tpl.scanned_for == key:
        return tpl.fields
    tpl.known_columns = columns
    if tpl.kind == 'docx':
        tpl.fields = scan_fields(tpl)
    elif tpl.kind == 'pptx':
        tpl.fields = scan_pptx(tpl)
    elif tpl.kind == 'email':
        tpl.fields = scan_text_fields([tpl.subject, tpl.to, tpl.cc, tpl.text, decode_entities(tpl.html)], columns)
    else:
        tpl.fields = scan_text_fields([b.get('text') for b in tpl.boxes], columns)
        for f in tpl.fields:
            f.parts = ['box']
        seen = {f.key for f in tpl.fields}
        for ff in tpl.form:
            k = field_key(ff.name)
            if k not in seen:
                seen.add(k)
                tpl.fields.append(FieldUse(ff.name, k, 1, parts=['form'], bare=True))
    tpl.scanned_for = key
    return tpl.fields


def collect_fields(templates, columns):
    by_key = {}
    for t in templates:
        for f in fields_of(t, columns):
            g = by_key.setdefault(f.key, CollectedField(f.name, f.key))
            g.templates.append(t.id)
            g.count += f.count
            g.bare = g.bare or f.bare
            g.snippets += [{'template': t.id, **s} for s in f.snippets][:3 - len(g.snippets)]
            if f.plain:
                g.optional = False
            g.group = f.group or g.group
    return list(by_key.values())


class PersonValue:
    """How one person fills a field: (ref) for their own values, (ref, row) for one of their rows."""

    def __init__(self, run, plan, person, number):
        self.person = person
        self.context = value_context(run, plan, number)
        self.columns = run.columns

    def __call__(self, ref, row=None):
        return resolve_value(ref, self.person, self.context, row)

    def rows(self):
        return self.person.rows or [self.person.values]


def value_context(run, plan, number):
    return ValueContext(plan.mapping, run.tidy.roles, run.settings['date'], number, run.settings['dateOrder'],
                        {c.name: c.date_order for c in run.list.columns if c.date_order})


# ---------------------------------------------------------------- file names

def file_safe(s):
    s = sub(r'\s+', ' ', sub(r"[^\p{L}\p{M}\p{N} ._'’-]+", ' ', s))
    return trim(head_units(s.strip(' .'), 90))


def unique_name(base, ext, used):
    """base.ext, or base 2.ext and so on when that name is taken."""
    name, k = f'{base}.{ext}', 2
    while name.lower() in used:
        name = f'{base} {k}.{ext}'
        k += 1
    used.add(name.lower())
    return name


def folder_for(settings, tpl, person, number):
    """The folder a person's file goes in: one for each document, or one for each person."""
    if settings['layout'] == 'by-person':
        return file_safe(person.label) or f'Person {number}'
    return file_safe(plural_label(tpl, 2)) or 'Files'


def plural_label(tpl, n):
    return tpl.label if n == 1 or tpl.label.lower().endswith('s') else tpl.label + 's'


def file_name_for(pattern, person, value_of, doc_label, number, ext, used):
    def fill(m):
        ref = parse_typed_field(m[1], 'braces')
        if ref.key == 'name':
            return person.label
        if ref.key == 'document':
            return doc_label
        if ref.key in ('number', 'no'):
            return format_value(str(number), ref.format)
        return value_of(ref).text
    base = sub(r'\{\{\s*([^{}]+?)\s*\}\}', fill, pattern or '{{Name}} - {{Document}}')
    return unique_name(file_safe(base) or f'{doc_label} {number}', ext, used)


# ---------------------------------------------------------------- the plan

def _issue(level, code, text, **more):
    return {'level': level, 'code': code, 'text': text, **more}


def _run_issues(run, plan):
    """Problems with the run as a whole."""
    by_id = {t.id: t for t in plan.templates}
    issues = []
    for f in plan.fields:
        if has_source(plan.mapping[f.key]):
            continue
        if f.optional:
            issues.append(_issue('info', 'unmatched', f'{f.name} has no column, so that part of the {f.group.lower() if f.group else "form"} stays blank.', field=f.name))
        else:
            where = ' and '.join(by_id[t].label for t in f.templates)
            issues.append(_issue('error', 'unmatched', f'«{f.name}» is in the {where} but no column in the list matches it, so it would be blank for everyone. Pick a column for it.', field=f.name))
    email = plan.email_template()
    if email and not plan.roles.email and not test(r'@|\{\{|«|<<', email.to):
        issues.append(_issue('error', 'no-email-column', 'The list has no email address column, so there is nobody to send the emails to.'))
    for t in plan.templates:
        issues += [_issue('info', 'template-note', n, template=t.id) for n in t.notes]
    for t in plan.templates:
        issues += [_issue('warn', 'template-warning', f'{t.label}: {n}', template=t.id) for n in t.warnings]
    issues += [_issue('info', 'list-note', n) for n in run.list.notes]
    issues += [_issue('info', 'shared-email', n) for n in run.tidy.notes]
    plan.uses_each = any(t.has_each or (t.kind == 'email' and has_each(t.text)) or any(has_each(b.get('text')) for b in t.boxes or [])
                         for t in plan.templates)
    if plan.uses_each and not run.settings['groupBy']:
        issues.append(_issue('warn', 'each-ungrouped', 'A template repeats a line for {{each}} row, but everyone is getting one letter per row. Choose “One letter for each” on sheet A2 to put a person’s rows together.'))
    return issues


def _who_is_in(run, plan, p):
    """Whether a person is in the run, and why not."""
    included, reason = not p.held, p.held_note if p.held else ''
    skip = run.settings['skip']
    if included and skip and already_done(skip, p, plan.roles):
        included, reason = False, f"already in {skip.get('name') or 'the last run'}"
    choice = run.include.get(str(p.id))
    if choice is True:
        included, reason = True, ''
    if choice is False:
        included, reason = False, 'left out by you'
    return included, reason


def _field_issues(plan, e, value_of):
    def read(text):
        """The words around a gap, with this person's other details in place."""
        return fill_text(text, value_of, None, value_of.columns)

    for f in plan.fields:
        m = plan.mapping[f.key]
        if m.get('derive') == 'sum':
            cells = [r.get(m['from']) or '' for r in value_of.rows()]
            odd = [v for v in cells if v and parse_number(v) is None]
            if odd:
                e.issues.append(_issue('warn', 'not-added', f"“{'” and “'.join(odd)}” in {m['from']} is not a number, so it is not in the total.", field=f.name))
        r = resolve_value(make_ref(f.name), e.person, value_of.context)
        e.values[f.key] = r.text
        if not r.empty or not has_source(m) or f.optional:
            continue
        if not f.bare:
            e.issues.append(_issue('info', 'fallback', f'No {f.name}, so the fallback wording is used.', field=f.name))
        elif f.snippets:
            sn = f.snippets[0]
            e.issues.append(_issue('warn', 'blank', f"No {f.name}: “{read(sn['before'])}___{read(sn['after'])}”", field=f.name))
        else:
            e.issues.append(_issue('warn', 'blank', f'No {f.name}.', field=f.name))


def _email_issues(run, plan, e, value_of):
    msg = render_email(plan.email_template(), value_of, run.columns)
    to = msg.to or (e.person.values[plan.roles.email] if plan.roles.email else '')
    addresses = parse_address_list(to)
    ok = bool(addresses) and all(valid_email(a.address) for a in addresses)
    e.email = {'to': to, 'ok': ok, 'subject': msg.subject}
    if not to:
        e.issues.append(_issue('warn', 'no-email', 'No email address, so no email draft. The files are still made.'))
    elif not ok:
        e.issues.append(_issue('warn', 'bad-email', f'“{to}” does not look like a working email address, so no email draft.'))


def plan_run(run):
    """Work out the whole run before anything is made."""
    templates = [t for t in run.templates if t.use]
    # two templates with one name would write over each other
    labels = set()
    for t in templates:
        base, k = t.label or template_label(t.name), 2
        t.label = base
        while t.label.lower() in labels:
            t.label, k = f'{base} {k}', k + 1
        labels.add(t.label.lower())
    fields = collect_fields(templates, run.columns)
    plan = Plan(match_fields([f.name for f in fields], run.list, run.overrides), fields, templates, run.tidy.roles)
    plan.issues = _run_issues(run, plan)
    documents = [t for t in plan.documents() if not t.has_next]
    used = {}       # file names already taken, folder by folder
    number = 0
    for p in run.tidy.people:
        e = Entry(p.id, p, *_who_is_in(run, plan, p))
        plan.people.append(e)
        if not e.included:
            continue
        number += 1
        e.number = number
        value_of = PersonValue(run, plan, p, number)
        _field_issues(plan, e, value_of)
        for t in documents:
            folder = folder_for(run.settings, t, p, number)
            name = file_name_for(run.settings['pattern'], p, value_of, t.label, number, t.kind, used.setdefault(folder.lower(), set()))
            e.files.append({'template': t.id, 'folder': folder, 'name': name})
        if plan.email_template():
            _email_issues(run, plan, e, value_of)
        for c in run.tidy.changes:
            if c['row'] == p.n and c['why'] != 'spaces':
                e.issues.append(_issue('info', 'tidied', f"{c['column']}: “{c['from']}” written as “{c['to']}”", field=c['column']))
    _count(run, plan)
    plan.proof = proof_picks(plan, run)
    return plan


def _count(run, plan):
    inc, out = plan.included(), [e for e in plan.people if not e.included]
    good = sum(1 for e in inc if e.email and e.email['ok'])
    plan.counts = {
        'rows': len(plan.people), 'included': len(inc), 'held': len(out),
        'skipped': sum(1 for e in out if e.reason.startswith('already in ')),
        'heldTests': sum(1 for e in out if e.person.held == 'test'),
        'grouped': sum(1 for e in plan.people if e.person.held == 'grouped'),
        'heldDuplicates': sum(1 for e in out if e.person.held == 'duplicate'),
        'emails': good, 'noEmail': len(inc) - good if plan.email_template() else 0,
        **_count_warnings(inc),
        'errors': sum(1 for i in plan.issues if i['level'] == 'error'),
        'tidied': len({c['row'] for c in run.tidy.changes if c['why'] != 'spaces'}),
    }


def _count_warnings(inc):
    each = [sum(1 for i in e.issues if i['level'] == 'warn') for e in inc]
    return {'warnings': sum(each), 'peopleWithWarnings': sum(1 for n in each if n)}


def proof_picks(plan, run):
    """The three people most likely to come out wrong, to look at first."""
    inc = plan.included()
    if not inc:
        return []
    picks = {}
    name_cols = {c.name for c in run.list.columns if c.kind == 'name'}
    name_key = next((f.key for f in plan.fields if {plan.mapping[f.key].get('column'), plan.mapping[f.key].get('orColumn')} & name_cols), None)

    def name_of(e):
        return e.values.get(name_key) or e.person.label

    def pick(test_entry, why):
        e = next((e for e in inc if e.id not in picks and test_entry(e)), None)
        if e and len(picks) < 3:
            picks[e.id] = why

    def has_issue(e, name, value):
        return any(i[name] == value for i in e.issues)

    longest = max(inc, key=lambda e: units(name_of(e)))
    picks[longest.id] = f'the longest name ({len(name_of(longest))} letters)'
    worst = next((e for e in inc if has_issue(e, 'level', 'warn')), None)
    pick(lambda e: e is worst, 'something is missing for them')
    pick(lambda e: any(re.search('[^\x00-\x7F’‘“”–\u2014£€]', v) for v in e.values.values()), 'letters with accents')
    pick(lambda e: has_issue(e, 'code', 'tidied'), 'their name was tidied')
    pick(lambda e: has_issue(e, 'code', 'fallback'), 'the fallback wording is used')
    for _ in inc[:3]:
        pick(lambda e: True, 'first in the list')
    return [{'id': i, 'why': why} for i, why in picks.items()]


# ---------------------------------------------------------------- making files

def merge_context(run, plan, entries):
    """A merge context for one person, or a sheet of people that Word's Next Record fields step through."""
    at = [0]
    notes = []

    def now():
        return entries[at[0]] if at[0] < len(entries) else None

    def number():
        return now().number if now() else 0

    def step():
        at[0] += 1
    return Context(
        value=lambda ref, row=None: resolve_value(ref, now() and now().person, value_context(run, plan, number()), row),
        rows=lambda: (now().person.rows or [now().person.values]) if now() else [],
        number=number, date=lambda: run.settings['date'], next=step,
        note=lambda m: None if m in notes else notes.append(m), notes=notes,
        is_known=lambda n: any(match_score(n, c) >= 0.6 for c in run.columns) or bool(virtual_kind(field_key(n))) or field_key(n) in plan.mapping)


def office_file_for(run, plan, tpl, entry):
    """One person's Word or PowerPoint file, and notes about it."""
    ctx = merge_context(run, plan, [entry])
    return (merge_pptx if tpl.kind == 'pptx' else merge_docx)(tpl, ctx), ctx.notes


def combined_office_file(run, plan, tpl):
    """Everyone in one file, and how many label sheets it took (None when it is not labels)."""
    inc = plan.included()
    if tpl.has_next:
        per = labels_per_sheet(tpl)
        sheets = [merge_context(run, plan, inc[k:k + per]) for k in range(0, len(inc), per)]
        return combine_docx(tpl, sheets), len(sheets)
    contexts = [merge_context(run, plan, [e]) for e in inc]
    return (combine_pptx if tpl.kind == 'pptx' else combine_docx)(tpl, contexts), None


def leftovers(paragraphs):
    """Anything that still looks like a placeholder after merging."""
    return list(dict.fromkeys(m for p in paragraphs for m in re.findall(r'\{\{[^{}]*\}?\}?|«[^«»]*»?|<<[^<>]*>?>?', p)))


def email_for(run, plan, entry):
    msg = render_email(plan.email_template(), PersonValue(run, plan, entry.person, entry.number), run.columns)
    if not msg.to and plan.roles.email:
        msg.to = entry.person.values[plan.roles.email]
        msg.to_name = entry.person.label if entry.person.label != msg.to else ''
    msg.sender = run.settings['emailFrom'] or msg.sender
    return msg


# ---------------------------------------------------------------- the last run

def read_log(name, data):
    """Read a merge log from an earlier run: who it already made things for."""
    log = build_list(read_list_file(name, data).sheets[0].rows)
    result, who, email, why = (next((c for c in log.column_names() if c.lower() == want), None) for want in ('result', 'name', 'email', 'why'))
    if not result or not who:
        raise UserError(f'{name} is not a merge log from this page (it needs Name and Result columns).')
    # people left out last time because an even earlier run covered them still count
    done = [r.values for r in log.records if test('^(made|sent|draft)', trim(r.values[result]), 'i') or why and r.values[why].startswith('already in ')]
    addresses = [trim(v[email]).lower() if email else '' for v in done]
    return {'name': name, 'count': len(done), 'emails': list(dict.fromkeys(filter(None, addresses))),
            'names': list(dict.fromkeys(plain_name(v[who]) for v, a in zip(done, addresses) if not a))}


def plain_name(s):
    return trim(sub(r'[^\p{L}\p{M}\p{N}]+', ' ', fold_accents(s).lower()))


def already_done(skip, p, roles):
    email = p.values[roles.email].lower() if roles.email else ''
    if email:
        return email in (skip.get('emails') or [])
    return plain_name(p.label) in (skip.get('names') or [])


# ---------------------------------------------------------------- files that already exist

def match_files(names, plan, run):
    """Match files (invoices, photos, tickets) to people by what each file is called.

    A cell that names the file counts, then a value only they have such as an
    invoice number, their email address, or their whole name. Everybody in the
    list is considered, so a file for someone left out is not handed to a
    namesake.
    """
    everyone = [(e, {c: plain_name(e.person.values[c]) for c in run.columns}) for e in plan.people if e.person.held not in ('grouped', 'duplicate', 'test')]
    counts = Counter((c, v) for _, plain in everyone for c, v in plain.items())

    def fit(e, plain, base, stem):
        """How well a file fits a person, as (rank, why): 3 for the file's name or a reference, 2 the address, 1 the whole name."""
        words = f' {stem} '
        column = next((c for c in run.columns if e.person.values[c] and trim(e.person.values[c]).lower() == base.lower()), None) or next(
            (c for c, v in plain.items() if units(v) >= 4 and re.search('[0-9]', v) and counts[c, v] == 1 and f' {v} ' in words), None)
        if column:
            return 3, f'the {column} column'
        name = plain_name(e.person.label)
        local = e.person.values[plan.roles.email].split('@')[0] if plan.roles.email else ''
        address = plain_name(local)
        if (re.search('[0-9._-]', local) and local.lower() in base.lower() and units(address) > 3 and f' {address} ' in words
                and not name.startswith(address + ' ')):
            return 2, 'their email address'
        if ' ' in name and (f' {name} ' in words or f" {' '.join(reversed(name.split(' ')))} " in words):
            return 1, 'their name'
        return 0, ''

    by_person, unmatched = {}, []
    for file in names:
        base = sub1(r'^.*[\\/]', '', file)
        stem = plain_name(sub1(r'\.[a-z0-9]{1,5}$', '', base, 'i'))
        fits = [(e, *fit(e, plain, base, stem)) for e, plain in everyone]
        top = max((rank for _, rank, _ in fits), default=0)
        best = [(e, why) for e, rank, why in fits if rank == top and rank]
        if top == 1:
            # Ann Lee Smith.pdf is not Ann Lee's: a longer name takes in the shorter ones inside it
            called = {e.id: f' {plain_name(e.person.label)} ' for e, _ in best}
            best = [(e, why) for e, why in best if not any(n != called[e.id] and called[e.id] in n for n in called.values())]
        if len(best) == 1 and best[0][0].included:
            by_person.setdefault(best[0][0].id, []).append({'file': file, 'why': best[0][1]})
        else:
            unmatched.append({'file': file, 'why': f'is for {best[0][0].person.label}, who is not in this run' if len(best) == 1
                              else f'fits {len(best)} people' if best else 'fits nobody in this list'})
    return {'byPerson': by_person, 'unmatched': unmatched, 'without': [e.id for e in plan.included() if e.id not in by_person]}


# ---------------------------------------------------------------- CSV out

def csv_cell(v):
    s = str(v)
    return '"' + s.replace('"', '""') + '"' if test(r'[",\r\n]|^\s|\s$', s) else s


def csv_line(cells):
    return ','.join(map(csv_cell, cells)) + '\r\n'


def merge_log_csv(plan, made):
    """made: {entry id: {files, email}} for what was really written."""
    out = '\ufeff' + csv_line(['Row in list', 'Name', 'Email', 'Result', 'Why', 'Files', 'Email draft', 'Things to check'])
    for e in plan.people:
        m = made.get(e.id, {})
        email = e.email['to'] if e.email else plan.roles.email and e.person.values[plan.roles.email] or ''
        out += csv_line([e.person.n, e.person.label, email, 'made' if e.included else 'left out', '' if e.included else e.reason,
                         '; '.join(m['files'] if 'files' in m else [f['name'] for f in e.files]), m.get('email', ''),
                         ' | '.join(i['text'] for i in e.issues if i['level'] != 'info')])
    return out


def tidied_list_csv(run, plan):
    out = '\ufeff' + csv_line(run.columns + ['Merge result'])
    for e in plan.people:
        out += csv_line([e.person.values[c] for c in run.columns] + ['made' if e.included else 'left out: ' + e.reason])
    return out


# ---------------------------------------------------------------- PDF boxes and forms

def check_pdf_fits(run, plan, fonts):
    """Fit every person's text into the boxes of each PDF template.

    Notes what had to shrink, what does not fit, and letters the chosen font
    lacks. fonts is a pdf.FontShelf.
    """
    for t in plan.templates:
        if t.kind != 'pdf':
            continue
        for e in plan.included():
            value_of = PersonValue(run, plan, e.person, e.number)
            for b in t.boxes:
                text = box_text(b, value_of, run.columns)
                if not trim(text):
                    continue
                lay = layout_text(text, b, fonts.metrics(b.get('font')))
                shown = text.replace('\n', ', ')
                size = number_text(lay.size)
                if lay.missing:
                    e.issues.append(_issue('warn', 'missing-letters', f"{font_label(b.get('font'), fonts.custom)} on the {t.label} has no {' '.join(lay.missing)}, so “{text}” would print with gaps. Choose Archivo for that box.", template=t.id))
                if not lay.fits:
                    e.issues.append(_issue('warn', 'too-long', f'“{shown}” does not fit its box on the {t.label}, even at {size} pt. Make the box wider or allow a smaller size.', template=t.id))
                elif lay.shrunk:
                    e.issues.append(_issue('info', 'shrunk', f"“{shown}” is set at {size} pt instead of {number_text(b.get('size') or 12)} pt so it fits the {t.label}.", template=t.id))
    for t in plan.templates:
        for e in plan.included() if t.form else []:
            for f, text in _form_texts(run, plan, t, e):
                problem = text and _form_problem(f, text, t.label, fonts.metrics('archivo'))
                if problem:
                    e.issues.append(_issue('warn', *problem, template=t.id))
    plan.counts.update(_count_warnings(plan.included()))
    plan.proof = proof_picks(plan, run)


def _form_texts(run, plan, tpl, entry):
    """The form's own fields with this person's text. A field nothing is joined to keeps whatever the form already says."""
    context = value_context(run, plan, entry.number)
    return [(f, resolve_value(make_ref(f.name), entry.person, context).text) for f in tpl.form if has_source(plan.mapping.get(field_key(f.name)))]


def _form_problem(f, text, label, metrics):
    """What would go wrong with some text in a form field, as (code, words)."""
    if f.type == 'text':
        missing = missing_chars(metrics, text)
        if f.max_length and units(text) > f.max_length:
            return 'too-long', f'“{text}” is longer than the {f.max_length} letters the form allows for {f.name}, so that field stays empty.'
        if missing:
            return 'missing-letters', f"The form's font has no {' '.join(missing)}, so “{text}” would print with gaps in {f.name}. Use a text box with your own font there instead."
    elif f.type in ('dropdown', 'radio') and _form_option(f, text) is None:
        return 'no-option', f'“{text}” is not one of the choices for {f.name} on the {label}, so it is left as the form has it.'
    elif f.type == 'other':
        return 'unsupported', f'{f.name} on the {label} is a kind of form field this page cannot fill.'
    return None


def form_values(run, plan, tpl, entry):
    """Values for a PDF form's own fields, by the field's name. What a field cannot take is left out."""
    out = {}
    for f, text in _form_texts(run, plan, tpl, entry):
        if f.type == 'checkbox':
            out[f.name] = test(r'^(yes|y|true|1|x|✓|ticked|checked|on)$', trim(text), 'i')
        elif f.type in ('dropdown', 'radio'):
            option = _form_option(f, text)
            if option is not None:
                out[f.name] = option
        elif f.type == 'text' and not (f.max_length and units(text) > f.max_length):
            out[f.name] = text
    return out


def _form_option(f, text):
    """The form's own choice that this text means."""
    want = plain_name(text)
    return next((o for o in f.options if o == text), next((o for o in f.options if plain_name(o) == want), None)) if want else None


# ---------------------------------------------------------------- project files

def read_project(data):
    """A project saved by the browser app, with its files unpacked."""
    try:
        j = json.loads(from_utf8(data))
    except ValueError:
        raise UserError('That project file is damaged: it is not valid JSON.') from None
    if not isinstance(j, dict) or j.get('app') != 'your-name-here':
        raise UserError('That is not a project file saved by this page.')

    def unpack(f):
        return (f.get('name') or '', b64decode(f['data'])) if f and f.get('data') else None
    return {
        'list': unpack(j.get('list')), 'sheet': j.get('sheet'), 'headerRow': j.get('headerRow'),
        'templates': [{**t, 'data': b64decode(t['data']) if t.get('data') else None} for t in j.get('templates') or []],
        **{k: [f for f in map(unpack, j.get(k) or []) if f] for k in ('fonts', 'own', 'shared')},
        **{k: j.get(k) or {} for k in ('overrides', 'settings', 'include', 'edits')},
    }
