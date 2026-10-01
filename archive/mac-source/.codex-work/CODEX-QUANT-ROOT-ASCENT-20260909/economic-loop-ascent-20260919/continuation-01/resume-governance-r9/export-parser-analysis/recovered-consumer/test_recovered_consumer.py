"""Real read-only custody/SQLite, native/cashflow, and controller integration.

All archive/evidence/ledger bytes below are explicitly synthetic and stay in the
sidecar. No producer report or financial outcome is imported from the actual run.
"""
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
N = HERE.parents[1]
C = N.parent
PRE = N / 'native-export-recovery/preimage/10_scripts'
CUSTODY = N / 'native-export-recovery/candidate'
HELPER = N / 'export-recovery-analysis/candidate'
DEPENDENCIES = C.parent / 'research-input/snapshot/10_scripts'
sys.path[:0] = [str(HERE), str(CUSTODY), str(PRE), str(HELPER), str(DEPENDENCIES)]
import normal_run_recovered_consumer as consumer
import normal_run_recovery_custody as custody
import qf_native_execution_artifact as native
import qf_research_cashflow as cashflow
import research_program_controller as controller


def data(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def stamp(value):
    return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())


class Fixture:
    def __init__(self, root, prepare=True, count=1):
        self.root = root
        self.inbox = root / '03_evidence/inbox'
        self.inbox.mkdir(parents=True)
        (root / '14_ledgers').mkdir()
        self.database = root / '14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE outbox (ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
            db.execute('CREATE TABLE commits (commit_seq INTEGER,created_at TEXT)')
        self.strategy = 'SyntheticRecoveredFixture'
        self.embedded = b'# synthetic fixture only; never executed\n'
        self.program = dict(schema_version=controller.SCHEMA, program_id='synthetic-recovery-program',
            owner_contract='synthetic-owner', expires_at='2099-01-01T00:00:00Z',
            research_only=True, no_real_funds=True, no_automatic_promotion=True,
            sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
            budget=dict(max_executions=1, max_task_seconds=60), review_consumer='synthetic-review',
            trials=[dict(trial_id='trial-1', experiment_kind='MECHANISM', independent_mechanism_increment=False,
                         research_identity={k: 'synthetic-' + k for k in
                                            ('mechanism', 'information_source', 'intervention', 'window', 'cost_model')})])
        self.params = dict(research_only=True, candidate_stage='discovery', live_forbidden=True,
            dry_run_forbidden=True, require_trade_cashflows=True, require_native_execution_contract_v1=True,
            evidence_authority_class=self.program['sample_class'], market_type='futures',
            pair='BTC/USDT:USDT', pairs=['BTC/USDT:USDT'], timeframe='1h', timerange='20240101-20240103',
            strategy_class=self.strategy, strategy_artifact_sha256=native.sha(self.embedded),
            strategy_contract_sha256='a'*64, execution_contract_sha256='b'*64,
            fee=0.001, slippage_assumption=0.0002, stake_amount=100, max_open_trades=1, initial_balance=1000,
            research_program_id=self.program['program_id'], research_program_sha256=consumer.digest(self.program),
            research_program_trial_id='trial-1', research_semantic_sha256=consumer.digest(self.program['trials'][0]['research_identity']),
            require_cashflow_worker_identity=dict(version='1.1.23.130', source_hash='c'*64,
                                                 package_hash='d'*64, manifest_identity_hash='e'*64),
            research_input_artifact=dict(source_mode='hub_prepared_offline', artifact_id='synthetic-input',
                artifact_version='1', bundle_sha256='f'*64, manifest_sha256='1'*64, research_identity={'synthetic': True}),
            deterministic_validator_metadata=dict(bundle_sha256='2'*64, execution_contract_sha256='b'*64,
                                                  freqtrade_version_expected='2026.8'))
        self.params['cashflow_evidence_contract'] = dict(schema='cashflow_evidence_v1', evidence_class='development',
            freqtrade_version='2026.8', market_type='futures', stake_currency='USDT',
            amount_semantics='freqtrade_base_currency', position_model='single_entry_single_exit', max_trades=100,
            fee_rate_per_leg='0.001', slippage=dict(open_rate='0.0002', close_rate='0.0002'),
            preregistered_stress=dict(registration_id='synthetic-only', open_slippage_rate='0.0004',
                close_slippage_rate='0.0004', additional_fee_rate='0.0001', adverse_funding_rate_once='0.0002'))
        self.command = dict(returncode=0, timeout=False, command='synthetic backtesting never executed',
                            started_at='2026-09-20T05:26:22Z', finished_at='2026-09-20T05:26:31Z')
        run = stamp('2026-09-20T05:26:24Z')
        start, end = stamp('2024-01-01T00:00:00Z')*1000, stamp('2024-01-03T00:00:00Z')*1000
        trade = dict(pair=self.params['pair'], is_open=False, is_short=False, amount=2,
            open_rate=100, close_rate=110, leverage=2, stake_amount=100, fee_open='0.001', fee_close='0.001',
            funding_fees=0, profit_abs='19.58', open_timestamp=start+3600000, close_timestamp=start+7200000,
            exit_reason='roi', orders=[dict(ft_is_entry=True, ft_order_side='buy', amount=2, safe_price=100,
                order_filled_timestamp=start+3600000), dict(ft_is_entry=False, ft_order_side='sell', amount=2,
                safe_price=110, order_filled_timestamp=start+7200000)])
        self.stats = {'strategy': {self.strategy: dict(strategy_name=self.strategy, pairlist=self.params['pairs'],
            timeframe='1h', timeframe_detail='', timerange=self.params['timerange'], trading_mode='futures',
            stake_currency='USDT', starting_balance=1000, dry_run_wallet=1000, stake_amount=100,
            max_open_trades_setting=1, max_open_trades=1, backtest_start_ts=start, backtest_end_ts=end,
            backtest_run_start_ts=run, backtest_run_end_ts=run+5,
            total_trades=count, profit_total_abs=19.58 if count else 0, profit_total=0.01958 if count else 0,
            trades=[trade] if count else [])}}
        self.metadata = {self.strategy: dict(run_id='3'*64, timeframe='1h', timeframe_detail=None,
            backtest_start_ts=start//1000, backtest_end_ts=end//1000, backtest_start_time=run)}
        self.audit = dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1', status='installed',
            installed_at='2026-09-20T05:26:23Z', bundle_sha256='2'*64, contract_sha256='b'*64,
            network_block='ccxt_sync_and_async_fetch_for_binanceusdm', freqtrade_version='2026.8')
        self.task = dict(task_id='synthetic-original-task', task_type='freqtrade_min_backtest', target_node='local-01',
            params=self.params, require_worker_version='1.1.23.130', required_capabilities=['freqtrade_trade_cashflow_evidence_v1'],
            status='partial')
        self.claim = dict(self.task, status='claimed', claim_id='synthetic-original-claim',
            worker_generation='synthetic-original-generation', claimed_at='2026-09-20T05:26:20Z',
            _v8_commit_seq=1, _v8_commit_sha256='4'*64)
        self.evidence = dict(task_id=self.task['task_id'], task_type=self.task['task_type'], node_id='local-01',
            result_status='partial', status_ok=False, parse_error='native_export_parse_failed',
            backtest_command=self.command, external_fetch_allowed=False, timerange=self.params['timerange'],
            research_input_artifact=dict(self.params['research_input_artifact'], ok=True),
            deterministic_validator_metadata=dict(runtime_audit_valid=True, execution_contract_sha256='b'*64,
                                                   runtime_audit=self.audit),
            structured_backtest_result=dict(trade_cashflow_evidence=cashflow.failed_cashflow_evidence()))
        self.original_raw = data(self.evidence)
        (self.inbox/'original.json').write_bytes(self.original_raw)
        self.original_index = dict(task_id=self.task['task_id'], node_id='local-01', stored_as='original.json',
            content_sha256=native.sha(self.original_raw), evidence_id='synthetic:original',
            evidence_type='freqtrade_min_backtest', timestamp='2026-09-20T05:26:37Z', kernel_commit_seq=2,
            producer_attestation=self.attestation(self.claim, self.params['require_cashflow_worker_identity']))
        result = dict(task_id=self.task['task_id'], node_id='local-01', status='partial', result_id='synthetic:result',
            timestamp='2026-09-20T05:26:38Z', _v8_commit_sha256='5'*64,
            producer_attestation=self.attestation(self.claim, self.params['require_cashflow_worker_identity']))
        self.add('tasks', self.claim, 1)
        self.add('evidence_index', self.original_index, 2)
        self.add('results', result, 3)
        self.add('tasks', self.task, 4)
        if prepare:
            self.prepare_recovery()

    def attestation(self, claim, identity):
        return dict(attestation_status='VERIFIED', runtime_identity_match=True, authenticated_scope='node_bound',
            conflicts=[], lineage={k: claim[k] for k in ('task_id', 'claim_id')}, runtime_identity=dict(
                worker_version=identity['version'], runtime_instance_id=claim['worker_generation'],
                **{k: identity[k] for k in ('source_hash', 'package_hash', 'manifest_identity_hash')}))

    def add(self, ledger, value, sequence):
        with sqlite3.connect(self.database) as db:
            db.execute('INSERT INTO outbox VALUES (?,?,?,0)',
                       (str(self.root/'14_ledgers'/(ledger+'.jsonl')), data(value).decode(), sequence))
            db.execute('INSERT INTO commits VALUES (?,?)', (sequence, '2026-09-20T06:10:00Z'))

    def replace(self, sequence, value):
        with sqlite3.connect(self.database) as db:
            db.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=?', (data(value).decode(), sequence))

    def prepare_recovery(self):
        self.request = custody.request_for(self.root, self.task['task_id'], self.original_index['content_sha256'])
        self.request['operation'] = 'recover'
        self.rid = custody.task_id_for(self.request)
        self.recovery_identity = dict(version='1.1.23.131', source_hash='6'*64, package_hash='7'*64,
                                      manifest_identity_hash='8'*64)
        self.maintenance = dict(task_id=self.rid, task_type=custody.TYPE, target_node='local-01', params=self.request,
            recovery_worker_identity=self.recovery_identity, require_worker_version='V1.1.23.131',
            required_capabilities=[custody.CAPABILITY], status='claimed', claim_id='synthetic-maintenance-claim',
            worker_generation='synthetic-maintenance-generation', _v8_commit_seq=5)
        self.receipt = dict(schema_version='normal_run_source_recovery_evidence_v2', task_id=self.rid, node_id='local-01',
            status_ok=True, result_status='success', operation='recover', status='SOURCE_CAPSULE_READY',
            maintenance_claim={k: self.maintenance[k] for k in ('task_id', 'claim_id', 'worker_generation')},
            request_sha256=consumer.digest(self.request), original_task_id=self.task['task_id'],
            original_claim={k: self.claim[k] for k in ('task_id', 'claim_id', 'worker_generation')},
            hub_evidence=self.request['hub_evidence'], hub_result=self.request['hub_result'],
            original_binding_sha256=consumer.digest({k: v for k, v in self.request.items() if k != 'operation'}),
            engine_started=False, economic_rerun=False, model_called=False, external_fetch_allowed=False,
            original_command_window={k: self.command[k] for k in ('started_at', 'finished_at', 'returncode')},
            execution_window_seconds=native.execution_window(self.command))
        att = self.attestation(self.maintenance, self.recovery_identity)
        self.capsule_index = dict(task_id=self.rid, node_id='local-01', evidence_type=custody.CAPSULE_TYPE,
            evidence_id='synthetic:capsule', stored_as='capsule.zip', producer_attestation=att, timestamp='2026-09-20T06:10:00Z')
        self.receipt_index = dict(task_id=self.rid, node_id='local-01', evidence_type=custody.TYPE,
            evidence_id='synthetic:receipt', stored_as='receipt.json', producer_attestation=att,
            timestamp='2026-09-20T06:10:01Z', kernel_commit_seq=7)
        self.sources()
        self.add('tasks', self.maintenance, 5)
        self.add('evidence_index', self.capsule_index, 6)
        self.add('evidence_index', self.receipt_index, 7)
        self.add('tasks', dict(self.maintenance, status='success', _v8_commit_seq=8), 8)

    def sources(self, stats_raw=None):
        self.stats_raw = data(self.stats) if stats_raw is None else stats_raw
        self.snapshot = dict(archive=b'synthetic original zip identity only',
            basename='backtest-result-2026-09-20_05-26-30.zip', stats=self.stats_raw,
            embedded=self.embedded, metadata=data(self.metadata))
        self.capsule = native.make_capsule(self.snapshot, data(self.audit), native.execution_window(self.command))
        self.receipt['source_pins'] = {key: native.sha(raw) for key, raw in dict(
            capsule=self.capsule, hub_evidence=self.original_raw, native_zip=self.snapshot['archive'],
            stats=self.stats_raw, export_metadata=self.snapshot['metadata'], embedded_strategy=self.embedded,
            runtime_audit=data(self.audit), local_evidence=self.original_raw).items()}
        self.receipt['export_basename'] = self.snapshot['basename']
        (self.inbox/'capsule.zip').write_bytes(self.capsule)
        self.capsule_index['content_sha256'] = native.sha(self.capsule)
        self.save_receipt()
        self.replace(6, self.capsule_index)

    def save_receipt(self):
        raw = data(self.receipt)
        (self.inbox/'receipt.json').write_bytes(raw)
        self.receipt_index['content_sha256'] = native.sha(raw)
        self.replace(7, self.receipt_index)

    def consume(self, **kwargs):
        return consumer.recovered_outcome(self.program, self.task, self.original_index, self.evidence, self.root, **kwargs)


class RecoveredConsumerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='synthetic-consumer-', dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.fixture = Fixture(Path(self.tmp.name))

    def test_real_custody_native_cashflow_and_projection(self):
        cash, ref = self.fixture.consume()
        self.assertEqual(cash['status'], 'VALID')
        self.assertEqual(cash['count']['emitted'], 1)
        self.assertEqual(cash['native_profit_total_abs'], '19.58')
        self.assertTrue(ref['native_execution_conformance']['report']['conformant'])
        self.assertEqual(len(ref['native_execution_conformance']['report']['checks']), 8)
        self.assertFalse(ref['development_interpretation']['formal_acceptance'])
        self.assertFalse(ref['recovered_projection']['live_trading_authorized'])
        self.assertEqual(ref['recovered_projection']['original_result_status'], 'partial')

    def test_full_program_runtime_no_extra_execution_or_budget_refund(self):
        f = self.fixture
        before = {str(p): native.sha(p.read_bytes()) for p in f.root.rglob('*') if p.is_file()}
        selection, refs = controller.program_runtime(f.program, f.root)
        self.assertEqual(selection['status'], 'BUDGET_COMPLETE')
        self.assertEqual(set(refs), {'trial-1'})
        self.assertEqual(refs['trial-1']['recovered_projection']['economic_execution_increment'], 0)
        self.assertEqual(refs['trial-1']['recovered_projection']['budget_refund'], 0)
        tasks, rows = controller.canonical_program_rows(f.program, f.root)
        self.assertEqual({t['task_id'] for t in tasks}, {f.task['task_id']})
        self.assertEqual(len(rows), 1)
        self.assertEqual(controller.program_runtime(f.program, f.root), (selection, refs))
        self.assertEqual(before, {str(p): native.sha(p.read_bytes()) for p in f.root.rglob('*') if p.is_file()})

    def test_no_recovery_preserves_existing_wait(self):
        f = self.fixture
        with sqlite3.connect(f.database) as db:
            db.execute('DELETE FROM outbox WHERE commit_seq>=5')
        self.assertIsNone(f.consume())
        selection, refs = controller.program_runtime(f.program, f.root)
        self.assertEqual(selection['status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        self.assertEqual(refs, {})

    def test_pending_recovery_not_a_success(self):
        f = self.fixture
        with sqlite3.connect(f.database) as db:
            db.execute('DELETE FROM outbox WHERE commit_seq>=6')
        self.assertIsNone(f.consume())

    def test_bad_native_values_never_project(self):
        f = self.fixture
        baseline = copy.deepcopy(f.stats)
        for key, value in [('starting_balance', 999), ('pairlist', ['ETH/USDT:USDT']),
                           ('timeframe', '5m'), ('max_open_trades_setting', 2),
                           ('backtest_run_start_ts', 1), ('strategy_name', 'Wrong')]:
            with self.subTest(key=key):
                f.stats = copy.deepcopy(baseline)
                f.stats['strategy'][f.strategy][key] = value
                f.sources()
                with self.assertRaisesRegex(ValueError, 'native_not_conformant'):
                    f.consume()

    def test_invalid_cashflow_never_projects(self):
        f = self.fixture
        f.stats['strategy'][f.strategy]['trades'][0]['profit_abs'] = '999'
        f.sources()
        with self.assertRaisesRegex(ValueError, 'cashflow_not_valid'):
            f.consume()

    def test_strict_tree_error_remains_unfixed(self):
        f = self.fixture
        f.sources(stats_raw=b'{"diagnostic":1e-351}')
        with self.assertRaisesRegex(cashflow.CashflowError, 'numeric_bound_exceeded'):
            f.consume()

    def test_embedded_strategy_mutation_rejected(self):
        f = self.fixture
        f.embedded += b'# mutation\n'
        f.sources()
        with self.assertRaisesRegex(ValueError, 'native_not_conformant'):
            f.consume()

    def test_capsule_mutation_fails_real_custody(self):
        f = self.fixture
        (f.inbox/'capsule.zip').write_bytes(b'mutated')
        with self.assertRaisesRegex(ValueError, 'received_hash'):
            f.consume()

    def test_receipt_claim_and_runtime_attacks(self):
        f = self.fixture
        baseline = copy.deepcopy(f.receipt_index)
        attacks = [lambda r: r['producer_attestation']['lineage'].update(claim_id='wrong'),
                   lambda r: r['producer_attestation']['runtime_identity'].update(runtime_instance_id='wrong'),
                   lambda r: r['producer_attestation']['runtime_identity'].update(source_hash='0'*64),
                   lambda r: r['producer_attestation'].update(authenticated_scope='declared'),
                   lambda r: r.update(node_id='other')]
        for i, attack in enumerate(attacks):
            with self.subTest(attack=i):
                row = copy.deepcopy(baseline)
                attack(row)
                f.replace(7, row)
                with self.assertRaises(ValueError):
                    f.consume()
        f.replace(7, baseline)

    def test_receipt_binding_and_source_pins(self):
        f = self.fixture
        baseline = copy.deepcopy(f.receipt)
        attacks = [lambda r: r.update(original_task_id='wrong'),
                   lambda r: r['original_claim'].update(worker_generation='wrong'),
                   lambda r: r.update(original_binding_sha256='0'*64),
                   lambda r: r['hub_result'].update(result_id='wrong'),
                   lambda r: r['source_pins'].update(stats='0'*64),
                   lambda r: r['source_pins'].update(native_zip='0'*64),
                   lambda r: r.update(economic_rerun=True),
                   lambda r: r.update(external_fetch_allowed=True),
                   lambda r: r.update(execution_window_seconds=[1, 2])]
        for i, attack in enumerate(attacks):
            with self.subTest(attack=i):
                f.receipt = copy.deepcopy(baseline)
                attack(f.receipt)
                f.save_receipt()
                with self.assertRaises(ValueError):
                    f.consume()

    def test_protected_or_non_development_not_read(self):
        f = self.fixture
        for key, value in [('oos_timerange', 'protected'), ('forward_timerange', 'protected'),
                           ('research_only', False), ('live_forbidden', False)]:
            with self.subTest(key=key), patch.object(custody, 'request_for', side_effect=AssertionError('must not read')):
                task = copy.deepcopy(f.task)
                task['params'][key] = value
                self.assertIsNone(consumer.recovered_outcome(f.program, task, f.original_index, f.evidence, f.root))

    def test_scope_program_and_full_params_binding(self):
        f = self.fixture
        for key, value in [('research_program_id', 'wrong'), ('research_program_sha256', '0'*64),
                           ('research_semantic_sha256', '0'*64), ('stake_amount', 200)]:
            task = copy.deepcopy(f.task)
            task['params'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                consumer.recovered_outcome(f.program, task, f.original_index, f.evidence, f.root)

    def test_wrong_body_or_index_not_projected(self):
        f = self.fixture
        wrong = copy.deepcopy(f.evidence)
        wrong['status_ok'] = True
        with self.assertRaisesRegex(ValueError, 'canonical_original_body'):
            consumer.recovered_outcome(f.program, f.task, f.original_index, wrong, f.root)
        index = dict(f.original_index, kernel_commit_seq=999)
        with self.assertRaisesRegex(ValueError, 'canonical_original_index'):
            consumer.recovered_outcome(f.program, f.task, index, f.evidence, f.root)

    def test_deadline(self):
        with self.assertRaisesRegex(ValueError, 'deadline'):
            self.fixture.consume(deadline_monotonic=time.monotonic()-1)

    def test_original_engine_not_completed(self):
        f = self.fixture
        for key, value in [('returncode', True), ('returncode', 1), ('timeout', True), ('preflight_blocked', True)]:
            ev = copy.deepcopy(f.evidence)
            ev['backtest_command'][key] = value
            with self.subTest(key=key, value=value), patch.object(custody, 'request_for', side_effect=AssertionError('must not read')):
                self.assertIsNone(consumer.recovered_outcome(f.program, f.task, f.original_index, ev, f.root))

    def test_zero_trade_is_not_positive_evidence(self):
        with tempfile.TemporaryDirectory(prefix='synthetic-zero-', dir=HERE) as temporary:
            f = Fixture(Path(temporary), count=0)
            cash, ref = f.consume()
            self.assertEqual(cash['count']['emitted'], 0)
            self.assertEqual(ref['development_interpretation']['sample_status'], 'NO_SAMPLE')
            self.assertFalse(ref['development_interpretation']['oos_promotion_eligible'])


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RecoveredConsumerTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    paths = [Path(m.__file__).resolve() for m in (consumer, custody, native, cashflow, controller)]
    paths += [Path(__file__).resolve(), PRE/'qf_native_execution_contract.py', PRE/'development_economic_interpretation.py',
              PRE/'native_execution_result_custody.py', HELPER/'qf_normal_run_source_recovery.py',
              PRE/'research_program_controller.py']
    receipt = dict(passed=result.wasSuccessful(), test_count=result.testsRun, failures=len(result.failures),
        errors=len(result.errors), optimized=bool(sys.flags.optimize), actual_archive_replayed=False,
        fixture='synthetic canonical SQLite and real pure validators; no engine or network',
        candidate_controller_sha256=native.sha((HERE/'research_program_controller.py').read_bytes()),
        consumer_sha256=native.sha((HERE/'normal_run_recovered_consumer.py').read_bytes()),
        inputs=[dict(path=str(p), sha256=native.sha(p.read_bytes())) for p in paths],
        production_changes=0, economic_runs=0, acceptance=False)
    target = HERE/('results-optimized.json' if sys.flags.optimize else 'results-normal.json')
    target.write_text(json.dumps(receipt, sort_keys=True, indent=2)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
