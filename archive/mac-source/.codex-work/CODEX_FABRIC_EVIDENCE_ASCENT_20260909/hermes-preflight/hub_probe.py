"""Read-only metadata/source inspection. Stream over SSH; never save on Hub."""
import ast
import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
REPO = ROOT / '06_services/hermes/hermes-agent'
HOME = ROOT / '09_configs/hermes'

def run(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=25,
                            env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'})
    return {'rc': result.returncode, 'stdout': result.stdout.strip()}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

out = {
    'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'python': sys.version, 'repo_realpath': str(REPO.resolve()),
    'head': run(['git', '-C', str(REPO), 'rev-parse', 'HEAD']),
    'status': run(['git', '-C', str(REPO), 'status', '--porcelain=v1']),
    'resources': {name: run(cmd) for name, cmd in {
        'cpu': ['getconf', '_NPROCESSORS_ONLN'], 'memory': ['free', '-m'],
        'disk': ['df', '-Pm', str(ROOT)], 'load': ['cat', '/proc/loadavg'],
        'install_size_kib': ['du', '-sk', str(REPO.resolve()), str(REPO / 'venv')],
    }.items()},
    'service': run(['systemctl', 'show', 'hermes-gateway-cloud-hub.service',
        '-p', 'ActiveState', '-p', 'SubState', '-p', 'MainPID',
        '-p', 'ExecMainStartTimestamp', '-p', 'FragmentPath',
        '-p', 'WorkingDirectory', '-p', 'MemoryCurrent', '-p', 'TasksCurrent',
        '-p', 'MemoryMax', '-p', 'NRestarts']),
    'packages': sorted([{'name': d.metadata['Name'], 'version': d.version}
                        for d in importlib.metadata.distributions()],
                       key=lambda d: (d['name'] or '').lower()),
    'unit_paths': {}, 'sources': [], 'cron_summary': {}, 'state_metadata': [],
}
unit = Path('/etc/systemd/system/hermes-gateway-cloud-hub.service')
for line in unit.read_text().splitlines():
    if line.startswith(('ExecStart=', 'WorkingDirectory=', 'EnvironmentFile=')):
        key, value = line.split('=', 1)
        out['unit_paths'][key] = re.findall(r'/[A-Za-z0-9_./+:-]+', value)

prefixes = ('hermes', 'gateway', 'cron', 'run_agent', 'agent.', 'tools.')
deny_names = re.compile(r'(^\.env|auth|session|credential|secret|model_qq|install)', re.I)
for directory in (ROOT / '10_scripts', HOME / 'scripts', HOME / 'bin', HOME / 'hooks'):
    for path in sorted(directory.glob('*')):
        if not path.is_file() or path.is_symlink() or path.suffix not in ('.py', '.sh'):
            continue
        if deny_names.search(path.name):
            continue
        source = path.read_text(errors='replace')
        if not any(word in source for word in ('hermes', 'no_agent', 'gateway.', 'cron.')):
            continue
        item = {'path': str(path), 'sha256': digest(path), 'imports': [],
                'hermes_paths': [], 'no_agent_lines': [], 'entry_lines': []}
        if path.suffix == '.py':
            try:
                tree = ast.parse(source)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and (node.module or '').startswith(prefixes):
                        item['imports'].append({'line': node.lineno, 'module': node.module,
                                                'names': [x.name for x in node.names]})
                    elif isinstance(node, ast.Import):
                        for name in node.names:
                            if name.name.startswith(prefixes):
                                item['imports'].append({'line': node.lineno, 'module': name.name})
            except SyntaxError:
                item['parse_error'] = True
        for number, line in enumerate(source.splitlines(), 1):
            paths = re.findall(r'/opt/quant-fabric/[A-Za-z0-9_./+{}:-]*hermes[A-Za-z0-9_./+{}:-]*', line)
            item['hermes_paths'].extend({'line': number, 'path': p} for p in paths)
            if 'no_agent' in line:
                item['no_agent_lines'].append(number)
            if path.name == 'hermes_gateway_cloud_hub_run.sh':
                # Only known shell structure and invocation tokens are exported.
                if line.strip().startswith(('#', 'set ', 'cd ', 'export HERMES_HOME=',
                                            'export PYTHONDONTWRITEBYTECODE=', 'exec ')):
                    if not re.search(r'key|token|password|secret|auth|session', line, re.I):
                        item['entry_lines'].append({'line': number, 'code': line})
        out['sources'].append(item)

jobs_path = HOME / 'cron/jobs.json'
if jobs_path.is_file():
    raw = json.loads(jobs_path.read_text())
    jobs = raw.get('jobs', []) if isinstance(raw, dict) else raw
    out['cron_summary'] = {'path': str(jobs_path), 'job_count': len(jobs), 'jobs': []}
    for job in jobs:
        out['cron_summary']['jobs'].append({
            'id': job.get('id'), 'enabled': job.get('enabled'), 'paused': job.get('paused'),
            'state': job.get('state'), 'no_agent': job.get('no_agent', False),
            'script': job.get('script') if isinstance(job.get('script'), str) and
                      re.fullmatch(r'[A-Za-z0-9_./+-]+', job['script']) else None,
            'field_names': sorted(job),
        })
for path in sorted(HOME.glob('*')):
    if path.is_file() and path.suffix in ('.db', '.sqlite', '.sqlite3'):
        stat = path.stat()
        out['state_metadata'].append({'path': str(path), 'size': stat.st_size,
                                      'mtime_ns': stat.st_mtime_ns})
out['entrypoint'] = {'path': str(REPO / 'venv/bin/hermes'),
                     'shebang': (REPO / 'venv/bin/hermes').open().readline().strip()}
print(json.dumps(out, indent=2, ensure_ascii=True))
