"""Pictures in, pictures out: the browser app's pipeline (src/ui/30-pipeline.js) with Pillow.

Pillow decodes, turns, measures, resizes, crops and encodes; every decision (size, format,
the quality search, what is kept and the "never hand back a heavier copy" rule) is the
model's, made exactly as the app makes it. HEIC photos are converted when the optional
pillow-heif package is installed.
"""

import io

from PIL import Image, ImageCms, ImageFile, ImageOps

from . import model as M

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF = True
except ImportError:  # optional: without it HEIC photos are reported, not converted
    HEIF = False

# Pillow can save WebP, so the WebP preset is honoured (the app asks the browser).
SUPPORT = {'webp': True}

REPAIRED = ('Repaired so it opens: given a proper ending, the part that arrived is kept and the rest shows grey. '
            'If you still have the original, copy it again.')


# Sources saved with lossy compression are photos, never flat artwork, so they stay photos.
LOSSY = ('jpeg', 'heic', 'avif', 'raw')


class Unreadable(Exception):
    """The picture could not be opened; the message says why in plain words."""


def _decode(data, truncated_ok):
    previous = ImageFile.LOAD_TRUNCATED_IMAGES
    ImageFile.LOAD_TRUNCATED_IMAGES = truncated_ok
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = previous


def _to_srgb(img, icc):
    """Converts pixels described by an embedded colour profile to plain sRGB, as browsers
    do when they draw a picture; the packed copy carries no profile."""
    if not icc or img.mode not in ('RGB', 'RGBA', 'CMYK'):
        return img
    try:
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        if img.mode != 'CMYK' and 'srgb' in ImageCms.getProfileDescription(src).lower():
            return img
        return ImageCms.profileToProfile(img, src, ImageCms.createProfile('sRGB'), outputMode='RGBA' if img.mode == 'RGBA' else 'RGB')
    except (ImageCms.PyCMSError, OSError, ValueError):
        return img


def _normalise(img):
    """RGB, or RGBA when the picture has see-through parts."""
    if img.mode == 'RGBA':
        return img
    if img.mode in ('LA', 'PA', 'La', 'RGBa') or 'transparency' in img.info:
        return img.convert('RGBA')
    if img.mode.startswith('I'):  # 16-bit greys: scale down rather than clip
        img = img.convert('I').point(lambda v: v * (1 / 257)).convert('L')
    return img.convert('RGB')


def open_picture(data, rec):
    """Decodes a file's bytes the right way up, in sRGB. Returns (image, notes)."""
    if rec['kind'] == 'heic' and not HEIF:
        raise Unreadable('HEIC photos need the optional pillow-heif package to be converted; install it with pip install pillow-heif')
    notes = []
    pv = rec.get('preview')
    if pv:  # a RAW file is drawn from the JPEG preview the camera saved inside it
        data = data[pv['offset']:pv['offset'] + pv['length']]
    try:
        try:
            img = _decode(data, False)
        except OSError as e:
            truncated = rec['kind'] == 'jpeg' and any(p['code'] == 'truncated' for p in rec['problems'])
            if not truncated or 'truncated' not in str(e):
                raise
            img = _decode(data, True)
            notes.append(REPAIRED)
    except Image.DecompressionBombError:
        raise Unreadable('The picture is too large to open safely here (%s).' % rec['label']) from None
    except Exception as e:  # Pillow raises many kinds of error for damaged files
        raise Unreadable('The picture could not be opened (%s): %s. The file may be damaged.' % (rec['label'], e)) from None
    icc = img.info.get('icc_profile')
    img = ImageOps.exif_transpose(img)
    turn = rec.get('previewTurn') or 0
    if turn:  # the preview is stored as the sensor saw it; turn it clockwise as the camera said
        img = img.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[turn])
    return _normalise(_to_srgb(img, icc)), notes


def picture_facts(img, rec):
    """Transparency and flatness, measured as the app's prepareItem measures them."""
    w, h = img.size
    s = min(1, 320 / max(w, h))
    pw = max(1, M.js_round(w * s))
    sw, sh = min(pw, 96), min(max(1, M.js_round(h * s)), 96)
    small = img.resize((sw, sh), Image.BILINEAR).convert('RGBA')
    alpha = M.classify_pixels(small.tobytes(), sw, sh)
    facts = {'hasAlpha': alpha['hasAlpha'], 'alphaShare': alpha['alphaShare'], 'flatShare': 0, 'distinct': 0, 'isGraphic': False}
    if rec['kind'] not in LOSSY:  # a lossy photo's own compression noise means it never reads as flat
        strip = min(pw, 256)
        x0, y0 = max(0, M.js_round(w / 2 - strip / 2)), max(0, M.js_round(h / 2 - 32))
        mid = img.crop((x0, y0, x0 + strip, y0 + 64)).convert('RGBA')
        flat = M.classify_pixels(mid.tobytes(), strip, 64)
        facts.update(flatShare=flat['flatShare'], distinct=flat['distinct'], isGraphic=flat['isGraphic'])
    return facts


