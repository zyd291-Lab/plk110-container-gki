from contextlib import redirect_stdout
from io import StringIO
import unittest

from tools.sysvipc_delta import compare, report, signature


class SysvDelta(unittest.TestCase):
    def test_distinct_ids_remain_missing(self):
        x = '_RNvXs1Q_NtCabc8bindings12bindings_rawNtB6_7rb_rootNtNtCabc4core7default7Default7default'
        y = x.replace('s1Q_', 's1S_')
        self.assertEqual(signature(x)[1], signature(y)[1])
        self.assertIsNone(signature('_Rsome_other_name'))
        def build(name):
            imports = {'module_layout': 1, name: 2}
            return 'src', imports, {n: (v, 'GPL') for n, v in imports.items()}
        a, b = build(x), build(y)
        self.assertEqual(compare(a, b), ([x], [y], [], []))
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(report(a, b), 2)
            self.assertEqual(report(a, a), 0)
        self.assertEqual(output.getvalue().count('conflict: 1 1 0'), 2)

    def test_independent_changes(self):
        a = 'src', {}, {'x': (1, 'GPL'), 'y': (2, 'GPL')}
        b = 'src', {}, {'x': (2, 'GPL'), 'y': (2, 'EXPORT')}
        self.assertEqual(compare(a, b), ([], [], ['x'], ['y']))
        with self.assertRaises(ValueError):
            compare(a, ('other', {}, {}))
