"""The ciphers and hashes PDF passwords use, against hashlib and published test
vectors (FIPS-197 for AES, the classic RC4 vectors)."""

import hashlib
import os
import unittest

from carried_forward import crypto
from carried_forward.pdf import PdfDoc, hash_r6

from .helpers import sample


class HashTest(unittest.TestCase):
    def test_against_hashlib(self):
        for data in (b'', b'abc', bytes(range(256)) * 9, os.urandom(1000)):
            self.assertEqual(crypto.md5(data), hashlib.md5(data).digest())
            self.assertEqual(crypto.sha256(data), hashlib.sha256(data).digest())
            self.assertEqual(crypto.sha384(data), hashlib.sha384(data).digest())
            self.assertEqual(crypto.sha512(data), hashlib.sha512(data).digest())

    def test_known_digests(self):
        self.assertEqual(crypto.to_hex(crypto.md5(b'abc')), '900150983cd24fb0d6963f7d28e17f72')
        self.assertEqual(crypto.to_hex(crypto.sha256(b'abc')),
                         'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')


class Rc4Test(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(crypto.rc4(b'Key', b'Plaintext').hex(), 'bbf316e8d940af0ad3')
        self.assertEqual(crypto.rc4(b'Wiki', b'pedia').hex(), '1021bf0420')
        self.assertEqual(crypto.rc4(b'Secret', b'Attack at dawn').hex(), '45a01f645fc35b383552544b9bf5')

    def test_round_trip(self):
        data = os.urandom(300)
        self.assertEqual(crypto.rc4(b'k3y', crypto.rc4(b'k3y', data)), data)


PLAIN = bytes.fromhex('00112233445566778899aabbccddeeff')
VECTORS = [
    (bytes(range(16)), '69c4e0d86a7b0430d8cdb78070b4c55a'),
    (bytes(range(24)), 'dda97ca4864cdfe06eaf70a0ec0d7191'),
    (bytes(range(32)), '8ea2b7ca516745bfeafc49904b496089'),
]


class AesTest(unittest.TestCase):
    def test_fips_197_blocks(self):
        for key, want in VECTORS:
            with self.subTest(bits=len(key) * 8):
                self.assertEqual(crypto.aes_encrypt_block(key, PLAIN).hex(), want)
                self.assertEqual(crypto.aes_decrypt_block(key, bytes.fromhex(want)), PLAIN)
                self.assertEqual(crypto.aes_encrypt_cbc_nopad(key, bytes(16), PLAIN).hex(), want)

    def test_sp800_38a_cbc(self):
        key = bytes.fromhex('2b7e151628aed2a6abf7158809cf4f3c')
        iv = bytes.fromhex('000102030405060708090a0b0c0d0e0f')
        plain = bytes.fromhex('6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51')
        cipher = bytes.fromhex('7649abac8119b246cee98e9b12e9197d5086cb9b507219ee95db113a917678b2')
        self.assertEqual(crypto.aes_encrypt_cbc_nopad(key, iv, plain), cipher)
        self.assertEqual(crypto.aes_decrypt(key, cipher, iv, True), plain)
        self.assertEqual(crypto.aes_decrypt(key, iv + cipher, None, True), plain)

    def test_padding_is_removed_when_well_formed(self):
        key = os.urandom(16)
        iv = os.urandom(16)
        msg = b'twelve bytes'
        padded = msg + bytes([4]) * 4
        stored = iv + crypto.aes_encrypt_cbc_nopad(key, iv, padded)
        self.assertEqual(crypto.aes_decrypt(key, stored), msg)
        bad = b'x' * 15 + b'\x09'
        stored = iv + crypto.aes_encrypt_cbc_nopad(key, iv, bad)
        self.assertEqual(crypto.aes_decrypt(key, stored), bad)

    def test_short_data_gives_nothing(self):
        self.assertEqual(crypto.aes_decrypt(bytes(16), bytes(20)), b'')


class PasswordHashTest(unittest.TestCase):
    def test_revision_5_is_one_sha256(self):
        self.assertEqual(hash_r6(b'pw', b'saltsalt', b'', 5), hashlib.sha256(b'pwsaltsalt').digest())

    def test_revision_6_opens_the_locked_sample(self):
        with open(sample('northgate-saver-2026'), 'rb') as fh:
            data = fh.read()
        doc = PdfDoc(data, 'fudge')
        self.assertEqual(doc.locked, {'R': 6, 'method': 'aes256', 'needed': True})
        self.assertEqual(len(doc.crypt['key']), 32)


if __name__ == '__main__':
    unittest.main()
