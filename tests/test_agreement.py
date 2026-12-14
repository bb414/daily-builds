"""The Python model must give the same answers as the browser app's JavaScript model.

tests/js_model.js runs the model block from app/index.html under Node. This test builds
one job (every sample, generated edge cases and damaged copies, plus the planning, naming,
packing and sample-building functions), runs it through both models and compares the
results field by field. It is skipped when Node is not installed.
"""

import base64
import hashlib
import io
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))
sys.path.insert(0, str(ROOT / 'tests'))

import rawfiles  # noqa: E402
from travel_light import model as M  # noqa: E402

try:
    from PIL import Image, ImageDraw
    from PIL.TiffImagePlugin import IFDRational as Q
except ImportError:  # pragma: no cover
    Image = None

NODE = shutil.which('node')
SAMPLES = sorted((ROOT / 'samples').iterdir())
ALL_KEEP = {'where': True, 'people': True, 'serials': True, 'device': True, 'when': True}
POLICIES = [None, {'where': True}, ALL_KEEP]
EXCEPTION_TEXT = 'The file could not be read: '


def b64(b):
    return base64.b64encode(b).decode('ascii')


def binary(b):
    return {'sha256': hashlib.sha256(b).hexdigest(), 'length': len(b)} if b is not None else None


def normalise(v):
    """Python values as JSON.stringify would give them (NaN as null, bytes as hex)."""
    if isinstance(v, float) and (v != v or v in (math.inf, -math.inf)):
        return None
    if isinstance(v, (bytes, bytearray)):
        return {'hex': bytes(v).hex()}
    if isinstance(v, (list, tuple)):
        return [normalise(x) for x in v]
    if isinstance(v, dict):
        if 'level' in v and 'code' in v and str(v.get('text', '')).startswith(EXCEPTION_TEXT):
            v = dict(v, text=EXCEPTION_TEXT)  # the exception's own words may differ
        return {str(k): normalise(x) for k, x in v.items()}
    return v


def differences(js, py, path='$', out=None):
    out = [] if out is None else out
    if len(out) > 8:
        return out
    if isinstance(js, bool) or isinstance(py, bool):
        if js is not py:
            out.append((path, js, py))
    elif isinstance(js, (int, float)) and isinstance(py, (int, float)):
        if js != py:
            out.append((path, js, py))
    elif isinstance(js, list) and isinstance(py, list):
        if len(js) != len(py):
            out.append((path + '.length', len(js), len(py)))
        for i, (a, b) in enumerate(zip(js, py)):
            differences(a, b, '%s[%d]' % (path, i), out)
    elif isinstance(js, dict) and isinstance(py, dict):
        for k in sorted(set(js) | set(py)):
            if k not in js or k not in py:
                out.append((path + '.' + k, js.get(k, '<missing>'), py.get(k, '<missing>')))
            else:
                differences(js[k], py[k], path + '.' + k, out)
    elif js != py:
        out.append((path, js, py))
    return out


# ---------------------------------------------------------------------------
# The Python side of each op.
# ---------------------------------------------------------------------------

def read_input(o):
    return Path(o['path']).read_bytes() if o.get('path') else base64.b64decode(o.get('b64') or '')


def summary(r):
    keys = ['name', 'size', 'kind', 'label', 'mime', 'ext', 'nameExt', 'decode', 'canStrip', 'width', 'height', 'storedWidth',
            'storedHeight', 'orientation', 'hasAlpha', 'animated', 'frames', 'progressive', 'cmyk', 'quality', 'bitDepth', 'iccName',
            'location', 'hidden', 'problems', 'notes', 'hiddenBytes', 'metaBytes', 'otherAppBytes', 'xmpExtended', 'pngTime',
            'heifRotation', 'trailing', 'comments', 'exif', 'xmp', 'iptc', 'contentCredentials', 'mpf']
    out = {k: r.get(k) for k in keys}
    out['thumbMismatch'] = bool(r.get('thumbMismatch'))
    out['preview'] = r.get('preview')
    out['previewTurn'] = r.get('previewTurn') or 0
    out['xmpPresentNoText'] = bool(r.get('xmpPresentNoText'))
    out['texts'] = [{'key': t['key'], 'text': t['text']} for t in r['texts']]
    return out


def spec_from_json(s):
    return dict(s, thumbnail=base64.b64decode(s['thumbnail'])) if s and s.get('thumbnail') else s


def op_analyse(o):
    return summary(M.analyse_file(read_input(o), o['name']))


def op_strip(o):
    b = read_input(o)
    rec = M.analyse_file(b, o['name'])
    r = M.strip_bytes(b, rec, o['policy'])
    v = M.verify_output(r['bytes'], o['name'], o['policy']) if r['bytes'] else None
    return {'out': binary(r['bytes']), 'notes': r['notes'], 'verify': v and {
        'ok': v['ok'], 'left': [h['key'] for h in v['left']], 'width': v['width'], 'height': v['height'], 'kind': v['kind'], 'orientation': v['orientation']}}


def op_kept_spec(o):
    b = read_input(o)
    spec = M.kept_exif_spec(b, M.analyse_file(b, o['name']), o['policy'], o['rotateNote'])
    return {'spec': spec, 'tiff': binary(M.build_tiff(spec)) if spec else None}


