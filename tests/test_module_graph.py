import tempfile
import unittest
from pathlib import Path

from tools.module_graph import inventory, variants, resolve, live_snapshot


class GraphTests(unittest.TestCase):
    def test_no_union_of_incompatible_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'imports', Path(tmp)/'exports'
            a.write_text(''.join(f'1\tmodule_layout\t{p}.ko\n' for p in
                                 ('boot/a-b', 'vendor/a_b', 'system/a_b', 'vendor/c')) +
                         '2\ts\tvendor/c.ko\n')
            b.write_text('2\ts\tboot/a-b.ko\n2\ts\tvendor/a_b.ko\n3\tt\tsystem/a_b.ko\n')
            groups = inventory(a, b, {'boot', 'vendor', 'system'})
            results = [resolve(m, {'module_layout': (1,)}) for _, m in variants(groups)]
            self.assertEqual([v['resolved'] for v in results], [2, 1])
            self.assertEqual([v['missing'] for v in results], [0, 1])

    def test_cycles_and_transitive_failure(self):
        m = {'a': ({('z', 2)}, {('x', 1)}), 'b': ({('x', 1)}, {('z', 2)})}
        self.assertEqual(resolve(m, {})['pending'], 2)
        m['a'] = ({('k', 1)}, {('x', 1)})
        r = resolve(m, {'k': (3,)})
        self.assertEqual((r['direct'], r['pending'], r['conflicts']), (1, 1, 1))

    def test_duplicate_export_even_when_crc_agrees(self):
        m = {'a': (set(), {('x', 1)}), 'b': (set(), {('x', 1)})}
        self.assertEqual(resolve(m, {})['direct'], 2)
        self.assertEqual(resolve({'a': m['a']}, {'x': (1,)})['collisions'], 1)

    def test_live_edges(self):
        snap = live_snapshot(['a 7 1 b,[permanent], Live', 'b 5 0 - Live', 'c 1 0 - Live'])
        m = {'a': (set(), {('x', 1)}), 'b': ({('x', 1)}, set())}
        r = resolve(m, {}, snap)
        self.assertEqual((r['agreed'], r['unlisted'], r['unexpected'], r['absent']), (1, 1, 0, 0))
        r = resolve(m, {}, (snap[0], {('a', 'b')}))
        self.assertEqual((r['unexpected'], r['absent']), (1, 1))

    def test_unstable_snapshot(self):
        for data in ([], ['a 7 1 b, Live'], ['a 7 0 - Loading'], ['a 7 0 - Live'] * 2):
            with self.assertRaises(ValueError):
                live_snapshot(data)
