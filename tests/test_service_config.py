import unittest
from unittest.mock import patch

from tools import service_config as sc


class ServiceConfigChecks(unittest.TestCase):
    def setUp(self):
        base = {'CONFIG_LOCALVERSION': '"-android16-6-plk110-ct11bpx-4k"',
                'CONFIG_SYSTEM_TRUSTED_KEYS': '""', 'CONFIG_VLAN_8021Q': 'm', 'CONFIG_CC_VERSION_TEXT': '"clang=19"'}
        control = patch.object(sc, 'BASE', sc.digest(base))
        control.start()
        self.addCleanup(control.stop)
        self.base = '\n'.join(f'{k}={v}' for k, v in base.items())

    def test_all_declared_variants(self):
        for profile, additions in sc.ADDITIONS.items():
            text = self.base.replace('ct11bpx', profile)
            if profile in ('ct11gki', 'ct11oki'):
                text = text.replace('CONFIG_SYSTEM_TRUSTED_KEYS=""',
                                    'CONFIG_SYSTEM_TRUSTED_KEYS="gki-16372235.pem"')
            for name, value in additions.items():
                text += f'\nCONFIG_{name}={value}'
            with self.subTest(profile=profile):
                sc.verify(profile, text)
                if profile in ('ct11gki', 'ct11oki'):
                    with self.assertRaises(ValueError):
                        sc.verify(profile, text.replace('gki-16372235.pem', 'other.pem'))
                with self.assertRaises(ValueError):
                    sc.verify(profile, text.replace('8021Q=m', '8021Q=y'))
                with self.assertRaises(ValueError):
                    sc.verify(profile, text + '\nCONFIG_UNRELATED=0')

    def test_numeric_and_release_drift(self):
        for key, new in [('IP_SET_MAX', '512'), ('IP_VS_TAB_BITS', '10'),
                         ('IP_VS_PROTO_TCP', 'm'), ('LOCALVERSION', '"other"')]:
            options = {**sc.ADDITIONS['ct11ipvs'], key: new}
            text = self.base.replace('ct11bpx', 'ct11ipvs')
            text += ''.join(f'\nCONFIG_{k}={v}' for k, v in options.items())
            with self.subTest(key=key), self.assertRaises(ValueError):
                sc.verify('ct11ipvs', text)

    def test_missing_duplicate_and_malformed(self):
        for text in [self.base.replace('ct11bpx', 'wrong'), self.base + '\nCONFIG_VLAN_8021Q=m',
                     self.base + '\nCONFIG_MISSING', self.base.splitlines()[0]]:
            with self.assertRaises(ValueError):
                sc.verify('ct11bpx', text)
