"""Synthetic-only tests of unchanged, fresh captured production primitives.

No task ingestion, economic calculation, signing, model, network or Hub write.
All writable fixtures are temporary children of this sidecar directory.
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
sys.path.insert(0, str(B / 'source'))
import research_program_controller as ctrl
import paired_research_contract as paired

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)


def plan(count=2):
    return {
        'schema_version': ctrl.SCHEMA, 'program_id': 'synthetic-plan-only',
        'owner_contract': 'SYNTHETIC_NOT_AN_OWNER_GRANT',
        'expires_at': '2100-01-01T00:00:00Z', 'research_only': True,
        'no_real_funds': True, 'no_automatic_promotion': True,
        'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
        'budget': {'max_executions': count, 'max_task_seconds': 60},
        'cost_model': {'fee_per_side': 0.0005, 'slippage_per_side': 0.0005},
        'review_consumer': 'SYNTHETIC_NO_DISPATCH',
        'trials': [{
            'trial_id': 'trial-' + str(i), 'experiment_kind': 'BASELINE',
            'research_identity': {'mechanism': 'synthetic-' + str(i),
                'information_source': 'synthetic', 'intervention': 'synthetic',
                'window': 'synthetic', 'cost_model': 'frozen-synthetic'},
            'independent_mechanism_increment': False,
        } for i in range(count)],
    }


def row(p, trial=0, status='completed', task_id=None):
    t = p['trials'][trial]
    return {'task_id': task_id or 'synthetic-task-' + str(trial), 'status': status,
            'timestamp': '2030-01-01T00:00:00Z',
            'params': {'research_program_id': p['program_id'],
                       'research_program_trial_id': t['trial_id'],
                       'research_program_sha256': ctrl.digest(p),
                       'research_semantic_sha256': ctrl.digest(t['research_identity'])}}


class ExistingSelectorTests(unittest.TestCase):
    def test_two_trial_plan_is_already_supported(self):
        p = plan()
        self.assertIs(ctrl.validate_program(p, NOW), p)
        self.assertEqual(ctrl.select_trial(p, [], {}, NOW)['trial']['trial_id'], 'trial-0')

    def test_result_drives_second_frozen_trial_without_new_count_field(self):
        p = plan()
        p['trials'][1]['depends_on'] = ['trial-0']
        chosen = ctrl.select_trial(p, [row(p)], {'trial-0': {'synthetic': True}}, NOW)
        self.assertEqual(chosen['trial']['trial_id'], 'trial-1')

    def test_maximum_eight_exists_but_nine_rejected(self):
        ctrl.validate_program(plan(8), NOW)
        with self.assertRaisesRegex(ValueError, 'execution_budget'):
            ctrl.validate_program(plan(9), NOW)

    def test_reserve_is_canonical_pending_task(self):
        p = plan()
        self.assertEqual(ctrl.select_trial(p, [row(p, status='pending')], {}, NOW)['status'], 'WAIT_IN_FLIGHT')

    def test_claimed_running_partial_upload_remains_inflight(self):
        p = plan()
        for status in ['claimed', 'running', 'uploading']:
            with self.subTest(status=status):
                self.assertEqual(ctrl.select_trial(p, [row(p, status=status)], {}, NOW)['status'], 'WAIT_IN_FLIGHT')

    def test_terminal_without_result_does_not_refund_or_retry(self):
        p = plan()
        for status in ['failed', 'expired', 'cancelled']:
            with self.subTest(status=status):
                self.assertEqual(ctrl.select_trial(p, [row(p, status=status)], {}, NOW)['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')

    def test_all_slots_spent_no_third_trial(self):
        p = plan()
        result = ctrl.select_trial(p, [row(p, 0), row(p, 1)], {'trial-0': {}, 'trial-1': {}}, NOW)
        self.assertEqual(result['status'], 'BUDGET_COMPLETE')

    def test_repeated_status_rows_not_extra_slots(self):
        p = plan()
        rows = [row(p, status='pending'), row(p, status='running'), row(p), row(p)]
        self.assertEqual(ctrl.select_trial(p, rows, {'trial-0': {}}, NOW)['trial']['trial_id'], 'trial-1')

    def test_json_restart_replay_is_deterministic(self):
        p = plan()
        args = [p, [row(p)], {'trial-0': {'synthetic': True}}]
        first = ctrl.select_trial(*args, NOW)
        self.assertEqual(first, ctrl.select_trial(*json.loads(json.dumps(args)), NOW))

    def test_semantic_seen_under_other_program_not_new_budget(self):
        p = plan()
        prior = row(p)
        prior['params']['research_program_id'] = 'another-program'
        self.assertEqual(ctrl.select_trial(p, [prior], {}, NOW)['status'], 'OBSERVED_IDENTITY_REQUIRES_SUCCESSOR')

    def test_program_mutation_after_admission_rejected(self):
        p = plan()
        prior = row(p)
        p['budget']['max_task_seconds'] = 120
        with self.assertRaisesRegex(ValueError, 'program_mutation_after_execution'):
            ctrl.select_trial(p, [prior], {'trial-0': {}}, NOW)

    def test_expiry_exact_boundary_fail_closed(self):
        p = plan()
        p['expires_at'] = NOW.isoformat()
        with self.assertRaisesRegex(ValueError, 'program_expired'):
            ctrl.select_trial(p, [], {}, NOW)

    def test_same_semantic_trial_renaming_does_not_evade(self):
        p = plan()
        p['trials'][1]['research_identity'] = copy.deepcopy(p['trials'][0]['research_identity'])
        with self.assertRaisesRegex(ValueError, 'duplicate_semantic_trial'):
            ctrl.validate_program(p, NOW)

    def test_producer_cannot_assert_independence(self):
        p = plan()
        p['trials'][0]['independent_mechanism_increment'] = True
        with self.assertRaisesRegex(ValueError, 'cannot_self_claim_independence'):
            ctrl.validate_program(p, NOW)

    def test_unfrozen_retry_policy_rejected(self):
        p = plan()
        p['transport_retry_policy'] = {'max_retries_per_trial': 100}
        with self.assertRaisesRegex(ValueError, 'transport_retry_policy_invalid'):
            ctrl.validate_program(p, NOW)

    def test_schema_validation_is_not_owner_authentication(self):
        # An actual gap boundary, not an authorization success claim.
        p = plan()
        p['owner_contract'] = 'producer-says-approved'
        self.assertIs(ctrl.validate_program(p, NOW), p)

    def test_count_is_plan_local_not_a_shared_parent_pool(self):
        p = plan(1)
        q = plan(1)
        q['program_id'] = 'different-synthetic-program'
        q['trials'][0]['research_identity']['mechanism'] = 'different-synthetic-mechanism'
        self.assertEqual(ctrl.select_trial(q, [row(p)], {}, NOW)['status'], 'READY')


class ExistingRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='isolated-authority-', dir=B)
        self.root = Path(self.temp.name)
        for path in ['09_configs', '14_ledgers', 'program']:
            (self.root / path).mkdir()
        self.p = plan(1)
        self.task = {'task_id': 'synthetic-task-0', 'task_type': 'freqtrade_min_backtest',
                     'target_node': 'local-01', 'params': {'research_only': True,
                        'require_trade_cashflows': True, 'live_forbidden': True,
                        'dry_run_forbidden': True, 'candidate_stage': 'discovery',
                        'fee': 0.0005, 'slippage_assumption': 0.0005, 'timeout_seconds': 60}}
        self.write('program/task.json', self.task)
        self.p['trials'][0].update(task_payload_path='program/task.json',
                                 task_payload_sha256=ctrl.file_sha(self.root / 'program/task.json'))
        self.write('program/program.json', self.p)
        self.ref = {'path': 'program/program.json', 'sha256': ctrl.file_sha(self.root / 'program/program.json'), 'enabled': True}
        self.registry([self.ref])
        con = sqlite3.connect(self.root / '14_ledgers/v8_canonical_core.sqlite3')
        con.execute('CREATE TABLE outbox (ledger_path TEXT, payload_json TEXT, commit_seq INTEGER, ordinal INTEGER)')
        con.commit(); con.close()
        self.claim = ctrl.build_task(self.p, {'trial': self.p['trials'][0],
                                'research_semantic_sha256': ctrl.digest(self.p['trials'][0]['research_identity'])}, self.root)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, obj):
        (self.root / name).write_text(json.dumps(obj))

    def registry(self, refs):
        self.write('09_configs/research_programs_v1.json', {'schema_version': 'governed_research_program_registry_v1', 'programs': refs})

    def test_disabled_reference_revokes_new_admission(self):
        self.registry([{**self.ref, 'enabled': False}])
        with self.assertRaisesRegex(ValueError, 'program_admission_registry_ambiguous'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_producer_selfgrant_does_not_create_registry_authority(self):
        self.registry([])
        self.claim['params']['owner_allocation'] = {'approved': True, 'max_executions': 8}
        with self.assertRaisesRegex(ValueError, 'program_admission_registry_ambiguous'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_producer_budget_payload_not_in_frozen_contract_rejected(self):
        self.claim['params']['plan_allowance'] = {'approved': True, 'remaining': 999}
        with self.assertRaisesRegex(ValueError, 'unfrozen_program_execution_parameters'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_wrong_registered_program_hash_rejected(self):
        self.registry([{**self.ref, 'sha256': '0' * 64}])
        with self.assertRaisesRegex(ValueError, 'program_admission_hash'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_two_enabled_programs_fail_closed(self):
        self.registry([self.ref, self.ref])
        with self.assertRaisesRegex(ValueError, 'program_admission_registry_ambiguous'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_expired_registered_program_rejected(self):
        self.p['expires_at'] = '2000-01-01T00:00:00Z'
        self.write('program/program.json', self.p)
        self.registry([{**self.ref, 'sha256': ctrl.file_sha(self.root / 'program/program.json')}])
        with self.assertRaisesRegex(ValueError, 'program_expired'):
            ctrl.validate_registered_task(self.claim, self.root)

    def test_different_atomic_trials_rejected_by_existing_lock_guard(self):
        other = copy.deepcopy(self.claim)
        other['task_id'] = 'different-task'
        with self.assertRaisesRegex(ValueError, 'one_program_trial_per_atomic_admission'):
            with ctrl.admission_guard([self.claim, other], self.root):
                self.fail('must not enter admission')

    def test_shared_admission_lock_excludes_second_process(self):
        script = '''import fcntl,sys
f=open(sys.argv[1],'a')
try:
 fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 print('LOCK_ACQUIRED')
except BlockingIOError: print('LOCK_BLOCKED')
'''
        with ctrl.admission_guard([self.claim], self.root):
            result = subprocess.run([sys.executable, '-B', '-c', script,
                str(self.root / '14_ledgers/.research_program_admission.lock')], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), 'LOCK_BLOCKED')


class PairedBoundaryTests(unittest.TestCase):
    def test_paired_failed_slot_not_refilled(self):
        p = plan(1)
        p['execution_task_type'] = paired.TASK_TYPE
        result = paired.select_existing(p, [row(p, status='failed')], {})
        self.assertEqual(result['charged_attempts'], 1)
        self.assertEqual(result['status'], 'BUDGET_COMPLETE_RESULT_CUSTODY_GAP')
        self.assertFalse(result['automatic_retry'])

    def test_paired_terminal_settlement_survives_expired_program(self):
        p = plan(1)
        p['execution_task_type'] = paired.TASK_TYPE
        p['expires_at'] = '2000-01-01T00:00:00Z'
        result = ctrl.select_trial(p, [row(p)], {'trial-0': {'status': 'COMPLETED'}}, NOW)
        self.assertEqual(result['status'], 'BUDGET_COMPLETE')

    def test_paired_duplicate_task_id_status_replay_dedup(self):
        p = plan(1)
        result = paired.select_existing(p, [row(p, status='running'), row(p)], {'trial-0': {'status': 'COMPLETED'}})
        self.assertEqual(result['charged_attempts'], 1)

    def test_paired_second_task_identity_is_not_second_allocation(self):
        p = plan(1)
        with self.assertRaisesRegex(ValueError, 'duplicate_program_tasks'):
            paired.select_existing(p, [row(p), row(p, task_id='forged-successor')], {})

    def test_fresh_source_explicitly_rejects_plan_as_one_shot(self):
        # Source-level boundary, no actual prepared economic input loaded.
        import inspect
        src = inspect.getsource(paired.authorize)
        self.assertIn('budget.get("max_executions") == 1', src)
        self.assertIn('len(program.get("trials", [])) == 1', src)
        self.assertIn('OWNER_EXPLICIT_ONE_ATTEMPT_GRANT', src)


if __name__ == '__main__':
    unittest.main(verbosity=2)
