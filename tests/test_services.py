from pathlib import Path
import runpy
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / 'scripts/verify-profile.py'))['check']
SETS = set('IP_SET IP_SET_HASH_IP IP_SET_HASH_NET IP_SET_HASH_IPPORT IP_SET_HASH_NETPORT NETFILTER_XT_SET'.split())
RECENT = {'NETFILTER_XT_MATCH_RECENT'}
IPVS = set('IP_VS IP_VS_PROTO_TCP IP_VS_PROTO_UDP IP_VS_RR IP_VS_NFCT'.split())
VLAN = {'BRIDGE_VLAN_FILTERING'}
PROFILES = {'ct11bpx': set(), 'ct11recent': RECENT, 'ct11set': SETS, 'ct11svc': SETS | RECENT, 'ct11tail': SETS | RECENT, 'ct11priv': SETS | RECENT, 'ct11fit': SETS | RECENT, 'ct11frame': SETS | RECENT, 'ct11gki': SETS | RECENT, 'ct11oki': SETS | RECENT,
            'ct11ipvs': SETS | RECENT | IPVS, 'ct11vlan': SETS | RECENT | VLAN,
            'ct11edge': SETS | RECENT | IPVS | VLAN}


def fragment(name):
    return (ROOT / 'config' / (name + '.fragment')).read_text()


class ServiceMatrix(unittest.TestCase):
    def test_only_service_features_change(self):
        for name, additions in PROFILES.items():
            with self.subTest(profile=name):
                lines = fragment(name).replace(name, 'ct11bpx').splitlines()
                expected = fragment('ct11bpx').splitlines() + ['CONFIG_' + k + '=y' for k in additions]
                if name in ('ct11gki', 'ct11oki'):
                    expected.append('CONFIG_SYSTEM_TRUSTED_KEYS="gki-16372235.pem"')
                self.assertCountEqual(lines, expected)

    def test_same_patch_order_and_own_fragment(self):
        for name in PROFILES:
            with self.subTest(profile=name):
                cmd = '''set -eu
root=$PWD
PROFILE=$1
source scripts/profile.sh
printf '%s\\n' "${fragments[@]}" "${patches[@]}"
'''
                result = subprocess.check_output(['bash', '-c', cmd, 'profile', name], cwd=ROOT, text=True)
                gki, local, *patches = result.splitlines()
                self.assertEqual(Path(gki), ROOT / 'config/gki.fragment')
                self.assertEqual(Path(local), ROOT / 'config' / (name + '.fragment'))
                self.assertEqual([int(Path(p).name[:4]) for p in patches], [1, 3, 5, 6, 7, 8, 9] + ([11, 12, 13, 14, 15] if name == "ct11oki" else [11, 12, 13, 14] if name == "ct11gki" else [11, 12, 13] if name == "ct11frame" else [11, 12] if name == "ct11fit" else [10, 11] if name == "ct11priv" else [10] if name == "ct11tail" else []))

    def test_no_cross_profile_modules(self):
        keys = ('CGROUPS CPUSETS CGROUP_SCHED CGROUP_CPUACCT BLK_CGROUP MEMCG CGROUP_FREEZER '
                'CGROUP_NET_CLASSID CGROUP_NET_PRIO CGROUP_BPF XFRM BRIDGE NETFILTER SKB_EXTENSIONS NET_NS')
        base = ''.join(f'CONFIG_{key}=y\n' for key in keys.split())
        for name, selected in PROFILES.items():
            valid = base + fragment(name)
            check(name, valid)
            for key in SETS | RECENT | IPVS | VLAN:
                line = f'CONFIG_{key}='
                for bad in ([valid.replace(line + 'y', line + 'm'), valid.replace(line + 'y', '')]
                            if key in selected else [valid + line + 'y', valid + line + 'm']):
                    with self.subTest(profile=name, key=key), self.assertRaises(ValueError):
                        check(name, bad)
