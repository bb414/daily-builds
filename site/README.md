# The portfolio website

This folder builds a public website from the projects in this repository: a home page with an index of every daily build, searchable and grouped by topic, a Projects page for larger projects and hackathon entries, a list by month, an about page, and a page for each build or project with tabs to **try it** (the real app, embedded and running in the visitor's browser), read **how it works** (its README), read its **findings** (if it has a FINDINGS.md) and step through a **screenshot tour**. A project with no app gets the tour instead, so visitors still see what it does.

It rebuilds itself. Every daily build adds a row to the table in the main README, and that change to `main` starts the workflow in `.github/workflows/site.yml`, which builds the site and publishes it with GitHub Pages. It also runs once a day as a backstop, and you can run it by hand from the Actions tab ("Build the portfolio site", then "Run workflow").

## Adding a larger project

Larger projects and hackathon entries have their own table at the end of the main README, under "Larger projects and hackathons", and their own branches named `project/<name>`. Add one row per project, newest first, directly below that table's separator line:

```
| 2026-03-14 | Steer Clear | One sentence on what it does | Pfizer hackathon (winner) | Python, React | [project/steer-clear](https://github.com/bb414/daily-builds/tree/project/steer-clear) |
```

The builder reads a project branch exactly as it reads a build branch: the README, the screenshots in `docs/`, the app if there is one at `app/index.html` (or another `.html` file in `app/`, otherwise visitors get the tour) and FINDINGS.md. The Event column is shown above the project's name, with a Winner badge when it contains the word "winner"; a trailing "(winner)" is folded into the badge. Projects are not numbered and stay out of the daily count, the index, the list by month and the calendar. Each one gets a page at `project/<name>/`, and the home page shows the three newest above the index. Until the table has a row, the Projects page says that larger projects and hackathon work will appear there.

The site publishes the apps, screenshots, example outputs and write-ups, and links to the source code on GitHub rather than copying it.

## Switching it on

GitHub Pages hosts the site for free from a public repository.

1. In this repository, open **Settings**, scroll to the bottom of **General** and, under "Danger Zone", choose **Change visibility** and make the repository **public**.
2. Open **Settings**, then **Pages**. Under "Build and deployment", set **Source** to **GitHub Actions**.
3. Open the **Actions** tab, choose "Build the portfolio site" and click **Run workflow**.

The site then appears at `https://bb414.github.io/daily-builds/`, and every new build appears on it automatically. Until Pages is switched on, the workflow still builds and tests the site but skips publishing, with a note in the run's summary.

Because the repository is public, every project page has a "View the code" button and links in the write-ups that point at code open it on GitHub. Set `"public": false` under `repo` in `site.json` if the repository ever goes private again; the site then hides those links.

## Changing what it says

Everything you might want to edit is in `site.json`:

- `name`, `title`, `tagline`, `how`, `about`, `footer`, `projectNote`: the words on the site.
- `projectsIntro`, `projectsEmpty`, `projectsNote`: the words on the Projects page, the line it shows while there are no larger projects, and the note at the foot of each project page.
- `links`: links shown on the about page (add LinkedIn, for example).
- `featured`: up to three build branches shown under "Start with these". Change these to your favourites.
- `categories`: the topics. A project goes in the first topic whose keywords appear in its Theme in the index, so new themes sort themselves.
- `categoryOverrides`: put a project in a different topic, for example `"build/2026-11-24-range-finder": "consulting"`.
- `taglines`: replace a project's one-line hook, for example `"build/2026-11-24-ai-act-triage": "Where does your AI system sit under the EU AI Act?"`.

## How it looks

A plain, white archive, laid out like an exhibition catalogue: near-black text, hairline rules, one typeface (Instrument Sans, bundled in `static/fonts` with its SIL Open Font License in `OFL.txt`, so the site makes no outside requests) and one restrained accent colour, a deep vermilion (`--accent` in `static/style.css`), used for the current tab, links on hover, the calendar and the Winner badge. Topics are quiet grey labels.

The home page opens with the title, a line about the projects and a few plain facts, then the newest build and three favourites, then the index: every daily build as one row with its number, date, a small thumbnail, its name, a one-line description and its topic, with search, a topic filter, sorting and a grid view for browsing by picture. The topics and the year-long calendar, which fills in one day at a time, come last. Each thumbnail is the top-left corner of the project's first screenshot, cropped plainly. Nothing moves except quiet colour changes on hover, and those are switched off for visitors who ask their system for reduced motion. Every page works at phone width without sideways scrolling.

## Building it on your own computer

```bash
git fetch --depth=1 origin '+refs/heads/build/*:refs/remotes/origin/build/*' '+refs/heads/project/*:refs/remotes/origin/project/*'
pip install -r site/requirements.txt
python site/build_site.py --out _site --cache .site-cache
python -m unittest discover -s site -p "test_*.py"
```

Then preview it through a local web server, for example `python -m http.server -d _site 8000` and http://localhost:8000 (browsers refuse to load the bundled font from a file opened directly). The `--cache` folder keeps shrunk screenshots between builds, so later builds take about a second.

## Growing to thousands of projects

The home page index shows 50 builds at a time and filters the rest in the browser. Screenshots are resized and compressed as they are published, which keeps each project to well under 1 MB, so the site stays under GitHub Pages' 1 GB limit for well over a thousand projects. The builder prints the site's size every time and warns if it passes 800 MB.
