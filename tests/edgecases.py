"""Small hand-made mail files that go after the corners of both readers.

build(folder) writes them and returns their paths. The agreement test reads
every one with the browser model and with the companion and compares the two;
the companion's own tests use some of them directly.
"""

import base64
import hashlib
import io
import os
import struct
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'samples'))
_saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # keep samples/ free of __pycache__
import writers as W  # noqa: E402
sys.dont_write_bytecode = _saved

CRLF = b'\r\n'


def eml(headers, body, nl=CRLF):
    """headers: list of (name, value) with str or bytes values; body: bytes."""
    lines = []
    for k, v in headers:
        lines.append(k.encode() + b': ' + (v if isinstance(v, bytes) else v.encode('utf-8')))
    return nl.join(lines) + nl + nl + body


def simple(subject, ctype, body, cte=None, extra=(), mid=True, date='Tue, 15 Dec 2026 09:12:00 +0000', frm='Ana <ana@x.example>'):
    h = [('From', frm), ('To', 'Ben <ben@x.example>'), ('Subject', subject)]
    if date:
        h.append(('Date', date))
    if mid:
        h.append(('Message-ID', '<%s@x.example>' % hashlib.sha1(subject.encode()).hexdigest()[:12] if mid is True else mid))
    h += [('MIME-Version', '1.0'), ('Content-Type', ctype)]
    if cte:
        h.append(('Content-Transfer-Encoding', cte))
    return eml(h + list(extra), body)


def multipart(subtype, parts, boundary='zzBOUNDzz', extra=''):
    out = b'Preamble text.\r\n'
    for p in parts:
        out += b'--' + boundary.encode() + CRLF + p
        if not p.endswith(CRLF):
            out += CRLF
    return out + b'--' + boundary.encode() + b'--' + CRLF, 'multipart/%s; boundary="%s"%s' % (subtype, boundary, extra)


def part(headers, body):
    return CRLF.join(k.encode() + b': ' + (v if isinstance(v, bytes) else v.encode('utf-8')) for k, v in headers) + CRLF + CRLF + body


def b64(data):
    return W.b64_lines(data).encode()


PDF = W.make_pdf('Edge case', ['A small PDF used in the edge cases.'])
PNG = W.make_png(4, 3, lambda x, y: (x * 60, y * 80, 120))


def charset_files():
    out = {}
    win = bytes(range(0x80, 0xA0)) + b' caf\xe9'
    out['cs-latin1-c1.eml'] = simple('C1 bytes', 'text/plain; charset="ISO-8859-1"', win)
    out['cs-utf7.eml'] = simple('UTF-7', 'text/plain; charset=utf-7', b'Hi Mom -+Jjo--! A+ImIDkQ. +AKM-1 +2D3eAA-')
    out['cs-unknown.eml'] = simple('Unknown', 'text/plain; charset=x-made-up', 'Caf\u00e9 \u20ac'.encode('utf-8'))
    out['cs-unknown-latin.eml'] = simple('Unknown 8-bit', 'text/plain; charset=x-made-up', b'caf\xe9')
    out['cs-wrong-utf8.eml'] = simple('Not UTF-8', 'text/plain; charset=utf-8', b'na\xefve \x81')
    out['cs-none.eml'] = simple('No charset', 'text/plain', b'gr\xfc\xdfe')
    out['cs-none-utf8.eml'] = simple('No charset, UTF-8', 'text/plain', 'gr\u00fc\u00dfe \U0001F600'.encode('utf-8'))
    out['cs-1250.eml'] = simple('=?windows-1250?Q?=8Ae=9Ae?=', 'text/plain; charset=windows-1250', '\u0160\u0165astn\u00fd'.encode('cp1250'))
    out['cs-koi8.eml'] = simple('KOI8', 'text/plain; charset=koi8-r', '\u041f\u0440\u0438\u0432\u0435\u0442'.encode('koi8_r'))
    out['cs-sjis.eml'] = simple('SJIS', 'text/plain; charset=Shift_JIS', '\u65e5\u672c\u8a9e'.encode('cp932'))
    out['cs-gbk-euro.eml'] = simple('GBK', 'text/plain; charset=gb2312', b'\x80 ' + '\u4e2d\u6587'.encode('gbk'))
    out['cs-utf16.eml'] = simple('UTF-16', 'text/plain; charset=utf-16', b64(b'\xff\xfe' + 'Hello \U0001F600'.encode('utf-16-le')), 'base64')
    out['cs-bom.eml'] = simple('BOM', 'text/plain; charset="utf-8"', b'\xef\xbb\xbfStarts with a BOM')
    out['cs-quoted-star.eml'] = simple('Star', "text/plain; charset='UTF-8*en'", 'caf\u00e9'.encode('utf-8'))
    return out


