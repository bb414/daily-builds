"""Reading contacts straight out of a phone's own database.

* An unencrypted iPhone or iPad backup made by Finder or iTunes (the contacts
  are in AddressBook.sqlitedb, found through the backup's Manifest.db), or a
  loose AddressBook.sqlitedb.
* An Android contacts2.db.

Each person becomes the same raw contact dict the other readers produce, so
the rest of the model (tidying, doubles, writing out) treats them the same.
The databases are copied to a temporary folder before they are opened, so the
originals are never touched. Standard library only (sqlite3, plistlib).
"""

import datetime
import hashlib
import os
import plistlib
import shutil
import sqlite3
import tempfile

from .readers import add_note, add_unique, blank_contact, custom_label, place_type, tel_type
from .names import display_name

ADDRESS_BOOK_PATH = 'Library/AddressBook/AddressBook.sqlitedb'
# Backups name each file by the SHA-1 of "domain-relativePath".
ADDRESS_BOOK_ID = hashlib.sha1(('HomeDomain-' + ADDRESS_BOOK_PATH).encode('ascii')).hexdigest()

ENCRYPTED_MESSAGE = (
    'This iPhone backup is encrypted, so its contacts cannot be read. To make one that can: connect the phone, '
    'open Finder (on a Mac) or iTunes (on Windows), select the phone, untick "Encrypt local backup" (it asks for '
    'the backup password), click "Back Up Now", then point this command at the new backup folder. You can turn '
    'encryption back on afterwards.')


class BackupError(Exception):
    """A phone database or backup that cannot be read, with the reason as written for the person."""


# ------------------------------------------------------------ helpers

def _columns(db, table):
    try:
        return [row[1] for row in db.execute('PRAGMA table_info("%s")' % table.replace('"', '""'))]
    except sqlite3.DatabaseError:
        return []


def _tables(db):
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}


def _select(db, table, wanted, order=None):
    """Rows of the columns that exist (missing ones read as None), as dicts."""
    have = _columns(db, table)
    if not have:
        return []
    lower = {c.lower(): c for c in have}
    present = [w for w in wanted if w.lower() in lower or w == 'ROWID']
    if not present:
        return []
    # ROWID is there even when the table does not list it (or calls it UID).
    sql = 'SELECT ' + ', '.join('"%s"' % lower[w.lower()] if w.lower() in lower else 'ROWID' for w in present) + ' FROM "%s"' % table
    if order and order.lower() in lower:
        sql += ' ORDER BY "%s"' % lower[order.lower()]
    elif order == 'ROWID':
        sql += ' ORDER BY ROWID'
    out = []
    for row in db.execute(sql):
        d = {w: None for w in wanted}
        d.update(zip(present, row))
        out.append(d)
    return out


def _text(v):
    if v is None:
        return ''
    if isinstance(v, bytes):
        try:
            v = v.decode('utf-8')
        except UnicodeDecodeError:
            return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _open_copy(path, workdir):
    """Copies a database (and any -wal or -shm beside it) and opens the copy."""
    name = os.path.basename(path)
    target = os.path.join(workdir, name)
    shutil.copyfile(path, target)
    for extra in ('-wal', '-shm'):
        if os.path.exists(path + extra):
            shutil.copyfile(path + extra, target + extra)
    db = sqlite3.connect(target)
    try:
        _tables(db)
    except sqlite3.DatabaseError:
        db.close()
        raise BackupError(name + ' is not a database this can read (it may be encrypted or damaged).')
    return db


def _contact(file_name, at, where):
    c = blank_contact()
    c['src'] = {'file': file_name, 'at': at, 'where': where}
    return c


def _keep(c):
    return c['fn'] or display_name(c['n']) or c['org'] or c['phones'] or c['emails']


def _result(file_name, what, contacts, issues):
    res = {'name': file_name, 'size': 0, 'what': what, 'encoding': '', 'contacts': contacts, 'issues': issues, 'table': None,
           'sheets': None, 'inner': None, 'failed': False}
    if not contacts:
        res['issues'].append({'level': 'error', 'where': '', 'msg': 'no contacts were found in it'})
    return res


# --------------------------------------------------------------- iPhone

