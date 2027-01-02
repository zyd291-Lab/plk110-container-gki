"""Local static dependency checks for one PLK110 partition selection at a time."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from tools.abi_delta import read_exports
from tools.providers import read


def inventory(imports, exports, partitions):
    tables = []
    for file in (imports, exports):
        table = defaultdict(dict)
        for symbol, crc, path in read(file):
            if path.split('/', 1)[0] not in partitions:
                raise ValueError('unknown partition')
            if symbol in table[path] and table[path][symbol] != crc:
                raise ValueError('conflicting CRC within a module')
            table[path][symbol] = crc
        tables.append(table)
    needs, offers = tables
    if not needs or not offers or offers.keys() - needs.keys():
        raise ValueError('missing imports or exports')
    groups = defaultdict(dict)
    for path, symbols in sorted(needs.items()):
        if 'module_layout' not in symbols or not path.endswith('.ko'):
            raise ValueError('incomplete module')
        key = Path(path).stem.replace('-', '_')
        signature = (frozenset(symbols.items()), frozenset(offers[path].items()))
        groups[key].setdefault(signature, []).append(path)
    return groups


def variants(groups):
    choices = sorted(k for k, v in groups.items() if len(v) > 1)
    if len(choices) > 8 or any(len(groups[k]) > 3 for k in choices):
        raise ValueError('too many variants for bounded comparison')
    fixed = {k: next(iter(v)) for k, v in groups.items() if len(v) == 1}
    for combination in product(*(groups[k] for k in choices)):
        selected = dict(zip(choices, combination))
        labels = [groups[k][sig][0].split('/', 1)[0] for k, sig in selected.items()]
        yield labels, fixed | selected


def live_snapshot(lines):
    active, links = set(), set()
    for line in lines:
        name, _, _, holders, state = line.split()[:5]
        if state != 'Live' or name in active:
            raise ValueError('unstable or duplicate live module')
        active.add(name)
        for consumer in holders.split(','):
            if consumer not in ('', '-', '[permanent]'):
                links.add((consumer, name))
    if not active or any(consumer not in active for consumer, _ in links):
        raise ValueError('inconsistent module snapshot')
    return active, links


def resolve(modules, kernel, snapshot=None):
    sources = defaultdict(list)
    edges = {key: set() for key in modules}
    for key, (_, exports) in modules.items():
        for symbol, crc in exports:
            sources[symbol].append((key, crc))
    collisions = {s for s, items in sources.items() if len(items) != 1 or s in kernel}
    blocked = {key for s in collisions for key, _ in sources[s]}
    missing, mismatches = set(), set()
    for key, (imports, _) in modules.items():
        for symbol, crc in imports:
            if symbol in kernel:
                wanted = kernel[symbol][0]
            elif symbol in collisions or symbol not in sources:
                missing.add(symbol)
                blocked.add(key)
                continue
            else:
                owner, wanted = sources[symbol][0]
                edges[key].add(owner)
            if wanted != crc:
                mismatches.add((symbol, crc))
                blocked.add(key)
    ready = set()
    rounds = 0
    while wave := {k for k, deps in edges.items() if k not in blocked and k not in ready and deps <= ready}:
        ready.update(wave)
        rounds += 1
    result = dict(modules=len(modules), edges=sum(map(len, edges.values())),
                collisions=len(collisions), missing=len(missing), conflicts=len(mismatches),
                direct=len(blocked), pending=len(modules) - len(ready) - len(blocked),
                resolved=len(ready), waves=rounds)
    if snapshot is not None:
        active, links = snapshot
        predicted = {(key, dep) for key in active & edges.keys() for dep in edges[key]}
        result.update(live=len(active), unlisted=len(active - modules.keys()),
                      observed=len(links), agreed=len(links & predicted),
                      unexpected=len(links - predicted), absent=len(predicted - links))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('imports', 'providers', 'symvers'):
        parser.add_argument(key)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--boot-only', action='store_true')
    mode.add_argument('--live', action='store_true', help='compare to local /proc/modules')
    args = parser.parse_args()
    kernel = read_exports(args.symvers)
    groups = inventory(args.imports, args.providers, {'vendor_boot', 'system_dlkm', 'vendor_dlkm'})
    if args.boot_only:
        groups = {k: {sig: [p for p in paths if p.startswith('vendor_boot/')]
                      for sig, paths in v.items() if any(p.startswith('vendor_boot/') for p in paths)}
                  for k, v in groups.items()}
        groups = {k: v for k, v in groups.items() if v}
    if not groups:
        raise ValueError('empty partition selection')
    snapshot = None
    if args.live:
        with open('/proc/modules') as stream:
            snapshot = live_snapshot(stream)
    print('variant groups', sum(len(v) > 1 for v in groups.values()))
    failed = False
    for labels, modules in variants(groups):
        result = resolve(modules, kernel, snapshot)
        print(','.join(labels) or 'single', *(f'{k}={v}' for k, v in result.items()))
        failed |= result['resolved'] != result['modules']
        failed |= any(result.get(key) for key in ('unlisted', 'unexpected', 'absent'))
    return 2 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
