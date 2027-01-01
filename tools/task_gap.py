"""Enforce the public CT6F direct-field layout plus exactly two aligned unions."""
import hashlib
import json
import sys
if __package__:
    from .layout import layouts
else:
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


def check_types(types):
    """Inspect every task_struct definition, even when direct layouts coincide."""
    def expect(idx, kind, label, size):
        row = types.get(idx)
        if not row or row[:3] != (kind, label, size):
            raise ValueError(f'unexpected BTF type, expected {label or "anonymous union"}')
        return row[3]

    def members(fields, keys):
        by_name = {(k, b, w): t for k, b, w, t in fields}
        if len(fields) != len(keys) or set(by_name) != {(k, b, 0) for k, b in keys}:
            raise ValueError('unexpected IPC member name, position or bit width')
        return [by_name[k, b, 0] for k, b in keys]

    tasks = [fields for kind, name, _, fields in types.values()
             if kind == 4 and name == 'task_struct']
    if not tasks:
        raise ValueError('missing task_struct definition')
    for task in tasks:
        holes = [f for f in task if 160*8 < f[1] < 192*8]
        sem, shm = members(holes, [('', 168*8), ('', 176*8)])
        for idx, label, field, width, marker in (
                (sem, 'sysv_sem', 'sysvsem', 8, '__kabi_ignored71'),
                (shm, 'sysv_shm', 'sysvshm', 16, '__kabi_ignored72')):
            union = expect(idx, 5, '', width)
            payload, tag = members(union, [(field, 0), (marker, 0)])
            expect(tag, 1, 'unsigned char', 1)
            inner = expect(payload, 4, label, width)
            if label == 'sysv_sem':
                ptr, = members(inner, [('undo_list', 0)])
                if types[ptr][0] != 2 or types[types[ptr][2]][:2] != (4, 'sem_undo_list'):
                    raise ValueError('unexpected undo_list pointer')
            else:
                head, = members(inner, [('shm_clist', 0)])
                links = expect(head, 4, 'list_head', 16)
                for ptr in members(links, [('next', 0), ('prev', 64)]):
                    expect(ptr, 2, '', head)
    return len(tasks)


if __name__ == '__main__':
    types = {}
    check(layouts(sys.argv[1], types=types))
    print('Nested IPC types verified in task_struct definitions:', check_types(types))
