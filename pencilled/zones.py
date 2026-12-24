"""Time-zone offsets, answering as the browser's Intl.DateTimeFormat does.

The JS model asks Intl for the wall-clock time of an instant in a zone and
works the offset out from that. Here zoneinfo gives the same answers. Zone
names are matched without regard to case, and offset names such as
"+01:00" are accepted, because Intl accepts both.

If the system has no time-zone data at all, Europe/London and the other EU
zones fall back to built-in rules (summer time from 01:00 UTC on the last
Sunday of March to 01:00 UTC on the last Sunday of October) and UTC to a
plain fixed offset, with a one-line warning.
"""

import datetime
import re
import sys

try:
    import zoneinfo
except ImportError:  # pragma: no cover - Python before 3.9
    zoneinfo = None

from .jscompat import JSError, js_round, js_str

_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
_MIN_SEC = int((datetime.datetime(1, 1, 2, tzinfo=datetime.timezone.utc) - _EPOCH).total_seconds())
_MAX_SEC = int((datetime.datetime(9999, 12, 30, tzinfo=datetime.timezone.utc) - _EPOCH).total_seconds())

# Names ICU still knows that have left the tz database.
_ICU_ONLY = {'us/pacific-new': 'America/Los_Angeles', 'canada/east-saskatchewan': 'America/Regina'}
# Intl rejects these although zoneinfo can load them.
_NOT_INTL = {'factory', 'localtime', 'posixrules'}
# Names that ICU treats as links to another zone (from Node 22, ICU 78). Asked for
# "europe/london", Intl answers "Europe/London", so the model writes the proper
# capitals; asked for a link such as "us/eastern" it answers "America/New_York",
# which differs by more than case, so the model keeps what was written. Only the
# spelling resolve_zone_name() returns depends on this, never an offset.
_ICU_LINKS = frozenset('''
africa/asmara africa/timbuktu america/argentina/buenos_aires america/argentina/catamarca
america/argentina/comodrivadavia america/argentina/cordoba america/argentina/jujuy america/argentina/mendoza
america/atikokan america/atka america/ensenada america/fort_wayne america/indiana/indianapolis
america/kentucky/louisville america/knox_in america/montreal america/nipigon america/nuuk america/pangnirtung
america/porto_acre america/rainy_river america/rosario america/santa_isabel america/shiprock
america/thunder_bay america/virgin america/yellowknife antarctica/south_pole asia/ashkhabad asia/choibalsan
asia/chongqing asia/chungking asia/dacca asia/harbin asia/ho_chi_minh asia/istanbul asia/kashgar
asia/kathmandu asia/kolkata asia/macao asia/tel_aviv asia/thimbu asia/ujung_pandang asia/ulan_bator
asia/yangon atlantic/faroe atlantic/jan_mayen australia/act australia/canberra australia/currie australia/lhi
australia/nsw australia/north australia/queensland australia/south australia/tasmania australia/victoria
australia/west australia/yancowinna brazil/acre brazil/denoronha brazil/east brazil/west cet canada/atlantic
canada/central canada/eastern canada/mountain canada/newfoundland canada/pacific canada/saskatchewan
canada/yukon chile/continental chile/easterisland cuba eet est egypt eire etc/gmt etc/gmt+0 etc/gmt-0 etc/gmt0
etc/greenwich etc/uct etc/utc etc/universal etc/zulu europe/belfast europe/kyiv europe/nicosia europe/tiraspol
europe/uzhgorod europe/zaporozhye gb gb-eire gmt gmt+0 gmt-0 gmt0 greenwich hst hongkong iceland iran israel
jamaica japan kwajalein libya met mst mexico/bajanorte mexico/bajasur mexico/general nz nz-chat navajo prc
pacific/chuuk pacific/johnston pacific/kanton pacific/pohnpei pacific/samoa pacific/yap poland portugal roc
rok singapore turkey uct us/alaska us/aleutian us/arizona us/central us/east-indiana us/eastern us/hawaii
us/indiana-starke us/michigan us/mountain us/pacific us/samoa universal w-su wet zulu
'''.split())
_OFFSET_ID = re.compile('([+\u2212-])([01][0-9]|2[0-3])(?::?([0-5][0-9]))?\\Z')

