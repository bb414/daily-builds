"""Lets the companion run as python3 -m carried_forward."""

import sys

from .cli import main

if __name__ == '__main__':
    sys.exit(main())
