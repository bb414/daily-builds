#!/usr/bin/env python3
"""Paid right companion: check UK payslips offline from the command line.

Run from the repository root, for example:
    python companion/paid_right.py check samples/payslips samples/shifts --setup samples/jordan-setup.json
    python companion/paid_right.py --help
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from paidright.cli import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
