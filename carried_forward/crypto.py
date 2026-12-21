"""The ciphers and hashes PDF passwords use: MD5 and RC4 (older locked files),
AES-128 and AES-256 (newer ones) and SHA-256/384/512 (the AES-256 password
check). The hashes come from hashlib; RC4 and AES are written out here so the
companion needs nothing beyond the standard library. Only what reading needs
is here.
"""

import hashlib
import struct


def md5(b):
    return hashlib.md5(bytes(b)).digest()


def sha256(b):
    return hashlib.sha256(bytes(b)).digest()


def sha384(b):
    return hashlib.sha384(bytes(b)).digest()


def sha512(b):
    return hashlib.sha512(bytes(b)).digest()


def to_hex(b):
    return bytes(b).hex()


def rc4(key, data):
    key = bytes(key)
    s = list(range(256))
    j = 0
    kl = len(key)
    for i in range(256):
        j = (j + s[i] + key[i % kl]) & 255
        s[i], s[j] = s[j], s[i]
    out = bytearray(len(data))
    i = j = 0
    for k, byte in enumerate(bytes(data)):
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out[k] = byte ^ s[(s[i] + s[j]) & 255]
    return bytes(out)


# ---- AES ----------------------------------------------------------------------

def _xtime(b):
    return ((b << 1) ^ (0x1b if b & 0x80 else 0)) & 255


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _make_sbox():
    sbox = [0] * 256
    p = q = 1
    while True:
        p = p ^ ((p << 1) & 255) ^ (0x1b if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 255
        if q & 0x80:
            q ^= 0x09
        x = q ^ (((q << 1) | (q >> 7)) & 255) ^ (((q << 2) | (q >> 6)) & 255) ^ \
            (((q << 3) | (q >> 5)) & 255) ^ (((q << 4) | (q >> 4)) & 255)
        sbox[p] = (x ^ 0x63) & 255
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


SBOX = _make_sbox()
INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i


def _word(a, b, c, d):
    return (a << 24) | (b << 16) | (c << 8) | d


TE0, TE1, TE2, TE3 = [], [], [], []
TD0, TD1, TD2, TD3 = [], [], [], []
for _x in range(256):
    _s = SBOX[_x]
    _s2 = _xtime(_s)
    _s3 = _s2 ^ _s
    TE0.append(_word(_s2, _s, _s, _s3))
    TE1.append(_word(_s3, _s2, _s, _s))
    TE2.append(_word(_s, _s3, _s2, _s))
    TE3.append(_word(_s, _s, _s3, _s2))
    _t = INV_SBOX[_x]
    _e, _n, _d, _b = _mul(_t, 14), _mul(_t, 9), _mul(_t, 13), _mul(_t, 11)
    TD0.append(_word(_e, _n, _d, _b))
    TD1.append(_word(_b, _e, _n, _d))
    TD2.append(_word(_d, _b, _e, _n))
    TD3.append(_word(_n, _d, _b, _e))


def _expand(key):
    """Round keys as 32-bit words for encrypting and for decrypting."""
    key = bytes(key)
    nk = len(key) // 4
    if len(key) not in (16, 24, 32):
        raise ValueError('AES key must be 16, 24 or 32 bytes')
    nr = nk + 6
    w = list(struct.unpack('>%dI' % nk, key))
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1]
        if i % nk == 0:
            t = _word(SBOX[(t >> 16) & 255] ^ rcon, SBOX[(t >> 8) & 255], SBOX[t & 255], SBOX[t >> 24])
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = _word(SBOX[t >> 24], SBOX[(t >> 16) & 255], SBOX[(t >> 8) & 255], SBOX[t & 255])
        w.append(w[i - nk] ^ t)
    dk = []
    for r in range(nr, -1, -1):
        for c in range(4):
            v = w[r * 4 + c]
            if 0 < r < nr:
                v = TD0[SBOX[v >> 24]] ^ TD1[SBOX[(v >> 16) & 255]] ^ TD2[SBOX[(v >> 8) & 255]] ^ TD3[SBOX[v & 255]]
            dk.append(v)
    return w, dk, nr


