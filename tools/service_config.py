#!/usr/bin/env python3
"""Check all assigned Kconfig values against the CT11BPX service control."""
import sys
from pathlib import Path

if __package__:
    from .merge_guard import digest
else:
    from merge_guard import digest

# CT11BPX, workflow 53238905158 attempt 1. All 2,378 assigned options.
BASE = 'b9736752aa27969a75180fa12f2e4dcd76aa6f23e64fc631edbbe6ce8b9d91b7'
SETS = dict(IP_SET='y', IP_SET_MAX='256', IP_SET_HASH_IP='y', IP_SET_HASH_NET='y',
            IP_SET_HASH_IPPORT='y', IP_SET_HASH_NETPORT='y', NETFILTER_XT_SET='y')
RECENT = {'NETFILTER_XT_MATCH_RECENT': 'y'}
IPVS = dict(IP_VS='y', IP_VS_PROTO_TCP='y', IP_VS_PROTO_UDP='y', IP_VS_RR='y', IP_VS_NFCT='y',
            IP_VS_TAB_BITS='12', IP_VS_SH_TAB_BITS='8', IP_VS_MH_TAB_INDEX='12')
VLAN = {'BRIDGE_VLAN_FILTERING': 'y'}
SERVICE = SETS | RECENT
ADDITIONS = {
    'ct11bpx': {}, 'ct11set': SETS, 'ct11recent': RECENT, 'ct11svc': SERVICE, 'ct11tail': SERVICE, 'ct11priv': SERVICE, 'ct11fit': SERVICE, 'ct11frame': SERVICE, 'ct11gki': SERVICE, 'ct11oki': SERVICE,
    'ct11ipvs': SERVICE | IPVS, 'ct11vlan': SERVICE | VLAN, 'ct11edge': SERVICE | IPVS | VLAN,
}


def verify(profile, text):
    values = {}
    for row in text.splitlines():
        if not row or row.startswith('#'):
            continue
        name, sep, value = row.partition('=')
        if not sep or not name.startswith('CONFIG_') or not value or name in values:
            raise ValueError('invalid or duplicate assignment: ' + name)
        values[name] = value
    if values.get('CONFIG_LOCALVERSION') != f'"-android16-6-plk110-{profile}-4k"':
        raise ValueError('incorrect local version')
    values['CONFIG_LOCALVERSION'] = '"-android16-6-plk110-ct11bpx-4k"'
    if profile in ('ct11gki', 'ct11oki'):
        if values.get('CONFIG_SYSTEM_TRUSTED_KEYS') != '"gki-16372235.pem"':
            raise ValueError('unexpected GKI certificate source')
        values['CONFIG_SYSTEM_TRUSTED_KEYS'] = '""'
    for key, expected in ADDITIONS[profile].items():
        if values.pop('CONFIG_' + key, None) != expected:
            raise ValueError('unexpected or missing option: ' + key)
    if digest(values) != BASE:
        raise ValueError('additional Kconfig differences from CT11BPX, compare kernel.config')


if __name__ == '__main__':
    verify(sys.argv[1], Path(sys.argv[2]).read_text())
    print('Service configuration matches CT11BPX plus declared changes:', sys.argv[1])
