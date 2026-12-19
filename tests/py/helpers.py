"""Shared bits for the tests: where the samples are, a tiny PDF writer for
made-up pages, and running the command line with its output captured."""

import contextlib
import io
import os

from underneath import cli

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def sample(*parts):
    return os.path.join(ROOT, 'samples', *parts)


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def make_pdf(pages, catalog_extra=b'', info=None, objects=()):
    """A PDF from page descriptions: dicts with 'content' (bytes), and
    optionally 'rotate', 'size', 'resources' (more resource entries) and
    'annots' (list of annotation dict bytes,
    where b'%PAGE%' stands for the page's own reference and b'%OBJ0%' for the
    first of ``objects``). Objects 1 and 2 are the catalog and page tree, 3
    is Helvetica, and ``objects`` follow from 4."""
    objs = {1: None, 2: None, 3: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'}
    for k, body in enumerate(objects):
        objs[4 + k] = body
    kids, fields = [], []
    for pg in pages:
        content = pg['content']
        c = len(objs) + 1
        objs[c] = b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream'
        p = len(objs) + 1
        objs[p] = None
        refs = []
        for a in pg.get('annots', []):
            n = len(objs) + 1
            for k in range(len(objects)):
                a = a.replace(b'%%OBJ%d%%' % k, b'%d 0 R' % (4 + k))
            objs[n] = a.replace(b'%PAGE%', b'%d 0 R' % p)
            refs.append(n)
            if b'/Widget' in a:
                fields.append(n)
        w, h = pg.get('size', (595, 842))
        annots = b' /Annots [' + b' '.join(b'%d 0 R' % r for r in refs) + b']' if refs else b''
        objs[p] = (b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Rotate %d /Resources << /Font << /F1 3 0 R >>%s >> /Contents %d 0 R%s >>'
                   % (w, h, pg.get('rotate', 0), pg.get('resources', b''), c, annots))
        kids.append(p)
    form = b' /AcroForm << /Fields [' + b' '.join(b'%d 0 R' % f for f in fields) + b'] /DA (/Helv 0 Tf 0 g) >>' if fields else b''
    objs[1] = b'<< /Type /Catalog /Pages 2 0 R' + form + catalog_extra + b' >>'
    objs[2] = b'<< /Type /Pages /Kids [' + b' '.join(b'%d 0 R' % k for k in kids) + b'] /Count %d >>' % len(kids)
    if info:
        objs[len(objs) + 1] = info
    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    offsets = {}
    for n in sorted(objs):
        offsets[n] = out.tell()
        out.write(b'%d 0 obj\n' % n + objs[n] + b'\nendobj\n')
    xref = out.tell()
    out.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1))
    for n in sorted(objs):
        out.write(b'%010d 00000 n \n' % offsets[n])
    trailer = b'<< /Size %d /Root 1 0 R%s >>' % (len(objs) + 1, b' /Info %d 0 R' % len(objs) if info else b'')
    out.write(b'trailer\n' + trailer + b'\nstartxref\n%d\n%%%%EOF\n' % xref)
    return out.getvalue()


def text_op(x, y, s, size=12):
    return b'BT /F1 %d Tf %d %d Td (%s) Tj ET\n' % (size, x, y, s.encode('cp1252'))


def run_cli(*args):
    """Run the command line in this process; returns (exit code, printed text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main([str(a) for a in args])
    return code, buf.getvalue()
