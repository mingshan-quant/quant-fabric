"""Finite Source tests. Authority/dispatch fixtures; real original helper AST.

No production entry, Root, network, service, task or research call. The Kernel
test below writes only a newly owned TemporaryDirectory.
"""
import ast
import builtins
import copy
import hashlib
import importlib.util
import io
import contextlib
import json
import os
import socket
import symtable
import sys
import tempfile
import types
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

D = Path(__file__).resolve().parent
R = D.parent.parent
U = D.parent/'combined-k-published-recovery-Source-preparation-r2/prepared-RUN101/11_packages/research_supply/run-source-51788370f91bd93a8aa464787e331574fe01937cf34bd19588adc999b933906d/runtime'
SOURCE = D/'generated/observer_owned_governed_entry.Source.py'
ORIGINAL = R/'git-sop-entry-worktree/runtime/hub/observer_candidate_bridge.py'
raw = SOURCE.read_bytes()
spec = importlib.util.spec_from_file_location('finite_owned_bridge_test', SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def encoded(v):
    return (json.dumps(v, sort_keys=True, indent=2)+'\n').encode()


class FiniteBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.patches = []
        self.set('ROOT', self.root)
        # Authority fixtures remain explicit; real R4 compatibility is checked in the complete-source test.
        self.set('fixed_path_default_module', lambda module, checker: module)
        own = self.root/m.ENTRY_REL
        own.parent.mkdir(parents=True)
        own.write_bytes(raw)
        self.set('__file__', str(own))
        self.pin = hashlib.sha256(raw).hexdigest()
        self.set('_QF_VERIFIED_SOURCE_SHA', self.pin)
        self.task = {'task_id': 'fixed-owned-task-001', 'task_type': 'freqtrade_min_backtest',
            'target_node': 'local-01', 'source_metric': 'governed_research_program',
            'status': 'pending', 'priority': 96, 'required_capabilities': ['cashflows'],
            'require_worker_version': '1.1.23.213', 'params': {
                'research_program_id': 'fixed-program', 'research_only': True,
                'live_forbidden': True, 'dry_run_forbidden': True,
                'require_trade_cashflows': True,
                'source_revision': {'schema': 'r19_owned_worker_leaf_execution_contract_v2'}}}
        self.program = {'program_id': 'fixed-program', 'trials': [{'trial_id': 'leaf'}],
                        'budget': {'max_executions': 1, 'max_task_seconds': 300},
                        'deterministic_grant': {'path': 'policy.json', 'sha256': 'c'*64}}
        self.scope_ref = {'path': 'scope.json', 'sha256': 'a'*64}
        self.scope = {'schema_version': 'RUN', 'consumer_load_profile': {
            'path': m.PROFILE_REL, 'sha256': m.PROFILE_SHA}, 'revocation_generation': 20,
            'consumer_owners': {'main': copy.deepcopy(m.MAIN_REF),
                'observer_candidate_bridge': {'path': m.ENTRY_REL, 'sha256': self.pin}}}
        self.policy = {'schema_version': 'POLICY', 'delegation': self.scope_ref,
                       'revocation_generation': 20, 'catalog': [{}]}
        self.registry = {'development_supply': {'enabled': True, 'path': 'policy.json', 'sha256': 'c'*64},
                         'programs': [{'enabled': True, 'path': 'active-program.json', 'sha256': 'd'*64}]}
        self.expired = False
        self.preemit = True
        self.ingest_count = 0
        self.context_count = 0
        self.controller_count = 0
        self.claimed = False
        self.committed = False
        self.fail_after_commit = False
        self.ingest_errors = False
        self.confirmation_error = False
        self.wrong_id = False
        self.capacity = True
        self.candidate_kind = 'governed_research_program'
        def physical(root, relative):
            if str(relative) == m.ORIGINAL_REL:
                return ORIGINAL
            if str(relative) == m.PROFILE_REL:
                return D.parent/'combined-k-published-recovery-Source-preparation-r2/prepared-RUN101/profile.json'
            if str(relative) == m.MAIN_REF['path']:
                return R/'git-sop-entry-worktree/runtime/api/main.py'
            return root/relative
        def raw_file(path, cap):
            if path == self.root/'registry.json':
                return encoded(self.registry)
            b = Path(path).read_bytes()
            if not 0 < len(b) <= cap:
                raise ValueError('fixture_bound')
            return b
        def obj(root, ref):
            return copy.deepcopy(self.policy if ref['path'] == 'policy.json' else self.program)
        def verify_policy(*args):
            if self.expired:
                raise ValueError('actual-policy-expired-fixture')
            return {'receipt': {'policy': copy.deepcopy(self.program['deterministic_grant'])}}
        self.g = types.ModuleType('research_deterministic_grant')
        self.g.__dict__.update(physical=physical, raw_file=raw_file, delegation=lambda root: (self.scope_ref, self.scope),
            decode=json.loads, obj=obj, verify_policy=verify_policy,
            run_profile_contract=lambda *args: {},
            RUN_ISSUER_SCHEMA='RUN', SCHEMA='POLICY', REGISTRY='registry.json')
        self.controller = types.ModuleType('research_program_controller')
        def validate(task):
            if task.get('task_id') != self.task['task_id'] or task.get('target_node') != 'local-01':
                raise ValueError('registered fixture mismatch')
        def candidate():
            self.controller_count += 1
            if self.committed:
                return None
            return {'candidate': self.candidate_kind, 'program_id': self.program['program_id'],
                    'planned_task': copy.deepcopy(self.task)}
        self.controller.__dict__.update(validate_registered_task=validate,
            validate_program=lambda *args: None, observer_candidate=candidate)
        self.hypothesis = types.ModuleType('hypothesis_execution_gate')
        self.hypothesis.annotate_task = lambda task: {'status': 'PASS' if self.preemit else 'REJECT'}
        self.gate = types.ModuleType('worker_dispatch_gate')
        def dispatch(node, **kwargs):
            assert node == 'local-01' and kwargs['require_idle'] is True
            return {'dispatch_eligible': not self.claimed, 'blockers': ['active_claim'] if self.claimed else [],
                    'canonical_runtime_age_seconds': 2}
        self.gate.__dict__.update(evaluate_worker_dispatch=dispatch,
            classify_task_risk=lambda *args: 'RESEARCH')
        self.topology = types.ModuleType('topology_policy')
        self.topology.active_worker_nodes = lambda: ['local-01']
        self.ingestion = types.ModuleType('safe_task_ingestion')
        def ingest(tasks, **kwargs):
            self.ingest_count += 1
            assert kwargs == dict(m.INGESTION, capacity_budget={'requested_bytes': 132*1024**2, 'requested_inodes': 256})
            assert len(tasks) == 1 and tasks[0] == self.task
            if self.committed:
                rows = []; skipped = [{'task_id': self.task['task_id'], 'reason': 'task_id_seen'}]
            else:
                self.committed = True
                rows = [{'task_id': 'foreign' if self.wrong_id else self.task['task_id']}]; skipped = []
            if self.fail_after_commit:
                raise OSError('fixture interruption AFTER canonical commit')
            return {'manifest': {'dry_run': False, 'task_ledger_owner': 'v8_canonical_kernel',
                'errors': ['capacity_admission_blocked'] if self.ingest_errors or not self.capacity else [],
                'post_write_confirmation_errors': ['unknown'] if self.confirmation_error else [],
                'post_write_confirmations': [{'task_id': self.task['task_id'], 'ok': not self.confirmation_error}],
                'ingested': rows, 'skipped': skipped, 'canonical_transaction': {'commit_seq': 1}},
                'evidence_path': 'original/ingestion-evidence.json'}
        self.ingestion.ingest_tasks = ingest
        package = types.ModuleType('qf_typed_migration_r2')
        package.loaded = types.SimpleNamespace(module=lambda *args: None)
        loader = types.ModuleType('research_run_profile')
        loader.verify = lambda *args: (U, {})
        modules = {x.__name__: x for x in (self.g, self.controller, self.hypothesis, self.gate,
                                          self.topology, self.ingestion, package, loader)}
        self.modulepatch = patch.dict(sys.modules, modules)
        self.modulepatch.start(); self.addCleanup(self.modulepatch.stop)
        class RootOS:
            def __getattr__(self, key):
                return getattr(os, key)
            def geteuid(self):
                return 0
        self.set('os', RootOS())
        self.set('socket', types.SimpleNamespace(gethostname=lambda: 'cloud-hub-01'))
        self.node = {'workers': {'local-01': {'cpu_percent': 10, 'memory_gb': 8, 'memory_used_gb': 1,
            'disk_free_gb': 40, 'current_task': '', 'package_hash': 'e'*64,
            'capabilities': ['cashflows'], 'worker_version': '1.1.23.213'}}}
        self.write('14_ledgers/latest_node_state.json', self.node)
        self.write('11_packages/local-worker-client_windows_v1_manifest.json', {'package_hash': 'e'*64})
        self.write('14_ledgers/asset_hot_lane_state.json', {'active': False})

    def set(self, key, value):
        before = m.__dict__.get(key, None); existed = key in m.__dict__
        m.__dict__[key] = value
        self.addCleanup(lambda: m.__dict__.__setitem__(key, before) if existed else m.__dict__.pop(key, None))

    def write(self, relative, value):
        p = self.root/relative; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(encoded(value))

    def test_current_exact_single_task_original_chain(self):
        self.assertTrue(m.run()['task_write']); self.assertEqual(self.ingest_count, 1)

    def test_hot_independent_gate_before_controller(self):
        self.write('14_ledgers/asset_hot_lane_state.json', {'active': True, 'expires_at': '2099-01-01T00:00:00+00:00'})
        self.assertEqual(m.run()['status'], 'WAIT_ACTIVE_HOT_LANE'); self.assertEqual(self.controller_count, 0)

    def test_unknown_hot_expiry_refuses(self):
        self.write('14_ledgers/asset_hot_lane_state.json', {'active': True, 'expires_at': 'bad'})
        with self.assertRaises(ValueError): m.run()
        self.assertEqual(self.ingest_count, 0)

    def test_active_claim_cannot_be_replaced_by_ingest_default(self):
        self.claimed = True
        self.assertEqual(m.run()['status'], 'WAIT_FINAL_ORIGINAL_WORKER_RESOURCE_GATE')
        self.assertEqual(self.ingest_count, 0)

    def test_CPU_RAM_disk_original_final_limits(self):
        for key, value in [('cpu_percent', 76), ('memory_used_gb', 6.1), ('disk_free_gb', 19.9)]:
            node = copy.deepcopy(self.node); node['workers']['local-01'][key] = value
            self.write('14_ledgers/latest_node_state.json', node)
            self.assertEqual(m.run()['status'], 'WAIT_FINAL_ORIGINAL_WORKER_RESOURCE_GATE')
            self.assertEqual(self.ingest_count, 0)

    def test_wrong_scope_owner_profile_pin(self):
        for mutate in (lambda: self.scope['consumer_owners']['main'].update(sha256='0'*64),
                       lambda: self.scope['consumer_load_profile'].update(sha256='0'*64),
                       lambda: self.scope['consumer_owners']['observer_candidate_bridge'].update(sha256='0'*64)):
            old = copy.deepcopy(self.scope); mutate()
            with self.assertRaises(m.ScopeWait): m.run()
            self.assertEqual(self.controller_count, 0); self.scope = old

    def test_wrong_loaded_entry_pin_is_not_scope_WAIT(self):
        self.set('_QF_VERIFIED_SOURCE_SHA', '0'*64)
        with self.assertRaisesRegex(ValueError, 'VERIFIED_ENTRY'): m.run()
        self.assertEqual(self.ingest_count, 0)

    def test_expired_original_grant_wait_preserves_cause(self):
        self.expired = True
        with self.assertRaises(m.ScopeWait) as result: m.run()
        self.assertIsInstance(result.exception.__cause__, ValueError)
        self.assertEqual(self.controller_count, 0)

    def test_no_legacy_supply_fallback(self):
        self.registry['development_supply']['enabled'] = False
        with self.assertRaises(m.ScopeWait): m.run()
        self.assertEqual(self.controller_count, 0)

    def test_new_scope_old_registry_is_explicit_wait(self):
        self.policy['delegation'] = {'path': 'old-scope.json', 'sha256': '0'*64}
        with self.assertRaisesRegex(m.ScopeWait, 'SAME_FINITE_CURRENT_POLICY'): m.run()
        self.assertEqual(self.controller_count, 0)

    def test_source_check_never_live_authority_controller_or_ingestion(self):
        self.g.delegation = lambda *args: (_ for _ in ()).throw(AssertionError('no live authority in preflight'))
        self.set('sys', types.SimpleNamespace(argv=['entry', '--source-check'], modules=sys.modules, stderr=sys.stderr))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(m.main(), 0)
        self.assertEqual(json.loads(output.getvalue())['status'], 'SOURCE_QUALIFIED_NO_LIVE_SCOPE_OR_TASK_CALL')
        self.assertEqual(self.controller_count, 0); self.assertEqual(self.ingest_count, 0)

    def test_no_arbitrary_cli_or_dryrun_business_mode(self):
        for args in (['--dry-run'], ['--apply'], ['--task', '{}']):
            self.set('sys', types.SimpleNamespace(argv=['entry', *args]))
            with self.assertRaisesRegex(ValueError, 'NO_CALLER_ARGS'): m.main()

    def test_preemit_hypothesis_rejects(self):
        self.preemit = False
        with self.assertRaisesRegex(ValueError, 'PRE_EMIT_HYPOTHESIS'): m.run()
        self.assertEqual(self.ingest_count, 0)

    def test_other_candidate_cannot_enter(self):
        self.candidate_kind = 'other'
        with self.assertRaisesRegex(ValueError, 'FIXED_CANDIDATE'): m.run()
        self.assertEqual(self.ingest_count, 0)

    def test_capacity_error_no_success_claim(self):
        self.capacity = False
        with self.assertRaisesRegex(ValueError, 'INGESTION_OR_CONFIRMATION'): m.run()

    def test_postwrite_error_no_success_or_replay(self):
        self.confirmation_error = True
        with self.assertRaisesRegex(ValueError, 'INGESTION_OR_CONFIRMATION'): m.run()
        self.assertEqual(m.run()['status'], 'STATUS_FIRST_NO_CURRENT_ADMISSIBLE_TASK')
        self.assertEqual(self.ingest_count, 1)

    def test_wrong_actual_ingested_id_refuses(self):
        self.wrong_id = True
        with self.assertRaisesRegex(ValueError, 'EXACT_CONFIRMED_TASK'): m.run()

    def test_duplicate_is_status_first_not_another_ingestion(self):
        m.run(); self.assertEqual(m.run()['status'], 'STATUS_FIRST_NO_CURRENT_ADMISSIBLE_TASK')
        self.assertEqual(self.ingest_count, 1)

    def test_commit_then_interruption_no_automatic_recompute(self):
        self.fail_after_commit = True
        with self.assertRaises(OSError): m.run()
        self.assertEqual(m.run()['status'], 'STATUS_FIRST_NO_CURRENT_ADMISSIBLE_TASK')
        self.assertEqual(self.ingest_count, 1)

    def test_unknown_helper_source_whole_refuses(self):
        self.set('ORIGINAL_SHA', '0'*64)
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_SOURCE_WHOLE'): m.run()

    def test_actual_complete_module_globals(self):
        table = symtable.symtable(raw.decode(), str(SOURCE), 'exec')
        bound = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported()}
        referenced = set()
        def walk(item):
            referenced.update(s.get_name() for s in item.get_symbols() if s.is_global() and s.is_referenced())
            for child in item.get_children(): walk(child)
        walk(table)
        self.assertEqual(referenced-bound-set(dir(builtins))-{'__file__', '__name__'}, set())
        helpers = m.original_helpers(self.g, self.gate, self.topology)
        self.assertTrue(all(callable(helpers[name]) for name in m.HELPERS))


if __name__ == '__main__':
    unittest.main(verbosity=2)
