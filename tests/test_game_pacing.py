import unittest
from tools import game_pacing as g


class GamePacing(unittest.TestCase):
    def test_layer_identity(self):
        layer = 'a4ec7a9 SurfaceView[com.game/Example](BLAST)#22'
        lines = ['RequestedLayerState{' + layer + ' parentId=4}', layer.replace('game','game2')]
        self.assertEqual(g.layer(lines, 'com.game'), layer)
        for bad in [lines[1:], lines + [layer], ['Background for ' + layer]]:
            with self.assertRaises(g.Unavailable):
                g.layer(bad, 'com.game')

    def test_header_and_fences_are_not_frames(self):
        self.assertEqual(g.present(['8333333', '0 0 0', '1 41 9', '2 41 10',
                                   '5 9223372036854775807 15'], 60), [41])
        for rows in [[], ['8333333'], ['8333333', '1 80 3'], ['8333333', '0 31 0', '0 30 0']]:
            with self.assertRaises(g.Unavailable):
                g.present(rows, 60)

    def test_overlap_and_gaps(self):
        pts = []
        g.append_window(pts, [1, 2, 3, 4], 2)
        g.append_window(pts, [3, 4, 6], 2)
        self.assertEqual(pts, [3, 4, 6])
        with self.assertRaises(g.Unavailable):
            g.append_window(pts, [7, 8], 2)

    def test_time_and_statistics(self):
        pts = [n*10_000_000 for n in range(201)]
        self.assertEqual(g.stats(pts)['layer_present_hz'], 100)
        self.assertEqual(g.stats(pts)['p99_ms'], 10)
        self.assertEqual(g.stats(pts+[2_030_000_000])['over_25ms'], 1)
        with self.assertRaises(g.Unavailable):
            g.stats(pts[:50])
