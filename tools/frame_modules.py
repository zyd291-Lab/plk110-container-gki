"""Local CT11GKI preflight for mounted DLKM partitions; never loads modules or reads keyrings."""
import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from tools.binder_matrix import load
from tools.gki_cert import CERT_SHA256
from tools.module_graph import live_snapshot
from tools.providers import read
from vm.source import require

MAGIC = b'~Module signature appended~\n'


def trailer(f):
    length = f.seek(0, 2)
    if length < 40:
        raise ValueError('truncated module')
    f.seek(-40, 2)
    tail = f.read(40)
    if not tail.endswith(MAGIC):
        return None
    n = int.from_bytes(tail[8:12], 'big')
    if tail[:8] != b'\0\0\x02\0\0\0\0\0' or not 0 < n < length - 40 or n > 65536:
        raise ValueError('unexpected kernel signature format')
    f.seek(-40 - n, 2)
    return f.read(n)


def build_note(f):
    # Read only the ELF section table and the small GNU build ID note.
    f.seek(0)
    hdr = f.read(64)
    if hdr[:6] != b'\x7fELF\x02\x01' or hdr[18:20] != b'\xb7\0':
        raise ValueError('not an ARM64 ELF')
    offset, = struct.unpack_from('<Q', hdr, 40)
    size, count = struct.unpack_from('<HH', hdr, 58)
    if size != 64 or not 0 < count <= 8192:
        raise ValueError('unexpected ELF section table')
    f.seek(offset)
    for _, kind, _, _, at, n, *_ in struct.iter_unpack('<IIQQQQIIQQ', f.read(size * count)):
        if kind == 7 and 16 <= n <= 256:
            f.seek(at)
            note = f.read(n)
            if note[:4] == b'\x04\0\0\0' and note[8:16] == b'\x03\0\0\0GNU\0':
                return note
    return None


def modname(p):
    return Path(p).stem.replace('-', '_')


def load_policy(folder, report, image_digest):
    # Require independent Image identity plus the matching build's Binder report.
    names = {'gki.der', 'allowed.txt', 'protected.txt', 'Image.sha256',
             'kernel.config.sha256', 'vmlinux.symvers.sha256'}
    for row in (folder/'SHA256SUMS').read_text().splitlines():
        digest, name = row.split('  ')
        require(name in names and hashlib.sha256((folder/name).read_bytes()).hexdigest() == digest,
                'bad policy: ' + name)
        names.remove(name)
    require(not names and (folder/'Image.sha256').read_text().strip() == image_digest, 'wrong policy')
    require(hashlib.sha256((folder/'gki.der').read_bytes()).hexdigest() == CERT_SHA256, 'wrong cert')
    _, _, kernel = load(report)
    require((report/'profile.txt').read_text().strip() in ('ct11gki', 'ct11oki'), 'wrong profile')
    for name in ('vmlinux.symvers', 'kernel.config'):
        require(hashlib.sha256((report/name).read_bytes()).hexdigest() ==
                (folder/(name + '.sha256')).read_text().strip(), 'mixed reports')
    allowed = set((folder/'allowed.txt').read_text().splitlines())
    protected = set((folder/'protected.txt').read_text().splitlines())
    require('module_layout' in allowed and 'arc4_setkey' in protected, 'incomplete modpost lists')
    return kernel, allowed, protected


def verify(f, signature, cert):
    # Detached CMS. Give OpenSSL exactly the payload before signature + trailer.
    end = f.tell() - len(signature)
    require(0 < end <= 32 * 1024 * 1024, 'unexpected signed module size')
    f.seek(0)
    sigfile = cert.with_suffix('.sig')
    sigfile.write_bytes(signature)
    result = subprocess.run(['openssl', 'cms', '-verify', '-binary', '-inform', 'DER',
                             '-in', sigfile, '-content', '/dev/stdin', '-nointern',
                             '-certfile', cert, '-CAfile', cert, '-no-CApath', '-no-CAstore',
                             '-purpose', 'any', '-out', '/dev/null'],
                            input=f.read(end), capture_output=True, timeout=4)
    if result.returncode:
        raise ValueError('GKI CMS verification failed: ' + result.stderr.decode()[:250])


def mounted(active, cert):
    records = {}
    for part in ('system_dlkm', 'vendor_dlkm'):
        counts = Counter()
        folder = Path('/')/part/'lib/modules'
        for path in sorted(folder.glob('*.ko')):
            name = modname(path)
            with path.open('rb') as f:
                sig = trailer(f)
                if sig is not None:
                    verify(f, sig, cert)
                    counts['verified'] += 1
                else:
                    require(part != 'system_dlkm', 'unsigned GKI module')
                    counts['unsigned'] += 1
                note = Path('/sys/module')/name/'notes/.note.gnu.build-id'
                live = name in active and note.is_file() and note.read_bytes() == build_note(f)
            counts['live_build_id'] += int(live)
            records[str(path).lstrip('/')] = (sig is not None, live)
        require(counts['verified'] + counts['unsigned'] > 0, 'missing ' + part)
        print(part, dict(counts))
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('policy', type=Path)
    ap.add_argument('binder_report', type=Path)
    ap.add_argument('inventory', type=Path)
    ap.add_argument('image_sha256')
    a = ap.parse_args()
    kernel, allowed, protected = load_policy(a.policy, a.binder_report, a.image_sha256)
    active, _ = live_snapshot(Path('/proc/modules').read_text().splitlines())
    with TemporaryDirectory(dir=a.policy.parent) as tmp:
        cert = Path(tmp)/'gki.pem'
        subprocess.run(['openssl', 'x509', '-inform', 'DER', '-in', a.policy/'gki.der',
                        '-out', cert], timeout=3, check=True)
        records = mounted(active, cert)
    needs, offers = defaultdict(set), defaultdict(set)
    for symbol, _, path in read(a.inventory/'full.tsv'):
        needs[path].add(symbol)
    for symbol, _, path in read(a.inventory/'providers.tsv'):
        offers[path].add(symbol)
    require(records.keys() <= needs.keys(), 'missing mounted module version inventory')
    seen = {modname(p) for p, (_, live) in records.items() if live}
    trusted_live = set(kernel)
    for path, (signed, live) in records.items():
        if signed and live:
            trusted_live.update(offers[path])
    # Apply the two MODULE_SIG_PROTECT checks by symbol, not by module name.
    # An import from another unsigned vendor module is not a kernel import.
    risks, covered = set(), set()
    for path, (signed, live) in records.items():
        if not live:
            continue
        restricted = (needs[path] & trusted_live) - allowed - {'module_layout'}
        if restricted or offers[path] & protected:
            (covered if signed else risks).add(modname(path))
    boot = {modname(p) for p in needs if p.startswith('vendor_boot/')}
    print('active', len(active), 'matched', len(seen), 'unmatched', len(active - seen),
          'boot_inventory_name_only', len((active - seen) & boot))
    print('live_requiring_trust_verified', len(covered), 'live_policy_risks', len(risks))
    print('Mounted live subset only; no proof of load order or hardware behavior.')
    return 2 if risks else 3 if active - seen else 0


if __name__ == '__main__':
    raise SystemExit(main())
