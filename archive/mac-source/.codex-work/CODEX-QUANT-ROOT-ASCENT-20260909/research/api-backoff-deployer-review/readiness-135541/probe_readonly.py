"""Exact-interval read-only Hub probe; emit selected non-secret fields only."""
import ast
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path('/opt/quant-fabric')
OP = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/api-backoff-transition-20260909T135541Z'
UNITS = ('cloud-hub-api.service', 'cloud-hub-api-tls.service')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stamp(value):
    return datetime.datetime.fromtimestamp(value, datetime.timezone.utc).isoformat()


def bounded(path, limit):
    assert path.is_file() and not path.is_symlink() and path.stat().st_size <= limit
    with path.open('rb') as handle:
        raw = handle.read(limit + 1)
    assert len(raw) <= limit
    return raw


result = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'read_only': True, 'operation': OP.name, 'journal_interval_UTC': ['13:55:35', '13:56:05'],
          'source_identities': [], 'journals': {}, 'current_services': {}}
raw = bounded(OP / 'FAILURE.json', 1024 * 1024)
failure = json.loads(raw)
result['failure_sha256'] = sha(raw)
result['failure'] = {key: failure[key] for key in (
    'status', 'error_type', 'restore_error_type', 'original_sha256', 'candidate_sha256',
    'before', 'after', 'restored_services', 'isolated_file_restore', 'behavior_proof_sha256') if key in failure}
result['restored_health'] = [{key: row.get(key) for key in ('status', 'bytes', 'sha256', 'elapsed_seconds')}
                             for row in failure.get('restored_health', [])]
sources = {}
for role, path in [('candidate', OP / 'main.candidate.py'), ('preimage', OP / 'main.preimage.py'),
                   ('current_live', ROOT / '06_services/cloud-hub-api/main.py')]:
    body = bounded(path, 1024 * 1024)
    sources[role] = body
    result['source_identities'].append({'role': role, 'sha256': sha(body), 'bytes': len(body),
                                        'mtime_utc': stamp(path.stat().st_mtime)})
old, new = [ast.parse(sources[key]) for key in ('preimage', 'candidate')]
functions = [{node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
             for tree in (old, new)]
result['AST_changed_existing_functions'] = sorted(name for name in functions[0].keys() & functions[1].keys()
    if ast.dump(functions[0][name]) != ast.dump(functions[1][name]))
result['AST_added_functions'] = sorted(functions[1].keys() - functions[0].keys())
result['startup_functions'] = []
for name, node in functions[1].items():
    if any('startup' in ast.dump(decorator) for decorator in node.decorator_list):
        result['startup_functions'].append({'name': name, 'line': node.lineno,
            'unchanged_from_preimage': name in functions[0] and ast.dump(node) == ast.dump(functions[0][name])})
for unit in UNITS:
    output = subprocess.run(['journalctl', '-u', unit, '--since', '2026-09-09 13:55:35 UTC',
        '--until', '2026-09-09 13:56:05 UTC', '-n', '300', '--no-pager', '-o', 'json'],
        capture_output=True, timeout=10, check=True).stdout
    assert len(output) < 2 * 1024 * 1024
    rows, events = output.splitlines(), []
    for line in rows:
        entry = json.loads(line)
        message = str(entry.get('MESSAGE') or '')
        event = {'at': stamp(int(entry['__REALTIME_TIMESTAMP']) / 1e6), 'pid': entry.get('_PID')}
        markers = ('Started server process', 'Waiting for application startup', 'Application startup complete',
                   'Shutting down', 'Waiting for application shutdown', 'Application shutdown complete',
                   'Finished server process', 'Uvicorn running', 'Stopping ', 'Stopped ', 'Started ',
                   'Deactivated successfully', 'Main process exited', 'Failed with result', 'Scheduled restart job')
        marker = next((item for item in markers if item in message), None)
        if marker:
            event['event'] = marker.strip()
        elif 'Traceback' in message:
            event['event'] = 'Traceback'
        elif re.search(r'File "[^\"]+", line \d+, in ', message):
            event['frames'] = [{'file': Path(path).name, 'line': int(number), 'function': function}
                for path, number, function in re.findall(r'File "([^\"]+)", line (\d+), in ([A-Za-z_<>][A-Za-z0-9_<>]*)', message)]
        elif re.search(r'\b[A-Za-z]+(?:Error|Exception)\b', message):
            event['error_classes'] = sorted(set(re.findall(r'\b[A-Za-z]+(?:Error|Exception)\b', message)))
            event['import_identifiers'] = re.findall(r"(?:No module named|cannot import name|name) '([A-Za-z0-9_.]+)'", message)
        elif re.search(r'"GET /health[^\"]*" \d{3}', message):
            event['health_status'] = int(re.search(r'"GET /health[^\"]*" (\d{3})', message)[1])
        else:
            continue
        events.append(event)
    result['journals'][unit] = {'rows_read': len(rows), 'limit': 300, 'limit_reached': len(rows) >= 300, 'events': events}
    state = subprocess.run(['systemctl', 'show', unit, '-p', 'MainPID', '-p', 'ActiveState',
        '-p', 'ExecMainStartTimestamp', '-p', 'NRestarts'], capture_output=True, text=True, timeout=5, check=True)
    fields = dict(line.split('=', 1) for line in state.stdout.splitlines() if '=' in line)
    pid = int(fields['MainPID'])
    if pid > 0:
        args = bounded(Path('/proc') / str(pid) / 'cmdline', 65536).split(b'\0')
        fields['python_source_arguments'] = [arg.decode() for arg in args if re.fullmatch(rb'/[A-Za-z0-9_./-]+\.py', arg)]
        fields['executable'] = str((Path('/proc') / str(pid) / 'exe').resolve())
    result['current_services'][unit] = fields
print(json.dumps(result, indent=2))
