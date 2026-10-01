"""Affected-only independent WAIT/private-preview probes; no builder test imports."""
import ast
import copy
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import statistics
import sys
import time
from types import ModuleType, SimpleNamespace
from typing import Any
from urllib.parse import urlparse

OWN = Path(__file__).resolve().parent
SNAP = OWN / 'snapshot'
INPUT = SNAP / 'inputs'
spec = importlib.util.spec_from_file_location('independent_v4', SNAP / 'enable_v7.py')
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
POLICY = (INPUT / '10_scripts/task_lifecycle_closure_audit.py').read_bytes()
previous = OWN.parent / 'activation-followup-v3/probe.py'
previous_class = next(n for n in ast.parse(previous.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'Fixture')
exec(compile(ast.Module(body=[previous_class], type_ignores=[]), str(previous), 'exec'))
ROWS = []


def record(name, callback):
    try:
        met, detail = callback()
        row = {'name': name, 'met': bool(met), 'detail': detail}
    except Exception as exc:
        row = {'name': name, 'met': False, 'harness_or_unexpected_error': type(exc).__name__ + ':' + str(exc)}
    ROWS.append(row)
    print(json.dumps({k: v for k, v in row.items() if k != 'detail'}))


def wait_fixture(name):
    f = Fixture(name)
    manifest = {'worker_version': '1.1.23.108', 'source_hash': f.expected['source_hash'], 'package_hash': f.expected['package_hash']}
    raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    (f.root / e.WORKER_MANIFEST).write_bytes(raw)
    f.expected['manifest_identity_hash'] = e.sha(raw)
    f.identity['manifest_identity_hash'] = e.sha(raw)
    f.identity['worker_version'] = 'V1.1.23.106'
    f.gate.update(dispatch_eligible=False, decision='DEFER_EXTERNAL_BLOCKER', blockers=['desired_worker_version_mismatch'])
    f.api.verify_claim_pin_guard = lambda *args: {'scope': 'INDEPENDENT_FINITE_ASSUMPTION_NOT_DEPLOYED_PROOF'}
    f.api.preview = lambda *args, **kwargs: None
    return f


def run_wait(f, event=None):
    return f.outcome(lambda: e.run(f.root, e.sha(f.original), f.new_sha, f.api,
        f.root / 'report', f.root / 'observer.lock', register_wait=True, old_sha=f.old_sha, io=e.FileIO(event)))


def wait_case(kind):
    f = wait_fixture('wait_' + kind)
    before = e.canonical_rows(f.root)
    if kind == 'unknown_blocker': f.gate['blockers'] = ['canonical_runtime_stale', 'untrusted_runtime_identity_conflict']
    if kind == 'retired': f.gate['blockers'] = ['node_retired_from_active_topology']
    if kind == 'manifest_change':
        f.second_gate = lambda: (f.root / e.WORKER_MANIFEST).write_bytes(b'{"worker_version":"1.1.23.109"}')
    if kind == 'postwrite_manifest_change':
        original_validate = f.api.validate_registered_task
        def validate(task, root):
            original_validate(task, root)
            (root / e.WORKER_MANIFEST).write_bytes(b'{"worker_version":"1.1.23.109"}')
        f.api.validate_registered_task = validate
    def event(label):
        if kind == 'final_receipt' and label == 'receipt_final:before_write': raise OSError('injected_receipt_final')
    out = run_wait(f, event)
    if kind == 'control':
        r = out['result']
        met = r.get('status') == 'REGISTERED_NATIVE_OBSERVER_NO_ADMISSION' and r['registration_only'] is True
        met &= r['admission'] is False and r['claim'] is False and r['enqueue'] is False
        met &= r['worker_identity']['observed_decision'] == 'DEFER_EXTERNAL_BLOCKER'
    elif kind in ('final_receipt', 'postwrite_manifest_change', 'manifest_change'):
        met = out['actual_registry_state'] == 'PREIMAGE' and out['error'] is not None
    else:
        met = out['actual_registry_state'] == 'PREIMAGE' and out['result'].get('message') == 'registration_wait_requires_worker_only_blockers'
    return met and e.canonical_rows(f.root) == before, out

for kind in ('control', 'unknown_blocker', 'retired', 'manifest_change', 'postwrite_manifest_change', 'final_receipt'):
    record('wait_' + kind, lambda k=kind: wait_case(k))


def recovery_unchanged():
    before = ast.parse((OWN.parent / 'activation-followup-v3/snapshot/enable_v7.py').read_text())
    after = ast.parse((SNAP / 'enable_v7.py').read_text())
    lookup = lambda tree, name: next(n for n in tree.body if getattr(n, 'name', None) == name)
    names = ('FileIO', 'ActivationFailure', 'canonical_write_fence', 'observe', 'ensure_no_v7_task', 'rollback_behavior')
    same = {name: ast.dump(lookup(before, name)) == ast.dump(lookup(after, name)) for name in names}
    handler = lambda tree: next(n for n in ast.walk(lookup(tree, 'change')) if isinstance(n, ast.ExceptHandler) and n.name == 'primary')
    same['change_primary_recovery_handler'] = ast.dump(handler(before)) == ast.dump(handler(after))
    return all(same.values()), same
record('v3_recovery_AST_preserved', recovery_unchanged)


def native_module(name, root, extra=None, selected=None):
    path = INPUT / '10_scripts' / (name + '.py')
    tree = ast.parse(path.read_text())
    body = []
    for n in tree.body:
        if selected is not None:
            if isinstance(n, ast.FunctionDef) and n.name in selected: body.append(n)
        elif isinstance(n, ast.FunctionDef): body.append(n)
        elif isinstance(n, ast.Assign) and not any(isinstance(t, ast.Name) and t.id in ('ROOT', 'DEFAULT_ROOT') for t in n.targets): body.append(n)
    module = ModuleType(name)
    module.__dict__.update(globals(), ROOT=root, DEFAULT_ROOT=root, active_worker_nodes=lambda *args: ['local-01'])
    module.__dict__.update(extra or {})
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec'), module.__dict__)
    sys.modules[name] = module
    return module


AUDIT = {'root': None, 'opens': [], 'writes': [], 'forbidden': []}
def audit_hook(event, args):
    root = AUDIT['root']
    if root is None or event != 'open' or not isinstance(args[0], (str, bytes, os.PathLike)): return
    path = Path(os.fsdecode(args[0])).absolute()
    if not path.is_relative_to(root): return
    rel = str(path.relative_to(root))
    AUDIT['opens'].append(rel)
    mode, flags = args[1:3]
    writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
    if writing: AUDIT['writes'].append(rel)
    forbidden = ('strategy_artifact_registry.json', 'baseline_lineage_registry.json', 'results.jsonl', 'evidence_index.jsonl')
    if path.name in forbidden or 'structured_result' in rel:
        AUDIT['forbidden'].append(rel)
        raise AssertionError('independent_history_or_cache_access')
sys.addaudithook(audit_hook)


class PrivatePreview:
    def __init__(self, name):
        self.root = OWN / 'private' / name
        self.root.mkdir(parents=True)
        shutil.copytree(INPUT / '11_packages', self.root / '11_packages')
        (self.root / '09_configs').mkdir()
        (self.root / '14_ledgers').mkdir()
        (self.root / '09_configs/quant_fabric_topology_v1.json').write_text(json.dumps({'active_worker_nodes': ['local-01']}))
        self.program = json.loads((self.root / e.NEW_PATH).read_bytes())
        self.candidate = {'schema_version': 'governed_research_program_registry_v1', 'programs': [
            {'enabled': True, 'path': e.NEW_PATH, 'sha256': e.sha((self.root / e.NEW_PATH).read_bytes())}]}
        (self.root / e.REGISTRY).write_bytes(e.encoded({'schema_version': 'governed_research_program_registry_v1', 'programs': []}))
        connection = sqlite3.connect(self.root / e.DB)
        connection.execute('CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)')
        connection.commit(); connection.close()
        (self.root / e.ADMISSION_LOCK).touch()
        for name in ('strategy_artifact_registry.json', 'baseline_lineage_registry.json', 'results.jsonl', 'evidence_index.jsonl'):
            (self.root / '14_ledgers' / name).write_bytes(b'INDEPENDENT_DO_NOT_READ_OR_WRITE\n')
        self.controller = native_module('research_program_controller', self.root)
        identity = native_module('research_identity_v7', self.root)
        self.gate = native_module('hypothesis_execution_gate', self.root, {'attach_research_identity': identity.attach_research_identity})
        self.task = self.controller.build_task(self.program, {'trial': self.program['trials'][0],
            'research_semantic_sha256': self.controller.digest(self.program['trials'][0]['research_identity'])}, self.root)
        expected = self.task['params']['require_cashflow_worker_identity']
        worker_raw = (OWN.parents[1] / 'worker-v108/local_worker_client.py').read_bytes()
        assert e.sha(worker_raw) == expected['source_hash']
        worker_path = self.root / '11_packages/local-worker-client_windows_v1/local_worker_client.py'
        worker_path.parent.mkdir(); worker_path.write_bytes(worker_raw)
        self.gate.WORKER_SOURCE = worker_path
        def forbidden(*args, **kwargs): raise AssertionError('shared_refresh_or_history_called')
        self.gate.load_or_refresh = forbidden
        self.gate.build_registries = forbidden
        self.gate.load_evidence_summary = forbidden
        self.dispatch = native_module('worker_dispatch_gate', self.root)
        def dispatch(node, **kwargs):
            kwargs.pop('root', None)
            snapshots = {'latest_node_state': {'workers': {'local-01': {'worker_version': 'V1.1.23.106',
                'package_hash': '6'*64, 'runtime_source_hash': '6'*64, 'canonical_authoritative': True,
                'startup_owner': 'task_scheduler_worker_host', 'canonical_runtime_observed_at': datetime.now(timezone.utc).isoformat()}}},
                'manifest': {'worker_version': '1.1.23.108', 'package_hash': expected['package_hash'], 'source_hash': expected['source_hash']},
                'topology': {'active_worker_nodes': ['local-01']}, 'durable': {}, 'intervention': {}}
            return self.dispatch.evaluate_worker_dispatch(node, root=self.root, snapshots=snapshots, **kwargs)
        self.ingestion = native_module('safe_task_ingestion', self.root, {
            'classify_task_risk': self.dispatch.classify_task_risk, 'evaluate_worker_dispatch': dispatch,
            'attach_research_identity': identity.attach_research_identity})
        budget = native_module('observer_candidate_bridge', self.root, selected={'trusted_program_capacity_budget'})
        self.capacity = native_module('capacity_guard', self.root)
        self.api = SimpleNamespace(controller=self.controller, preview_active=False, modules={
            'hypothesis_execution_gate.py': self.gate, 'safe_task_ingestion.py': self.ingestion,
            'observer_candidate_bridge.py': budget, 'capacity_guard.py': self.capacity})
        tree = ast.parse((SNAP / 'enable_v7.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'NativeAPI')
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'preview')
        ns = dict(vars(e), __name__='__main__')
        exec(compile(ast.Module(body=[method], type_ignores=[]), 'unchanged_v4_preview', 'exec'), ns)
        self.preview = ns['preview']
        self.bindings = self.controller.load, self.gate.load_or_refresh, self.gate.CANDIDATE_DIR

    def files(self):
        return {str(p.relative_to(self.root)): e.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}

    def run(self, kind):
        task = copy.deepcopy(self.task)
        if kind == 'lineage_forbidden': task['params']['baseline_lineage_id'] = 'independent-forbidden-lineage'
        if kind == 'inline_mutation': task['params']['strategy_file_content'] += '\n# independent mutation\n'
        if kind == 'metadata_mutation': task['params']['deterministic_validator_metadata']['contract_sha256'] = '0'*64
        if kind == 'capacity_denied':
            self.capacity.current_policy = lambda *args, **kwargs: {'admission_allowed': False, 'blockers': ['independent_pressure']}
        before = self.files()
        AUDIT.update(root=self.root, opens=[], writes=[], forbidden=[])
        try:
            self.preview(self.api, task, self.root, self.candidate, waiting=True)
            error = None
        except Exception as exc:
            error = type(exc).__name__ + ':' + str(exc)
        finally:
            AUDIT['root'] = None
        io = {k: list(AUDIT[k]) for k in ('opens', 'writes', 'forbidden')}
        unchanged = before == self.files()
        restored = self.bindings == (self.controller.load, self.gate.load_or_refresh, self.gate.CANDIDATE_DIR) and not self.api.preview_active
        met = error is None if kind == 'control' else error is not None
        if kind == 'control': met &= self.api.last_preview['ingestion'] == 'WORKER_ONLY_DENY'
        met &= unchanged and restored and not io['forbidden'] and set(io['writes']) <= {e.ADMISSION_LOCK}
        return met, {'error': error, 'preview': getattr(self.api, 'last_preview', None),
            'files_unchanged': unchanged, 'bindings_restored': restored, 'io': io}


for kind in ('control', 'lineage_forbidden', 'inline_mutation', 'metadata_mutation', 'capacity_denied'):
    record('private_' + kind, lambda k=kind: PrivatePreview(k).run(k))

report = {'cases': ROWS, 'total': len(ROWS), 'met': sum(row['met'] for row in ROWS),
    'Hub_access': False, 'production_writes': False, 'new_economic_outcomes_read': False,
    'builder_tests_imported': False, 'claim_guard_reimplemented_or_retested': False,
    'finite_registration_guard_assumption': True}
with (OWN / 'RESULTS.json').open('x') as handle: json.dump(report, handle, indent=2)
print(json.dumps({k: v for k, v in report.items() if k != 'cases'}))