def header_files():
    out = {}
    split = base64.b64encode('Caf\u00e9 \u20ac'.encode('utf-8'))
    words = '=?utf-8?B?%s?= =?UTF-8?B?%s?=' % (split[:8].decode(), base64.b64encode(base64.b64decode(split)[6:]).decode())
    h = [('From', '=?iso-8859-1?Q?Jos=E9_Mar=EDa?= <jose@x.example>, "Smith, J." <j@x.example>, plain@x.example (Plain Person)'),
         ('To', 'undisclosed-recipients:;'), ('Cc', 'Team: a@x.example, <@route:b@x.example>;, "Quote \\" Me" <q@x.example>'),
         ('Subject', words + '\r\n\t folded =?utf-8?Q?and_q_=E2=82=AC?= \u2028 x\u00a0y\x1cz\ufeff'),
         ('Date', 'Mon, 2 Jan 06 10:00:00 +0100 (CET)'), ('Message-ID', 'no-angle-brackets@x.example'),
         ('References', '<a@x> junk <b@x>'), ('In-Reply-To', '<a@x>'), ('X-Gmail-Labels', 'Inbox,"Work, 2026",Starred'),
         ('MIME-Version', '1.0'), ('Content-Type', 'text/plain; charset=utf-8')]
    out['hdr-words.eml'] = eml(h, 'Body \u2028 with a line separator   \n'.encode('utf-8'))
    body, ct = multipart('mixed', [
        part([('Content-Type', 'text/plain')], b'See attached.'),
        part([('Content-Type', 'application/pdf'), ('Content-Transfer-Encoding', 'base64'),
              ('Content-Disposition', "attachment; filename*0*=utf-8''%E2%82%AC%20rate; filename*1=\" card.pdf\"")], b64(PDF)),
        part([('Content-Type', 'application/octet-stream; name="=?utf-8?B?w6l0w6kucGRm?="'),
              ('Content-Transfer-Encoding', 'base64')], b64(PDF + b'2')),
        part([('Content-Type', 'application/octet-stream'), ('Content-Transfer-Encoding', 'base64'),
              ('Content-Disposition', 'attachment; filename="a\\"b\\\\c.txt"')], b64(b'quoted name')),
        part([('Content-Type', 'image/png'), ('Content-Transfer-Encoding', 'base64'), ('Content-ID', '<pic1@x>')], b64(PNG)),
        part([('Content-Type', 'application/x-thing'), ('Content-Transfer-Encoding', 'base64')], b64(b'no name at all')),
        part([('Content-Type', 'text/plain; name*=iso-8859-1\'\'caf%E9.txt')], b'latin name'),
    ])
    out['hdr-params.eml'] = simple('Params', ct, body)
    return out


def date_files():
    out = {}
    dates = ['Thu, 31 Feb 2026 10:00:00 +0000', '2 Jan 999 10:00', 'Tue Mar  3 10:11:12 2020', 'Tue Mar  3 10:11:12 +0200 2020',
             'March 3, 2020, 10:11 EDT', '2026-04-31T10:00:00Z', '2026-13-01 10:00:00+05:30', 'Sun, 1 Mar 2026 23:59:60 XYZ',
             '1 Jan 2026 25:00 +0000', '31 Dec 49 23:00 -1200', 'Wed, 01 Jan 1600 00:00:00 +9959']
    for i, d in enumerate(dates):
        out['date-%02d.eml' % i] = simple('Date %d' % i, 'text/plain', b'x', date=d, mid=False)
    out['date-received.eml'] = simple('Received', 'text/plain', b'x', date='garbage', mid=False,
                                      extra=[('Received', 'from a by b; Fri, 4 Dec 2026 08:31:02 +0100')])
    out['date-none.eml'] = simple('No date', 'text/plain', b'x', date=None, mid=False)
    return out


