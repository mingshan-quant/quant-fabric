"""Synthetic falsifiers; real source functions, no custody DB or original outcomes."""
from __future__ import annotations
import ast
import copy
import difflib
import hashlib
import io
import json
import sys
import types
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'snapshot/local'
ORIGINAL = 'root-ascent-20260909-carry-001-r1-compat1'
CONSUMER_TYPE = 'freqtrade_original_export_recovery'
PREFIX = 'synthetic-recovery-'
OBSERVATIONS = {}


def module_source(name):
    return (SOURCE / (name + '.py')).read_text()


def pure_module(name):
    namespace = {'__name__': 'synthetic_' + name}
    exec(compile(module_source(name), '<pinned-pure-source>', 'exec'), namespace)
    return types.SimpleNamespace(**namespace)


def methods(source, names, namespace):
    tree = ast.parse(source)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), *nodes], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), '<pinned-extracted-functions>', 'exec'), namespace)
    return namespace


def proposal(source):
    anchor = "            evidence_refs[trial_id] = reference\n    selection = select_trial"
    assert source.count(anchor) == 1
    guard = '''            evidence_refs[trial_id] = reference
            settings = reference.get('native_execution_settings') or {}
            matched = settings.get('starting_balance_matches_requested')
            balance_scope = 'MATCH' if matched is True else 'MISMATCH' if matched is False else 'UNKNOWN'
            no_sample = cash['count']['emitted'] == 0
            if no_sample or matched is not True:
                return ({'status': 'WAIT_ZERO_SIGNAL_REVIEW' if no_sample else 'WAIT_EXECUTION_SPEC_REVIEW',
                         'trial_id': trial_id,
                         'sample_classification': 'DEVELOPMENT_NO_SAMPLE' if no_sample else 'DEVELOPMENT_BOUNDARY_OBSERVATION',
                         'cashflow_arithmetic_status': cash['status'],
                         'initial_balance_conformance': balance_scope,
                         'native_execution_settings': settings,
                         'preregistered_result_eligible': False,
                         'next_consumer': program['review_consumer']}, evidence_refs)
    selection = select_trial'''
    result = source.replace(anchor, guard)
    ast.parse(result)
    return result


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.producer = pure_module('qf_research_cashflow')
        cls.dev = pure_module('development_economic_interpretation')
        cls.original = module_source('research_program_controller')
        cls.patched = proposal(cls.original)
        cls.params_base = {
            'research_only': True, 'candidate_stage': 'discovery', 'require_trade_cashflows': True,
            'initial_balance': 1000, 'stake_amount': 100, 'max_open_trades': 1,
            'market_type': 'futures', 'pair': 'BNB/USDT:USDT', 'pairs': ['BNB/USDT:USDT'],
            'fee': 0.0005, 'slippage_assumption': 0.0005,
            'cashflow_evidence_contract': {
                'schema': 'cashflow_evidence_v1', 'evidence_class': 'development',
                'freqtrade_version': '2026.8', 'market_type': 'futures', 'stake_currency': 'USDT',
                'amount_semantics': 'freqtrade_base_currency', 'position_model': 'single_entry_single_exit',
                'max_trades': 10000, 'fee_rate_per_leg': '0.0005',
                'slippage': {'open_rate': '0.0005', 'close_rate': '0.0005'},
                'preregistered_stress': {'registration_id': 'SYNTHETIC_SCOPE_TEST_ONLY',
                    'open_slippage_rate': '0.001', 'close_slippage_rate': '0.001',
                    'additional_fee_rate': '0.0005', 'adverse_funding_rate_once': '0'}}}

    def setUp(self):
        self.params = copy.deepcopy(self.params_base)
        self.program = json.loads((HERE/'frozen_program_input.json').read_text())
        # Keep actual frozen trial dependencies; replace custody boundaries with fixtures.
        self.program.pop('engineering_predecessors', None)
        self.program.pop('strategy_compatibility_policy', None)
        self.native = {'trading_mode': 'futures', 'stake_currency': 'USDT', 'stake_amount': 100,
                       'max_open_trades_setting': 1, 'max_open_trades': 1, 'starting_balance': 10000,
                       'total_trades': 0, 'profit_total_abs': '0', 'trades': []}
        self.cash = self.producer.build_cashflow_evidence({'strategy': {'Synthetic': self.native}}, 'Synthetic', self.params)
        self.assertEqual(self.cash['status'], 'VALID')
        self.structured = {'trade_cashflow_evidence': self.cash, 'total_trades': 0,
                           'profit_total_abs': '0', 'native_profit_fields': {'profit_total_abs': '0', 'profit_total': '0'}}
        self.consumer = methods(module_source('original_export_consumer'),
            {'resolved_execution_settings', 'recovered_outcome'},
            {'Decimal': Decimal, 'Path': Path, '_number': self.producer._number,
             'ORIGINAL_TASK': ORIGINAL, 'TYPE': CONSUMER_TYPE, 'TASK_PREFIX': PREFIX,
             'require': self.require, 'interpretation': self.dev.interpretation,
             'sha': lambda b: hashlib.sha256(b).hexdigest()})
        self.settings = self.consumer['resolved_execution_settings'](self.native, self.params)

    @staticmethod
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    def recovered(self, settings=None):
        archive = b'SYNTHETIC_ARCHIVE_NOT_ORIGINAL'
        recovery_id = PREFIX+'recover-001'
        att = {'lineage': {'claim_id': 'fixture-claim'},
               'runtime_identity': {'runtime_instance_id': 'fixture-runtime'}}
        document = {'status_ok': True, 'task_id': recovery_id,
                    'recovery_maintenance_claim': {'claim_id': 'fixture-claim', 'task_id': recovery_id,
                                                  'worker_generation': 'fixture-runtime'},
                    'original_execution_audit': {'native_execution_settings': settings or self.settings},
                    'structured_backtest_result': self.structured}
        index = {'task_id': recovery_id, 'evidence_type': CONSUMER_TYPE,
                 'producer_attestation': att, 'stored_as': 'fixture-only.json',
                 'content_sha256': 'a'*64, 'evidence_id': 'fixture-document', 'kernel_commit_seq': 22}
        archived = {'task_id': recovery_id, 'evidence_type': 'freqtrade_original_export_archive',
                    'content_sha256': hashlib.sha256(archive).hexdigest(), 'producer_attestation': att,
                    'evidence_id': 'fixture-archive', 'kernel_commit_seq': 21}
        task = {'task_id': recovery_id, 'params': {'original_params': self.params,
                                                 'export_sha256': archived['content_sha256']}}
        history = [('fixture/tasks.jsonl', task), ('fixture/evidence_index.jsonl', index),
                   ('fixture/evidence_index.jsonl', archived)]
        self.consumer.update(original_custody=lambda root: ({'params': self.params}, None),
            task_rows=lambda root, task_id: history if task_id == recovery_id else [],
            read_received=lambda root, row, rows, kind: (archive, row) if kind == 'freqtrade_original_export_archive' else (document, row),
            recompute_original=lambda *args: self.cash)
        return self.consumer['recovered_outcome'](self.program, Path('/SYNTHETIC-NO-IO'))

    def controller(self, source=None):
        names = {'digest', 'timestamp', 'validate_program', 'evidence_outcome', 'branch_class', 'select_trial', 'program_runtime'}
        namespace = {'hashlib': hashlib, 'json': json, 'datetime': datetime, 'timezone': timezone,
            'Path': Path, 'ROOT': Path('/SYNTHETIC-NO-IO'), 'SCHEMA': 'governed_research_program_v1',
            'KINDS': {'MECHANISM','MECHANISM_IMPROVEMENT','EVALUATOR_CALIBRATION','REPLICATION','BASELINE'},
            'TERMINAL': {'completed','success','failed','partial','rejected','cancelled','expired','superseded','archived'},
            'development_scope': self.dev.development_scope, 'interpretation': self.dev.interpretation,
            'validated_cashflow': self.dev.validated_cashflow, 'cashflow_branch': self.dev.cashflow_branch}
        return methods(source or self.original, names, namespace)

    def task(self, trial='carry', status='failed'):
        return {'task_id': ORIGINAL if trial == 'carry' else 'synthetic-'+trial, 'status': status,
                'params': {**self.params, 'research_program_id': self.program['program_id'],
                           'research_program_trial_id': trial,
                           'research_program_sha256': self.dev.digest(self.program)}}

    def runtime(self, source=None, settings=None):
        controller = self.controller(source)
        controller['canonical_program_rows'] = lambda *args: ([self.task()], [])
        controller['compatibility_parent'] = lambda *args: None
        recovery = types.ModuleType('original_export_consumer')
        recovery.recovered_outcome = lambda *args: self.recovered(settings)
        with patch.dict(sys.modules, {'original_export_consumer': recovery}):
            return controller['program_runtime'](self.program)

    def test_recovered_zero_cash_is_valid_arithmetic_no_sample_and_mismatch(self):
        cash, ref = self.recovered()
        self.assertTrue(cash['valid'])
        self.assertTrue(all(Decimal(value) == 0 for value in cash['totals'].values()))
        self.assertFalse(ref['native_execution_settings']['starting_balance_matches_requested'])
        self.assertEqual(ref['development_interpretation']['classification'], 'DEVELOPMENT_NO_SAMPLE')
        self.assertFalse(ref['formal_acceptance'])
        self.assertFalse(ref['new_economic_execution'])
        OBSERVATIONS['recovered'] = {'cash_status': cash['status'], 'count': cash['count'],
            'classification': ref['development_interpretation']['classification'],
            'balance_settings': ref['native_execution_settings']}

    def test_current_controller_unlocks_baseline_with_zero_and_mismatch(self):
        selection, refs = self.runtime()
        self.assertEqual(selection['status'], 'READY')
        self.assertEqual(selection['trial']['trial_id'], 'baseline')
        self.assertFalse(refs['carry']['native_execution_settings']['starting_balance_matches_requested'])
        OBSERVATIONS['current_after_zero_recovery'] = {'status': selection['status'], 'next_trial': 'baseline'}

    def test_existing_zero_guard_does_stop_adaptive_branch_after_baseline(self):
        c = self.controller()
        result = c['select_trial'](self.program, [self.task(), self.task('baseline', 'completed')],
                                    {'carry': self.cash, 'baseline': self.cash}, datetime.now(timezone.utc))
        self.assertEqual(result['status'], 'WAIT_ZERO_SIGNAL_REVIEW')
        OBSERVATIONS['current_with_baseline_also_zero'] = result

    def test_direct_evidence_path_does_not_validate_declared_balance(self):
        c = self.controller()
        evidence = {'status_ok': True, 'structured_backtest_result': self.structured,
                    'native_execution_settings': self.settings}
        self.assertIsNotNone(c['evidence_outcome'](evidence, self.params))
        self.structured['native_profit_fields']['starting_balance'] = '10000'
        self.assertIsNotNone(c['evidence_outcome'](evidence, self.params))
        OBSERVATIONS['ordinary_result_balance_conformance_checked'] = False

    def test_zero_cash_unchanged_by_wallet_but_not_execution_spec_equivalence(self):
        changed = copy.deepcopy(self.native)
        changed['starting_balance'] = 1000
        cash = self.producer.build_cashflow_evidence({'strategy': {'Synthetic': changed}}, 'Synthetic', self.params)
        self.assertEqual(cash['totals'], self.cash['totals'])
        self.assertEqual(cash['count'], self.cash['count'])
        self.assertNotEqual(cash['canonical_sha256'], self.cash['canonical_sha256'])
        self.assertTrue(self.consumer['resolved_execution_settings'](changed, self.params)['starting_balance_matches_requested'])
        self.assertFalse(self.settings['starting_balance_matches_requested'])
        OBSERVATIONS['zero_effect_comparison'] = {'totals_equal': True, 'counts_equal': True,
                                                 'same_evidence_identity': False, 'same_execution_spec': False}

    def test_hypothetical_nonzero_mismatch_unknown_wait_but_match_keeps_legacy_selection(self):
        native = copy.deepcopy(self.native)
        native.update(total_trades=1, profit_total_abs='0.8995', trades=[{
            'is_open': False, 'is_short': False, 'pair': 'BNB/USDT:USDT',
            'amount': '1', 'open_rate': '100', 'close_rate': '101', 'leverage': '1',
            'stake_amount': '100', 'open_timestamp': 1700000000000, 'close_timestamp': 1700003600000,
            'fee_open': '0.0005', 'fee_close': '0.0005', 'funding_fees': '0', 'profit_abs': '0.8995',
            'exit_reason': 'exit_signal', 'orders': [
                {'ft_is_entry': True, 'ft_order_side': 'buy', 'amount': '1', 'safe_price': '100',
                 'order_filled_timestamp': 1700000000000},
                {'ft_is_entry': False, 'ft_order_side': 'sell', 'amount': '1', 'safe_price': '101',
                 'order_filled_timestamp': 1700003600000}]}])
        self.cash = self.producer.build_cashflow_evidence({'strategy': {'Synthetic': native}}, 'Synthetic', self.params)
        self.assertEqual(self.cash['status'], 'VALID')
        self.structured.update(trade_cashflow_evidence=self.cash, total_trades=1, profit_total_abs='0.8995')
        result, _ = self.runtime(self.patched)
        self.assertEqual(result['status'], 'WAIT_EXECUTION_SPEC_REVIEW')
        unknown = {k: v for k, v in self.settings.items() if k != 'starting_balance_matches_requested'}
        result, _ = self.runtime(self.patched, unknown)
        self.assertEqual(result['status'], 'WAIT_EXECUTION_SPEC_REVIEW')
        self.assertEqual(result['initial_balance_conformance'], 'UNKNOWN')
        matched = dict(self.settings, starting_balance='1000', starting_balance_matches_requested=True)
        result, _ = self.runtime(self.patched, matched)
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(result['trial']['trial_id'], 'baseline')

    def test_proposed_guard_waits_zero_without_rewriting_cash_or_custody(self):
        before = copy.deepcopy(self.cash)
        result, refs = self.runtime(self.patched)
        self.assertEqual(result['status'], 'WAIT_ZERO_SIGNAL_REVIEW')
        self.assertEqual(result['sample_classification'], 'DEVELOPMENT_NO_SAMPLE')
        self.assertEqual(result['initial_balance_conformance'], 'MISMATCH')
        self.assertFalse(result['preregistered_result_eligible'])
        self.assertEqual(result['cashflow_arithmetic_status'], 'VALID')
        self.assertEqual(self.cash, before)
        self.assertEqual(refs['carry'], self.recovered()[1])
        OBSERVATIONS['proposed_after_zero_recovery'] = result

    def test_zero_wait_still_applies_when_balance_matches(self):
        matched = dict(self.settings, starting_balance='1000', starting_balance_matches_requested=True)
        result, _ = self.runtime(self.patched, matched)
        self.assertEqual(result['status'], 'WAIT_ZERO_SIGNAL_REVIEW')
        self.assertEqual(result['initial_balance_conformance'], 'MATCH')

    def test_no_original_recovery_stays_existing_custody_wait(self):
        c = self.controller(self.patched)
        c['canonical_program_rows'] = lambda *a: ([self.task()], [])
        c['compatibility_parent'] = lambda *a: None
        recovery = types.ModuleType('original_export_consumer')
        recovery.recovered_outcome = lambda *a: None
        with patch.dict(sys.modules, {'original_export_consumer': recovery}):
            selection, refs = c['program_runtime'](self.program)
        self.assertEqual(selection['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        self.assertEqual(refs, {})

    def test_proposal_changes_no_branch_formula_budget_or_other_method(self):
        before, after = ast.parse(self.original), ast.parse(self.patched)
        for tree in (before, after):
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'program_runtime')
            fn.body = [ast.Pass()]
        self.assertEqual(ast.dump(before), ast.dump(after))


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ScopeTests))
    (HERE/'test_results.json').write_text(json.dumps({'tests': result.testsRun, 'passed': result.wasSuccessful(),
        'failures': len(result.failures), 'errors': len(result.errors), 'log': stream.getvalue(),
        'observations': OBSERVATIONS, 'scope': 'Synthetic custody stubs + actual pinned pure functions. No original export/Hub DB read.'}, indent=2)+'\n')
    if result.wasSuccessful():
        diff = ''.join(difflib.unified_diff(ScopeTests.original.splitlines(True), ScopeTests.patched.splitlines(True),
            fromfile='a/research_program_controller.py', tofile='b/research_program_controller.py'))
        (HERE/'UNAPPLIED-minimal-recovery-scope-guard.patch').write_text(diff)
    print(stream.getvalue())
    print(json.dumps(OBSERVATIONS, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
