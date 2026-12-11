"""Run Háček from the command line: python -m hacek --help"""
import sys

from .cli import main

sys.exit(main())
