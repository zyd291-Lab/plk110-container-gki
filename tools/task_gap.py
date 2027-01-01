"""Enforce the public CT6F direct-field layout plus exactly two aligned unions."""
import hashlib
import json
import sys
from layout import layouts

# Public run 53132791558, ct6f. No device dumps needed in CI.
BASE = '3bf14da0dd73675dddd0329d9290d4ec62a930714e5567c505afabe69b5a9750'


def check(structs):
    size, fields = structs['task_struct']
    if (structs['sysv_sem'][0], structs['sysv_shm'][0]) != (8, 16):
        raise ValueError('unexpected IPC sizes')
    additions = [('', 168 * 8, 0), ('', 176 * 8, 0)]
    if [f for f in fields if 160 * 8 < f[1] < 192 * 8] != additions:
        raise ValueError('unexpected fields between rt_priority and se')
    original = [f for f in fields if f not in additions]
    raw = json.dumps([size, original], separators=(',', ':')).encode()
    if hashlib.sha256(raw).hexdigest() != BASE:
        raise ValueError('task_struct size or original direct-field layout changed')
    print('CT6F original direct fields:', len(original), 'bytes:', size)
    print('Two additional anonymous unions at 168 and 176 bytes; not a full ABI test.')


if __name__ == '__main__':
    check(layouts(sys.argv[1]))
