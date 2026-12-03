"""Order day: plans a small shop's supplier orders from till exports, a stock count and a product list.

This package is a Python port of the browser app's model (src/model in the app's
source). order_day.model gives the same plan, sentences and exported files as the
app; order_day.dump prints them as JSON for checking the two against each other.

`python -m order_day` (run from the companion folder) is the command-line companion:
plan, weekly, merge, backtest and check. See order_day.cli.
"""

__version__ = '1.0.0'
