from contextlib import redirect_stdout
import io
import unittest

from vm.result import validate
from vm.source import verify, MERGE, PIDS, REPO, BPX, SERVICES, TAIL, FIT


def trace(profile):
    lines = [f'PLK_BOOT 6.12.69-android16-6-plk110-{profile}-4k']
    if profile in ('ct11gki', 'ct11oki'):
        lines.append('PLK_TEST gki-libarc4 PASS')
    if profile != 'ct10b':
        lines.extend('PLK_TEST ' + key + ' PASS' for key in
                     ('userns-map', 'pidns-proc', 'posix-ipc', 'binderfs-lifecycle', 'tmpfs-overlay-xattr'))
    lines.append('PLK_CONTROLLERS cpuset cpu io memory' + (' pids' if profile.startswith('ct11') else ''))
    lines.append('PLK_TEST cgroup2 PASS')
    if profile.startswith('ct11'):
        lines.extend(['PLK_ROOT pivot=1 pid1=1 hidden=2 lower_intact=2 persisted=1 readonly=1', 'PLK_TEST layered-root PASS',
                      'PLK_LIMIT cpu_throttled=1 memory_high=1 oom_kill=0 frozen=1 resumed=1 drained=1',
                      'PLK_TEST resource-limits PASS', 'PLK_PIDS scopes=8 denied=8 permitted=8 migrations=16', 'PLK_TEST pids-limits PASS',
                      'PLK_RACE rounds=32 denied=32 permitted=32 migrations=160 drained=32', 'PLK_TEST pids-race PASS',
                      'PLK_REBIND busy=4 legacy_denied=4 restored=4', 'PLK_TEST pids-rebind PASS',
                      'PLK_TEST device-policy-v2 PASS', 'PLK_TEST ipv4-nat PASS',
                      'PLK_MASQ translated=3 restored=3 bypass=3', 'PLK_TEST routed-nat PASS',
                      'PLK_VXLAN vnis=2 unicast=4 broadcast=4 cross_delivery=0', 'PLK_TEST vxlan-isolation PASS',
                      'PLK_LINK type=macvlan-bridge forward=4 reverse=4', 'PLK_LINK type=ipvlan-l2 forward=4 reverse=4',
                      'PLK_TEST tenant-links PASS'])
    if profile in ('ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
        at = lines.index('PLK_TEST resource-limits PASS') + 1
        lines[at:at] = ['PLK_CLAMP min=256 max=1024', 'PLK_CLAMP min=0 max=512',
                        'PLK_CLAMP min=0 max=1024', 'PLK_TEST cpu-clamp PASS']
        if profile in ('ct11frame', 'ct11gki', 'ct11oki'):
            lines[at+1:at+1] = ['PLK_CLAMP min=244 max=1024', 'PLK_CLAMP min=508 max=1024',
                           'PLK_CLAMP min=512 max=512', 'PLK_CLAMP min=0 max=512',
                           'PLK_CLAMP min=256 max=512']
            lines[at+6:at+6] = ['PLK_CLAMP min=508 max=512', 'PLK_CLAMP min=256 max=512'] * 5 + [
                'PLK_SCENE entries=5 restored=5 pid=1 background=1 native=1 stale=1 buffered=1']
    if profile in ('ct11set', 'ct11svc', 'ct11tail', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
        lines.extend(['PLK_TEST ipset-lifecycle PASS', 'PLK_SET probes=6 drops=2 delivered=4 removed=2',
                      'PLK_TEST ipset-traffic PASS'])
    if profile in ('ct11ipvs', 'ct11edge'):
        lines.extend(f'PLK_IPVS proto={p} scheduler=rr backend=1 removed=1 services=0' for p in ('tcp', 'udp'))
        lines.append('PLK_TEST ipvs-services PASS')
    if profile in ('ct11vlan', 'ct11edge'):
        lines.append('PLK_TEST bridge-vlan PASS')
    if profile in ('ct11svc', 'ct11tail', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki'):
        lines.extend(['PLK_QUEUE held=4 physical_pairs=4 dropped=2 reinjected=2', 'PLK_TEST bridge-queue PASS'])
    delta = 0 if profile in ('ct7i', 'ct11p', 'ct11r') else 32
    phys = int(profile in ('ct10ip', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'))
    rule = 'drops=1 accepted=1 delivered=1' if delta else 'drops=0 accepted=0 delivered=2'
    match = 'physdev' if phys else 'ipv4'
    for n, src in enumerate([1, 2, 1, 2]):
        lines.append(f'PLK_NET cycle={n} udp=32 forwarded={delta} physdev_registered={phys}')
        lines.append(f'PLK_MTU cycle={n} ipv6=2 df_rejected=2 ipv4_reassembled=2')
        if profile in ('ct11recent', 'ct11svc', 'ct11tail', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge'):
            lines.append(f'PLK_RECENT cycle={n} src={src} entries=1')
        lines.append(f'PLK_RULE cycle={n} src={src} match={match} {rule}')
    lines.append('PLK_TEST isolated-bridge PASS')
    if profile in ('ct11gki', 'ct11oki'):
        lines.extend(['PLK_CLAMP min=100 max=1024', 'PLK_CLAMP min=122 max=1024',
                      'PLK_CLAMP min=337 max=1024', 'PLK_CLAMP min=337 max=1024',
                      'PLK_CLAMP min=512 max=512', 'PLK_CLAMP min=0 max=512',
                      'PLK_CLAMP min=256 max=512', 'PLK_CLAMP min=508 max=512',
                      'PLK_CLAMP min=256 max=512', 'PLK_CLAMP min=0 max=1024',
                      'PLK_TEST android-frame-v1 PASS'])
        lines[-2:-2] = ['PLK_CLAMP min=337 max=512', 'PLK_CLAMP min=256 max=512'] * 8 + [
            'PLK_CLAMP min=508 max=512', 'PLK_CLAMP min=256 max=512',
            'PLK_COLOROS simulated=8 restored=8 heartbeat_timeout=1']
    if profile == 'ct11oki':
        lines[-2:-2] = [f'PLK_CLAMP min={v} max=512' for v in
                        [508, 184, 184, 244, 508, 122, 400, 400, 500, 122, 400, 122, 512, 500, 256]] + [
                            'PLK_CLAMP min=184 max=512', 'PLK_CLAMP min=256 max=512',
                            'PLK_CLAMP min=400 max=512', 'PLK_CLAMP min=256 max=512',
                            'PLK_CLAMP min=500 max=512', 'PLK_CLAMP min=256 max=512',
                            'PLK_CLAMP min=400 max=512', 'PLK_CLAMP min=256 max=512',
                            'PLK_RENDER windows=4 end=1 native=1 expired=1 background=1',
                            'PLK_OKI vectors=14 invalid=6 cycles=256 restored=256']
    lines.append(f'PLK_DONE {profile} failures=0')
    return '\n'.join(lines)


class GuestChecks(unittest.TestCase):
    def test_interleaved_serial_is_not_a_pass(self):
        log = trace('ct11oki')
        with redirect_stdout(io.StringIO()):
            for corrupted in (log.replace('min=122 max=1024', 'min=122 max=1024[ 1.2] port1: left allmulticast mode'),
                              log + '\nWARNING: CPU: 1'):
                with self.assertRaises(ValueError):
                    validate('ct11oki', corrupted, 0)

    def test_layered_root(self):
        log = trace('ct11svc')
        marker = next(s for s in log.splitlines() if s.startswith('PLK_ROOT'))
        with redirect_stdout(io.StringIO()):
            for bad in ['', marker + '\n' + marker, marker.replace('hidden=2', 'hidden=1'),
                        marker.replace('lower_intact=2', 'lower_intact=0'), marker.replace('readonly=1', 'readonly=0')]:
                with self.assertRaisesRegex(ValueError, 'layered root'):
                    validate('ct11svc', log.replace(marker, bad), 0)

    def test_markers(self):
        with redirect_stdout(io.StringIO()):
            for p in ['ct7i', 'ct10b', 'ct10i', 'ct10ip', 'ct11r', 'ct11p', 'ct11bp', 'ct11bpx', 'ct11set', 'ct11recent', 'ct11svc', 'ct11tail', 'ct11fit', 'ct11frame', 'ct11gki', 'ct11oki', 'ct11ipvs', 'ct11vlan', 'ct11edge']:
                validate(p, trace(p), 0)

    def test_fail_closed(self):
        text = trace('ct10ip')
        with redirect_stdout(io.StringIO()):
            for bad in ['', text.replace('forwarded=32', 'forwarded=0'), text.replace('cycle=1', 'cycle=2'),
                        text.replace('registered=1', 'registered=0'), text.replace('PASS', 'FAIL'),
                        text.replace('failures=0', 'failures=1'), text + '\nKernel panic', trace('ct7i')]:
                with self.assertRaises(ValueError):
                    validate('ct10ip', bad, 0)
            with self.assertRaises(ValueError):
                validate('ct10ip', text, 124)

    def test_regression_rejects_false_pass(self):
        with redirect_stdout(io.StringIO()):
            for p, key in [('ct11bpx', 'device-policy-v2'), ('ct11p', 'delivered=2'), ('ct11bp', 'accepted=1'), ('ct11bp', 'drained=32'),
                           ('ct11bp', 'PLK_RACE'), ('ct10ip', 'match=physdev'), ('ct10ip', 'src=2'),
                           ('ct11oki', 'windows=4'), ('ct11oki', 'restored=256'), ('ct11oki', 'min=184'), ('ct11gki', 'heartbeat_timeout=1'), ('ct11gki', 'min=337'), ('ct11frame', 'restored=5'), ('ct11frame', 'min=508'), ('ct11fit', 'max=512'), ('ct11tail', 'physical_pairs=4'), ('ct11svc', 'reinjected=2'), ('ct11svc', 'macvlan-bridge'), ('ct11set', 'ipvlan-l2'), ('ct11bp', 'reverse=4'),
                           ('ct11svc', 'cross_delivery=0'), ('ct11set', 'unicast=4'), ('ct11p', 'broadcast=4'),
                           ('ct11bpx', 'restored=4'), ('ct11bpx', 'ipv6=2'), ('ct11r', 'busy=4'),
                           ('ct11bp', 'df_rejected=2'), ('ct11bp', 'ipv4_reassembled=2'),
                           ('ct11svc', 'bypass=3'), ('ct11bpx', 'translated=3'), ('ct11svc', 'removed=2'), ('ct11set', 'probes=6'), ('ct11edge', 'bridge-vlan'), ('ct11ipvs', 'ipvs-services'), ('ct11svc', 'entries=1'), ('ct11set', 'ipset-lifecycle'),
                           ('ct11bp', 'drops=1'), ('ct11bp', 'forwarded=32')]:
                with self.subTest(profile=p, key=key), self.assertRaises(ValueError):
                    validate(p, trace(p).replace(key, key+'0', 1), 0)

    def test_ipvs_needs_both_protocols_and_backend_readback(self):
        with redirect_stdout(io.StringIO()):
            for profile in ('ct11ipvs', 'ct11edge'):
                original = trace(profile)
                for old, new in [('proto=tcp', 'proto=udp'), ('proto=udp', 'proto=tcp'),
                                 ('backend=1', 'backend=0'), ('services=0', 'services=1'),
                                 ('removed=1', 'removed=0'), ('scheduler=rr', 'scheduler=lc')]:
                    with self.subTest(profile=profile, old=old), self.assertRaises(ValueError):
                        validate(profile, original.replace(old, new), 0)

    def test_budget_evidence(self):
        with redirect_stdout(io.StringIO()):
            for item in ('cpu_throttled', 'memory_high', 'oom_kill', 'frozen', 'resumed', 'drained'):
                with self.subTest(item=item), self.assertRaises(ValueError):
                    validate('ct11svc', trace('ct11svc').replace(item + '=', item + '=9', 1), 0)

    def test_no_extra_or_inconsistent_markers(self):
        with redirect_stdout(io.StringIO()):
            for p in ['ct11svc', 'ct7i']:
                original = trace(p)
                for bad in [original.replace('cpu io', 'io'), original.replace('PLK_DONE', 'PLK_UNKNOWN\nPLK_DONE'),
                            original.replace('PLK_TEST cgroup2 PASS', 'PLK_DONE fake failures=1\nPLK_TEST cgroup2 PASS'),
                            original.replace('PLK_DONE', 'PLK_PIDS scopes=0\nPLK_DONE')]:
                    with self.assertRaises(ValueError):
                        validate(p, bad, 0)

    def test_source_scope(self):
        good = dict(id=MERGE[0], head_sha=MERGE[1], run_attempt=1, event='workflow_dispatch',
                    head_branch='main', path='.github/workflows/build.yml', repository={'full_name': REPO})
        verify(good, 'ct10b')
        branch = good | dict(id=BPX[0], head_sha=BPX[1], head_branch='ct11-regression')
        verify(branch, 'ct11bpx')
        tail = branch | dict(id=TAIL[0], head_sha=TAIL[1])
        verify(tail, 'ct11tail')
        verify(branch | dict(id=FIT[0], head_sha=FIT[1]), 'ct11fit')
        with self.assertRaises(ValueError):
            verify(tail, 'ct11fit')
        for bad in (branch, tail | dict(run_attempt=2), tail | dict(head_branch='main')):
            with self.assertRaises(ValueError):
                verify(bad, 'ct11tail')
        service = branch | dict(id=SERVICES[0], head_sha=SERVICES[1])
        for p in ('ct11set', 'ct11recent', 'ct11svc'):
            verify(service, p)
            for bad in [branch, service | dict(head_branch='main'), service | dict(run_attempt=2),
                        service | dict(head_sha=BPX[1]), service | dict(path='.github/workflows/guest.yml')]:
                with self.assertRaises(ValueError):
                    verify(bad, p)
        for bad in [dict(head_branch='main'), dict(head_sha=PIDS[1]), dict(run_attempt=2)]:
            with self.assertRaises(ValueError):
                verify(branch | bad, 'ct11bpx')
        verify(good | dict(id=PIDS[0], head_sha=PIDS[1]), 'ct11bp')
        with self.assertRaises(ValueError):
            verify(good, 'ct11bp')
        for bad in [dict(run_attempt=2), dict(head_sha='old'), dict(event='pull_request'),
                    dict(repository={'full_name': 'other'}), dict(head_branch='topic')]:
            with self.assertRaises(ValueError):
                verify(good | bad, 'ct10b')
