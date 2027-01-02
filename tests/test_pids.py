import io
from contextlib import redirect_stdout
from pathlib import Path
import runpy
import unittest
from tools import pids_guard
from vm.result import validate

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / 'scripts/verify-profile.py'))['check']


class PidsTest(unittest.TestCase):
    def test_controller_ids(self):
        ids = tuple((s + '_cgrp_id', i) for i, s in enumerate(pids_guard.IDS))
        expected = ids + (('CGROUP_SUBSYS_COUNT', 9),)
        table = {1: (6, 'cgroup_subsys_id', 4, expected)}
        self.assertEqual(pids_guard.verify_types(table, 9), expected)
        for bad in (ids, expected[:-2] + (('pids_cgrp_id', 7), expected[-1])):
            with self.assertRaises(ValueError):
                pids_guard.verify_types({1: (6, 'cgroup_subsys_id', 4, bad)}, 9)

    def test_all_five_array_widths(self):
        types = {1: (3, '', 8, (12, 13))}
        for idx, (name, fields) in enumerate(pids_guard.ARRAYS.items(), start=2):
            types[idx] = (4, name, 0, tuple((key, 0, 0, 1) for key in fields))
        pids_guard.verify_arrays(types, 8)
        for bad in ({1: (3, '', 9, (12, 13))}, {2: (4, 'css_set', 0, ())}):
            with self.assertRaises(ValueError):
                pids_guard.verify_arrays(types | bad, 8)

    def test_no_alias(self):
        keys = ('CGROUPS CPUSETS CGROUP_SCHED CGROUP_CPUACCT BLK_CGROUP MEMCG CGROUP_FREEZER '
                'CGROUP_NET_CLASSID CGROUP_NET_PRIO CGROUP_BPF XFRM BRIDGE NETFILTER SKB_EXTENSIONS NET_NS')
        base = ''.join(f'CONFIG_{key}=y\n' for key in keys.split())
        for p in ('ct11r', 'ct11p', 'ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail'):
            text = base + (ROOT / f'config/{p}.fragment').read_text()
            check(p, text)
            for key in ('CGROUP_PIDS', 'CGROUP_FREEZER', 'CGROUP_NET_PRIO', 'CGROUP_BPF'):
                with self.assertRaises(ValueError):
                    check(p, text.replace('CONFIG_' + key + '=y', ''))
            for key in ('CGROUP_DEVICE', 'CGROUP_DEBUG', 'CGROUP_PERF', 'SYSVIPC'):
                with self.assertRaises(ValueError):
                    check(p, text + 'CONFIG_' + key + '=y\n')

    def test_physdev_only(self):
        base = (ROOT / 'config/ct11bp.fragment').read_text()
        combo = (ROOT / 'config/ct11bpx.fragment').read_text()
        self.assertEqual(combo, base.replace('ct11bp', 'ct11bpx').replace(
            '# CONFIG_NETFILTER_XT_MATCH_PHYSDEV is not set', 'CONFIG_NETFILTER_XT_MATCH_PHYSDEV=y'))

    def test_no_pids_marker(self):
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, 'PIDS accounting'):
            validate('ct11p', 'PLK_TEST pids-limits PASS', 0)
