"""Fair hearing: run a judged case or pitch competition fairly, offline.

The model (``fair_hearing.model``) mirrors the browser app's src/model.js
function by function: it reads sign-up and judges exports, finds conflicts of
interest, makes the draw, reads score sheets and ranks teams while allowing for
tough and lenient judges.

The command line, python -m fair_hearing, adds the companion's own jobs: check,
draw (with a folder of itineraries and calendars per person), collect, results,
feedback and stress. Run python -m fair_hearing --help for details.
"""

from . import model

__all__ = ["model"]
