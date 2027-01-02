"""Identify the public module certificate in Google's pinned ARM64 GKI."""
import gzip
import hashlib
from pathlib import Path
import subprocess

from tools.frame_policy import certificate
from vm.source import require

BASE = 'https://ci.android.com/builds/submitted/16372235/kernel_aarch64/latest/raw/'
CERT_SHA256 = '0c388b8140683034bd75c61dde1e0a7499a27c5cc08d4304ece0dd6ecbaf0f4d'
RELEASE = b'6.12.69-android16-6-g5fd39602326e-ab16372235-4k'


def fetch(name):
    return subprocess.check_output(['curl', '--proto', '=https', '--proto-redir', '=https',
                                    '-fsSL', '--retry', '3', '--max-time', '90',
                                    '--max-filesize', '24000000', BASE + name], timeout=300)


if __name__ == '__main__':
    raw = fetch('Image.gz')
    require(hashlib.sha256(raw).hexdigest() ==
            '51fb8767cd0bfc0d60faf711ba9d89e9679683e6c321280e72fab2f082a7e74c', 'GKI archive changed')
    image = gzip.decompress(raw)
    require(image[56:60] == b'ARM\x64' and image[24] & 6 == 2, 'not ARM64 4K')
    require(b'Linux version ' + RELEASE + b' ' in image, 'wrong GKI release')
    der = certificate(image)
    require(hashlib.sha256(der).hexdigest() == CERT_SHA256, 'GKI certificate changed')
    out = Path('public-gki')
    out.mkdir()
    (out / 'gki.der').write_bytes(der)
    for name, data in [('Image.gz', raw), ('Image', image), ('gki.der', der)]:
        print(name, hashlib.sha256(data).hexdigest(), flush=True)
    subprocess.run(['openssl', 'x509', '-inform', 'DER', '-noout', '-serial', '-subject'],
                   input=der, check=True)
