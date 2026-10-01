"""Current native consumer truth and two scoped dependency refinements, read only."""
import collections
import base64
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import time

ROOT = Path('/opt/quant-fabric')
HOME = ROOT / '09_configs/hermes'
CRON = HOME / 'cron'
IDS = ('563b243b25f1', 'a0d694f41de7', 'd7c1113abe6a', '40c9f5ae2eaa', 'fa3182fe5911')
out = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'scope': 'Current Owner native consumers and previously inventoried temp/cache only',
       'side_effects': {'writes': False, 'manual_runs': False, 'sends': False, 'ack': False}}


def tail(p, limit):
    with p.open('rb') as f:
        size = p.stat().st_size
        f.seek(max(0, size - limit))
        data = f.read(limit)
    return data.split(b'\n', 1)[-1] if size > limit else data


def command(args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=6)
    return {'exit_code': p.returncode, 'selected_output': p.stdout.splitlines()}


gate = ROOT / '10_scripts/owner_attention_gate.py'
namespace = {'__name__': 'readonly_consumer_probe', '__file__': str(gate)}
source = gate.read_bytes()
exec(compile(source, str(gate), 'exec'), namespace)
out['gate_source_sha256'] = hashlib.sha256(source).hexdigest()
out['native_persistent_failure_truth'] = namespace['read_owner_delivery_failures'](ROOT, row_limit=20, timeout_seconds=1)
jobs = json.loads((CRON / 'jobs.json').read_text())['jobs']
out['jobs'] = []
for j in jobs:
    if j.get('id') not in IDS + ('8b9e9eaeca3d', '78ddeaf33489'):
        continue
    row = {k: j.get(k) for k in ('id', 'enabled', 'state', 'no_agent', 'script', 'last_run_at', 'last_status', 'next_run_at')}
    row['last_delivery_error_present'] = bool(j.get('last_delivery_error'))
    row['last_error_present'] = bool(j.get('last_error'))
    row['delivery_lane'] = str(j.get('deliver', '')).split(':', 1)[0]
    out['jobs'].append(row)
out['recent_gate_decisions'] = []
for line in tail(ROOT / '14_ledgers/owner_attention_delivery.jsonl', 262144).splitlines():
    try:
        row = json.loads(line)
    except ValueError:
        continue
    if row.get('timestamp', '') < '2026-09-10T03:48:18':
        continue
    out['recent_gate_decisions'].append({k: row.get(k) for k in ('timestamp', 'job_id', 'action', 'reason', 'severity')})
out['recent_gate_decisions'] = out['recent_gate_decisions'][-20:]
out['owner_executions'] = []
with sqlite3.connect((CRON / 'executions.db').as_uri() + '?mode=ro', uri=True, timeout=.5) as conn:
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    deadline = time.monotonic() + 1
    conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    for jid in IDS:
        for row in conn.execute('SELECT id,job_id,source,status,started_at,finished_at,length(error) AS error_length '
                                'FROM executions WHERE job_id=? ORDER BY claimed_at DESC LIMIT 2', (jid,)):
            out['owner_executions'].append(dict(row))
out['worker_local_outputs'] = []
for p in sorted((CRON / 'output/563b243b25f1').glob('2026-09-10*'))[-3:]:
    data = p.read_bytes()
    out['worker_local_outputs'].append({'path': str(p), 'sha256': hashlib.sha256(data).hexdigest(),
        'headers': [line for line in data.decode().splitlines() if line.startswith(('**Run Time:', '**Mode:', '**Status:'))]})
out['consumer_log_markers'] = []
for p in (HOME / 'logs/agent.log', HOME / 'logs/gateway.log', ROOT / '05_logs/hermes/gateway.err'):
    if not p.exists():
        continue
    for line in tail(p, 2097152).decode(errors='replace').splitlines():
        ids = [jid for jid in IDS if jid in line]
        if not ids or not re.search(r'2026-09-10 (?:1[2-9]|2[0-3]):', line):
            continue
        markers = [x for x in ('empty stdout', 'skipping delivery', 'delivered to', 'failed', 'UNVERIFIED', 'timed out') if x in line]
        if markers:
            ts = re.search(r'2026-09-10 \d{2}:\d{2}:\d{2}(?:,\d+)?', line)
            entry = {'path': str(p), 'job_ids': ids, 'timestamp_Asia_Shanghai': ts.group(0),
                     'markers': markers, 'line_sha256': hashlib.sha256(line.encode()).hexdigest()}
            receipts = re.findall(r'ROBOT1\.0_[A-Za-z0-9_-]+', line)
            if receipts:
                entry['adapter_receipt_ids_present'] = receipts
            out['consumer_log_markers'].append(entry)
