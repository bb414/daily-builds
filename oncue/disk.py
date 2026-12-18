"""Subtitle files on disk: reading them (plain, zipped or in a project file)
the way the app does, and writing results without overwriting anything that
is already there unless asked to."""

import os

from . import model as M

SUBTITLE_EXTENSIONS = ('.srt', '.vtt', '.ass', '.ssa', '.sub', '.sbv', '.ttml', '.dfxp', '.smi', '.sami', '.lrc', '.stl')
# The output format for each input format, as the app's Save view picks it.
WRITABLE = {'srt': 'srt', 'vtt': 'vtt', 'ass': 'ass', 'ssa': 'ass', 'sbv': 'sbv', 'ttml': 'ttml', 'microdvd': 'sub',
            'subviewer': 'subviewer', 'sami': 'smi', 'lrc': 'lrc'}


def is_subtitle_name(path):
    return os.path.splitext(path)[1].lower() in SUBTITLE_EXTENSIONS


def read_path(path, opts=None):
    """Every subtitle document in a file, and every part that could not be read.

    Returns (documents, rejected). Each document is the model's result with
    'path' (the file on disk) and 'label' (the name to show, with the member's
    name for a zip) added. rejected is a list of (label, plain reason).
    """
    name = os.path.basename(path)
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
    except IsADirectoryError:
        return [], [(name, 'This is a folder, not a file.')]
    except OSError as e:
        return [], [(name, 'The file could not be opened (' + (e.strerror or str(e)).lower() + ').')]
    if name.lower().endswith('.json'):
        project = M.read_project(M.decode_utf8(data) or '')
        if not project['ok']:
            return [], [(name, project['why'])]
        docs = []
        for doc in project['files']:
            doc.update(path=path, label=name + ' \u203a ' + str(doc.get('name') or 'untitled'))
            docs.append(doc)
        return docs, []
    res = M.read_subtitle_bytes(data, name, opts)
    if res.get('zip'):
        return _read_zip(data, path, opts)
    if not res['ok']:
        return [], [(name, res['why'])]
    res.update(path=path, label=name)
    return [res], []


def _read_zip(data, path, opts):
    name = os.path.basename(path)
    z = M.read_zip(data)
    if not z['ok']:
        return [], [(name, z['why'])]
    wanted = [e for e in z['entries'] if M.zip_wanted(e['name'] or '')]
    if not wanted:
        return [], [(name, 'The zip has no subtitle files in it.')]
    docs, rejected = [], []
    for e in wanted:
        member = (e['name'] or '').split('/')[-1]
        label = name + ' \u203a ' + member
        try:
            inner = M.inflate_entry(e)
        except ValueError as err:
            rejected.append((label, str(err)))
            continue
        res = M.read_subtitle_bytes(inner, member, opts)
        if not res['ok']:
            if not res.get('media'):
                rejected.append((label, res['why']))
            continue
        res.update(path=path, label=label, member=e['name'])
        docs.append(res)
    return docs, rejected




def name_for(source, fmt, lang='', tag=None):
    """The model's output name for a file on disk: the film's or source's
    name, the language code and the new format's extension."""
    return M.output_name(os.path.basename(source), fmt, {'lang': lang, 'tag': tag})


def output_format(doc, wanted=None):
    """The format to write: the one asked for, else the file's own where it can be written."""
    return wanted or WRITABLE.get(doc['format'], 'srt')


# formats that read speaker names from a field of their own (voice tags, the
# Name field, a column); saved to a format with no such field (KEEPS_SPEAKERS
# has one), the names go into the words, as in the app. Timed Text agents are
# identifiers rather than names, so they are left out.
SPEAKER_FORMATS = ('vtt', 'ass', 'ssa', 'csv', 'transcript')
KEEPS_SPEAKERS = ('vtt', 'ass', 'csv')


def render(doc, cues, fmt, crlf=False, speakers=None):
    """Text for saving, with the options and kept styling the app's Save view
    uses; speakers is None for the usual choice, or True or False."""
    meta = doc.get('meta') or {}
    keep = meta if doc['format'] == fmt or (doc['format'] == 'ssa' and fmt == 'ass') else (None if fmt == 'ass' else meta)
    title = os.path.splitext(str(doc.get('name') or 'subtitles'))[0]
    opts = {'crlf': crlf, 'stamps': True, 'lang': lang_code(doc), 'fps': meta.get('fps') or 23.976, 'title': title,
            'speakers': (doc['format'] in SPEAKER_FORMATS and fmt not in KEEPS_SPEAKERS) if speakers is None else speakers}
    return M.write_subtitles(cues, fmt, opts, keep)


def lang_code(doc):
    return (doc.get('lang') or {}).get('code') or ''


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


class Exists(Exception):
    """The file is already there and was left alone."""


def write_text(path, text, encoding='utf-8', force=False):
    """Save text in the chosen encoding. Raises Exists rather than overwrite
    a file without force."""
    if os.path.exists(path) and not force:
        raise Exists(path)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(M.encode_text(text, encoding))
    return path


def free_path(path):
    """path, or with -2, -3 and so on before the extension if that is taken."""
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = '%s-%d%s' % (base, n, ext)
        n += 1
    return path


def tagged(path, tag):
    """film.cs.srt with a tag: film.cs.<tag>.srt, a name players still pick up."""
    base, ext = os.path.splitext(path)
    return base + '.' + tag + ext


def warning_lines(doc):
    """The file's oddities as the app words them."""
    out = []
    for w in doc.get('warnings') or []:
        if w['count'] > 1:
            out.append(str(w['count']) + ' ' + w['text'])
        else:
            text = w['text']
            for old, new in (('subtitles had', 'a subtitle had'), ('lines ', 'a line '), ('rows ', 'a row ')):
                if text.startswith(old):
                    text = new + text[len(old):]
                    break
            out.append(text)
    return out