_EU_STANDARD = {}
for _n in ('Europe/London', 'Europe/Dublin', 'Europe/Lisbon', 'Europe/Belfast', 'Europe/Guernsey', 'Europe/Jersey',
           'Europe/Isle_of_Man', 'Atlantic/Canary', 'Atlantic/Madeira', 'Atlantic/Faroe', 'GB', 'Eire', 'Portugal', 'WET'):
    _EU_STANDARD[_n.lower()] = 0
for _n in ('Europe/Paris', 'Europe/Berlin', 'Europe/Madrid', 'Europe/Rome', 'Europe/Amsterdam', 'Europe/Brussels',
           'Europe/Vienna', 'Europe/Prague', 'Europe/Warsaw', 'Europe/Stockholm', 'Europe/Copenhagen', 'Europe/Oslo',
           'Europe/Zurich', 'Europe/Budapest', 'Europe/Bratislava', 'Europe/Ljubljana', 'Europe/Zagreb',
           'Europe/Belgrade', 'Europe/Luxembourg', 'Europe/Monaco', 'Europe/Malta', 'Europe/Andorra',
           'Europe/Gibraltar', 'Europe/Tirane', 'Europe/Sarajevo', 'Europe/Skopje', 'Europe/Podgorica',
           'Europe/Vaduz', 'Europe/San_Marino', 'Europe/Vatican', 'Europe/Busingen', 'Arctic/Longyearbyen',
           'CET', 'MET', 'Poland'):
    _EU_STANDARD[_n.lower()] = 60
for _n in ('Europe/Helsinki', 'Europe/Athens', 'Europe/Bucharest', 'Europe/Sofia', 'Europe/Tallinn', 'Europe/Riga',
           'Europe/Vilnius', 'Europe/Kiev', 'Europe/Kyiv', 'Europe/Uzhgorod', 'Europe/Zaporozhye', 'Europe/Mariehamn',
           'Asia/Nicosia', 'Asia/Famagusta', 'Europe/Nicosia', 'EET'):
    _EU_STANDARD[_n.lower()] = 120
_UTC_NAMES = {'utc', 'etc/utc', 'gmt', 'etc/gmt', 'uct', 'etc/uct', 'zulu', 'etc/zulu', 'universal', 'etc/universal',
              'gmt0', 'etc/gmt0', 'gmt+0', 'gmt-0', 'etc/gmt+0', 'etc/gmt-0', 'greenwich', 'etc/greenwich'}

_state = {'tzdata': None, 'canon': None, 'warned': False}
_cache = {}


class FixedZone(object):
    def __init__(self, minutes):
        self.minutes = minutes

    def offset_seconds(self, sec):
        return self.minutes * 60


class EUZone(object):
    """Built-in EU summer-time rules, for systems without time-zone data."""

    def __init__(self, standard_minutes):
        self.std = standard_minutes

    def offset_seconds(self, sec):
        dt = _EPOCH + datetime.timedelta(seconds=sec)
        y = dt.year

        def last_sunday(month):
            d = datetime.datetime(y, month, 31 if month in (3, 10) else 30, 1, tzinfo=datetime.timezone.utc)
            return d - datetime.timedelta(days=(d.weekday() + 1) % 7)
        start, end = last_sunday(3), last_sunday(10)
        return (self.std + (60 if start <= dt < end else 0)) * 60


class TzInfoZone(object):
    def __init__(self, tz):
        self.tz = tz

    def offset_seconds(self, sec):
        sec = min(max(sec, _MIN_SEC), _MAX_SEC)
        return int(datetime.datetime.fromtimestamp(sec, self.tz).utcoffset().total_seconds())


def have_tzdata():
    if _state['tzdata'] is None:
        ok = False
        if zoneinfo is not None:
            try:
                zoneinfo.ZoneInfo('Europe/London')
                ok = True
            except Exception:
                ok = False
        _state['tzdata'] = ok
    return _state['tzdata']


