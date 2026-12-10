"""What moved: the Python companion to the offline pipeline review app.

The model in whatmoved.model is a line-for-line port of src/model.js and gives
the same results for the same exports; whatmoved.cli is the command line.
"""

from .model import *  # noqa: F401,F403
from .model import VERSION  # noqa: F401
