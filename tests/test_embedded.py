import struct
import unittest

from tools.embedded import MAGIC, summarize, retained


def record(key, kind, value, *words, count=0):
    return struct.pack('<' + 'I' * (3+len(words)), key, kind << 24 | count, value, *words)


def btf(*records):
    data = b''.join(records)
    strings = b'\0outer\0field\0'
    return MAGIC + struct.pack('<4I', 0, len(data), len(data), len(strings)) + data + strings


def nested(offset=0, length=2, shift=0):
    return btf(*([record(2, 1, 4, 32)] * shift), record(0, 1, 4, 32),
               record(0, 3, 0, 1+shift, 1+shift, length),
               record(0, 5, 8, 7, 2+shift, offset, count=1),
               record(1, 4, 8, 0, 3+shift, 0, count=1))


class EmbeddedTests(unittest.TestCase):
    def test_renumber(self):
        a = summarize(nested(), ['outer'])
        self.assertEqual(a['outer'][0], 8)
        self.assertEqual(a, summarize(nested(shift=1), ['outer']))

    def test_equal_size_nested_change(self):
        a = summarize(nested(), ['outer'])
        for blob in [nested(offset=8, length=1), nested(length=1)]:
            b = summarize(blob, ['outer'])
            self.assertEqual(a['outer'][1][0][:3], b['outer'][1][0][:3])
            self.assertNotEqual(a, b)

    def test_pointer_cycles_stop(self):
        data = btf(record(0, 2, 2), record(1, 4, 8, 7, 1, 0, count=1))
        self.assertIn('outer', summarize(data, ['outer']))

    def test_ambiguous_layout(self):
        self.assertEqual(summarize(btf(record(1, 4, 4), record(1, 4, 8)), ['outer']), {})

    def test_retained_is_not_size_equality(self):
        a = ['', 0, 0, 'a']
        b = ['', 8, 0, 'b']
        base = [2, [a, b]]
        self.assertTrue(retained(base, [8, [a, b, b]]))
        for bad in ([1, [a, b]], [2, [b, a]], [2, [a]], [2, [a, ['', 8, 0, 'c']]]):
            self.assertFalse(retained(base, bad))

    def test_bad_references(self):
        for ref in (0, 1, 2):
            with self.assertRaises(ValueError):
                summarize(btf(record(1, 4, 8, 7, ref, 0, count=1)), ['outer'])
