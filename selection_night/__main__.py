"""Allows ``python -m selection_night COMMAND ...``."""

import sys

from .cli import main

if __name__ == '__main__':
    sys.exit(main())
