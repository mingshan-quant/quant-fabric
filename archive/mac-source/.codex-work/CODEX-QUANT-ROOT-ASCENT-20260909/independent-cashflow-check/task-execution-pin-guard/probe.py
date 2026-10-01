"""Native entry/atomic source probes with local snapshot files and memory v8 sink."""
import ast
import copy
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import time
from types import ModuleType, SimpleNamespace
import uuid

OWN = Path(__file__).resolve().parent
SNAP = OWN / 'snapshot'
V4 = OWN.parent / 'activation-followup-v4/snapshot'
TASK = json.loads((V4 / 'inputs/11_packages/research_programs/carry-cashflow-development-20260909-v7/baseline.task.json').read_bytes())
SOURCE_NAMES = {'normalize_worker_version', 'parse_worker_version', 'parse_iso', 'stat_key',
    'load_latest_node_state_file', 'task_declared_runtime_pin_blockers', 'claim_task_atomically',
    'task_claim', 'task_matches_worker', 'task_lease_seconds', 'task_dependencies_met',
    'task_capability_state', 'task_worker_version_state', 'worker_at_target_package',
    'worker_identity_status', 'worker_claim_gate'}


def dispatch_module(root):
    raw = (V4 / 'inputs/10_scripts/worker_dispatch_gate.py').read_text()
    body = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) or
        isinstance(n, ast.Assign) and not any(isinstance(t, ast.Name) and t.id in ('ROOT', 'DEFAULT_ROOT') for t in n.targets)]
    ns = dict(globals(), ROOT=root, DEFAULT_ROOT=root, active_worker_nodes=lambda *args: ['local-01'])
    exec(compile(ast.Module(body=body, type_ignores=[]), 'unchanged_native_dispatch', 'exec'), ns)
    return SimpleNamespace(**ns)


