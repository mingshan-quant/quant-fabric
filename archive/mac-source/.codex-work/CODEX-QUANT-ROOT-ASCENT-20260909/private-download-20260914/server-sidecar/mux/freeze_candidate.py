"""Append-only mux candidate package; no deployment or network."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
N = HERE.parent.parent


def identity(path):
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size}


def save(name, value):
    with (HERE / name).open('x') as handle:
        json.dump(value, handle, indent=2)


old = HERE / 'preimage/worker_transport_mux.py'
new = HERE / 'candidate/worker_transport_mux.py'
front = N / 'frontend-source.json'
captured = json.loads(front.read_bytes())
assert identity(old)['sha256'] == captured['sha256']
assert old.read_bytes() == captured['text'].encode()
test = HERE / 'test-receipt-20260913T172222562210Z.json'
proof = json.loads(test.read_bytes())
assert proof['pass'] and proof['tests'] == 13 and proof['sources_unchanged']
assert proof['sources'] == [identity(old), identity(new)]
with (HERE / 'candidate.diff').open('x') as handle:
    handle.write(''.join(difflib.unified_diff(old.read_text().splitlines(True), new.read_text().splitlines(True),
                                            fromfile='preimage/worker_transport_mux.py',
                                            tofile='candidate/worker_transport_mux.py')))
live_path = N / 'probe117/canonical-2026-09-13T171740846718+0000.json'
live = json.loads(live_path.read_bytes())
row = next(row['record'] for row in live['records'] if row['commit'] == 3384 and row['ledger'].endswith('/results.jsonl'))
detail = row['details']
assert row['status'] == 'success' and detail['engine_started'] is False
assert detail['diagnostic']['input']['bytes'] == 268972
save('counterfactual-proof-reference.json', {'source': identity(live_path),
     'chain_commits': sorted(set(row['commit'] for row in live['records'])),
     'result_status': row['status'], 'engine_started': detail['engine_started'],
     'input_bytes': detail['diagnostic']['input']['bytes'],
     'input_sha256': detail['diagnostic']['input']['sha256']['value'],
     'quality_event_count': len(detail['quality']['event_ids']),
     'economic_result': False,
     'unchanged_api_mux_at_success': 'Main runtime observation; do not infer loaded identity solely from result record',
     'sampler_timeout': 'Main reports PROBE_FAILURE, no saved samples, no subject failure conclusion'})
save('manifest.json', {'at': datetime.now(timezone.utc).isoformat(),
     'status': 'LOCAL_CANDIDATE_READY_FOR_MAIN_REVIEW',
     'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
     'defect': 'QF-DEFECT-PAIRED-PRIVATE-DOWNLOAD-POST-SUCCESSOR-20260913',
     'scope': 'mux connection lifecycle only; not historical timeout attribution',
     'target': captured['path'], 'before_sha256': identity(old)['sha256'], 'after_sha256': identity(new)['sha256'],
     'frontend_snapshot': identity(front), 'test_receipt': identity(test),
     'previous_server_audit': identity(HERE.parent / 'manifest.json'),
     'files': [identity(path) for path in sorted(HERE.rglob('*')) if path.is_file()],
     'hub_writes': False, 'network_calls': 0, 'api_modified': False,
     'deployment_owner': 'Main', 'independent_acceptance': False,
     'known_gap': 'No live TCP/Kernel-state recovery validation; Main must integrate idle transition and receiver proof'})
print(json.dumps({'candidate': identity(new), 'manifest': identity(HERE / 'manifest.json')}))
