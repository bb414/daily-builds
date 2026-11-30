"""Selection night: the Python companion to the offline team-selection app.

``selection_night.model`` is a faithful port of the browser app's model (the
JavaScript block in app/index.html): reading squad lists and availability
replies, matching names, picking legal and fair squads, and producing team
messages, CSVs, calendars and the season record.

``python -m selection_night`` is a command-line tool built on it, with jobs the
browser app does not do: batch picking with files written to a folder, merging
a season's records into a report, checking a hand-picked team sheet, merging
reply files and printing the chase message.
"""

from .model import MODEL_VERSION, run

__all__ = ['MODEL_VERSION', 'run']
__version__ = '1.0.0'