def detail_focus(img, ratio):
    """Where to cut a shape so the most detail stays in: the model's best_crop_focus on a
    small grey copy (at most 64 pixels a side), as the app does."""
    w, h = img.size
    s = min(1, 320 / max(w, h)) * min(1, 64 / max(1, M.js_round(max(w, h) * min(1, 320 / max(w, h)))))
    gw, gh = max(1, M.js_round(w * s)), max(1, M.js_round(h * s))
    grey = img.convert('RGB').resize((gw, gh), Image.BILINEAR).convert('L')
    return M.best_crop_focus(list(grey.tobytes()), gw, gh, ratio)


def _grey(img, w, h):
    return list(img.convert('RGB').resize((w, h), Image.BILINEAR).convert('L').tobytes())


def look_hash(img):
    """The look-alike hash: the model's dhash on a 9 x 8 greyscale copy, as the app makes it."""
    return M.dhash(_grey(img, 9, 8))


def look_sharpness(img):
    """Edge sharpness measured at 1024 pixels across, where a shaky shot shows."""
    w, h = img.size
    s = min(1, 1024 / max(w, h))
    gw, gh = max(1, M.js_round(w * s)), max(1, M.js_round(h * s))
    return M.sharpness(_grey(img, gw, gh), gw, gh)


def look_alikes(pictures):
    """pictures: [(name, image or None, size)]. Returns [{'names': [...], 'best': name,
    'sharpness': {name: value}}] for each set of near-identical shots."""
    items = [{'hash': look_hash(img) if img is not None else None, 'size': size} for _, img, size in pictures]
    out = []
    for group in M.look_alike_groups(items):
        for i in group:
            items[i]['sharpness'] = look_sharpness(pictures[i][1])
        best = M.sharpest_of(list(range(len(group))), [items[i] for i in group])
        out.append({'names': [pictures[i][0] for i in group], 'best': pictures[group[best]][0],
                    'sharpness': {pictures[i][0]: items[i]['sharpness'] for i in group}})
    return out


def _render(img, plan, scale):
    ow, oh = max(1, M.js_round(plan['width'] * scale)), max(1, M.js_round(plan['height'] * scale))
    c = plan['crop']
    if not c and (ow, oh) == img.size:
        return img
    box = (c['x'], c['y'], c['x'] + c['width'], c['y'] + c['height']) if c else None
    return img.resize((ow, oh), Image.LANCZOS, box=box)


def encode(pic, fmt, quality):
    """Saves a picture with nothing hidden in it: no EXIF, no profile, no comments."""
    if fmt == 'jpeg' and pic.mode == 'RGBA':
        flat = Image.new('RGB', pic.size, (255, 255, 255))
        flat.paste(pic, mask=pic.getchannel('A'))
        pic = flat
    clean = pic.copy()
    clean.info = {}
    buf = io.BytesIO()
    if fmt == 'jpeg':
        clean.save(buf, 'JPEG', quality=M.js_round(quality * 100), optimize=True)
    elif fmt == 'webp':
        clean.save(buf, 'WEBP', quality=M.js_round(quality * 100))
    else:
        clean.save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def with_kept_details(out, data, rec, fmt, policy, facts):
    """Writes back what the person chose to keep (the turn-the-picture note is not needed:
    re-saved copies are turned for good)."""
    spec = M.kept_exif_spec(data, rec, policy, False)
    if not spec:
        return out
    if fmt == 'jpeg':
        return M.assemble_jpeg(out, {'exif': spec})
    if fmt == 'png':
        return M.assemble_png(out, {'exif': spec})
    if fmt == 'webp':
        return M.assemble_webp(out, {'exif': spec, 'alpha': facts.get('hasAlpha')})
    return out


def _done(out, rec, policy, **info):
    info.update(status='done', bytes=out, size=len(out), verify=M.verify_output(out, rec['name'], policy))
    return info


