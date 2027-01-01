from pathlib import Path
import tempfile
import unittest

from tools.binder_matrix import imports, transitions
from tools.bridge_layout import extensions


class CrossChecks(unittest.TestCase):
    def test_exact_transition(self):
        records = {'module_layout': 1, '_Rold': 2, '_Rother': 3, '_Rmissing': 4}
        before = {'module_layout': (1,), '_Rnew': (2,)}
        after = {'module_layout': (1,), '_Rold': (2,), '_Rother': (9,)}
        self.assertEqual(transitions(records, before, after), {
            ('match', 'match'): 1, ('missing', 'match'): 1,
            ('missing', 'conflict'): 1, ('missing', 'missing'): 1})

    def test_mixed_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'modules.tsv'
            entry = '0x00000001\t_Rx\tsys/rust_binder.ko\n'
            f.write_text(entry + '0x00000003\t_Rx\taux.ko\n')
            self.assertEqual(imports(f), {'_Rx': 1})
            for extra in (entry, '0x00000002\t_Ry\talt/rust_binder.ko\n'):
                f.write_text(entry + extra)
                with self.assertRaises(ValueError):
                    imports(f)

    def test_extensions(self):
        ids = (('SKB_EXT_SEC_PATH', 0), ('SKB_EXT_NUM', 1))
        types = {1: (6, 'skb_ext_id', 4, ids), 2: (3, '', 1, (11, 12)),
                 3: (4, 'skb_ext', 8, (('offset', 32, 0, 2),))}
        self.assertEqual(extensions(types), {'SKB_EXT_SEC_PATH': 0})
        moved = (('SKB_EXT_BRIDGE_NF', 0), ('SKB_EXT_SEC_PATH', 1), ('SKB_EXT_NUM', 2))
        new = {1: (6, 'skb_ext_id', 4, moved), 2: (3, '', 2, (11, 12))}
        self.assertEqual(extensions(types | new)['SKB_EXT_SEC_PATH'], 1)
        for bad in ({1: new[1]}, {2: new[2]}, {4: new[1]}, {2: (1, 'u8', 1, ())}):
            with self.assertRaises(ValueError):
                extensions(types | bad)
