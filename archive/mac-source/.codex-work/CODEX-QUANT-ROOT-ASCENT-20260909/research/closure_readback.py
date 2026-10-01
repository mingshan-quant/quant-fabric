"""Bounded task/control readback; no outcome reads, auth exports or mutations."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time

ROOT = Path('/opt/quant-fabric')
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
D = ROOT / '04_reports' / MISSION


def digest(path):
    if not path.is_file() or path.is_symlink():
        return None
    assert path.stat().st_size < 4 * 1024 * 1024
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tail(path, size=524288):
    if not path.is_file() or path.is_symlink():
        return []
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size-size))
        if stream.tell():
            stream.readline()
        return stream.read(size).decode('utf-8', errors='replace').splitlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assert socket.gethostname() == 'cloud-hub-01'
    assert args.output.is_relative_to(D) and not args.output.exists()
    c = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
    c.execute('pragma query_only=on')
    deadline = time.monotonic()+8
    c.set_progress_handler(lambda:int(time.monotonic() > deadline), 10000)
    rows = c.execute('select commit_seq,ordinal,payload_json from outbox where ledger_path=? order by commit_seq desc,ordinal desc limit 1000',
                     (str(ROOT/'14_ledgers/tasks.jsonl'),)).fetchall()
    c.close()
    tasks, seen = [], set()
    fields = ('task_id','task_type','status','created_at','claimed_at','running_at',
              'completed_at','lease_expires_at','worker_generation','producer_attestation_status','result_fence_status')
    for seq, ordinal, raw in rows:
        row = json.loads(raw)
        tid = row.get('task_id')
        if tid in seen:
            continue
        seen.add(tid)
        if len(seen) <= 8 or str(tid).startswith('root-ascent-20260909-v7') or row.get('status') in ('pending','claimed','running'):
            tasks.append(dict(commit_seq=seq, ordinal=ordinal, **{k:row.get(k) for k in fields}))
    nodepath = ROOT/'14_ledgers/latest_node_state.json'
    nodes = json.loads(nodepath.read_text())
    node = nodes.get('workers',{}).get('local-01',{})
    node_fields = ('worker_version','runtime_source_hash','runtime_instance_id','package_hash',
                   'manifest_identity_hash','canonical_authoritative','last_seen','last_heartbeat_at',
                   'observed_at','timestamp','current_task','current_task_id','identity_conflict')
    registry_path = ROOT/'09_configs/research_programs_v1.json'
    registry = json.loads(registry_path.read_text())
    controls = {}
    for name in ('research_program_controller.py','observer_candidate_bridge.py','worker_dispatch_gate.py','capacity_guard.py'):
        controls[name] = digest(ROOT/'10_scripts'/name)
    controls['api'] = digest(ROOT/'06_services/cloud-hub-api/main.py')
    controls['root_pointer'] = digest(ROOT/'00_root_seed/current_root_package.json')
    controls['registry'] = digest(registry_path)
    observations = []
    # Native observer summary rows only; do not export arbitrary log messages.
    for line in tail(ROOT/'05_logs/research_observer.log'):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            observations.append(value)
    retry_rows = []
    for line in tail(ROOT/'14_ledgers/task_generation.jsonl'):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if 'terminal_update_failure_retry_delay' in line:
            retry_rows.append({k:value.get(k) for k in ('timestamp','event','reason','target_node','task_id','retry_after','retry_after_seconds')})
    service = subprocess.run(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service',
        'hermes-gateway-cloud-hub.service','--no-pager','-p','Id','-p','ActiveState','-p','MainPID','-p','ExecMainStartTimestamp'],
        capture_output=True, text=True, check=True, timeout=10).stdout
    # Only the known source selector status is exported, never raw result metrics.
    cache = ROOT/'14_ledgers/research_program_state.json'
    cache_view = None
    if cache.is_file() and cache.stat().st_size < 1048576:
        value = json.loads(cache.read_text())
        cache_view = {k:value.get(k) for k in ('generated_at','schema_version','task_owner')}
        cache_view['programs'] = [{k:p.get(k) for k in ('program_id','status','next_consumer')}
                                  for p in value.get('programs', [])]
    result = dict(task_id=MISSION, observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        scope='bounded canonical task metadata and active controls; not economic outcome or acceptance',
        canonical_task_rows_examined=len(rows), latest_tasks=tasks,
        node={k:node.get(k) for k in node_fields}, node_snapshot_sha256=digest(nodepath),
        node_snapshot_mtime=datetime.datetime.fromtimestamp(nodepath.stat().st_mtime,datetime.timezone.utc).isoformat(),
        active_registry=[e for e in registry['programs'] if e.get('enabled')], control_hashes=controls,
        service_state=service, selector_cache=cache_view, observer_json_rows_in_bounded_tail=len(observations),
        retry_delay_rows=retry_rows[-5:], retry_observation_scope='last 512KiB; no hit is not proof of nonexistence',
        source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    raw = (json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    with args.output.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({'path':str(args.output),'sha256':hashlib.sha256(raw).hexdigest(),'observation':result}))


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    main()
