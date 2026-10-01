"""Native heartbeat readback and two existing package GETs; stdout only."""
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import subprocess
import time
import urllib.request

ROOT = Path('/opt/quant-fabric')


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fields(value, keys):
    return {k: value[k] for k in keys if k in value}


out = {'started_at': now(), 'read_only': True}
identity = {'hostname': socket.gethostname()}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for key in ('instance-id', 'region-id', 'eipv4'):
    with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
        identity[key] = response.read(256).decode().strip()
assert tuple(identity[k] for k in ('hostname', 'instance-id', 'region-id', 'eipv4')) == (
    'cloud-hub-01', 'i-j6c5p1lit9c8w4oq4wlr', 'cn-hongkong', '47.239.19.85')
out['identity'] = identity


def native_tail(name, predicate, allow, limit=524288):
    path = ROOT / '14_ledgers' / name
    assert path.is_file() and not path.is_symlink()
    with path.open('rb') as stream:
        offset = max(0, path.stat().st_size - limit)
        stream.seek(offset)
        if offset:
            stream.readline()
        start = stream.tell()
        raw = stream.read(limit)
    rows = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if predicate(row):
            rows.append({'raw_line_sha256': sha(line), 'redacted': fields(row, allow)})
    return {'path': str(path), 'tail_start_offset': start, 'tail_bytes': len(raw),
            'tail_sha256': sha(raw), 'matching_rows_in_tail': len(rows), 'latest': rows[-6:]}


node_fields = ('node_id', 'timestamp', 'last_seen', 'event', 'worker_version', 'source_hash',
               'runtime_source_hash', 'package_hash', 'manifest_identity_hash', 'runtime_instance_id',
               'canonical_authoritative', 'registration_authority_reason', 'credential_scope',
               'current_task', 'current_claim_id', 'worker_generation')
out['heartbeats'] = native_tail('heartbeats.jsonl', lambda r: r.get('node_id') == 'local-01', node_fields)
out['task_generation'] = native_tail('task_generation.jsonl',
    lambda r: any(str(r.get(k, '')).startswith('worker-self-update-local-01-001-08')
                  for k in ('task_id', 'source_task_id', 'created_task_id', 'existing_task_id')),
    ('timestamp', 'event', 'reason', 'skip_reason', 'target_node', 'task_id', 'source_task_id',
     'created_task_id', 'existing_task_id', 'retry_not_before', 'completed_at', 'cooldown_seconds',
     'target_version', 'package_hash', 'proof_status'))
out['listeners'] = subprocess.run(['ss', '-ltnp', 'sport = :18080 or sport = :18443 or sport = :18081'],
    capture_output=True, text=True, check=True, timeout=5).stdout


def fetch(filename, expected, cap):
    record = {'started_at': now(), 'path': '/api/package/' + filename,
              'connect_host': '127.0.0.1', 'connect_port': 18080,
              'tls_server_name': '47.239.19.85', 'bytes_received': 0,
              'expected_sha256': expected, 'retries': 0}
    started = time.monotonic()
    client = http.client.HTTPConnection('47.239.19.85', 18080, timeout=5)
    stage = 'connect'
    try:
        client.sock = socket.create_connection(('127.0.0.1', 18080), timeout=5)
        stage = 'tls'
        context = ssl.create_default_context(cafile=str(ROOT / '09_configs/cloud-hub-api/tls/worker-ca.pem'))
        client.sock = context.wrap_socket(client.sock, server_hostname='47.239.19.85')
        stage = 'headers'
        client.request('GET', record['path'], headers={
            'Connection': 'close', 'User-Agent': 'qf-transport-r2-readonly/1'})
        response = client.getresponse()
        record.update(status=response.status, headers_seconds=time.monotonic() - started,
            headers={k: response.getheader(k) for k in ('Content-Length', 'Content-Type',
                     'Transfer-Encoding', 'X-Content-SHA256')})
        length = int(response.getheader('Content-Length') or '0')
        if response.status != 200 or not 0 < length <= cap:
            record['refused'] = True
            return record
        stage = 'body'
        digest = hashlib.sha256()
        while record['bytes_received'] < length:
            chunk = response.read(min(16384, length - record['bytes_received']))
            if not chunk:
                break
            digest.update(chunk)
            record['bytes_received'] += len(chunk)
            if time.monotonic() - started > 15:
                raise TimeoutError('bounded_total_deadline')
        record.update(body_sha256=digest.hexdigest(), complete=record['bytes_received'] == length,
            expected_hash_match=digest.hexdigest() == expected,
            header_hash_match=digest.hexdigest() == response.getheader('X-Content-SHA256'))
    except Exception as exc:
        record.update(failure_stage=stage, exception_type=type(exc).__name__)
    finally:
        client.close()
        record['finished_at'] = now()
        record['total_seconds'] = time.monotonic() - started
    return record


out['probes'] = []
for filename, expected, cap in (
    ('local-worker-client_windows_v1_manifest.json',
     '9f803385c2afd1d1a7e816941a6ed3221579904903387a26bca2b8a3aa52abea', 131072),
    ('local-worker-client_windows_v1.zip',
     '13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc', 262144),
):
    receipt = fetch(filename, expected, cap)
    out['probes'].append(receipt)
    if receipt.get('refused') or receipt.get('failure_stage'):
        break
out['finished_at'] = now()
out['limits'] = {'package_gets_max': 2, 'no_fallback': True, 'no_claim_api': True,
                 'no_external_probe': True, 'windows_route_tested': False}
print(json.dumps(out, indent=2, sort_keys=True))