def mime_files():
    out = {}
    inner_body, inner_ct = multipart('mixed', [part([('Content-Type', 'text/plain')], b'Inner text'),
                                               part([('Content-Type', 'application/pdf'), ('Content-Transfer-Encoding', 'base64'),
                                                     ('Content-Disposition', 'attachment; filename="inner.pdf"')], b64(PDF))], 'inB')
    inner = simple('Inner', inner_ct, inner_body)
    html = ('<html><head><title>T</title><style>p{color:red}</style><script>alert(1)</script></head><body onload="x()">'
            '<!-- c --><p>Caf&eacute; &amp; &#x1F600; &#xD83D;&#xDE00; &#55357;&#56832; &nbsp;&euro;&bogus; &AMP;</p>'
            '<ul><li>One</li><li>Two</li></ul><table><tr><td>a</td><th>b</th></tr></table><br/><img src="cid:pic2@x">'
            '<a href="javascript:alert(1)">bad</a><a href="https://x.example/a?b=1&amp;c=2">good</a>'
            '<img src="https://t.example/open?u=1" width="1" height="1"><img src="//cdn.example/p.png" style="background:url(cid:pic2@x)">'
            '<div style="background:url(https://x.example/i.png);width:expression(1)">d</div><svg><circle/></svg>'
            '<form action="x"><input value="y"></form><o:p></o:p><body2 x=y/></body></html>')
    alt, alt_ct = multipart('alternative', [part([('Content-Type', 'text/plain')], b''),
                                            part([('Content-Type', 'text/html; charset=utf-8'), ('Content-Transfer-Encoding', 'quoted-printable')],
                                                 W.qp(html.encode('utf-8')).encode())], 'altB')
    rel, rel_ct = multipart('related', [part([('Content-Type', alt_ct)], alt),
                                        part([('Content-Type', 'image/png'), ('Content-Transfer-Encoding', 'base64'), ('Content-ID', '<pic2@x>'),
                                              ('Content-Disposition', 'inline')], b64(PNG))], 'relB')
    body, ct = multipart('mixed', [part([('Content-Type', rel_ct)], rel),
                                   part([('Content-Type', 'message/rfc822')], inner),
                                   part([('Content-Type', 'text/calendar; method=REQUEST'), ('Content-Disposition', 'attachment')],
                                        b'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Meet\\, talk\r\nDTSTART:20261201T100000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'),
                                   part([('Content-Type', 'message/delivery-status')], b'Status: 5.1.1'),
                                   part([('Content-Type', 'application/octet-stream; name="report.pdf"'), ('Content-Transfer-Encoding', 'base64')],
                                        b64(PDF)[:40] + b'=' + b64(b'second chunk') + b'!!*'),
                                   part([('Content-Type', 'application/zip; name="cut.zip"'), ('Content-Transfer-Encoding', 'base64')], b'UEsDBAo')],
                             'mixB')
    out['mime-tree.eml'] = simple('Tree', ct, body, mid=False)
    digest, dct = multipart('digest', [CRLF + simple('Digest one', 'text/plain', b'one'), CRLF + simple('Digest two', 'text/plain', b'two')], 'digB')
    out['mime-digest.eml'] = simple('Digest', dct, digest)
    out['mime-encrypted.eml'] = simple('Enc', *reversed(multipart('encrypted', [part([('Content-Type', 'application/pgp-encrypted')], b'Version: 1'),
                                                                      part([('Content-Type', 'application/octet-stream')], b'-----BEGIN PGP')])))
    out['mime-signed-data.eml'] = simple('Signed data', 'application/pkcs7-mime; smime-type=signed-data; name=smime.p7m', b64(b'\x30\x80sig'), 'base64')
    out['mime-no-boundary.eml'] = simple('No boundary', 'multipart/mixed', b'just text\r\n')
    out['mime-boundary-midline.eml'] = simple('Midline', 'multipart/mixed; boundary="b"', b'--b\r\nContent-Type: text/plain\r\n\r\nx --b y\r\n--b-- \t\r\n')
    out['mime-cut.eml'] = simple('Cut', 'multipart/mixed; boundary="b"', b'--b\r\nContent-Type: text/plain\r\n\r\ntext\r\n--b\r\nContent-Type: application/pdf\r\nContent-Transfer-Encoding: base64\r\n\r\nJVBERi0xLjQK' + b'A')
    out['mime-uu-cte.eml'] = simple('UU part', 'application/octet-stream; name="u.txt"', W.uuencode('u.txt', b'uu part body').encode(), 'x-uuencode')
    uu_text = 'Here it is\n\n' + W.uuencode('notes.txt', b'Line one\nLine two\n') + '\n\nand\n' + W.uuencode('two.bin', b'\x00\x01\x02') + '\nbye'
    out['mime-uu-text.eml'] = simple('UU text', 'text/plain', uu_text.encode())
    out['mime-qp.eml'] = simple('QP', 'text/plain; charset=utf-8', b'soft = \r\nbreak =\r\nend=3D=E2=82=AC =ZZ =\r', 'quoted-printable')
    out['mime-tnef.eml'] = simple('Wrapped', *reversed(multipart('mixed', [part([('Content-Type', 'text/plain')], b'short'),
                                                                           part([('Content-Type', 'application/ms-tnef'), ('Content-Transfer-Encoding', 'base64')],
                                                                                b64(tnef_html()))])))
    out['mime-bad-tnef.eml'] = simple('Bad winmail', *reversed(multipart('mixed', [part([('Content-Type', 'application/octet-stream; name="WINMAIL.DAT"')], b'not tnef')])))
    long_text = ('x' * 499 + '\U0001F600' + 'tail ' * 400).encode('utf-8')
    out['mime-long-astral.eml'] = simple('Long', 'text/plain; charset=utf-8', long_text, mid=False)
    out['mime-html-only.eml'] = simple('HTML only', 'text/html; charset=utf-8', '<p>Only &lt;html&gt;</p><div>caf&#233;</div>'.encode(), mid=False)
    return out


