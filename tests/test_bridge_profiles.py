import runpy
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / 'scripts/verify-profile.py'))['check']


class BridgeProfiles(unittest.TestCase):
    def test_isolation(self):
        base = ''.join(f'CONFIG_{key}=y\n' for key in
                       ('BRIDGE', 'NETFILTER', 'SKB_EXTENSIONS', 'NET_NS'))
        for profile in ('ct8f', 'ct8fp', 'ct8bp'):
            text = base + (ROOT / 'config' / f'{profile}.fragment').read_text()
            check(profile, text)
            for key in ('NETFILTER_FAMILY_BRIDGE', 'NET_NS', 'BRIDGE', 'SKB_EXTENSIONS'):
                with self.assertRaises(ValueError):
                    check(profile, text.replace(f'CONFIG_{key}=y', f'CONFIG_{key}=m'))
            for extra in ('NF_TABLES', 'BRIDGE_NF_EBTABLES', 'NETFILTER_XT_MATCH_PHYSDEV',
                          'NET_L3_MASTER_DEV', 'NF_CONNTRACK_BRIDGE', 'SYSVIPC', 'PID_NS'):
                with self.assertRaises(ValueError):
                    check(profile, text + f'CONFIG_{extra}=y\n')
            with self.assertRaises(ValueError):
                if profile == 'ct8bp':
                    check(profile, text.replace('CONFIG_BRIDGE_NETFILTER=y', ''))
                else:
                    check(profile, text + 'CONFIG_BRIDGE_NETFILTER=y\n')
