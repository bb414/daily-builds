"""Runs the command line: python -m whatmoved compare FILE ..."""

import sys

from .cli import main

sys.exit(main())
