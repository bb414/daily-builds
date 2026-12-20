"""Email addresses: tidying, a key for comparing them, and common slips."""

from .jsc import exec_, sub, test, trim

DOMAIN_TYPOS = {
    'gmial.com': 'gmail.com', 'gmai.com': 'gmail.com', 'gamil.com': 'gmail.com', 'gmail.co': 'gmail.com', 'gmail.con': 'gmail.com',
    'gmal.com': 'gmail.com', 'gmaill.com': 'gmail.com', 'gnail.com': 'gmail.com', 'gmail.cm': 'gmail.com', 'gmail.om': 'gmail.com',
    'hotmial.com': 'hotmail.com', 'hotmai.com': 'hotmail.com', 'hotmail.con': 'hotmail.com', 'homail.com': 'hotmail.com', 'hotmal.com': 'hotmail.com',
    'hotmail.co': 'hotmail.co.uk', 'hotmial.co.uk': 'hotmail.co.uk', 'outlok.com': 'outlook.com', 'outllok.com': 'outlook.com', 'outlook.con': 'outlook.com',
    'yahooo.com': 'yahoo.com', 'yaho.com': 'yahoo.com', 'yahoo.con': 'yahoo.com', 'yahoo.co': 'yahoo.co.uk', 'iclod.com': 'icloud.com',
    'icloud.co': 'icloud.com', 'icoud.com': 'icloud.com', 'btinternet.co': 'btinternet.com', 'btinterent.com': 'btinternet.com', 'live.co': 'live.co.uk',
    'example.con': 'example.com', 'exmaple.com': 'example.com',
}


def read_email(raw):
    s = trim(str(raw or ''))
    res = {'raw': s, 'value': '', 'key': '', 'status': 'ok', 'suggestion': ''}
    if not s:
        res['status'] = 'empty'
        return res
    if test(r'^\/o=', s, 'i') or test(r'^EX:', s, 'i'):
        res['status'] = 'exchange'
        return res
    m = exec_(r'<([^<>@\s]+@[^<>\s]+)>', s)
    if m:
        s = m.group(1)
    s = trim(sub('^[<"\']+|[>"\';,.]+$', '', sub(r'^mailto:', '', s, 'i'), 'g'))
    s = sub(r',(com|co\.uk|org|net)$', lambda mm: '.' + mm.group(1), s, 'i')
    at = s.rfind('@')
    if at < 1 or not test(r'^[^\s@]+@[^\s@]+\.[^\s@]{2,}$', s):
        res['status'] = 'invalid'
        res['value'] = s
        return res
    local = s[:at]
    domain = s[at + 1:].lower()
    res['value'] = local + '@' + domain
    kl = local.lower()
    kd = domain
    if kd == 'googlemail.com':
        kd = 'gmail.com'
    if kd == 'gmail.com':
        kl = sub(r'\+.*$', '', kl.replace('.', ''))
    res['key'] = kl + '@' + kd
    if domain in DOMAIN_TYPOS:
        res['status'] = 'typo'
        res['suggestion'] = local + '@' + DOMAIN_TYPOS[domain]
    return res
