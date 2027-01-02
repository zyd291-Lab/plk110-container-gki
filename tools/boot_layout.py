"""Read-only Android v3/v4 boot backup metadata, not a packer or AVB verifier."""
import json
import os
from pathlib import Path
import stat
import struct
import sys

PAGE = 4096


def aligned(size):
    return (size + PAGE - 1) // PAGE * PAGE


def inspect(stream):
    length = stream.seek(0, 2)
    stream.seek(0)
    hdr = stream.read(PAGE)
    if not PAGE * 2 <= length <= 512 * 1024 * 1024 or hdr[:8] != b'ANDROID!':
        raise ValueError('not an Android boot backup')
    kernel, ramdisk, _, size = struct.unpack_from('<4I', hdr, 8)
    version, = struct.unpack_from('<I', hdr, 40)
    if version not in (3, 4) or size != (1584 if version == 4 else 1580):
        raise ValueError('unsupported header layout')
    if not kernel:
        raise ValueError('no kernel: do not substitute init_boot')
    sig = struct.unpack_from('<I', hdr, 1580)[0] if version == 4 else 0
    payload = PAGE + aligned(kernel) + aligned(ramdisk) + aligned(sig)
    if payload > length:
        raise ValueError('truncated payload')
    magic = stream.read(min(kernel, 64))
    fmt = ('gzip' if magic.startswith(b'\x1f\x8b\x08') else
           'lz4-legacy' if magic.startswith(b'\x02\x21\x4c\x18') else
           'lz4-frame' if magic.startswith(b'\x04\x22\x4d\x18') else
           'arm64' if magic[56:60] == b'ARM\x64' else 'unknown')
    stream.seek(-64, 2)
    footer = stream.read(64)
    avb = footer[:4] == b'AVBf'
    if avb:
        major, _, original, offset, count = struct.unpack_from('>IIQQQ', footer, 4)
        if major != 1 or not (payload <= original <= offset and 256 <= count <= length-64-offset):
            raise ValueError('inconsistent AVB footer')
        stream.seek(offset)
        if stream.read(4) != b'AVB0':
            raise ValueError('missing vbmeta header')
    return dict(version=version, encoding=fmt, kernel_bytes=kernel,
                ramdisk_bytes=ramdisk, boot_signature_bytes=sig, avb_footer=avb,
                backup_bytes=length, aligned_payload_bytes=payload,
                signature_verified=False, firmware_verified=False)


def backup(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('expected an ordinary backup file, not a device or symlink')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('not a regular file')
        return inspect(stream)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('expected path of local stock boot backup')
    try:
        result = backup(Path(sys.argv[1]))
    except (OSError, ValueError, struct.error):
        raise SystemExit('unsupported or inconsistent boot backup; no action') from None
    print(json.dumps(result, sort_keys=True))
    if result['encoding'] == 'unknown':
        raise SystemExit(3)
