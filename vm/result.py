"""Validate guest test markers. Process exit alone is not a pass."""
from pathlib import Path
import re
import sys


def validate(profile, text, status):
    if profile not in ('ct7i', 'ct10b', 'ct10i', 'ct10ip', 'ct11r', 'ct11p', 'ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        raise ValueError('unexpected profile')
    markers = [s for s in text.splitlines() if s.startswith('PLK_')]
    for s in markers:
        print(s[:300])
    expected = ['cgroup2', 'isolated-bridge']
    if profile != 'ct10b':
        expected[:0] = ['userns-map', 'pidns-proc', 'posix-ipc', 'binderfs-lifecycle', 'tmpfs-overlay-xattr']
    if profile.startswith('ct11'):
        expected[-1:-1] = ['layered-root', 'resource-limits', 'pids-limits', 'pids-race', 'pids-rebind', 'device-policy-v2', 'ipv4-nat', 'routed-nat', 'vxlan-isolation', 'tenant-links']
        if text.splitlines().count('PLK_PIDS scopes=8 denied=8 permitted=8 migrations=16') != 1:
            raise ValueError('missing PIDS accounting evidence')
    if profile in ('ct11set', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        expected[-1:-1] = ['ipset-lifecycle', 'ipset-traffic']
    clamps = []
    if profile in ('ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
        expected.insert(expected.index('pids-limits'), 'cpu-clamp')
        clamps = ['PLK_CLAMP min=256 max=1024', 'PLK_CLAMP min=0 max=512', 'PLK_CLAMP min=0 max=1024']
        if profile in ('ct11frame', 'ct11gki', 'ct11oki'):
            clamps[1:1] = ['PLK_CLAMP min=244 max=1024', 'PLK_CLAMP min=508 max=1024',
                           'PLK_CLAMP min=512 max=512', 'PLK_CLAMP min=0 max=512',
                           'PLK_CLAMP min=256 max=512']
            clamps[6:6] = ['PLK_CLAMP min=508 max=512', 'PLK_CLAMP min=256 max=512'] * 5
    if profile in ('ct11gki', 'ct11oki'):
        clamps += [f'PLK_CLAMP min={low} max={high}' for low, high in (
            (100, 1024), (122, 1024), (337, 1024), (337, 1024), (512, 512),
            (0, 512), (256, 512), (508, 512), (256, 512), (0, 1024))]
        clamps[-1:-1] = ['PLK_CLAMP min=337 max=512', 'PLK_CLAMP min=256 max=512'] * 8 + [
            'PLK_CLAMP min=508 max=512', 'PLK_CLAMP min=256 max=512']
    oki = []
    if profile == 'ct11oki':
        oki = ['PLK_OKI vectors=14 invalid=6 cycles=256 restored=256']
        clamps[-1:-1] = [f'PLK_CLAMP min={value} max=512' for value in
                         (508, 184, 184, 244, 508, 122, 400, 400, 500, 122, 400, 122, 512, 500, 256)]
        for value in (184, 400, 500, 400):
            clamps[-1:-1] = [f'PLK_CLAMP min={value} max=512', 'PLK_CLAMP min=256 max=512']
    render = ['PLK_RENDER windows=4 end=1 native=1 expired=1 background=1'] if profile == 'ct11oki' else []
    if [s for s in markers if s.startswith('PLK_RENDER')] != render:
        raise ValueError('missing renderer session evidence')
    if [s for s in markers if s.startswith('PLK_OKI')] != oki:
        raise ValueError('missing or inconsistent Qualcomm frame-window checks')
    handoff = ['PLK_COLOROS simulated=8 restored=8 heartbeat_timeout=1'] if profile in ('ct11gki', 'ct11oki') else []
    if [s for s in markers if s.startswith('PLK_COLOROS')] != handoff:
        raise ValueError('invalid ColorOS handoff evidence')
    scene = ['PLK_SCENE entries=5 restored=5 pid=1 background=1 native=1 stale=1 buffered=1'] if profile in ('ct11frame', 'ct11gki', 'ct11oki') else []
    if [s for s in markers if s.startswith('PLK_SCENE')] != scene:
        raise ValueError('invalid frame scene handoff')
    if [s for s in markers if s.startswith('PLK_CLAMP')] != clamps:
        raise ValueError('wrong effective utilization clamps after migration')
    roots = [s for s in markers if s.startswith('PLK_ROOT')]
    root = 'PLK_ROOT pivot=1 pid1=1 hidden=2 lower_intact=2 persisted=1 readonly=1'
    if roots != ([root] if 'layered-root' in expected else []):
        raise ValueError('missing or inconsistent layered root evidence')
    queued = [s for s in markers if s.startswith('PLK_QUEUE')]
    if profile in ('ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
        expected.insert(-1, 'bridge-queue')
    if queued != (['PLK_QUEUE held=4 physical_pairs=4 dropped=2 reinjected=2'] if 'bridge-queue' in expected else []):
        raise ValueError('unexpected bridge queue evidence')
    limits = [s for s in markers if s.startswith('PLK_LIMIT')]
    budget = 'PLK_LIMIT cpu_throttled=1 memory_high=1 oom_kill=0 frozen=1 resumed=1 drained=1'
    if limits != ([budget] if 'resource-limits' in expected else []):
        raise ValueError('unexpected CPU, memory or freezer evidence')
    masq = [s for s in text.splitlines() if s.startswith('PLK_MASQ')]
    if masq != (['PLK_MASQ translated=3 restored=3 bypass=3'] if 'routed-nat' in expected else []):
        raise ValueError('unexpected or missing routed NAT counts')
    links = [s for s in markers if s.startswith('PLK_LINK')]
    types = ('macvlan-bridge', 'ipvlan-l2') if 'tenant-links' in expected else ()
    if links != [f'PLK_LINK type={link} forward=4 reverse=4' for link in types]:
        raise ValueError('unexpected or missing MACVLAN/IPVLAN traffic')
    tunnels = [s for s in text.splitlines() if s.startswith('PLK_VXLAN')]
    expected_tunnels = ['PLK_VXLAN vnis=2 unicast=4 broadcast=4 cross_delivery=0']
    if tunnels != (expected_tunnels if 'vxlan-isolation' in expected else []):
        raise ValueError('unexpected or missing VXLAN isolation evidence')
    sets = [s for s in text.splitlines() if s.startswith('PLK_SET')]
    if sets != (['PLK_SET probes=6 drops=2 delivered=4 removed=2'] if 'ipset-traffic' in expected else []):
        raise ValueError('unexpected or missing set traffic counts')
    if profile in ('ct11ipvs', 'ct11edge'):
        expected.insert(-1, 'ipvs-services')
    ipvs = [s for s in text.splitlines() if s.startswith('PLK_IPVS')]
    protocols = ('tcp', 'udp') if 'ipvs-services' in expected else ()
    if ipvs != [f'PLK_IPVS proto={p} scheduler=rr backend=1 removed=1 services=0' for p in protocols]:
        raise ValueError('missing or inconsistent IPVS backend evidence')
    if profile in ('ct11vlan', 'ct11edge'):
        expected.insert(-1, 'bridge-vlan')
    if profile in ('ct11gki', 'ct11oki'):
        expected.insert(0, 'gki-libarc4')
        expected.append('android-frame-v1')
    if status or re.search(r'Kernel panic|BUG:|Oops:|WARNING: CPU:|KASAN:|PLK_ERROR|Call trace:', text):
        raise ValueError(f'abnormal kernel or emulator status: {status}')
    if not markers or markers[0] != f'PLK_BOOT 6.12.69-android16-6-plk110-{profile}-4k':
        raise ValueError('wrong or missing guest boot marker')
    controllers = 'PLK_CONTROLLERS cpuset cpu io memory' + (' pids' if profile.startswith('ct11') else '')
    if [s for s in markers if s.startswith('PLK_CONTROLLERS')] != [controllers]:
        raise ValueError('cgroup v2 controller list changed')
    if [s for s in markers if s.startswith('PLK_TEST ')] != [f'PLK_TEST {s} PASS' for s in expected]:
        raise ValueError('guest tests failed, missing or duplicated')
    race = ['PLK_RACE rounds=32 denied=32 permitted=32 migrations=160 drained=32']
    if [s for s in markers if s.startswith('PLK_RACE')] != (race if profile.startswith('ct11') else []):
        raise ValueError('unexpected or missing contention evidence')
    rebind = ['PLK_REBIND busy=4 legacy_denied=4 restored=4']
    if [s for s in markers if s.startswith('PLK_REBIND')] != (rebind if profile.startswith('ct11') else []):
        raise ValueError('unexpected or missing rebind evidence')
    filtering = int(profile not in ('ct7i', 'ct11r', 'ct11p'))
    phys = int(profile in ('ct10ip', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'))
    match = 'physdev' if phys else 'ipv4'
    network = []
    for i in range(4):
        network.append(f'PLK_NET cycle={i} udp=32 forwarded={32 * filtering} physdev_registered={phys}')
        network.append(f'PLK_MTU cycle={i} ipv6=2 df_rejected=2 ipv4_reassembled=2')
        if profile in ('ct11recent', 'ct11svc', 'ct11tail', 'ct11priv', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
            network.append(f'PLK_RECENT cycle={i} src={1 + i % 2} entries=1')
        network.append(f'PLK_RULE cycle={i} src={1 + i % 2} match={match} drops={filtering} '
                       f'accepted={filtering} delivered={2 - filtering}')
    if [s for s in markers if s.startswith(('PLK_NET', 'PLK_RULE', 'PLK_RECENT', 'PLK_MTU'))] != network:
        raise ValueError('bridge control/counters failed')
    if len(markers) != (3 + len(expected) + len(network) + len(sets) + len(masq)
                        + len(render) + len(oki) + len(handoff) + len(scene) + len(clamps) + len(queued) + len(roots) + len(limits) + len(ipvs) + len(tunnels) + len(links) + 3 * int(profile.startswith('ct11'))):
        raise ValueError('unexpected or duplicate guest marker')
    if markers[-1] != f'PLK_DONE {profile} failures=0':
        raise ValueError('guest did not finish cleanly')


if __name__ == '__main__':
    log = Path(sys.argv[2]).read_text(errors='replace')
    try:
        validate(sys.argv[1], log, int(sys.argv[3]))
    except ValueError:
        for line in log.splitlines()[-65:]:
            print('guest |', line[:220])
        raise
