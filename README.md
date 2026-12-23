# Load bearing

**Can a workload warning light really keep a rugby squad fit, and could one season of using it ever prove that it works?**

Load bearing is a laboratory for a question every club with a training-load dashboard faces, and every organisation piloting a predictive AI tool faces too. An invented club, Hollowmere RFC, plays a season one day at a time: 36 players train, play, pick up knocks and strains, rehabilitate and come back. Each Thursday a "warning light" reads every player's recent workload and flags the ones it thinks are at risk, and the coach acts on it (or not). Because the simulation knows the hidden truth behind every injury, it can do what no real club can: score the light against the truth, replay a season with and without it on exactly the same luck, and show what a one-season pilot would have told the board.

There are two versions, built on the same model:

- **The browser app** (`app/index.html`). Double-click it: no installs, no internet connection, nothing sent anywhere. It plays a season and shows every player's week on an availability board, explains every injury, scores five warning lights against the same injuries, runs the pilot-season experiment, compares five ways of managing the squad, finds the best way to use the light for what a league point is worth to you, tests whether the verdict survives a different hidden truth, and analyses your own club's session logbook.
- **The Python companion** (`loadbearing/`). The same model, reproducing every number exactly, plus what a browser does less well: batch experiments with paired statistics, the trade-off across all five lights at once, the power of a trial across many clubs, how many pooled club-seasons it takes to estimate the spike effect, sweeps of any setting, fitting the Banister fitness-fatigue model to performance tests, analysing a logbook with an HTML report, and a self-contained report of the main analyses ([an example](docs/report.html)). Standard library only.

![The first screen: the question and its answer over a floodlit ground, with the posts on the try line and a warning lamp lit amber, then the eight pages and the clipboard](docs/season.png)

## Why it matters

The question behind these builds is why AI so often stalls at the pilot stage. A workload light is a small, well-documented example of the general problem:

- **AI adoption beyond the pilot.** The benefit of the light is a counterfactual (injuries that did not happen), the events are rare and the season-to-season noise is large. In the default club, acting on the light prevents about 2.4 injuries a season, but a season's count varies by about 5.5 either way, so a one-season pilot shows an improvement only 57% of the time and would need about 84 seasons in each arm to detect the effect reliably. It makes concrete the hard-to-measure benefits and unclear ROI often cited as blocking AI's scale-up.
- **Human-AI interaction and over-reliance.** 97% of the times the coach rests a flagged player, nothing happens in the next fortnight. That feels like the light working, whether or not it does.
- **Team and sports leadership.** Resting flagged players cuts days lost but costs about four league points a season and two of the first-choice XV in the season's last cup tie. The policy that loses the fewest days is not the one that wins the most matches.

The full argument, with numbers, is in [FINDINGS.md](FINDINGS.md).

## Open the app

Download the branch (on GitHub: **Code**, then **Download ZIP**), unzip it and double-click `app/index.html`. Or from a terminal:

```bash
open app/index.html        # macOS
xdg-open app/index.html    # Linux
start app\index.html       # Windows
```

The first screen answers the question: does the warning light work? With the opening settings the answer is a little, and proving it takes 84 seasons with the light and 84 without. The answer comes from the same study as the pilot season page and is worked out again whenever the clipboard changes: **No** if the 95% interval for injuries saved includes none, **A little** if it saves less than a fifth of them, **Yes** beyond that. The lamp on the touchline shows the same thing in red, amber or green. If the coach's policy does not use the light, the answer is for resting whoever it flags.

The page is a floodlit ground at night. The sections below the posts are ruled off by the lines of a pitch, the pages are shirts one to eight, and the coach's clipboard holds the settings. On a phone the clipboard and the longer tables fold away. It opens on a season already played. Its eight pages:

1. **The season.** One season, day by day, with the coach acting on the light as the clipboard says. A scoreboard of injuries, days lost, the league and the cup (a semi-final, then the final or a third-place play-off); the physio's note, which also replays the same season with the light ignored; an availability board of every player and every week (load, injuries, flags, results); a player file with daily load, fitness and fatigue, and his workload ratios; the inquest, which takes every injury in turn and shows the hidden factors behind it, what the light said the Thursday before, and whether resting that player for that one week would have avoided it (the season replayed on the same luck); availability through the season; the league table and every result.
2. **The warning light.** Thirty seasons with nobody acting on any flag, so five lights are scored against the same soft-tissue injuries: hits against false alarms (ROC curves), each light's score season by season, a scorecard, why the coupled and uncoupled ratios rank players identically but read "1.5" differently, and what the club's risk model learned.
3. **The pilot season.** The before-and-after comparison a club would actually run, against the true effect on the same luck: what one pilot reports, how many seasons a fair comparison needs, what the coach sees after each rest, and what the light costs in league points.
4. **Squad policies.** Pick the best, rest the flagged, cut training, planned rotation and pick on readiness, each over the same seasons with paired 95% intervals: injuries, days lost, points, league place, the first-choice XV in the last cup tie and how often the cup is won.
5. **The trade-off.** Every way the club could use its light (rest or cut training at each flag level), rotation at each streak length and picking on readiness, all over the same seasons. A slider sets how many player-days of injury a league point is worth; the page names the best option at that rate, the break-even rate of the clipboard's option, which options are efficient, and an order of merit, with the break-even line drawn on a chart of days saved against points lost.
6. **The hidden truth.** Would the verdict survive if the truth were different? Seven assumptions (how much load spikes cause injury and how common contact injuries are, which no club can see, and five choices a club makes: the seasons its risk model learns from, training effort, the training a rested player keeps, the pre-season and graded return) are each pushed low and high, one at a time, over the same seasons. A tornado chart shows which one moves the light's accuracy, the injuries it saves, the points it costs or its break-even rate the most; a map shows the same across spike effect and contact rate together.
7. **Your logbook.** Open or paste a session log (date, player, minutes and effort, or load, with injuries if you have them). The app works out every player's coupled, uncoupled and EWMA ratios, monotony and strain, this week's highest ratios, and, if injuries are recorded, whether the ratios anticipated them better than chance (a permutation test that slides each player's injuries round the season). It also fits a hazard model to the logbook to estimate how much load spikes raise soft-tissue risk in these players, with a 95% profile-likelihood interval: the one number the hidden-truth page shows the whole verdict turns on. The sample is a simulated season of 6,555 sessions, also in [`data/club_logbook.csv`](data/club_logbook.csv).
8. **How it works.** The machinery, the words used, what it leaves out and background reading.

The clipboard sets what the coach does, which light, its flag level, the pre-season, training effort, graded return after injury and which season to play. Under "The hidden truth" you can change what no real club can see: how strongly load spikes cause injury, how common contact injuries are, and the squad itself. The clipboard repeats the answer at its top, and a reset can be undone. The buttons at its foot copy a link that restores every setting, or save and load settings as a small JSON file. Logbook ratios can be downloaded as CSV.

![The availability board: one row per player and one column per week, shaded by load, with injuries, flags and results marked, and the player file below](docs/board.png)

![The inquest: every soft-tissue injury of the season with the hidden factors behind it, what the light said the Thursday before and whether a rest that week would have avoided it](docs/inquest.png)

![The warning light page: four lights and a perfect-knowledge ceiling scored against the same injuries, with ROC curves and single-season scores](docs/light.png)

![The pilot season page: the true effect against what one pilot reports, and the number of seasons a fair comparison would need](docs/pilot.png)

![The squad policies page: five ways to manage the squad on the same seasons, with paired differences and intervals](docs/policies.png)

![The trade-off page: every option as days saved against points lost, with the break-even line for the chosen worth of a league point](docs/tradeoff.png)

![The hidden truth page: how the light's value moves as each assumption is pushed low and high](docs/hidden.png)

![Your logbook: the sample logbook analysed, with the scorecard, a permutation test and the calibration of the spike effect](docs/logbook.png)

![The app on a phone](docs/phone.png)

## Run the Python companion

Python 3.10 or later, standard library only. From the project folder:

```bash
python3 -m loadbearing season --seed 6                  # one season, replayed with the light ignored
python3 -m loadbearing inquest --seed 6                 # why each injury happened, and could a rest have avoided it?
python3 -m loadbearing inquest --seasons 20 --policy none   # the same, totalled over 20 seasons
python3 -m loadbearing flags --seasons 30 --json results/flags.json
python3 -m loadbearing compare --seasons 30 --csv results/policies.csv
python3 -m loadbearing optimise --point-value 12 --all-lights   # every light, action and flag level
python3 -m loadbearing pilot --pairs 40                 # could a one-season pilot tell?
python3 -m loadbearing trial --clubs 4,8,16,32          # power of a trial across clubs
python3 -m loadbearing sweep --param spike --values 0,1,2,3,4
python3 -m loadbearing robustness --seasons 24 --map       # does the verdict survive a different truth?
python3 -m loadbearing logbook data/club_logbook.csv --report results/logbook.html --ratios-csv results/ratios.csv
python3 -m loadbearing fit data/club_logbook.csv          # how much do load spikes raise risk in this logbook?
python3 -m loadbearing fit --simulate 1,2,4,8,16         # how many club-seasons pin that down?
python3 -m loadbearing calibrate --logbook data/club_logbook.csv --tests data/jump_tests.csv --truth data/jump_truth.csv
python3 -m loadbearing report --out results/report.html
```

Every simulation command takes the app's settings (`--policy`, `--flag`, `--threshold`, `--budget`, `--preseason`, `--intensity`, `--no-graded-return`, `--spike`, `--contact-scale`, `--squad-seed`, `--history-seasons`) and defaults to the app's: rest anyone the risk model flags. `python3 -m loadbearing COMMAND --help` explains each one. The same command always prints the same numbers. On a two-core laptop the default runs take from under a second (`season`) to about half a minute (`compare`, `pilot`, `trial`, `report`) or a minute (`optimise`); `optimise --all-lights`, `inquest --seasons 20` and `robustness --seasons 24 --map` take a few minutes each. [FINDINGS.md](FINDINGS.md) ends with the command behind every number it quotes.

The data in `data/` comes from `python3 data/generate_logbook.py`, a seeded generator that rebuilds the files exactly: `club_logbook.csv` (one simulated season's 6,555 sessions with injuries, identical to the app's sample), `jump_tests.csv` (a countermovement-jump test every Monday for every fit player, made from each player's loads through a fitness-fatigue model with hidden parameters) and `jump_truth.csv` (those hidden parameters, so the calibration can be checked).

## Run the tests

```bash
node --test tests/js/model.test.js                       # the browser app's model, in Node.js
python3 -m unittest discover -s tests/python -t .        # the companion, and that both languages agree exactly
python3 -m unittest discover -s tests/ui -t .            # the app in headless Chromium
```

The Python tests take about two minutes and the browser tests about a minute and a half. The browser tests need Playwright for Python and its Chromium (`pip install playwright` then `python3 -m playwright install chromium`); without Playwright they are skipped.

The agreement test runs the JavaScript model in Node.js on dozens of cases (seasons under every policy and light, the trained risk model, every analysis, the logbook, the CSV and date helpers) and checks the Python port returns the same numbers, bit for bit.

## Which language does what

| Part | Language | Lines (roughly) | What it does |
|---|---|---|---|
| `app/index.html` | HTML, CSS, JavaScript | 3,900 (model 1,710, interface 1,630, styles 340, markup 190) | The whole app: model, eight pages, hand-drawn SVG charts and ground, embedded fonts |
| `loadbearing/model.py` | Python | 2,340 | The same model, number for number |
| `loadbearing/cli.py`, `experiments.py`, `calibrate.py`, `report.py` | Python | 2,450 | Eleven commands, the multi-club trial, the trade-off across lights, pooled calibration, Banister fitting, HTML reports |
| `data/generate_logbook.py` | Python | 160 | The seeded dataset |
| `tests/` | JavaScript, Python | 2,200 | Model, cross-language agreement, companion and browser tests |

The browser app is the version anyone can open: it does the main job on its own. The companion is for heavier, repeatable work: running hundreds of seasons, designing a trial, fitting a model to a club's own test data and writing reports.

## How it works

**A season.** Day 0 is the Monday of a six-week pre-season, preceded by four weeks of off-season training. Each player's session load is minutes times effort out of ten (session RPE), times a personal effort bias and a little daily noise. Fitness and fatigue are 42-day and 7-day running averages of load. Each Saturday in season the coach picks a matchday 23 by position, from the fit players (and, depending on the policy, leaving out flagged or long-serving players); out-of-position cover is penalised. Team strength is the starters' ability times their match-day readiness, and each match's margin comes from the strength gap, home advantage and luck. The other eleven invented clubs play each other, so there is a real league table.

**The hidden truth.** Every session carries a chance of a soft-tissue injury that rises when fatigue runs more than 10% ahead of fitness (a load spike), when a player is under-trained, older, back from injury within six weeks, or carries a hidden frailty; and a chance of a contact injury that depends mostly on match minutes and position. Injury lengths are drawn from skewed distributions; with graded return on, a player trains at 60% for ten days before he can be picked.

**The lights.** Every Thursday each fit player gets five scores from the logbook alone: the rolling ratio (last 7 days over the average week of the last 28, the coupled version, or of the 21 before them, the uncoupled one), the EWMA ratio (7-day over 28-day exponentially weighted averages), a logistic regression the club trains by Newton's method on its own previous two seasons (nine features, including the EWMA ratio, fitness base, week-on-week change, monotony, a recent return, earlier injuries, age, match minutes and position), and the perfect-knowledge ceiling (the true soft-tissue risk over the coming week if it repeats the last). Ratio lights fire at a threshold; the model and the ceiling flag the riskiest share of player-weeks, with the cut-off set on past seasons.

**Same luck.** Every random draw is fixed in advance by the season number, player and day, so the same season can be played under two policies and the difference is the policy alone. The pilot experiment contrasts this with what a club sees: one season without the light against a different season with it.

**Exact agreement.** Both languages use their own series-based `exp` and `log`, a seeded mulberry32 generator and the same order of every floating-point operation, which is why the Python port can match the browser bit for bit.

## Limitations

- Everything is invented: the club, players, league, injury mechanism and the size of every effect. The defaults are set so a season looks plausible for semi-professional rugby (about 30 time-loss injuries, 40% soft-tissue), not fitted to real data.
- How strongly load spikes cause injury is genuinely contested; the clipboard lets you change it, and the conclusions about evidence hold across the range, but the size of the benefit does not.
- The squad is fixed for a season, second-team injuries count alongside first-team ones, and matches come from a simple strength model.
- The risk model is deliberately the kind of model a single club could build. A vendor pooling many clubs could do better, though the perfect-knowledge ceiling limits how much.
- The logbook analysis is a screening aid for thinking about evidence, not a medical tool. It is not coaching or medical advice.

## What could come next

- A league-wide view: let several clubs analyse their logbooks locally and share only the fitted spike effect and its uncertainty, to show how quickly a governing body could pin it down without pooling anyone's data.
- Decisions under uncertainty about the hidden truth: choose the light's action by its expected value across the plausible spike effects, weighted by what the club's own logbook says, rather than at one assumed value.
- Smarter actions than resting: modified sessions targeted by position, or graded return lengths tuned by the model.
