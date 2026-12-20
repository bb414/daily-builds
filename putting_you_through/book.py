"""The address book: tidying each contact into a card, finding the same
person written more than once, merging, applying the person's decisions,
the summary, and comparing two address books after a move."""

import re

from .dates import UNREADABLE, iso_date, parse_date
from .emails import read_email
from .jsc import jlen, jslice, match_all, split, sub, trim, u16key
from .names import (NICK, PARTICLES, PREFIXES, SUFFIXES, display_name, fold, jaro_winkler, kin_word, needs_recase, recase,
                    same_first_name, split_name, tokens)
from .phones import BY_ID, PHONE_WHY, format_phone, parse_phone, split_phones
from .readers import add_unique, read_file

# --------------------------------------------------------------- tidying


def country_name(id_):
    return BY_ID[id_]['name'] if id_ in BY_ID else "that country's"


def why_invalid(p):
    c = BY_ID.get(p['country'])
    if not c:
        return '' if p['e164'] else 'too short or too long to be a phone number'
    if len(p['nsn']) < c['len'][0]:
        return 'too short for a ' + c['name'] + ' number'
    if len(p['nsn']) > c['len'][1]:
        return 'too long for a ' + c['name'] + ' number'
    return 'not a ' + c['name'] + ' number in use'


def tidy_contact(c, opts=None, id_=None):
    """One raw contact in, one tidied card out, with every change and problem listed."""
    opts = opts or {}
    country = opts.get('country') or 'GB'
    style = opts.get('phoneStyle') or 'international'
    card = {
        'id': id_, 'src': c['src'], 'name': None, 'display': '', 'nick': [], 'kin': '', 'noName': False, 'org': c.get('org') or '',
        'dept': c.get('dept') or '', 'title': c.get('title') or '', 'phones': [], 'emails': [], 'addrs': [], 'urls': [], 'bday': None,
        'anniv': None, 'note': c.get('note') or '', 'cats': [], 'photo': c.get('photo'), 'extras': c.get('extras') or [],
        'phonetic': c.get('phonetic') or {'given': '', 'family': ''}, 'company': bool(c.get('company')), 'changes': [], 'problems': [],
    }
    # --- name
    cn = c['n']
    n = {'prefix': cn.get('prefix') or '', 'given': cn.get('given') or '', 'middle': cn.get('middle') or '',
         'family': cn.get('family') or '', 'suffix': cn.get('suffix') or ''}
    fn = c.get('fn') or ''
    before = fn or display_name(n)
    flipped = False
    if not display_name(n) and fn:
        sp = split_name(fn)
        n = {'prefix': sp['prefix'], 'given': sp['given'], 'middle': sp['middle'], 'family': sp['family'], 'suffix': sp['suffix']}
        if sp.get('flipped'):
            fn = ''
            flipped = True
    recased = ''
    for k in ['prefix', 'given', 'middle', 'family', 'suffix']:
        v = n[k]
        if v and needs_recase(v) and not (v == v.lower() and (' ' + v.split(' ')[0] + ' ') in PARTICLES):
            r = recase(v)
            if r != v:
                n[k] = r
                recased = recased or ('in capitals' if v == v.upper() else 'in small letters')
    if fn and needs_recase(fn):
        rf = recase(fn)
        if rf != fn:
            recased = recased or ('in capitals' if fn == fn.upper() else 'in small letters')
            fn = rf
    built = display_name(n)
    card['name'] = n
    card['display'] = built if (n['given'] and n['family']) else (fn or built)
    if (flipped or recased) and before != card['display']:
        card['changes'].append({'what': 'name', 'from': before, 'to': card['display'],
                                'why': 'written ' + ', '.join(x for x in ['surname first' if flipped else '', recased] if x)})
    for x in c['nick']:
        if fold(x) != fold(n['given']):
            add_unique(card['nick'], recase(x) if needs_recase(x) and jlen(x) > 2 else x)
    if not n['family']:
        card['kin'] = kin_word(card['display'])
    # --- phones
    seen = {}
    for ph in c['phones']:
        for v in split_phones(ph['value']):
            p = parse_phone(v, country)
            if p['status'] == 'empty':
                continue
            typ = ph.get('type') or ('mobile' if p['type'] == 'mobile' else 'other')
            value = format_phone(p, style, country) if p['status'] == 'ok' else p['raw']
            key = p['e164'] + ('x' + p['ext'] if p['ext'] else '') if p['e164'] else 'raw:' + sub(r'\s', '', p['raw'], 'g')
            if key in seen:
                prev = card['phones'][seen[key]]
                if prev['type'] == 'other' and typ != 'other':
                    prev['type'] = typ
                card['changes'].append({'what': 'number', 'from': p['raw'], 'to': '', 'why': 'the same number was in this contact twice'})
                continue
            seen[key] = len(card['phones'])
            card['phones'].append({'raw': p['raw'], 'value': value, 'e164': p['e164'], 'cc': p['cc'], 'nsn': p['nsn'], 'ext': p['ext'],
                                   'country': p['country'], 'numType': p['type'], 'type': typ, 'label': ph.get('label') or '',
                                   'pref': bool(ph.get('pref')), 'status': p['status'], 'fixes': p['fixes']})
            if p['status'] == 'ok' and value != p['raw']:
                card['changes'].append({'what': 'number', 'repair': len(p['fixes']) > 0, 'from': p['raw'], 'to': value,
                                        'why': '; '.join(PHONE_WHY[f] for f in p['fixes']) if p['fixes'] else 'written in full with its country code'})
            if p['status'] == 'lost':
                card['problems'].append({'what': 'number', 'level': 'error', 'value': p['raw'],
                                         'msg': 'Excel turned ' + p['raw'] + ' into a rounded number and its last digits are gone. It needs typing in again.'})
            elif p['status'] == 'invalid':
                card['problems'].append({'what': 'number', 'level': 'warn', 'value': p['raw'], 'msg': p['raw'] + ' is ' + why_invalid(p) + '. Kept as written.'})
            elif p['status'] == 'words':
                card['problems'].append({'what': 'number', 'level': 'info', 'value': p['raw'], 'msg': p['raw'] + ' has letters in it, so it was kept as written.'})
            elif p['status'] == 'short':
                card['problems'].append({'what': 'number', 'level': 'info', 'value': p['raw'],
                                         'msg': p['raw'] + ' is a short number (voicemail or a service), kept as written.'})
    # --- emails
    seen_e = {}
    for e in c['emails']:
        ev = str(e['value'])
        vals = [x for x in split(r'[\s;,]+', ev) if x] if len(match_all(r'@', ev, 'g')) > 1 else [e['value']]
        for v in vals:
            r = read_email(v)
            if r['status'] == 'empty':
                continue
            if r['status'] == 'exchange':
                card['changes'].append({'what': 'email', 'from': jslice(v, 0, 39) + '\u2026' if jlen(v) > 40 else v, 'to': '',
                                        'why': 'an Outlook address that only works inside one organisation'})
                continue
            key = r['key'] or 'raw:' + (r['value'] or v).lower()
            if seen_e.get(key):
                card['changes'].append({'what': 'email', 'from': v, 'to': '', 'why': 'the same email was in this contact twice'})
                continue
            seen_e[key] = 1
            card['emails'].append({'raw': v, 'value': r['value'] or trim(str(v)), 'key': r['key'], 'type': e.get('type') or '',
                                   'label': e.get('label') or '', 'pref': bool(e.get('pref')), 'status': r['status'], 'suggestion': r['suggestion']})
            if r['status'] != 'invalid' and r['value'] and r['value'] != trim(str(v)):
                card['changes'].append({'what': 'email', 'from': v, 'to': r['value'], 'why': 'tidied'})
            if r['status'] == 'invalid':
                card['problems'].append({'what': 'email', 'level': 'warn', 'value': v, 'msg': v + ' is not a whole email address.'})
            if r['status'] == 'typo':
                card['problems'].append({'what': 'email', 'level': 'warn', 'value': v, 'fix': r['suggestion'],
                                         'msg': v + ' looks like a slip for ' + r['suggestion'] + '.'})
    # --- dates, addresses, links, labels
    if c.get('bday'):
        bd = parse_date(c['bday'], c.get('bdayOmit'))
        if bd:
            card['bday'] = bd
        elif bd is UNREADABLE:
            card['problems'].append({'what': 'birthday', 'level': 'warn', 'value': c['bday'],
                                     'msg': 'The birthday "' + c['bday'] + '" could not be read, so it was left out.'})
    if c.get('anniv'):
        an = parse_date(c['anniv'], c.get('annivOmit'))
        if an:
            card['anniv'] = an
    for a in c['addrs']:
        t = {k: trim(str(a.get(k) or '')) for k in ['type', 'label', 'pobox', 'ext', 'street', 'city', 'region', 'postcode', 'country']}
        if t['street'] + t['city'] + t['postcode'] + t['pobox'] + t['region']:
            card['addrs'].append(t)
    seen_u = {}
    for u in c['urls']:
        k = sub(r'\/$', '', u['value'].lower())
        if not seen_u.get(k):
            seen_u[k] = 1
            card['urls'].append(u)
    for x in c['cats']:
        add_unique(card['cats'], x)
    if opts.get('label'):
        add_unique(card['cats'], opts['label'])
    # --- what to call it when there is no name
    if not card['display']:
        card['noName'] = True
        card['display'] = (card['org'] or (card['emails'][0]['value'] if card['emails'] else '')
                           or (card['phones'][0]['value'] if card['phones'] else '') or 'No name')
        if not card['org']:
            card['problems'].append({'what': 'name', 'level': 'warn', 'msg': 'No name, only ' + ('an email' if card['emails'] else 'a number')
                                     + '. It will show as "' + card['display'] + '" until you give it one.'})
    return card


