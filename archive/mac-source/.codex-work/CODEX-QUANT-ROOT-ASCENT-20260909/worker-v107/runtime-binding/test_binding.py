"""Synthetic balance-boundary tests; no real native exports or outcome reads."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
import research_runtime_compatibility as adapter
import future_initial_balance_binding as future

NOW = datetime(2026, 9, 9, 11, 0, tzinfo=timezone.utc)


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.old = dict(version='1.1.23.104', package_hash='a'*64,
                        source_hash='b'*64, manifest_identity_hash='c'*64)
        self.program = dict(program_id='synthetic-v6', research_only=True,
            no_automatic_promotion=True, sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')
        self.task = dict(task_id='synthetic-future-unexecuted', task_type='freqtrade_min_backtest',
            target_node='local-01', require_worker_version='V1.1.23.104',
            params=dict(initial_balance=1000, strategy_class='Synthetic', fee=0.0005,
                stake_amount=100, max_open_trades=1, research_program_id='synthetic-v6',
                research_program_sha256=adapter.digest(self.program),
                require_cashflow_worker_identity=self.old, candidate_stage='discovery',
                research_only=True, require_trade_cashflows=True, live_forbidden=True, dry_run_forbidden=True))
        self.proof = dict(builder_checks='PASS', original_execution_rerun=False,
            from_worker=self.old, to_worker=future.WORKER107, change_class=future.CHANGE_CLASS,
            worker_release_receipt_sha256=future.RELEASE_RECEIPT_SHA256,
            historical_task_id=future.ORIGINAL_TASK, historical_params_sha256='d'*64,
            historical_worker_identity=self.old)
        self.binding = dict(program_id=self.program['program_id'],
            program_semantic_sha256=adapter.digest(self.program), from_worker=self.old,
            to_worker=future.WORKER107, revision='synthetic-balance-correction',
            change_class=future.CHANGE_CLASS, engineering_evidence={})
        original = dict(task_id=future.ORIGINAL_TASK, params_sha256='d'*64, worker_identity=self.old,
            requested_initial_balance='1000', native_starting_balance='10000',
            settings_evidence_sha256='e'*64, archive_sha256='f'*64, archive_custody_verified=True)
        review = dict(status='CONSUMED', consumer='Hermes', review_sha256='1'*64,
            archive_sha256='f'*64, settings_evidence_sha256='e'*64,
            decision='ALLOW_UNEXECUTED_SAME_PROGRAM', native_balance_mismatch_acknowledged=True,
            original_followup_eligibility='ELIGIBLE_AS_OBSERVED_DEVIANT')
        self.context = dict(schema='initial_balance_successor_context_v1',
            program_sha256=adapter.digest(self.program), prospective_task_sha256=adapter.digest(self.task),
            canonical_state_sha256='2'*64, observed_at=NOW.isoformat(), history_complete=True,
            existing_task_ids=[future.ORIGINAL_TASK], original_execution=original, hermes_review=review)
        self.write()

    def write(self):
        proof = self.root/'04_reports/synthetic/binding.json'
        proof.parent.mkdir(parents=True, exist_ok=True)
        proof.write_text(json.dumps(self.proof))
        self.binding['engineering_evidence'] = dict(path='04_reports/synthetic/binding.json',
            sha256=hashlib.sha256(proof.read_bytes()).hexdigest())
        registry = self.root/adapter.RELATIVE
        registry.parent.mkdir(exist_ok=True)
        registry.write_text(json.dumps(dict(schema='research_runtime_compatibility_v1', bindings=[self.binding])))

    def apply(self):
        return adapter.apply_runtime_successor(self.task, self.program, self.root,
            context=self.context, trusted_context_sha256=adapter.digest(self.context), now=NOW)

    def test_future_envelope_only_no_historical_or_economic_equivalence_claim(self):
        before = copy.deepcopy((self.task, self.program, self.context))
        result = self.apply()
        self.assertEqual(before, (self.task, self.program, self.context))
        revision = result['params'].pop('execution_runtime_revision')
        self.assertNotIn('economic_program_unchanged', revision)
        self.assertFalse(revision['economic_execution_equivalent'])
        self.assertFalse(revision['historical_execution_rebased'])
        self.assertEqual(revision['historical_native_starting_balance'], '10000')
        self.assertEqual(revision['future_native_starting_balance_required'], '1000')
        self.assertTrue(revision['historical_program_record_unchanged'])
        result['params']['require_cashflow_worker_identity'] = self.old
        result['require_worker_version'] = self.task['require_worker_version']
        self.assertEqual(result, self.task)

    def test_legacy_three_argument_call_fails_closed_for_new_class(self):
        with self.assertRaisesRegex(ValueError, 'trusted_context_required'):
            adapter.apply_runtime_successor(self.task, self.program, self.root)

    def test_inventory_only_cannot_authorize_followup(self):
        self.context['original_execution'].update(archive_custody_verified=False, archive_sha256=None)
        with self.assertRaisesRegex(ValueError, 'HOLD_ORIGINAL_ARCHIVE_CUSTODY'):
            self.apply()

    def test_archive_without_hermes_consumption_stops(self):
        self.context['hermes_review']['status'] = 'PENDING'
        with self.assertRaisesRegex(ValueError, 'HOLD_HERMES_CONSUMPTION'):
            self.apply()

    def test_new_program_decision_does_not_mint_task(self):
        for decision, code in [('REQUIRE_NEW_PROGRAM', 'NEW_PROGRAM_SUCCESSOR_REQUIRED'),
                               ('NO_FOLLOWUP', 'NO_FOLLOWUP'), ('UNKNOWN', 'explicit_review')]:
            self.context['hermes_review']['decision'] = decision
            with self.subTest(decision=decision), self.assertRaisesRegex(ValueError, code):
                self.apply()

    def test_wrong_archive_review_and_historical_worker_refused(self):
        for obj, key, value in [(self.context['hermes_review'], 'archive_sha256', '3'*64),
                (self.context['hermes_review'], 'settings_evidence_sha256', '4'*64),
                (self.context['original_execution'], 'worker_identity', future.WORKER107),
                (self.context['original_execution'], 'params_sha256', '5'*64)]:
            old = obj[key]
            obj[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.apply()
            obj[key] = old

    def test_hermes_must_acknowledge_mismatch_and_eligibility(self):
        self.context['hermes_review']['native_balance_mismatch_acknowledged'] = False
        with self.assertRaisesRegex(ValueError, 'review_original_custody_binding'):
            self.apply()
        self.context['hermes_review']['native_balance_mismatch_acknowledged'] = True
        self.context['hermes_review']['original_followup_eligibility'] = 'INELIGIBLE'
        with self.assertRaisesRegex(ValueError, 'original_deviant_not_eligible'):
            self.apply()

    def test_existing_task_and_original_task_rejected(self):
        self.context['existing_task_ids'].append(self.task['task_id'])
        with self.assertRaisesRegex(ValueError, 'existing_or_historical'):
            self.apply()
        self.task['task_id'] = future.ORIGINAL_TASK
        self.context['prospective_task_sha256'] = adapter.digest(self.task)
        with self.assertRaisesRegex(ValueError, 'existing_or_historical'):
            self.apply()

    def test_claimed_or_terminal_task_rejected_before_binding(self):
        for key, value in [('claim_id', 'claim'), ('status', 'failed'), ('worker_generation', 'generation')]:
            self.task[key] = value
            self.context['prospective_task_sha256'] = adapter.digest(self.task)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'prospective_unclaimed'):
                self.apply()
            del self.task[key]

    def test_old_class_cannot_disguise_107_balance_binding(self):
        self.binding['change_class'] = 'RESULT_SERIALIZATION_ONLY_WITH_SEPARATE_ACCOUNTING_CORRECTION'
        self.write()
        with self.assertRaisesRegex(ValueError, 'explicit_execution_correction_class'):
            self.apply()

    def test_legacy_registry_reread_cannot_bypass_balance_class(self):
        self.binding['change_class'] = 'RESULT_SERIALIZATION_ONLY_WITH_SEPARATE_ACCOUNTING_CORRECTION'
        self.binding['to_worker'] = dict(future.WORKER107, version='1.1.23.106')
        self.write()
        disguised = copy.deepcopy(self.task)
        disguised['params']['require_cashflow_worker_identity'] = future.WORKER107
        with patch.object(adapter.legacy, 'apply_runtime_successor', return_value=disguised):
            with self.assertRaisesRegex(ValueError, 'explicit_execution_correction_class'):
                self.apply()

    def test_stale_future_incomplete_and_changed_context(self):
        for seconds in (-181, 1):
            self.context['observed_at'] = (NOW+timedelta(seconds=seconds)).isoformat()
            with self.subTest(seconds=seconds), self.assertRaisesRegex(ValueError, 'context_stale_or_future'):
                self.apply()
        self.context['observed_at'] = NOW.isoformat()
        self.context['history_complete'] = False
        with self.assertRaisesRegex(ValueError, 'complete_bounded'):
            self.apply()
        with self.assertRaisesRegex(ValueError, 'trusted_context_hash'):
            adapter.apply_runtime_successor(self.task, self.program, self.root,
                context=self.context, trusted_context_sha256='0'*64, now=NOW)

    def test_exact_target_release_and_engineering_proof_required(self):
        self.binding['to_worker'] = dict(future.WORKER107, source_hash='0'*64)
        self.write()
        with self.assertRaisesRegex(ValueError, 'future_runtime_identity'):
            self.apply()
        self.binding['to_worker'] = future.WORKER107
        self.proof['original_execution_rerun'] = True
        self.write()
        with self.assertRaisesRegex(ValueError, 'future_engineering_evidence'):
            self.apply()

    def test_requested_balance_cannot_change_or_use_string_bool(self):
        for value in (10000, '1000', True, None):
            self.task['params']['initial_balance'] = value
            self.context['prospective_task_sha256'] = adapter.digest(self.task)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'requested_balance'):
                self.apply()

    def test_changed_program_task_and_oos_refused(self):
        self.task['params']['fee'] = 0.9
        with self.assertRaisesRegex(ValueError, 'balance_context_identity'):
            self.apply()
        self.context['prospective_task_sha256'] = adapter.digest(self.task)
        self.task['params']['oos_timerange'] = 'protected'
        self.context['prospective_task_sha256'] = adapter.digest(self.task)
        with self.assertRaisesRegex(ValueError, 'future_development_scope'):
            self.apply()

    def test_context_refresh_does_not_change_admission_envelope(self):
        first = self.apply()
        self.context['observed_at'] = (NOW-timedelta(seconds=30)).isoformat()
        self.context['canonical_state_sha256'] = '9'*64
        self.assertEqual(first, self.apply())

    def test_registry_duplicate_keys_proof_mutation_and_symlink_refused(self):
        path = self.root/adapter.RELATIVE
        path.write_text('{"schema":"a","schema":"b","bindings":[]}')
        with self.assertRaisesRegex(ValueError, 'duplicate_json_key'):
            self.apply()
        self.write()
        proof = self.root/'04_reports/synthetic/binding.json'
        proof.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'evidence_mismatch'):
            self.apply()
        proof.unlink()
        proof.symlink_to(path)
        with self.assertRaisesRegex(ValueError, 'regular_bounded'):
            self.apply()

    def result_inputs(self, raw, zipped=False):
        task = self.apply()
        context = dict(task_id=task['task_id'], task_sha256=adapter.digest(task), claim_id='new-claim',
            worker_generation='new-107-generation', worker_identity=future.WORKER107,
            export_sha256=hashlib.sha256(raw).hexdigest(), export_format='zip' if zipped else 'json',
            authenticated_scope='node_bound', conflicts=[])
        return task, context

    def verify_result(self, raw, zipped=False):
        task, context = self.result_inputs(raw, zipped)
        return future.validate_future_native_balance(task, raw, context, adapter.digest(context))

    def test_native_raw_decimal_exact_balance_and_lossless_serializer(self):
        from qf_research_cashflow import load_export_bytes, native_profit_fields_for_json
        raw = b'{"strategy":{"Synthetic":{"starting_balance":1000.00000000,"profit_total_abs":0.1234567890123456789}}}'
        result = self.verify_result(raw)
        self.assertTrue(result['native_balance_contract_valid'])
        self.assertFalse(result['economic_acceptance'])
        fields = native_profit_fields_for_json(load_export_bytes(raw)['strategy']['Synthetic'])
        self.assertIn('0.1234567890123456789', json.dumps(fields))

    def test_native_wrong_or_missing_balance_not_original_config_wallet(self):
        for stats in ({'starting_balance':10000}, {}, {'starting_balance':True},
                      {'starting_balance':'1000.0000000000000001'}):
            raw = json.dumps({'strategy':{'Synthetic':stats}, 'config':{'dry_run_wallet':1000}}).encode()
            with self.subTest(stats=stats), self.assertRaises(ValueError):
                self.verify_result(raw)

    def test_native_zip_base_config_10000_resolved_stats_1000_pass(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            archive.writestr('backtest-result-2026-09-09_11-00-00.json',
                '{"strategy":{"Synthetic":{"starting_balance":1000.0}}}')
            archive.writestr('backtest-result-2026-09-09_11-00-00_config.json', '{"dry_run_wallet":10000}')
            archive.writestr('backtest-result-2026-09-09_11-00-00_Synthetic.py', '# synthetic only')
        self.assertTrue(self.verify_result(output.getvalue(), True)['native_balance_contract_valid'])

    def test_future_result_auth_archive_and_task_binding(self):
        raw = b'{"strategy":{"Synthetic":{"starting_balance":1000}}}'
        task, context = self.result_inputs(raw)
        for key, value in [('task_id', future.ORIGINAL_TASK), ('worker_identity', self.old),
                           ('conflicts', ['identity']), ('export_sha256', '0'*64), ('claim_id', '')]:
            changed = dict(context, **{key:value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                future.validate_future_native_balance(task, raw, changed, adapter.digest(changed))
        with self.assertRaisesRegex(ValueError, 'trusted_context_hash'):
            future.validate_future_native_balance(task, raw, context, '0'*64)

    def test_native_malformed_duplicate_nonfinite_and_other_strategy_fail(self):
        for raw in (b'not JSON', b'{"strategy":{"Synthetic":{"starting_balance":NaN}}}',
                    b'{"strategy":{"Synthetic":{"starting_balance":1000,"starting_balance":1000}}}',
                    b'{"strategy":{"Other":{"starting_balance":1000}}}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.verify_result(raw)
        with self.assertRaisesRegex(ValueError, 'native_export_invalid'):
            self.verify_result(b'invalid zip', True)


def suite():
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(BindingTests)
    path = ROOT.parent.parent/'tests/test_runtime_compatibility.py'
    spec = importlib.util.spec_from_file_location('inherited_legacy_binding_tests', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tests.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(module.RuntimeCompatibilityTests))
    return tests
