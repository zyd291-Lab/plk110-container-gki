import hashlib
import io
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from vm.source import BUILDS, IMAGES, unpack


class ImagePin(unittest.TestCase):
    def test_all_builds_pinned(self):
        self.assertEqual(BUILDS.keys(), IMAGES.keys())
        self.assertEqual(len(set(IMAGES.values())), len(IMAGES))
        for digest in IMAGES.values():
            self.assertRegex(digest, r'^[0-9a-f]{64}$')

    def test_self_consistent_archive_cannot_replace_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'source.zip'
            target = Path(tmp) / 'Image'
            image = bytearray(64)
            image[56:60] = b'ARM\x64'
            image[24] = 2
            files = {'Image': image, 'profile.txt': b'ct11svc',
                     'release.txt': b'6.12.69-android16-6-plk110-ct11svc-4k',
                     'source.txt': b'community\n5fd39602326ec050bf53ae07528e1fe1ecefb531\n',
                     'toolchain.txt': b'RUSTC_FORCE_RUSTC_VERSION=rustc-android\n'}
            with zipfile.ZipFile(archive, 'w') as z:
                for name, data in files.items():
                    z.writestr(name, data)
                z.writestr('SHA256SUMS', ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n'
                                                for n, b in files.items()))
            digest = 'sha256:' + hashlib.sha256(archive.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'unexpected Image hash'):
                unpack(archive, digest, 'ct11svc', target)
            self.assertFalse(target.exists())
            with patch.dict(IMAGES, ct11svc=hashlib.sha256(image).hexdigest()), redirect_stdout(io.StringIO()):
                unpack(archive, digest, 'ct11svc', target)
            self.assertEqual(target.read_bytes(), image)
