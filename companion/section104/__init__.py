"""Section 104: UK capital gains from broker exports, in Python.

model    the browser app's model, ported function by function
cli      `python -m section104 report|check|harvest|merge|reconcile PATH`
loader   reads a folder, a project file or a manifest into a project
report   the printable HTML report
"""

from .model import VERSION, run, digest  # noqa: F401