class Fixture:
    def __init__(self, name, preimage=False):
        self.root = OWN / 'cases' / name
        self.root.mkdir(parents=True, exist_ok=False)
        self.latest_path = self.root / 'latest_node_state.json'
        self.nodes_path = self.root / 'nodes.jsonl'
        self.heartbeats_path = self.root / 'heartbeats.jsonl'
        self.nodes_path.write_bytes(b'')
        self.heartbeats_path.write_bytes(b'')
        old = time.time_ns() - 10_000_000_000
        os.utime(self.nodes_path, ns=(old, old)); os.utime(self.heartbeats_path, ns=(old, old))
        self.task = copy.deepcopy(TASK)
        self.task['status'] = 'pending'
        self.expected = copy.deepcopy(self.task['params']['require_cashflow_worker_identity'])
        self.node = {'worker_version': 'V' + self.expected['version'], 'package_hash': self.expected['package_hash'],
            'runtime_source_hash': self.expected['source_hash'], 'manifest_identity_hash': self.expected['manifest_identity_hash'],
            'runtime_instance_id': 'independent-generation-A', 'canonical_authoritative': True,
            'canonical_runtime_observed_at': datetime.now(timezone.utc).isoformat(), 'hostname': 'independent-local-fixture',
            'startup_owner': 'task_scheduler_worker_host', 'capabilities': self.task['required_capabilities'],
            'supported_task_types': [self.task['task_type'], 'worker_self_update']}
        self.desired = {'worker_version': self.expected['version'], 'package_hash': self.expected['package_hash'],
            'source_hash': self.expected['source_hash'], 'capabilities': self.task['required_capabilities']}
        self.body = SimpleNamespace(node_id='local-01', worker_generation=self.node['runtime_instance_id'], runtime_source_hash=self.node['runtime_source_hash'])
        self.write_node()
        self.states = {self.task['task_id']: self.task}
        self.effects, self.side_effects = [], []
        self.dispatch = dispatch_module(self.root)
        def evaluate(node, **kwargs):
            kwargs.pop('root', None)
            snapshots = {'latest_node_state': {'workers': {'local-01': copy.deepcopy(self.node)}},
                'manifest': copy.deepcopy(self.desired), 'topology': {'active_worker_nodes': ['local-01']}, 'durable': {}, 'intervention': {}}
            return self.dispatch.evaluate_worker_dispatch(node, root=self.root, snapshots=snapshots, **kwargs)
        self.evaluate = evaluate
        def noop(*args, **kwargs): return None
        def submit(command_id, command_type, effects, **kwargs):
            self.effects.append({'command_type': command_type, 'statuses': [row['status'] for path, row in effects],
                'generation': kwargs['metadata']['worker_generation']})
            for path, row in effects: self.states[row['task_id']] = copy.deepcopy(row)
            return {'fixture_only': True}
        self.ns = dict(globals(), PROJECT_ROOT=self.root, LATEST_NODE_STATE=self.latest_path,
            NODES_LEDGER=self.nodes_path, HEARTBEATS_LEDGER=self.heartbeats_path, HEARTBEAT_STALE_SECONDS=180,
            TASK_CLAIM_LOCK=self.root/'claim.lock', TASKS_LEDGER=self.root/'tasks.jsonl',
            Request=object, TaskClaimRequest=object, Depends=lambda value: None, auth_required=None,
            require_node_auth=lambda auth, node: auth, require_secure_bootstrap_transport=noop,
            v8_project_pending=noop, reconcile_task_states=lambda: [],
            worker_state_info=lambda node: {'state_stale': False}, recover_stale_current_task_if_needed=noop,
            archive_orphan_worker_state_reset_tasks=lambda *args: [], record_worker_identity_governance_transition=noop,
            worker_governance_record=lambda node: {'bound_hostname': 'independent-local-fixture', 'governance_mode': 'enabled', 'can_claim_task': True},
            latest_node_record=lambda node: copy.deepcopy(self.node), current_worker_manifest=lambda: copy.deepcopy(self.desired),
            latest_task_states=lambda: copy.deepcopy(self.states), active_asset_hot_lane=lambda: {}, task_protected_hot=lambda *args: False,
            bootstrap_pointer_task_allowed=lambda *args: False, bootstrap_stage_task_allowed=lambda *args: False,
            bootstrap_transport_observation_matches=lambda *args: False,
            MAINTENANCE_TASK_TYPES={'worker_self_update', 'worker_state_reset'},
            evaluate_worker_dispatch=evaluate, classify_task_risk=self.dispatch.classify_task_risk,
            ensure_worker_upgrade_task=lambda *args: self.side_effects.append('ensure_upgrade'),
            mark_task_need_worker_upgrade=lambda *args: self.side_effects.append('mark_upgrade'),
            v8_submit_command=submit, now_iso=lambda: datetime.now(timezone.utc).isoformat(),
            secrets=SimpleNamespace(token_hex=lambda count: '0' * (2 * count)))
        path = SNAP / ('preimage_main.py' if preimage else 'candidate_main.py')
        functions = [n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name in SOURCE_NAMES]
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'), self.ns)

    def write_node(self):
        self.latest_path.write_text(json.dumps({'workers': {'local-01': self.node}}))

    def call(self):
        response = self.ns['task_claim'](self.body, object(), {'scope': 'node_bound', 'node_id': 'local-01'})
        return {'status': response['status'], 'effects': copy.deepcopy(self.effects),
            'blockers': [b for row in response.get('blocked_candidate_gates', []) for b in row.get('blockers', [])],
            'message': response.get('message'), 'fixture_side_effects': self.side_effects}


ROWS = []
def record(name, callback):
    try:
        met, detail = callback()
        row = {'name': name, 'met': bool(met), 'detail': detail}
    except Exception as exc:
        row = {'name': name, 'met': False, 'harness_or_unexpected_error': type(exc).__name__ + ':' + str(exc)}
    ROWS.append(row)
    print(json.dumps({k: v for k, v in row.items() if k != 'detail'}))


def drift_case(preimage):
    f = Fixture('desired_runtime_drift_' + str(preimage), preimage)
    f.node.update(package_hash='f'*64, runtime_source_hash='e'*64, manifest_identity_hash='d'*64)
    f.desired.update(package_hash='f'*64, source_hash='e'*64)
    f.body.runtime_source_hash = f.node['runtime_source_hash']
    f.write_node()
    global_gate = f.evaluate('local-01', required_capabilities=f.task['required_capabilities'],
        required_version=f.task['require_worker_version'], task_risk_class='RESEARCH_EXECUTION', task_type=f.task['task_type'])
    out = f.call()
    met = global_gate['decision'] == 'ALLOW'
    met &= out['status'] == ('claimed' if preimage else 'no_task')
    met &= len(out['effects']) == (1 if preimage else 0)
    if not preimage: met &= 'task_declared_runtime_package_hash_mismatch' in out['blockers']
    return met, dict(out, native_global_decision=global_gate['decision'], task_pin_unchanged=f.task['params']['require_cashflow_worker_identity'] == f.expected)