def mbox_files():
    out = {}
    m1 = simple('First', 'text/plain', b'Hello\r\nFrom inside without blank line\r\n\r\n>From quoted\r\n>>From double\r\n')
    m2 = simple('Second', 'text/plain', b'Second body', mid=False, date=None)
    box = (b'From alice@x.example Tue Dec 15 09:12:00 2026\r\n' + m1 + b'\r\nFrom bob Wed Dec 16 10:00:00 2026\r\n' + m2 + b'\r\n')
    out['mbox-crlf.mbox'] = box
    out['mbox-no-final-newline.mbox'] = box.rstrip(b'\r\n')
    loose = b''.join(b'\nFrom user%d 16/12/2026 %d\n' % (i, 2026) + simple('Loose %d' % i, 'text/plain', b'body', mid=False).replace(CRLF, b'\n') + b'\n'
                     for i in range(3))
    out['mbox-loose.mbox'] = b'From strict Wed Dec 16 10:00:00 2026\n' + simple('Strict', 'text/plain', b'one').replace(CRLF, b'\n') + b'\n' + loose + b'\n'
    tb = b''
    for i, status in enumerate(['0001', '0009', '0x0008', 'zz', '000B']):
        tb += (b'From - Mon Mar 02 10:11:12 2020\nX-Mozilla-Status: ' + status.encode() + b'\n'
               + simple('TB %d' % i, 'text/plain', b'tb', mid='<tb%d@x>' % i).replace(CRLF, b'\n') + b'\n\n')
    out['mbox-thunderbird.mbox'] = tb
    return out


def note(frm, to, subject, date, body, mid=None, extra=()):
    """A plain text message for the conversation tests; body is text with \\n line ends."""
    h = [('From', frm), ('To', to), ('Subject', subject)] + ([('Date', date)] if date else []) + ([('Message-ID', mid)] if mid else [])
    return eml(h + [('MIME-Version', '1.0'), ('Content-Type', 'text/plain; charset=utf-8')] + list(extra),
               body.replace('\n', '\r\n').encode('utf-8'))


def mbox(messages):
    return b''.join(b'From x@x.example Tue Dec 15 09:12:00 2026\n' + m.replace(CRLF, b'\n') + b'\n\n' for m in messages)


