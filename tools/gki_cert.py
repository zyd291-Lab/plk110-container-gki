"""Identify the public module certificate in Google's pinned ARM64 GKI."""
import gzip
import hashlib
from pathlib import Path
import subprocess

from tools.frame_policy import certificate
from vm.source import require

BASE = 'https://ci.android.com/builds/submitted/16372235/kernel_aarch64/latest/raw/'
RELEASE = b'6.12.69-android16-6-g5fd39602326e-ab16372235-4k'


def fetch(name):
    return subprocess.check_output(['curl', '--proto', '=https', '--proto-redir', '=https',
                                    '-fsSL', '--retry', '3', '--max-time', '90',
                                    '--max-filesize', '24000000', BASE + name], timeout=300)


if __name__ == '__main__':
    raw = fetch('Image.gz')
    image = gzip.decompress(raw)
    require(image[56:60] == b'ARM\x64' and image[24] & 6 == 2, 'not ARM64 4K')
    require(b'Linux version ' + RELEASE + b' ' in image, 'wrong GKI release')
    der = certificate(image)
    out = Path('public-gki')
    out.mkdir()
    (out / 'gki.der').write_bytes(der)
    for name, data in [('Image.gz', raw), ('Image', image), ('gki.der', der)]:
        print(name, hashlib.sha256(data).hexdigest(), flush=True)
    subprocess.run(['openssl', 'x509', '-inform', 'DER', '-noout', '-serial', '-subject'],
                   input=der, check=True)
