"""Compare ARM64 BTF by-value layouts. Do not follow pointers or copy phone data to CI."""
from array import array
import argparse
import hashlib
import json
from pathlib import Path
import struct

from tools.layout import FIXED, VARIABLE, MAGIC, WATCH
from tools.bridge_layout import WATCH as BRIDGE
from vm.source import IMAGES

ROOTS = sorted(set(WATCH + BRIDGE + (
    'cgroup_root', 'cgroup_subsys_state', 'cgroup_kmi_ext_info', 'mm_struct',
    'vm_area_struct', 'page', 'folio', 'address_space', 'file', 'inode',
    'binder_proc', 'binder_thread', 'binder_transaction', 'binder_buffer',
    'sched_entity', 'rq', 'task_group', 'net_bridge_port', 'nf_conn',
    'block_device', 'request_queue', 'bio', 'device', 'device_driver',
    'dma_buf', 'dma_fence', 'drm_device', 'super_block', 'mount', 'pid',
    'ipc_namespace', 'user_struct', 'signal_struct', 'files_struct')))


# Additional by-value contracts for the SM8850 SCX, CPUFreq and idle paths.
SCHED = ('sched_ext_ops', 'sched_ext_entity', 'scx_dispatch_q', 'scx_exit_info',
         'scx_rq', 'cpufreq_policy', 'cpufreq_governor', 'update_util_data',
         'cpufreq_freqs', 'cfs_rq', 'uclamp_se', 'sched_class', 'sched_domain', 'cpuidle_state')


def digest(obj):
    return hashlib.sha256(json.dumps(obj, separators=(',', ':')).encode()).hexdigest()


def summarize(data, roots=ROOTS):
    start = data.find(MAGIC)
    if start < 0 or data.find(MAGIC, start + 1) >= 0:
        raise ValueError('need one BTF section')
    off, size, so, length = struct.unpack_from('<4I', data, start + 8)
    pos, strings = start + 24 + off, start + 24 + so
    end, stop = pos + size, strings + length
    if not pos < end <= strings < stop <= len(data) or data[strings]:
        raise ValueError('bad bounds')

    def name(index):
        if index >= length:
            raise ValueError('bad string offset')
        return data[strings+index:data.index(b'\0', strings+index, stop)].decode()

    offsets = array('I', [0])
    chosen = {k: [] for k in roots}
    while pos < end:
        key, info, _ = struct.unpack_from('<III', data, pos)
        kind = info >> 24 & 31
        if not 1 <= kind <= 19 or info & 0x60ff0000:
            raise ValueError('bad type tag')
        offsets.append(pos)
        if kind == 4 and key and (label := name(key)) in chosen:
            chosen[label].append(len(offsets)-1)
        pos += 12 + FIXED.get(kind, 0) + VARIABLE.get(kind, 0) * (info & 65535)
    if pos != end:
        raise ValueError('truncated BTF record')

    memo = {}

    def shape(ref, depth=0):
        if not 0 < ref < len(offsets) or depth > 64:
            raise ValueError('bad embedded reference')
        if ref in memo:
            return memo[ref]
        at = offsets[ref]
        key, info, value = struct.unpack_from('<III', data, at)
        kind, count = info >> 24 & 31, info & 65535
        at += 12
        if kind in (8, 9, 10, 11, 18):
            result = shape(value, depth+1)
        elif kind == 2:
            result = ('ptr', 8)
        elif kind == 3:
            elem, _, n = struct.unpack_from('<III', data, at)
            result = ('array', n, digest(shape(elem, depth+1)))
        elif kind in (4, 5):
            fields = []
            for i in range(count):
                label, target, bits = struct.unpack_from('<III', data, at+12*i)
                offset, width = (bits & 0xffffff, bits >> 24) if info >> 31 else (bits, 0)
                fields.append([name(label), offset, width, digest(shape(target, depth+1))])
            result = (kind, value, fields)
        elif kind == 1:
            result = (kind, value, struct.unpack_from('<I', data, at)[0])
        elif kind in (6, 19, 16):
            result = (kind, value, info >> 31)
        else:
            raise ValueError('unsupported embedded type')
        memo[ref] = result
        return result

    out = {}
    for label, refs in chosen.items():
        values = [shape(ref) for ref in refs]
        if values and all(v == values[0] for v in values):
            _, size, fields = values[0]
            out[label] = [size, fields]
    return out


def retained(before, after):
    """Require the original ordered sequence, including anonymous members."""
    size, fields = before
    end, members = after
    if end < size:
        return False
    rest = iter(members)
    return all(field in rest for field in fields)


def compare(stock, candidate, roots=ROOTS):
    missing = set(roots) - (stock.keys() & candidate.keys())
    changed = 0
    for key in sorted(stock.keys() & candidate.keys()):
        if stock[key] == candidate[key]:
            continue
        changed += 1
        a, b = stock[key], candidate[key]
        print(key, a[0], b[0], 'retained', retained(a, b), 'removed/changed', [f[:3] for f in a[1] if f not in b[1]][:6],
              'added/changed', [f[:3] for f in b[1] if f not in a[1]][:6])
    print('equal', len(roots) - len(missing) - changed, 'changed', changed, 'unavailable', sorted(missing))
    return 2 if changed else 3 if missing else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=IMAGES)
    parser.add_argument('path', type=Path)
    parser.add_argument('--compare', type=Path)
    args = parser.parse_args()
    data = args.path.read_bytes()
    sha = IMAGES[args.profile]
    roots = ROOTS + list(SCHED) if args.profile in ('ct11fit', 'ct11frame', 'ct11gki') else ROOTS
    if args.compare:
        doc = json.loads(args.compare.read_text())
        if doc['image'] != sha or set(doc['shapes']) - set(roots):
            raise ValueError('wrong manifest')
        return compare(summarize(data, roots), doc['shapes'], roots)
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError('only verified public images can be exported')
    shapes = summarize(data, roots)
    if args.profile in ('ct11fit', 'ct11frame', 'ct11gki') and set(roots) != shapes.keys():
        raise ValueError('missing SCX or platform layouts: ' + str(set(roots) - shapes.keys()))
    if not set(WATCH) <= shapes.keys():
        raise ValueError('missing core layouts')
    if args.profile == 'ct11tail':
        # Derived from public CT11P prefixes and CT11SVC extension fields.
        if digest(shapes) != '6184f7295e6bc2a77448fcede5e2d729e57e2e3c03bc9177420f34389519b5c0':
            raise ValueError('unexpected embedded layouts for tail experiment')
    print(json.dumps(dict(image=sha, shapes=shapes), separators=(',', ':')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
