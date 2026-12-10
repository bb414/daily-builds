"""What moved: the Python companion to the offline pipeline review app.

whatmoved.model is a line-for-line port of src/model.js and gives the same
results for the same exports. The other modules are the companion's own:
cli (the command line), files (reading exports from disk), history (many
weeks at once), report (its HTML page), rebuild (weekly exports from a field
history) and merge (one export from several CRMs).
"""

from . import model  # noqa: F401
from .model import VERSION  # noqa: F401
