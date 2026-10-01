"""Stream to the authorized Hub Python stdin; stdout only, no API execution."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import time
import urllib.request
import zipfile

ROOT = Path('/opt/quant-fabric')
API = ROOT / '06_services/cloud-hub-api'
PREFIX = 'worker-self-update-local-01-001-'


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit=4 * 1024 * 1024):
    assert path.is_file() and not path.is_symlink(), 'unexpected_source_path'
    assert path.stat().st_size <= limit, 'source_size_limit'
    return path.read_bytes()


def choose(row, fields):
    return {key: row[key] for key in fields if key in row}


def run(argv):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=12)
    assert p.returncode == 0, 'readonly_command_failed:' + argv[0]
    return p.stdout


identity = {'observed_at': now(), 'hostname': socket.gethostname()}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for key in ('instance-id', 'region-id', 'eipv4'):
    with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
        identity[key] = response.read(256).decode().strip()
assert tuple(identity[k] for k in ('hostname', 'instance-id', 'region-id', 'eipv4')) == (
    'cloud-hub-01', 'i-j6c5p1lit9c8w4oq4wlr', 'cn-hongkong', '47.239.19.85'
), 'TARGET_IDENTITY_MISMATCH'
out = {'started_at': now(), 'identity': identity, 'read_only': True,
       'api_executed': False, 'worker_contacted': False, 'sources': {}}

main_raw = read(API / 'main.py')
main_tree = ast.parse(main_raw)
functions = []
for node in main_tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
        node.name in {'package_download', 'ensure_worker_upgrade_task', 'current_worker_manifest',
                      'current_worker_manifest_identity_hash', 'self_update_task_target',
                      'node_heartbeat', 'heartbeat_identity_authority', 'worker_runtime_identity_authority'}
        or 'retry_delay' in node.name or 'execution_pin' in node.name
    ):
        functions.append({'name': node.name, 'start': node.lineno, 'end': node.end_lineno})
out['sources']['main.py'] = {'path': str(API / 'main.py'), 'sha256': sha(main_raw),
                             'mtime': datetime.fromtimestamp((API / 'main.py').stat().st_mtime, timezone.utc).isoformat(),
                             'functions': functions}
mux_raw = read(API / 'worker_transport_mux.py')
out['sources']['worker_transport_mux.py'] = {
    'path': str(API / 'worker_transport_mux.py'), 'sha256': sha(mux_raw), 'source': mux_raw.decode()}

manifest_path = ROOT / '11_packages/local-worker-client_windows_v1_manifest.json'
manifest_raw = read(manifest_path)
manifest = json.loads(manifest_raw)
out['desired_manifest'] = dict(
    path=str(manifest_path), bytes=len(manifest_raw), wire_sha256=sha(manifest_raw),
    semantic_sha256=sha(json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()),
    **choose(manifest, ('worker_version', 'package_hash', 'source_hash', 'package_size_bytes')))
out['desired_pins_match'] = (
    sha(manifest_raw) == '9f803385c2afd1d1a7e816941a6ed3221579904903387a26bca2b8a3aa52abea'
    and manifest.get('package_hash') == '13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc'
    and manifest.get('source_hash') == '850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44')

c = sqlite3.connect((ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=3)
c.execute('PRAGMA query_only=ON')
c.execute('BEGIN')
deadline = time.monotonic() + 15
c.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
out['canonical_read_started_at'] = now()
out['canonical_snapshot_max_commit'] = c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]


def canonical(ledger, predicate, params, fields, limit):
    selection = ','.join("json_extract(o.payload_json,'$." + field + "')" for field in fields)
    rows = c.execute(
        'SELECT o.commit_seq,o.ordinal,o.payload_sha256,k.command_id,k.commit_sha256,' + selection +
        ' FROM outbox o JOIN commits k ON k.commit_seq=o.commit_seq WHERE o.ledger_path=? AND ' + predicate +
        ' ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?',
        (str(ROOT / '14_ledgers' / ledger), *params, limit)).fetchall()
    result = []
    for seq, ordinal, payload_sha, command, commit_sha, *values in rows:
        result.append(dict(commit_seq=seq, ordinal=ordinal, payload_sha256=payload_sha,
                           command_id=command, commit_sha256=commit_sha, **dict(zip(fields, values))))
    return result


task_fields = ('task_id', 'task_type', 'target_node', 'status', 'timestamp', 'created_at',
               'claimed_at', 'running_at', 'completed_at', 'lease_expires_at',
               'producer_attestation_status', 'result_fence_status',
               'params.target_worker_version', 'params.package_hash', 'params.source_hash',
               'params.manifest_identity_hash', 'claim_id', 'worker_generation')
task_rows = canonical('tasks.jsonl', "json_extract(o.payload_json,'$.task_id') LIKE ?",
                      (PREFIX + '%',), task_fields, 160)
tasks = {}
for row in task_rows:
    tasks.setdefault(row['task_id'], row)
out['task_rows_examined'] = len(task_rows)
out['task_window_hit_limit'] = len(task_rows) == 160
out['latest_update_tasks'] = list(tasks.values())[:8]
latest_ids = list(tasks)[:4]
evidence_fields = ('task_id', 'evidence_type', 'timestamp', 'stored_as', 'content_sha256',
                   'producer_attestation_status', 'producer_attestation.attestation_status',
                   'producer_attestation.authenticated_scope', 'producer_attestation.runtime_identity_match',
                   'producer_attestation.lineage', 'producer_attestation.runtime_identity',
                   'producer_attestation.artifact_binding', 'claim_id', 'worker_generation')
indexes = canonical('evidence_index.jsonl',
                    "json_extract(o.payload_json,'$.task_id') IN (" + ','.join('?' for _ in latest_ids) + ')',
                    latest_ids, evidence_fields, 40) if latest_ids else []
for row in indexes:
    for key in ('producer_attestation.lineage', 'producer_attestation.runtime_identity',
                'producer_attestation.artifact_binding'):
        if isinstance(row.get(key), str):
            row[key] = json.loads(row[key])
        if isinstance(row.get(key), dict):
            row[key] = choose(row[key], ('task_id', 'node_id', 'claim_id', 'worker_generation',
                'runtime_instance_id', 'runtime_source_hash', 'worker_version', 'package_hash',
                'source_hash', 'manifest_identity_hash', 'evidence_id', 'content_sha256', 'sha256'))
out['update_evidence_indexes'] = indexes

node_fields = ('event', 'node_id', 'timestamp', 'last_seen', 'worker_version', 'package_hash',
               'source_hash', 'runtime_source_hash', 'manifest_identity_hash', 'canonical_authoritative',
               'registration_authority_reason', 'credential_scope', 'runtime_instance_id',
               'worker_generation', 'current_task', 'current_claim_id', 'status')
out['recent_canonical_heartbeats'] = canonical('heartbeats.jsonl',
    "json_extract(o.payload_json,'$.node_id')=?", ('local-01',), node_fields, 5)
out['recent_canonical_registrations'] = canonical('nodes.jsonl',
    "json_extract(o.payload_json,'$.node_id')=?", ('local-01',), node_fields, 3)
out['canonical_read_finished_at'] = now()
c.close()

nodepath = ROOT / '14_ledgers/latest_node_state.json'
node_raw = read(nodepath)
out['latest_node_projection'] = {
    'path': str(nodepath), 'sha256': sha(node_raw),
    'node': choose(json.loads(node_raw).get('workers', {}).get('local-01', {}), node_fields)}

out['raw_update_evidence'] = []
seen = set()
for index in indexes:
    if index['evidence_type'] != 'worker_self_update' or index['task_id'] in seen:
        continue
    seen.add(index['task_id'])
    name = index['stored_as']
    assert name and Path(name).name == name, 'evidence_path_refused'
    p = ROOT / '03_evidence/inbox' / name
    raw = read(p, 1048576)
    assert sha(raw) == index['content_sha256'], 'evidence_hash_mismatch'
    row = json.loads(raw)
    assert row.get('task_id') == index['task_id'] and row.get('node_id') == 'local-01'
    fields = ('schema_version', 'task_id', 'task_type', 'node_id', 'started_at', 'finished_at',
              'current_version', 'current_runtime_source_hash', 'current_runtime_instance_id',
              'status_ok', 'update_state', 'target_version', 'expected_package_hash',
              'actual_package_hash', 'expected_source_hash', 'actual_source_hash',
              'restart_after_result', 'activation_pending', 'fetch_stage', 'failure_phase',
              'download_stage', 'bytes_received', 'response_status', 'content_length')
    view = choose(row, fields)
    error = str(row.get('error') or '')
    view['error'] = error if error in ('', 'The read operation timed out') else '[REDACTED_NON_ALLOWLIST_ERROR]'
    view['error_sha256'] = sha(error.encode())
    view['present_stage_keys'] = sorted(k for k in row if any(x in k for x in ('stage', 'phase', 'byte', 'length', 'target')))
    out['raw_update_evidence'].append({'path': str(p), 'sha256': sha(raw), 'bytes': len(raw), 'redacted': view})

out['archived_106_candidates'] = [str(p) for p in (ROOT / '11_packages').glob('*106*') if p.is_file()][:20]
out['services'] = {}
out['journal'] = {}
allowed_routes = {'/api/node/heartbeat', '/api/node/register', '/api/task/claim',
                  '/api/task/result', '/api/evidence/upload'}
for unit in ('cloud-hub-api.service', 'cloud-hub-api-tls.service', 'cloud-hub-worker-transport-mux.service'):
    props = run(['systemctl', 'show', unit, '--no-pager', '-p', 'Id', '-p', 'ActiveState',
                 '-p', 'MainPID', '-p', 'NRestarts', '-p', 'ExecMainStartTimestamp', '-p', 'ExecStart'])
    out['services'][unit] = props
    lines = run(['journalctl', '-u', unit, '--since', '2026-09-09 15:00:00 UTC',
                 '-n', '1200', '-o', 'json', '--no-pager']).splitlines()
    events = []
    counts = {}
    for line in lines:
        row = json.loads(line)
        msg = str(row.get('MESSAGE') or '')
        match = re.search(r'"(GET|POST|HEAD) ([^ ?\"]+)[^\"]*" (\d{3})', msg)
        if match:
            method, route, status = match.groups()
            if route not in allowed_routes and not route.startswith('/api/package/'):
                continue
            key = method + ' ' + route + ' ' + status
            counts[key] = counts.get(key, 0) + 1
            events.append({'unix_us': row.get('__REALTIME_TIMESTAMP'), 'method': method,
                           'path': route, 'status': int(status)})
        else:
            kinds = re.findall(r'(?:TimeoutError|ConnectionResetError|BrokenPipeError|RuntimeError|Errno \d+)', msg)
            if kinds:
                events.append({'unix_us': row.get('__REALTIME_TIMESTAMP'), 'error_kinds': kinds})
    out['journal'][unit] = {'since': '2026-09-09T15:00:00Z', 'rows_examined': len(lines),
                            'hit_limit': len(lines) == 1200, 'counts': counts, 'events': events[-80:]}

out['finished_at'] = now()
out['redaction'] = 'Allowlisted metadata only; no credentials, tokens, arbitrary errors, peer IPs or protected outcomes.'
print(json.dumps(out, indent=2, sort_keys=True))
