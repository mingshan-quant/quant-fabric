"""Freeze local R2 correlation successor without deployment or test reruns."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
N = HERE.parent.parent.parent


def identity(path):
    data = path.read_bytes()
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def save(name, value):
    with (HERE / name).open('x') as handle:
        json.dump(value, handle, indent=2)
        handle.write('\n')


old = HERE / 'preimage/worker_transport_mux.py'
new = HERE / 'candidate/worker_transport_mux.py'
parent = HERE.parent / 'candidate/worker_transport_mux.py'
front = N / 'frontend-source.json'
captured = json.loads(front.read_bytes())
assert old.read_bytes() == captured['text'].encode()
assert identity(old)['sha256'] == captured['sha256']
test = HERE / 'test-receipt-20260913T172646806066Z.json'
proof = json.loads(test.read_bytes())
assert proof['pass'] and proof['tests'] == 16 and proof['sources_unchanged']
assert proof['failures'] == proof['errors'] == proof['network_calls'] == 0
assert proof['sources'] == [identity(old), identity(new)]
constants = {node.targets[0].id: node.value.value
             for node in ast.parse(new.read_bytes()).body
             if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
             and isinstance(node.value, ast.Constant)}
budgets = {'CONNECT_TIMEOUT_SECONDS': 10.0, 'DRAIN_TIMEOUT_SECONDS': 30.0,
           'CLOSE_TIMEOUT_SECONDS': 30.0, 'HALF_CLOSE_IDLE_SECONDS': 60.0}
assert all(constants[name] == value for name, value in budgets.items())
for name, base in [('candidate.diff', old), ('correlation-successor.diff', parent)]:
    with (HERE / name).open('x') as handle:
        handle.write(''.join(difflib.unified_diff(
            base.read_text().splitlines(True), new.read_text().splitlines(True),
            fromfile=str(base.relative_to(HERE.parent)),
            tofile='r2/candidate/worker_transport_mux.py')))
save('manifest.json', {
    'at': datetime.now(timezone.utc).isoformat(),
    'status': 'LOCAL_R2_READY_FOR_MAIN_INTEGRATION',
    'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'defect': 'QF-DEFECT-PAIRED-PRIVATE-DOWNLOAD-POST-SUCCESSOR-20260913',
    'scope': 'mux bounded cleanup plus opaque connection/address correlation only',
    'target': captured['path'],
    'before_sha256': identity(old)['sha256'],
    'after_sha256': identity(new)['sha256'],
    'supersedes_staged_only': identity(HERE.parent / 'manifest.json'),
    'frontend_snapshot': identity(front),
    'test_receipt': identity(test),
    'counterfactual_reference': identity(HERE.parent / 'counterfactual-proof-reference.json'),
    'budgets_seconds': budgets,
    'half_close_policy': 'Opposite direction continues; only no-progress idle is bounded. No total transfer deadline.',
    'correlation': 'Validated backend socket local IP/port in failure and end; shared opaque connection_id and scoped byte counts. No request or TLS payload logging.',
    'byte_scope': 'Opaque transport counters, not artifact bytes or receiver acknowledgment.',
    'rollback': {
        'source': identity(old),
        'behavior_proof': 'Same isolated harness runs original source, reproduces old cleanup/sibling/idle defects, and proves exact full response on clean half-close in both versions.',
        'live_restore_exercised': False,
        'owner': 'Main; compare-and-swap against observed deployment identity before applying or restoring.'},
    'proof_limits': [
        'Actual asyncio stream coroutines and injected writer/transport faults, not kernel sockets.',
        'Tests use shortened failure budgets; production constants separately checked.',
        'Historical private-download timeout attribution remains unproven.',
        'Live 117 success with unchanged mux/API excludes deterministic server failure, not intermittent failure.',
        'No new total idle timeout for connections with both directions still open.',
        'No live recovery, Worker receipt, or independent acceptance claimed.'],
    'files': [identity(path) for path in sorted(HERE.rglob('*')) if path.is_file()],
    'hub_writes': False, 'network_calls': 0, 'api_modified': False,
    'worker_modified': False, 'deployment_owner': 'Main',
    'independent_acceptance': False})
print(json.dumps({'candidate': identity(new), 'manifest': identity(HERE / 'manifest.json')}))
