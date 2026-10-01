"""Upload bounded public-source/test artifacts to the authorized staging directory."""
import hashlib
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
REMOTE = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade'
SSH = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
       '-o', 'StrictHostKeyChecking=yes', 'root@47.239.19.85']
guard = '''set -eu
test "$(hostname)" = cloud-hub-01
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong
test "$(curl -fsS --noproxy '*' --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr
'''
subprocess.run(SSH + ['bash -s'], input=guard + f'''
umask 077
mkdir -p {REMOTE}
test "$(realpath {REMOTE})" = {REMOTE}
test ! -e {REMOTE}/build.started
''', text=True, check=True)
files = ['candidate.tar.gz', 'build_stage.sh', 'minimum-requirements.txt',
         'expected-packages.json', 'dependency-plan.json', 'official-provenance.json']
if len(sys.argv) > 1:
    files = sys.argv[1:]
assert all('/' not in name and (BASE / name).is_file() for name in files)
subprocess.run(['scp', '-q', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
                '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes'] +
               [str(BASE / f) for f in files] + ['root@47.239.19.85:' + REMOTE + '/'], check=True)
if 'candidate.tar.gz' in files:
    digest = hashlib.sha256((BASE / 'candidate.tar.gz').read_bytes()).hexdigest()
    code = f'''
import hashlib, pathlib, tarfile
b = pathlib.Path({REMOTE!r})
p = b / 'candidate.tar.gz'
assert hashlib.sha256(p.read_bytes()).hexdigest() == {digest!r}
dest = b / 'candidate'
assert not dest.exists(), 'Staging source already exists; do not overwrite'
dest.mkdir()
prefix = 'hermes-agent-2237be355906fbe6065ce1815711eee52b2d646e/'
with tarfile.open(p) as tar:
    members = tar.getmembers()
    assert sum(m.size for m in members) < 750 * 1024 * 1024
    for m in members:
        assert m.name == prefix[:-1] or m.name.startswith(prefix)
        if not m.isfile():
            continue
        rel = pathlib.Path(m.name[len(prefix):])
        assert not rel.is_absolute() and '..' not in rel.parts
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(tar.extractfile(m).read())
        target.chmod(m.mode & 0o777)
print('ARCHIVE_HASH_VERIFIED; STAGING_ONLY')
'''
    subprocess.run(SSH + ['nice -n 15 /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
                   input=code, text=True, check=True)
