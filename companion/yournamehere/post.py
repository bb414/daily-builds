"""Sending the emails over SMTP, or putting them in a Drafts folder over IMAP.

Both keep a log as they go, so a run that stops half way can be started again
with the same log and nobody gets a second email. A row is begun before a
message is handed over and finished afterwards. When the connection drops in
between, nobody can know whether the message arrived: it is marked "unsure",
never sent again on its own, and pointed out.
"""
import base64
import collections
import datetime
import email.utils
import imaplib
import os
import re
import smtplib
import ssl
import time
from dataclasses import dataclass
from pathlib import Path

from .lists import csv_rows, valid_email
from .mail import build_eml, parse_address_list
from .run import csv_cell, csv_line, email_for, plain_name
from .textio import UserError, decode_text

HEADER = ['Time', 'Name', 'Email', 'Subject', 'Result', 'Detail']
DONE = ('sent', 'draft', 'made', 'unsure')
CUT_OFF = 'The run stopped while this one was going out. Look in the Sent folder; to send it again, take this row out.'


class NotSent(Exception):
    """The message was refused or never handed over, so it is safe to try again."""


class Unsure(Exception):
    """The message was handed over but the answer never came."""


@dataclass
class Outgoing:
    """One person's email, ready to go."""
    entry: object
    name: str
    message: object         # mail.Message
    attachments: list

    @property
    def to(self):
        return ', '.join(a.address for a in parse_address_list(self.message.to))


def outgoing(job, maker, attachments, entries):
    """The emails for these people, each with their own files."""
    template = job.plan.email_template()
    wanted = [t for t in job.plan.documents() if not t.has_next and (template.attach is None or t.id in template.attach)]
    personal = maker.personal_files(wanted, entries)
    out = []
    for e in entries:
        msg = email_for(job.run, job.plan, e)
        msg.to_name = ' '.join(msg.to_name.split())     # a name typed over two lines would break the To line
        out.append(Outgoing(e, e.person.label, msg, maker.attached(personal[e.id], template) + attachments.for_entry(e)))
    return out


def message_bytes(out, keep_bcc=False):
    """The finished message. Bcc addresses only go in drafts: in a sent one everybody would see them."""
    msg = out.message
    bcc, msg.bcc = msg.bcc, msg.bcc if keep_bcc else ''
    domain = parse_address_list(msg.sender)[0].address.partition('@')[2]
    text = build_eml(msg, out.attachments, draft=False, extra=[
        'Date: ' + email.utils.formatdate(localtime=True), 'Message-ID: ' + email.utils.make_msgid(domain=domain)])
    msg.bcc = bcc
    if not (text + ''.join(recipients(msg))).isascii():
        raise NotSent('the address has letters that mail servers do not accept')
    return text.encode('ascii')


def recipients(msg):
    return list(dict.fromkeys(a.address for s in (msg.to, msg.cc, msg.bcc) for a in parse_address_list(s)))


def check_sender(sender):
    addresses = parse_address_list(sender)
    if len(addresses) != 1 or not valid_email(addresses[0].address):
        raise UserError('Say who the emails are from with --from, for example --from "Society <you@example.org>".')
    return addresses[0].address


# ---------------------------------------------------------------- the log

class SendLog:
    """A CSV of what went to whom, written row by row as it happens."""

    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.rows = []
        self.file = None
        self._cut_off = ''
        if self.path.is_file():
            self._read()

    def _read(self):
        text = decode_text(self.path.read_bytes())[0]
        rows = csv_rows(text.removeprefix('\ufeff'), ',')
        if not rows:
            return
        if rows[0] != HEADER:
            raise UserError(f'{self.path} is not a send log, so it was left alone. Choose another file with --log. (To skip people from a merge log, use --new-since.)')
        if not text.endswith('\n'):
            # the last run stopped in the middle of a row: finish it
            last = text[text.rfind('\n') + 1:]
            quote = '"' if last.count('"') % 2 else ''
            self._cut_off = quote + ',' * max(0, 5 - len(rows[-1])) + csv_line(['unsure', CUT_OFF])
            rows[-1] = (rows[-1] + [''] * 4)[:4] + ['unsure', CUT_OFF]
        self.rows = [dict(zip(HEADER, r)) for r in rows[1:] if len(r) >= 5]

    def already(self, items):
        """Which of these emails the log already accounts for: {entry id: result}.

        A row stands for one email. Rows are matched by address and name first,
        then by address alone, so somebody whose name was corrected since is
        still not written to twice.
        """
        left = [r for r in self.rows if r['Result'] in DONE]
        found = {}
        for by_name in (True, False):
            waiting = collections.defaultdict(list)
            for r in left:
                waiting[r['Email'].lower(), by_name and plain_name(r['Name'])].append(r)
            for o in items:
                key = (o.to.lower(), by_name and plain_name(o.name))
                if o.entry.id not in found and waiting[key]:
                    row = waiting[key].pop(0)
                    left.remove(row)
                    found[o.entry.id] = row['Result']
        return found

    def _write(self, text):
        self.file.write(text)
        self.file.flush()
        os.fsync(self.file.fileno())

    def __enter__(self):
        try:
            new = not self.path.is_file() or self.path.stat().st_size == 0
            self.file = open(self.path, 'a', encoding='utf-8', newline='')
        except OSError as e:
            raise UserError(f'The log {self.path} could not be written: {e.strerror}. Nothing was sent.') from None
        self._write('\ufeff' + csv_line(HEADER) if new else self._cut_off)
        return self

    def __exit__(self, *exc):
        self.file.close()

    def begin(self, out):
        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self._write(','.join(map(csv_cell, [now, out.name, out.to, out.message.subject])) + ',')

    def finish(self, result, detail=''):
        self._write(csv_line([result, detail]))