# -------------------------------------------------------- finding doubles

def name_info(card):
    if card['kin'] or card['noName']:
        return {'tokens': [], 'key': ''}
    t = [x for x in tokens(card['display']) if (' ' + x + ' ') not in PREFIXES and (' ' + x + ' ') not in SUFFIXES]
    canon = ['g' + str(min(NICK[x])) if x in NICK else x for x in t]
    return {'tokens': t, 'key': ' '.join(sorted(canon, key=u16key))}


def initial_of(a, b):
    return len(a) == 1 and b[:1] == a


def middles_agree(ma, mb):
    """Mary Ann and Mary Jane Smith, or Flat 1 and Flat 2: middle words that
    both cards have must agree (an initial, a nickname or a near spelling will do)."""
    if not ma or not mb:
        return True
    short, long_ = (ma, mb) if len(ma) <= len(mb) else (mb, ma)
    has_digit = re.compile(r'[0-9]')
    return all(any(x == y or (not has_digit.search(x + y) and (initial_of(x, y) or initial_of(y, x) or same_first_name(x, y)
                                                            or jaro_winkler(x, y) >= 0.9)) for y in long_) for x in short)


def short_for(a, b):
    """Han for Hannah, Chris for Christopher: three letters or more that start the longer name."""
    return len(a) >= 3 and len(b) > len(a) and b.startswith(a)


