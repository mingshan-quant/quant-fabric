"""Save read-only SSH evidence and exact upstream source under this directory."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import urllib.request

BASE = Path(__file__).resolve().parent
COMMIT = '2237be355906fbe6065ce1815711eee52b2d646e'
API = 'https://api.github.com/repos/NousResearch/hermes-agent'

def fetch(url, limit):
    print('Fetching ' + url, flush=True)
    p = subprocess.run(['curl', '-fLsS', '--connect-timeout', '15', '--max-time', '120',
                        '--max-filesize', str(limit), '-H', 'Cache-Control: no-cache',
                        '-A', 'quant-hermes-isolated-upgrade', url],
                       capture_output=True, timeout=125)
    assert p.returncode == 0, p.stderr.decode(errors='replace')
    assert len(p.stdout) <= limit, 'Download size cap exceeded'
    return p.stdout

mode = sys.argv[1]
if mode.startswith('hub-'):
    p = subprocess.run(['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
                        '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                        '-o', 'ConnectTimeout=15', 'root@47.239.19.85',
                        '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
                       input=(BASE / 'hub_probe.py').read_text(), text=True,
                       capture_output=True, timeout=120)
    assert p.returncode == 0, 'Probe failed: ' + p.stderr[-2000:]
    data = json.loads(p.stdout)
    source_dir = BASE / 'baseline'
    source_dir.mkdir(exist_ok=True)
    for name, source in data.pop('sources').items():
        f = source_dir / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(source)
    (BASE / (mode + '.json')).write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({k: data[k] for k in ('observed_at', 'identity', 'repo_realpath',
                     'head', 'status', 'platform', 'service', 'wrapper_contract',
                     'unit_contract', 'entrypoint_shebang', 'cron_summary', 'resources')}, indent=2))
elif mode == 'candidate':
    release = json.loads(fetch(API + '/releases/latest', 1024 * 1024))
    assert release['tag_name'] == 'v2026.9.7' and not release['draft'] and not release['prerelease']
    ref = json.loads(fetch(API + '/git/ref/tags/v2026.9.7', 1024 * 1024))
    tag = json.loads(fetch(ref['object']['url'], 1024 * 1024)) if ref['object']['type'] == 'tag' else None
    assert (tag['object']['sha'] if tag else ref['object']['sha']) == COMMIT
    archive = BASE / 'candidate.tar.gz'
    url = 'https://codeload.github.com/NousResearch/hermes-agent/tar.gz/' + COMMIT
    if not archive.exists():
        partial = archive.with_suffix('.partial')
        p = subprocess.run(['curl', '-fLsS', '--connect-timeout', '15', '--max-time', '300',
                            '--max-filesize', str(180 * 1024 * 1024), '-o', str(partial), url],
                           timeout=305)
        assert p.returncode == 0, 'Archive transport failed; retain partial for diagnostics'
        partial.rename(archive)
    destination = BASE / 'candidate'
    destination.mkdir(exist_ok=True)
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        assert sum(m.size for m in members) < 750 * 1024 * 1024
        prefix = 'hermes-agent-' + COMMIT + '/'
        for m in members:
            assert m.name == prefix[:-1] or m.name.startswith(prefix)
            if not m.isfile():
                continue
            relative = Path(m.name[len(prefix):])
            assert not relative.is_absolute() and '..' not in relative.parts
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(m).read())
    evidence = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'release': release, 'ref': ref, 'tag': tag, 'commit': COMMIT,
                'archive_url': url, 'archive_bytes': archive.stat().st_size,
                'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                'extraction': 'regular files only; bounded; no links or devices'}
    (BASE / 'official-provenance.json').write_text(json.dumps(evidence, indent=2) + '\n')
    print(json.dumps({k: evidence[k] for k in ('observed_at', 'commit', 'archive_bytes', 'archive_sha256')}))
else:
    raise SystemExit('Expected hub-before, hub-after or candidate')
