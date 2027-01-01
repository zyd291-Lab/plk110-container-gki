#!/usr/bin/env python3
"""Local only: compare ARM64 module CRC imports with vmlinux and module exports."""
from collections import defaultdict
from pathlib import Path
import struct
import sys
import tarfile


def exports(data):
    if data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<HH', data, 16) != (1, 183):
        raise ValueError('expected relocatable ARM64 ELF')
    base, = struct.unpack_from('<Q', data, 40)
    size, count, names = struct.unpack_from('<HHH', data, 58)
    if size != 64 or base + count * size > len(data):
        raise ValueError('bad section table')
    headers = list(struct.iter_unpack('<IIQQQQIIQQ', data[base:base+count*size]))

    def part(idx):
        pos, length = headers[idx][4:6]
        if pos + length > len(data):
            raise ValueError('truncated section')
        return data[pos:pos+length]

    def string(table, pos):
        return table[pos:table.index(b'\0', pos)]

    strings = part(names)
    tables = {idx: part(idx) for idx, hdr in enumerate(headers)
              if string(strings, hdr[0]) in (b'__kcrctab', b'__kcrctab_gpl')}
    for index, hdr in enumerate(headers):
        if hdr[1] != 2:
            continue
        strings = part(hdr[6])
        for offset, _, _, section, addr, _ in struct.iter_unpack('<IBBHQQ', part(index)):
            if section not in tables:
                continue
            name = string(strings, offset)
            if name.startswith(b'__crc_'):
                crc, = struct.unpack_from('<I', tables[section], addr)
                yield name[6:].decode('ascii'), crc


def collect():
    with tarfile.open(mode='r|', fileobj=sys.stdin.buffer) as tar:
        for item in tar:
            if item.isfile() and item.name.endswith('.ko'):
                for name, crc in exports(tar.extractfile(item).read()):
                    print(f'{crc:#010x}', name, item.name, sep='\t')


def read(path):
    for line in Path(path).read_text().splitlines():
        crc, name, module = line.split('\t')
        yield name, int(crc, 16), module


def compare(imports, providers, symvers):
    kernel = {s[1]: int(s[0], 16) for s in map(str.split, Path(symvers).read_text().splitlines())
              if s[2] == 'vmlinux'}
    if 'module_layout' not in kernel:
        raise ValueError('missing module_layout')
    other = defaultdict(set)
    for name, crc, _ in read(providers):
        other[name].add(crc)
    rows = list(read(imports))
    if not rows or not other:
        raise ValueError('missing imports or providers')
    results = defaultdict(set)
    bad = set()
    for name, crc, path in rows:
        if name in kernel:
            result = 'kernel_match' if kernel[name] == crc else 'kernel_conflict'
        elif not other[name]:
            result = 'unresolved'
        elif len(other[name]) > 1:
            result = 'ambiguous'
        else:
            result = 'module_candidate' if crc in other[name] else 'module_conflict'
        results[result].add((name, crc))
        if result.endswith('_conflict'):
            bad.add(Path(path).name)
    for key in ('kernel_match', 'kernel_conflict', 'module_candidate', 'module_conflict', 'ambiguous', 'unresolved'):
        print(key, len(results[key]))
    print('distinct filenames with conflicts:', len(bad))
    print('Module candidates are static matches only; no load order or signature validation.')
    return 2 if bad else (3 if results['ambiguous'] or results['unresolved'] else 0)


if __name__ == '__main__':
    if sys.argv[1:] == ['collect']:
        collect()
    elif len(sys.argv) == 5 and sys.argv[1] == 'check':
        sys.exit(compare(*sys.argv[2:]))
    else:
        sys.exit('providers.py collect < modules.tar OR providers.py check imports.tsv exports.tsv vmlinux.symvers')
