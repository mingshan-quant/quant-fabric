"""Bounded counterfactual check against real originals; NOT a deployment."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
R32 = HERE.parent / 'settlement-effective-decisions-r32'
SOURCE_ID = R32 / 'installed_sources24.py'
ORIGINAL = HERE.parent / 'source/10_scripts/research_development_finite_allocation.py'
CANDIDATE = HERE / 'research_development_finite_allocation.py'
ORIGINAL_SHA = '45a32f83b75a0c3ab49d5ab0a5c53184a58fba652f1b2fde88600e5867c873dc'
TAIL = '''
root = Path('/opt/quant-fabric')
F, source_proof = installed(root)
live_source = bounded(root, '10_scripts/research_development_finite_allocation.py', ORIGINAL_PIN, 131072)
before = bounded(root, '09_configs/research_programs_v1.json')
registry = json.loads(before)
ref = {k: registry['development_supply'][k] for k in ('path', 'sha256')}
policy_before = bounded(root, ref['path'], ref['sha256'])
old_error = None
try:
    F.settled_predecessor(root, ref, registry)
except ValueError as exc:
    old_error = str(exc)
original_tree = ast.parse(live_source)
candidate_tree = ast.parse(CANDIDATE_SOURCE)
def retained(tree):
    return ast.dump(ast.Module(body=[node for node in tree.body if not (
        isinstance(node, ast.FunctionDef) and node.name == 'settled_predecessor')],
        type_ignores=[]), include_attributes=False)
require(retained(original_tree) == retained(candidate_tree), 'only_predecessor_function_changed')
node = next(node for node in candidate_tree.body if isinstance(node, ast.FunctionDef)
            and node.name == 'settled_predecessor')
candidate_namespace = dict(F.__dict__)
candidate_namespace.pop('_QF_VERIFIED_SOURCE_SHA', None)
candidate_namespace.pop('_LOADED_SOURCE_SHA', None)
candidate_namespace['__name__'] = '_unadopted_r33_predecessor_counterfactual'
candidate_namespace['__file__'] = '<unadopted-r33:' + CANDIDATE_PIN + '>'
exec(compile(ast.Module(body=[node], type_ignores=[]), candidate_namespace['__file__'],
             'exec', dont_inherit=True), candidate_namespace)
candidate_error = None
try:
    candidate_namespace['settled_predecessor'](root, ref, registry)
except ValueError as exc:
    candidate_error = str(exc)
require(bounded(root, '09_configs/research_programs_v1.json') == before
        and bounded(root, ref['path'], ref['sha256']) == policy_before
        and bounded(root, '10_scripts/research_development_finite_allocation.py', ORIGINAL_PIN, 131072)
        == live_source, 'production_identity_or_policy_changed')
print(json.dumps({'schema_version': 'r33_predecessor_counterfactual_readonly_v1',
    'status': 'PASS_CANDIDATE_ON_REAL_ORIGINALS_ONLY' if
        old_error == 'finite_allocation:predecessor_unsettled_request' and candidate_error is None
        else 'BLOCKER_PRESERVED_NOT_QUALIFIED',
    'original_error': old_error, 'candidate_error': candidate_error,
    'policy': ref, 'source_provenance': source_proof,
    'original_source_sha256': ORIGINAL_PIN, 'candidate_source_sha256': CANDIDATE_PIN,
    'production_deployed': False, 'candidate_source_qualification': None,
    'new_policy_qualified': False, 'model_calls': 0, 'economic_reruns': 0,
    'production_mutation': False, 'old_budget_changed': False}, sort_keys=True))
'''


def main():
    collector = Path(__file__).resolve()
    collector_bytes = collector.read_bytes()
    fence_path = R32 / 'probe_sources24.py'
    fence_bytes = fence_path.read_bytes()
    identity = SOURCE_ID.read_bytes()
    old = ORIGINAL.read_bytes()
    candidate = CANDIDATE.read_bytes()
    if hashlib.sha256(old).hexdigest() != ORIGINAL_SHA or len(candidate) > 131072:
        raise ValueError('exact_original_and_bounded_candidate')
    source_tree = ast.parse(identity)
    source_tree.body = [node for node in source_tree.body
                        if not (isinstance(node, ast.If) and
                                ast.unparse(node.test) == "__name__ == '__main__'")]
    spec = importlib.util.spec_from_file_location('_read_only_probe_prefix', fence_path)
    fence = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fence)
    prefix = fence.PREFIX.replace('alarm(12)', 'alarm(20)').replace('(12, 13)', '(20, 21)')
    stdin = (prefix + '\nimport ast, json\n' + ast.unparse(source_tree)
             + '\nORIGINAL_PIN = ' + repr(ORIGINAL_SHA)
             + '\nCANDIDATE_PIN = ' + repr(hashlib.sha256(candidate).hexdigest())
             + '\nCANDIDATE_SOURCE = ' + repr(candidate.decode()) + '\n' + TAIL).encode()
    folder = HERE / ('readonly-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir(mode=0o700)
    started = datetime.now(timezone.utc).isoformat()
    tick = time.monotonic()
    args = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
            '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=1',
            'cloud-hub-01', 'timeout 24s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    try:
        completed = subprocess.run(args, input=stdin, capture_output=True, timeout=32)
        rc, out, err, failure = completed.returncode, completed.stdout, completed.stderr, None
    except subprocess.TimeoutExpired as exc:
        rc, out, err, failure = None, exc.stdout or b'', exc.stderr or b'', 'TRANSPORT_TIMEOUT_NO_RETRY'
    if len(out) > 131072 or len(err) > 131072:
        raise ValueError('capture_bound')
    for name, raw in [('stdout.raw', out), ('stderr.raw', err)]:
        with (folder / name).open('xb') as stream:
            stream.write(raw)
    result = json.loads(out) if rc == 0 else None
    unchanged = {'candidate': CANDIDATE.read_bytes() == candidate,
                 'source_factory': SOURCE_ID.read_bytes() == identity,
                 'original': ORIGINAL.read_bytes() == old,
                 'fence': fence_path.read_bytes() == fence_bytes,
                 'collector': collector.read_bytes() == collector_bytes}
    status = ('FAILURE_LOCAL_IDENTITY_CHANGED' if not all(unchanged.values()) else
              result['status'] if result else 'FAILURE_PRESERVED')
    receipt = {'schema_version': 'r33_predecessor_probe_receipt_v2', 'started_at_utc': started,
               'ended_at_utc': datetime.now(timezone.utc).isoformat(),
               'elapsed_seconds': round(time.monotonic() - tick, 3), 'ssh_exit_code': rc,
               'failure': failure, 'result': result,
               'source_factory_sha256': hashlib.sha256(identity).hexdigest(),
               'candidate_sha256': hashlib.sha256(candidate).hexdigest(),
               'original_sha256': hashlib.sha256(old).hexdigest(),
               'fence_sha256': hashlib.sha256(fence_bytes).hexdigest(),
               'collector_sha256': hashlib.sha256(collector_bytes).hexdigest(),
               'stdin_sha256': hashlib.sha256(stdin).hexdigest(),
               'stdout_sha256': hashlib.sha256(out).hexdigest(),
               'stderr_sha256': hashlib.sha256(err).hexdigest(),
               'candidate_unchanged': unchanged['candidate'],
               'local_identity_unchanged': unchanged,
               'status': status}
    raw = (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n').encode()
    with (folder / 'receipt.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'path': str(folder / 'receipt.json'), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'status': receipt['status'], 'ssh_exit_code': rc,
                      'elapsed_seconds': receipt['elapsed_seconds']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
