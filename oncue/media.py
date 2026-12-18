"""Sound from films and recordings, and subtitles into films.

WAV files are read with the standard library alone, giving exactly the
samples the app's readWav and downsampleTo8k give. Anything else (MP4, MKV,
AVI, MP3, AAC, FLAC and so on) goes through ffmpeg when it is installed. The
sound arrives as 8 kHz mono and is listened to as it streams in, so a
two-hour film is never held in memory: only one number per 10 ms is kept.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from array import array

from . import disk
from . import model as M
from .compat import floor
from .languages import track_tag

VIDEO_EXTENSIONS = ('.mp4', '.m4v', '.mov', '.mkv', '.webm', '.avi', '.wmv', '.mpg', '.mpeg', '.ts', '.m2ts', '.mts', '.3gp', '.flv')
SOUND_EXTENSIONS = ('.wav', '.mp3', '.m4a', '.aac', '.ogg', '.oga', '.opus', '.flac', '.wma', '.mka', '.ac3', '.dts')
# Bigger WAV files go through ffmpeg when it is there: it is far quicker.
WAV_WITHOUT_FFMPEG = 200 * 1024 * 1024
_CHUNK = 1 << 16
_PCM_TAGS = (1, 3, 0xFFFE)


class MediaError(Exception):
    """A plain-English reason the sound could not be read or the film written."""


def is_video_name(path):
    return os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS


def is_media_name(path):
    return os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS + SOUND_EXTENSIONS


def find_ffmpeg():
    return shutil.which('ffmpeg')


def ffmpeg_missing(name):
    return MediaError('ffmpeg is needed to take the sound out of ' + name + ', and it was not found. Install it from '
                      'ffmpeg.org or with your system\u2019s package manager, so that typing ffmpeg in a terminal works, '
                      'then try again. WAV sound files can be read without it.')


def wav_layout(path):
    """The WAV format and where its samples are, read from the file's header."""
    size = os.path.getsize(path)
    with open(path, 'rb') as fh:
        def read_at(at, n):
            fh.seek(at)
            return fh.read(n)
        try:
            return M.wav_header(read_at, size)
        except ValueError:
            return None