def op_fit(o):
    calls = []

    def encode(q, s):
        calls.append([q, s])
        return {'size': M.js_round(1e6 * q * q * s * s) + 1000}
    r = M.fit_to_bytes(encode, o['opts'])
    return {'size': r['result']['size'] if r['result'] else None, 'quality': r['quality'], 'scale': r['scale'], 'tries': r['tries'], 'fits': r['fits'], 'calls': calls}


def op_recipes(o):
    thumb = base64.b64decode(o['thumb']) if o.get('thumb') else None
    out = []
    for r in M.sample_recipes():
        f = dict(r['exif'], thumbnail=thumb) if r.get('exif') and thumb else r.get('exif')
        out.append({'recipe': r, 'tiff': binary(M.build_tiff(M.exif_spec_from_fields(f))) if f else None, 'xmp': M.build_xmp(r['xmp']) if r.get('xmp') else None})
    return out


def assemble_opts(o):
    opts = dict(o['opts'], exif=spec_from_json(o['opts'].get('exif')))
    if opts.get('trailing'):
        opts['trailing'] = base64.b64decode(opts['trailing'])
    return opts


PY_OPS = {
    'analyse': op_analyse,
    'strip': op_strip,
    'keptSpec': op_kept_spec,
    'batch': lambda o: M.batch_summary([M.analyse_file(read_input(f), f['name']) for f in o['files']]),
    'planNames': lambda o: M.plan_names(o['items'], o['pattern'], o['opts']),
    'planSize': lambda o: (lambda p: {'preset': p, 'plan': M.plan_size(o['w'], o['h'], p, o.get('focus'))})(M.resolve_preset(o['preset'], o.get('custom'))),
    'chooseFormat': lambda o: M.choose_format(o['rec'], M.resolve_preset(o['preset'], o.get('custom')), o.get('facts'), o.get('support')),
    'settingsFrom': lambda o: M.settings_from_json(o['text']),
    'settingsTo': lambda o: M.settings_to_json(o['settings']),
    'zip': lambda o: binary(M.make_zip([{'name': e['name'], 'bytes': base64.b64decode(e['b64'])} for e in o['entries']], o.get('stamp'))),
    'csv': lambda o: M.to_csv(o['rows']),
    'reportRows': lambda o: M.report_rows(o['results']),
    'classify': lambda o: M.classify_pixels(base64.b64decode(o['b64']), o['w'], o['h']),
    'bestCrop': lambda o: M.best_crop_focus(list(base64.b64decode(o['b64'])), o['w'], o['h'], o['ratio']),
    'aspectId': lambda o: M.aspect_id(o['ratio']),
    'shareBudget': lambda o: M.share_budget(o['items'], o['total']),
    'formatFits': lambda o: M.format_fits(o['kind'], M.resolve_preset(o['preset'], o['custom'])),
    'dhash': lambda o: M.dhash(o['gray']),
    'hamming': lambda o: M.hamming(o['a'], o['b']),
    'sharpness': lambda o: M.sharpness(o['gray'], o['w'], o['h']),
    'lookAlikes': lambda o: (lambda g: {'groups': g, 'best': [M.sharpest_of(x, o['items']) for x in g]})(M.look_alike_groups(o['items'], o.get('bits'))),
    'splitParts': lambda o: M.split_parts(o['sizes'], o['limit']),
    'fit': op_fit,
    'humanBytes': lambda o: [M.human_bytes(v) for v in o['values']],
    'dates': lambda o: [[M.plain_date(v), M.iso_date(v)] for v in o['values']],
    'safeName': lambda o: [M.safe_name(v) for v in o['values']],
    'utf8': lambda o: M.utf8(base64.b64decode(o['b64'])),
    'sniff': lambda o: M.sniff(read_input(o), o['name']),
    'haversine': lambda o: [M.haversine(a, b) for a, b in o['pairs']],
    'buildTiff': lambda o: binary(M.build_tiff(spec_from_json(o['spec']))),
    'recipes': op_recipes,
    'assembleJpeg': lambda o: binary(M.assemble_jpeg(read_input(o), assemble_opts(o))),
    'assemblePng': lambda o: binary(M.assemble_png(read_input(o), assemble_opts(o))),
    'assembleWebp': lambda o: binary(M.assemble_webp(read_input(o), assemble_opts(o))),
    'finishSample': lambda o: binary(M.finish_sample(o['recipe'], read_input(o), base64.b64decode(o['thumb']) if o.get('thumb') else None)),
    'fakeMp4': lambda o: binary(M.fake_mp4(o['n'], o['seed'])),
    'minimalPdf': lambda o: binary(M.minimal_pdf()),
    'mulberry': lambda o: (lambda r: [r() for _ in range(o['count'])])(M.mulberry32(o['seed'])),
}


# ---------------------------------------------------------------------------
# Edge cases, made fresh for each run.
# ---------------------------------------------------------------------------

