from dataclasses import replace
import unittest
from tools.coloros_scene import snapshot
from tools.render_window import Window
from vm.coloros import nodes


class RenderWindow(unittest.TestCase):
    def setUp(self):
        self.state = snapshot(nodes(1).__getitem__)
        self.next = snapshot(nodes(2).__getitem__)
        self.now, self.cpu, self.tid = 0, 0, 1
        self.win = Window(lambda: self.now*1000, lambda: self.cpu*1000, lambda: self.tid)
        self.assertEqual(self.win.begin(self.state, 120), 'hold')
        self.now, self.cpu = 4000, 1500
        self.assertEqual(self.win.sample(self.state), 'hold')
        self.assertEqual(self.win.finish(self.state), 'hold')
        self.now = 8333

    def test_consecutive(self):
        self.win.begin(self.next, 120)
        self.now += 1000
        self.win.mark('input')
        self.now += 1000
        self.cpu += 500
        self.assertEqual(self.win.sample(self.next), 'frame-qcom 120 2000 2 500 1500 input 1000')
        self.assertEqual(self.win.finish(self.next), 'restore')

    def test_handoff(self):
        self.win.begin(self.next, 120)
        self.assertEqual(self.win.sample(replace(self.next, hmbird=True)), 'restore')
        self.assertIsNone(self.win.previous)

    def test_no_stale_history(self):
        self.win.begin(self.next, 165)
        self.assertEqual(self.win.sample(self.next), 'hold')
        self.tid += 1
        self.assertEqual(self.win.sample(self.next), 'restore')

    def test_deadline(self):
        self.win.begin(self.next, 120)
        self.now += 8333
        self.assertEqual(self.win.sample(self.next), 'restore')
        self.assertIsNone(self.win.previous)

    def test_same_event(self):
        self.win.begin(self.state, 120)
        self.assertEqual(self.win.sample(self.state), 'hold')
