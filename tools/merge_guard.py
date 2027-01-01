#!/usr/bin/env python3
"""Fail on CT10 deviations from the public controls, not a device/boot test."""
import argparse
import hashlib
import json
from pathlib import Path

if __package__:
    from .binder_matrix import load
    from .bridge_layout import read
else:
    from binder_matrix import load
    from bridge_layout import read

# Public CI 53144938433, canonicalized vmlinux exports and same-build imports.
CONTROLS = {
    'ct0': ('eb43c8e473d8f437f0238804b7ef49158b798912beb72b85407a95f1d2511dfb',
            '68121cb9aa83210ededc3648693478c144c39483289c207a6e4b577a34f3c284'),
    'ct7i': ('daebc1e52546f527091142b9d082b6f272d5cf9bf50e0166e0eef0770093d297',
             '71862f1c1b4cd999a95f384e17a93f430e1090c71e9185470f81d7776c9d5039'),
}
# Public CI 53145132410 CT9BP: six direct layouts + extension IDs in prefix mode.
BRIDGE = '0f37f975eaae14ff956a743c70ca7b4cda45fabb91452489bd11fe56bf3b384b'
BASE = {'ct10b': 'ct0', 'ct10i': 'ct7i', 'ct10ip': 'ct7i'}


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(raw).hexdigest()


def compare(profile, exports, imports, bridge):
    exp, imp = CONTROLS[BASE[profile]]
    return {'exports': digest(exports) == exp, 'binder': digest(imports) == imp,
            'bridge': digest(bridge) == BRIDGE}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('image', type=Path)
    args = parser.parse_args()
    _, imports, exports = load(args.report)
    profile = (args.report / 'profile.txt').read_text().strip()
    bridge = read(args.image, prefix=True)
    result = compare(profile, exports, imports, bridge)
    print(f'{profile}: {len(exports)} exports and {len(imports)} Binder imports vs {BASE[profile]}')
    print('Bridge layout vs CT9BP (not stock), not a runtime check')
    for key, ok in result.items():
        print(key, 'equal' if ok else 'DIFFERENT')
    if not all(result.values()):
        raise SystemExit('Unexpected change; compare the full diagnostic artifacts')


if __name__ == '__main__':
    main()