record('old_preimage_reproduces_same_version_global_valid_drift', lambda: drift_case(True))
record('candidate_denies_same_version_global_valid_task_mismatch', lambda: drift_case(False))


def generation_case(kind):
    f = Fixture(kind)
    if kind == 'loop_to_atomic_generation':
        original = f.ns['task_dependencies_met']
        def dependencies(task, states):
            out = original(task, states)
            f.node['runtime_instance_id'] = 'independent-generation-B'
            f.write_node()
            return out
        f.ns['task_dependencies_met'] = dependencies
        expected = 'task_declared_runtime_caller_generation_mismatch'
    elif kind == 'lease_construction_source_drift':
        original = f.ns['task_lease_seconds']
        def lease(task):
            result = original(task)
            f.node['runtime_source_hash'] = 'f'*64
            f.write_node()
            return result
        f.ns['task_lease_seconds'] = lease
        expected = 'task_declared_runtime_source_hash_mismatch'
    else:
        f.node['runtime_instance_id'] = f.body.worker_generation = 'independent-generation-B'
        f.write_node()
        expected = None
    out = f.call()
    if expected: met = out['status'] == 'no_task' and not out['effects'] and expected in out['blockers']
    else:
        met = out['status'] == 'claimed' and len(out['effects']) == 1 and out['effects'][0]['statuses'] == ['claimed', 'running']
        again = f.call()
        met &= again['status'] == 'no_task' and len(f.effects) == 1
        out['replay_effect_count'] = len(f.effects)
    return met, out
for kind in ('loop_to_atomic_generation', 'lease_construction_source_drift', 'matching_new_generation_once'):
    record(kind, lambda k=kind: generation_case(k))


def failure_case(kind):
    f = Fixture(kind)
    expected = None
    if kind == 'null_pin':
        f.task['params']['require_cashflow_worker_identity'] = None
        expected = 'task_declared_runtime_pin_malformed'
    elif kind == 'future_snapshot':
        f.node['canonical_runtime_observed_at'] = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        f.write_node(); expected = 'task_declared_runtime_not_fresh'
    elif kind == 'non_authoritative':
        f.node['canonical_authoritative'] = False
        f.write_node(); expected = 'task_declared_runtime_not_authoritative'
    elif kind == 'snapshot_lag':
        future = time.time_ns() + 1_000_000_000
        os.utime(f.heartbeats_path, ns=(future, future))
        expected = 'task_declared_runtime_snapshot_not_current'
    out = f.call()
    return out['status'] == 'no_task' and not out['effects'] and expected in out['blockers'], out
for kind in ('null_pin', 'future_snapshot', 'snapshot_lag'):
    record(kind, lambda k=kind: failure_case(k))


def legacy_case(preimage):
    f = Fixture('legacy_' + str(preimage), preimage)
    f.task.clear()
    f.task.update(task_id=TASK['task_id'], status='pending', task_type='worker_self_update', target_node='local-01', params={})
    f.states = {f.task['task_id']: f.task}
    f.latest_path.unlink()
    out = f.call()
    return out['status'] == 'claimed' and len(out['effects']) == 1, out
record('legacy_update_preimage_control', lambda: legacy_case(True))
record('legacy_update_no_declared_pin_unchanged', lambda: legacy_case(False))


def shape_diff():
    trees = [ast.parse((SNAP/name).read_text()) for name in ('preimage_main.py', 'candidate_main.py')]
    functions = [{n.name: ast.dump(n) for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} for tree in trees]
    before, after = functions
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    added = sorted(after.keys() - before.keys())
    return changed == ['claim_task_atomically', 'load_latest_node_state_file', 'task_claim'] and added == ['task_declared_runtime_pin_blockers'], {
        'changed_functions': changed, 'added_functions': added,
        'other_existing_functions_including_retry_delay_unchanged': True}
record('exact_function_scope_no_retry_delay_change', shape_diff)

results = {'cases': ROWS, 'met': sum(r['met'] for r in ROWS), 'total': len(ROWS),
    'Hub_access': False, 'production_writes': False, 'real_auth_or_claim': False,
    'builder_tests_imported': False, 'v8_sink': 'memory only; native claim lock and snapshot files are local'}
with (OWN / 'RESULTS.json').open('x') as handle: json.dump(results, handle, indent=2)
print(json.dumps({k: v for k, v in results.items() if k != 'cases'}))
