"""Locked PDFs: every kind of password lock the app unlocks, the companion opens too."""

import pytest

from conftest import ROOT, run_cli
from foldhere import read as R

LOCKED = ROOT / 'tests' / 'fixtures' / 'locked'


@pytest.mark.parametrize('name', ['rc4-40.pdf', 'rc4-128.pdf', 'aes-128.pdf', 'aes-256-r5.pdf', 'aes-256-r6-object-streams.pdf'])
def test_locked_against_changes_opens_as_text(name):
    rec = R.read_path(LOCKED / name, measure=False)
    assert not getattr(rec, 'rejected', False), getattr(rec, 'why', '')
    assert rec.kind == 'pdf' and len(rec.pages) == 2
    assert any('locked against changes' in n['text'] for n in rec.notes)


def test_printing_turned_off_is_refused():
    rec = R.read_path(LOCKED / 'printing-off.pdf', measure=False)
    assert rec.rejected
    assert 'turned printing off' in rec.why


def test_owner_password_overrides_printing_off():
    rec = R.read_path(LOCKED / 'printing-off.pdf', password='committee', measure=False)
    assert not getattr(rec, 'rejected', False)
    assert len(rec.pages) == 2


def test_user_password_is_asked_for_and_used():
    asked = R.read_path(LOCKED / 'user-password-harbour.pdf', measure=False)
    assert asked.rejected and asked.needs_password
    opened = R.read_path(LOCKED / 'user-password-harbour.pdf', password='harbour', measure=False)
    assert not getattr(opened, 'rejected', False) and len(opened.pages) == 2


def test_cli_refuses_printing_off_with_exit_code_2(tmp_path):
    out = run_cli('check', LOCKED / 'printing-off.pdf')
    assert out.returncode == 2
    assert 'turned printing off' in out.stdout + out.stderr


def test_cli_lays_out_a_locked_card(tmp_path):
    target = tmp_path / 'cards.pdf'
    out = run_cli('make', LOCKED / 'aes-256-r6-object-streams.pdf', '--job', 'cards', '-o', target)
    assert out.returncode == 0, out.stdout + out.stderr
    assert target.exists() and target.stat().st_size > 1000
