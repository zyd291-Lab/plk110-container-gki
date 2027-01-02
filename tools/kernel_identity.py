"""Cross-check GNU build ID in Linux notes against a pinned guest report."""
from pathlib import Path
import struct
import re
import sys


def build_id(data):
    pos = 0
    found = []
    while pos < len(data):
        a, b, kind = struct.unpack_from('<III', data, pos)
        pos += 12
        start = pos + ((a + 3) & ~3)
        end = start + ((b + 3) & ~3)
        if end > len(data):
            raise ValueError('truncated notes')
        if kind == 3 and data[pos:pos+a] == b'GNU\0' and b in (16, 20, 32):
            found.append(data[start:start+b].hex())
        pos = end
    value, = found
    return value


if __name__ == '__main__':
    if len(sys.argv) == 3:
        log = Path(sys.argv[1]).read_text(errors='replace')
        raw, = re.findall(r'^PLKIMAGE_NOTES ([0-9a-f]+)$', log, re.M)
        notes = bytes.fromhex(raw)
        if notes not in Path(sys.argv[2]).read_bytes():
            raise SystemExit('guest notes not found in Image')
        print('PLKIMAGE_BUILD_ID', build_id(notes))
    elif len(sys.argv) == 2 and re.fullmatch('[0-9a-f]{32,64}', sys.argv[1]):
        if build_id(Path('/sys/kernel/notes').read_bytes()) != sys.argv[1]:
            raise SystemExit('running build ID differs')
        print('running build ID matches; not boot attestation')
    else:
        raise SystemExit('expected reference build ID or guest log and Image')
