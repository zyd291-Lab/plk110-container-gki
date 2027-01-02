"""Publish exactly the modpost lists generated for CT11GKI plus the public GKI cert."""
import hashlib
from pathlib import Path
import re

from tools.gki_cert import CERT_SHA256
from vm.source import require


def symbols(build, table, prefix):
    text = (build / f'.vmlinux.{table}.c').read_text()
    count, = re.findall(rf'size_t {prefix}_count = (\d+);', text)
    names = re.findall(r'^\s*"([^"\n]+)",$', text, re.M)
    require(len(names) == int(count) > 0 and names == sorted(set(names)), table)
    print(table, count)
    return ('\n'.join(names) + '\n').encode()


if __name__ == '__main__':
    build = Path('work/common/out')
    image = Path('dist/Image').read_bytes()
    der = (build / 'certs/x509_certificate_list').read_bytes()
    require(hashlib.sha256(der).hexdigest() == CERT_SHA256 and der in image,
            'missing or unexpected extra trust anchor')
    protected = symbols(build, 'protected-exports', 'protected_symbol_exports')
    allowed = symbols(build, 'permitted-imports', 'permitted_symbol_imports')
    require(b'arc4_setkey' in protected.splitlines(), 'test module is not protected')
    out = Path('module-policy')
    out.mkdir()
    files = {'gki.der': der, 'protected.txt': protected, 'allowed.txt': allowed}
    for name in ('Image', 'vmlinux.symvers', 'kernel.config'):
        digest = hashlib.sha256((Path('dist') / name).read_bytes()).hexdigest()
        files[name + '.sha256'] = (digest + '\n').encode()
    for name, data in files.items():
        (out / name).write_bytes(data)
    (out / 'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n, b in files.items()))