def pack_picture(data, rec, preset, policy=None, focus=None):
    """The app's processItem for one file. Returns a dict shaped like the app's `it.out`
    with status 'done', or {'status': 'skip' or 'cannot', 'reason': ...}."""
    stop = next((p for p in rec['problems'] if p['level'] == 'stop'), None)
    if stop:
        return {'status': 'skip', 'reason': stop['text'], 'short': stop.get('short', stop['text'])}
    img, facts, opened = None, {}, []
    if not rec['animated'] and not M.js_truthy(preset.get('lossless')):
        if rec['decode'] == 'no':
            return {'status': 'cannot', 'reason': 'A %s cannot be opened as a picture.' % rec['label']}
        try:
            img, opened = open_picture(data, rec)
        except Unreadable as e:
            return {'status': 'cannot', 'reason': str(e)}
        facts = picture_facts(img, rec)
    choice = M.choose_format(rec, preset, facts, SUPPORT)
    if choice['formats'][0] == 'keep':
        res = M.strip_bytes(data, rec, policy)
        if not res['bytes']:
            return {'status': 'cannot', 'reason': res['notes'][0]}
        return _done(res['bytes'], rec, policy, format=rec['kind'], width=rec['width'], height=rec['height'], quality=None,
                     lossless=True, reason=choice['reason'], notes=res['notes'], scale=1,
                     fits=not preset['maxBytes'] or len(res['bytes']) <= preset['maxBytes'])

    if focus is None and preset.get('aspect'):
        focus = detail_focus(img, preset['aspect'])
    plan = M.plan_size(img.width, img.height, preset, focus)
    q = preset.get('quality') or 0.85
    cache = {}

    def encoder(fmt):
        def run(quality, scale):
            key = M.js_to_fixed(scale, 4)
            if key not in cache:
                cache[key] = _render(img, plan, scale)
            pic = cache[key]
            out = encode(pic, fmt, quality)
            return {'size': len(out), 'bytes': out, 'width': pic.width, 'height': pic.height}
        return run

    first, best, reason = choice['formats'][0], None, choice['reason']
    for f in choice['formats']:
        fit = M.fit_to_bytes(encoder(f), {'quality': q, 'maxBytes': preset['maxBytes'], 'lossless': f == 'png', 'minQuality': min(q, 0.55)})
        cand = {'format': f, 'fit': fit}
        if best is None:
            best = cand
        elif first == 'png' and best['format'] == 'png' and f == 'jpeg':
            # Keep PNG for screenshots unless it is more than twice the size, or misses the limit.
            if not best['fit']['fits'] or best['fit']['result']['size'] > fit['result']['size'] * 2.2:
                best = cand
                reason = 'Looks like a screenshot or artwork, but as PNG it would be much bigger, so it is saved as a high-quality JPEG.'
        elif first == 'webp' and best['format'] == 'webp' and not best['fit']['fits'] and fit['fits']:
            best = cand
        if best['fit']['fits'] and first != 'png':
            break
    r, fit = best['fit']['result'], best['fit']
    out = with_kept_details(r['bytes'], data, rec, best['format'], policy, facts)
    # Never hand back a heavier copy: if re-saving did not make it clearly smaller, keep the
    # original pixels and just remove the hidden details.
    if rec['canStrip'] and M.format_fits(rec['kind'], preset) and not plan['crop'] and len(out) >= rec['size'] * 0.95:
        res = M.strip_bytes(data, rec, policy)
        if res['bytes'] and (not preset['maxBytes'] or len(res['bytes']) <= preset['maxBytes']):
            return _done(res['bytes'], rec, policy, format=rec['kind'], width=rec['width'], height=rec['height'], quality=None, lossless=True,
                         reason='Already compact: re-saving made it ' + ('bigger' if len(out) > rec['size'] else 'barely smaller')
                         + ', so the original pixels are kept and only the hidden details are removed.',
                         notes=res['notes'], fits=True, scale=1)
    notes = list(opened)
    if not fit['fits']:
        notes.append('Even at the lowest sensible quality this photo is over the limit, so it was also made smaller.')
    if fit['scale'] < 1:
        notes.append('Made smaller than the preset (%d \xd7 %d) to fit under %s.' % (r['width'], r['height'], M.human_bytes(preset['maxBytes'])))
    return _done(out, rec, policy, format=best['format'], width=r['width'], height=r['height'],
                 quality=None if best['format'] == 'png' else fit['quality'], lossless=False, reason=reason, notes=notes,
                 fits=fit['fits'], scale=fit['scale'], tries=fit['tries'], crop=plan['crop'])


def preview_jpeg(data, rec, size=320):
    """A small JPEG of the picture as it looks (for the contact sheet), or None."""
    if rec['decode'] == 'no' or any(p['level'] == 'stop' for p in rec['problems']):
        return None
    try:
        img, _ = open_picture(data, rec)
    except Unreadable:
        return None
    img.thumbnail((size, size), Image.LANCZOS)
    return encode(img, 'jpeg', 0.8)
