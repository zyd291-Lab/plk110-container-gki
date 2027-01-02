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
BUILDS = {'ct11set': SERVICES, 'ct11recent': SERVICES, 'ct11svc': SERVICES,
          'ct11bpx': BPX, 'ct7i': CTRL, 'ct10b': MERGE, 'ct10i': MERGE, 'ct10ip': MERGE,
          'ct11r': PIDS, 'ct11p': PIDS, 'ct11bp': PIDS}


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
    branch = 'ct11-regression' if (run, sha) in (BPX, SERVICES) else 'main'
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
        require(checked('source.txt').decode().splitlines()[1] == '5fd39602326ec050bf53ae07528e1fe1ecefb531', 'source')
        require('RUSTC_FORCE_RUSTC_VERSION=rustc-android' in checked('toolchain.txt').decode(), 'identity mode')
        image = checked('Image')
        require(image[56:60] == b'ARM\x64' and (image[24] & 6) == 2, 'not ARM64 4K')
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
    folder = Path(os.environ['RUNNER_TEMP'])
    archive = folder / 'source.zip'
    api(f"artifacts/{artifact['id']}/zip", archive)
    require(archive.stat().st_size == artifact['size_in_bytes'], 'download size')
    unpack(archive, artifact['digest'], profile, folder / 'Image')


if __name__ == '__main__':
    main()
