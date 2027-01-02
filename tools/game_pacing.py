"""Bounded, read-only PLK110 game presentation sample. Never dump process/layer names."""
from collections import Counter
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time

from tools.coloros_scene import snapshot, read
from tools.kernel_identity import build_id


class Unavailable(Exception):
    pass


def surface(*args):
    try:
        result = subprocess.run(['/system/bin/dumpsys', 'SurfaceFlinger', *args],
                                capture_output=True, timeout=2, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Unavailable('surfaceflinger_unavailable') from None
    return result.stdout.decode(errors='replace').splitlines()


def layer(lines, package):
    # AOSP and ColorOS may wrap layer names in RequestedLayerState{...}.
    # Refuse arbitrary package substrings, parent layers and ambiguous matches.
    match = re.compile(r'(?:^|\{)((?:[0-9a-fA-F]+ )?SurfaceView\[' + re.escape(package) +
                       r'/[^\]\n]+\]\(BLAST\)#\d+)(?=\s|\}|$)')
    names = [m[1] for line in lines if (m := match.search(line))]
    if len(names) != 1:
        raise Unavailable('no_unique_game_surface')
    return names[0]


def present(lines, now):
    # First row is a refresh PERIOD. Second field of each triplet is actualPresentTime.
    if not lines or not lines[0].strip().isdigit():
        raise Unavailable('missing_latency_header')
    values = []
    for line in lines[1:]:
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 3 or not all(v.isdigit() for v in fields):
            raise Unavailable('malformed_latency_rows')
        t = int(fields[1])
        if t in (0, 2**63 - 1):
            continue
        if t > now or (values and t < values[-1]):
            raise Unavailable('presentation_clock_discontinuity')
        if not values or t != values[-1]:
            values.append(t)
    if not values:
        raise Unavailable('no_presentation_timestamps')
    return values


def append_window(points, rows, start):
    if points and points[-1] not in rows:
        raise Unavailable('history_gap')
    cutoff = points[-1] if points else start
    points.extend(t for t in rows if t > cutoff)


def stats(points):
    if len(points) < 31 or points[-1] - points[0] < 1_000_000_000:
        raise Unavailable('insufficient_new_frames')
    delta = sorted((b-a)/1e6 for a,b in zip(points, points[1:]))
    if delta[0] <= 0:
        raise Unavailable('nonmonotonic')
    return dict(intervals=len(delta), observed_seconds=round((points[-1]-points[0])/1e9, 3),
                layer_present_hz=round(len(delta)*1e9/(points[-1]-points[0]), 2),
                p50_ms=round(delta[math.ceil(len(delta)*.50)-1], 3),
                p95_ms=round(delta[math.ceil(len(delta)*.95)-1], 3),
                p99_ms=round(delta[math.ceil(len(delta)*.99)-1], 3),
                over_25ms=sum(v > 25 for v in delta))


def identity():
    current = build_id(Path('/sys/kernel/notes').read_bytes())
    if current == '486ccf602343de74270ce00d1de448a38fc56e7d':
        return 'R27'
    if os.uname().release == '6.12.69-android16-6-g5fd39602326e-ab16372235-4k':
        return 'stock_release'
    return 'other_unverified'


def require_owner(state, original):
    if state.owner != original or not state.top:
        raise Unavailable('game_changed_or_no_longer_top')


def measure(seconds, wait=0):
    deadline = time.monotonic() + wait
    state = snapshot()
    while (not state.owner or not state.top) and time.monotonic() < deadline:
        time.sleep(0.5)
        state = snapshot()
    if not state.owner or not state.top:
        raise Unavailable('not_tracking_foreground_game' if state.reason != 'unknown' else 'unknown_game_state')
    owner = state.owner
    with open(f'/proc/{owner[0]}/cmdline', 'rb') as f:
        name = f.read(512).split(b'\0', 1)[0].split(b':', 1)[0].decode('ascii')
    if not re.fullmatch(r'[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+', name):
        raise Unavailable('non_package_process')
    chosen = layer(surface('--list'), name)
    require_owner(snapshot(), owner)
    points, counts = [], Counter()
    temp = '/sys/class/power_supply/battery/temp'
    initial = int(read(temp))
    start = time.monotonic_ns()
    for n in range(1, seconds * 2 + 1):
        target = start + n*500_000_000
        time.sleep(max(0, (target-time.monotonic_ns())/1e9))
        now = snapshot()
        require_owner(now, owner)
        counts[now.reason] += 1
        for key in ('scx', 'hmbird', 'cfbt', 'grouped'):
            counts[key] += int(getattr(now, key))
        rows = surface('--latency', chosen)
        append_window(points, present(rows, time.monotonic_ns()), start)
    require_owner(snapshot(), owner)
    if layer(surface('--list'), name) != chosen:
        raise Unavailable('surface_changed')
    if not points or time.monotonic_ns()-points[-1] > 500_000_000 or points[0]-start > 500_000_000:
        raise Unavailable('incomplete_coverage')
    return dict(**stats(points), scene_counts=counts, battery_temp_raw=[initial, int(read(temp))])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, choices=range(3, 16), default=10)
    parser.add_argument('--wait', type=int, choices=range(0, 16), default=0,
                        help='seconds to allow switching to the foreground game')
    args = parser.parse_args()
    try:
        print(json.dumps(dict(kernel=identity(), **measure(args.seconds, args.wait)), sort_keys=True))
    except (Unavailable, ValueError, OSError, IndexError) as exc:
        print(json.dumps({'unavailable': str(exc) if isinstance(exc, Unavailable) else 'unreadable_input'}))
        raise SystemExit(3)
