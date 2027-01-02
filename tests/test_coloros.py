import unittest
from tools import coloros_scene as c
from vm.coloros import nodes, replay


class ColorOS(unittest.TestCase):
    def test_handoffs(self):
        self.assertEqual(list(replay()), ['frame 165 2000 2 2000', 'restore'] * 8)

    def test_positive_match_required(self):
        for changes, reason in [({c.GROUP: 'tgid=420'}, 'unmatched'),
                                ({c.GOV.format(6): 'hmbird'}, 'native_guard'),
                                ({c.SCX: 'enabled'}, 'native_guard'),
                                ({c.GOV.format(0): 'other'}, 'unknown'),
                                ({c.EVENT: '2:1:1:2'}, 'not_produce'),
                                ({c.EVENT: '1:0:1:1'}, 'not_produce'),
                                ({c.EVENT: ''}, 'no_event'),
                                ({'/proc/42/cgroup': '2:cpu:/top-application'}, 'background')]:
            with self.subTest(changes=changes):
                state = c.snapshot((nodes(1) | changes).__getitem__)
                self.assertEqual(state.reason, reason)

    def test_transition_or_reuse(self):
        for key in [c.GAME, '/proc/42/stat']:
            files = nodes(1)
            def get(path):
                s = files[path]
                if path == key:
                    files[path] = 'game_pid=43' if key == c.GAME else s.replace('123', '456')
                return s
            self.assertEqual(c.snapshot(get).reason, 'transition')

    def test_reject_stale_and_unknown(self):
        state = c.snapshot(nodes(1).__getitem__)
        for sample in (None, c.Render((42, 123), 120, 0, 0), c.Render((42, 123), 120, 50, 6000),
                       c.Render((42, 123), 120, 2_000_001, 0), c.Render((42, 456), 120, 1, 0)):
            bridge = c.Bridge()
            bridge.step(state, None, 1)
            self.assertEqual(bridge.step(c.snapshot(nodes(2).__getitem__), sample, 2_000_000), 'hold')
        bridge = c.Bridge()
        sample = c.Render((42, 123), 120, 1, 1000)
        self.assertEqual(bridge.step(state, sample, 2_000_001), 'hold')
        self.assertEqual(bridge.step(state, sample, 2_000_002), 'hold')
        self.assertEqual(bridge.step(c.snapshot(nodes(2).__getitem__), sample, 2_000_003), 'frame 120 2000 2 1000')
        self.assertEqual(bridge.step(c.State('unknown'), None, 2_000_004), 'restore')
