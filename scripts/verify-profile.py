"""Reject cross-contamination of the independent Kconfig experiments."""
import sys
from pathlib import Path

GROUPS = {
    'ct2': 'DEVTMPFS TMPFS_POSIX_ACL TMPFS_XATTR BRIDGE_NETFILTER MACVLAN IPVLAN VXLAN IP6_NF_NAT IP6_NF_TARGET_MASQUERADE NETFILTER_XT_MATCH_ADDRTYPE NETFILTER_XT_MATCH_CGROUP NETFILTER_XT_MATCH_PHYSDEV NETFILTER_XT_TARGET_CHECKSUM',
    'ct3': 'CGROUP_PIDS CGROUP_DEVICE',
    'ct4p': 'PID_NS',
    'ct4u': 'USER_NS',
    'ct5m': 'POSIX_MQUEUE IPC_NS',
    'ct5s': 'SYSVIPC IPC_NS',
}


def check(profile, text):
    groups = {key: set(value.split()) for key, value in GROUPS.items()}
    all_keys = set.union(*groups.values())
    groups.update(ct0=set(), ct1=all_keys,
                  ct2b={'BRIDGE_NETFILTER', 'NETFILTER_XT_MATCH_PHYSDEV'},
                  ct2v={'MACVLAN', 'IPVLAN', 'VXLAN'},
                  ct3p={'CGROUP_PIDS'}, ct3d={'CGROUP_DEVICE'})
    groups['ct6'] = groups['ct4p'] | groups['ct4u'] | groups['ct5m']
    groups['ct6f'] = groups['ct6'] | (groups['ct2'] - groups['ct2b'] - groups['ct2v'])
    groups['ct2m'] = {'MACVLAN'}
    groups['ct2i'] = {'IPVLAN'}
    groups['ct2x'] = {'VXLAN'}
    groups['ct6fs'] = groups['ct6'] | {'DEVTMPFS', 'TMPFS_XATTR', 'TMPFS_POSIX_ACL'}
    groups['ct6nat'] = groups['ct6'] | {'IP6_NF_NAT', 'IP6_NF_TARGET_MASQUERADE'}
    groups['ct6xt'] = groups['ct6'] | {'NETFILTER_XT_MATCH_ADDRTYPE', 'NETFILTER_XT_MATCH_CGROUP', 'NETFILTER_XT_TARGET_CHECKSUM'}
    groups['ct7'] = groups['ct6f'] | {'MACVLAN', 'VXLAN'}
    groups['ct7s'] = groups['ct7'] | {'SYSVIPC'}
    groups['ct7i'] = groups['ct7'] | {'IPVLAN'}
    groups['ct7si'] = groups['ct7s'] | {'IPVLAN'}
    groups['ct7ip'] = {'IPVLAN'}
    groups['ct7b'] = {'BRIDGE_NETFILTER'}
    groups['ct7l'] = {'NET_L3_MASTER_DEV'}
    groups['ct8f'] = groups['ct8fp'] = {'NETFILTER_FAMILY_BRIDGE'}
    groups['ct8bp'] = groups['ct8f'] | groups['ct7b']
    groups['ct9f'] = groups['ct8fp']
    groups['ct9e'] = groups['ct9p'] = groups['ct9bp'] = groups['ct8bp']
    groups['ct10b'] = groups['ct9bp']
    groups['ct10i'] = groups['ct7i'] | groups['ct10b']
    groups['ct10ip'] = groups['ct10i'] | {'NETFILTER_XT_MATCH_PHYSDEV'}
    groups['ct11r'] = groups['ct11p'] = groups['ct7i'] | {'CGROUP_PIDS'}
    groups['ct11bpx'] = groups['ct10ip'] | {'CGROUP_PIDS'}
    groups['ct11bp'] = groups['ct10i'] | {'CGROUP_PIDS'}
    sets = set('IP_SET IP_SET_HASH_IP IP_SET_HASH_NET IP_SET_HASH_IPPORT IP_SET_HASH_NETPORT NETFILTER_XT_SET'.split())
    recent = {'NETFILTER_XT_MATCH_RECENT'}
    groups['ct11set'] = groups['ct11bpx'] | sets
    groups['ct11recent'] = groups['ct11bpx'] | recent
    groups['ct11svc'] = groups['ct11bpx'] | sets | recent
    groups['ct11oki'] = groups['ct11gki'] = groups['ct11frame'] = groups['ct11fit'] = groups['ct11priv'] = groups['ct11tail'] = groups['ct11svc']
    ipvs = set('IP_VS IP_VS_PROTO_TCP IP_VS_PROTO_UDP IP_VS_RR IP_VS_NFCT'.split())
    vlan = {'BRIDGE_VLAN_FILTERING'}
    groups['ct11ipvs'] = groups['ct11svc'] | ipvs
    groups['ct11vlan'] = groups['ct11svc'] | vlan
    groups['ct11edge'] = groups['ct11svc'] | ipvs | vlan
    if profile.startswith('ct11'):
        all_keys.update(ipvs | vlan)
        all_keys.update(sets | recent)
        all_keys.update({'CGROUP_DEBUG', 'CGROUP_MISC', 'CGROUP_RDMA', 'CGROUP_HUGETLB',
                         'CGROUP_PERF', 'NETFILTER_FAMILY_BRIDGE', 'NF_TABLES',
                         'BRIDGE_NF_EBTABLES', 'NF_CONNTRACK_BRIDGE'})
        for key in ('CGROUPS', 'CPUSETS', 'CGROUP_SCHED', 'CGROUP_CPUACCT', 'BLK_CGROUP',
                    'MEMCG', 'CGROUP_FREEZER', 'CGROUP_NET_CLASSID', 'CGROUP_NET_PRIO',
                    'CGROUP_BPF', *groups[profile]):
            if f'CONFIG_{key}=y' not in text.splitlines():
                raise ValueError(f'{profile}: expected built-in {key}')
    if profile.startswith(('ct9', 'ct10', 'ct11')):
        if 'CONFIG_XFRM=y' not in text.splitlines():
            raise ValueError(f'{profile}: missing XFRM')
        all_keys.update({'NET_TC_SKB_EXT', 'MPTCP', 'MCTP_FLOWS'})
    if profile.startswith(('ct8', 'ct9', 'ct10')) or profile in ('ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        all_keys.update({'NETFILTER_FAMILY_BRIDGE', 'BRIDGE_NF_EBTABLES',
                         'NF_TABLES', 'NF_CONNTRACK_BRIDGE'})
        for key in ('BRIDGE', 'NETFILTER', 'SKB_EXTENSIONS', 'NET_NS', *groups[profile]):
            if f'CONFIG_{key}=y' not in text.splitlines():
                raise ValueError(f'{profile}: expected built-in {key}')
    if profile.startswith(('ct7', 'ct8', 'ct9', 'ct10', 'ct11')):
        all_keys.update({'IPVLAN_L3S', 'NET_L3_MASTER_DEV'})
    wanted = groups[profile]
    enabled = {line[7:-2] for line in text.splitlines()
               if line.startswith('CONFIG_') and line.endswith(('=y', '=m'))}
    if enabled & all_keys != wanted:
        raise ValueError(f'{profile}: unexpected={(enabled & all_keys) - wanted}, missing={wanted - enabled}')


if __name__ == '__main__':
    check(sys.argv[1], Path(sys.argv[2]).read_text())