def wav_chunks(path, layout=None):
    """8 kHz mono samples from a WAV file, a block at a time."""
    layout = layout or wav_layout(path)
    if not layout:
        raise MediaError(os.path.basename(path) + ' is not a WAV file this tool can read.')
    fmt, data = layout['fmt'], layout['data']
    frame = fmt['bits'] / 8 * fmt['ch']
    if not frame:
        raise MediaError(os.path.basename(path) + ' says it has no channels or no bits per sample.')
    total = floor(data['size'] / frame)
    whole = frame == int(frame)
    step = max(1, _CHUNK // int(frame)) if whole else total
    down = M.Downsampler(fmt['rate'])
    with open(path, 'rb') as fh:
        fh.seek(data['at'])
        done = 0
        while done < total:
            count = min(step, total - done)
            raw = fh.read(int(count * frame) if whole else data['size'])
            if not raw:
                break
            done += count
            yield down.feed(M.wav_frames_to_mono(raw, fmt))
    yield down.finish()


def _explain_ffmpeg(name, errors):
    text = errors.decode('utf-8', 'replace')
    if 'does not contain any stream' in text or 'matches no streams' in text:
        return MediaError(name + ' has no sound track, so there is nothing to listen to.')
    if 'No such file or directory' in text:
        return MediaError(name + ' could not be found.')
    if 'Invalid data found' in text or 'moov atom not found' in text:
        return MediaError(name + ' is not a film or sound file ffmpeg can read (it may be damaged or cut short).')
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    detail = re.sub(r'^\[[^\]]*\]\s*', '', lines[0]) if lines else 'it gave no reason'
    return MediaError('ffmpeg could not take the sound out of ' + name + ': ' + detail)


def ffmpeg_chunks(path, ffmpeg):
    """8 kHz mono samples from any film or sound file ffmpeg can read, as they stream out."""
    name = os.path.basename(path)
    cmd = [ffmpeg, '-nostdin', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-']
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        raise MediaError('ffmpeg could not be started (' + str(e) + ').') from None
    errors = []
    reader = threading.Thread(target=lambda: errors.append(proc.stderr.read()), daemon=True)
    reader.start()
    got, carry = 0, b''
    try:
        while True:
            raw = proc.stdout.read(_CHUNK)
            if not raw:
                break
            raw = carry + raw
            even = len(raw) & ~1
            carry = raw[even:]
            values = array('h', raw[:even])
            if sys.byteorder == 'big':
                values.byteswap()
            got += len(values)
            yield [v / 32768 for v in values]
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        reader.join()
        proc.stderr.close()
    if not got:
        if proc.returncode:
            raise _explain_ffmpeg(name, errors[0] if errors else b'')
        raise MediaError(name + ' has a sound track, but it is silent or empty.')


def sound_chunks(path, ffmpeg='auto'):
    """Mono 8 kHz samples from a film or recording, a block at a time.

    WAV files are read directly (very large ones through ffmpeg when it is
    available); everything else needs ffmpeg. Pass ffmpeg=None to never use
    it, or a path to use that program.
    """
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise MediaError(name + ' could not be found.')
    program = find_ffmpeg() if ffmpeg == 'auto' else ffmpeg
    layout = wav_layout(path)
    if layout and layout['fmt']['tag'] in _PCM_TAGS and (os.path.getsize(path) <= WAV_WITHOUT_FFMPEG or not program):
        return wav_chunks(path, layout)
    if not program:
        raise ffmpeg_missing(name)
    return ffmpeg_chunks(path, program)


def read_samples(path, ffmpeg='auto'):
    """All of a recording's sound as 8 kHz mono samples (for short files)."""
    out = array('d')
    for chunk in sound_chunks(path, ffmpeg):
        out.extend(chunk)
    return out


def speech_activity_of(path, ffmpeg='auto'):
    """Where people talk in a film or recording, ready for find_sync()."""
    meter = M.SpeechMeter(8000)
    for chunk in sound_chunks(path, ffmpeg):
        meter.feed(chunk)
    return meter.result()


def _container(path):
    ext = os.path.splitext(path)[1].lower()
    return {'.mkv': 'mkv', '.mka': 'mkv', '.mp4': 'mp4', '.m4v': 'mp4', '.mov': 'mov', '.webm': 'webm'}.get(ext)


def _subtitle_streams(ffmpeg, film):
    """How many subtitle streams a film already has."""
    done = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', '-i', film], capture_output=True)
    return len(re.findall(r'Stream #0:\d+\S*: Subtitle:', done.stderr.decode('utf-8', 'replace')))


def mux(film, subtitles, out=None, force=False, langs=None, ffmpeg='auto'):
    """Put subtitle files into a copy of a film as soft subtitle tracks.

    MKV keeps SRT and ASS as they are; MP4 and MOV need them as mov_text and
    WebM as WebVTT. Subtitles in an old code page are turned into UTF-8 on the
    way in. The film itself is never touched. Returns the new file's path
    and the tracks added as (label, ISO 639-2 code).
    """
    program = find_ffmpeg() if ffmpeg == 'auto' else ffmpeg
    if not program:
        raise MediaError('ffmpeg is needed to put subtitles inside a film, and it was not found. Install it from '
                         'ffmpeg.org or with your system\u2019s package manager, then try again.')
    if not os.path.isfile(film):
        raise MediaError(os.path.basename(film) + ' could not be found.')
    if not is_media_name(film):
        with open(film, 'rb') as fh:
            head = fh.read(64)
        sniffed = M.sniff_binary(head, os.path.basename(film))
        if not sniffed or sniffed['kind'] != 'media':
            raise MediaError(os.path.basename(film) + ' is not a film or recording; name the film first, then the subtitle files.')
    if not out:
        base, ext = os.path.splitext(film)
        out = base + '.subtitled' + (ext if _container(film) else '.mkv')
    container = _container(out)
    if not container:
        raise MediaError('The new film needs to end in .mkv, .mp4, .m4v, .mov or .webm, so the subtitles have somewhere to go.')
    if any(os.path.exists(p) and disk.same_file(out, p) for p in [film] + list(subtitles)):
        raise MediaError('The new film would replace one of the files it is made from. Choose another name with --out.')
    if os.path.exists(out) and not force:
        raise MediaError(os.path.basename(out) + ' already exists. Use --force to replace it.')
    with tempfile.TemporaryDirectory(prefix='oncue-') as tmp:
        tracks = []
        for path in subtitles:
            docs, rejected = disk.read_path(path)
            if rejected and not docs:
                raise MediaError(rejected[0][0] + ' could not be read: ' + rejected[0][1])
            for doc in docs:
                tracks.append((_track_file(doc, container, tmp, len(tracks)), doc))
        if not tracks:
            raise MediaError('There were no subtitles to put in.')
        existing = _subtitle_streams(program, film) if container == 'mkv' or (container in ('mp4', 'mov') and _container(film) in ('mp4', 'mov')) else 0
        cmd = [program, '-nostdin', '-v', 'error', '-y' if force else '-n', '-i', film]
        for track_file, _ in tracks:
            cmd += ['-i', track_file]
        cmd += ['-map', '0'] if container == 'mkv' else ['-map', '0:v?', '-map', '0:a?'] + (['-map', '0:s?'] if existing else [])
        for k in range(len(tracks)):
            cmd += ['-map', str(k + 1) + ':s:0']
        cmd += ['-c', 'copy'] + {'mkv': [], 'mp4': ['-c:s', 'mov_text'], 'mov': ['-c:s', 'mov_text'], 'webm': ['-c:s', 'webvtt']}[container]
        if container == 'mkv' and _container(film) != 'mkv':
            # a film's own text tracks from another container become SubRip
            for i in range(existing):
                cmd += ['-c:s:' + str(i), 'srt']
        added = []
        for k, (_, doc) in enumerate(tracks):
            code = (langs[k] if langs and k < len(langs) else '') or disk.lang_code(doc)
            tag = track_tag(code, container)
            title = M.LANG_NAMES.get(code) or (doc.get('lang') or {}).get('name') or doc['label']
            cmd += ['-metadata:s:s:' + str(existing + k), 'language=' + tag, '-metadata:s:s:' + str(existing + k), 'title=' + title]
            added.append((doc['label'], tag))
        cmd.append(out)
        done = subprocess.run(cmd, capture_output=True)
    if done.returncode:
        lines = [line.strip() for line in done.stderr.decode('utf-8', 'replace').splitlines() if line.strip()]
        raise MediaError('ffmpeg could not write ' + os.path.basename(out) + ': ' + (lines[-1] if lines else 'it gave no reason'))
    return out, added


def _track_file(doc, container, tmp, k):
    """The file ffmpeg should read for one subtitle track: the original where
    it can take it as it is, else a UTF-8 copy written by the model."""
    utf8 = doc['encoding'].get('encoding') in ('utf-8', 'utf-8-bom')
    whole_file = 'member' not in doc and doc['path'].lower().endswith(('.srt', '.ass', '.ssa', '.vtt'))
    if utf8 and whole_file and (doc['format'] in ('srt', 'ass', 'ssa') if container != 'webm' else doc['format'] == 'vtt'):
        return doc['path']
    fmt = 'vtt' if container == 'webm' else ('ass' if container == 'mkv' and doc['format'] in ('ass', 'ssa') else 'srt')
    path = os.path.join(tmp, 'track%d.%s' % (k, fmt))
    disk.write_text(path, disk.render(doc, doc['cues'], fmt), 'utf-8')
    return path
