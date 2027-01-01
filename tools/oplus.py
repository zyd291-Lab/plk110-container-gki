#!/usr/bin/env python3
"""Verify pinned OPlus exports. Optional device checks are strictly offline."""
import argparse
from collections import defaultdict
from pathlib import Path
import hashlib

PIN = '00adc1312e38b2e51f3237bc92eafe9effbb2e53b27acf3c89474d80696df62c'
FOCUS = ('oplus_bsp_sched_assist', 'oplus_bsp_frame_boost', 'oplus_bsp_game_opt',
         'oplus_bsp_midas', 'oplus_bsp_sched_ext', 'oplus_binder_strategy')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('symvers', type=Path)
    parser.add_argument('--device', type=Path, help='local modabi.py TSV; never send to CI')
    args = parser.parse_args()
    data = args.manifest.read_bytes()
    if hashlib.sha256(data).hexdigest() != PIN:
        parser.error('Unexpected OPlus manifest; review source pin first')
    required = {line.strip() for line in data.decode().splitlines()[1:] if line.strip()}
    built = {}
    for row in args.symvers.read_text().splitlines():
        crc, name, provider, *_ = row.split()
        if provider == 'vmlinux':
            built[name] = int(crc, 16)
    absent = sorted((required | {'module_layout'}) - built.keys())
    print(f'OPlus manifest: {len(required & built.keys())}/{len(required)} vmlinux exports (names only)')
    if absent:
        print('Missing:', ', '.join(absent))
        return 2
    if not args.device:
        return 0
    samples = defaultdict(set)
    for row in args.device.read_text().splitlines():
        crc, name, path = row.split('\t')
        if Path(path).name.startswith('oplus_'):
            samples[path].add((name, int(crc, 16)))
    if not samples:
        parser.error('No oplus_ modules in input')
    bad, other, unknown = set(), set(), set()
    missing = set(FOCUS)
    for path, pairs in sorted(samples.items()):
        module = Path(path).stem
        conflicts = {s for s, crc in pairs if s in built and built[s] != crc}
        unresolved = {s for s, crc in pairs if s not in built}
        unknown.update(unresolved)
        if conflicts:
            bad.add(path)
        if conflicts - {'module_layout'}:
            other.add(path)
        if module in FOCUS:
            missing.discard(module)
            print(f'{module}: CRC conflicts={len(conflicts)}, unresolved={len(unresolved)}')
    print(f'OPlus modules sampled={len(samples)}, conflicts={len(bad)}, conflicts beyond module_layout={len(other)}')
    print('Unresolved names (may be module exports):', len(unknown))
    if missing:
        print('Not sampled:', ', '.join(sorted(missing)))
    print('Not a boot safety test.')
    return 2 if bad else (3 if missing or unknown else 0)


if __name__ == '__main__':
    raise SystemExit(main())
