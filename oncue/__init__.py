"""On cue: read, check, fix, sync and convert subtitle files, offline.

The Python companion to the browser app in app/index.html. The model (see
oncue.model) gives the same results as the app; media.py adds what a
browser cannot do (the sound of any film, through ffmpeg, and putting
subtitles inside a copy of a film), and cli.py makes it all a command:

    python3 -m oncue --help
"""

from .model import *  # noqa: F401,F403
from .model import __all__, VERSION  # noqa: F401
