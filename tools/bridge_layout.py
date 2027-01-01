#!/usr/bin/env python3
"""Check bridge-related BTF layouts, including skb extension indices and lengths."""
import argparse

if __package__:
    from .layout import layouts
else:
    from layout import layouts


WATCH = ('net', 'netns_nf', 'br_input_skb_cb', 'net_bridge', 'nf_queue_entry', 'skb_ext')


def extensions(types):
    enums = {items for kind, name, _, items in types.values() if kind == 6 and name == 'skb_ext_id'}
    if len(enums) != 1:
        raise ValueError('missing or ambiguous skb_ext_id')
    items = enums.pop()
    ids = dict(items)
    if len(ids) != len(items) or 'SKB_EXT_NUM' not in ids or 'SKB_EXT_SEC_PATH' not in ids:
        raise ValueError('unexpected skb extension IDs')
    length = ids.pop('SKB_EXT_NUM')
    if len(ids) != length or sorted(ids.values()) != list(range(length)):
        raise ValueError('inconsistent skb extension IDs')
    seen = False
    for kind, name, _, fields in types.values():
        if kind != 4 or name != 'skb_ext':
            continue
        refs = [ref for label, _, _, ref in fields if label == 'offset']
        if len(refs) != 1 or refs[0] not in types:
            raise ValueError('missing skb_ext.offset')
        array = types[refs[0]]
        if array[0] != 3 or array[2] != length:
            raise ValueError('incorrect skb_ext.offset array length')
        seen = True
    if not seen:
        raise ValueError('missing skb_ext')
    return ids


def read(path):
    types = {}
    shape = layouts(path, types=types)
    if set(WATCH) - shape.keys():
        raise ValueError('missing or ambiguous bridge layout')
    return {name: shape[name] for name in WATCH}, extensions(types)


def report(ref, test):
    a, old_ids = ref
    b, new_ids = test
    for name in WATCH:
        old, new = a[name], b[name]
        print(name, old[0], '->', new[0], 'direct layout:', 'same' if old == new else 'different')
        def fields(entry):
            return {n: (off, width) for n, off, width in entry[1] if n}
        left, right = fields(old), fields(new)
        for key in sorted(left.keys() | right.keys()):
            if left.get(key) != right.get(key):
                print(' ', key, '(bit offset, width)', left.get(key), '->', right.get(key))
    print('skb_ext.offset length:', len(old_ids), '->', len(new_ids))
    for key in sorted(old_ids.keys() | new_ids.keys()):
        print(key, old_ids.get(key), '->', new_ids.get(key))
    return 0 if ref == test else 2


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline')
    parser.add_argument('candidate')
    args = parser.parse_args()
    raise SystemExit(report(read(args.baseline), read(args.candidate)))