def thread_files():
    """Conversations to join and keep apart: replies by In-Reply-To and References (in either order and
    any case), Gmail threads, copies, reply prefixes in many languages, list tags, short subjects, and
    strangers who happen to share a subject. The bodies quote in the ways mail programs do."""
    t, a, s, o = 'Tenant <tenant@flat.example>', 'Lettings <lettings@agent.example>', 'Stranger <someone@else.example>', 'Other <other@else.example>'
    day = 'Tue, %d Dec 2026 09:%02d:00 +0000'
    first = note(t, a, 'Deposit for 14 Marlowe Street', day % (1, 0), 'Hello,\n\nPlease return my deposit.\n\nTenant', '<dep1@flat.example>')
    box = [
        first,
        note(a, t, 'Re: Deposit for 14 Marlowe Street', day % (2, 0), 'We will deduct the cleaning.\n\nFrom: Tenant <tenant@flat.example>\n'
             'Sent: 01 December 2026 09:00\nTo: Lettings\nSubject: Deposit for 14 Marlowe Street\n\nHello,', '<dep2@agent.example>',
             [('In-Reply-To', '<DEP1@Flat.Example>')]),
        note(t, a, 'RE: RE:  Deposit for 14 Marlowe Street', day % (3, 0), 'The flat was cleaned professionally.\n\nOn Wed, 2 Dec 2026 at '
             '09:00, Lettings <lettings@agent.example>\nwrote:\n> We will deduct the cleaning.', '<dep3@flat.example>'),
        note(s, o, 'Deposit for 14 Marlowe Street', day % (4, 0), 'A different flat with the same address.', '<x4@else.example>'),
        note(o, s, 'Re: deposit for 14 marlowe street', day % (5, 0), 'Thanks.\n\n> A different flat\n> with the same address.', '<x5@else.example>'),
        note(a, t, 'Inventory photos', None, 'Attached are the photos.\n\n-----Original Message-----\nFrom: Tenant', '<dep6@agent.example>',
             [('References', '<dep2@agent.example> <nowhere@x.example>')]),
        note('HR <hr@firm.example>', 'Me <me@home.example>', 'Job offer', day % (6, 0), 'We are pleased to offer you the role.',
             '<job1@firm.example>', [('X-GM-THRID', '1790000000000000001')]),
        note('Boss <boss@firm.example>', 'Me <me@home.example>', 'Start date', day % (7, 0), 'Could you start on 4 January?',
             '<job2@firm.example>', [('X-GM-THRID', '1790000000000000001')]),
        note(t, a, 'hi', day % (8, 0), 'hi', '<hi1@flat.example>'),
        note(a, t, 'Re: hi', day % (8, 5), 'hello', '<hi2@agent.example>'),
        note('Ama <ama@uni.example>', 'Society <society@uni.example>', '[Society] Agenda for Thursday', day % (9, 0), 'Agenda attached.', '<ag1@uni.example>'),
        note('Ravi <ravi@uni.example>', 'Society <society@uni.example>', 'Re: [Society] Agenda for Thursday', day % (9, 30),
             'Could we keep it short?\n\nDne 9. 12. 2026 v 9:00 Ama <ama@uni.example>\nnapsal(a):\n> Agenda attached.', '<ag2@uni.example>'),
        note('Jan <jan@firma.example>', 'Me <me@home.example>', 'Angebot 2027', day % (10, 0), 'Unser Angebot.', '<an1@firma.example>'),
        note('Me <me@home.example>', 'Jan <jan@firma.example>', 'AW: WG: Angebot 2027', day % (11, 0), 'Danke.\n\n-----Urspr\u00fcngliche '
             'Nachricht-----\nVon: Jan', '<an2@firma.example>'),
        note('Me <me@home.example>', 'Brand <deals@brand.example>', 'Re[2]: Odp: Sponsor deal', day % (12, 0), 'Agreed. \U0001F600\n\n'
             '________________________________\nFrom: Brand\nSent: Friday', '<sp2@home.example>', [('In-Reply-To', '<sp9@brand.example>')]),
        note('Brand <deals@brand.example>', 'Me <me@home.example>', 'Sponsor deal', day % (11, 30), 'Our terms are attached.', '<sp9@brand.example>'),
        note('Me <me@home.example>', 'Lettings <LETTINGS@agent.example>', 'Fwd: Deposit for 14 Marlowe Street', day % (13, 0), 'For your '
             'records.\n\n---------- Forwarded message ---------\nFrom: Lettings <lettings@agent.example>\nDate: Wed, 2 Dec 2026\nSubject: Re: '
             'Deposit\n\nWe will deduct the cleaning.', '<fw1@home.example>'),
        note(s, o, 'Re: [a list tag far too long to be taken off a subject line] Minutes', day % (14, 0), 'Minutes.', '<m1@else.example>'),
        note(o, s, '[a list tag far too long to be taken off a subject line] Minutes', day % (14, 5), 'Thanks.', '<m2@else.example>'),
        first,
    ]
    return {'threads.mbox': mbox(box)}


def folder_files():
    """Folders: Gmail labels (system ones, Archived, nested, quoted with a comma, ones that make the same file
    name, spam and trash in their many spellings, and an order that needs UTF-16 to sort), and mailbox files
    named as Thunderbird, Outlook and Apple Mail name them."""
    labels = ['Inbox,Opened,Category Updates', 'Opened,Unread,Important,Starred', 'Archived,Inbox,Inbox', 'Category ,Clubs/Rugby: 1st XV',
              '"Work, old",Work:Old,Work Old', 'INBOX,Spam', 'Junk E-mail', 'Deleted Items,bin', 'junk email,Deleted Messages',
              '\uff01 Wide', '\U0001F600 Smile', 'Sent Mail,Sent Items,sent', '..,CON/aux', 'Trash,Category Social', 'category']
    box = [note('Ana <ana@x.example>', 'Ben <ben@x.example>', 'Labelled %d' % i, 'Tue, %d Dec 2026 09:00:00 +0000' % (i + 1), 'Body %d.' % i,
                '<lab%d@x.example>' % i, [('X-Gmail-Labels', l), ('X-GM-THRID', str(1000 + i))]) for i, l in enumerate(labels)]
    plain = [note('Cy <cy@x.example>', 'Di <di@x.example>', 'Plain %d' % i, 'Wed, %d Dec 2026 10:00:00 +0000' % (i + 1), 'Plain.', None)
             for i in range(2)]
    return {'labels.mbox': mbox(box), 'Inbox': mbox(plain), 'mbox': mbox(plain[:1]), 'Sent Items.MBX': mbox(plain[1:])}


