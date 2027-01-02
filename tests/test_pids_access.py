from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tools.pids_access import inventory, KNOWN


class AccessChecks(unittest.TestCase):
    def test_direct_access(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path, slots in KNOWN.items():
                f = root / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text('/* cset->subsys[i] */\n' + ''.join(f'cset->subsys[{x}];\n' for x in slots))
            self.assertEqual(inventory(root, KNOWN), KNOWN)
            for name in ('subsys', 'nr_dying_subsys', 'e_cset_node', 'e_csets'):
                (root / 'extra.c').write_text(f'cset->{name}\n [ss->id];')
                with self.subTest(name=name), self.assertRaises(ValueError):
                    inventory(root, [*KNOWN, 'extra.c'])
            with self.assertRaises(ValueError):
                inventory(root, [])