def apple_date(v):
    """A date kept as seconds since 1 January 2001 (as text or a number), as YYYY-MM-DD."""
    t = _text(v)
    if not t:
        return ''
    try:
        secs = float(t)
    except ValueError:
        return ''
    try:
        d = datetime.datetime(2001, 1, 1) + datetime.timedelta(seconds=secs)
    except OverflowError:
        return ''
    return '%04d-%02d-%02d' % (d.year, d.month, d.day)


APPLE_PHONE, APPLE_EMAIL, APPLE_ADDRESS, APPLE_URL = 3, 4, 5, 22
APPLE_ADDRESS_KEYS = {'street': 'street', 'city': 'city', 'state': 'region', 'zip': 'postcode', 'country': 'country'}


def read_apple(db, file_name='AddressBook.sqlitedb'):
    """People from an iPhone AddressBook.sqlitedb, as raw contacts."""
    tables = _tables(db)
    if 'ABPerson' not in tables:
        raise BackupError(file_name + ' has no ABPerson table, so it is not an iPhone address book.')
    labels = {}
    for row in _select(db, 'ABMultiValueLabel', ['ROWID', 'value'], 'ROWID'):
        labels[row['ROWID']] = _text(row['value'])
    keys = {}
    for row in _select(db, 'ABMultiValueEntryKey', ['ROWID', 'value'], 'ROWID'):
        keys[row['ROWID']] = _text(row['value'])
    entries = {}
    for row in _select(db, 'ABMultiValueEntry', ['parent_id', 'key', 'value'], 'ROWID'):
        k = keys.get(row['key'], _text(row['key']))
        entries.setdefault(row['parent_id'], {})[k.lower()] = _text(row['value'])
    values = {}
    for row in _select(db, 'ABMultiValue', ['ROWID', 'record_id', 'property', 'label', 'value'], 'ROWID'):
        values.setdefault(row['record_id'], []).append(row)

    contacts = []
    issues = []
    empties = 0
    people = _select(db, 'ABPerson', ['ROWID', 'First', 'Last', 'Middle', 'Prefix', 'Suffix', 'Nickname', 'Organization', 'Department',
                                       'JobTitle', 'Note', 'Birthday', 'Kind', 'FirstPhonetic', 'LastPhonetic'], 'ROWID')
    for p in people:
        c = _contact(file_name, len(contacts) + 1, 'person ' + _text(p['ROWID']))
        c['n'] = {'prefix': _text(p['Prefix']), 'given': _text(p['First']), 'middle': _text(p['Middle']), 'family': _text(p['Last']),
                  'suffix': _text(p['Suffix'])}
        add_unique(c['nick'], _text(p['Nickname']))
        c['org'] = _text(p['Organization'])
        c['dept'] = _text(p['Department'])
        c['title'] = _text(p['JobTitle'])
        add_note(c, _text(p['Note']))
        c['bday'] = apple_date(p['Birthday'])
        c['phonetic'] = {'given': _text(p['FirstPhonetic']), 'family': _text(p['LastPhonetic'])}
        if _text(p['Kind']) == '1':
            c['company'] = True
        for mv in values.get(p['ROWID'], []):
            raw_label = mv['label']
            lab = labels.get(raw_label, '') if isinstance(raw_label, int) else _text(raw_label)
            prop = int(mv['property']) if _text(mv['property']).isdigit() else -1
            value = _text(mv['value'])
            if prop == APPLE_PHONE and value:
                c['phones'].append({'value': value, 'type': tel_type([], lab), 'label': custom_label(lab), 'pref': False})
            elif prop == APPLE_EMAIL and value:
                c['emails'].append({'value': value, 'type': place_type([], lab), 'label': custom_label(lab), 'pref': False})
            elif prop == APPLE_URL and value:
                c['urls'].append({'value': value, 'type': place_type([], lab)})
            elif prop == APPLE_ADDRESS:
                parts = entries.get(mv['ROWID'], {})
                ad = {'type': place_type([], lab), 'label': custom_label(lab), 'pobox': '', 'ext': ''}
                for key, field in APPLE_ADDRESS_KEYS.items():
                    ad[field] = parts.get(key, '')
                if ad['street'] + ad['city'] + ad['postcode'] + ad['region'] + ad['country']:
                    c['addrs'].append(ad)
        if not _keep(c):
            empties += 1
            continue
        contacts.append(c)
    if empties:
        issues.append({'level': 'info', 'where': '', 'msg': '%d empty card%s left out' % (empties, 's were' if empties > 1 else ' was')})
    return _result(file_name, 'iPhone address book (AddressBook.sqlitedb)', contacts, issues)


