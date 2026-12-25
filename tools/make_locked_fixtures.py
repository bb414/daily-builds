"""Make the locked test files in tests/fixtures/locked/ from the sample card.

Each is the same two-page card locked a different way, so the tests can prove every kind of
password lock opens (or, with printing turned off, is refused). Encryption uses random
values, so the bytes differ each run; the tests do not depend on them.

    python tools/make_locked_fixtures.py

Needs pypdf with cryptography, and qpdf for the two files pypdf cannot make.
"""

import os
import subprocess

from pypdf import PdfReader, PdfWriter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'samples', 'case-club-card.pdf')
OUT = os.path.join(ROOT, 'tests', 'fixtures', 'locked')


def locked(name, algorithm, user='', permissions=-1):
    w = PdfWriter(clone_from=PdfReader(SRC))
    w.encrypt(user_password=user, owner_password='committee', algorithm=algorithm, permissions_flag=permissions)
    with open(os.path.join(OUT, name), 'wb') as f:
        w.write(f)


def main():
    os.makedirs(OUT, exist_ok=True)
    locked('rc4-40.pdf', 'RC4-40')
    locked('rc4-128.pdf', 'RC4-128')
    locked('aes-128.pdf', 'AES-128')
    locked('aes-256-r5.pdf', 'AES-256-R5')
    locked('user-password-harbour.pdf', 'AES-128', user='harbour')
    # AES-256 (revision 6) with object streams, and a file with printing turned off
    subprocess.run(['qpdf', '--encrypt', '', 'committee', '256', '--print=full', '--', '--object-streams=generate',
                    SRC, os.path.join(OUT, 'aes-256-r6-object-streams.pdf')], check=True)
    subprocess.run(['qpdf', '--allow-weak-crypto', '--encrypt', '', 'committee', '128', '--use-aes=y', '--print=none', '--',
                    '--object-streams=generate', SRC, os.path.join(OUT, 'printing-off.pdf')], check=True)
    print('\n'.join(sorted(os.listdir(OUT))))


if __name__ == '__main__':
    main()
