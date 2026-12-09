"""Run the companion: python -m in_their_words <command> ..."""

import sys

from .cli import main

if __name__ == '__main__':
    sys.exit(main())