# -------------------------------------------------------------- Android

ANDROID_PHONE_TYPES = {1: 'home', 2: 'mobile', 3: 'work', 4: 'fax', 5: 'fax', 6: 'pager', 7: 'other', 12: 'main', 17: 'mobile'}
ANDROID_EMAIL_TYPES = {1: 'home', 2: 'work', 3: 'other', 4: 'other'}
ANDROID_PLACE_TYPES = {1: 'home', 2: 'work', 3: 'other'}
MIME = 'vnd.android.cursor.item/'


def _int(v):
    t = _text(v)
    return int(t) if t.lstrip('-').isdigit() else None


def read_android(db, file_name='contacts2.db'):
    """People from an Android contacts2.db, as raw contacts."""
    tables = _tables(db)
    missing = [t for t in ('raw_contacts', 'data', 'mimetypes') if t not in tables]
    if missing:
        raise BackupError(file_name + ' has no ' + ' or '.join(missing) + ' table, so it is not an Android contacts database.')
    mimetypes = {row['_id']: _text(row['mimetype']) for row in _select(db, 'mimetypes', ['_id', 'mimetype'], '_id')}
    cols = ['raw_contact_id', 'mimetype_id', 'is_primary'] + ['data%d' % i for i in range(1, 16)]
    data = {}
    for row in _select(db, 'data', cols, '_id'):
        data.setdefault(row['raw_contact_id'], []).append(row)
    contacts = []
    issues = []
    deleted = empties = 0
    for rc in _select(db, 'raw_contacts', ['_id', 'deleted'], '_id'):
        if _int(rc['deleted']):
            deleted += 1
            continue
        c = _contact(file_name, len(contacts) + 1, 'raw contact ' + _text(rc['_id']))
        for d in data.get(rc['_id'], []):
            kind = mimetypes.get(d['mimetype_id'], '')
            if not kind.startswith(MIME):
                continue
            kind = kind[len(MIME):]
            v = {i: _text(d['data%d' % i]) for i in range(1, 16)}
            if kind == 'name':
                c['fn'] = c['fn'] or v[1]
                c['n'] = {'prefix': v[4], 'given': v[2], 'middle': v[5], 'family': v[3], 'suffix': v[6]}
                c['phonetic'] = {'given': v[7], 'family': v[9]}
            elif kind == 'phone_v2' and v[1]:
                t = _int(v[2])
                c['phones'].append({'value': v[1], 'type': ANDROID_PHONE_TYPES.get(t, 'other') if t else ('other' if v[3] else ''),
                                    'label': v[3] if t == 0 else '', 'pref': bool(_int(d.get('is_primary')))})
            elif kind == 'email_v2' and v[1]:
                t = _int(v[2])
                c['emails'].append({'value': v[1], 'type': ANDROID_EMAIL_TYPES.get(t, 'other') if t else ('other' if v[3] else ''),
                                    'label': v[3] if t == 0 else ''})
            elif kind == 'organization':
                if v[1] and not c['org']:
                    c['org'] = v[1]
                if v[4] and not c['title']:
                    c['title'] = v[4]
                if v[5] and not c['dept']:
                    c['dept'] = v[5]
            elif kind == 'postal-address_v2':
                t = _int(v[2])
                street = v[4] or ('' if (v[7] or v[9]) else v[1])
                ad = {'type': ANDROID_PLACE_TYPES.get(t, 'other') if t else ('other' if v[3] else ''), 'label': v[3] if t == 0 else '',
                      'pobox': v[5], 'ext': v[6], 'street': street, 'city': v[7], 'region': v[8], 'postcode': v[9], 'country': v[10]}
                if ad['street'] + ad['city'] + ad['postcode'] + ad['region'] + ad['pobox']:
                    c['addrs'].append(ad)
            elif kind == 'note':
                add_note(c, v[1])
            elif kind == 'nickname':
                add_unique(c['nick'], v[1])
            elif kind == 'website' and v[1]:
                c['urls'].append({'value': v[1], 'type': ''})
            elif kind == 'contact_event' and v[1]:
                t = _int(v[2])
                if t == 3:
                    c['bday'] = v[1]
                elif t == 1:
                    c['anniv'] = v[1]
        if not _keep(c):
            empties += 1
            continue
        contacts.append(c)
    if deleted:
        issues.append({'level': 'info', 'where': '', 'msg': '%d deleted contact%s left out' % (deleted, 's were' if deleted > 1 else ' was')})
    if empties:
        issues.append({'level': 'info', 'where': '', 'msg': '%d empty contact%s left out' % (empties, 's were' if empties > 1 else ' was')})
    return _result(file_name, 'Android contacts database (contacts2.db)', contacts, issues)