def emlx_files():
    raw = simple('Apple', 'text/plain', b'From Apple Mail')
    plist = b'<?xml version="1.0"?><plist><dict><key>flags</key><integer>8590195714</integer></dict></plist>'
    return {'7.emlx': str(len(raw)).encode() + b'\n' + raw + plist, '8.partial.emlx': b'  %d  \n' % len(raw) + raw}


def zip_bytes(entries, compression=zipfile.ZIP_DEFLATED, force64=False, flag_bits=0):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = compression
            info.flag_bits |= flag_bits
            with z.open(info, 'w', force_zip64=force64) as fh:
                fh.write(data)
    return buf.getvalue()


def zip64(entries):
    """entries: [(name, data, zipfile method)]. A zip with ZIP64 local headers (force_zip64) and
    ZIP64 end records, as a large Google Takeout download has, at a size that suits a test."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data, method in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = method
            with z.open(info, 'w', force_zip64=True) as fh:
                fh.write(data)
    data = buf.getvalue()
    eocd = data.rfind(b'PK\x05\x06')
    here, total, cd_size, cd_offset = struct.unpack('<HHII', data[eocd + 8:eocd + 20])
    record = struct.pack('<IQHHIIQQQQ', 0x06064B50, 44, 45, 45, 0, 0, here, total, cd_size, cd_offset)
    locator = struct.pack('<IIQI', 0x07064B50, 0, eocd, 1)
    end = struct.pack('<IHHHHIIH', 0x06054B50, 0, 0, 0xFFFF, 0xFFFF, cd_size, 0xFFFFFFFF, 0)
    return data[:eocd] + record + locator + end


def takeout_entries(samples):
    """What the zipped-mailbox tests put in a zip: a mail item, an Apple Mail folder (stored) and a
    Takeout mailbox (compressed), in the order a folder walk finds the same files."""
    def sample(name):
        with open(os.path.join(samples, name), 'rb') as fh:
            return fh.read()
    return [('deposit-reminder.eml', sample('deposit-reminder.eml'), zipfile.ZIP_DEFLATED),
            ('Old.mbox/mbox', sample('awkward/old-laptop-thunderbird.mbox'), zipfile.ZIP_STORED),
            ('Takeout/Mail/All mail Including Spam and Trash.mbox', sample('society-inbox.mbox') * 2, zipfile.ZIP_DEFLATED)]


def zip_files():
    one = simple('Zipped', 'text/plain', b'in a zip')
    out = {
        'zip-stored.zip': zip_bytes([('a/one.eml', one), ('__MACOSX/._one.eml', b'junk'), ('notes.txt', b'not mail'),
                                     ('box.mbox/mbox', b'From x Tue Dec 15 09:12:00 2026\n' + one.replace(CRLF, b'\n'))], zipfile.ZIP_STORED),
        'zip-zip64.zip': zip_bytes([('one.eml', one)], force64=True),
        'zip-office.zip': zip_bytes([('[Content_Types].xml', b'<Types/>'), ('word/document.xml', b'<w/>')]),
        'zip-olm.zip': zip_bytes([('Accounts/a/com.microsoft.__Messages/x.xml', b'<x/>')]),
        'zip-damaged.zip': b'PK\x03\x04' + b'\0' * 40,
    }
    locked = bytearray(zip_bytes([('locked.eml', one), ('open.eml', one)], zipfile.ZIP_STORED))
    cd = locked.find(b'PK\x01\x02')
    locked[cd + 8] |= 1  # mark the first entry as encrypted in the central directory
    out['zip-locked.zip'] = bytes(locked)
    bad = bytearray(zip_bytes([('bad.eml', one * 3)]))
    bad[40:48] = b'\xff' * 8  # damage the deflate stream of the only entry
    out['zip-bad-deflate.zip'] = bytes(bad)
    name_cp = zip_bytes([('caf\u00e9.eml', one)], zipfile.ZIP_STORED)
    out['zip-cp1252-name.zip'] = name_cp.replace('caf\u00e9'.encode('utf-8'), b'caf\xe9\x20', 2).replace(b'\x00\x08\x00\x00', b'\x00\x00\x00\x00')
    return out


def tnef_html():
    out = struct.pack('<IH', 0x223E9F78, 1)
    out += W.tnef_attr(1, 0x00069007, struct.pack('<II', 1251, 0))
    out += W.tnef_attr(1, 0x00018004, '\u041f\u0440\u0438\u0432\u0435\u0442'.encode('cp1251') + b'\0')
    out += W.tnef_attr(1, 0x00038005, struct.pack('<7H', 26, 1, 15, 9, 30, 0, 4))
    props = [(W.PT_BINARY, 0x1013, '<p>HTML body <img src="cid:logo"></p>'.encode('utf-8')), (W.PT_LONG, 0x3FDE, 65001),
             (W.PT_UNICODE, 0x0C1A, 'Olga'), (W.PT_UNICODE, 0x0C1F, '/o=Exchange/ou=x/cn=olga')]
    out += W.tnef_attr(1, 0x00069003, W.mapi_props(props))
    out += W.tnef_attr(2, 0x00069002, b'\0' * 14)
    out += W.tnef_attr(2, 0x0006800F, PNG)
    out += W.tnef_attr(2, 0x00069005, W.mapi_props([(W.PT_UNICODE, 0x3707, 'logo.png'), (W.PT_UNICODE, 0x3712, '<logo>')]))
    inner = W.tnef_build('Inner TNEF', ('Ivan', 'ivan@x.example'), W.dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=W.dt.timezone.utc),
                         b'{\\rtf1\\ansi\\fromtext Plain \\par inner}', [('in.txt', 'IN.TXT', 'text/plain', b'inner file')])
    out += W.tnef_attr(2, 0x00069002, b'\0' * 14)
    out += W.tnef_attr(2, 0x00069005, W.mapi_props([(W.PT_UNICODE, 0x3707, 'Forwarded'), (W.PT_OBJECT, 0x3701, b'G' * 16 + inner)]))
    return out


RTF_TEXT = (b'{\\rtf1\\ansi\\ansicpg1251\\uc1 {\\fonttbl{\\f0 Arial;}}{\\*\\generator x;}{\\info{\\title T}}'
            b'\\pard Caf\\\'e9 \\u8364? \\u-10179?\\u-8704? A\\emdash B\\endash C \\lquote q\\rquote '
            b'{\\uc0\\u915 \\u916}\\tab tab\\par {\\b bold} \\{brace\\} \\\\ back\\~nb\\_hy\\-soft\\par\r\n'
            b'{\\*\\unknown skipped}{\\pict 89504e47}\\bin3 abcvisible \\cell \\row \\line \\uc2\\u233 xx \\\'zz \\\'4g \\\'-1 end}')


def msg_file(props, recips=(), atts=()):
    return W.cfb_build(W.msg_storage(props, 'top', recipients=recips, attachments=atts))


def msg_files():
    d = W.dt.datetime(2026, 12, 4, 8, 31, 2, 789000, tzinfo=W.dt.timezone.utc)
    out = {}
    out['msg-rtf-only.msg'] = msg_file([(W.PT_UNICODE, 0x0037, 'RTF only'), (W.PT_UNICODE, 0x0C1A, 'Rae'), (W.PT_UNICODE, 0x0C1F, 'rae@x.example'),
                                       (W.PT_SYSTIME, 0x0039, d), (W.PT_BINARY, 0x1009, W.lzfu_compress(RTF_TEXT))],
                                      [[(W.PT_UNICODE, 0x3001, 'rae@x.example'), (W.PT_UNICODE, 0x39FE, 'rae@x.example'), (W.PT_LONG, 0x0C15, 2)]])
    out['msg-mela.msg'] = msg_file([(W.PT_UNICODE, 0x0037, 'MELA'), (W.PT_BINARY, 0x1009, W.mela_wrap(b'{\\rtf1\\fromtext Hello\\par world}'))])
    out['msg-string8.msg'] = W.cfb_build(W.msg_storage(
        [(W.PT_STRING8, 0x0037, '\u041e\u0442\u0447\u0451\u0442'), (W.PT_STRING8, 0x0C1A, '\u0418\u0432\u0430\u043d'),
         (W.PT_STRING8, 0x0064, 'SMTP'), (W.PT_STRING8, 0x0065, 'ivan@x.example'), (W.PT_STRING8, 0x0C1E, 'EX'),
         (W.PT_STRING8, 0x0E04, 'One; Two ;'), (W.PT_LONG, 0x3FFD, 1251), (W.PT_STRING8, 0x1000, 'Body   \r\n\r\n\r\n\r\nend')],
        'top', codepage='cp1251'))
    html = '<p>Logo <img src="cid:logo@x"></p>'
    embedded = W.msg_storage([(W.PT_UNICODE, 0x0037, 'Embedded'), (W.PT_UNICODE, 0x1000, 'Inner text'),
                              (W.PT_UNICODE, 0x0C1A, 'Ex Change'), (W.PT_UNICODE, 0x5D01, '/O=EX/CN=x')], 'embedded',
                             attachments=[[(W.PT_UNICODE, 0x3707, 'deep.txt'), (W.PT_BINARY, 0x3701, b'deep')]])
    out['msg-kinds.msg'] = msg_file(
        [(W.PT_UNICODE, 0x001A, 'IPM.Schedule.Meeting.Request'), (W.PT_UNICODE, 0x0037, 'Meeting'),
         (W.PT_BINARY, 0x1013, html.encode('utf-8')), (W.PT_LONG, 0x3FDE, 65001)],
        [[(W.PT_UNICODE, 0x3001, 'Exch'), (W.PT_UNICODE, 0x3003, '/o=Org/cn=exch'), (W.PT_LONG, 0x0C15, 1)],
         [(W.PT_UNICODE, 0x3001, 'Blind'), (W.PT_UNICODE, 0x39FE, 'blind@x.example'), (W.PT_LONG, 0x0C15, 3)]],
        [[(W.PT_UNICODE, 0x3707, 'logo.png'), (W.PT_UNICODE, 0x3712, '<logo@x>'), (W.PT_BINARY, 0x3701, PNG)],
         [(W.PT_UNICODE, 0x3707, 'link.pdf'), (W.PT_LONG, 0x3705, 2), (W.PT_UNICODE, 0x370D, 'C:\\share\\link.pdf')],
         [(W.PT_LONG, 0x3705, 6)],
         [(W.PT_UNICODE, 0x3704, 'SHORT.TXT'), (W.PT_BINARY, 0x3701, b'short')],
         [(W.PT_BINARY, 0x3701, b'nameless')],
         [(W.PT_UNICODE, 0x3707, 'secret.rpmsg'), (W.PT_BINARY, 0x3701, b'rights')],
         ([(W.PT_UNICODE, 0x3707, 'Embedded.msg'), (W.PT_LONG, 0x3705, 5), (W.PT_OBJECT, 0x3701, None)], embedded)])
    out['msg-contact.msg'] = msg_file([(W.PT_UNICODE, 0x001A, 'IPM.Contact'), (W.PT_UNICODE, 0x0037, 'A contact')])
    out['msg-smime.msg'] = msg_file([(W.PT_UNICODE, 0x001A, 'IPM.Note.SMIME'), (W.PT_UNICODE, 0x0037, 'Locked')],
                                    atts=[[(W.PT_UNICODE, 0x3707, 'smime.p7m'), (W.PT_BINARY, 0x3701, b'\x30\x80')]])
    signed = simple('Signed inside', 'text/plain', b'Signed body text')
    out['msg-signed.msg'] = msg_file([(W.PT_UNICODE, 0x001A, 'IPM.Note.SMIME.MultipartSigned'), (W.PT_UNICODE, 0x0037, 'Signed')],
                                     atts=[[(W.PT_UNICODE, 0x3707, 'smime.p7m'), (W.PT_UNICODE, 0x370E, 'multipart/signed'),
                                            (W.PT_BINARY, 0x3701, signed)]])
    whole = out['msg-kinds.msg']
    for n in (511, 1600, len(whole) - 700):
        out['msg-cut-%d.msg' % n] = whole[:n]
    out['msg-not-msg.msg'] = W.cfb_build({'WordDocument': b'doc'})
    return out


def build(folder):
    os.makedirs(folder, exist_ok=True)
    made = {}
    for group in (charset_files, header_files, date_files, mime_files, mbox_files, thread_files, folder_files, emlx_files, zip_files,
                  msg_files):
        made.update(group())
    made['tnef-html.dat'] = tnef_html()
    made['tnef-cut.dat'] = tnef_html()[:300]
    made['empty.eml'] = b''
    paths = []
    for name, data in sorted(made.items()):
        path = os.path.join(folder, name)
        with open(path, 'wb') as fh:
            fh.write(data)
        paths.append(path)
    return paths
