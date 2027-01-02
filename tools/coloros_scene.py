"""Read-only ColorOS game/CPU observer. No ioctls, tuning, or PID/name output."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time

GAME = '/proc/game_opt/game_pid'
EVENT = '/proc/game_opt/frame_sync/tl_pred'
GROUP = '/proc/oplus_frame_boost/info'
SCX = '/sys/kernel/sched_ext/state'
HB = '/proc/sys/hmbird_II/scx_enabled'
CFBT = '/proc/oplus_frame_boost/cfbt_enable'
GOV = '/sys/devices/system/cpu/cpufreq/policy{}/scaling_governor'


def read(path):
    with Path(path).open('rb') as f:
        data = f.read(65537)
    if len(data) > 65536:
        raise ValueError('truncated node')
    return data.decode('utf-8', errors='replace').strip()


def game(text):
    m = re.match(r'game_pid=(-?\d{1,8})(?:\s|$)', text)
    if not m or int(m[1]) < -1:
        raise ValueError('unrecognized game state')
    return int(m[1])


def event(text):
    # frame_sync.c shares the most recent ioctl across all three proc readers.
    # Opaque timestamps identify changes only. They are NOT a render start.
    if not text:
        return None
    if not re.fullmatch(r'\d{1,19}:\d{1,19}:-?\d{1,9}:[0-3]', text):
        raise ValueError('unrecognized event')
    return tuple(map(int, text.split(':')))


@dataclass(frozen=True)
class State:
    reason: str
    owner: tuple = field(default=(), repr=False)
    token: tuple = field(default=(), repr=False)
    depth: int = -1
    top: bool = False
    grouped: bool = False
    scx: bool = False
    hmbird: bool = False
    cfbt: bool = False


def identity(pid, get):
    # /proc/PID/stat starttime is field 22; comm can contain spaces or ')'.
    fields = get(f'/proc/{pid}/stat').rsplit(')', 1)[1].split()
    return pid, int(fields[19])


def snapshot(get=read):
    try:
        pid = game(get(GAME))
        owner = identity(pid, get) if pid > 0 else ()
        scx, hb, cfbt = get(SCX), get(HB), get(CFBT)
        gov = [get(GOV.format(i)) for i in (0, 6)]
        if (scx not in ('disabled', 'enabled') or hb not in ('0', '1') or
                cfbt not in ('0', '1') or any(v not in ('walt', 'hmbird') for v in gov)):
            return State('unknown')
        flags = dict(scx=scx == 'enabled', hmbird=hb == '1' or 'hmbird' in gov,
                     cfbt=cfbt == '1')
        if not owner:
            return State('idle' if game(get(GAME)) == pid else 'transition', **flags)
        groups = [s.split(':', 2) for s in get(f'/proc/{pid}/cgroup').splitlines()]
        cpu, = [path for _, controllers, path in groups if 'cpu' in controllers.split(',')]
        top = cpu == '/top-app' or cpu.startswith('/top-app/')
        grouped = bool(re.search(rf'(?<!\S)tgid=\s*{pid}(?!\S)', get(GROUP)))
        frame = event(get(EVENT))
        if game(get(GAME)) != pid or owner != identity(pid, get):
            return State('transition')
        reason = ('background' if not top else 'unmatched' if not grouped else
                  'native_guard' if any(flags.values()) else 'no_event' if not frame else
                  'not_produce' if frame[3] != 0 else 'buffered' if not 0 <= frame[2] < 3 else 'candidate')
        return State(reason, owner, frame or (), frame[2] if frame else -1, top, grouped, **flags)
    except (OSError, ValueError, IndexError):
        return State('unknown')


@dataclass(frozen=True)
class Render:
    # Only a cooperating renderer can supply these monotonic, frame-local data.
    owner: tuple = field(repr=False)
    fps: int
    start_ns: int
    cpu_us: int


class Bridge:
    """Return intents, never paths or writes. Restore on handoff or invalid data."""
    def __init__(self):
        self.previous = State('idle')
        self.active = False

    def step(self, state, sample, now_ns):
        prev, self.previous = self.previous, state
        fresh = (state.reason == prev.reason == 'candidate' and state.owner == prev.owner
                 and state.token[:2] != prev.token[:2])
        if fresh and sample and sample.owner == state.owner and 30 <= sample.fps <= 165:
            age = now_ns - sample.start_ns
            if (sample.start_ns > 0 and 0 <= age < 1_000_000_000 // sample.fps
                    and 0 <= sample.cpu_us <= age // 1000):
                self.active = True
                return f'frame {sample.fps} {age // 1000} {state.depth} {sample.cpu_us}'
        restore, self.active = self.active, False
        return 'restore' if restore else 'hold'


def observe(count):
    summary = Counter()
    previous = State('idle')
    bridge = Bridge()
    for i in range(count):
        if i:
            time.sleep(0.1)
        state = snapshot()
        summary[state.reason] += 1
        for key in ('top', 'grouped', 'scx', 'hmbird', 'cfbt'):
            summary[key] += int(getattr(state, key))
        if state.owner and state.token:
            summary['events_present'] += 1
            if previous.owner == state.owner and previous.token and state.token[:2] != previous.token[:2]:
                summary['event_changes'] += 1
        if bridge.step(state, None, time.monotonic_ns()) != 'hold':
            raise RuntimeError('unexpected intent without render source')
        previous = state
    print(json.dumps(dict(samples=count, read_only=True, counts=summary), sort_keys=True))
    return 3 if summary['unknown'] else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.samples <= 200:
        parser.error('samples must be 1..200')
    raise SystemExit(observe(args.samples))
