"""Fetch one verified public Image in CI. Never accept arbitrary artifact IDs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import zipfile

REPO = 'zyd291-Lab/plk110-container-gki'
CTRL = (53144938433, 'fe0cabd1eecd47da00c948655d330835379559e9')
MERGE = (53148006414, '58738a23ac3e2b72d0a2a824dfed505565c2ed0c')
PIDS = (53150566206, '3a35cc87af396be04d25476a7d298a313cff38d4')
BPX = (53238905158, 'b0cc0e878df840ac6bed907e4c88265651d3ad97')
SERVICES = (53241784121, '1dc8bdd5d17e40f16eb80acbb3c18f4428a8ae1a')
TAIL = (53264511428, '3a2f8a225d65e7016ec3fb1bc0b5cff6eda2155b')
FIT = (53276789622, '1a555f23cea6f8d694f4d83cf6091c3ecdd7323d')
FRAME = (53281747338, 'f121cc28f6589f8b3049ef80704d68f5c5313ab0')
GKI = (53291527347, '0302bedfcef43e5451747329e8e9a61671066ab6')
BUILDS = {'ct11gki': GKI, 'ct11frame': FRAME, 'ct11fit': FIT, 'ct11tail': TAIL, 'ct11set': SERVICES, 'ct11recent': SERVICES, 'ct11svc': SERVICES,
          'ct11bpx': BPX, 'ct7i': CTRL, 'ct10b': MERGE, 'ct10i': MERGE, 'ct10ip': MERGE,
          'ct11r': PIDS, 'ct11p': PIDS, 'ct11bp': PIDS}

# Independently recorded from the build or the first verified guest run.
IMAGES = {
    'ct11gki': '5f2dbf41bff214a0cbf7a2ef54b7ad84afbb5fad377037e0f504ac0f30f658aa',
    'ct11frame': '85f031a5c82d9cd35c9959e95f58c882d3c416b045b0d826c23cd054dcbf45c9',
    'ct11fit': 'c318da2a0e50c9973802e849110cf0260a7ee6f5c67ed44fe45c085efb9c93f3',
    'ct11tail': 'f2871d42e7839d7816174532408df91903d4761ecc21f397d6ea49348cf51941',
    'ct10b': '4a704025df8a2b953e81c674bbbbc272660ea7a08b5e6462d3fa5e0e662a8718',
    'ct10i': '25aab34b4a3ba6d7af645e6cafcd3ac54dfadf375707d5c24e466931d504856a',
    'ct10ip': 'a82bf7df1f2449bcf687226d92756087f2964e54dcacde1fe317ab636b564320',
    'ct11bp': '5e14e3a772954ba79a40334fc2620ef6c9202b3a4545808706337c4134ef4738',
    'ct11bpx': 'c980e56e653f3e571ac17a30fd0176574acdd82d2be06dda492a3d743065715a',
    'ct11p': 'f07a61ca3abfcf8d7200ed0e095bcef2df71ecf8746ec2f68e182055fba6a51a',
    'ct11r': '216ea62e9717833dbbe3b056e2cfcbc20c6fd77a0577aeafb38dd2292a401ad8',
    'ct11recent': '97a724fe624b72b57318018a42d07156605199d713265145074d70092096e5d9',
    'ct11set': '945a8884569577c0099d6880fc755a61abef97c40eb72f2b1731e58d1cca00b5',
    'ct11svc': '4b2ebf5ce87bd38bd92fea067cf089d80f7282a6a62e9b78b3de6ea30f8bfc05',
    'ct7i': 'e5e0f694fb24f9fc7ed719b26ab5f2cdb63722a6bedb0996e9ecba6805348831',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def api(path, out=None):
    cmd = ['gh', 'api', f'repos/{REPO}/actions/{path}']
    if out is not None:
        with out.open('xb') as stream:
            subprocess.run(cmd, stdout=stream, timeout=180, check=True)
        return
    return json.loads(subprocess.check_output(cmd, timeout=40))


def verify(meta, profile):
    run, sha = BUILDS[profile]
    require((meta['id'], meta['head_sha'], meta['run_attempt']) == (run, sha, 1), 'build identity')
    branch = 'ct11-regression' if (run, sha) in (BPX, SERVICES, TAIL, FIT, FRAME, GKI) else 'main'
    require(meta['head_branch'] == branch and meta['event'] == 'workflow_dispatch', 'untrusted ref')
    require(meta['repository']['full_name'] == REPO and meta['path'] == '.github/workflows/build.yml',
            'unexpected workflow')


def unpack(archive, digest, profile, out):
    with archive.open('rb') as f:
        require('sha256:' + hashlib.file_digest(f, 'sha256').hexdigest() == digest, 'artifact digest')
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        require(len(names) == len(set(names)) and sum(i.file_size for i in z.infolist()) < 170_000_000,
                'artifact limits')
        rows = [s.split('  ', 1) for s in z.read('SHA256SUMS').decode('ascii').splitlines()]
        checks = {f: h for h, f in rows}
        require(len(checks) == len(rows), 'duplicate checksums')
        def checked(f):
            data = z.read(f)
            require(checks[f] == hashlib.sha256(data).hexdigest(), 'checksum: ' + f)
            return data
        require(checked('profile.txt').decode().strip() == profile, 'profile mismatch')
        require(checked('release.txt').decode().strip() == f'6.12.69-android16-6-plk110-{profile}-4k', 'release')
        source = checked('source.txt').decode().splitlines()
        require(source[1:3] == ['5fd39602326ec050bf53ae07528e1fe1ecefb531',
                                'b34ba95b87be27e889c4e90818ed9b638347f226'], 'source commit/tree')
        require('RUSTC_FORCE_RUSTC_VERSION=rustc-android' in checked('toolchain.txt').decode().splitlines(), 'identity mode')
        image = checked('Image')
        require(image[56:60] == b'ARM\x64' and (image[24] & 6) == 2, 'not ARM64 4K')
        require(checks['Image'] == IMAGES[profile], 'unexpected Image hash')
        print('PLK_IMAGE', profile, checks['Image'])
        with out.open('xb') as f:
            f.write(image)


def main():
    profile = os.environ['PROFILE']
    run, sha = BUILDS[profile]
    path = f'runs/{run}'
    verify(api(path), profile)
    for _ in range(31):
        jobs = [j for j in api(path + '/jobs')['jobs'] if j['name'] == f'build ({profile})']
        if jobs and jobs[0]['status'] == 'completed':
            require(len(jobs) == 1 and jobs[0]['head_sha'] == sha and jobs[0]['conclusion'] == 'success',
                    'source job did not pass')
            break
        time.sleep(30)
    else:
        raise SystemExit('Source job not ready; no dispatch or rebuild')
    verify(api(path), profile)
    name = f'plk110-{profile}-{run}-1'
    artifact, = [a for a in api(path + '/artifacts')['artifacts'] if a['name'] == name and not a['expired']]
    require(artifact['workflow_run']['head_sha'] == sha and artifact['workflow_run']['id'] == run, 'provenance')
    require(0 < artifact['size_in_bytes'] < 100_000_000, 'size limit')
    if profile == 'ct11gki':
        require(artifact['digest'] == 'sha256:3bc991cb14ba6439cb5cd9f1721c65f72442bbf80b5b4ae3e6d7c5876d503f02',
                'unexpected R27 archive')
    folder = Path(os.environ['RUNNER_TEMP'])
    archive = folder / 'source.zip'
    api(f"artifacts/{artifact['id']}/zip", archive)
    require(archive.stat().st_size == artifact['size_in_bytes'], 'download size')
    unpack(archive, artifact['digest'], profile, folder / 'Image')


if __name__ == '__main__':
    main()
