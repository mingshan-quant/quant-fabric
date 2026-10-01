"""Run on SSH stdin only; read installed sources and redact delivery targets."""
import collections
import hashlib
import json
import pathlib
import re
import sqlite3
import subprocess
import urllib.request
from datetime import datetime, timezone

root = pathlib.Path('/opt/quant-fabric')
base = root / '09_configs/hermes/cron'
owner_ids = ['563b243b25f1', 'fa3182fe5911', 'a0d694f41de7',
             'd7c1113abe6a', '40c9f5ae2eaa']
result = {'observed_at': datetime.now(timezone.utc).isoformat()}
result['target_identity'] = {}
for key in ('instance-id', 'region-id', 'eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
        result['target_identity'][key] = response.read().decode().strip()
assert result['target_identity'] == {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                                     'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
result['installed_commit'] = subprocess.check_output(['git', '-C',
    str(root / '06_services/hermes/hermes-agent'), 'rev-parse', 'HEAD'], universal_newlines=True).strip()
jobs = json.loads((base / 'jobs.json').read_text())['jobs']
result['jobs'] = []
for job in jobs:
    row = {k: job.get(k) for k in ('id', 'name', 'enabled', 'state', 'no_agent',
           'script', 'schedule', 'paused_reason', 'last_run_at', 'last_status',
           'last_delivery_error')}
    row['deliver_lane'] = str(job.get('deliver')).split(':')[0]
    row['failure_lane'] = str(job.get('failure_deliver', 'inherit')).split(':')[0]
    row['origin_platform'] = (job.get('origin') or {}).get('platform')
    result['jobs'].append(row)
state = json.loads((root / '14_ledgers/autonomy_sleep_wake_state.json').read_text())
result['autonomy'] = {k: state.get(k) for k in ('generated_at', 'mode', 'reason',
                                               'runtime_condition')}
result['outputs'] = []
for job_id in owner_ids:
    for path in sorted((base / 'output' / job_id).glob('2026-09-10*')):
        text = path.read_text()
        row = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        # Keep the daily body with its owner; record presence/identity only.
        if job_id != 'fa3182fe5911':
            row['text'] = text[:2400]
        result['outputs'].append(row)
result['gate_decisions'] = []
with (root / '14_ledgers/owner_attention_delivery.jsonl').open() as handle:
    for line in handle:
        row = json.loads(line)
        if row['timestamp'] >= '2026-09-09T16:00:00':
            result['gate_decisions'].append(row)
result['consumer_logs'] = []
for rel in ('05_logs/hermes/gateway.log', '05_logs/hermes/gateway.err',
            '09_configs/hermes/logs/gateway.log', '09_configs/hermes/logs/gateway.log.1',
            '09_configs/hermes/logs/agent.log', '09_configs/hermes/logs/agent.log.1'):
    path = root / rel
    with path.open(errors='replace') as handle:
        lines = collections.deque(handle, maxlen=50000)
    for line in lines:
        if "Job '" not in line or not any(i in line for i in owner_ids):
            continue
        if not any(t in line for t in ('delivered to', 'empty stdout', 'skipping delivery',
                                      'failed', 'UNVERIFIED', 'no delivery evidence')):
            continue
        if '2026-09-10' not in line:
            continue
        line = re.sub(r'qqbot:[^\s]+', 'qqbot:<redacted>', line.strip())
        result['consumer_logs'].append({'path': str(path), 'line': line})
result['executions'] = []
with sqlite3.connect('file:' + str(base / 'executions.db') + '?mode=ro', uri=True) as conn:
    conn.row_factory = sqlite3.Row
    for job_id in owner_ids:
        for row in conn.execute('SELECT job_id,status,started_at,finished_at,error '
                                'FROM executions WHERE job_id=? '
                                'ORDER BY claimed_at DESC LIMIT 6', (job_id,)):
            result['executions'].append(dict(row))
result['source_hashes'] = {}
for rel in ('10_scripts/owner_attention_gate.py', '10_scripts/worker_sleep_sentinel.sh',
            '09_configs/hermes/scripts/worker_sleep_sentinel.sh',
            '09_configs/hermes/scripts/evolution_sentinel.sh',
            '09_configs/hermes/scripts/ranking_scheduler_map_check.py',
            '09_configs/hermes/scripts/dual_machine_flow.py',
            '09_configs/hermes/scripts/cfb025_4h_absorption.sh',
            '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',
            '06_services/hermes/hermes-agent/cron/scheduler.py',
            '06_services/hermes/hermes-agent/cron/scheduler_delivery.py',
            '06_services/hermes/hermes-agent/cron/scheduler_script.py',
            '06_services/hermes/hermes-agent/cron/scheduler_prompt.py',
            '06_services/hermes/hermes-agent/gateway/response_filters.py',
            '06_services/hermes/hermes-agent/gateway/platforms/qqbot/adapter.py'):
    path = root / rel
    if path.exists():
        result['source_hashes'][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
result['direct_send_candidates'] = []
for job in jobs:
    if not job.get('enabled') or not job.get('script'):
        continue
    path = pathlib.Path(job['script'])
    if not path.is_absolute():
        path = root / '09_configs/hermes/scripts' / path
    if not path.exists():
        continue
    hits = [{'line': n, 'text': line.strip()} for n, line in
            enumerate(path.read_text(errors='replace').splitlines(), 1)
            if re.search(r'send_message|send_qq|qq.*send|QQ.*send|owner_attention_gate|exec /opt', line)]
    if hits:
        result['direct_send_candidates'].append({'job_id': job['id'],
                                                'path': str(path), 'hits': hits[:12]})
print(json.dumps(result, ensure_ascii=False, indent=2))
