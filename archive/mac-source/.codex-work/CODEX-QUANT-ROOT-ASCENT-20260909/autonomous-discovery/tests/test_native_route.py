"""Staged native-owner integration. Model/Worker/kernel transport are fixtures.

Actual native compiler, proposer, frontend, DSL/pandas, metadata registry, time
gate, safe-ingestion normalization, receipts and canonical reader execute.
No model credentials, network, live Hub or protected market results are used.
"""
import ast
import copy
import importlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
CANDIDATE = BASE / 'candidate'
sys.path.insert(0, str(CANDIDATE))


def forbidden(*args, **kwargs):
    raise AssertionError('legacy/global/protected reader or external service called')


def stub(name, **members):
    module = types.ModuleType(name)
    module.__dict__.update(members)
    sys.modules[name] = module
    return module


stub('jsonl_safe_reader', read_jsonl_tail=forbidden,
     iter_jsonl_stream=lambda p, **k: (json.loads(l) for l in Path(p).read_text().splitlines()))
stub('worker_dispatch_gate', classify_task_risk=lambda *a: 'research',
     evaluate_worker_dispatch=lambda *a, **k: {'dispatch_eligible': True, 'blockers': []})
stub('topology_policy', active_worker_nodes=lambda *a: ['local-01'])
stub('v8_canonical_kernel', CORE_LEDGER_NAMES={'tasks.jsonl'}, submit_command=forbidden,
     submit_single_projection=forbidden)
stub('canonical_research_evidence_projector', refresh=forbidden)
names = set()
for path in CANDIDATE.glob('*.py'):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module == 'metadata_preflight_observability_contract':
            names.update(a.name for a in node.names)
stub('metadata_preflight_observability_contract', **{n: n if n.isupper() else forbidden for n in names})
stub('research_program_controller', admission_guard=lambda *a: nullcontext(), validate_registered_task=lambda *a: None)
stub('freqtrade')
class FixtureIStrategy:
    def __init__(self, config):
        self.config = config
stub('freqtrade.strategy', IStrategy=FixtureIStrategy, informative=lambda *a, **k: (lambda f: f))

import autonomous_development as a
import autonomous_result_reader as reader
import research_governance_consumer as g
import deterministic_hypothesis_dsl as dsl
import development_economic_interpretation as economic
import research_data_time_contract as times
import safe_task_ingestion as ingestion
import research_opportunity_compiler as compiler
import strategy_family_proposer as proposer
import strategy_research_frontend as frontend
import strategy_family_candidate_engine as engine
import hypothesis_execution_gate as gate
import research_artifact_revision_producer as artifacts
import deterministic_validator_metadata_artifact_producer as metadata
import dsl_runtime_check as runtime


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(g.encoded(value))
    return {'path': str(path), 'sha256': g.sha(path)}