def _encrypt_words(w, nr, s0, s1, s2, s3):
    s0 ^= w[0]
    s1 ^= w[1]
    s2 ^= w[2]
    s3 ^= w[3]
    k = 4
    for _ in range(nr - 1):
        t0 = TE0[s0 >> 24] ^ TE1[(s1 >> 16) & 255] ^ TE2[(s2 >> 8) & 255] ^ TE3[s3 & 255] ^ w[k]
        t1 = TE0[s1 >> 24] ^ TE1[(s2 >> 16) & 255] ^ TE2[(s3 >> 8) & 255] ^ TE3[s0 & 255] ^ w[k + 1]
        t2 = TE0[s2 >> 24] ^ TE1[(s3 >> 16) & 255] ^ TE2[(s0 >> 8) & 255] ^ TE3[s1 & 255] ^ w[k + 2]
        t3 = TE0[s3 >> 24] ^ TE1[(s0 >> 16) & 255] ^ TE2[(s1 >> 8) & 255] ^ TE3[s2 & 255] ^ w[k + 3]
        s0, s1, s2, s3 = t0, t1, t2, t3
        k += 4
    sb = SBOX
    o0 = _word(sb[s0 >> 24], sb[(s1 >> 16) & 255], sb[(s2 >> 8) & 255], sb[s3 & 255]) ^ w[k]
    o1 = _word(sb[s1 >> 24], sb[(s2 >> 16) & 255], sb[(s3 >> 8) & 255], sb[s0 & 255]) ^ w[k + 1]
    o2 = _word(sb[s2 >> 24], sb[(s3 >> 16) & 255], sb[(s0 >> 8) & 255], sb[s1 & 255]) ^ w[k + 2]
    o3 = _word(sb[s3 >> 24], sb[(s0 >> 16) & 255], sb[(s1 >> 8) & 255], sb[s2 & 255]) ^ w[k + 3]
    return o0, o1, o2, o3


def _decrypt_words(dk, nr, s0, s1, s2, s3):
    s0 ^= dk[0]
    s1 ^= dk[1]
    s2 ^= dk[2]
    s3 ^= dk[3]
    k = 4
    for _ in range(nr - 1):
        t0 = TD0[s0 >> 24] ^ TD1[(s3 >> 16) & 255] ^ TD2[(s2 >> 8) & 255] ^ TD3[s1 & 255] ^ dk[k]
        t1 = TD0[s1 >> 24] ^ TD1[(s0 >> 16) & 255] ^ TD2[(s3 >> 8) & 255] ^ TD3[s2 & 255] ^ dk[k + 1]
        t2 = TD0[s2 >> 24] ^ TD1[(s1 >> 16) & 255] ^ TD2[(s0 >> 8) & 255] ^ TD3[s3 & 255] ^ dk[k + 2]
        t3 = TD0[s3 >> 24] ^ TD1[(s2 >> 16) & 255] ^ TD2[(s1 >> 8) & 255] ^ TD3[s0 & 255] ^ dk[k + 3]
        s0, s1, s2, s3 = t0, t1, t2, t3
        k += 4
    ib = INV_SBOX
    o0 = _word(ib[s0 >> 24], ib[(s3 >> 16) & 255], ib[(s2 >> 8) & 255], ib[s1 & 255]) ^ dk[k]
    o1 = _word(ib[s1 >> 24], ib[(s0 >> 16) & 255], ib[(s3 >> 8) & 255], ib[s2 & 255]) ^ dk[k + 1]
    o2 = _word(ib[s2 >> 24], ib[(s1 >> 16) & 255], ib[(s0 >> 8) & 255], ib[s3 & 255]) ^ dk[k + 2]
    o3 = _word(ib[s3 >> 24], ib[(s2 >> 16) & 255], ib[(s1 >> 8) & 255], ib[s0 & 255]) ^ dk[k + 3]
    return o0, o1, o2, o3


def aes_encrypt_block(key, block):
    w, _, nr = _expand(key)
    return struct.pack('>4I', *_encrypt_words(w, nr, *struct.unpack('>4I', bytes(block))))


def aes_decrypt_block(key, block):
    _, dk, nr = _expand(key)
    return struct.pack('>4I', *_decrypt_words(dk, nr, *struct.unpack('>4I', bytes(block))))