def name_relation(a, b, ia, ib):
    if a['kin'] or b['kin']:
        if a['kin'] and b['kin']:
            return 'same' if a['kin'] == b['kin'] else 'different'
        return 'relation'
    if not ia['tokens'] or not ib['tokens']:
        return 'unknown'
    if ia['key'] == ib['key']:
        return 'same'
    ta = ia['tokens']
    tb = ib['tokens']
    if len(ta) == 1 or len(tb) == 1:
        single = ta[0] if len(ta) == 1 else tb[0]
        other = tb if len(ta) == 1 else ta
        return 'partial' if same_first_name(single, other[0]) or jaro_winkler(single, other[0]) >= 0.92 else 'different'
    fa, fb, ga, gb = ta[-1], tb[-1], ta[0], tb[0]
    fam_same = fa == fb or initial_of(fa, fb) or initial_of(fb, fa) or jaro_winkler(fa, fb) >= 0.93
    giv_same = (same_first_name(ga, gb) or jaro_winkler(ga, gb) >= 0.9 or initial_of(ga, gb) or initial_of(gb, ga)
                or short_for(ga, gb) or short_for(gb, ga))
    if not middles_agree(ta[1:-1], tb[1:-1]):
        return 'different'
    if fam_same and giv_same:
        return 'similar'
    if jaro_winkler(' '.join(ta), ' '.join(tb)) >= 0.95:
        return 'similar'
    return 'different'


def names_agree(cards):
    """How the names on a set of cards compare: 'same', 'similar' or 'different'."""
    named = [c for c in cards if not c['kin'] and not c['noName']]
    worst = 'same'
    for i in range(len(named)):
        for j in range(i + 1, len(named)):
            r = name_relation(named[i], named[j], name_info(named[i]), name_info(named[j]))
            if r == 'different':
                return 'different'
            if r != 'same':
                worst = 'similar'
    return worst


def evaluate_pair(a, b, ia, ib):
    shared_p = []
    shared_e = []
    strong = False
    for p in a['phones']:
        if not p['e164'] or p['numType'] == 'short':
            continue
        for q in b['phones']:
            if q['e164'] == p['e164'] and p['value'] not in shared_p:
                shared_p.append(p['value'])
                if p['numType'] == 'mobile' or p['type'] == 'mobile' or q['type'] == 'mobile':
                    strong = True
    for e in a['emails']:
        if not e['key']:
            continue
        for f in b['emails']:
            if f['key'] == e['key'] and e['value'] not in shared_e:
                shared_e.append(e['value'])
    if shared_e:
        strong = True
    rel = name_relation(a, b, ia, ib)
    shared = len(shared_p) + len(shared_e) > 0
    kind = ''
    if shared:
        if rel in ('same', 'similar'):
            kind = 'certain'
        elif rel == 'partial':
            kind = 'certain' if strong else 'likely'
        else:
            kind = 'likely' if strong else 'shared'
    elif rel == 'same' and len(ia['tokens']) >= 2:
        kind = 'maybe'
    if not kind:
        return None
    reasons = []
    if rel == 'same':
        reasons.append('same name' if a['display'] == b['display'] else 'same name, written ' + a['display'] + ' and ' + b['display'])
    elif rel in ('similar', 'partial'):
        reasons.append('names that match: ' + a['display'] + ' and ' + b['display'])
    elif rel == 'relation':
        reasons.append('"' + (a['display'] if a['kin'] else b['display']) + '" is what you call ' + (b['display'] if a['kin'] else a['display']))
    elif rel == 'unknown':
        reasons.append('one of them has no name')
    else:
        reasons.append('different names: ' + a['display'] + ' and ' + b['display'])
    for v in shared_p:
        reasons.append('same number ' + v)
    for v in shared_e:
        reasons.append('same email ' + v)
    return {'kind': kind, 'rel': rel, 'reasons': reasons}


