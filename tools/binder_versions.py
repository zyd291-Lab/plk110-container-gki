#!/usr/bin/env python3
"""Exact-name, same-build check. Only serialize versions from the CI-built module."""
import argparse
from pathlib import Path

if __package__:
    from .abi_delta import read_exports
    from .modabi import versioned
else:
    from abi_delta import read_exports
    from modabi import versioned


def inspect(imports, exports):
    if 'module_layout' not in imports or not any(n.startswith('_R') for n in imports):
        raise ValueError('expected module_layout and mangled Rust names')
    missing = sorted(imports.keys() - exports.keys())
    changed = sorted(k for k in imports.keys() & exports.keys() if imports[k] != exports[k][0])
    return missing, changed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('module', type=Path)
    ap.add_argument('symvers', type=Path)
    ap.add_argument('out', type=Path)
    args = ap.parse_args()
    records = versioned(args.module.read_bytes())
    imports = {name.decode('ascii'): crc for name, crc in records.items()}
    exports = read_exports(args.symvers)
    missing, changed = inspect(imports, exports)
    args.out.mkdir(exist_ok=True)
    (args.out / 'binder-imports.txt').write_text(''.join(
        f'{crc:#010x}\t{name}\trust_binder.ko\n' for name, crc in sorted(imports.items())))
    summary = (f'imports={len(imports)} rust={sum(n.startswith("_R") for n in imports)} '
               f'not_in_vmlinux={len(missing)} crc_conflicts={len(changed)}\n')
    report = summary + ''.join(f'{label}\t{name}\n' for label, rows in
                               [('not_in_vmlinux', missing), ('conflict', changed)] for name in rows)
    (args.out / 'binder-result.txt').write_text(report)
    print(summary, end='')
    if missing or changed:
        raise SystemExit('Same-build imports do not fully match vmlinux; inspect report')


if __name__ == '__main__':
    main()
