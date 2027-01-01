import unittest
from tools.binder_versions import inspect
from tools.task_gap import check_types


class BinderChecks(unittest.TestCase):
    def test_exact_only(self):
        imp = {'module_layout': 1, '_RcrateA': 5}
        exp = {'module_layout': (1,), '_RcrateB': (5,)}
        self.assertEqual(inspect(imp, exp), (['_RcrateA'], []))
        exp['_RcrateA'] = (4,)
        self.assertEqual(inspect(imp, exp), ([], ['_RcrateA']))
        exp['_RcrateA'] = (5,)
        self.assertEqual(inspect(imp, exp), ([], []))

    def test_empty(self):
        with self.assertRaises(ValueError):
            inspect({}, {})

    def test_gap_reference(self):
        t = {1: (4, 'task_struct', 5184, [('', 1344, 0, 2), ('', 1408, 0, 3)]),
             2: (5, '', 8, [('sysvsem', 0, 0, 4), ('__kabi_ignored71', 0, 0, 6)]),
             3: (5, '', 16, [('sysvshm', 0, 0, 5), ('__kabi_ignored72', 0, 0, 6)]),
             4: (4, 'sysv_sem', 8, [('undo_list', 0, 0, 7)]),
             5: (4, 'sysv_shm', 16, [('shm_clist', 0, 0, 8)]),
             6: (1, 'unsigned char', 1, ()), 7: (2, '', 9, ()),
             8: (4, 'list_head', 16, [('next', 0, 0, 10), ('prev', 64, 0, 10)]),
             9: (4, 'sem_undo_list', 24, ()), 10: (2, '', 8, ())}
        self.assertEqual(check_types(t), 1)
        for bad in ({7: (2, '', 8, ())}, {10: (2, '', 9, ())}, {3: t[2]},
                    {20: (4, 'task_struct', 5184, [])}):
            with self.assertRaises(ValueError):
                check_types(t | bad)
