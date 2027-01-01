#!/usr/bin/env python3
"""Cross-check Binder import sets against exact names in multiple kernel builds."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re

if __package__:
    from .abi_delta import read_exports
    from .binder_versions import inspect
else:
    from abi_delta import read_exports
    from binder_versions import inspect


FILES = set('binder-imports.txt binder-result.txt profile.txt source.txt toolchain.txt '
            'release.txt vmlinux.symvers kernel.config'.split())


def imports(path):
    result = {}
    owners = set()
    for line in Path(path).read_text().splitlines():
        crc, name, module = line.split('\t')
        if Path(module).name != 'rust_binder.ko':
            continue
        owners.add(module)
        if name in result or not name or not re.fullmatch(r'0x[0-9a-fA-F]{8}', crc):
            raise ValueError('duplicate or invalid Binder import')
        result[name] = int(crc, 16)
    if len(owners) != 1:
        raise ValueError('expected a single Binder sample')
    return result


def load(directory):
    sums = {}
    for row in (directory / 'SHA256SUMS').read_text().splitlines():
        digest, name = row.split('  ', 1)
        if name in sums or name not in FILES:
            raise ValueError('unexpected or duplicate checksum entry')
        sums[name] = digest
    if sums.keys() != FILES:
        raise ValueError('incomplete Binder checksums')
    for name, digest in sums.items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError('incorrect Binder checksum')
    src = (directory / 'source.txt').read_text().splitlines()[1:3]
    if len(src) != 2 or not all(re.fullmatch('[a-f0-9]{40}', s) for s in src):
        raise ValueError('missing source commit/tree')
    own = imports(directory / 'binder-imports.txt')
    exports = read_exports(directory / 'vmlinux.symvers')
    if any(inspect(own, exports)):
        raise ValueError('same-build Binder mismatch')
    return src, own, exports


def states(records, exports):
    missing, changed = map(set, inspect(records, exports))
    return {n: 'missing' if n in missing else 'conflict' if n in changed else 'match'
            for n in records}


def transitions(records, before, after):
    a, b = states(records, before), states(records, after)
    return Counter((a[n], b[n]) for n in records)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('samples', type=Path, help='local import TSV, never upload')
    ap.add_argument('dirs', type=Path, nargs='+', help='binder-report directories, control first')
    args = ap.parse_args()
    sample = imports(args.samples)
    builds = [load(d) for d in args.dirs]
    if any(src != builds[0][0] for src, _, _ in builds):
        raise ValueError('source commit/tree changed')
    rows = [sample] + [own for _, own, _ in builds]
    print('index 0 = local Binder; builds 1..N in argument order')
    print('module kernel total match missing conflict')
    for i, records in enumerate(rows):
        for j, (_, _, exports) in enumerate(builds, 1):
            counts = Counter(states(records, exports).values())
            print(i, j, len(records), counts['match'], counts['missing'], counts['conflict'])
    for j, (_, _, exports) in enumerate(builds[1:], 2):
        delta = transitions(sample, builds[0][2], exports)
        print('local 1 ->', j, ' '.join(f'{a}->{b}={n}' for (a, b), n in sorted(delta.items())))
    print('Diagnostic only. Equal CRCs do not verify signatures, runtime semantics or loading.')


if __name__ == '__main__':
    main()