def aes_decrypt(key, data, iv=None, keep_padding=False):
    """AES-CBC decrypt. With iv omitted, the first 16 bytes are the IV (as PDF
    streams store them). Padding is removed when it is well formed."""
    data = bytes(data)
    _, dk, nr = _expand(key)
    start = 0
    if iv is None:
        iv = data[:16]
        start = 16
    n = ((len(data) - start) // 16) * 16
    if n < 0:
        raise ValueError('Invalid typed array length')
    if n == 0:
        return b''
    words = struct.unpack('>%dI' % (n // 4), data[start:start + n])
    prev = struct.unpack('>4I', bytes(iv)) if len(iv) == 16 else _short_iv(iv)
    out = []
    for o in range(0, len(words), 4):
        c = words[o:o + 4]
        p = _decrypt_words(dk, nr, *c)
        out.extend((p[0] ^ prev[0], p[1] ^ prev[1], p[2] ^ prev[2], p[3] ^ prev[3]))
        prev = c
    plain = struct.pack('>%dI' % len(out), *out)
    if keep_padding:
        return plain
    pad = plain[-1]
    if 1 <= pad <= 16 and all(x == pad for x in plain[n - pad:]):
        return plain[:n - pad]
    return plain


def _short_iv(iv):
    padded = bytes(iv) + b'\x00' * (16 - len(iv))
    return struct.unpack('>4I', padded[:16])


def aes_encrypt_cbc_nopad(key, iv, data):
    """AES-CBC encrypt of whole blocks, no padding (for the AES-256 password
    hash, which runs this tens of thousands of times, so the tables are held
    in local names here)."""
    data = bytes(data)
    w, _, nr = _expand(key)
    words = struct.unpack('>%dI' % (len(data) // 4), data)
    p0, p1, p2, p3 = struct.unpack('>4I', bytes(iv))
    te0, te1, te2, te3, sb = TE0, TE1, TE2, TE3, SBOX
    rounds = [(w[k], w[k + 1], w[k + 2], w[k + 3]) for k in range(4, 4 * nr, 4)]
    k0, k1, k2, k3 = w[0], w[1], w[2], w[3]
    f0, f1, f2, f3 = w[4 * nr], w[4 * nr + 1], w[4 * nr + 2], w[4 * nr + 3]
    out = []
    append = out.extend
    for o in range(0, len(words), 4):
        s0 = words[o] ^ p0 ^ k0
        s1 = words[o + 1] ^ p1 ^ k1
        s2 = words[o + 2] ^ p2 ^ k2
        s3 = words[o + 3] ^ p3 ^ k3
        for r0, r1, r2, r3 in rounds:
            s0, s1, s2, s3 = (
                te0[s0 >> 24] ^ te1[(s1 >> 16) & 255] ^ te2[(s2 >> 8) & 255] ^ te3[s3 & 255] ^ r0,
                te0[s1 >> 24] ^ te1[(s2 >> 16) & 255] ^ te2[(s3 >> 8) & 255] ^ te3[s0 & 255] ^ r1,
                te0[s2 >> 24] ^ te1[(s3 >> 16) & 255] ^ te2[(s0 >> 8) & 255] ^ te3[s1 & 255] ^ r2,
                te0[s3 >> 24] ^ te1[(s0 >> 16) & 255] ^ te2[(s1 >> 8) & 255] ^ te3[s2 & 255] ^ r3)
        p0 = ((sb[s0 >> 24] << 24) | (sb[(s1 >> 16) & 255] << 16) | (sb[(s2 >> 8) & 255] << 8) | sb[s3 & 255]) ^ f0
        p1 = ((sb[s1 >> 24] << 24) | (sb[(s2 >> 16) & 255] << 16) | (sb[(s3 >> 8) & 255] << 8) | sb[s0 & 255]) ^ f1
        p2 = ((sb[s2 >> 24] << 24) | (sb[(s3 >> 16) & 255] << 16) | (sb[(s0 >> 8) & 255] << 8) | sb[s1 & 255]) ^ f2
        p3 = ((sb[s3 >> 24] << 24) | (sb[(s0 >> 16) & 255] << 16) | (sb[(s1 >> 8) & 255] << 8) | sb[s2 & 255]) ^ f3
        append((p0, p1, p2, p3))
    return struct.pack('>%dI' % len(out), *out)
