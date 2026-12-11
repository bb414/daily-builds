"""Record reference scheduling values from py-fsrs 3.1.0 (FSRS-5) for the tests.

Háček's scheduler works in whole days. This script drives the reference
implementation with the same day-by-day reviews and writes what it decided
(state, stability, difficulty, days until the next review) to
tests/fixtures/fsrs-reference.json. Both the browser model and the Python
companion are tested against that file, so neither needs py-fsrs installed.

Only needed when the fixture is regenerated:
    pip install fsrs==3.1.0
    python tools/make_fsrs_fixture.py
"""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fsrs  # py-fsrs 3.1.0

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fsrs-reference.json"
STATE = {0: "new", 1: "learning", 2: "review", 3: "relearning"}


def run_sequence(steps):
    """steps: list of (day, rating). Same-day steps are minutes apart."""
    sched = fsrs.FSRS()
    card = fsrs.Card()
    base = datetime(2026, 1, 5, tzinfo=timezone.utc)
    out = []
    hour = 0
    last_day = None
    minute = 0
    for day, rating in steps:
        if day != last_day:
            hour += 1  # each new day starts an hour later, so whole-day gaps floor correctly
            minute = 0
            last_day = day
        else:
            minute += 1
        now = base + timedelta(days=day, hours=hour, minutes=minute)
        card, log = sched.review_card(card, fsrs.Rating(rating), now)
        out.append({
            "day": day,
            "grade": rating,
            "state": STATE[int(card.state)],
            "stability": card.stability,
            "difficulty": card.difficulty,
            "scheduled_days": card.scheduled_days,
            "lapses": card.lapses,
        })
    return out


def make_steps(rng):
    """A plausible review history: learning steps on day 0, then reviews when due."""
    steps = []
    day = 0
    sched = fsrs.FSRS()
    card = fsrs.Card()
    base = datetime(2026, 1, 5, tzinfo=timezone.utc)
    hour = 0
    for _ in range(rng.randint(4, 9)):
        hour += 1
        minute = 0
        while True:
            grade = rng.choices([1, 2, 3, 4], weights=[2, 2, 6, 1])[0]
            now = base + timedelta(days=day, hours=hour, minutes=minute)
            card, _log = sched.review_card(card, fsrs.Rating(grade), now)
            steps.append((day, grade))
            minute += 1
            if card.state == fsrs.State.Review:
                break
        # come back on the due day, sometimes late
        day += max(1, card.scheduled_days) + rng.choice([0, 0, 0, 1, 3])
    return steps


def main():
    rng = random.Random(20261211)
    cases = []
    fixed = [
        [(0, 3), (0, 3), (3, 3), (12, 3), (40, 3)],
        [(0, 1), (0, 1), (0, 3), (1, 3), (5, 1), (5, 3), (6, 3)],
        [(0, 4), (8, 2), (15, 3), (60, 4)],
        [(0, 2), (0, 3), (2, 2), (4, 3), (9, 1), (9, 2), (9, 3), (11, 3)],
    ]
    for steps in fixed:
        cases.append({"steps": steps, "expect": run_sequence(steps)})
    for _ in range(16):
        steps = make_steps(rng)
        cases.append({"steps": steps, "expect": run_sequence(steps)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "py-fsrs 3.1.0 (FSRS-5 default parameters, desired retention 0.9)",
        "cases": cases,
    }, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(cases)} cases to {OUT}")


if __name__ == "__main__":
    main()
