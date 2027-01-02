#!/usr/bin/env python3
"""Diagnose exact Rust Binder differences between two verified CI reports."""
import argparse
from collections import Counter
from pathlib import Path
import re

if __package__:
    from .binder_matrix import load, states
else:
    from binder_matrix import load, states


def compare(before, after):
    if before[0] != after[0]:
        raise ValueError('source revision or tree changed')
    old, new = before[2], after[2]
    missing = sorted(old.keys() - new.keys())
    added = sorted(new.keys() - old.keys())
    changed = sorted(n for n in old.keys() & new.keys() if old[n][0] != new[n][0])
    attrs = sorted(n for n in old.keys() & new.keys() if old[n][1:] != new[n][1:])
    return missing, added, changed, attrs


def signature(name):
    # The disambiguator is significant for loading. Only group related names
    # in the diagnostic output, never in an export lookup or CRC comparison.
    match = re.fullmatch(r'_RNvX(s[0-9a-zA-Z]+_)(NtC[0-9a-zA-Z_]+bindings_raw[0-9a-zA-Z_]+7rb_(?:node|root)[0-9a-zA-Z_]+7Default7default)', name)
    return match.groups() if match else None


def report(before, after):
    removed, added, changed, attrs = compare(before, after)
    print('exports removed, added, CRC changed, attributes changed:',
          len(removed), len(added), len(changed), len(attrs))
    for name in removed:
        print('removed', name)
        key = signature(name)
        if key:
            for candidate in added:
                other = signature(candidate)
                if other and key[1] == other[1]:
                    print('  related disambiguator', key[0], '->', other[0],
                          'same CRC:', before[2][name][0] == after[2][candidate][0])
    for name in added:
        print('added', name)
    for name in changed:
        print('changed', name, f'{before[2][name][0]:#010x}', f'{after[2][name][0]:#010x}')
    for name in attrs:
        print('attributes', name)
    for a, b in [(before, after), (after, before)]:
        counts = Counter(states(a[1], b[2]).values())
        print('cross Binder match, missing, conflict:', counts['match'], counts['missing'], counts['conflict'])
    return 2 if removed or added or changed or attrs or before[1] != after[1] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control', type=Path)
    parser.add_argument('experiment', type=Path)
    args = parser.parse_args()
    a, b = load(args.control), load(args.experiment)
    if (args.control / 'toolchain.txt').read_bytes() != (args.experiment / 'toolchain.txt').read_bytes():
        raise ValueError('toolchain changed')
    return report(a, b)


if __name__ == '__main__':
    raise SystemExit(main())