def encoded(fmt, size=(64, 48), mode='RGB', **kw):
    im = Image.new(mode, size, (40, 90, 160, 255)[:len(mode)])
    d = ImageDraw.Draw(im)
    d.rectangle([4, 4, size[0] // 2, size[1] // 2], fill=(230, 200, 60, 128)[:len(mode)])
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def png_chunk(typ, data):
    return M.png_chunk(typ, data)


def with_chunks(png, chunks):
    return png[:33] + b''.join(chunks) + png[33:]


def icc_profile(name, mluc=True):
    if mluc:
        text = name.encode('utf-16-be')
        body = b'mluc' + bytes(4) + struct.pack('>II', 1, 12) + b'enUS' + struct.pack('>II', len(text), 28) + text
    else:
        t = name.encode('latin-1') + b'\x00'
        body = b'desc' + bytes(4) + struct.pack('>I', len(t)) + t + bytes(79)
    data = bytearray(128) + struct.pack('>I', 1) + b'desc' + struct.pack('>II', 144, len(body)) + body
    struct.pack_into('>I', data, 0, len(data))
    return bytes(data)


def iptc_segment(fields):
    iptc = b''.join(b'\x1c\x02' + bytes([ds]) + struct.pack('>H', len(v)) + v for ds, v in fields)
    res = b'8BIM\x04\x04\x00\x00' + struct.pack('>I', len(iptc)) + iptc + (b'\x00' if len(iptc) % 2 else b'')
    return M.jpeg_segment(0xED, b'Photoshop 3.0\x00' + res)


def insert_after_jfif(jpeg, segments):
    at = 2 + 2 + struct.unpack('>H', jpeg[4:6])[0] if jpeg[2:4] == b'\xff\xe0' else 2
    return jpeg[:at] + b''.join(segments) + jpeg[at:]


def pillow_exif(orientation=None, gps=True):
    """EXIF as Pillow writes it (big-endian), with most of the fields the app reports."""
    ex = Image.Exif()
    ex[0x010F] = 'Fieldmark'
    ex[0x0110] = 'Fieldmark Fieldmark One'
    ex[0x0131] = 'FM 2.0'
    ex[0x013B] = 'Jo Bloggs'
    ex[0x013C] = 'Jo\u2019s laptop'.encode('utf-8')
    ex[0x8298] = '\xa0(c) Jo Bloggs\ufeff'.encode('utf-8')
    ex[0x9C9D] = 'Jo B'.encode('utf-16-le') + b'\x00\x00'
    ex[0x9C9B] = 'A title \U0001F600'.encode('utf-16-le') + b'\x00\x00'
    if orientation:
        ex[0x0112] = orientation
    ex[0x8769] = {0x9003: '2025:07:04 18:30:00', 0x9004: '2025:07:04 18:30:00', 0x9010: '+01:00', 0x829A: Q(1, 3), 0x829D: Q(28, 10),
                  0x8827: 200, 0x920A: Q(35, 1), 0xA430: 'Jo Bloggs', 0xA431: 'SN-778', 0xA435: 'L-1', 0xA420: 'abc123',
                  0xA433: 'Optica', 0xA434: 'Optica 35', 0x9286: b'UNICODE\x00' + 'caf\xe9 note'.encode('utf-16-be')}
    if gps:
        ex[0x8825] = {1: 'S', 2: (Q(33, 1), Q(51, 1), Q(545, 10)), 3: 'W', 4: (Q(70, 1), Q(39, 1), Q(325, 100)), 5: b'\x01', 6: Q(125, 10),
                      0x11: Q(2714, 10), 0x1D: '2025:07:04', 0x1F: Q(4, 10)}
    return ex.tobytes()


def make_cases(folder):
    """Writes the generated edge cases into `folder`; returns their paths."""
    rnd = random.Random(4128)
    logo = (ROOT / 'samples' / 'bake-club-logo.png').read_bytes()
    stall = (ROOT / 'samples' / 'IMG_4127.JPG').read_bytes()
    jpg = encoded('JPEG', quality=80)
    xmp = M.build_xmp({'creatorTool': 'Stable Diffusion XL', 'city': 'Lewes', 'country': 'UK', 'motionPhoto': True, 'people': ['Ann', 'ann ', 'Bo'],
                       'documentId': 'xmp.did:1', 'creators': ['A & B'], 'rights': 'CC <BY>',
                       'history': [{'action': 'saved', 'agent': 'Ed 1', 'when': 'now'}]})
    xmp = xmp.replace('</rdf:Description>', '<dc:subject><rdf:Bag><rdf:li>beach</rdf:li><rdf:li>\xa0Beach </rdf:li></rdf:Bag></dc:subject>'
                      '<exif:GPSLatitude>51,30.1234N</exif:GPSLatitude><exif:GPSLongitude>0,7.5W</exif:GPSLongitude>'
                      '<mwg-rs:Name>Cy</mwg-rs:Name><Iptc4xmpCore:CiEmailWork>a@b.c</Iptc4xmpCore:CiEmailWork>'
                      '<crs:Version>15</crs:Version></rdf:Description>')
    sos = next(s['offset'] for s in M.parse_jpeg(stall)['segments'] if s['type'] == 'sos')
    cases = {
        'empty.bin': b'',
        'scan-header-cut.jpg': stall[:sos + 7],
        'random.bin': rnd.randbytes(5000),
        'soi-only.jpg': stall[:2],
        'header-only.jpg': stall[:20],
        'half-exif.jpg': stall[:600],
        'bad-crc.png': logo[:-20] + bytes([logo[-20] ^ 0xFF]) + logo[-19:],
        'orient8-gps.jpg': encoded('JPEG', exif=pillow_exif(orientation=8)),
        'exif.webp': encoded('WEBP', exif=pillow_exif(gps=True), xmp=xmp.encode('utf-8')),
        'comment.gif': encoded('GIF', comment=b'Made on Sam\xe9 laptop  '),
        'exif.png': encoded('PNG', exif=pillow_exif(orientation=3), icc_profile=icc_profile('Display P3')),
        'rgba.bmp': encoded('BMP', mode='RGBA'),
        'icon.ico': encoded('ICO', size=(32, 32)),
        'photo.tif': encoded('TIFF', exif=pillow_exif()),
        'camera.dng': encoded('TIFF'),
        'motorola.tif': M.build_tiff(M.exif_spec_from_fields({'make': 'Old', 'model': 'Scanner', 'orientation': 6})),
        'drawing.svg': b'\xef\xbb\xbf  <?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>',
        'saved.jpg': b'\n <!DOCTYPE html><html><body><img src="x.jpg"></body></html>',
        'clip.mp4': M.fake_mp4(2000, 9),
        'bundle.zip': M.make_zip([{'name': 'a.txt', 'bytes': b'hello'}]),
        'doc.pdf': M.minimal_pdf(),
        'bad-xmp.jpg': insert_after_jfif(jpg, [M.jpeg_segment(0xE1, b'http://ns.adobe.com/xap/1.0/\x00<x dc:title="&#x110000;"/>')]),
    }
    for name, build in rawfiles.ALL.items():
        cases[name] = build()
    long_prompt = 'a castle at dusk, ' * 8 + '\U0001F3F0 tail'
    cases['texts.png'] = with_chunks(encoded('PNG'), [
        png_chunk('zTXt', b'Comment\x00\x00' + zlib.compress('Caf\xe9 by the sea'.encode('latin-1'))),
        png_chunk('iTXt', b'Description\x00\x01\x00en\x00Beschreibung\x00' + zlib.compress('Hall\xf6 \U0001F600'.encode('utf-8'))),
        png_chunk('iTXt', b'parameters\x00\x00\x00\x00\x00' + long_prompt.encode('utf-8')),
        png_chunk('tEXt', b'Copyright\x00Jo Bloggs'),
        png_chunk('tEXt', b'Creation Time\x002025-07-04'),
        png_chunk('zTXt', b'Broken\x00\x00\x78\x9c\xff\xff\xff'),
        png_chunk('tEXt', b'Raw profile type exif\x00\nexif\n     %d\n%s\n' % (len(pillow_exif()) + 6, (b'Exif\x00\x00' + pillow_exif()).hex().encode())),
        png_chunk('tIME', b'\x07\xe9\x07\x04\x12\x1e\x00'),
        png_chunk('caBX', b'jumbf'),
    ])
    cases['kitchen-sink.jpg'] = insert_after_jfif(jpg, [
        M.jpeg_segment(0xE0, b'JFXX\x00\x10'),
        M.exif_app1(M.build_tiff(M.exif_spec_from_fields({'make': 'Korvo', 'model': 'Korvo Z6', 'bodySerial': '99', 'makerNoteBytes': 300,
                                                          'userComment': 'hello', 'dateTime': '2024:13:01 10:00:00'}))),
        M.jpeg_segment(0xE1, b'http://ns.adobe.com/xap/1.0/\x00' + xmp.encode('utf-8')),
        M.jpeg_segment(0xE1, b'http://ns.adobe.com/xmp/extension/\x00' + bytes(100)),
        M.jpeg_segment(0xE2, b'ICC_PROFILE\x00\x02\x02' + icc_profile('Adobe RGB (1998)', mluc=False)[64:]),
        M.jpeg_segment(0xE2, b'ICC_PROFILE\x00\x01\x02' + icc_profile('Adobe RGB (1998)', mluc=False)[:64]),
        M.jpeg_segment(0xE2, b'MPF\x00' + bytes(20)),
        M.jpeg_segment(0xE3, b'maker stuff'),
        M.jpeg_segment(0xEB, b'JP\x00\x01jumb'),
        iptc_segment([(80, b'Jo Bloggs'), (85, b'Staff'), (25, b'beach'), (25, b'sea'), (90, b'Lewes'), (101, b'UK'),
                      (120, b'Caf\xe9 caption'), (116, b'(c) Jo'), (118, b'jo@example.org'), (122, b'Ed')]),
        M.jpeg_segment(0xFE, 'A comment, caf\xe9\x00\x00'.encode('utf-8')),
    ]) + jpg
    cases['unusual.jpg'] = b'\xff\xd8' + M.jpeg_segment(0xC3, bytes([8, 0, 16, 0, 16, 1, 1, 0x11, 0])) + b'\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x12\x34\xff\xd9'
    frames = [Image.new('RGBA', (40, 30), c) for c in ((255, 0, 0, 255), (0, 255, 0, 128), (0, 0, 255, 255))]
    for fmt, name in (('WEBP', 'animated.webp'), ('PNG', 'animated.png')):
        buf = io.BytesIO()
        frames[0].save(buf, fmt, save_all=True, append_images=frames[1:], duration=100, loop=0)
        cases[name] = buf.getvalue()
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        cases['rotated.heic'] = encoded('HEIF', exif=pillow_exif(orientation=6))
    except ImportError:  # pillow-heif is optional
        pass
    paths = []
    for name, data in cases.items():
        p = folder / name
        p.write_bytes(data)
        paths.append(p)
    # Damaged copies: every sample cut short at several points, then 300 copies of the samples
    # and the cases above with bytes changed (mostly in the headers, where the parsing is).
    for s in SAMPLES:
        data = s.read_bytes()
        for cut in (3, 12, 40, 100, 333, len(data) // 3, len(data) // 2, len(data) - 1):
            p = folder / ('cut%d-%s' % (cut, s.name))
            p.write_bytes(data[:cut])
            paths.append(p)
    bases = [p for p in SAMPLES + paths if p.stat().st_size]
    for k in range(300):
        src = rnd.choice(bases)
        b = bytearray(src.read_bytes())
        reach = min(len(b), rnd.choice([64, 400, 3000, 30000, len(b)]))
        for _ in range(rnd.choice([1, 2, 4, 16])):
            at = rnd.randrange(reach)
            b[at] = rnd.randrange(256) if rnd.random() < 0.5 else b[at] ^ (1 << rnd.randrange(8))
        if rnd.random() < 0.3:
            b = b[:rnd.randrange(1, len(b) + 1)]
        p = folder / ('flip%d-%s' % (k, src.name))
        p.write_bytes(bytes(b))
        paths.append(p)
    return paths


def planning_ops():
    recs = [M.analyse_file(s.read_bytes(), s.name) for s in SAMPLES]
    items = [{'name': r['name'], 'date': (r['exif'] and (r['exif']['dateTaken'] or r['exif']['dateTime'])) or '', 'width': r['width'], 'height': r['height'],
              'camera': ' '.join(p for p in ((r['exif'] or {}).get('make'), (r['exif'] or {}).get('model')) if p), 'ext': M.OUT_EXT.get(r['kind'], r['ext'])} for r in recs]
    items += [{'name': 'CON.jpg'}, {'name': 'con.JPG', 'date': '2026:11:28 09:00:00'}, {'name': 'x' * 120 + '.jpg', 'ext': 'png'},
              {'name': 'Tab\there\U0001F600.jpg', 'date': 'not a date'}, {'name': '  ..hidden..  ', 'width': 0}]
    ops = []
    for pattern in ('{name}', '{date} {n}', '{year}-{month} {camera} {w}x{h} {time}', 'Holiday {n} {bogus} {Name}', '', '{n}' * 3, '[a] (b) #c!'):
        for opts in ({}, {'order': 'name', 'lower': True, 'spaces': 'hyphen'}, {'order': 'added', 'spaces': 'underscore', 'start': 98}):
            ops.append({'op': 'planNames', 'items': items, 'pattern': pattern, 'opts': opts})
    sizes = [(6000, 4000), (4000, 6000), (1613, 1210), (1080, 1350), (100, 50), (1, 1), (0, 0), (3000, 3000), (2049, 7)]
    customs = [None, {'longEdge': 1000}, {'width': 0, 'height': 0, 'longEdge': 800}, {'limitMB': 1.5, 'quality': 0.7}]
    for p in M.PRESETS:
        for w, h in sizes:
            for custom in customs:
                ops.append({'op': 'planSize', 'preset': p['id'], 'custom': custom, 'w': w, 'h': h, 'focus': {'x': 0.2, 'y': 0.9} if w == 4000 else None})
        for facts in ({}, {'hasAlpha': True}, {'isGraphic': True}, {'hasAlpha': True, 'isGraphic': True}):
            for support in (None, {'webp': False}):
                for animated in (False, True):
                    ops.append({'op': 'chooseFormat', 'rec': {'animated': animated}, 'preset': p['id'], 'custom': {'format': 'png'} if animated and facts else None, 'facts': facts, 'support': support})
    rnd = random.Random(55)
    for w, h in ((64, 48), (48, 64), (40, 40), (90, 20), (7, 3), (1, 1), (0, 5)):
        busy = [rnd.randrange(256) for _ in range(w * h)]
        flat = [128] * (w * h)
        corner = [255 if (x > w * 0.7 and y < h * 0.4) else 20 for y in range(h) for x in range(w)]
        for gray in (busy, flat, corner):
            for a in M.ASPECTS:
                if a['ratio']:
                    ops.append({'op': 'bestCrop', 'b64': b64(bytes(gray)), 'w': w, 'h': h, 'ratio': a['ratio']})
    for kind in ('jpeg', 'png', 'gif', 'webp', 'heic', 'bmp', 'raw'):
        for p in M.PRESETS:
            for custom in (None, {'format': 'webp'}, {'format': 'png'}):
                ops.append({'op': 'formatFits', 'kind': kind, 'preset': p['id'], 'custom': custom})
    hashes = []
    for k in range(30):
        gray = [rnd.randrange(256) for _ in range(72)] if k % 3 else [100 + (i % 9) * (k % 5) for i in range(72)]
        ops.append({'op': 'dhash', 'gray': gray})
        hashes.append(M.dhash(gray))
    for a, b in zip(hashes, hashes[1:] + hashes[:1]):
        ops.append({'op': 'hamming', 'a': a, 'b': b})
    for w, h in ((1, 1), (2, 2), (3, 3), (40, 30), (17, 5)):
        ops.append({'op': 'sharpness', 'gray': [rnd.randrange(256) for _ in range(w * h)], 'w': w, 'h': h})
    base = hashes[1]
    near = ['%016x' % (int(base, 16) ^ (1 << s)) for s in (3, 17, 40)]
    items = [{'hash': x, 'sharpness': rnd.randrange(900), 'size': rnd.randrange(10 ** 6)} for x in [base] + near + hashes[2:8]] + [{'hash': None}, {'hash': base, 'sharpness': 5, 'size': 1}]
    for bits in (None, 0, 3, 64):
        ops.append({'op': 'lookAlikes', 'items': items, 'bits': bits})
    for n in (0, 1, 3, 12, 40):
        sizes = [rnd.randrange(1000, 4_000_000) for _ in range(n)]
        for limit in (14_000_000, 2_000_000, 500_000, 10_000):
            ops.append({'op': 'splitParts', 'sizes': sizes, 'limit': limit})
        items = [{'size': s, 'fixed': i % 5 == 0} for i, s in enumerate(sizes)]
        for total in (0, 14_000_000, 5_000_000, 600_000, 1000):
            ops.append({'op': 'shareBudget', 'items': items, 'total': total})
    for ratio in (None, [4, 5], [1, 1], [16, 9], [2, 7], [4]):
        ops.append({'op': 'aspectId', 'ratio': ratio})
    for p in M.PRESETS:
        for aspect in (None, [1, 1], [16, 9], [9, 16]):
            for w, h in ((4032, 3024), (3024, 4032), (500, 500)):
                ops.append({'op': 'planSize', 'preset': p['id'], 'custom': {'aspect': aspect}, 'w': w, 'h': h, 'focus': {'x': 0.9, 'y': 0.1}})
    settings_texts = ['', 'nope', '[]', '0', 'null', '"travel-light"', '{"app":"travel-light"}', '{"app":"travel-light", "x": NaN}',
                      json.dumps({'app': 'travel-light', 'preset': 'web', 'policy': {'where': 1, 'people': 'yes', 'when': 0}, 'custom': {'longEdge': '1600px', 'quality': '0', 'limitMB': 'Infinity', 'format': 'gif'},
                                  'naming': {'pattern': 'x' * 199, 'order': 'name', 'lower': [], 'spaces': 'hyphen'}}),
                      json.dumps({'app': 'travel-light', 'preset': 'nope', 'policy': 'where', 'custom': {'longEdge': 12345678901234567890123, 'quality': 7, 'limitMB': -3},
                                  'naming': {'pattern': '\U0001F600' * 100, 'order': 'added', 'lower': 0, 'spaces': 'underscore'}}),
                      '{"app":"travel-light","custom":{"longEdge":"  -0x10","quality":".5e1","limitMB":[2.5]},"naming":{"pattern":7}}',
                      '{"app":"travel-light","custom":{"aspect":null}}', '{"app":"travel-light","whole":{"mode":"split","mb":"9.5"}}',
                      '{"app":"travel-light","whole":{"mode":"zip","mb":-1}}', '{"app":"travel-light","whole":"shrink"}', '{"app":"travel-light","whole":{"mode":"shrink","mb":5000}}', '{"app":"travel-light","custom":{"aspect":[16,9]}}',
                      '{"app":"travel-light","custom":{"aspect":[5,4]}}', '{"app":"travel-light","custom":{"aspect":"4:5"}}',
                      '\ufeff{"app":"travel-light"}', '{"app":"travel-light"} x']
    ops += [{'op': 'settingsFrom', 'text': t} for t in settings_texts]
    ops += [{'op': 'settingsTo', 'settings': s} for s in (
        {'preset': 'social', 'custom': {'quality': 0.5, 'longEdge': 1e-7, 'limitMB': 2.0}, 'policy': {'where': True}, 'naming': {'pattern': 'Tab\t"q"\x01 \U0001F600', 'lower': True}},
        {'custom': None, 'policy': None}, {'preset': None, 'custom': {'2': 1, 'a': 2, '1': [1, 2.5, 1e21]}})]
    return ops


def misc_ops(folder):
    rnd = random.Random(7)
    samples = [{'path': str(s), 'name': s.name} for s in SAMPLES]
    thumb = encoded('JPEG', size=(16, 12))
    ops = [{'op': 'batch', 'files': samples}]
    ops.append({'op': 'zip', 'entries': [{'name': n, 'b64': b64(d)} for n, d in (('a.jpg', b'abc'), ('caf\xe9/\U0001F600.png', bytes(300)), ('empty', b''))],
                'stamp': {'y': 2026, 'mo': 12, 'd': 14, 'h': 23, 'mi': 59, 's': 59}})
    ops.append({'op': 'zip', 'entries': [{'name': 'old.jpg', 'b64': b64(b'x')}], 'stamp': {'y': 1970, 'mo': 1, 'd': 1, 'h': 0, 'mi': 0, 's': 1}})
    ops.append({'op': 'csv', 'rows': [['a', 'b,c', 'say "hi"', '=SUM(A1)', '-3', '+x', '@me', 'line\nbreak', None, 12, 1.5, True], []]})
    ops.append({'op': 'reportRows', 'results': [
        {'name': 'a.jpg', 'outName': 'a.jpg', 'label': 'JPEG photo', 'size': 1000000, 'outSize': 123456, 'width': 4000, 'height': 3000, 'outWidth': 2048, 'outHeight': 1536,
         'outFormat': 'JPEG', 'outQuality': 0.815, 'location': {'lat': 1, 'lon': 2}, 'removed': ['Location', 'Device'], 'notes': ['One.', 'Two.']},
        {'name': 'b.pdf', 'outName': '', 'label': 'PDF document', 'size': 595, 'outSize': '', 'width': 0, 'height': 0, 'outWidth': 0, 'outHeight': 0,
         'outFormat': 'not packed', 'outQuality': None, 'location': None, 'removed': [], 'notes': ['This is a PDF document, not a photo.']},
        {'name': 'c.png', 'size': 10, 'outSize': 25, 'outQuality': 0.005}]})
    for w, h, kind in ((96, 96, 'photo'), (256, 64, 'flat'), (5, 3, 'alpha'), (1, 1, 'photo'), (3, 0, 'photo')):
        px = bytearray()
        for i in range(w * h):
            if kind == 'photo':
                px += bytes([rnd.randrange(256) for _ in range(3)]) + bytes([255])
            elif kind == 'flat':
                px += bytes([200, 200, 200 if i % 7 else 10, 255])
            else:
                px += bytes([0, 0, 0, 0 if i % 2 else 255])
        ops.append({'op': 'classify', 'b64': b64(bytes(px)), 'w': w, 'h': h})
    for opts in ({'quality': 0.82, 'maxBytes': 0}, {'quality': 0.9, 'maxBytes': 500000}, {'quality': 0.9, 'maxBytes': 300000, 'minQuality': 0.55},
                 {'quality': 0.8, 'maxBytes': 50000}, {'quality': 0.8, 'maxBytes': 1500, 'lossless': True}, {'quality': 0.5, 'maxBytes': 200000, 'minQuality': 0.5},
                 {'maxBytes': 1001}, {'quality': 1, 'maxBytes': 999999, 'minQuality': 0.3}):
        ops.append({'op': 'fit', 'opts': opts})
    ops.append({'op': 'humanBytes', 'values': [0, 1, 999, 1000, 1049, 1050, 1150, 1250, 9949, 9950, 9999, 10000, 10500, 999499, 999500, 999999, 1e6, 1125000,
                                               1135000, 1005000, 9995000, 9999999, 10050000, 10150000, 999949999, 999950000, 1e9, 1234567890, 1.5, -5, 2 ** 53, 1e21]})
    ops.append({'op': 'dates', 'values': ['2026:11:28 14:51:33', '2026-11-28T14:51', '2026:13:01 00:00:00', '2026:00:01 00:00:00', '2026:11:28', '', None, 'x', '2026:1:2 3:4:5']})
    ops.append({'op': 'safeName', 'values': ['a/b\\c:d*e?f"g<h>i|j', 'con', 'COM1', 'lpt9.txt', '  .-x-.  ', '#%&{}$!\'@+`=~^;,[]()', 'a--b---c', '', '...', 'x' * 99 + ' y',
                                             '\U0001F600' * 60, 'a\u3000b\xa0', 'Tab\there', 'nul']})
    for raw in (b'plain', b'caf\xc3\xa9', b'\xe2\x82', b'\xe2\x82A', b'\xf0\x9f\x98\x80', b'\xed\xa0\x80', b'\xc0\xaf', b'\xf4\x90\x80\x80', b'\xff\xfe\x80abc', b'\xe0\x80\x80', bytes(range(256))):
        ops.append({'op': 'utf8', 'b64': b64(raw)})
    for name in ('photo.JPG', 'photo.jpeg', 'x.png', 'noext', 'a.b.c.TIFF', 'trailing.jpg\n', 'dir/x.HEIC'):
        ops.append({'op': 'sniff', 'path': str(ROOT / 'samples' / 'IMG_4127.JPG'), 'name': name})
    ops.append({'op': 'haversine', 'pairs': [[{'lat': 50.84117, 'lon': -0.14561}, {'lat': 50.86143, 'lon': -0.13492}], [{'lat': 0, 'lon': 0}, {'lat': 0, 'lon': 180}],
                                             [{'lat': 51.5, 'lon': -0.1}, {'lat': 51.5, 'lon': -0.1}]]})
    ops.append({'op': 'recipes', 'thumb': b64(thumb)})
    ops.append({'op': 'recipes'})
    ops.append({'op': 'buildTiff', 'spec': {'ifd0': [[0x010F, 2, 'Caf\xe9 \U0001F600'], [0x0112, 3, [8]], [0x9C9B, 1, [65, 0, 66, 0]]],
                                            'exif': [[0x9204, 10, [[-1, 3]]], [0x8827, 8, [-5, 7]], [0x9201, 9, [-70000]], [0xA500, 11, [1.5]], [0xA501, 12, [2.5, 3]],
                                                     [0x9286, 7, list(range(40))], [0xA002, 4, [4294967295]]],
                                            'gps': [[0x0002, 5, [[51, 1], [30, 1], [123456, 10000]]]], 'thumbnail': b64(thumb)}})
    ops.append({'op': 'buildTiff', 'spec': {'ifd0': []}})
    jpg, png, webp = encoded('JPEG'), encoded('PNG'), encoded('WEBP', quality=70)
    lossless_alpha = encoded('WEBP', mode='RGBA', lossless=True)
    spec = M.exif_spec_from_fields({'make': 'A', 'model': 'B', 'orientation': 6, 'gps': {'lat': -33.9, 'lon': 151.2, 'alt': -3}})
    spec_json = dict(spec, thumbnail=b64(thumb))
    for name, data in (('enc.jpg', jpg), ('enc.png', png), ('enc.webp', webp), ('alpha.webp', lossless_alpha), ('bare.jpg', b'\xff\xd8' + jpg[20:])):
        (folder / name).write_bytes(data)
    ops += [
        {'op': 'assembleJpeg', 'path': str(folder / 'enc.jpg'), 'opts': {'exif': spec_json, 'xmp': 'x\U0001F600', 'comment': 'c', 'trailing': b64(b'tail'), 'truncate': 0.9}},
        {'op': 'assembleJpeg', 'path': str(folder / 'bare.jpg'), 'opts': {'exif': spec_json}},
        {'op': 'assemblePng', 'path': str(folder / 'enc.png'), 'opts': {'exif': spec_json, 'texts': [{'key': 'A', 'text': 'b\xe9'}, {'key': 'X', 'type': 'iTXt', 'text': '\U0001F600'}],
                                                                     'time': {'y': 2026, 'mo': 12, 'd': 14, 'h': 300, 'mi': 1, 's': 2}}},
        {'op': 'assembleWebp', 'path': str(folder / 'enc.webp'), 'opts': {'exif': spec_json, 'xmp': '<x/>'}},
        {'op': 'assembleWebp', 'path': str(folder / 'alpha.webp'), 'opts': {'alpha': True}},
        {'op': 'fakeMp4', 'n': 5000, 'seed': 4131}, {'op': 'fakeMp4', 'n': 0, 'seed': 0},
        {'op': 'minimalPdf'},
    ]
    ops += [{'op': 'mulberry', 'seed': s, 'count': 50} for s in (0, 1, 7, 4131, 4294967295, -5, 2.7)]
    for r in M.sample_recipes():
        enc = {'jpeg': jpg, 'png': png, 'webp': webp}.get(r['kind'], b'embedded bytes')
        recipe = dict(r, motionVideo=3000) if r.get('motionVideo') else r
        ops.append({'op': 'finishSample', 'recipe': recipe, 'b64': b64(enc), 'thumb': b64(thumb) if r.get('thumb') else None})
    return ops


@unittest.skipIf(NODE is None, 'Node is not installed')
@unittest.skipIf(Image is None, 'Pillow is not installed')
class AgreementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = Path(cls.tmp.name)
        files = [(p, p.name) for p in SAMPLES] + [(p, p.name.split('-', 1)[1] if p.name.startswith(('cut', 'flip')) else p.name) for p in make_cases(folder)]
        ops = []
        for path, name in files:
            ops.append({'op': 'analyse', 'path': str(path), 'name': name})
            ops.append({'op': 'strip', 'path': str(path), 'name': name, 'policy': None})
            if not path.name.startswith(('cut', 'flip')):
                for policy in POLICIES[1:]:
                    ops.append({'op': 'strip', 'path': str(path), 'name': name, 'policy': policy})
                for rotate in (True, False):
                    ops.append({'op': 'keptSpec', 'path': str(path), 'name': name, 'policy': ALL_KEEP, 'rotateNote': rotate})
        ops.append({'op': 'batch', 'files': [{'path': str(p), 'name': n} for p, n in files if not p.name.startswith(('cut', 'flip'))]})
        ops += planning_ops() + misc_ops(folder)
        run = subprocess.run([NODE, str(ROOT / 'tests' / 'js_model.js')], input=json.dumps({'ops': ops}).encode('utf-8'),
                             capture_output=True, timeout=600)
        if run.returncode:
            raise AssertionError('js_model.js failed:\n' + run.stderr.decode('utf-8', 'replace'))
        cls.ops = ops
        cls.js = json.loads(run.stdout.decode('utf-8'))['results']

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, kinds):
        failures = []
        for op, js in zip(self.ops, self.js):
            if op['op'] not in kinds:
                continue
            py = normalise(PY_OPS[op['op']](op))
            if op['op'] == 'haversine':  # Node and C use different sine routines; agree to the micrometre
                py = [round(x, 6) for x in py]
                js = [round(x, 6) for x in js]
            diffs = differences(normalise(js), py)
            if diffs:
                label = {k: v for k, v in op.items() if k in ('op', 'name', 'pattern', 'preset', 'w', 'h', 'policy', 'text')}
                failures.append('%s\n' % json.dumps(label)[:300] + '\n'.join('    %s: js=%r py=%r' % (p, str(a)[:200], str(b)[:200]) for p, a, b in diffs))
        self.assertFalse(failures, '\n%d disagreements:\n%s' % (len(failures), '\n'.join(failures[:12])))

    def test_reading_files(self):
        self.check({'analyse', 'sniff', 'utf8'})

    def test_cleaning(self):
        self.check({'strip', 'keptSpec', 'buildTiff'})

    def test_batch(self):
        self.check({'batch', 'haversine'})

    def test_planning(self):
        self.check({'planSize', 'chooseFormat', 'classify', 'fit', 'bestCrop', 'aspectId', 'shareBudget', 'splitParts', 'formatFits', 'dhash', 'hamming', 'sharpness', 'lookAlikes'})

    def test_names_and_records(self):
        self.check({'planNames', 'safeName', 'zip', 'csv', 'reportRows', 'humanBytes', 'dates', 'settingsFrom', 'settingsTo'})

    def test_samples_builders(self):
        self.check({'recipes', 'assembleJpeg', 'assemblePng', 'assembleWebp', 'finishSample', 'fakeMp4', 'minimalPdf', 'mulberry'})

    def test_the_cases_cover_what_they_should(self):
        kinds = {json.dumps(r.get('kind')) for op, r in zip(self.ops, self.js) if op['op'] == 'analyse'}
        for k in ('jpeg', 'png', 'webp', 'gif', 'bmp', 'tiff', 'raw', 'ico', 'svg', 'html', 'pdf', 'zip', 'video', 'empty', 'unknown'):
            self.assertIn(json.dumps(k), kinds)
        bad_refs = [r for op, r in zip(self.ops, self.js) if op['op'] == 'analyse' and op.get('name') == 'bad-xmp.jpg']
        self.assertTrue(bad_refs, 'the out-of-range character reference case should be in the job')
        self.assertTrue(all(r.get('kind') for r in bad_refs), 'a file with a bad XMP character reference is still read')


if __name__ == '__main__':
    unittest.main()
