"""Stage just the public GKI libarc4 module for the signature-enforcing guest."""
import hashlib
import io
from pathlib import Path
import sys
import tarfile

from tools.gki_cert import fetch
from vm.source import require


if __name__ == '__main__':
    raw = fetch('system_dlkm_staging_archive.tar.gz')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
        # The archive includes both flattened and hierarchical layouts. Use
        # the exact flattened Android system_dlkm path, never a basename match.
        path = Path('flatten/lib/modules/libarc4.ko')
        module, = [m for m in archive if m.isfile() and Path(m.name) == path]
        require(0 < module.size < 512 * 1024, 'module size')
        data = archive.extractfile(module).read()
    require(data.endswith(b'~Module signature appended~\n'), 'missing module signature')
    require(hashlib.sha256(data).hexdigest() == '3c581d00c56b881e67a2fd831b2382ac8ea869eb5bb819dee8d211dc0dad264c',
            'unexpected Google module')
    print('Google GKI libarc4.ko SHA256', hashlib.sha256(data).hexdigest())
    Path(sys.argv[1]).write_bytes(data)