# ---------------------------------------------------------------- SMTP

def _reason(reply):
    return ' '.join((reply.decode('utf-8', 'replace') if isinstance(reply, bytes) else str(reply)).split())


class Smtp:
    """A connection to an outgoing mail server that is opened when needed, and again after it drops."""
    done, verb = 'sent', 'Sent'

    def __init__(self, host, port, tls, user, password, sender):
        self.host, self.tls, self.user, self.password, self.sender = host, tls, user, password, sender
        self.port = port or {'starttls': 587, 'ssl': 465, 'none': 25}[tls]
        self.server = None

    def connect(self):
        where = f'{self.host}, port {self.port}'
        try:
            context = ssl.create_default_context()
            if self.tls == 'ssl':
                self.server = smtplib.SMTP_SSL(self.host, self.port, timeout=60, context=context)
            else:
                self.server = smtplib.SMTP(self.host, self.port, timeout=60)
                if self.tls == 'starttls':
                    self.server.starttls(context=context)
            if self.user:
                self.server.login(self.user, self.password)
            self.server.ehlo_or_helo_if_needed()
        except smtplib.SMTPAuthenticationError as e:
            raise UserError(f'{self.host} did not accept the user name and password ({_reason(e.smtp_error)}). Many providers want an app password for this.') from None
        except smtplib.SMTPNotSupportedError as e:
            raise UserError(f'{where} does not offer what was asked for ({e}). Try --tls ssl, or ask whoever runs the server.') from None
        except ssl.SSLError as e:
            raise UserError(f'No secure connection could be made to {where} ({e.reason or e}). Check --port and --tls.') from None
        except (OSError, smtplib.SMTPException) as e:
            self.close()
            raise NotSent(f'{where} could not be reached ({e})') from None

    def close(self):
        if self.server:
            self.server.close()
        self.server = None

    def deliver(self, out):
        data = re.sub(rb'(?m)^\.', b'..', message_bytes(out))
        for attempt in (1, 2):
            try:
                if not self.server:
                    self.connect()
                self._hand_over(recipients(out.message))
                break
            except (OSError, smtplib.SMTPServerDisconnected) as e:
                # the server hung up before it had the message, which is safe to repeat
                self.close()
                if attempt == 2:
                    raise NotSent(f'the connection dropped before the message was handed over ({e})') from None
        try:
            self.server.send(data + b'.\r\n')
            code, reply = self.server.getreply()
        except (OSError, smtplib.SMTPServerDisconnected) as e:
            self.close()
            raise Unsure(f'The connection dropped before {self.host} said whether it took the message. Look in the Sent folder or ask them; to send it again, take this row out.') from e
        if code != 250:
            raise NotSent(f'{code} {_reason(reply)}')

    def _hand_over(self, addresses):
        steps = [(lambda: self.server.mail(self.sender), (250,))]
        steps += [(lambda a=a: self.server.rcpt(a), (250, 251)) for a in addresses]
        steps += [(lambda: self.server.docmd('DATA'), (354,))]
        for step, good in steps:
            code, reply = step()
            if code not in good:
                self.server.rset()
                raise NotSent(f'{code} {_reason(reply)}')

    def quit(self):
        if self.server:
            try:
                self.server.quit()
            except (OSError, smtplib.SMTPException):
                self.close()


# ---------------------------------------------------------------- IMAP

def imap_folder_name(name):
    """A folder name as IMAP writes it: accented letters in its own form of base 64."""
    def pack(m):
        return '&' + base64.b64encode(m.group().encode('utf-16-be')).decode('ascii').rstrip('=').replace('/', ',') + '-'
    packed = re.sub('[^\x20-\x7e]+', pack, name.replace('&', '&-'))
    return '"' + packed.replace('\\', '\\\\').replace('"', '\\"') + '"'


