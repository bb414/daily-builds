"""The command line: python -m fair_hearing <command>.

Each command calls one function in fair_hearing.jobs and prints the result
with fair_hearing.report. Run any command with --help for its options.
"""

import argparse
import sys

from . import jobs as J
from . import model as M
from . import report as R

DESCRIPTION = """\
Fair hearing companion: the same model as the browser app, on the command line.

Commands, in the order you would use them:
  check     read the sign-up export, the judges list and any score sheets, and list every issue
  draw      make the draw and write the order of play, calendars and one itinerary per person
  stress    before the day, test how well the draw lets the results allow for tough judges
  collect   merge a folder of judges' score sheets (any layouts) into one file the app reads
  results   standings, who goes through and why, judge tendencies and sheets to check
  feedback  one printable feedback page per team
  repair    on the day: a team withdraws or a judge cannot come, arrives late or leaves early;
            mend the draw and write the messages to send
  series    after several rounds: one ranking across them, allowing for each judge and for how
            hard each round was, with the top teams selected

Run "python -m fair_hearing <command> --help" for each command's options.
"""


class _InOrder(argparse.Action):
    """Collects repeated options of several kinds into one list, in the order given."""

    def __call__(self, parser, namespace, values, option_string=None):
        ops = list(getattr(namespace, self.dest, None) or [])
        ops.append((self.const, values))
        setattr(namespace, self.dest, ops)


def _inputs(p, scores=True):
    g = p.add_argument_group("inputs (a project file, or a teams and a judges CSV)")
    g.add_argument("--project", metavar="FILE.json", help="a project saved by the app (Save project)")
    g.add_argument("--teams", metavar="CSV", help="the sign-up export: one row per team or one row per person")
    g.add_argument("--judges", metavar="CSV", help="the judges list: names, organisations, availability, conflicts")
    g.add_argument("--team-column", action="append", default=[], metavar="FIELD=HEADING",
                   help='say which heading holds a field when it is not recognised, e.g. --team-column "team=Crew"; '
                        'fields: team, institution, members, person, first, last, email, contact, availability, timestamp; '
                        'use FIELD= (nothing after =) to ignore a column')
    g.add_argument("--judge-column", action="append", default=[], metavar="FIELD=HEADING",
                   help='the same for the judges list; fields: name, organisation, email, role, availability, from, until, conflicts, maxSessions')
    if scores:
        g.add_argument("--scores", nargs="+", metavar="FILE_OR_FOLDER",
                       help="score sheets: files, or folders of .csv, .tsv and .txt files (these replace any in the project)")


