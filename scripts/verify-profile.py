"""Reject cross-contamination of the independent Kconfig experiments."""
import sys
from pathlib import Path

GROUPS = {
    'ct2': 'DEVTMPFS TMPFS_POSIX_ACL TMPFS_XATTR BRIDGE_NETFILTER MACVLAN IPVLAN VXLAN IP6_NF_NAT NETFILTER_XT_MATCH_ADDRTYPE NETFILTER_XT_MATCH_CGROUP NETFILTER_XT_MATCH_PHYSDEV NETFILTER_XT_TARGET_CHECKSUM',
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
    wanted = groups[profile]
    enabled = {line[7:-2] for line in text.splitlines()
               if line.startswith('CONFIG_') and line.endswith(('=y', '=m'))}
    if enabled & all_keys != wanted:
        raise ValueError(f'{profile}: unexpected={(enabled & all_keys) - wanted}, missing={wanted - enabled}')


if __name__ == '__main__':
    check(sys.argv[1], Path(sys.argv[2]).read_text())
