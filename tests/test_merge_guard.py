from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import patch

from tools import merge_guard as guard

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / 'scripts/verify-profile.py'))['check']


class Combining(unittest.TestCase):
    def test_input_isolation(self):
        base = ''.join('CONFIG_' + k + '=y\n' for k in
                       ['BRIDGE', 'NETFILTER', 'NET_NS', 'XFRM', 'SKB_EXTENSIONS'])
        for profile in ('ct10b', 'ct10i', 'ct10ip'):
            cfg = base + (ROOT / 'config' / (profile + '.fragment')).read_text()
            check(profile, cfg)
            for key in ['SYSVIPC', 'CGROUP_DEVICE', 'CGROUP_PIDS', 'NF_TABLES',
                        'NET_L3_MASTER_DEV', 'IPVLAN_L3S', 'MPTCP']:
                with self.assertRaises(ValueError):
                    check(profile, cfg + 'CONFIG_' + key + '=y\n')
            for key in ['BRIDGE_NETFILTER', 'NETFILTER_FAMILY_BRIDGE',
                        'NETFILTER_XT_MATCH_PHYSDEV', 'IPC_NS']:
                line = 'CONFIG_' + key + '=y\n'
                with self.assertRaises(ValueError):
                    check(profile, cfg.replace(line, '') if line in cfg else cfg + line)
            applied = subprocess.check_output([
                'bash', '-ec', 'root=$PWD; PROFILE=$1; source scripts/profile.sh; '
                'printf "%s\\n" "${patches[@]}"', '_', profile], cwd=ROOT, text=True)
            expected = ([] if profile == 'ct10b' else [1, 3]) + [5, 6, 7, 8]
            self.assertEqual([int(Path(p).name[:4]) for p in applied.splitlines()], expected)

    def test_all_three_digests(self):
        ex = {'b': (1, 'EXPORT_SYMBOL_GPL', ('test',)), 'a': (2, 'EXPORT_SYMBOL', ())}
        imp = {'a': 2}
        layout = {'skb_ext': 8}
        ctl = (guard.digest(ex), guard.digest(imp))
        with patch.dict(guard.CONTROLS, {'ct7i': ctl}), patch.object(guard, 'BRIDGE', guard.digest(layout)):
            self.assertTrue(all(guard.compare('ct10ip', dict(reversed(list(ex.items()))),
                                              imp, layout).values()))
            changed = guard.compare('ct10i', ex | {'b': (1, 'EXPORT_SYMBOL_GPL', ())},
                                    {'a': 3}, {'skb_ext': 16})
            self.assertFalse(any(changed.values()))
            with self.assertRaises(KeyError):
                guard.compare('ct7i', ex, imp, layout)