def build_parser():
    ap = argparse.ArgumentParser(prog="python -m fair_hearing", description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", metavar="<command>", help=argparse.SUPPRESS)
    fmt = argparse.RawDescriptionHelpFormatter

    p = sub.add_parser("check", help="list every issue in the inputs", formatter_class=fmt, description=(
        "Read the teams, the judges and any score sheets exactly as the app does, and list every issue,\n"
        "grouped by file: Fix (an error), Check (a warning) and Note. Then list the conflicts of interest\n"
        "found and a one-line summary. Exits with 1 if anything needs fixing, otherwise 0.\n\n"
        "Files may be UTF-8 (with or without a byte order mark), UTF-16 or Windows-1252. Excel workbooks\n"
        "are refused: save them as CSV first."),
        epilog="examples:\n  python -m fair_hearing check --teams signups.csv --judges judges.csv\n"
               "  python -m fair_hearing check --project day.fairhearing.json --scores sheets/")
    _inputs(p)

    p = sub.add_parser("draw", help="make the draw and write every file the day needs", formatter_class=fmt, description=(
        "Make a conflict-free draw of teams into rooms and slots with judge panels, exactly as the app does,\n"
        "print the draw's problems in words and the order of play, and (with --out) write: project.json\n"
        "(open it in the app), order-of-play.csv, everything.ics, conflict-register.csv, score-template.csv,\n"
        "mail-merge-teams.csv, mail-merge-judges.csv, and teams/<name>.txt and .ics and judges/<name>.txt\n"
        "and .ics for every person. A project that already has a draw keeps it (so the files match what\n"
        "people were sent) unless you add --redraw or change something the draw depends on."),
        epilog="examples:\n  python -m fair_hearing draw --project day.json --out handouts\n"
               "  python -m fair_hearing draw --teams t.csv --judges j.csv --event \"Winter Case Challenge\" \\\n"
               "      --date 5/12/2026 --rooms \"Room A,Room B,Room C\" --start 13:00 --tries 20 --out handouts")
    _inputs(p)
    g = p.add_argument_group("format")
    g.add_argument("--format", dest="format_path", metavar="FORMAT.json", help="format settings as JSON, merged over the project's (or the defaults)")
    g.add_argument("--event", help="the event name")
    g.add_argument("--date", help="the date, UK or ISO (5/12/2026 or 2026-12-05)")
    g.add_argument("--rooms", metavar='"Room A,Room B"', help="the heat rooms, separated by commas")
    g.add_argument("--start", metavar="13:00", help="when the first heat starts")
    g.add_argument("--panel", type=int, metavar="N", help="judges on each heats panel")
    g.add_argument("--seed", type=int, metavar="N", help="the seed for the draw (the same seed always gives the same draw)")
    g.add_argument("--tries", type=int, default=1, metavar="N", help="try seeds SEED to SEED+N-1 and keep the lowest penalty (default 1)")
    g.add_argument("--break", dest="breaks", action="append", metavar="AFTER:MINUTES[:LABEL]",
                   help="a break in the heats, such as 3:20:Tea after the third slot (repeat for more; replaces the project's breaks)")
    g.add_argument("--redraw", action="store_true", help="make a new draw even though the project already has one (otherwise it is kept)")
    g = p.add_argument_group("output")
    g.add_argument("--out", metavar="DIR", help="the folder to write everything into")
    g.add_argument("--stamp", metavar="20261201T090000Z", help="DTSTAMP for the calendars, so output is reproducible (default: now, in UTC)")

    p = sub.add_parser("collect", help="merge a folder of score sheets into one file the app reads", formatter_class=fmt, description=(
        "Read every .csv, .tsv and .txt file in FOLDER (sorted by name) as score sheets in any layout: one\n"
        "column per criterion, one row per criterion, totals, or a team-by-judge grid. Report each file, any\n"
        "judge and team that appear in more than one file, and the chase list of sheets the draw expects but\n"
        "nobody sent. The merged file has the columns Judge, Team, Round, one per criterion, Total, Out of,\n"
        "Comments and Source file. Without --out it goes to standard output and the report to standard error."),
        epilog="example:\n  python -m fair_hearing collect sheets/ --project day.json --out merged.csv --chase chase.csv --save-project day-scored.json")
    p.add_argument("folder", metavar="FOLDER", help="the folder of score sheets")
    p.add_argument("--project", required=True, metavar="FILE.json", help="the project the sheets belong to (for teams, judges, rubric and draw)")
    p.add_argument("--out", metavar="CSV", help="where to write the merged sheet")
    p.add_argument("--chase", metavar="CSV", help="where to write the chase list (Judge, Email, Team, Round, Room, Time)")
    p.add_argument("--save-project", metavar="FILE.json", help="write the project with the merged sheet as its only score file")

    p = sub.add_parser("results", help="standings, the decision in words, judge tendencies", formatter_class=fmt, description=(
        "Print the heats standings, who goes through and why (close calls, ties and how they were settled,\n"
        "and teams that go through only under some methods), each judge's tendency with a range, sheets\n"
        "worth checking, missing sheets and the final. Optionally write a CSV, Markdown or a printable HTML page."),
        epilog="example:\n  python -m fair_hearing results --project day.json --html results.html --csv results.csv")
    p.add_argument("--project", required=True, metavar="FILE.json", help="a project with score sheets")
    p.add_argument("--scores", nargs="+", metavar="FILE_OR_FOLDER", help="score sheets to use instead of the project's own (files, or folders of .csv, .tsv and .txt files)")
    p.add_argument("--method", choices=list(M.METHODS), help="how to rank: %s (default: the project's)" % "; ".join("%s = %s" % (k, v.lower()) for k, v in M.METHODS.items()))
    p.add_argument("--csv", metavar="OUT.csv", help="the heats results as CSV (and OUT-final.csv for the final, if there is one)")
    p.add_argument("--markdown", metavar="OUT.md", help="the report as Markdown")
    p.add_argument("--html", metavar="OUT.html", help="the report as one self-contained, printable HTML page")
    p.add_argument("--runs", type=int, default=200, metavar="N",
                   help="re-run the judging N times (same judges, their usual tendencies, today's disagreement) for each team's chance "
                        "of going through and of winning the final, as the app does (default 200; 0 skips it)")

    p = sub.add_parser("feedback", help="one printable feedback page per team", formatter_class=fmt, description=(
        "Write DIR/<team>.html for every team (its place, its marks against the median team, strengths,\n"
        "what to work on and its judges' comments), DIR/index.html linking them, and DIR/feedback.csv for a\n"
        "mail merge. Judges are shown as Judge 1, Judge 2 and so on unless --named (or the project says so)."),
        epilog="example:\n  python -m fair_hearing feedback --project day.json --out feedback")
    p.add_argument("--project", required=True, metavar="FILE.json", help="a project with score sheets")
    p.add_argument("--scores", nargs="+", metavar="FILE_OR_FOLDER", help="score sheets to use instead of the project's own (files, or folders of .csv, .tsv and .txt files)")
    p.add_argument("--out", required=True, metavar="DIR", help="the folder to write the pages into")
    p.add_argument("--named", action="store_true", help="show judges' names with their comments")

    p = sub.add_parser("stress", help="test the draw's design with invented competitions", formatter_class=fmt, description=(
        "Before the day: invent competitions on this draw (true team strengths, judges' tendencies and noise\n"
        "on every sheet), rank them as the app would and count how often the truly best teams go through,\n"
        "for each ranking method, with the panels as drawn and with fixed panels (every room keeps its\n"
        "first panel all day). The same seed always gives the same table."),
        epilog="example:\n  python -m fair_hearing stress --project day.json --runs 300 --csv stress.csv")
    p.add_argument("--project", required=True, metavar="FILE.json", help="a project with a draw")
    p.add_argument("--runs", type=int, default=300, help="how many competitions to invent (default 300)")
    p.add_argument("--spread", type=float, default=4.0, help="standard deviation of judges' tendencies, in points (default 4)")
    p.add_argument("--noise", type=float, default=6.0, help="standard deviation of the noise on each sheet, in points (default 6)")
    p.add_argument("--strength-sd", type=float, default=8.0, help="standard deviation of true team strengths around 65 (default 8)")
    p.add_argument("--seed", type=int, default=1, help="the random seed (default 1)")
    p.add_argument("--csv", metavar="OUT.csv", help="write the table as CSV")

    p = sub.add_parser("repair", help="changes on the day: mend the draw and say who to tell", formatter_class=fmt, description=(
        "On the day: apply withdrawals and judges' changes in the order given, then mend the draw as the\n"
        "app does: every team and judge stays where they are, judges who can no longer sit are taken off,\n"
        "and empty seats are filled by judges who are free. Prints the seats given, seats left empty, teams\n"
        "moved and the messages to send. Names are matched as on score sheets (Team Kestrel, Dr Ruth Calloway\n"
        "and small slips are fine); a name that could mean more than one person is refused. Exits with 1 if\n"
        "problems remain after the repair (such as a seat nobody free can fill), otherwise 0."),
        epilog='example:\n  python -m fair_hearing repair --project day.json --withdraw Tidewater --absent "Priya Natarajan" \\\n'
               '      --leaves "Tom Okonjo=14:30" --out changes --stamp 20261205T120000Z')
    p.add_argument("--project", required=True, metavar="FILE.json", help="a project with a draw")
    g = p.add_argument_group("changes (repeat any of them; they are applied in the order given)")
    g.add_argument("--withdraw", dest="ops", action=_InOrder, const="withdraw", metavar="TEAM", help="a team that has withdrawn")
    g.add_argument("--restore", dest="ops", action=_InOrder, const="restore", metavar="TEAM", help="a withdrawn team that is back after all")
    g.add_argument("--absent", dest="ops", action=_InOrder, const="absent", metavar="JUDGE", help="a judge who cannot come")
    g.add_argument("--leaves", dest="ops", action=_InOrder, const="leaves", metavar='"JUDGE=15:00"', help="a judge who has to leave early")
    g.add_argument("--arrives", dest="ops", action=_InOrder, const="arrives", metavar='"JUDGE=14:00"', help="a judge who arrives late")
    g.add_argument("--clear", dest="ops", action=_InOrder, const="clear", metavar="JUDGE", help="forget any change for a judge (back to their usual times)")
    g = p.add_argument_group("output")
    g.add_argument("--out", metavar="DIR", help="write project.json (the mended project), messages.csv, order-of-play.csv and fresh itineraries for the people affected")
    g.add_argument("--stamp", metavar="20261205T120000Z", help="DTSTAMP for the calendars, so output is reproducible (default: now, in UTC)")

    p = sub.add_parser("series", help="rank teams across several rounds and select the top", formatter_class=fmt, description=(
        "Fit all the rounds' heat score sheets together, as the app's Across rounds panel does: each team's\n"
        "strength, each judge's tendency and how hard each round was, so a team is not helped by an easy round\n"
        "or a generous judge, nor hurt by missing a round. Teams and judges are matched across rounds by name.\n"
        "Prints the rounds and how much harder each was than the easiest, the series table with the top\n"
        "selected and whether the last place is clear, the judges toughest first, any linking problem, and,\n"
        "for comparison, the top that simply averaging each team's plain round averages would have picked."),
        epilog="example:\n  python -m fair_hearing series round-1.json round-2.json round-3.json --top 4 --html series.html --csv series.csv")
    p.add_argument("rounds", nargs="+", metavar="ROUND.json", help="each round's project file (saved by the app), in the order they were held")
    p.add_argument("--top", type=int, default=4, metavar="N", help="how many teams to select (default 4)")
    p.add_argument("--shrink", type=float, default=2.0, metavar="K",
                   help="how strongly a judge's tendency is pulled towards none until they have marked enough sheets, "
                        "as the app's shrink setting (default 2; 0 turns it off)")
    p.add_argument("--csv", metavar="OUT.csv", help="the series table as CSV (the app's Download the series table)")
    p.add_argument("--markdown", metavar="OUT.md", help="the report as Markdown")
    p.add_argument("--html", metavar="OUT.html", help="the report as one self-contained, printable HTML page")
    return ap


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 2
    try:
        if args.command == "check":
            r = J.check(args.project, args.teams, args.judges, args.scores, args.team_column, args.judge_column)
            print(R.check_text(r))
            return r["exit_code"]
        if args.command == "draw":
            r = J.draw(args.project, args.teams, args.judges, args.scores, args.format_path, args.event, args.date, args.rooms, args.start,
                       args.panel, args.seed, args.tries, args.out, args.stamp, team_columns=args.team_column, judge_columns=args.judge_column,
                       breaks=args.breaks, redraw=args.redraw)
            print(R.draw_text(r))
            return 0
        if args.command == "collect":
            r = J.collect(args.folder, args.project, args.out, args.chase, args.save_project)
            if args.out:
                print(R.collect_text(r))
            else:
                sys.stdout.write(r["merged"])
                print(R.collect_text(r), file=sys.stderr)
            return 0
        if args.command == "results":
            r = J.results(args.project, args.method, args.csv, args.markdown, args.html, args.runs, scores=args.scores)
            print(R.results_text(r["doc"]))
            if r["written"]:
                print("\nWrote " + M.list_text(r["written"]) + ".")
            return 0
        if args.command == "feedback":
            r = J.feedback(args.project, args.out, args.named, scores=args.scores)
            print("Wrote %s, an index (%s) and %s." % (M.plural(len(r["pages"]), "feedback page"), r["index"], r["csv"]))
            return 0
        if args.command == "repair":
            r = J.repair(args.project, args.ops, args.out, args.stamp)
            print(R.repair_text(r))
            return r["exit_code"]
        if args.command == "series":
            r = J.series(args.rounds, args.top, args.shrink, args.csv, args.markdown, args.html)
            print(R.series_text(r["doc"]))
            if r["written"]:
                print("\nWrote " + M.list_text(r["written"]) + ".")
            return 0
        if args.command == "stress":
            r = J.stress(args.project, args.runs, args.spread, args.noise, args.strength_sd, args.seed, args.csv)
            print(R.stress_text(r))
            return 0
    except J.JobError as e:
        print("fair_hearing: %s" % e, file=sys.stderr)
        return 2
    return 2
