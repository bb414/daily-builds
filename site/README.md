# The portfolio website

This folder builds a public website from the projects in this repository: a home page with an index of every daily build, searchable and grouped by topic, a Projects page for larger projects and hackathon entries, a list by month, an about page, and a page for each build or project with tabs to **try it** (the real app, embedded and running in the visitor's browser), read **how it works** (its README), read its **findings** (if it has a FINDINGS.md) and step through a **screenshot tour**. A project with no app gets the tour instead, so visitors still see what it does.

It rebuilds itself. Every daily build adds a row to the table in the main README, and that change to `main` starts the workflow in `.github/workflows/site.yml`, which builds the site and publishes it with GitHub Pages. It also runs once a day as a backstop, and you can run it by hand from the Actions tab ("Build the portfolio site", then "Run workflow").

## Adding a larger project

Larger projects and hackathon entries have their own table at the end of the main README, under "Larger projects and hackathons", and their own branches named `project/<name>`. Add one row per project, newest first, directly below that table's separator line:

```
| 2026-03-14 | Steer Clear | One sentence on what it does | Pfizer hackathon (winner) | Python, React | [project/steer-clear](https://github.com/bb414/daily-builds/tree/project/steer-clear) |
```

The builder reads a project branch exactly as it reads a build branch: the README, the screenshots in `docs/`, the app if there is one at `app/index.html` (or another `.html` file in `app/`, otherwise visitors get the tour) and FINDINGS.md. The Event column is shown above the project's name, with a Winner badge when it contains the word "winner"; a trailing "(winner)" is folded into the badge. Projects are not numbered and stay out of the daily count, the index, the list by month and the calendar. Each one gets a page at `project/<name>/`, and the home page shows the three newest above the index. The Projects page gives each one its full sentence from the table and up to three more of its screens; with no app to run, a project's own page opens on the tour. Until the table has a row, the Projects page says that larger projects and hackathon work will appear there.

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

- `intro`: who you are, in one sentence, beside the headline on the home page.
- `name`, `title`, `tagline`, `how`, `about`, `footer`, `projectNote`: the words on the site. `aboutTitle` is the headline of the about page.
- `projectsIntro`, `projectsEmpty`, `projectsNote`: the words on the Projects page, the line it shows while there are no larger projects, and the note at the foot of each project page.
- `goesOnline`: the exact words shown under a tool that can look something up online. Every other build says that nothing put into it is sent anywhere, so add a line here for any new tool that makes a request.
- `links`: links shown on the about page and in the footer (add LinkedIn, for example).
- `featured`: up to three build branches shown under "Three to start with". Change these to your favourites.
- `needs`: the buttons under the headline on the home page. A build appears under every need whose keywords appear in its Theme.
- `categories`: the topics. A project goes in the first topic whose keywords appear in its Theme in the index, so new themes sort themselves.
- `searchWords`: other words people might type for a build ("merge" for One PDF, please).
- `pictures` and `paints`: screenshots kept in `site/pictures`, and a hut colour, for a branch with no screenshots of its own.
- `categoryOverrides`: put a project in a different topic, for example `"build/2026-11-24-range-finder": "consulting"`.
- `taglines`: replace a project's one-line hook (about 60 characters fits a hut without being cut), for example `"build/2026-11-24-ai-act-triage": "Where does your AI system sit under the EU AI Act?"`.

## How it looks

A seafront. Every build is a painted beach hut with its own screenshot for doors, standing on a promenade with the downs behind and turquoise railings in front, lit from the upper left. The page starts in the sky and ends at the sea. The headline and names are set in Paytone One and everything else in Instrument Sans, both bundled in `static/fonts` with their SIL Open Font License in `OFL.txt`, so the site makes no outside requests.

Each hut is painted with the strongest colour in its own screenshot, nudged until dark or white lettering reads on it at 4.5 to 1 or better. The same paint is used on the project's own page, in the list when you point at a row, and in the year at the foot of the home page. Nobody has to choose a colour (though `paints` can): `paint_for()` in `build_site.py` does it, so a new build turns up already painted.

The home page opens with the title, a search box and a row of plain needs ("Fix or send a file", "Sort out money"). Both filter the huts on the front as you type or press, and the full list further down with them. The search ignores little words and endings, so "I need to sign a PDF" works, puts the best match first, and shows the closest builds when nothing has every word. The list has a topic filter, sorting and a view as rows of huts. A project's page puts its name on its own paint in two slim rows, about 145 pixels with the site's own bar, with the working app straight underneath, across the whole width.

The front can be walked with a thumb, a trackpad or sideways wheel (Shift and the wheel on a plain mouse), by pulling it with the mouse, with the two buttons, or from the keyboard: it is one stop, the arrow keys, Home and End move from hut to hut, and Tab goes on past it. An ordinary downward wheel always scrolls the page. With scripts off the huts keep a scroll bar, and the search and filters are not shown.

As you scroll or walk along the front, the hills, clouds and railings move at different speeds. That is switched off for visitors who ask their system for reduced motion, and nothing waits for it to appear. Every page works at phone width without sideways scrolling.

## Building it on your own computer

```bash
git fetch --depth=1 origin '+refs/heads/build/*:refs/remotes/origin/build/*' '+refs/heads/project/*:refs/remotes/origin/project/*'
pip install -r site/requirements.txt
python site/build_site.py --out _site --cache .site-cache
python -m unittest discover -s site -p "test_*.py"
```

Then preview it through a local web server, for example `python -m http.server -d _site 8000` and http://localhost:8000 (browsers refuse to load the bundled font from a file opened directly). The `--cache` folder keeps shrunk screenshots between builds, so later builds take about a second.

## Growing to thousands of projects

The seafront holds the 24 newest builds, or the first 24 that match a search. The list shows 24 at a time (12 on a phone) and filters the rest in the browser. Screenshots are resized and compressed as they are published, which keeps each project to well under 1 MB, so the site stays under GitHub Pages' 1 GB limit for well over a thousand projects. The builder prints the site's size every time and warns if it passes 800 MB.
