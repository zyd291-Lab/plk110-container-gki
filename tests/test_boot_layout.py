from io import BytesIO
from pathlib import Path
import struct
import unittest
from tools.boot_layout import inspect, backup


def sample(version=4):
    data = bytearray(4096*5)
    struct.pack_into('<8sIIII', data, 0, b'ANDROID!', 4000, 300, 0, 1584 if version == 4 else 1580)
    struct.pack_into('<I', data, 40, version)
    if version == 4:
        struct.pack_into('<I', data, 1580, 512)
    data[4096:4100] = b'\x02\x21\x4c\x18'
    return data


class Layout(unittest.TestCase):
    def test_distinguish_v3_v4(self):
        self.assertEqual(inspect(BytesIO(sample(3)))['aligned_payload_bytes'], 12288)
        self.assertEqual(inspect(BytesIO(sample()))['aligned_payload_bytes'], 16384)
        self.assertEqual(inspect(BytesIO(sample()))['encoding'], 'lz4-legacy')

    def test_footer_and_bounds(self):
        data = sample()
        data[16384:16388] = b'AVB0'
        struct.pack_into('>4sIIQQQ', data, len(data)-64, b'AVBf', 1, 0, 16384, 16384, 256)
        result = inspect(BytesIO(data))
        self.assertTrue(result['avb_footer'])
        self.assertFalse(result['signature_verified'])
        struct.pack_into('>Q', data, len(data)-64+20, len(data))
        with self.assertRaises(ValueError):
            inspect(BytesIO(data))

    def test_reject_wrong_backups(self):
        for a in [sample()[:8000], sample(2), bytearray(8192)]:
            with self.assertRaises(ValueError):
                inspect(BytesIO(a))
        a = sample()
        struct.pack_into('<I', a, 8, 0)
        with self.assertRaises(ValueError):
            inspect(BytesIO(a))
        with self.assertRaises(ValueError):
            backup(Path('.'))
