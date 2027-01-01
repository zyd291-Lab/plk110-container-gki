import unittest

from tools.abi_delta import classify, compare


class DeltaTests(unittest.TestCase):
    def test_same_count_different_members_and_values(self):
        a = {'x': (1, 'G', ()), 'y': (2, 'G', ()), 'z': (0, 'G', ())}
        b = {'x': (3, 'G', ()), 'y': (0, 'G', ()), 'z': (4, 'G', ())}
        needs = {(name, 0) for name in a}
        result = compare(a, b, classify(a, needs, {})['mismatch'],
                         classify(b, needs, {})['mismatch'])
        self.assertEqual(result['shared_mismatch'], 1)
        self.assertEqual(result['shared_different_crc'], 1)
        self.assertEqual(result['target_only'], 1)
        self.assertEqual(result['control_only'], 1)
        self.assertEqual(result['changed_crc'], 3)

    def test_module_candidate_never_hides_kernel_conflict(self):
        needs = {(c, 1) for c in 'abcdef'}
        groups = classify({'a': (2, 'G', ()), 'b': (1, 'G', ())}, needs,
                          {'a': {1}, 'c': {1}, 'd': {1, 2}, 'e': {2}})
        for name, category in zip('abcdef', ('mismatch', 'match', 'candidate',
                                              'ambiguous', 'module_mismatch', 'unknown')):
            self.assertEqual(groups[category], {(name, 1)})

    def test_equal_crc_different_namespace(self):
        report = compare({'n': (1, 'G', ('NS',))}, {'n': (1, 'G', ())}, set(), set())
        self.assertEqual(report['changed_kind_or_ns'], 1)
        self.assertEqual(report['changed_crc'], 0)
