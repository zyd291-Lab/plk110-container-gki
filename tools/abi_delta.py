#!/usr/bin/env python3
"""Compare a combined build to controls. Output counts only, never module paths."""
import argparse
from collections import defaultdict
import hashlib
from pathlib import Path


def read_exports(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        crc, name, owner, kind, *namespace = line.split()
        if owner != 'vmlinux':
            continue
        if name in result:
            raise ValueError('duplicate vmlinux export')
        result[name] = (int(crc, 16), kind, tuple(namespace))
    if 'module_layout' not in result:
        raise ValueError('missing module_layout')
    return result


def build(directory):
    sums = {}
    for line in (directory / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        if name in sums:
            raise ValueError('duplicate checksum entry')
        sums[name] = digest
    for name in ('Image', 'source.txt', 'kernel.config', 'vmlinux.symvers'):
        h = hashlib.sha256()
        with (directory / name).open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
        if sums.get(name) != h.hexdigest():
            raise ValueError(f'missing or incorrect checksum: {name}')
    source = (directory / 'source.txt').read_text().splitlines()
    if len(source) < 3 or not all(source[1:3]):
        raise ValueError('missing source commit/tree')
    return source[1:3], read_exports(directory / 'vmlinux.symvers')


def inputs(path):
    pairs = set()
    for line in path.read_text().splitlines():
        crc, symbol, _ = line.split('\t')
        pairs.add((symbol, int(crc, 16)))
    if not pairs:
        raise ValueError('empty symbol sample')
    return pairs


def classify(exports, imports, providers):
    groups = defaultdict(set)
    for name, expected in imports:
        if name in exports:
            key = 'match' if exports[name][0] == expected else 'mismatch'
        else:
            candidates = providers.get(name, set())
            if not candidates:
                key = 'unknown'
            elif len(candidates) > 1:
                key = 'ambiguous'
            else:
                key = 'candidate' if expected in candidates else 'module_mismatch'
        groups[key].add((name, expected))
    return groups


def compare(target, control, bad, prior):
    shared = target.keys() & control.keys()
    both = bad & prior
    return dict(added=len(target.keys() - control.keys()),
                removed=len(control.keys() - target.keys()),
                changed_crc=sum(target[n][0] != control[n][0] for n in shared),
                changed_kind_or_ns=sum(target[n][1:] != control[n][1:] for n in shared),
                target_only=len(bad - prior), control_only=len(prior - bad),
                shared_mismatch=len(both),
                shared_different_crc=sum(target[n][0] != control[n][0] for n, _ in both))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('imports', type=Path)
    parser.add_argument('providers', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('controls', nargs='+', type=Path)
    args = parser.parse_args()
    imports = inputs(args.imports)
    providers = defaultdict(set)
    for name, crc in inputs(args.providers):
        providers[name].add(crc)
    src, target = build(args.target)
    groups = classify(target, imports, providers)
    bad = groups['mismatch']
    print('target', {k: len(groups[k]) for k in ('match', 'mismatch', 'candidate',
                                                 'module_mismatch', 'ambiguous', 'unknown')})
    union, reproduced = set(), set()
    for index, path in enumerate(args.controls, 1):
        base, control = build(path)
        if src != base:
            raise ValueError('different source commit or tree')
        other = classify(control, imports, providers)
        prior = other['mismatch']
        report = compare(target, control, bad, prior)
        for k in ('candidate', 'unknown', 'ambiguous', 'module_mismatch'):
            report[k + '_symmetric_difference'] = len(groups[k] ^ other[k])
        print('control', index, report)
        union.update(prior)
        reproduced.update((n, c) for n, c in bad & prior if target[n][0] == control[n][0])
    print('kernel mismatch union', dict(target_only=len(bad - union),
                                       controls_only=len(union - bad),
                                       common=len(bad & union),
                                       target_crc_not_reproduced=len(bad - reproduced)))
    print('Diagnostic only: no signature, load order or boot validation.')


if __name__ == '__main__':
    main()
