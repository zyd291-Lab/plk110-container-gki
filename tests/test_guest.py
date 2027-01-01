from contextlib import redirect_stdout
import io
import unittest

from vm.result import validate
from vm.source import verify, MERGE, REPO


def trace(profile):
    lines = [f'PLK_BOOT 6.12.69-android16-6-plk110-{profile}-4k']
    if profile != 'ct10b':
        lines.extend('PLK_TEST ' + key + ' PASS' for key in
                     ('userns-map', 'pidns-proc', 'posix-ipc', 'binderfs-lifecycle', 'tmpfs-overlay-xattr'))
    lines.append('PLK_TEST cgroup2 PASS')
    delta = 0 if profile == 'ct7i' else 32
    phys = int(profile == 'ct10ip')
    lines.extend(f'PLK_NET cycle={n} udp=32 forwarded={delta} physdev_registered={phys}' for n in range(4))
    lines.extend(['PLK_TEST isolated-bridge PASS', f'PLK_DONE {profile} failures=0'])
    return '\n'.join(lines)


class GuestChecks(unittest.TestCase):
    def test_markers(self):
        with redirect_stdout(io.StringIO()):
            for p in ['ct7i', 'ct10b', 'ct10i', 'ct10ip']:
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

    def test_source_scope(self):
        good = dict(id=MERGE[0], head_sha=MERGE[1], run_attempt=1, event='workflow_dispatch',
                    head_branch='main', path='.github/workflows/build.yml', repository={'full_name': REPO})
        verify(good, 'ct10b')
        for bad in [dict(run_attempt=2), dict(head_sha='old'), dict(event='pull_request'),
                    dict(repository={'full_name': 'other'}), dict(head_branch='topic')]:
            with self.assertRaises(ValueError):
                verify(good | bad, 'ct10b')
