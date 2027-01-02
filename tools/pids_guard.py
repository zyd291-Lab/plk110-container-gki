#!/usr/bin/env python3
"""Inspect the public split PIDS experiments. Never erase actual BTF differences."""
from pathlib import Path
import sys

if __package__:
    from . import layout, merge_guard, binder_matrix, bridge_layout
else:
    import layout, merge_guard, binder_matrix, bridge_layout

# Public CT7I, Actions 53144938433.
LAYOUT = '628edd0242aa2d5d26ccdc0fd45689518cdc74897aafa131cccdbbe9817e7725'
NET = '5522b45b11874e9e3f2cae02e72fff0f6ace7888198bd19d5e06b3cf81342780'
# CT11P original fields plus CT11SVC bridge-only fields appended at 1480 and 88.
TAIL = '0593497be6ea4fac7f756609086e13cc99b72b348d1e9fa0346d248645e0a060'
NAMES = ('css_set', 'cgroup', 'cgroup_root', 'cgroup_subsys_state')
IDS = ('cpuset', 'cpu', 'cpuacct', 'io', 'memory', 'freezer', 'net_cls', 'net_prio', 'pids')
ARRAYS = {'css_set': {'subsys', 'e_cset_node'}, 'cgroup': {'subsys', 'e_csets', 'nr_dying_subsys'}}


def verify_types(types, count):
    expected = tuple((key + '_cgrp_id', i) for i, key in enumerate(IDS[:count]))
    expected += (('CGROUP_SUBSYS_COUNT', count),)
    enums = {items for kind, name, _, items in types.values() if kind == 6 and name == 'cgroup_subsys_id'}
    if enums != {expected}:
        raise ValueError('missing or changed subsystem numbering')
    return expected


def verify_arrays(types, width):
    seen = set()
    for kind, owner, _, fields in types.values():
        if kind != 4 or owner not in ARRAYS:
            continue
        seen.add(owner)
        arrays = {key: types.get(ref) for key, _, _, ref in fields if key in ARRAYS[owner]}
        if set(arrays) != ARRAYS[owner] or any(not a or a[0] != 3 or a[2] != width for a in arrays.values()):
            raise ValueError('unexpected inline slots: ' + owner)
    if seen != set(ARRAYS):
        raise ValueError('missing cgroup types')


def main(report, image):
    profile = (report / 'profile.txt').read_text().strip()
    if profile not in ('ct11r', 'ct11p', 'ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        raise ValueError('not a PIDS experiment')
    _, imports, exports = binder_matrix.load(report)
    split = profile != 'ct11r'
    types = {}
    shapes = layout.layouts(image, types=types)
    print('PIDS subsystem map:', verify_types(types, 9))
    verify_arrays(types, 8 if split else 9)
    same = merge_guard.digest({k: shapes[k] for k in NAMES}) == LAYOUT
    print('PIDS direct shapes equal CT7I:', same, 'bytes:', {k: shapes[k][0] for k in NAMES})
    print('PIDS cgroup_kmi_ext_info:', shapes['cgroup_kmi_ext_info'])
    keys = merge_guard.CONTROLS['ct7i']
    checks = (merge_guard.digest(exports) == keys[0], merge_guard.digest(imports) == keys[1])
    print('PIDS public export / Binder equality:', checks)
    if not split:
        if same:
            raise ValueError('control unexpectedly unchanged')
        print('Unadapted negative control: not an ABI candidate')
        return
    extra = shapes['cgroup_kmi_ext_info']
    if profile in ('ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
        if extra != (24, (('freezer', 0, 0),)):
            raise ValueError('freezer layout changed')
    elif extra != (56, (('freezer', 0, 0), ('pids_state', 192, 0),
                      ('nr_dying_pids', 256, 0), ('pids_csets', 320, 0))):
        raise ValueError('extension layout changed')
    if profile in ('ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        snapshot = bridge_layout.read(image, prefix=True)
        expected = TAIL if profile in ('ct11tail', 'ct11priv') else merge_guard.BRIDGE
        net = merge_guard.digest(snapshot) == expected
        if profile in ('ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
            # Six CT11P shapes; still require the CT9 prefix extension IDs.
            net = merge_guard.digest(snapshot[0]) == NET
        print('Bridge matches profile reference:', net)
        for key, shape in sorted(snapshot[0].items()):
            print('Bridge shape', key, shape[0], merge_guard.digest(shape))
    else:
        net = merge_guard.digest({k: shapes[k] for k in bridge_layout.WATCH}) == NET
    if not (same and all(checks) and net):
        raise ValueError('split experiment differs from public controls: inspect the small manifests')


if __name__ == '__main__':
    main(Path(sys.argv[1]), sys.argv[2])
