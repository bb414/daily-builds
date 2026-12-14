"""Travel light companion: the browser app's model and pipeline as a Python package.

    cd companion
    python -m travel_light --help

or, from the repository root, PYTHONPATH=companion python -m travel_light --help

`travel_light.model` is a standard-library port of the app's JavaScript model and gives the
same answers; `travel_light.images` decodes and encodes with Pillow (and pillow-heif for
HEIC, when installed); `travel_light.cli` is the command line.
"""

from .model import VERSION as __version__  # noqa: F401
