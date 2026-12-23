"""A whole season at once: many lists, one run file, and a page that sums it up."""
import html
from dataclasses import dataclass
from pathlib import Path

from .job import LIST_ENDINGS, open_list, plan_job
from .lists import file_ext
from .output import make_files, plural, write_folder
from .run import file_safe, template_label, unique_name
from .textio import UserError


@dataclass
class Outcome:
    """What came of one list."""
    file: str
    folder: str
    job: object = None
    made: object = None
    error: str = ''


def list_files(folder):
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise UserError(f'{folder} is not a folder.')
    found = sorted(p for p in folder.iterdir() if p.is_file() and file_ext(p.name) in LIST_ENDINGS and not p.name.startswith(('.', '~')))
    if not found:
        raise UserError(f"There are no lists in {folder}. Lists end in {', '.join('.' + e for e in LIST_ENDINGS)}.")
    return found


def run_season(folder, source, out, choices, want, to_pdf, overwrite, say):
    """Make every list in the folder into its own output folder. A list that cannot be read does not stop the rest."""
    outcomes, used = [], set()
    out = Path(out).expanduser()
    for path in list_files(folder):
        name = file_safe(path.stem) or 'List'
        name = unique_name(name, 'x', used)[:-2]
        o = Outcome(path.name, name)
        outcomes.append(o)
        try:
            source.people_list = open_list(path)
            source.name = template_label(path.name)
            o.job = plan_job(source, *choices)
            o.made = make_files(o.job, want, to_pdf)
            write_folder(o.made, out / name, overwrite)
            say(f"{path.name}: {plural(o.job.plan.counts['included'], 'person', 'people')}, {o.job.plan.counts['held']} held back, in {name}")
        except UserError as e:
            o.error = str(e)
            say(f'{path.name}: not made. {e}')
    report = out / 'Season summary.html'
    out.mkdir(parents=True, exist_ok=True)
    report.write_text(summary_page(outcomes, source.templates), encoding='utf-8')
    return outcomes, report


STYLE = """
:root { color-scheme: light dark; --paper: #f7f8fb; --sheet: #fff; --ink: #16243a; --soft: #55637a; --line: #d3dae6; --mark: #b3213f; }
@media (prefers-color-scheme: dark) { :root { --paper: #10192a; --sheet: #18243a; --ink: #e9eef7; --soft: #a9b6cb; --line: #33425e; --mark: #ff8fa3; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 16px/1.5 Archivo, system-ui, sans-serif; }
main { max-width: 68rem; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }
h1 { font-size: 2rem; line-height: 1.15; margin: 0 0 .5rem; } h2 { font-size: 1.3rem; margin: 0; } h3 { font-size: 1rem; margin: 1.25rem 0 .4rem; }
p { margin: .3rem 0; } .soft { color: var(--soft); } .mark { color: var(--mark); }
section { background: var(--sheet); border: 1px solid var(--line); border-radius: 6px; padding: 1.25rem; margin-top: 1.25rem; }
.wide { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: .92rem; font-variant-numeric: tabular-nums; }
th, td { text-align: left; vertical-align: top; padding: .4rem .75rem .4rem 0; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
th { color: var(--soft); font-weight: 600; border-top: 0; white-space: nowrap; } td.n, th.n { text-align: right; }
a { color: inherit; }
@media print { section { break-inside: avoid-page; } }
"""


def _table(head, rows, numbers=()):
    def cells(tag, row):
        return ''.join(f'<{tag}{" class=n" if i in numbers else ""}>{c}</{tag}>' for i, c in enumerate(row))
    return (f'<div class="wide"><table><thead><tr>{cells("th", head)}</tr></thead><tbody>'
            + ''.join(f'<tr>{cells("td", r)}</tr>' for r in rows) + '</tbody></table></div>')


def _list_section(at, o):
    e = html.escape
    title = f'<section id="list-{at}"><h2>{e(o.file)}</h2>'
    if o.error:
        return f'{title}<p class="mark">Not made. {e(o.error)}</p></section>'
    plan, made = o.job.plan, o.made
    parts = [title, f'<p class="soft">In the folder {e(o.folder)}: {e("; ".join(made.lines) or "the merge log only")}.</p>']
    wrong = [i['text'] for i in plan.issues if i['level'] != 'info'] + made.problems
    parts += [f'<p class="mark">{e(w)}</p>' for w in wrong]
    people = []
    for x in plan.included():
        got = made.people[x.id]
        checks = [i['text'] for i in x.issues if i['level'] == 'warn']
        files = got['files'] + ([got['email']] if got.get('email') else [])
        people.append((x.person.n, e(x.person.label), '<br>'.join(map(e, files)) or 'in the combined file', '<br>'.join(f'<span class="mark">{e(c)}</span>' for c in checks)))
    if people:
        parts += ['<h3>Who got what</h3>', _table(('Row', 'Name', 'Files', 'To check'), people, (0,))]
    held = [(x.person.n, e(x.person.label), e(x.reason)) for x in plan.people if not x.included]
    if held:
        parts += ['<h3>Held back</h3>', _table(('Row', 'Name', 'Why'), held, (0,))]
    return ''.join(parts) + '</section>'


def summary_page(outcomes, templates):
    e = html.escape
    good = [o for o in outcomes if not o.error]
    total = sum(o.job.plan.counts['included'] for o in good)
    held = sum(o.job.plan.counts['held'] for o in good)
    rows = []
    for i, o in enumerate(outcomes):
        c = o.job.plan.counts if not o.error else None
        link = f'<a href="#list-{i}">{e(o.file)}</a>'
        rows.append((link, c['included'], c['held'], c['emails'], c['peopleWithWarnings']) if c else (link, '<span class="mark">not made</span>', '', '', ''))
    failed = len(outcomes) - len(good)
    return ('<!DOCTYPE html>\n<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>Season summary</title><style>{STYLE}</style></head><body><main>'
            f'<h1>{plural(total, "person", "people")} across {plural(len(good), "list")}</h1>'
            f'<p class="soft">Made with {e(", ".join(t.name for t in templates))}. {held or "Nobody"} held back'
            + (f'; <span class="mark">{plural(failed, "list")} could not be used</span>' if failed else '') + '.</p>'
            '<section>' + _table(('List', 'Made for', 'Held back', 'Email drafts', 'People to check'), rows, (1, 2, 3, 4)) + '</section>'
            + ''.join(_list_section(i, o) for i, o in enumerate(outcomes)) + '</main></body></html>\n')
