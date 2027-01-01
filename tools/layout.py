#!/usr/bin/env python3
"""Offline: compare named struct sizes and direct fields in ARM64 Image/raw BTF."""
import argparse
import struct
from pathlib import Path

MAGIC = bytes.fromhex('9feb010018000000')
VARIABLE = {4: 12, 5: 12, 6: 8, 13: 8, 15: 12, 19: 12}
FIXED = {1: 4, 3: 12, 14: 4, 17: 4}
WATCH = ('task_struct', 'module', 'cgroup', 'css_set', 'net', 'net_device',
         'sk_buff', 'sock', 'nsproxy', 'user_namespace', 'pid_namespace', 'cred')


def layouts(path):
    data = Path(path).read_bytes()
    start = data.find(MAGIC)
    if start < 0 or data.find(MAGIC, start + 1) >= 0:
        raise ValueError('expected one raw v1 BTF header')
    off, size, s_off, s_len = struct.unpack_from('<4I', data, start + 8)
    start += 24
    pos, strings = start + off, start + s_off
    end, stop = pos + size, strings + s_len
    if not (pos < end <= strings < stop <= len(data)) or data[strings] != 0:
        raise ValueError('invalid BTF bounds')

    def name(i):
        if i >= s_len:
            raise ValueError('BTF string outside table')
        return data[strings+i:data.index(b'\0', strings+i, stop)].decode('utf8')

    result, ambiguous = {}, set()
    while pos < end:
        idx, info, value = struct.unpack_from('<III', data, pos)
        kind, count = (info >> 24) & 31, info & 65535
        if not 1 <= kind <= 19:
            raise ValueError(f'unsupported BTF kind: {kind}')
        pos += 12
        next_pos = pos + FIXED.get(kind, 0) + VARIABLE.get(kind, 0) * count
        if next_pos > end:
            raise ValueError('truncated type')
        if kind == 4 and idx:
            label = name(idx)
            fields = []
            for member, _, bits in struct.iter_unpack('<III', data[pos:next_pos]):
                width = bits >> 24 if info >> 31 else 0
                fields.append((name(member), bits & 0xffffff if info >> 31 else bits, width))
            shape = value, tuple(fields)
            if label in result and result[label] != shape:
                ambiguous.add(label)
            result[label] = shape
        pos = next_pos
    return {k: v for k, v in result.items() if k not in ambiguous}


def report(ref, test):
    common = ref.keys() & test.keys()
    changed = sorted(k for k in common if ref[k] != test[k])
    missing = sorted(set(WATCH) - common)
    print('unique shared structs:', len(common), 'changed:', len(changed), 'unavailable watch:', missing)
    for key in changed:
        print(key, ref[key][0], '->', test[key][0], 'bytes')
    return 2 if set(WATCH) & set(changed) else (3 if missing else 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline')
    parser.add_argument('candidate')
    args = parser.parse_args()
    raise SystemExit(report(layouts(args.baseline), layouts(args.candidate)))