def _canon():
    if _state['canon'] is None:
        m = {}
        try:
            names = zoneinfo.available_timezones()
        except Exception:
            names = set()
        for n in names:
            if n.lower() not in _NOT_INTL:
                m[n.lower()] = n
        _state['canon'] = m
    return _state['canon']


def _warn():
    if not _state['warned']:
        _state['warned'] = True
        sys.stderr.write('pencilled: no time-zone data on this system; using built-in rules for UTC and EU zones only.\n')


def _load(name):
    m = _OFFSET_ID.match(name)
    if m:
        mins = int(m.group(2)) * 60 + int(m.group(3) or 0)
        return FixedZone(-mins if m.group(1) != '+' else mins)
    low = name.lower()
    if have_tzdata():
        canon = _canon().get(low) or _ICU_ONLY.get(low)
        if not canon:
            return None
        try:
            return TzInfoZone(zoneinfo.ZoneInfo(canon))
        except Exception:
            return None
    _warn()
    if low in _UTC_NAMES:
        return FixedZone(0)
    if low in _EU_STANDARD:
        return EUZone(_EU_STANDARD[low])
    return None


def get_zone(tz):
    """The zone for a name, or None when Intl would refuse the name."""
    if tz is None or tz == '' or tz is False:
        return None
    key = js_str(tz)
    if key not in _cache:
        _cache[key] = _load(key)
    return _cache[key]


def zone_ok(tz):
    return get_zone(tz) is not None


def proper_name(t):
    """The name with its proper capitals when it differs only in case, as Intl resolves it."""
    if _OFFSET_ID.match(t) or not have_tzdata():
        return t
    canon = _canon().get(t.lower())
    if not canon or t.lower() in _ICU_LINKS or t.lower() in _ICU_ONLY:
        return t
    return canon


def offset_at(ms, tz):
    """Minutes to add to UTC to get local wall time (offsetAt in the JS)."""
    if tz == 'UTC' or not tz:
        return 0
    z = get_zone(tz) or get_zone('UTC')
    if ms != ms:
        raise JSError('Invalid time value')
    sec = int(ms // 1000)
    off = z.offset_seconds(sec)
    return js_round(off * 1000 / 60000)


def wall_to_utc(day, minutes, tz):
    """Wall-clock time to UTC. A time that happens twice (the hour the clocks go back) is
    the first of the two, as RFC 5545 says; one that never happens moves forward an hour."""
    guess = day * 86400000 + minutes * 60000
    if tz == 'UTC' or not tz:
        return guess
    best = None
    for o in (offset_at(guess - 86400000, tz), offset_at(guess + 86400000, tz)):
        ms = guess - o * 60000
        back = utc_to_wall(ms, tz)
        if back['day'] == day and back['min'] == minutes and (best is None or ms < best):
            best = ms
    if best is not None:
        return best
    o1 = offset_at(guess, tz)
    ms = guess - o1 * 60000
    o2 = offset_at(ms, tz)
    if o2 != o1:
        ms = guess - o2 * 60000
    return ms


def utc_to_wall(ms, tz):
    local = ms + offset_at(ms, tz) * 60000
    day = int(local // 86400000)
    return {'day': day, 'min': js_round((local - day * 86400000) / 60000)}


def wall_status(day, minutes, tz):
    """Does this wall-clock time exist (spring forward) and is it doubled (autumn)?"""
    ms = wall_to_utc(day, minutes, tz)
    back = utc_to_wall(ms, tz)
    if back['day'] != day or back['min'] != minutes:
        return 'missing'
    later = utc_to_wall(ms + 3600000, tz)
    if later['day'] == day and later['min'] == minutes:
        return 'twice'
    earlier = utc_to_wall(ms - 3600000, tz)
    if earlier['day'] == day and earlier['min'] == minutes:
        return 'twice'
    return 'ok'


def _reset_for_tests(tzdata=None):
    """Forget cached zones; tzdata=False pretends the system has no tz data."""
    _cache.clear()
    _state['tzdata'] = tzdata
    _state['canon'] = None
    _state['warned'] = False