class Imap:
    """A connection to a mailbox that messages are put into as drafts."""
    done, verb = 'draft', 'Saved'

    def __init__(self, host, port, tls, user, password, folder):
        self.host, self.tls, self.user, self.password = host, tls, user, password
        self.port = port or (993 if tls == 'ssl' else 143)
        self.folder = imap_folder_name(folder) if folder else None
        self.server = None

    def connect(self):
        where = f'{self.host}, port {self.port}'
        try:
            context = ssl.create_default_context()
            if self.tls == 'ssl':
                self.server = imaplib.IMAP4_SSL(self.host, self.port, ssl_context=context, timeout=60)
            else:
                self.server = imaplib.IMAP4(self.host, self.port, timeout=60)
                if self.tls == 'starttls':
                    self.server.starttls(ssl_context=context)
        except ssl.SSLError as e:
            raise UserError(f'No secure connection could be made to {where} ({e.reason or e}). Check --port and --tls.') from None
        except (OSError, imaplib.IMAP4.error) as e:
            self.server = None
            raise NotSent(f'{where} could not be reached ({e})') from None
        try:
            self.server.login(self.user, self.password)
        except imaplib.IMAP4.error as e:
            raise UserError(f'{self.host} did not accept the user name and password ({_reason(e.args[0])}). Many providers want an app password for this.') from None
        self.folder = self.folder or self._find_drafts()

    def _find_drafts(self):
        names = []
        for line in self.server.list()[1] or []:
            # a name with unusual characters arrives as (start of the line, name)
            start, name = line if isinstance(line, tuple) else (line, None)
            m = re.match(rb'\(([^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) ?(.*)', start or b'')
            if not m:
                continue
            name = '"' + name.decode('latin-1') + '"' if name is not None else m[2].decode('latin-1')
            if rb'\drafts' in m[1].lower().split():
                return name
            names.append(name.strip('"'))
        raise UserError(f"{self.host} does not say which folder holds drafts. Name it with --folder. It has: {', '.join(names) or 'no folders'}.")

    def deliver(self, out):
        data = message_bytes(out, keep_bcc=True)
        if not self.server:
            self.connect()
        try:
            status, reply = self.server.append(self.folder, r'(\Draft)', imaplib.Time2Internaldate(time.time()), data)
        except (OSError, imaplib.IMAP4.abort) as e:
            self.server = None
            raise Unsure(f'The connection dropped before {self.host} said whether it kept the draft. Look in the Drafts folder; to save it again, take this row out.') from e
        except imaplib.IMAP4.error as e:
            raise NotSent(_reason(e)) from None
        if status != 'OK':
            raise NotSent(_reason(reply[0] or status))

    def quit(self):
        if self.server:
            try:
                self.server.logout()
            except (OSError, imaplib.IMAP4.error):
                pass


# ---------------------------------------------------------------- working through the list

def post_all(items, carrier, log, pause, say):
    """Hand over every email in turn, logging each one. Returns (how many went, how many did not).

    log is None for tests to yourself. Stops after three failures in a row.
    """
    good = bad = in_a_row = 0
    try:
        try:
            carrier.connect()
        except NotSent as e:
            raise UserError(f'{e}. Nothing was {carrier.verb.lower()}.') from None
        for i, out in enumerate(items):
            if i:
                time.sleep(max(0, pause))
            if log:
                log.begin(out)
            result, detail = 'unsure', CUT_OFF      # what the log says if this is interrupted
            try:
                carrier.deliver(out)
                result, detail = carrier.done, ''
            except NotSent as e:
                result, detail = 'failed', str(e)
            except Unsure as e:
                detail = str(e)
            except UserError as e:
                # the connection had to be made again and was turned down: nothing was handed over
                result, detail = 'failed', str(e)
                raise
            finally:
                if log:
                    log.finish(result, detail)
            if result == carrier.done:
                good, in_a_row = good + 1, 0
                say(f'{carrier.verb} {i + 1} of {len(items)}: {out.name} <{out.to}>')
                continue
            bad, in_a_row = bad + 1, in_a_row + 1
            say(f"{'Not sure about' if result == 'unsure' else 'Failed for'} {out.name} <{out.to}>: {detail}")
            if in_a_row == 3 and i + 1 < len(items):
                raise UserError(f'Stopped after three failures in a row, with {len(items) - i - 1} still to go. The last one said: {detail}. Put that right, then run the same command again with the same log: nobody already done is written to twice.')
    finally:
        carrier.quit()
    return good, bad
