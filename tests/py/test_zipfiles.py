"""pencilled.zipfiles: reading and writing zips, and the inflate fallback."""

import io
import unittest
import zipfile
import zlib

from pencilled import zipfiles
from pencilled.jscompat import JSError
from tests.py.support import sample_bytes


class ZipTest(unittest.TestCase):
    def test_store_only_writer_is_stable_and_readable(self):
        files = [{'name': 'a.txt', 'data': 'h\u00e9llo'}, {'name': 'dir/b.bin', 'data': bytes(range(10))}]
        data = zipfiles.write_zip(files)
        self.assertEqual(data, zipfiles.write_zip(files))
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(z.read('a.txt').decode('utf-8'), 'h\u00e9llo')
        self.assertEqual(z.getinfo('a.txt').date_time, (2027, 1, 1, 12, 0, 0))
        self.assertEqual(z.testzip(), None)
        other = zipfiles.write_zip(files, {'y': 2030, 'm': 6, 'd': 15, 'h': 9, 'mi': 30})
        self.assertEqual(zipfile.ZipFile(io.BytesIO(other)).getinfo('a.txt').date_time, (2030, 6, 15, 9, 30, 0))

    def test_reading_back_and_deflated_entries(self):
        entries = zipfiles.read_zip(sample_bytes('rota-w-c-4-jan-2027.xlsx'))
        names = [e['name'] for e in entries]
        self.assertIn('xl/workbook.xml', names)
        wb = zipfiles.zip_entry(entries, 'XL/WORKBOOK.XML')
        self.assertIn(b'<workbook', wb['bytes']())
        self.assertTrue(zipfiles.is_zip(sample_bytes('awkward/timetable-grid.ods')))
        self.assertFalse(zipfiles.is_zip(b'PK\x07\x08..'))

    def test_junk_in_front_still_opens(self):
        # a self-extractor: the archive is appended to other data, with its offsets counted from the file's start
        buf = io.BytesIO(b'#!self-extractor\n')
        buf.seek(0, 2)
        with zipfile.ZipFile(buf, 'a') as z:
            z.writestr('x.csv', 'a,b')
        entries = zipfiles.read_zip(buf.getvalue())
        self.assertEqual([e['name'] for e in entries], ['x.csv'])
        self.assertEqual(entries[0]['bytes'](), b'a,b')
        # junk glued on without fixing the offsets is damaged, as the app says
        with self.assertRaisesRegex(JSError, 'damaged'):
            zipfiles.read_zip(b'junk' + zipfiles.write_zip([{'name': 'x.csv', 'data': 'a,b'}]))

    def test_errors_say_what_is_wrong(self):
        with self.assertRaisesRegex(JSError, 'cut short'):
            zipfiles.read_zip(b'PK\x03\x04nothing more')

    def test_ported_inflate_agrees_with_zlib(self):
        text = ('The quick brown fox jumps over the lazy dog. ' * 50 + ''.join(chr(i) for i in range(32, 127)) * 3).encode()
        for level in (0, 1, 6, 9):
            c = zlib.compressobj(level, zlib.DEFLATED, -15)
            raw = c.compress(text) + c.flush()
            self.assertEqual(zipfiles._inflate_port(raw), text)
            self.assertEqual(zipfiles.inflate_raw(raw), text)

    def test_damaged_data_gives_the_apps_message(self):
        c = zlib.compressobj(6, zlib.DEFLATED, -15)
        raw = c.compress(b'hello hello hello hello') + c.flush()
        with self.assertRaisesRegex(JSError, 'ends too soon'):
            zipfiles.inflate_raw(raw[:3])
        with self.assertRaisesRegex(JSError, 'Damaged'):
            zipfiles.inflate_raw(b'\x07')  # block type 3 does not exist

    def test_crc(self):
        self.assertEqual(zipfiles.crc32(b'hello'), 907060870)


if __name__ == '__main__':
    unittest.main()