out['consumer_log_markers'] = out['consumer_log_markers'][-20:]

temp = Path('/tmp/qf-sidecar-dq-root-20260830')
entries = []
counts = collections.Counter()
for directory, dirs, files in os.walk(temp, followlinks=False):
    for name in ['.'] + dirs + files:
        p = Path(directory) if name == '.' else Path(directory) / name
        if name != '.' and p.is_dir() and not p.is_symlink():
            continue
        s = p.lstat()
        kind = 'directory' if stat.S_ISDIR(s.st_mode) else 'symlink' if stat.S_ISLNK(s.st_mode) else 'regular' if stat.S_ISREG(s.st_mode) else 'other'
        counts[kind] += 1
        entries.append([str(p.relative_to(temp)), kind, s.st_dev, s.st_ino, s.st_size, s.st_blocks * 512, s.st_mtime_ns])
        if len(entries) >= 2500:
            raise RuntimeError('TEMP_ENTRY_LIMIT')
entries.sort()
blob = json.dumps(entries, separators=(',', ':')).encode()
out['temp_tree_refinement'] = {'path': str(temp), 'counts': dict(counts),
    'entries_gzip_base64': base64.b64encode(gzip.compress(blob, mtime=0)).decode(),
    'entry_schema': ['relative_path', 'kind', 'device', 'inode', 'size_bytes', 'allocated_bytes', 'mtime_ns'],
    'metadata_manifest_sha256': hashlib.sha256(blob).hexdigest(), 'metadata_hash_serialization': 'json.dumps(sorted(entries), separators=(comma,colon)).encode(utf8)',
    'allocated_bytes': sum(x[5] for x in entries), 'content_files': counts['regular']}
targets = [str(temp), '/var/cache/dnf', '/root/.cache/uv']
hits = []
user_processes = kernel_processes = races = 0
for p in Path('/proc').iterdir():
    if not p.name.isdigit() or int(p.name) in (os.getpid(), os.getppid()):
        continue
    try:
        cmd = (p / 'cmdline').read_bytes()
        if not cmd:
            kernel_processes += 1
            continue
        user_processes += 1
        fields = {'cmdline': cmd}
        for field in ('cwd', 'exe'):
            try:
                fields[field] = os.readlink(p / field).encode()
            except OSError:
                races += 1
        try:
            fields['maps'] = (p / 'maps').read_bytes()
        except OSError:
            races += 1
        fds = []
        for fd in (p / 'fd').iterdir():
            try:
                fds.append(os.readlink(fd).encode())
            except OSError:
                races += 1
        fields['fds'] = b'\n'.join(fds)
        for target in targets:
            for field, data in fields.items():
                if target.encode() in data:
                    hits.append({'pid': int(p.name), 'target': target, 'edge': field})
        executable = cmd.split(b'\0', 1)[0].decode(errors='replace')
        if Path(executable).name in ('dnf', 'yum', 'rpm', 'uv'):
            hits.append({'pid': int(p.name), 'producer_executable': Path(executable).name})
    except OSError:
        races += 1
out['refined_process_check'] = {'user_processes': user_processes, 'kernel_or_empty_cmdline_processes': kernel_processes,
    'races_or_unavailable_fields': races, 'hits': hits, 'environment_scan': 'NOT_READ_SECRET_MINIMIZATION'}
out['dnf_producer'] = command(['systemctl', 'show', 'dnf-makecache.service', 'dnf-makecache.timer',
    '--property=Id,LoadState,ActiveState,SubState,UnitFileState,MainPID,ExecMainStartTimestamp,ExecMainExitTimestamp,NextElapseUSecRealtime'])
out['high_fault_runtime_claim'] = 'NOT_OBSERVED_IN_BOUNDED_POSTDEPLOY_TAIL_UNLESS_RECENT_GATE_OR_NATIVE_FAILURE_RECORD_SAYS_OTHERWISE'
print(json.dumps(out, separators=(',', ':')))
