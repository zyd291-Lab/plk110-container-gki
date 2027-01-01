import struct
import unittest

from tools.modabi import Unversioned, decode_versions


class VersionTests(unittest.TestCase):
    def ext(self, names, crcs):
        return decode_versions({b'__version_ext_names': names,
                                b'__version_ext_crcs': crcs})

    def test_empty_is_not_a_crc_match(self):
        for names in (b'', b'\0', b'\0\0'):
            with self.assertRaises(Unversioned):
                self.ext(names, b'')
        for sections in ({}, {b'__versions': b''}):
            with self.assertRaises(Unversioned):
                decode_versions(sections)

    def test_bad_extended_table(self):
        for names, crcs in [(b'a\0b\0', bytes(4)), (b'a', bytes(4)),
                            (b'a\0a\0', bytes(8)), (b'\0', bytes(4)),
                            (b'a\0\0b\0', bytes(12))]:
            with self.assertRaises(ValueError) as e:
                self.ext(names, crcs)
            self.assertNotIsInstance(e.exception, Unversioned)

    def test_valid_extended_with_extra_null(self):
        self.assertEqual(self.ext(b'a\0b\0\0', struct.pack('<II', 2, 7)),
                         {b'a': 2, b'b': 7})

    def test_legacy(self):
        self.assertEqual(decode_versions({b'__versions': struct.pack('<Q56s', 3, b'x')}),
                         {b'x': 3})
