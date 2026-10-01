"""Bounded, read-only operating snapshot; never infers a new research claim."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal

ROOT = Path('/opt/quant-fabric')
signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('snapshot_10s')))
signal.alarm(10)


def doc(rel):
    path = ROOT / rel
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_input:' + rel)
    value = path.read_bytes()
    return json.loads(value), hashlib.sha256(value).hexdigest()


now = datetime.now(timezone.utc)
nodes, node_sha = doc('14_ledgers/latest_node_state.json')
registry, registry_sha = doc('09_configs/research_programs_v1.json')
receiver, receiver_sha = doc('09_configs/research_settlement_receiver.json')
worker = nodes.get('workers', {}).get('local-01', {})
seen = worker.get('last_seen')
age = (now - datetime.fromisoformat(seen)).total_seconds() if seen else None
selected = {key: worker.get(key) for key in (
    'last_seen', 'worker_version', 'runtime_pid', 'runtime_instance_id',
    'source_hash', 'runtime_source_hash', 'package_hash', 'manifest_identity_hash',
    'canonical_authoritative', 'canonical_runtime_freshness_proven',
    'latest_observation_authoritative', 'identity_conflict', 'status')}
st = os.statvfs(ROOT)
data = {'schema_version': 'bounded_successor_operating_observation_v1',
        'at_utc': now.isoformat(), 'business_timezone': 'Asia/Shanghai',
        'capacity': {'filesystem_id': st.f_fsid, 'fragment_bytes': st.f_frsize,
                     'total_bytes': st.f_blocks * st.f_frsize,
                     'used_bytes': (st.f_blocks - st.f_bfree) * st.f_frsize,
                     'available_bytes': st.f_bavail * st.f_frsize,
                     'free_inodes': st.f_favail, 'hard_75_percent_applies': False},
        'worker': {**selected, 'age_seconds': age,
                   'heartbeat_fresh_at_observation': age is not None and 0 <= age <= 180
                    and 'local-01' in nodes.get('active_worker_nodes', []),
                   'evidence_basis': 'Hub_heartbeat_not_direct_Windows_probe',
                   'new_research_claim_inferred': False},
        'source_hashes': {'node_state': node_sha, 'program_registry': registry_sha,
                          'receiver_config': receiver_sha},
        'development_supply': registry.get('development_supply'),
        'receiver': {key: receiver.get(key) for key in ('enabled', 'expires_at', 'max_events')},
        'new_allocation_proven': False, 'production_mutation': False,
        'model_calls': 0, 'economic_executions': 0}
print(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False))
