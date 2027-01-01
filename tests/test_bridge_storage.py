import runpy
import subprocess
import unittest
from pathlib import Path

from tools.bridge_layout import extensions

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / 'scripts/verify-profile.py'))['check']


class BridgeStorage(unittest.TestCase):
    def test_prefix_is_explicit(self):
        ids = (('SKB_EXT_SEC_PATH', 0), ('SKB_EXT_BRIDGE_NF', 1), ('SKB_EXT_NUM', 2))
        types = {1: (6, 'skb_ext_id', 4, ids), 2: (3, '', 1, (11, 12)),
                 3: (4, 'skb_ext', 8, (('offset', 32, 0, 2),))}
        self.assertEqual(extensions(types, prefix=True)['SKB_EXT_SEC_PATH'], 0)
        with self.assertRaises(ValueError):
            extensions(types)
        with self.assertRaises(ValueError):
            extensions(types | {2: (3, '', 2, (11, 12))}, prefix=True)
        moved = (('SKB_EXT_BRIDGE_NF', 0), ('SKB_EXT_SEC_PATH', 1), ('SKB_EXT_NUM', 2))
        with self.assertRaises(ValueError):
            extensions(types | {1: (6, 'skb_ext_id', 4, moved)}, prefix=True)

    def test_profiles(self):
        base = ''.join(f'CONFIG_{key}=y\n' for key in
                       ('BRIDGE', 'NETFILTER', 'SKB_EXTENSIONS', 'NET_NS', 'XFRM'))
        for profile, series in [('ct9f', [4, 5, 6]), ('ct9e', [5, 7]),
                                ('ct9p', [5, 7, 8]), ('ct9bp', [5, 6, 7, 8])]:
            text = base + (ROOT / 'config' / f'{profile}.fragment').read_text()
            check(profile, text)
            for extra in ('MPTCP', 'NET_TC_SKB_EXT', 'MCTP_FLOWS', 'SYSVIPC'):
                with self.assertRaises(ValueError):
                    check(profile, text + f'CONFIG_{extra}=y\n')
            with self.assertRaises(ValueError):
                check(profile, text.replace('CONFIG_XFRM=y', ''))
            output = subprocess.check_output([
                'bash', '-ec', 'root=$PWD; PROFILE=$1; source scripts/profile.sh; '
                'printf "%s\\n" "${patches[@]}"', '_', profile], cwd=ROOT, text=True)
            self.assertEqual([int(Path(p).name[:4]) for p in output.splitlines()], series)
