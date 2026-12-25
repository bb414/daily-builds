"""The command line, run as a separate process the way people use it."""

import json
import shutil
import zipfile

import pypdf
import pytest

from conftest import AWKWARD, HAS_PDFIUM, SAMPLES, run_cli
from foldhere import model as M

PROGRAMME = SAMPLES / 'brackenford-programme.pdf'
SLIDES = SAMPLES / 'operations-lecture-slides.pdf'


def pages_in(path):
    return len(pypdf.PdfReader(str(path)).pages)


def test_make_booklet(tmp_path):
    out = tmp_path / 'programme.pdf'
    done = run_cli('make', PROGRAMME, '--job', 'booklet', '-o', out)
    assert done.returncode == 0, done.stderr
    assert 'Booklet: 14 pages fold into 4 sheets.' in done.stdout
    assert '2 blank pages go before the back cover' in done.stdout and 'Two-sided: on, flip on the short edge' in done.stdout
    assert 'Saved ' + str(out) in done.stdout and pages_in(out) == 8


def test_make_parts_use_the_app_names(tmp_path):
    done = run_cli('make', PROGRAMME, '--job', 'booklet', '--cover-separate', '--manual-duplex', '--reverse-backs', cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    names = sorted(p.name for p in tmp_path.glob('*.pdf'))
    assert names == ['brackenford-programme-booklet-A4-cover-backs.pdf', 'brackenford-programme-booklet-A4-cover-fronts.pdf',
                     'brackenford-programme-booklet-A4-inside-backs.pdf', 'brackenford-programme-booklet-A4-inside-fronts.pdf']
    assert 'the "fronts" file first, on one side' in done.stdout and 'Print on both sides' not in done.stdout
    zipped = tmp_path / 'all.zip'
    assert run_cli('make', PROGRAMME, '--job', 'booklet', '--manual-duplex', '-o', zipped).returncode == 0
    with zipfile.ZipFile(zipped) as z:
        assert z.namelist() == ['brackenford-programme-booklet-A4-all-fronts.pdf', 'brackenford-programme-booklet-A4-all-backs.pdf']


def test_make_cards_from_a_photo(tmp_path):
    done = run_cli('make', AWKWARD / 'phone-photo-sideways.jpg', '--job', 'cards', '--card-size', 'postcard', '--gap', '2', '-o', tmp_path)
    assert done.returncode == 0, done.stderr
    assert 'The camera saved this photo on its side' in done.stdout
    assert pages_in(tmp_path / 'phone-photo-sideways-cards-A4.pdf') == 1


def test_plan_json_matches_the_model():
    done = run_cli('plan', SAMPLES / 'window-poster.pdf', '--job', 'poster', '--size', 'A1', '--overlap', '15', '--json')
    assert done.returncode == 0, done.stderr
    plan = json.loads(done.stdout)
    assert plan['job'] == 'poster' and plan['settings']['size'] == 'A1' and plan['settings']['overlap'] == 15
    assert len(plan['sides']) == plan['counts']['tiles'] + 1 and plan['sides'][0]['part'] == 'key'
    assert '"edge": 5,' in done.stdout          # whole numbers are written as the app writes them


def test_flags_that_do_not_apply_are_named():
    done = run_cli('plan', PROGRAMME, '--job', 'handout', '--per-sheet', '4', '--lines', '--one-side', '--size', 'A1', '--json')
    plan = json.loads(done.stdout)
    assert (plan['settings']['perSheet'], plan['settings']['lines'], plan['settings']['sides'], plan['duplex']) == (4, True, 'one', False)
    shown = run_cli('plan', PROGRAMME, '--job', 'booklet', '--per-sheet', '4')
    assert '--per-sheet does not apply to booklet, so it was ignored.' in shown.stdout


def test_check_exit_codes():
    fine = run_cli('check', PROGRAMME)
    assert fine.returncode == 0 and 'Checked as a booklet: 14 pages fold into 4 sheets.' in fine.stdout
    tiny = run_cli('check', PROGRAMME, '--job', 'handout', '--per-sheet', '16')
    assert tiny.returncode == 1 and 'Fix: The main text' in tiny.stdout
    bad = run_cli('check', AWKWARD / 'not-really-a.pdf', AWKWARD / 'handbook-locked.pdf')
    assert bad.returncode == 2 and 'Could not use not-really-a.pdf: This is a web page' in bad.stdout
    assert 'Read handbook-locked.pdf: 8 pages, A5 portrait' in bad.stdout
    cut = run_cli('check', AWKWARD / 'programme-cut-short.pdf')
    assert cut.returncode == 0 and 'Problem: This file stops part way' in cut.stdout


def test_job_files_carry_settings_and_order(tmp_path):
    rec_pages = [{}] * 14
    saved = M.job_file('handout', {'handout': {'perSheet': 4, 'lines': True}}, None, [{'name': PROGRAMME.name, 'pages': rec_pages}],
                       {'printing': {'manual': True}})
    saved['order'] = ['0:3', '0:2', 'blank-a', '0:1']
    saved['leftOut'] = ['0:0'] + ['0:%d' % i for i in range(4, 14)]
    job = tmp_path / 'programme.foldhere.json'
    job.write_text(json.dumps(saved))
    plan = json.loads(run_cli('plan', PROGRAMME, '--job-file', job, '--json').stdout)
    assert plan['job'] == 'handout' and plan['settings']['perSheet'] == 4 and plan['counts']['pages'] == 4
    assert [it['num'] for it in plan['sides'][0]['items']] == [1, 2, 3, 4] and plan['sides'][0]['items'][2]['page'] == -1
    made = run_cli('make', PROGRAMME, job, '-o', tmp_path)     # a .json among the files is the job file
    assert made.returncode == 0 and 'Two-sided: off: print the fronts, then the backs' in made.stdout
    other = run_cli('plan', SLIDES, '--job-file', job)
    assert 'The page order in the job file is for brackenford-programme.pdf, so only its settings are used.' in other.stdout
    junk = tmp_path / 'junk.json'
    junk.write_text('{"app": "Elsewhere"}')
    refused = run_cli('make', PROGRAMME, '--job-file', junk)
    assert refused.returncode == 2 and 'junk.json: This file was not saved by Fold here.' in refused.stderr


def test_batch_with_report(samples_copy, tmp_path):
    shutil.copy(AWKWARD / 'not-really-a.pdf', samples_copy / 'not-really-a.pdf')
    (samples_copy / 'sub').mkdir()
    shutil.copy(AWKWARD / 'quiz-flyer-with-bleed.pdf', samples_copy / 'sub' / 'flyer.pdf')
    out = tmp_path / 'out'
    done = run_cli('batch', samples_copy, '--job', 'cards', '-o', out, '--report', tmp_path / 'report.html')
    assert done.returncode == 1                  # one file could not be laid out
    assert '5 of 6 files laid out.' in done.stdout
    assert (out / 'case-club-card-cards-A4.pdf').exists() and (out / 'sub' / 'flyer-cards-A4.pdf').exists()
    report = (tmp_path / 'report.html').read_text(encoding='utf-8')
    assert 'not-really-a.pdf' in report and 'Could not be laid out: This is a web page' in report and '#df0079' in report
    assert ('data:image/png;base64,' in report) is HAS_PDFIUM
    assert '\u2014' not in report


def test_watch_once(tmp_path):
    hot = tmp_path / 'hot'
    first = run_cli('watch', hot, '--once')
    assert first.returncode == 0 and 'Nothing waiting' in first.stdout
    assert all((hot / sub).is_dir() for sub in ('booklet', 'handouts', 'poster', 'cards', 'done/originals'))
    shutil.copy(PROGRAMME, hot / 'booklet' / PROGRAMME.name)
    shutil.copy(SLIDES, hot / 'handouts' / SLIDES.name)
    (hot / 'handouts' / 'job.json').write_text(json.dumps(M.job_file('booklet', {'handout': {'perSheet': 4}}, None, [])))
    shutil.copy(AWKWARD / 'not-really-a.pdf', hot / 'cards' / 'not-really-a.pdf')
    done = run_cli('watch', hot, '--once')
    assert done.returncode == 0 and 'Laid out 3 files.' in done.stdout
    assert pages_in(hot / 'done' / 'brackenford-programme-booklet-A4.pdf') == 8
    assert (hot / 'done' / 'operations-lecture-slides-4-up-A4.pdf').exists()
    assert 'web page' in (hot / 'done' / 'not-really-a-could-not-be-laid-out.txt').read_text()
    assert sorted(p.name for p in (hot / 'done' / 'originals').iterdir()) == sorted([PROGRAMME.name, SLIDES.name, 'not-really-a.pdf'])
    assert sorted(p.name for p in (hot / 'handouts').iterdir()) == ['job.json']
    shutil.copy(PROGRAMME, hot / 'booklet' / PROGRAMME.name)      # the same file again keeps the first result
    assert run_cli('watch', hot, '--once').returncode == 0
    assert (hot / 'done' / 'brackenford-programme-booklet-A4 (2).pdf').exists()
    assert (hot / 'done' / 'originals' / 'brackenford-programme (2).pdf').exists()


def test_print_builds_the_lp_command(tmp_path):
    booklet = tmp_path / 'b.pdf'
    run_cli('make', PROGRAMME, '--job', 'booklet', '-o', booklet)
    done = run_cli('print', booklet, '--printer', 'Office', '--flip', 'short', '--copies', '2', '--dry-run')
    assert done.returncode == 0
    assert done.stdout.strip() == ('Print command: lp -d Office -n 2 -o sides=two-sided-short-edge -o print-scaling=none '
                                   '-o fit-to-page=false -o media=A4 ' + str(booklet))
    poster = tmp_path / 'p.pdf'
    run_cli('make', SAMPLES / 'window-poster.pdf', '--job', 'poster', '--paper', 'Letter', '-o', poster)
    assert 'sides=one-sided' in run_cli('print', poster, '--flip', 'none', '--dry-run').stdout
    assert 'media=Letter' in run_cli('print', poster, '--flip', 'none', '--dry-run').stdout
    by_hand = run_cli('print', booklet, '--flip', 'long', env={'PATH': str(tmp_path)})
    assert by_hand.returncode == 1 and 'print it by hand' in by_hand.stdout and 'flipping on the long edge' in by_hand.stdout


def test_test_sheet(tmp_path):
    out = tmp_path / 't.pdf'
    done = run_cli('test-sheet', '--paper', 'Letter', '--portrait', '--flip', 'long', '-o', out)
    assert done.returncode == 0
    reader = pypdf.PdfReader(str(out))
    assert len(reader.pages) == 4 and float(reader.pages[0].mediabox.width) == 612
    assert '2 BACK' in reader.pages[3].extract_text()


@pytest.mark.skipif(not shutil.which('soffice'), reason='LibreOffice is not installed')
def test_office_files_are_converted_first(tmp_path):
    rtf = tmp_path / 'notes.rtf'
    rtf.write_text(r'{\rtf1\ansi{\fonttbl\f0\fswiss Helvetica;}\f0\fs48 Club notes\par\page Second page.\par}')
    done = run_cli('make', rtf, '--job', 'handout', '-o', tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'Turned into a PDF with LibreOffice first' in done.stdout and (tmp_path / 'notes-6-up-A4.pdf').exists()


def test_plain_messages_for_mistakes(tmp_path):
    rtf = tmp_path / 'notes.rtf'
    rtf.write_text(r'{\rtf1 hello}')
    no_office = run_cli('make', rtf, '--job', 'booklet', env={'PATH': str(tmp_path)})
    assert no_office.returncode == 1 and 'Save it as PDF first' in no_office.stdout
    missing = run_cli('make', tmp_path / 'nope.pdf', '--job', 'booklet')
    assert missing.returncode == 2 and 'nope.pdf was not found.' in missing.stderr
    no_job = run_cli('make', PROGRAMME)
    assert no_job.returncode == 2 and 'Choose a layout with --job' in no_job.stderr
    wide = run_cli('plan', PROGRAMME, '--job', 'poster', '--overlap', '500')
    assert wide.returncode == 0 and 'Look: An overlap of 500 mm leaves no room on the sheet' in wide.stdout
    no_room = run_cli('plan', PROGRAMME, '--job', 'poster', '--edge', '400')
    assert no_room.returncode == 1 and "The printer's blank edge is bigger than the paper." in no_room.stderr
    for done in (no_office, missing, no_job, no_room):
        assert 'Traceback' not in done.stderr + done.stdout


def test_make_each_writes_a_print_file_for_every_file(tmp_path):
    out = run_cli('make', SAMPLES / 'operations-lecture-slides.pdf', SAMPLES / 'brackenford-programme.pdf', '--job', 'handout', '--per-sheet', '4', '--each', '-o', tmp_path / 'out')
    assert out.returncode == 0, out.stdout + out.stderr
    names = sorted(p.name for p in (tmp_path / 'out').iterdir())
    assert names == ['brackenford-programme-4-up-A4.pdf', 'operations-lecture-slides-4-up-A4.pdf']
    assert '5 sheets of paper in all' in out.stdout


def test_make_each_into_a_zip_and_refuses_a_single_pdf_name(tmp_path):
    out = run_cli('make', SAMPLES / 'operations-lecture-slides.pdf', SAMPLES / 'window-poster.pdf', '--job', 'handout', '--each', '-o', tmp_path / 'all.zip')
    assert out.returncode == 0, out.stdout + out.stderr
    import zipfile
    assert sorted(zipfile.ZipFile(tmp_path / 'all.zip').namelist()) == ['operations-lecture-slides-6-up-A4.pdf', 'window-poster-6-up-A4.pdf']
    bad = run_cli('make', SAMPLES / 'operations-lecture-slides.pdf', SAMPLES / 'window-poster.pdf', '--job', 'handout', '--each', '-o', tmp_path / 'one.pdf')
    assert bad.returncode != 0
    assert 'names a folder' in bad.stdout + bad.stderr
