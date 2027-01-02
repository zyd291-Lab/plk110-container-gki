"""Opt-in CT11OKI renderer-side timing adapter; returns intents only, never writes."""
import threading
import time


class Window:
    """One instance per cooperative render thread, with an external ColorOS observer.

    Invoke begin at vsync, mark at the start of a stage, sample during the stage,
    finish at frame end and cancel on handoff. Never use SurfaceFlinger timestamps
    as CPU time. The owner of an exclusive group must handle restore and timeout.
    """
    def __init__(self, wall=time.monotonic_ns, cpu=time.thread_time_ns, thread=threading.get_native_id):
        self.wall, self.cpu, self.thread = wall, cpu, thread
        self.cancel()

    def cancel(self):
        self.key = self.previous = self.start = self.last_end = None
        self.stage = 'none'
        self.active = False
        return 'restore'

    def _key(self, state, fps):
        if (state.reason != 'candidate' or not state.top or not state.grouped or not state.owner
                or len(state.token) != 4 or state.token[3] != 0 or state.token[2] != state.depth
                or state.scx or state.hmbird or state.cfbt or not 0 <= state.depth < 3
                or not isinstance(fps, int) or not 30 <= fps <= 165):
            return None
        return state.owner, self.thread(), fps

    def begin(self, state, fps):
        key = self._key(state, fps)
        if key is None or self.start is not None:
            return self.cancel()
        now = self.wall()
        if key != self.key or self.last_end is None or not 0 <= now-self.last_end < 1_000_000_000//fps:
            self.previous = None
        self.key, self.start, self.base = key, now, self.cpu()
        self.stage, self.stage_start = 'none', now
        self.token = state.token[:2]
        return 'hold'

    def mark(self, stage):
        if self.start is None or self.thread() != self.key[1] or stage not in ('input', 'animation', 'traversal'):
            return self.cancel()
        self.stage, self.stage_start = stage, self.wall()
        return 'hold'

    def _times(self, state):
        if (self.start is None or self._key(state, self.key[2]) != self.key
                or state.token[:2] != self.token):
            return None
        cpu = self.cpu() - self.base
        now = self.wall()
        age = now - self.start
        if not 0 <= cpu <= age or self.stage_start > now or self.stage_start < self.start:
            return None
        return now, age // 1000, cpu // 1000

    def sample(self, state):
        times = self._times(state)
        if times is None:
            return self.cancel()
        now, elapsed, cpu = times
        fps = self.key[2]
        if elapsed >= 1_000_000 // fps:
            return self.cancel()
        if self.previous is None or self.token == self.previous[1]:
            return 'hold'
        stage_us = 0 if self.stage == 'none' else (now-self.stage_start)//1000
        self.active = True
        return (f'frame-qcom {fps} {elapsed} {state.depth} {cpu} '
                f'{self.previous[0]} {self.stage} {stage_us}')

    def finish(self, state):
        times = self._times(state)
        if times is None or times[1] >= 1_000_000 // self.key[2]:
            return self.cancel()
        now, _, cpu = times
        self.previous, self.last_end = (cpu, self.token), now
        self.start = None
        restore, self.active = self.active, False
        return 'restore' if restore else 'hold'