# ------------------------------------------------------- finding them

def _backup_manifest_says_encrypted(folder):
    plist = os.path.join(folder, 'Manifest.plist')
    if not os.path.exists(plist):
        return False
    try:
        with open(plist, 'rb') as fh:
            info = plistlib.load(fh)
    except Exception:  # noqa: BLE001 - an unreadable plist says nothing either way
        return False
    return bool(info.get('IsEncrypted'))


def find_address_book(folder):
    """Where an iPhone backup folder keeps AddressBook.sqlitedb."""
    if _backup_manifest_says_encrypted(folder):
        raise BackupError(ENCRYPTED_MESSAGE)
    candidates = []
    manifest = os.path.join(folder, 'Manifest.db')
    if os.path.exists(manifest):
        with tempfile.TemporaryDirectory() as work:
            try:
                db = _open_copy(manifest, work)
            except BackupError:
                raise BackupError(ENCRYPTED_MESSAGE)
            try:
                cols = _columns(db, 'Files')
                if not cols:
                    raise BackupError(ENCRYPTED_MESSAGE)
                for (file_id,) in db.execute("SELECT fileID FROM Files WHERE domain = 'HomeDomain' AND relativePath = ?", (ADDRESS_BOOK_PATH,)):
                    candidates.append(str(file_id))
            except sqlite3.DatabaseError:
                raise BackupError(ENCRYPTED_MESSAGE)
            finally:
                db.close()
    candidates.append(ADDRESS_BOOK_ID)
    for file_id in candidates:
        for path in (os.path.join(folder, file_id[:2], file_id), os.path.join(folder, file_id)):
            if os.path.isfile(path):
                return path
    raise BackupError('There is no address book in this backup folder (looked for ' + ADDRESS_BOOK_PATH + ' through Manifest.db). '
                      'Check it is the folder named after the phone, inside MobileSync/Backup.')


def read_backup(path):
    """Reads contacts from an iPhone backup folder, an AddressBook.sqlitedb or an
    Android contacts2.db. Returns a read_file-style result."""
    if not os.path.exists(path):
        raise BackupError('There is nothing at ' + path + '.')
    if os.path.isdir(path):
        if os.path.exists(os.path.join(path, 'Manifest.db')) or os.path.exists(os.path.join(path, 'Manifest.plist')):
            db_path = find_address_book(path)
            shown = ADDRESS_BOOK_PATH.split('/')[-1]
        else:
            for name in ('AddressBook.sqlitedb', 'contacts2.db'):
                if os.path.isfile(os.path.join(path, name)):
                    db_path = os.path.join(path, name)
                    shown = name
                    break
            else:
                raise BackupError('This folder is not an iPhone backup (it has no Manifest.db) and holds no AddressBook.sqlitedb or contacts2.db.')
    else:
        db_path = path
        shown = os.path.basename(path)
    with tempfile.TemporaryDirectory() as work:
        db = _open_copy(db_path, work)
        try:
            tables = _tables(db)
            if 'ABPerson' in tables:
                return read_apple(db, shown)
            if 'raw_contacts' in tables and 'data' in tables:
                return read_android(db, shown)
            raise BackupError(shown + ' is a database, but not a phone address book (no ABPerson or raw_contacts table).')
        finally:
            db.close()
