"""Only v4->v5 verifier integration. Prior guard source tests are not rerun."""
import ast
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

OWN = Path(__file__).resolve().parent
SNAP = OWN / 'snapshot'
PRIOR = OWN.parent
spec = importlib.util.spec_from_file_location('independent_v5', SNAP / 'enable_v7.py')
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
POLICY = (PRIOR / 'activation-followup-v4/snapshot/inputs/10_scripts/task_lifecycle_closure_audit.py').read_bytes()
API_SOURCE = (PRIOR / 'task-execution-pin-guard/snapshot/candidate_main.py').read_bytes()
OLD_API = (PRIOR / 'task-execution-pin-guard/snapshot/preimage_main.py').read_bytes()
assert e.sha(API_SOURCE) == e.CLAIM_API_SHA256
fixture_path = PRIOR / 'activation-followup-v3/probe.py'
fixture = next(n for n in ast.parse(fixture_path.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'Fixture')
exec(compile(ast.Module(body=[fixture], type_ignores=[]), str(fixture_path), 'exec'))
ROWS = []


def prepare(name):
    f = Fixture(name)
    path = f.root / e.CLAIM_API_PATH
    path.parent.mkdir(parents=True)
    path.write_bytes(API_SOURCE)
    f.api.root, f.api.pins = f.root, {}
    f.api.verify_claim_pin_guard = e.NativeAPI.verify_claim_pin_guard.__get__(f.api)
    f.api.check_modules = e.NativeAPI.check_modules.__get__(f.api)
    manifest = {'worker_version': '1.1.23.108', 'package_hash': f.expected['package_hash'], 'source_hash': f.expected['source_hash']}
    raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    (f.root / e.WORKER_MANIFEST).write_bytes(raw)
    f.expected['manifest_identity_hash'] = f.identity['manifest_identity_hash'] = e.sha(raw)
    f.gate.update(dispatch_eligible=False, decision='DEFER_EXTERNAL_BLOCKER', blockers=['canonical_runtime_stale'])
    f.api.preview = lambda *args, **kwargs: None
    return f


def record(name, callback):
    try:
        met, detail = callback()
        row = {'name': name, 'met': bool(met), 'detail': detail}
    except Exception as exc:
        row = {'name': name, 'met': False, 'harness_or_unexpected_error': type(exc).__name__ + ':' + str(exc)}
    ROWS.append(row)
    print(json.dumps({k: v for k, v in row.items() if k != 'detail'}))


def verifier(kind):
    f = prepare('verify_' + kind)
    path = f.root / e.CLAIM_API_PATH
    if kind == 'old_source': path.write_bytes(OLD_API)
    if kind == 'modified_source': path.write_bytes(API_SOURCE + b'\n# changed\n')
    if kind == 'missing_source': path.unlink()
    try:
        proof = f.api.verify_claim_pin_guard(f.root if kind != 'wrong_root' else OWN, f.task)
        error = None
    except Exception as exc:
        proof, error = None, type(exc).__name__ + ':' + str(exc)
    if kind == 'exact_source':
        met = proof['api_sha256'] == e.CLAIM_API_SHA256 and proof['scope'] == 'PINNED_API_SOURCE_ONLY'
        met &= proof['running_service_identity'] == 'MAIN_EXTERNAL_DEPLOYMENT_RECEIPT_REQUIRED'
        met &= proof['api_imported'] is False and proof['cross_ledger_cas_claimed'] is False
        met &= proof['atomic_guard_line'] < proof['atomic_append_line'] and f.api._claim_api_verified is True
    else:
        met = error is not None and not getattr(f.api, '_claim_api_verified', False)
    return met and not (f.root / 'report').exists(), {'proof': proof, 'error': error}
for kind in ('exact_source', 'old_source', 'modified_source', 'missing_source', 'wrong_root'):
    record('verifier_' + kind, lambda k=kind: verifier(k))


def run_wait(f):
    return f.outcome(lambda: e.run(f.root, e.sha(f.original), f.new_sha, f.api,
        f.root / 'report', f.root / 'observer.lock', register_wait=True, old_sha=f.old_sha))


def integration(kind):
    f = prepare(kind)
    path = f.root / e.CLAIM_API_PATH
    if kind == 'preview_drift':
        f.api.preview = lambda *args, **kwargs: path.write_bytes(API_SOURCE + b'\n# preview drift\n')
    if kind == 'postwrite_drift':
        original = f.api.validate_registered_task
        def validate(task, root):
            original(task, root)
            path.write_bytes(API_SOURCE + b'\n# postwrite drift\n')
        f.api.validate_registered_task = validate
    out = run_wait(f)
    if kind == 'preview_drift':
        met = out['actual_registry_state'] == 'PREIMAGE' and out['error'] == 'ValueError'
        met &= out['result']['message'] == 'CAS:main.py' and not (f.root / 'report/intent.json').exists()
    elif kind == 'postwrite_drift':
        met = out['actual_registry_state'] == 'PREIMAGE' and out['result']['status'] == 'ROLLED_BACK'
        met &= out['result']['primary_error']['code'] == 'CAS:main.py'
    else:
        met = out['result']['status'] == 'REGISTERED_NATIVE_OBSERVER_NO_ADMISSION'
        proof = out['result']['claim_pin_guard_proof']
        met &= proof['scope'] == 'PINNED_API_SOURCE_ONLY' and proof['api_imported'] is False
        path.write_bytes(API_SOURCE + b'\n# later API change\n')
        fresh = SimpleNamespace(**{k: v for k, v in vars(f.api).items() if k != '_claim_api_verified'})
        fresh.check_modules = e.NativeAPI.check_modules.__get__(fresh)
        intent = f.root / 'report/intent.json'
        restored = f.outcome(lambda: e.restore(f.root, intent, e.sha(intent.read_bytes()), e.sha(f.original),
            fresh, f.root / 'observer.lock'))
        met &= restored['result']['status'] == 'RESTORED' and restored['actual_registry_state'] == 'PREIMAGE'
        out['fresh_restore'] = restored
    return met, out
for kind in ('preview_drift', 'postwrite_drift', 'fresh_restore_after_api_change'):
    record(kind, lambda k=kind: integration(k))


def unchanged_boundaries():
    old = ast.parse((PRIOR / 'activation-followup-v4/snapshot/enable_v7.py').read_text())
    new = ast.parse((SNAP / 'enable_v7.py').read_text())
    top = lambda tree, name: next(n for n in tree.body if getattr(n, 'name', None) == name)
    methods = lambda tree, name: next(n for n in top(tree, 'NativeAPI').body if getattr(n, 'name', None) == name)
    same = {name: ast.dump(top(old, name)) == ast.dump(top(new, name)) for name in
        ('FileIO', 'change', 'desired_binding', 'wait_worker_check', 'recount', 'canonical_write_fence')}
    same['NativeAPI.preview'] = ast.dump(methods(old, 'preview')) == ast.dump(methods(new, 'preview'))
    pins = json.loads((SNAP / 'MODULE_PINS.json').read_bytes())
    original = json.loads((OWN.parents[1] / 'research/v7-activation-pins.json').read_bytes())
    same['nine_module_map'] = len(pins) == 9 and all(pins.get(k) == v for k, v in original.items())
    source = PRIOR / 'activation-followup-v4/snapshot/inputs/10_scripts'
    same['kernel_capacity_pins'] = all(pins[name] == e.sha((source / name).read_bytes()) for name in ('v8_canonical_kernel.py', 'capacity_guard.py'))
    return all(same.values()), same
record('v4_wait_private_preview_recovery_and_module_pins_unchanged', unchanged_boundaries)

results = {'cases': ROWS, 'met': sum(row['met'] for row in ROWS), 'total': len(ROWS),
    'scope': 'v4-to-v5 guard verifier integration only', 'prior_11_guard_cases_rerun': False,
    'Hub_access': False, 'production_writes': False, 'economic_outcome_access': False,
    'builder_tests_imported': False, 'service_imported_or_running_identity_verified': False}
with (OWN / 'RESULTS.json').open('x') as handle: json.dump(results, handle, indent=2)
print(json.dumps({k: v for k, v in results.items() if k != 'cases'}))
