"""Read-only allowlisted metadata. No Hermes imports, config or secret values."""
import datetime
import hashlib
import importlib.metadata as md
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import urllib.request

ROOT = Path('/opt/quant-fabric')
REPO = ROOT / '06_services/hermes/hermes-agent'
HOME = ROOT / '09_configs/hermes'
UNIT = 'hermes-gateway-cloud-hub.service'

def run(args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=30,
                       env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'})
    return {'rc': p.returncode, 'stdout': p.stdout.strip()}

identity = {'hostname': platform.node()}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for key in ('region-id', 'instance-id'):
    with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as r:
        identity[key] = r.read(256).decode()
assert identity == {'hostname': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                    'instance-id': 'i-j6c5p1lit9c8w4oq4wlr'}, 'Identity mismatch'

def meta(path, content_hash=False):
    p = Path(path)
    if not p.exists():
        return {'path': str(p), 'exists': False}
    s = p.stat()
    out = {'path': str(p), 'realpath': str(p.resolve()), 'size': s.st_size,
           'mode': oct(s.st_mode & 0o777), 'uid': s.st_uid, 'gid': s.st_gid}
    if content_hash:
        out['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out

out = dict(observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
           identity=identity, python=sys.version, executable=sys.executable,
           platform={'machine': platform.machine(), 'libc': platform.libc_ver(),
                     'system': platform.system()}, repo_realpath=str(REPO.resolve()),
           head=run(['git', '-C', str(REPO), 'rev-parse', 'HEAD']),
           status=run(['git', '-C', str(REPO), 'status', '--porcelain=v1']),
           service=run(['systemctl', 'show', UNIT, '-p', 'ActiveState', '-p', 'SubState',
                        '-p', 'MainPID', '-p', 'NRestarts', '-p', 'ExecMainStartTimestamp',
                        '-p', 'MemoryCurrent', '-p', 'TasksCurrent', '-p', 'FragmentPath',
                        '-p', 'DropInPaths', '-p', 'WorkingDirectory', '-p', 'TimeoutStopUSec',
                        '-p', 'KillMode']),
           packages=sorted([{'name': d.metadata['Name'], 'version': d.version}
                            for d in md.distributions()], key=lambda d: d['name'].lower()),
           paths={}, unit_contract={}, wrapper_contract=[], sources={}, state_metadata=[])
out['resources'] = {k: run(v) for k, v in {
    'memory': ['free', '-m'], 'disk': ['df', '-Pm', str(ROOT)],
    'load': ['cat', '/proc/loadavg'], 'cpu': ['getconf', '_NPROCESSORS_ONLN'],
    'tooling': ['sh', '-c', 'command -v uv; command -v unshare; command -v timeout'],
}.items()}
unit = Path('/etc/systemd/system') / UNIT
wrapper = ROOT / '10_scripts/hermes_gateway_cloud_hub_run.sh'
for p in (unit, wrapper, REPO / 'venv/bin/hermes', REPO / 'pyproject.toml', REPO / 'uv.lock'):
    out['paths'][str(p)] = meta(p, True)
for line in unit.read_text().splitlines():
    if line.startswith(('ExecStart=', 'WorkingDirectory=', 'EnvironmentFile=')):
        key, value = line.split('=', 1)
        out['unit_contract'][key] = re.findall(r'/[A-Za-z0-9_./+:-]+', value)
for n, line in enumerate(wrapper.read_text().splitlines(), 1):
    if line.strip().startswith(('set ', 'cd ', 'HERMES=', 'export HERMES_HOME=',
                                'export PYTHONDONTWRITEBYTECODE=', 'exec ')):
        if not re.search(r'key|token|password|secret|auth|session', line, re.I):
            out['wrapper_contract'].append({'line': n, 'code': line})
out['entrypoint_shebang'] = (REPO / 'venv/bin/hermes').open().readline().strip()
pid = next((line.split('=', 1)[1] for line in out['service']['stdout'].splitlines()
            if line.startswith('MainPID=')), '0')
out['process_paths'] = {}
if pid != '0':
    for name in ('exe', 'cwd'):
        out['process_paths'][name] = os.readlink('/proc/' + pid + '/' + name)
out['python_base_prefix'] = sys.base_prefix
out['symlink_target'] = os.readlink(REPO) if REPO.is_symlink() else None
for p in sorted(Path('/etc/systemd/system/hermes-gateway-cloud-hub.service.d').glob('*.conf')):
    out['paths'][str(p)] = meta(p, True)
for name in ('pyproject.toml', 'hermes_cli/main.py', 'hermes_cli/gateway.py',
             'hermes_cli/__init__.py', 'cron/jobs.py', 'cron/scheduler.py', 'hermes_state.py'):
    p = REPO / name
    if p.is_file():
        out['sources'][name] = p.read_text()
for p in sorted(HOME.iterdir()):
    if p.is_file() and (p.suffix in ('.db', '.sqlite', '.sqlite3') or p.name in
                        ('config.yaml', '.env', 'auth.json')):
        out['state_metadata'].append(meta(p))
p = HOME / 'cron/jobs.json'
if p.is_file():
    raw = json.loads(p.read_text())
    jobs = raw.get('jobs', []) if isinstance(raw, dict) else raw
    out['cron_summary'] = {'count': len(jobs), 'enabled': sum(bool(j.get('enabled')) for j in jobs),
                          'enabled_no_agent': sum(bool(j.get('enabled')) and j.get('no_agent') is True for j in jobs),
                          'field_names': sorted(set().union(*(set(j) for j in jobs))),
                          'absolute_scripts': sum(isinstance(j.get('script'), str) and j['script'].startswith('/') for j in jobs)}
print(json.dumps(out, indent=2))