def _find(parent, x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def find_doubles(cards):
    """Finds the same person written more than once. Returns {groups, apart,
    notes}: groups are cards to merge (certain ones and likely ones), apart are
    pairs that look alike but are recommended to stay separate."""
    infos = [name_info(c) for c in cards]
    by_key = {}
    notes = []

    def add(k, i):
        by_key.setdefault(k, []).append(i)

    for i, c in enumerate(cards):
        seen = set()
        for p in c['phones']:
            if p['e164'] and p['numType'] != 'short':
                k = 'p:' + p['e164']
                if k not in seen:
                    seen.add(k)
                    add(k, i)
        for e in c['emails']:
            if e['key']:
                k = 'e:' + e['key']
                if k not in seen:
                    seen.add(k)
                    add(k, i)
        if infos[i]['key'] and len(infos[i]['tokens']) >= 2:
            add('n:' + infos[i]['key'], i)
    pair_set = set()
    pairs = []
    for k in sorted(by_key, key=u16key):
        lst = by_key[k]
        if len(lst) < 2:
            continue
        if len(lst) > 25:
            notes.append({'key': k[2:], 'count': len(lst), 'kind': 'number' if k[0] == 'p' else 'email' if k[0] == 'e' else 'name'})
            continue
        for x in range(len(lst)):
            for y in range(x + 1, len(lst)):
                pk = (lst[x], lst[y])
                if pk not in pair_set:
                    pair_set.add(pk)
                    pairs.append([lst[x], lst[y]])
    pairs.sort(key=lambda pq: (pq[0], pq[1]))
    edges = []
    for pq in pairs:
        ev = evaluate_pair(cards[pq[0]], cards[pq[1]], infos[pq[0]], infos[pq[1]])
        if ev:
            edges.append({'a': pq[0], 'b': pq[1], 'ev': ev})
    parent = list(range(len(cards)))
    for e in edges:
        if e['ev']['kind'] not in ('certain', 'likely'):
            continue
        ra = _find(parent, e['a'])
        rb = _find(parent, e['b'])
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    members = {}
    for i in range(len(cards)):
        members.setdefault(_find(parent, i), []).append(i)
    groups = []
    for r in sorted(members):
        m = members[r]
        if len(m) < 2:
            continue
        es = [e for e in edges if e['ev']['kind'] in ('certain', 'likely') and _find(parent, e['a']) == r]
        kind = 'certain' if all(e['ev']['kind'] == 'certain' for e in es) and len(m) <= 4 else 'likely'
        reasons = []
        for e in es:
            for x in e['ev']['reasons']:
                if x not in reasons:
                    reasons.append(x)
        if len(m) > 4:
            reasons.append(str(len(m)) + ' cards joined together; check none of them is someone else')
        ids = [cards[i]['id'] for i in m]
        groups.append({'id': 'g:' + '|'.join(ids), 'cards': ids, 'kind': kind, 'reasons': reasons, 'recommended': 'merge'})
    apart = []
    seen_pair = set()
    for e in edges:
        if e['ev']['kind'] not in ('maybe', 'shared'):
            continue
        ra = _find(parent, e['a'])
        rb = _find(parent, e['b'])
        if ra == rb:
            continue
        k = (min(ra, rb), max(ra, rb))
        if k in seen_pair:
            continue
        seen_pair.add(k)
        apart.append({'id': 'p:' + cards[e['a']]['id'] + '|' + cards[e['b']]['id'], 'a': cards[e['a']]['id'], 'b': cards[e['b']]['id'],
                      'kind': e['ev']['kind'], 'reasons': e['ev']['reasons'], 'recommended': 'apart'})
    return {'groups': groups, 'apart': apart, 'notes': notes}


# ---------------------------------------------------------------- merging

def name_score(c):
    if c['noName']:
        return -20
    if c['kin']:
        return -10
    t = tokens(c['display'])
    s = min(len(t), 3) * 10
    if c['name']['given'] and c['name']['family']:
        s += 5
    for x in t:
        if len(x) == 1:
            s -= 3
    return s + min(jlen(c['display']), 40) / 100


def best_name_index(cards):
    """The fullest name, with a vote: a name that more of the cards agree on
    beats a one-off ("Sam Patel" on two cards beats "Sam Rugby" on one)."""
    keys = [name_info(c)['key'] for c in cards]
    best = 0
    best_score = float('-inf')
    for i, c in enumerate(cards):
        agree = sum(1 for j, k in enumerate(keys) if j != i and k and k == keys[i])
        sc = name_score(c) + agree * 4
        if sc > best_score:
            best = i
            best_score = sc
    return best


def copy_card(c):
    n = c['name']
    return {
        'id': c['id'], 'cardIds': [c['id']], 'sources': [c['src']],
        'name': {'prefix': n['prefix'], 'given': n['given'], 'middle': n['middle'], 'family': n['family'], 'suffix': n['suffix']},
        'display': c['display'], 'nick': list(c['nick']), 'kin': c['kin'], 'noName': c['noName'], 'org': c['org'], 'dept': c['dept'], 'title': c['title'],
        'phones': [dict(p) for p in c['phones']], 'emails': [dict(e) for e in c['emails']],
        'addrs': list(c['addrs']), 'urls': list(c['urls']), 'bday': c['bday'], 'anniv': c['anniv'], 'note': c['note'], 'cats': list(c['cats']),
        'photo': c['photo'], 'extras': list(c['extras']), 'phonetic': c['phonetic'], 'company': c['company'], 'changes': list(c['changes']),
        'problems': list(c['problems']), 'merged': False, 'alternatives': None, 'omit': False,
    }


def _index_of(lst, item):
    for i, x in enumerate(lst):
        if x is item:
            return i
    return -1


def _valid_index(cards, idx):
    return isinstance(idx, int) and not isinstance(idx, bool) and 0 <= idx < len(cards)


def merge_cards(cards, choice=None):
    """choice: {name: index of the card whose name to use, org: index, bday: index}."""
    choice = choice or {}
    ni = choice['name'] if _valid_index(cards, choice.get('name')) else best_name_index(cards)
    base = cards[ni]
    order = [base] + [c for c in cards if c is not base]
    p = copy_card(base)
    p['cardIds'] = [c['id'] for c in cards]
    p['sources'] = [c['src'] for c in cards]
    p['merged'] = True
    for k in ('phones', 'emails', 'addrs', 'urls', 'cats', 'extras', 'changes', 'problems', 'nick'):
        p[k] = []
    base_tokens = tokens(base['display'])
    for c in order:
        for x in c['nick']:
            add_unique(p['nick'], x)
        if c is not base and c['display'] != base['display'] and not c['noName']:
            t = tokens(c['display'])
            if c['kin'] or (len(t) == 1 and t[0] not in base_tokens):
                add_unique(p['nick'], c['display'])
    if base['kin']:
        p['kin'] = base['kin']
    pk = {}
    ek = {}
    ak = set()
    uk = set()
    xk = set()
    notes = []
    for c in order:
        for ph in c['phones']:
            k = ph['e164'] + ('x' + ph['ext'] if ph['ext'] else '') if ph['e164'] else 'raw:' + sub(r'\s', '', ph['raw'], 'g')
            if k in pk:
                prev = p['phones'][pk[k]]
                if prev['type'] == 'other' and ph['type'] != 'other':
                    prev['type'] = ph['type']
                if not prev['label'] and ph['label']:
                    prev['label'] = ph['label']
                continue
            pk[k] = len(p['phones'])
            p['phones'].append(dict(ph))
        for e in c['emails']:
            k = e['key'] or 'raw:' + e['value'].lower()
            if k in ek:
                prev = p['emails'][ek[k]]
                if not prev['type'] and e['type']:
                    prev['type'] = e['type']
                continue
            ek[k] = len(p['emails'])
            p['emails'].append(dict(e))
        for a in c['addrs']:
            k = sub(r'[^a-z0-9]', '', fold(a['street'] + ' ' + a['postcode']), 'g')
            if k not in ak:
                ak.add(k)
                p['addrs'].append(a)
        for u in c['urls']:
            k = sub(r'\/$', '', u['value'].lower())
            if k not in uk:
                uk.add(k)
                p['urls'].append(u)
        for x in c['extras']:
            k = x['name'] + ':' + x['value']
            if k not in xk:
                xk.add(k)
                p['extras'].append(x)
        for x in c['cats']:
            add_unique(p['cats'], x)
        if c['note'] and trim(c['note']) not in notes:
            notes.append(trim(c['note']))
        p['changes'] = p['changes'] + c['changes']
        for pr in c['problems']:
            if not any(q['msg'] == pr['msg'] for q in p['problems']):
                p['problems'].append(pr)
        if c['photo'] and (not p['photo'] or c['photo']['size'] > p['photo']['size']):
            p['photo'] = c['photo']
        if not p['phonetic']['given'] and not p['phonetic']['family'] and c['phonetic'] and (c['phonetic']['given'] or c['phonetic']['family']):
            p['phonetic'] = c['phonetic']
    p['note'] = '\n\n'.join(notes)

    def pick(field, idx=None):
        if _valid_index(cards, idx):
            return cards[idx]
        for c in order:
            if c[field]:
                return c
        return base

    org_card = pick('org', choice.get('org'))
    p['org'] = org_card['org']
    p['dept'] = org_card['dept'] or ''
    p['title'] = org_card['title'] or pick('title')['title'] or ''
    with_year = next((c for c in order if c['bday'] and c['bday'].get('y')), None)
    bd_card = cards[choice['bday']] if _valid_index(cards, choice.get('bday')) else (with_year or pick('bday'))
    p['bday'] = bd_card['bday'] or None
    p['anniv'] = pick('anniv')['anniv'] or None
    names = []
    orgs = []
    bdays = []
    for i, c in enumerate(cards):
        if not any(x['text'] == c['display'] for x in names):
            names.append({'i': i, 'text': c['display']})
        if c['org'] and not any(x['text'] == c['org'] for x in orgs):
            orgs.append({'i': i, 'text': c['org'] + (', ' + c['title'] if c['title'] else '')})
        if c['bday'] and not any(x['text'] == iso_date(c['bday']) for x in bdays):
            bdays.append({'i': i, 'text': iso_date(c['bday'])})
    p['alternatives'] = {'names': names, 'orgs': orgs, 'bdays': bdays,
                         'chosen': {'name': ni, 'org': _index_of(cards, org_card), 'bday': _index_of(cards, bd_card)}}
    if len(bdays) > 1:
        with_y = [b for b in bdays if b['text'][:1] != '-']
        distinct_days = {b['text'][-5:] for b in bdays}
        if len(distinct_days) > 1 or len(with_y) > 1:
            p['problems'].append({'what': 'birthday', 'level': 'warn',
                                  'msg': 'The cards give different birthdays (' + ', '.join(b['text'] for b in bdays) + '). Pick the right one.'})
    return p


def resolve(cards, doubles, decisions=None, choices=None, edits=None):
    """Applies the decisions about doubles and returns the people to write out.
    decisions: {groupOrPairId: {action: 'merge'|'apart', out: [cardIds]}}
    choices: {personId: {name, org, bday}}; edits: {personId: {omit, emailFix: {old: new}, given, family}}."""
    decisions = decisions or {}
    choices = choices or {}
    edits = edits or {}
    index = {c['id']: i for i, c in enumerate(cards)}
    parent = list(range(len(cards)))

    def union(a, b):
        ra = _find(parent, a)
        rb = _find(parent, b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for g in doubles['groups']:
        d = decisions.get(g['id']) or {}
        action = d.get('action') or g['recommended']
        out = d.get('out') or []
        if action != 'merge':
            continue
        keep = [cid for cid in g['cards'] if cid not in out and cid in index]
        for k in range(1, len(keep)):
            union(index[keep[0]], index[keep[k]])
    for pr in doubles['apart']:
        d = decisions.get(pr['id']) or {}
        action = d.get('action') or pr['recommended']
        if action == 'merge' and pr['a'] in index and pr['b'] in index:
            union(index[pr['a']], index[pr['b']])
    sets = {}
    for i in range(len(cards)):
        sets.setdefault(_find(parent, i), []).append(i)
    people = []
    for r in sorted(sets):
        members = [cards[i] for i in sets[r]]
        pid = members[0]['id'] if len(members) == 1 else 'm:' + '|'.join(c['id'] for c in members)
        person = copy_card(members[0]) if len(members) == 1 else merge_cards(members, choices.get(pid))
        person['id'] = pid
        apply_edits(person, edits.get(pid))
        people.append(person)
    people.sort(key=lambda p: (u16key(sort_key(p)), u16key(p['id'])))
    return people


def sort_key(p):
    if p['noName']:
        return '~' + fold(p['display'])
    return trim(sub(r'[^a-z0-9 ]+', '', fold(p['display']), 'g')) or '~'


def apply_edits(p, e):
    if not e:
        return
    if e.get('omit'):
        p['omit'] = True
    if 'given' in e or 'family' in e:
        p['name'] = {'prefix': p['name']['prefix'], 'given': e['given'] if 'given' in e else p['name']['given'],
                     'middle': '' if 'given' in e else p['name']['middle'], 'family': e['family'] if 'family' in e else p['name']['family'],
                     'suffix': p['name']['suffix']}
        p['display'] = display_name(p['name']) or p['display']
        p['noName'] = False
        p['kin'] = ''
        p['problems'] = [q for q in p['problems'] if q.get('what') != 'name']
    if e.get('emailFix'):
        for em in p['emails']:
            fix = e['emailFix'].get(em['value'])
            if fix:
                r = read_email(fix)
                em['value'] = r['value'] or fix
                em['key'] = r['key']
                em['status'] = r['status']
                em['suggestion'] = ''
                p['problems'] = [q for q in p['problems'] if q.get('value') != em['raw']]
        seen = set()
        kept = []
        for em in p['emails']:
            k = em['key'] or 'raw:' + em['value'].lower()
            if k not in seen:
                seen.add(k)
                kept.append(em)
        p['emails'] = kept


def summary(files, cards, doubles, people):
    numbers_fixed = repaired = lost = problems = name_fixes = 0
    for c in cards:
        for ch in c['changes']:
            if ch['what'] == 'number' and ch['to']:
                numbers_fixed += 1
                if ch.get('repair'):
                    repaired += 1
            if ch['what'] == 'name':
                name_fixes += 1
        for p in c['problems']:
            if p['level'] != 'info':
                problems += 1
            if p['what'] == 'number' and 'rounded' in p['msg']:
                lost += 1
    kept = [p for p in people if not p['omit']]
    return {
        'files': files, 'cards': len(cards), 'people': len(kept), 'merged': len([p for p in people if p['merged']]),
        'folded': sum(len(p['cardIds']) - 1 for p in people if p['merged']),
        'toCheck': len([g for g in doubles['groups'] if g['kind'] == 'likely']) + len(doubles['apart']),
        'numbersFixed': numbers_fixed, 'numbersRepaired': repaired, 'numbersLost': lost, 'nameFixes': name_fixes, 'problems': problems,
    }


def build(files, state=None):
    """files: [{id, name, result, country, label, skip}] (result from read_file).
    state: {decisions, choices, edits, phoneStyle}. Returns the whole picture."""
    state = state or {}
    cards = []
    for f in files:
        if f.get('skip') or not f.get('result') or f['result'].get('failed'):
            continue
        for c in f['result']['contacts']:
            cards.append(tidy_contact(c, {'country': f.get('country') or 'GB', 'label': f.get('label') or '', 'phoneStyle': state.get('phoneStyle')},
                                      f['id'] + ':' + str(c['src']['at'])))
    doubles = find_doubles(cards)
    people = resolve(cards, doubles, state.get('decisions'), state.get('choices'), state.get('edits'))
    return {'cards': cards, 'doubles': doubles, 'people': people, 'summary': summary(len(files), cards, doubles, people)}


# ------------------------------------------------------ checking a move

def compare_books(before, after):
    """Compares the people put through (before) with an export taken from where
    they went (after). People are matched by a shared number or email, then by
    name. Returns who is missing, who arrived without some detail, and who is
    there that was not sent.

    Scores: 2 for a shared email, 2 for a shared number that is a mobile on
    either side, 1 for any other shared number, 2 for the same name. A match
    needs more than 1, and someone already matched is never matched again."""
    by_key = {}
    used = set()

    def keys(p):
        k = []
        for ph in p['phones']:
            if ph['e164']:
                k.append('p:' + ph['e164'])
        for e in p['emails']:
            if e['key']:
                k.append('e:' + e['key'])
        return k

    def name_key_of(p):
        i = name_info(p)
        if i['key'] and i['tokens']:
            return 'n:' + i['key']
        return '' if p.get('noName') else 'd:' + fold(p['display'])

    for i, p in enumerate(after):
        for k in keys(p) + [name_key_of(p)]:
            if k:
                by_key.setdefault(k, []).append(i)
    missing = []
    changed = []
    matched = 0
    strong_key = set()
    for p in before + after:
        for ph in p['phones']:
            if ph['e164'] and (ph.get('numType') == 'mobile' or ph.get('type') == 'mobile'):
                strong_key.add('p:' + ph['e164'])
    for p in before:
        score = {}
        best = -1
        best_score = 1
        for k in keys(p):
            for i in by_key.get(k, []):
                score[i] = score.get(i, 0) + (2 if k[0] == 'e' or k in strong_key else 1)
        nk = name_key_of(p)
        if nk:
            for i in by_key.get(nk, []):
                score[i] = score.get(i, 0) + 2
        for i in sorted(score):
            if i in used:
                continue
            if score[i] > best_score:
                best = i
                best_score = score[i]
        if best < 0:
            missing.append({'id': p['id'], 'display': p['display'], 'phones': [x['value'] for x in p['phones']], 'emails': [x['value'] for x in p['emails']]})
            continue
        used.add(best)
        matched += 1
        q = after[best]
        lost = []
        have = set(keys(q))
        for ph in p['phones']:
            if ph['e164'] and 'p:' + ph['e164'] not in have:
                lost.append('the number ' + ph['value'])
        for e in p['emails']:
            if e['key'] and 'e:' + e['key'] not in have:
                lost.append('the email ' + e['value'])
        if fold(p['display']) != fold(q['display']) and not (q['noName'] and p['noName']):
            lost.append('the name (it arrived as ' + q['display'] + ')')
        if p['bday'] and not q['bday']:
            lost.append('the birthday')
        if p['org'] and not q['org']:
            lost.append('the company')
        if lost:
            changed.append({'id': p['id'], 'display': p['display'], 'lost': lost})
    extra = [{'display': q['display']} for i, q in enumerate(after) if i not in used]
    return {'before': len(before), 'after': len(after), 'matched': matched, 'missing': missing, 'changed': changed, 'extra': extra}


def people_of(results, home='GB'):
    """Reads files as they are, one person per card with nothing merged: how an
    address book that has just been imported somewhere looks."""
    flat = []
    people = []
    for r in results:
        for x in (r['inner'] if r.get('inner') else [r]):
            if not x.get('failed'):
                flat.append(x)
    for i, r in enumerate(flat):
        for c in r['contacts']:
            people.append(copy_card(tidy_contact(c, {'country': home or 'GB'}, 'r%d:%d' % (i + 1, c['src']['at']))))
    return people


def read_back(files, sent, home='GB'):
    """Reads files this tool has just written and compares them with the people
    they were meant to hold, so a save is proved rather than assumed."""
    results = [read_file(f['name'], f['data'], {}) for f in files]
    return compare_books(sent, people_of(results, home))


# ---------------------------------------------------------- before saving

def _plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def some_names(lst):
    n = [p['display'] for p in lst[:3]]
    return ', '.join(n) + (' and ' + str(len(lst) - 3) + ' more' if len(lst) > 3 else '')


def preflight(people, o):
    """What is worth knowing before a file is saved for a destination, so a
    mistake is caught here rather than on the new phone. Each item may carry
    the people (ids) or email fixes a one-click remedy needs."""
    from .writers import CONTACT_FORMATS, DEST
    d = DEST.get(o.get('dest')) or DEST['iphone']
    lst = [p for p in people if not p['omit']]
    out = []
    contacts = d['format'] in CONTACT_FORMATS
    lost = [p for p in lst if any(ph['status'] == 'lost' for ph in p['phones'])]
    if lost and d['format'] not in ('ics', 'mailing'):
        many = len(lost) > 1
        out.append({'id': 'lost', 'level': 'warn', 'ids': [p['id'] for p in lost],
                    'msg': 'Excel rounded ' + _plural(len(lost), 'number') + ' and the last digits are gone (' + some_names(lost) + '). '
                    + ('They are' if many else 'It is') + ' left out of the file; add ' + ('them' if many else 'it') + ' by hand afterwards.'})
    typos = []
    for p in lst:
        for e in p['emails']:
            if e['status'] == 'typo':
                typos.append({'person': p['id'], 'old': e['value'], 'fix': e['suggestion']})
    if typos and d['format'] != 'ics':
        out.append({'id': 'typos', 'level': 'warn', 'fixes': typos,
                    'msg': _plural(len(typos), 'email looks', 'emails look') + ' mistyped, such as ' + typos[0]['old'] + ' for ' + typos[0]['fix'] + '.'})
    bad = [p for p in lst if any(e['status'] == 'invalid' for e in p['emails'])]
    if bad and d['format'] != 'ics':
        out.append({'id': 'badmail', 'level': 'warn', 'ids': [p['id'] for p in bad],
                    'msg': _plural(len(bad), 'person has', 'people have') + ' an email that is not whole (' + some_names(bad) + ').'
                    + (' Those are left off the list.' if d['format'] == 'mailing' else '')})
    if contacts:
        bare = [p for p in lst if not any(ph['status'] != 'lost' for ph in p['phones']) and not any(e['status'] != 'invalid' for e in p['emails'])]
        if bare:
            out.append({'id': 'bare', 'level': 'info', 'ids': [p['id'] for p in bare],
                        'msg': _plural(len(bare), 'person has', 'people have') + ' no number or email (' + some_names(bare) + '), so '
                        + ('they go' if len(bare) > 1 else 'it goes') + ' through as a name only.'})
        no_name = [p for p in lst if p['noName']]
        if no_name:
            out.append({'id': 'noname', 'level': 'info', 'ids': [p['id'] for p in no_name],
                        'msg': _plural(len(no_name), 'contact has', 'contacts have') + ' a number but no name, so '
                        + ('they show' if len(no_name) > 1 else 'it shows') + ' as the number on the phone.'})
        odd = [p for p in lst if any(ph['status'] == 'invalid' for ph in p['phones'])]
        if odd:
            out.append({'id': 'invalid', 'level': 'info', 'ids': [p['id'] for p in odd],
                        'msg': _plural(len(odd), 'number does', 'numbers do') + ' not look right and ' + ('go' if len(odd) > 1 else 'goes')
                        + ' through as written (' + some_names(odd) + ').'})
    return out