class NativeRoute(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=BASE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.clock = datetime(2026, 9, 9, 2, tzinfo=timezone.utc)
        for path in CANDIDATE.glob('*.py'):
            dest = self.root / '10_scripts' / path.name
            dest.parent.mkdir(exist_ok=True)
            shutil.copy2(path, dest)
        modules = (ingestion, compiler, proposer, frontend, engine, gate, artifacts, metadata)
        for module in modules:
            for name, value in list(vars(module).items()):
                if isinstance(value, Path) and str(value).startswith('/opt/quant-fabric'):
                    self.use_patch(module, name, self.root / value.relative_to('/opt/quant-fabric'))
        self.use_patch(metadata, 'LOCK_PATH', self.root / '14_ledgers/.native_metadata.lock')
        self.use_patch(g, 'now_utc', lambda: self.clock)
        self.use_patch(ingestion, 'v8_submit_command', self.kernel_commit)
        self.use_patch(frontend, 'load_check', self.native_load_fixture)
        self.use_patch(runtime, 'check_subprocess', lambda python, artifact, name, root: runtime.check(artifact, name))
        self.db = sqlite3.connect(self.root / '14_ledgers/v8_canonical_core.sqlite3') if (self.root / '14_ledgers').exists() else None
        (self.root / '14_ledgers').mkdir(exist_ok=True)
        self.db = self.db or sqlite3.connect(self.root / '14_ledgers/v8_canonical_core.sqlite3')
        self.db.execute('CREATE TABLE outbox (ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
        self.addCleanup(self.db.close)
        self.seq = 0
        self.calls = 0
        self.contract = {'schema_version': 'deterministic_hypothesis_dsl_v2',
            'research_only': True, 'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
            'timeframe': '1h', 'startup_candle_count': 48, 'can_short': False,
            'features': [{'name': 'momentum', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1},
                          'transforms': [{'op': 'pct_change', 'periods': 12}]}],
            'signals': {'enter_long': {'op': 'gt', 'feature': 'momentum', 'value': .01},
                        'exit_long': {'op': 'lt', 'feature': 'momentum', 'value': -.01}},
            'risk': {'stoploss': -.05, 'minimal_roi': {'0': .03}},
            'runtime_inputs': {'informative_columns': [], 'informative_pairs': [], 'sidecar_fields': [],
                'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                    'missing_value_policy': 'propagate_missing_no_fill', 'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}}}
        self.make_scope()
        self.write_policy()
        self.finish(self.seed)

    def use_patch(self, obj, name, value):
        context = patch.object(obj, name, value)
        context.start()
        self.addCleanup(context.stop)

    def ref(self, path, obj=None):
        path = self.root / path
        if obj is not None:
            dump(path, obj)
        return {'path': str(path.relative_to(self.root)), 'sha256': g.sha(path)}

    def make_scope(self):
        cash_contract = {'fee_rate_per_leg': '.001', 'slippage': {'open_rate': '.001', 'close_rate': '.001'},
            'preregistered_stress': {'open_slippage_rate': '.002', 'close_slippage_rate': '.002',
                'additional_fee_rate': '.001', 'adverse_funding_rate_once': '.002'}}
        params = {'candidate_id': 'fixture-seed', 'candidate_stage': 'discovery', 'execution_scope': a.SCOPE,
            'pair': 'BNB/USDT:USDT', 'pairs': ['BNB/USDT:USDT'], 'execution_asset': 'BNB/USDT:USDT',
            'timeframe': '1h', 'timerange': '20260101-20260201', 'knowledge_cutoff': '20260201',
            'research_only': True, 'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
            'require_trade_cashflows': True, 'external_fetch_forbidden': True, 'fee': .001,
            'slippage_assumption': .001, 'timeout_seconds': 300, 'cashflow_evidence_contract': cash_contract,
            'require_cashflow_worker_identity': {'version': '1.1.23.104', 'package_hash': '1'*64,
                'source_hash': '2'*64, 'manifest_identity_hash': '3'*64},
            'strategy_class': 'FixtureSeed', 'strategy_contract_sha256': '4'*64, 'execution_contract_sha256': '5'*64,
            'strategy_artifact_sha256': '6'*64, 'market_type': 'futures', 'trading_mode': 'futures',
            'exchange': 'binanceusdm', 'backtest_cache_policy': 'none', 'required_components': ['ohlcv'],
            'evidence_authority_class': g.SAMPLE,
            'time_boundary_contract': times.build_development_time_boundary_contract(
                knowledge_cutoff='20260201', discovery_timerange='20260101-20260201')}
        self.seed = {'task_id': 'fixture-seed-discovery', 'task_type': 'freqtrade_min_backtest',
            'target_node': 'local-01', 'require_worker_version': 'V1.1.23.104',
            'required_capabilities': ['fixture-pinned-cashflow'], 'expected_evidence': ['freqtrade_min_backtest'], 'params': params}
        meta_bundle = {'schema_version': 'deterministic_validator_metadata_bundle_v1', 'fixture': True}
        bsha = g.digest(meta_bundle)
        filename = 'validator_metadata_bundle_v1_' + bsha + '.json'
        self.ref('11_packages/' + filename, meta_bundle)
        mc = {'schema_version': ingestion.VALIDATOR_METADATA_CONTRACT_SCHEMA,
            'contract_hash_algorithm': ingestion.VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM,
            'candidate_id': params['candidate_id'], 'strategy_contract_sha256': params['strategy_contract_sha256'],
            'metadata_bundle_schema_version': 'deterministic_validator_metadata_bundle_v1',
            'metadata_semantic_class': 'AS_OF_AUTHORITATIVE_SNAPSHOT', 'network_mode': 'offline_replay_fail_closed',
            'execution_assumption_semantic_class': 'PRE_REGISTERED_EXECUTION_ASSUMPTION', 'fee_source': 'task_explicit_only',
            'implementation_release': 'V1.1.23.84', 'execution_contract_revision': '2', 'historical_truth': False,
            'bundle_filename': filename, 'bundle_sha256': bsha, 'raw_exchange_info_sha256': '7'*64,
            'required_symbols': params['pairs'], 'exchange': 'binanceusdm', 'market_type': 'futures',
            'freqtrade_version_expected': 'fixture', 'ccxt_version_expected': 'fixture'}
        mc['execution_contract_sha256'] = ingestion.canonical_contract_sha256(mc)
        params['deterministic_validator_metadata'] = mc
        self.ref('11_packages/deterministic_validator_metadata_contract_registry_v1.json', {
            'schema_version': ingestion.VALIDATOR_METADATA_REGISTRY_SCHEMA,
            'contract_hash_algorithm': ingestion.VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM,
            'entries': [{'candidate_id': mc['candidate_id'], 'strategy_contract_sha256': mc['strategy_contract_sha256'],
                         'execution_contract_sha256': mc['execution_contract_sha256'], 'execution_contract': mc}]})
        identity = {k: params[k] for k in ('candidate_id', 'strategy_artifact_sha256', 'strategy_contract_sha256',
                                          'execution_contract_sha256', 'pair', 'pairs', 'timeframe', 'timerange')}
        component_bytes = b'[[1767225600000,100,101,99,100,10]]\n'
        manifest = {'schema_version': artifacts.ARTIFACT_SCHEMA_VERSION, 'artifact_id': 'fixture-source', 'artifact_version': 'v1',
            'research_identity': identity, 'research_identity_sha256': artifacts.stable_hash(identity),
            'source_mode': 'hub_prepared_offline', 'fill_policy': 'forbidden',
            'future_data_policy': 'requested_end_exclusive_reject',
            'components': [{'component': 'ohlcv', 'artifact_path': 'data/candles.json',
                'sha256': g.hashlib.sha256(component_bytes).hexdigest(), 'quality': {'passed': True}}]}
        mref = self.ref('11_packages/research_artifacts/qf_research_artifact_fixture-source_v1.json', manifest)
        bundle = self.root / '11_packages/research_artifacts/qf_research_artifact_fixture-source_v1.zip'
        bundle.write_bytes(artifacts.zip_bytes([('data/candles.json', component_bytes), ('manifest.json', g.encoded(manifest))]))
        bref = self.ref(str(bundle.relative_to(self.root)))
        params['research_input_artifact'] = {'artifact_id': 'fixture-source', 'artifact_version': 'v1',
            'source_mode': 'hub_prepared_offline', 'manifest_sha256': mref['sha256'], 'bundle_sha256': bref['sha256'],
            'manifest_url': 'https://fixture.invalid/api/research-artifact/' + Path(mref['path']).name,
            'bundle_url': 'https://fixture.invalid/api/research-artifact/' + bundle.name,
            'research_identity': identity, 'research_identity_sha256': artifacts.stable_hash(identity)}
        self.scope = {'scope_id': 'reviewed-dev-candles', 'sample_class': g.SAMPLE, 'allowed_stages': ['discovery'],
            'leakage_gate': 'PASS_REVIEWED_POINT_IN_TIME', 'available_at_semantics': 'known_before_next_bucket',
            'external_fetch_allowed': False, 'window': params['timerange'], 'knowledge_cutoff': params['knowledge_cutoff'],
            'task_template': self.seed, 'runtime_inputs': self.contract['runtime_inputs'], 'risk_bounds': self.contract['risk'],
            'allowed_source_columns': {'candle': ['close', 'open', 'high', 'low', 'volume']},
            'input_manifest': mref, 'input_bundle': bref}

    def write_policy(self):
        self.ref(g.POLICY, {'schema_version': g.SCHEMA, 'enabled': False})
        scope_ref = self.ref('09_configs/fixture-reviewed-development.json', self.scope)
        authority = self.ref('09_configs/fixture-standing-research-authority.json', {
            'allow_new_development_dsl': True, 'allowed_stages': ['discovery'], 'formal_independent_acceptance': False})
        p = {'schema_version': 'autonomous_development_v1', 'enabled': True, 'allowed_stages': ['discovery'],
            'max_open_candidates': 1, 'max_admissions_per_24h': 2, 'max_economic_runs_per_candidate': 1, 'max_transport_retries': 1,
            'code_sha256': {path.name: g.sha(path) for path in (self.root / '10_scripts').glob('*.py')},
            'authority_receipt': authority, 'data_scopes': [{**scope_ref, 'scope_id': self.scope['scope_id']}],
            'seed_tasks': [self.ref('09_configs/fixture-seed-task.json', self.seed)], 'main_controller_pins': {}}
        self.ref(a.POLICY, p)

    def native_load_fixture(self, path, name, **kwargs):
        compile(path.read_text(), str(path), 'exec')
        passed, errors = engine.artifact_ast_checks(path, name)
        return {'passed': passed, 'ast_checks': errors, 'freqtrade_discovery': 'FIXTURE_NOT_LIVE',
                'native_load_backend': 'fixture_base_class_actual_pandas'}

    def outbox(self, ledger, row):
        self.seq += 1
        path = self.root / '14_ledgers' / ledger
        self.db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (str(path), json.dumps(row), self.seq, 0))
        self.db.commit()
        with path.open('a') as handle:
            handle.write(json.dumps(row) + '\n')

    def kernel_commit(self, identifier, kind, records, **kwargs):
        # This is the transport fixture, NOT a second production task writer.
        for path, row in records:
            self.outbox(Path(path).name, row)
        return {'fixture_kernel_command': identifier, 'committed': True}

    def cashflow(self, task):
        contract = task['params']['cashflow_evidence_contract']
        cash = {'schema': 'cashflow_evidence_v1', 'status': 'VALID', 'valid': True, 'complete': True,
            'evidence_class': 'development', 'independent_acceptance': False, 'oos_promotion_eligible': False,
            'live_trading_authorized': False, 'contract': contract, 'contract_sha256': economic.digest(contract),
            'strategy': task['params']['strategy_class'],
            'count': {'observed': 2, 'declared': 2, 'emitted': 2, 'transactions': 10},
            'trades': [{'fixture': 1}, {'fixture': 2}], 'transactions': [{'fixture': n} for n in range(10)],
            'errors': [], 'reconciliation': {'all_trades_agree': True, 'aggregate_agrees': True},
            'native_profit_abs_tolerance': '0.0000001', 'native_profit_total_abs': '-5',
            'totals': dict(price_pnl='-5', funding_pnl='1', fees='1', slippage_cost='1', native_profit_abs='-5',
                net_after_slippage='-6', stress_net='-9', open_notional='500', close_notional='500',
                stress_slippage_open='1', stress_slippage_close='1', stress_additional_fee='1', stress_adverse_funding='1')}
        cash['canonical_sha256'] = economic.digest(cash)
        return {'total_trades': 2, 'profit_total_abs': '-5', 'trade_cashflow_evidence': cash}

    def finish(self, task, missing_cash=False, failed=False):
        task = copy.deepcopy(task)
        task['claim_id'] = task['task_id'] + '-fixture-claim'
        self.outbox('tasks.jsonl', {**task, 'status': 'claimed'})
        self.outbox('tasks.jsonl', {**task, 'status': 'failed' if failed else 'completed'})
        p = task['params']
        ev = {'task_id': task['task_id'], 'node_id': 'local-01', 'status_ok': not failed,
            'external_fetch_allowed': False, 'timerange': p['timerange'],
            'research_input_artifact': {**p['research_input_artifact'], 'ok': True},
            'deterministic_validator_metadata': {'runtime_audit_valid': True, 'execution_contract_sha256': p['execution_contract_sha256']},
            'structured_backtest_result': {} if missing_cash else self.cashflow(task)}
        name = task['task_id'] + '.json'
        self.ref('03_evidence/inbox/' + name, {'evidence': ev})
        row = {'task_id': task['task_id'], 'evidence_type': 'freqtrade_min_backtest', 'stored_as': name,
            'content_sha256': g.sha(self.root / '03_evidence/inbox' / name),
            'producer_attestation': {'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
                'authenticated_scope': 'node_bound', 'conflicts': [],
                'lineage': {'task_id': task['task_id'], 'claim_id': task['claim_id']},
                'runtime_identity': {**p['require_cashflow_worker_identity'], 'worker_version': 'V1.1.23.104'}}}
        self.outbox('evidence_index.jsonl', row)
        return row

    def declaration(self, snapshot, change=0):
        contract = copy.deepcopy(self.contract)
        contract['features'][0]['transforms'][0]['periods'] += change
        return {'experiment_kind': 'MECHANISM', 'hypothesis': 'Lagged momentum may fail after explicit costs.',
            'falsifier': 'Net and stress cashflows stay negative on the development window.',
            'parent_trial_ids': [snapshot['trials'][-1]['trial_id']], 'fresh_reason': 'Test a new lagged composition.',
            'typed_mechanism_dag': {'signals': ['lagged_return'], 'relation': {'operator': 'threshold'},
                'direction': 'long', 'response': 'momentum', 'regime': 'development', 'exit': 'negative_return'},
            'execution_contract': contract, 'data_scope_id': self.scope['scope_id']}

    def review(self, request, decision='PROPOSE_DEVELOPMENT', change=0):
        snap = request['snapshot']
        citations = [v['cashflow_sha256'] for v in snap['outcomes'].values()]
        citations += [v['evidence_sha256'] for v in snap.get('engineering_events', [])]
        return {'decision': decision, 'rationale': 'Development losses include price risk, fees and slippage; not independent evidence.',
            'evidence_citations': citations, 'reopen_after_seconds': 43200, 'reopen_condition': 'Reassess bounded new information.',
            'next_development_proposals': [self.declaration(snap, change)] if decision == 'PROPOSE_DEVELOPMENT' else []}

    def tick(self, decision='PROPOSE_DEVELOPMENT', change=0):
        def runner(root, request, directory, fd):
            self.calls += 1
            return {'status': 'MODEL_RETURNED', 'final_response': json.dumps(self.review(request, decision, change)),
                'usage': {'source': 'Hermes_native_run_result', 'api_calls': 1, 'input_tokens': 400, 'output_tokens': 300},
                'runtime_identity': 'FIXTURE_NOT_HERMES_AUTHENTICATED'}
        return g.tick(self.root, clock=lambda: self.clock, runner=runner)

    def publish(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        result = frontend.refresh()
        self.assertEqual(result['materialization']['status'], 'MATERIALIZED', result)
        return a.observer_candidate(self.root)['planned_task']

    def dispatch(self, task):
        annotated = copy.deepcopy(task)
        gate.annotate_task(annotated)
        result = ingestion.ingest_tasks([annotated], source='fixture_native_observer', write_evidence=False)
        self.assertEqual(result['manifest']['errors'], [], result)
        self.assertEqual(len(result['manifest']['ingested']), 1, result)
        self.assertFalse(result['manifest']['post_write_confirmation_errors'])
        return annotated

    def test_native_end_to_end_two_new_declarations_and_result_loop(self):
        task = self.publish()
        self.assertEqual(g.tick(self.root, clock=lambda: self.clock, runner=forbidden)['status'], 'NO_REVIEWABLE_INPUT')
        task = self.dispatch(task)
        self.assertIsNone(a.observer_candidate(self.root))
        self.finish(task)
        self.assertEqual(self.tick(change=3)['status'], 'REVIEWED')
        result = frontend.refresh()
        self.assertEqual(result['materialization']['status'], 'MATERIALIZED')
        second = a.observer_candidate(self.root)['planned_task']
        self.assertNotEqual(task['params']['execution_contract_sha256'], second['params']['execution_contract_sha256'])
        self.assertNotEqual(task['params']['research_input_artifact']['research_identity'], second['params']['research_input_artifact']['research_identity'])
        self.dispatch(second)
        self.finish(second)
        self.assertEqual(self.tick(change=4)['status'], 'BUDGET_WAIT')
        self.assertEqual(self.calls, 2)
        self.assertFalse((self.root / '09_configs/research_programs_v1.json').exists())
        self.assertEqual(len(a.admissions(self.root)), 2)
        self.assertEqual(len(g.read_json(self.root / a.CATALOG)['recipes']), 2)

    def test_wait_persistence_deadline_and_daily_budget(self):
        first = self.tick('WAIT')
        self.assertEqual(first['status'], 'REVIEWED')
        self.assertEqual(frontend.refresh()['status'], 'REVIEWED_WAIT')
        self.assertEqual(self.tick('WAIT')['status'], 'UNCHANGED')
        self.clock += timedelta(hours=12)
        self.assertEqual(self.tick('HONEST_ABSTAIN')['status'], 'REVIEWED')
        self.clock += timedelta(hours=1)
        self.assertEqual(self.tick('WAIT')['status'], 'UNCHANGED')
        self.assertEqual(self.calls, 2)

    def test_failed_export_not_zero_trades(self):
        task = self.dispatch(self.publish())
        self.finish(task, missing_cash=True)
        snapshot = a.review_snapshot(self.root)
        event = snapshot['engineering_events'][0]
        self.assertEqual(event['classification'], 'CASHFLOW_DELIVERY_INCOMPLETE_NOT_ECONOMIC')
        self.assertFalse(event['economic_observation'])
        self.assertNotIn('count', event)
        self.assertIsNone(a.observer_candidate(self.root))

    def test_declared_scope_negatives(self):
        snapshot = a.review_snapshot(self.root)
        good = self.declaration(snapshot)
        mutations = [lambda p: p['execution_contract']['features'][0]['source'].update(lag_buckets=0),
            lambda p: p['execution_contract']['features'][0]['transforms'].append({'op': 'exec'}),
            lambda p: p.update(data_scope_id='unreviewed'),
            lambda p: p['execution_contract'].update(python_code='print(1)'),
            lambda p: p['execution_contract']['risk'].update(stoploss=-.9),
            lambda p: p.update(parent_trial_ids=['unknown']),
            lambda p: p['execution_contract']['signals']['enter_long'].update(hidden_code='evil')]
        for mutation in mutations:
            bad = copy.deepcopy(good)
            mutation(bad)
            with self.subTest(bad=bad), self.assertRaises((ValueError, KeyError)):
                a.validate_declaration(self.root, a.policy(self.root), bad, snapshot)

    def test_variable_rename_and_prose_do_not_escape_dedup(self):
        snapshot = a.review_snapshot(self.root)
        one = self.declaration(snapshot)
        two = copy.deepcopy(one)
        two['hypothesis'] = 'New title only'
        two['execution_contract']['features'][0]['name'] = 'renamed'
        for signal in two['execution_contract']['signals'].values():
            signal['feature'] = 'renamed'
        self.assertEqual(a.validate_declaration(self.root, a.policy(self.root), one, snapshot)[3],
                         a.validate_declaration(self.root, a.policy(self.root), two, snapshot)[3])

    def test_final_ingestion_gate_rejects_changes_and_oos(self):
        task = self.publish()
        for key, value in [('timerange', '20260801-20260901'), ('candidate_stage', 'oos_validation'),
                           ('fee', .1), ('research_only', False), ('forward_timerange', '20261001-20261101')]:
            bad = copy.deepcopy(task)
            bad['params'][key] = value
            bad['params']['pre_emit_gate'] = {'status': 'PASS'}
            result = ingestion.ingest_tasks([bad], write_evidence=False)
            self.assertTrue(result['manifest']['errors'], key)
            self.assertFalse(result['manifest']['ingested'])

    def test_immutable_source_changed_blocks_admission(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        (self.root / '10_scripts/deterministic_hypothesis_dsl.py').write_text('# changed\n')
        with self.assertRaisesRegex(ValueError, 'source_changed'):
            frontend.refresh()
        self.assertFalse((self.root / a.CATALOG).exists())

    def test_duplicate_frontend_restart_is_idempotent(self):
        first = self.publish()
        counts = {p.name: p.stat().st_size for p in (self.root / '14_ledgers').glob('*.jsonl')}
        frontend.refresh()
        second = a.observer_candidate(self.root)['planned_task']
        self.assertEqual(first, second)
        self.assertEqual(counts, {p.name: p.stat().st_size for p in (self.root / '14_ledgers').glob('*.jsonl')})
        self.assertEqual(len(a.admissions(self.root)), 1)

    def test_missing_cursor_cannot_reset_budget(self):
        self.publish()
        (self.root / a.STATE).unlink()
        with self.assertRaisesRegex(ValueError, 'cursor_missing'):
            a.owner_state(self.root)

    def test_body_tamper_fails_authentication(self):
        path = self.root / '03_evidence/inbox/fixture-seed-discovery.json'
        doc = g.read_json(path)
        doc['evidence']['node_id'] = 'different'
        dump(path, doc)
        with self.assertRaisesRegex(ValueError, 'body_hash'):
            a.review_snapshot(self.root)

    def test_no_seed_no_model(self):
        self.db.execute('DELETE FROM outbox')
        self.db.commit()
        self.assertEqual(self.tick()['status'], 'NO_REVIEWABLE_INPUT')
        self.assertEqual(self.calls, 0)

    def test_main_program_has_priority(self):
        with patch.object(a, 'program_busy', return_value=True):
            self.assertEqual(self.tick()['status'], 'DISABLED')
            self.assertEqual(frontend.refresh()['status'], 'WAIT_CURRENT_PROGRAM')
            self.assertIsNone(a.observer_candidate(self.root))

    def test_legacy_time_contract_still_requires_oos(self):
        legacy = copy.deepcopy(self.seed['params'])
        legacy.pop('execution_scope')
        self.assertTrue(times.validate_research_data_time_contract(legacy))

    def test_actual_observer_hook_functions_and_engine_lifecycle(self):
        self.publish()
        tree = ast.parse((CANDIDATE / 'observer_candidate_bridge.py').read_text())
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in
                     {'bnb_strategy_family_artifact_candidate', 'build_task'}]
        self.assertEqual(len(functions), 2)
        namespace = {'Path': lambda path: self.root if path == '/opt/quant-fabric' else Path(path)}
        exec(compile(ast.Module(body=functions, type_ignores=[]), 'actual_staged_observer_hooks', 'exec'), namespace)
        candidate = namespace['bnb_strategy_family_artifact_candidate']()
        task = namespace['build_task']('bnb_strategy_family_artifact', {}, 'fixture', candidate=candidate)
        self.assertEqual(engine.build_state()['active_candidate']['task'], task)
        self.dispatch(task)

    def test_duplicate_canonical_task_is_skipped_not_readmitted(self):
        task = self.dispatch(self.publish())
        result = ingestion.ingest_tasks([task], write_evidence=False)
        self.assertFalse(result['manifest']['errors'])
        self.assertFalse(result['manifest']['ingested'])
        self.assertEqual(result['manifest']['skipped'][0]['reason'], 'task_id_seen')

    def test_no_second_candidate_while_task_inflight(self):
        self.dispatch(self.publish())
        self.assertEqual(self.tick(change=20)['status'], 'NO_REVIEWABLE_INPUT')
        frontend.refresh()
        self.assertEqual(len(a.admissions(self.root)), 1)

    def test_no_three_trial_catalog_ceiling(self):
        task = self.dispatch(self.publish())
        self.finish(task)
        for index in range(1, 5):
            self.clock += timedelta(hours=25)
            self.assertEqual(self.tick(change=index)['status'], 'REVIEWED')
            frontend.refresh()
            task = self.dispatch(a.observer_candidate(self.root)['planned_task'])
            self.finish(task)
        self.assertEqual(len(a.admissions(self.root)), 5)
        self.assertEqual(len(g.read_json(self.root / a.CATALOG)['recipes']), 5)
        self.assertFalse((self.root / '09_configs/research_programs_v1.json').exists())

    def test_crash_after_admission_journal_append_replays_once(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        actual = proposer.append_jsonl
        def append_crash(path, row):
            actual(path, row)
            raise RuntimeError('fixture crash after owner append')
        with patch.object(proposer, 'append_jsonl', append_crash), self.assertRaises(RuntimeError):
            frontend.refresh()
        self.assertTrue(g.read_json(self.root / a.STATE)['pending'])
        frontend.refresh()
        rows = [json.loads(l) for l in (self.root / a.JOURNAL).read_text().splitlines()]
        self.assertEqual(sum(r.get('event') == 'autonomous_development_declaration_admitted' for r in rows), 1)
        self.assertEqual(len(a.admissions(self.root)), 1)

    def test_partial_publication_repairs_without_duplicate_model_or_task(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        real = frontend.atomic_json
        crashed = []
        def fail_contract(path, value):
            if str(path).endswith('.contract.json'):
                crashed.append(path)
                raise RuntimeError('fixture power loss before contract write')
            return real(path, value)
        with patch.object(frontend, 'atomic_json', fail_contract), self.assertRaises(RuntimeError):
            frontend.refresh()
        self.assertIsNone(a.observer_candidate(self.root))
        self.assertFalse(crashed[0].exists())
        frontend.refresh()
        self.assertTrue(a.observer_candidate(self.root))
        self.assertEqual(self.calls, 1)

    def test_model_timeout_counts_budget_and_unknown_cost(self):
        result = g.tick(self.root, clock=lambda: self.clock,
                        runner=lambda *args: {'status': 'TIMEOUT', 'usage': g.unknown_usage()})
        self.assertEqual(result['status'], 'TIMEOUT')
        receipt = g.read_json(Path(result['receipt_path']))
        self.assertIsNone(receipt['review'])
        self.assertIsNone(receipt['usage']['actual_cost_usd'])
        self.assertEqual(len(g.read_json(self.root / g.STATE)['reservations']), 1)
        self.assertEqual(self.tick()['status'], 'UNCHANGED')

    def test_real_subprocess_deadline_kills_and_reaps(self):
        hermes = self.root / '06_services/hermes/hermes-agent'
        hermes.mkdir(parents=True)
        directory = self.root / 'fake-review-subprocess'
        directory.mkdir()
        popen, processes = subprocess.Popen, []
        def spawn(command, **kwargs):
            process = popen([sys.executable, '-c', 'import time; time.sleep(30)'], **kwargs)
            processes.append(process)
            return process
        with (directory / 'lock').open('a') as lock, patch.object(g.subprocess, 'Popen', spawn), patch.object(g, 'TIMEOUT', .1):
            packet = g.hermes_runner(self.root, {}, directory, lock.fileno())
        self.assertEqual(packet['status'], 'TIMEOUT')
        self.assertEqual(processes[0].poll(), -9)

    def test_claim_crash_recovers_and_does_not_call_model_twice(self):
        real = g.atomic
        def crash(path, value, **kwargs):
            if path.name == 'result_receipt.json':
                raise RuntimeError('fixture receipt crash')
            return real(path, value, **kwargs)
        with patch.object(g, 'atomic', crash), self.assertRaises(RuntimeError):
            self.tick()
        self.assertEqual(g.tick(self.root, clock=lambda: self.clock, runner=forbidden)['status'], 'RECOVERED')
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.tick()['status'], 'UNCHANGED')

    def test_canonical_duplicate_evidence_index_is_semantic_noop(self):
        first = a.review_snapshot(self.root)
        row = json.loads(self.db.execute("SELECT payload_json FROM outbox WHERE ledger_path LIKE '%evidence_index.jsonl'").fetchone()[0])
        row['timestamp'] = '2099-01-01T00:00:00Z'
        self.outbox('evidence_index.jsonl', row)
        self.assertEqual(first, a.review_snapshot(self.root))

    def test_wrong_authenticated_claim_rejected(self):
        row = json.loads(self.db.execute("SELECT payload_json FROM outbox WHERE ledger_path LIKE '%evidence_index.jsonl'").fetchone()[0])
        row['producer_attestation']['lineage']['claim_id'] = 'other-claim'
        self.db.execute('UPDATE outbox SET payload_json=? WHERE ledger_path LIKE ?', (json.dumps(row), '%evidence_index.jsonl'))
        self.db.commit()
        with self.assertRaisesRegex(ValueError, 'claim_custody'):
            a.review_snapshot(self.root)

    def test_policy_change_during_pending_admission_fails_closed(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        with patch.object(a, 'commit_admission', side_effect=RuntimeError('fixture crash')), self.assertRaises(RuntimeError):
            frontend.refresh()
        p = g.read_json(self.root / a.POLICY)
        p['integration_revision'] = 'changed'
        dump(self.root / a.POLICY, p)
        with self.assertRaisesRegex(ValueError, 'pending_admission_source_changed'):
            frontend.refresh()
        self.assertFalse((self.root / a.CATALOG).exists())

    def test_false_native_usage_cannot_claim_reviewed(self):
        def runner(root, request, *args):
            return {'status': 'MODEL_RETURNED', 'final_response': json.dumps(self.review(request)), 'usage': {}}
        self.assertEqual(g.tick(self.root, clock=lambda: self.clock, runner=runner)['status'], 'NATIVE_USAGE_MISSING')
        self.assertEqual(frontend.refresh()['status'], 'REVIEWED_WAIT')

    def test_sidecar_and_informative_dsl_run_across_pandas_units(self):
        contract = copy.deepcopy(self.contract)
        contract['runtime_inputs']['sidecar_fields'] = ['funding']
        contract['runtime_inputs']['informative_columns'] = ['mark_1h']
        contract['features'] += [
            {'name': 'carry', 'source': {'kind': 'sidecar', 'field': 'funding', 'lag_buckets': 1}, 'transforms': []},
            {'name': 'mark', 'source': {'kind': 'informative', 'column': 'mark_1h', 'lag_buckets': 1}, 'transforms': []}]
        path = self.root / 'UnitFixture.py'
        path.write_text(dsl.render_strategy_source('UnitFixture', contract))
        self.assertTrue(runtime.check(path, 'UnitFixture')['passed'])

    def test_new_runtime_and_strategy_direct_dependencies_are_dynamic(self):
        code = self.root / '10_scripts'
        (code / 'research_program_controller.py').write_text('import research_runtime_compatibility\nfrom strategy_compatibility import ready\n')
        (code / 'research_runtime_compatibility.py').write_text('from fixture_transitive import ready\n')
        (code / 'strategy_compatibility.py').write_text('ready = True\n')
        (code / 'fixture_transitive.py').write_text('ready = True\n')
        pins = g.controller_pin_snapshot(self.root)
        self.assertEqual(set(pins['controller_dependencies']),
            {'research_runtime_compatibility.py', 'strategy_compatibility.py', 'fixture_transitive.py'})
        (code / 'fixture_transitive.py').write_text('ready = False\n')
        with self.assertRaisesRegex(ValueError, 'dependency_unpinned_or_changed'):
            g.load_controller(self.root, pins)

    def test_current_main_review_policy_not_shadowed_by_future_route(self):
        old = {'schema_version': g.SCHEMA, 'enabled': True, 'controller_sha256': 'a'*64,
               'typed_compiler_sha256': 'b'*64, 'integration_fixture': 'current-Main'}
        dump(self.root / g.POLICY, old)
        with patch.object(a, 'program_busy', return_value=True):
            self.assertEqual(g.policy_for(self.root), old)

    def test_old_owner_state_migration_preserves_receipts_and_model_budget(self):
        old = {'schema_version': 'observer_governance_receipt_v1', 'seen': {'prior': {'first_receipt': 'historical'}},
               'pending': None, 'latest': None}
        dump(self.root / a.STATE, old)
        dump((self.root / a.STATE).with_suffix('.initialized'), {'schema_version': old['schema_version']})
        self.publish()
        state = g.read_json(self.root / a.STATE)
        self.assertEqual(state['legacy_frozen_receiver'], old)
        self.assertEqual(state['legacy_receiver_sha256'], g.digest(old))
        self.assertEqual(len(g.read_json(self.root / g.STATE)['reservations']), 1)

    def test_crash_after_contract_publication_is_recoverable(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        with patch.object(artifacts, 'publish_development_rebinding', side_effect=RuntimeError('fixture power loss')), self.assertRaises(RuntimeError):
            frontend.refresh()
        self.assertEqual(a.lifecycle(self.root)['candidates'][0]['stage'], 'AWAITING_MATERIALIZATION')
        frontend.refresh()
        self.assertTrue(a.observer_candidate(self.root))
        self.assertEqual(self.calls, 1)

    def test_materialization_failure_is_durable_and_next_reviewable(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        with patch.object(frontend, 'load_check', return_value={'passed': False, 'classification': 'FIXTURE_ENGINEERING_FAULT'}):
            result = frontend.refresh()
        self.assertEqual(result['materialization']['status'], 'BLOCKED_VALIDATION')
        snap = a.review_snapshot(self.root)
        self.assertEqual(snap['engineering_events'][0]['source'], 'NATIVE_FRONTEND_NOT_WORKER_RESULT')
        self.assertFalse(snap['engineering_events'][0]['task_admitted'])
        self.assertEqual(self.tick(change=2)['status'], 'REVIEWED')
        self.assertEqual(frontend.refresh()['materialization']['status'], 'MATERIALIZED')

    def test_only_engineering_seed_cannot_be_economic_abstain(self):
        self.db.execute('DELETE FROM outbox')
        self.db.commit()
        self.finish(self.seed, missing_cash=True, failed=True)
        self.assertEqual(self.tick('HONEST_ABSTAIN')['status'], 'INVALID_REVIEW_OUTPUT')
        self.assertFalse(a.review_snapshot(self.root)['outcomes'])

    def test_equivalent_numeric_literals_deduplicate(self):
        one = copy.deepcopy(self.contract)
        two = copy.deepcopy(self.contract)
        one['signals']['enter_long']['value'] = 1
        two['signals']['enter_long']['value'] = 1.0
        self.assertEqual(a.semantic_dsl(one), a.semantic_dsl(two))

    def transport_failure(self, task):
        self.finish(task, missing_cash=True, failed=True)
        path = self.root / '03_evidence/inbox' / (task['task_id'] + '.json')
        doc = g.read_json(path)
        doc['evidence'].update(backtest_command={'preflight_blocked': True,
            'command': 'not_executed input_preflight_blocked', 'preflight_reason': 'research_input_artifact_invalid'},
            data_prepare={'source_mode': 'hub_prepared_offline_invalid', 'artifact_errors': ['The read operation timed out']})
        doc['evidence']['research_input_artifact'].update(requested=True, ok=False, errors=['The read operation timed out'])
        dump(path, doc)
        seq, raw = self.db.execute("SELECT commit_seq,payload_json FROM outbox WHERE ledger_path LIKE ? AND json_extract(payload_json,'$.task_id')=?",
                                  ('%evidence_index.jsonl', task['task_id'])).fetchone()
        row = json.loads(raw)
        row['content_sha256'] = g.sha(path)
        self.db.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=?', (json.dumps(row), seq))
        self.db.commit()

    def test_only_one_authenticated_preengine_transport_retry(self):
        original = self.dispatch(self.publish())
        self.transport_failure(original)
        candidate = a.observer_candidate(self.root)
        retry = candidate['planned_task']
        self.assertEqual(retry['params']['retry_of_task_id'], original['task_id'])
        self.assertEqual(retry['params']['research_input_artifact'], original['params']['research_input_artifact'])
        self.dispatch(retry)
        self.transport_failure(retry)
        self.assertIsNone(a.observer_candidate(self.root))
        self.assertEqual(len(a.admissions(self.root)), 1)

    def test_engineering_execution_failure_never_gets_transport_retry(self):
        task = self.dispatch(self.publish())
        self.finish(task, failed=True, missing_cash=True)
        self.assertIsNone(a.observer_candidate(self.root))
        self.assertEqual(a.lifecycle(self.root)['candidates'][0]['stage'], 'DEVELOPMENT_ENGINEERING_REVIEW')


if __name__ == '__main__':
    unittest.main(verbosity=2)
