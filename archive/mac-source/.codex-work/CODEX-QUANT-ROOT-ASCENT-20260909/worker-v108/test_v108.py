"""Actual108 normal path, raw source capsule and pure Hub replay; synthetic only."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'worker-v107'
REVIEW = ROOT.parent/'independent-cashflow-check/execution-contract-target'
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(REVIEW)]
import local_worker_client as worker
import qf_native_execution_artifact as artifact
import qf_native_execution_contract as checker
import qf_research_cashflow as cashflow


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if name == 'inherited107_for108':
        tree = ast.parse(path.read_bytes())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'ROOT' for t in node.targets):
                node.value = ast.Call(func=ast.Name(id='Path', ctx=ast.Load()),
                                      args=[ast.Constant(value=str(ROOT))], keywords=[])
        exec(compile(ast.fix_missing_locations(tree), str(path), 'exec'), module.__dict__)
    else:
        spec.loader.exec_module(module)
    return module


prior = load('inherited107_for108', OLD/'test_v107.py')
prior.ROOT = ROOT
prior.inherited.ROOT = ROOT
prior.inherited.previous.ROOT = ROOT
assert prior.worker is worker and Path(worker.__file__).resolve() == ROOT/'local_worker_client.py'
projection = load('official_projection_readonly108', REVIEW/'official_projection.py')
BODY = b'# synthetic strategy; never executed\n'
RUN = 1788955200
START, END = 1704067200000, 1704240000000


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def fixture():
    params = dict(require_trade_cashflows=True, require_native_execution_contract_v1=True,
        pair='BTC/USDT:USDT', pairs=['BTC/USDT:USDT'], timeframe='1h', timerange='20240101-20240103',
        market_type='futures', fee=0.001, stake_amount=100, max_open_trades=1, initial_balance=1000,
        strategy_class='FixtureStrategy', strategy_artifact_sha256=artifact.sha(BODY),
        research_only=True, candidate_stage='discovery', live_forbidden=True, dry_run_forbidden=True,
        backtest_cache_policy='none')
    params['cashflow_evidence_contract'] = dict(schema=cashflow.SCHEMA, evidence_class='development',
        freqtrade_version='2026.8', amount_semantics='freqtrade_base_currency',
        position_model='single_entry_single_exit', market_type='futures', stake_currency='USDT',
        max_trades=100, fee_rate_per_leg='0.001', slippage=dict(open_rate='0.0002', close_rate='0.0003'),
        preregistered_stress=dict(registration_id='synthetic', open_slippage_rate='0.0004',
            close_slippage_rate='0.0005', additional_fee_rate='0.0001', adverse_funding_rate_once='0.0002'))
    params['deterministic_validator_metadata'] = dict(bundle_sha256='a'*64,
        execution_contract_sha256='b'*64, freqtrade_version_expected='2026.8')
    native, metadata = projection.native_projection(params, 'FixtureStrategy', START, END, RUN)
    native.update(total_trades=0, trades=[], profit_total_abs=0.0, profit_total=0.0)
    audit = dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1', status='installed',
        installed_at=stamp(RUN), bundle_sha256='a'*64, contract_sha256='b'*64,
        freqtrade_version='2026.8', network_block='ccxt_sync_and_async_fetch_for_binanceusdm')
    return params, {'strategy': {'FixtureStrategy': native}}, metadata, audit


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT, prefix='f')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.params, self.export, self.metadata, self.audit = fixture()
        stub = prior.mill.make_worker((ROOT/'local_worker_client.py').read_text(), self.root, offline=True)
        self.obj = worker.LocalWorker.__new__(worker.LocalWorker)
        self.obj.__dict__.update(stub.__dict__)
        self.layout = self.obj._freqtrade_layout({})
        self.obj.node_id = 'local-01'
        self.obj._runtime_instance_id = 'synthetic108generation'
        self.obj.config = {'current_task': 'future108'}
        self.obj._current_claim_context = dict(task_id='future108', claim_id='syntheticclaim',
            lease_token='SYNTHETIC_LEASE_NEVER_EMITTED', worker_generation=self.obj._runtime_instance_id)
        self.obj.evidence_dir = self.root/'evidence'
        self.obj.evidence_dir.mkdir()
        self.obj.upload_evidence = Mock(return_value={'status':'stored','file_id':'synthetic-capsule-receipt'})
        self.obj._base_freqtrade_checks = lambda *args: dict(no_exchange_key_confirmed=True,
            no_dry_run_process=True, no_live_process=True, no_trade_process=True)
        self.obj._cleanup_ephemeral_strategy_artifact = lambda *args: {}
        self.obj._backtest_export_diagnostics = lambda *args, **kwargs: {}
        self.obj._latest_backtest_result_file = lambda *args, **kwargs: self.path
        self.backtest = dict(returncode=0, stdout='', stderr='', timeout=False,
                             started_at=stamp(RUN-1), finished_at=stamp(RUN+7))
        self.engine_calls = 0
        def prepare(params, run, *args, **kwargs):
            self.run = run
            _, _, audit_path = self.obj._metadata_compact_workspace(self.layout, run, 'a'*64, 'b'*64)
            audit_path.parent.mkdir(parents=True, exist_ok=True)
            audit_path.write_bytes(json.dumps(self.audit).encode())
            self.audit_path = audit_path
            self.path = run/'backtest-result-2026-09-09_12-00-00.zip'
            self.write_export()
            return dict(all_ready=True, required=True, runtime_audit_path=str(audit_path),
                bundle_sha256='a'*64, execution_contract_sha256='b'*64, environment={},
                launcher_path=str(self.root/'fixture-launcher.py'))
        self.obj._prepare_deterministic_validator_metadata = prepare
        def engine(*args, **kwargs):
            self.engine_calls += 1
            return self.backtest
        self.obj._run_process = engine

    def write_export(self, extra=None):
        with zipfile.ZipFile(self.path, 'w') as archive:
            archive.writestr(self.path.stem+'.json', json.dumps(self.export))
            archive.writestr(self.path.stem+'_FixtureStrategy.py', BODY)
            archive.writestr(self.path.stem+'_config.json', '{"api_key":"SECRET_CONFIG_MUST_NOT_LEAVE","dry_run_wallet":10000}')
            archive.writestr('unrelated.txt', 'SECRET_OTHER_MEMBER_MUST_NOT_LEAVE')
            if extra:
                archive.writestr(*extra)
        self.path.with_suffix('.meta.json').write_text(json.dumps(self.metadata))

    def run_actual(self):
        return self.obj._run_structured_backtest('future108', self.params)

    def capsule(self):
        call = self.obj.upload_evidence.call_args
        self.assertEqual(call.args[0], 'future108')
        self.assertEqual(call.args[2], artifact.ARCHIVE_TYPE)
        return Path(call.args[1]).read_bytes()

    def test_actual_normal_path_capsule_and_hub_recompute(self):
        evidence = self.run_actual()
        self.assertTrue(evidence['status_ok'], evidence.get('failure_reason'))
        structured = evidence['structured_backtest_result']
        conformance = structured['native_execution_conformance']
        capsule = self.capsule()
        recomputed = artifact.recompute_native_execution(capsule, self.params, structured,
                                                         artifact.execution_window(self.backtest))
        self.assertEqual(recomputed, conformance['report'])
        self.assertFalse(recomputed['formal_acceptance'])
        self.assertTrue(recomputed['conformant'])
        self.assertEqual(recomputed['conformance_scope'], 'requested_supported_native_fields_and_summary_only')
        self.assertEqual(recomputed['fee_observation'], 'NOT_OBSERVED_NO_TRADES')
        self.assertEqual(recomputed['data_coverage'], 'NOT_PROVEN_BY_EXPORT_BOUNDARIES')
        self.assertEqual(recomputed['native_settings']['starting_balance'], 1000)
        self.assertEqual(structured['export_file_hash'], artifact.sha(self.path.read_bytes()))
        self.assertEqual(self.engine_calls, 1)
        with zipfile.ZipFile(io.BytesIO(capsule)) as archive:
            self.assertEqual(set(archive.namelist()), set(artifact.PART_LIMITS)|{'source.json'})
            contents = b''.join(archive.read(name) for name in archive.namelist())
            self.assertNotIn(b'SECRET_CONFIG', contents)
            self.assertNotIn(b'SECRET_OTHER', contents)
            self.assertNotIn(b'SYNTHETIC_LEASE', contents)
            self.assertEqual(archive.read('strategy.py'), BODY)
            self.assertEqual(archive.read('export_metadata.json'), self.path.with_suffix('.meta.json').read_bytes())
        json.dumps(evidence, allow_nan=False)

    def test_nine_native_contradictions_block_even_valid_cash(self):
        native = self.export['strategy']['FixtureStrategy']
        for key, wrong in [('strategy_name','Wrong'), ('pairlist',['ETH/USDT:USDT']),
            ('timeframe','2h'), ('timerange','20240102-20240103'), ('stake_amount',999),
            ('max_open_trades_setting',7), ('max_open_trades',7), ('starting_balance',10000),
            ('backtest_run_start_ts',RUN-100)]:
            previous = native[key]
            native[key] = wrong
            with self.subTest(key=key):
                evidence = self.run_actual()
                self.assertFalse(evidence['status_ok'])
                self.assertEqual(evidence['failure_reason'], 'native_execution_contract_unproven_or_mismatch')
                self.assertEqual(evidence['structured_backtest_result']['trade_cashflow_evidence']['status'], 'VALID')
                report = evidence['structured_backtest_result']['native_execution_conformance']['report']
                self.assertTrue(any(row['quality'] == 'MISMATCH' for row in report['checks'].values()))
            native[key] = previous

    def test_optional_fields_and_paircap_follow_official_scope(self):
        self.params['max_open_trades'] = 7
        self.export['strategy']['FixtureStrategy']['max_open_trades_setting'] = 7
        result = self.run_actual()
        self.assertTrue(result['status_ok'], result['failure_reason'])
        report = result['structured_backtest_result']['native_execution_conformance']['report']
        self.assertEqual(report['checks']['requested_dimensions']['quality'], 'MATCH')
        self.assertNotIn('freqtrade_version', report['native_settings'])
        self.assertEqual(report['native_settings']['timeframe_detail'], '')

    def test_absent_request_keeps_legacy_native_mismatch_behavior(self):
        del self.params['require_native_execution_contract_v1']
        self.export['strategy']['FixtureStrategy']['starting_balance'] = 10000
        result = self.run_actual()
        self.assertTrue(result['status_ok'])
        self.assertNotIn('native_execution_conformance', result['structured_backtest_result'])
        self.obj.upload_evidence.assert_not_called()

    def test_request_schema_and_protected_scope_before_io(self):
        self.obj._prepare_research_input_artifact = Mock(side_effect=AssertionError('I/O must not start'))
        self.params['require_native_execution_contract_v1'] = 'true'
        with self.assertRaisesRegex(ValueError, 'must be boolean'):
            self.run_actual()
        self.params['require_native_execution_contract_v1'] = True
        self.params['oos_timerange'] = 'protected'
        with self.assertRaisesRegex(ValueError, 'development_scope'):
            self.run_actual()
        self.obj._prepare_research_input_artifact.assert_not_called()

    def test_duplicate_outbox_pending_and_bad_claim_not_success(self):
        for receipt in ({'status':'skipped_duplicate','evidence_id':'duplicate_local'},
                        {'status':'queued'}, {'status':'invalid_evidence'}):
            self.obj.upload_evidence.return_value = receipt
            self.assertFalse(self.run_actual()['status_ok'])
        self.obj._current_claim_context['worker_generation'] = 'wrong-generation'
        self.obj.upload_evidence.reset_mock()
        result = self.run_actual()
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['structured_backtest_result']['native_execution_conformance']['source_error'],
                         'native_export_active_claim_required')
        self.obj.upload_evidence.assert_not_called()

    def test_first_failure_not_overwritten_by_native_gate(self):
        self.backtest.update(returncode=2, stderr='fixture engine failed')
        self.obj._classify_backtest_failure = lambda *a: 'original_fixture_engine_failure'
        self.export['strategy']['FixtureStrategy']['starting_balance'] = 10000
        result = self.run_actual()
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['failure_reason'], 'original_fixture_engine_failure')

    def test_missing_metadata_and_no_future_or_other_directory_fallback(self):
        original = self.obj._latest_backtest_result_file
        def missing(*args, **kwargs):
            self.path.with_suffix('.meta.json').unlink()
            return self.path
        self.obj._latest_backtest_result_file = missing
        result = self.run_actual()
        self.assertFalse(result['status_ok'])
        self.assertEqual(result['parse_error'], 'native_export_metadata_missing')
        self.obj.upload_evidence.assert_not_called()
        self.obj._latest_backtest_result_file = lambda *a, **kw: self.root/'not-this-task.zip'
        result = self.run_actual()
        self.assertEqual(result['parse_error'], 'native_archive_not_current_run_directory')

    def test_capsule_hash_mutations_wrong_window_and_audit(self):
        result = self.run_actual()
        capsule = self.capsule()
        summary = result['structured_backtest_result']
        window = artifact.execution_window(self.backtest)
        with self.assertRaises(artifact.SourceError):
            artifact.recompute_native_execution(capsule, self.params, summary, [RUN, RUN+1])
        source, parts = artifact.read_capsule(capsule)
        source['files']['stats.json']['sha256'] = '0'*64
        parts['source.json'] = json.dumps(source).encode()
        out = io.BytesIO()
        with zipfile.ZipFile(out,'w') as archive:
            for name, raw in parts.items(): archive.writestr(name, raw)
        with self.assertRaisesRegex(artifact.SourceError, 'source_hash_mismatch'):
            artifact.recompute_native_execution(out.getvalue(), self.params, summary, window)
        self.audit['freqtrade_version'] = 'WRONG'
        self.assertFalse(self.run_actual()['status_ok'])

    def test_unknown_runtime_audit_secret_fields_never_upload(self):
        self.audit['authorization'] = 'SECRET_AUTH'
        result = self.run_actual()
        self.assertFalse(result['status_ok'])
        self.obj.upload_evidence.assert_not_called()
        self.assertNotIn('SECRET_AUTH', json.dumps(result))

    def test_nonzero_native_decimal_normal_handler_to_actual_json_writer(self):
        native = self.export['strategy']['FixtureStrategy']
        native.update(total_trades=1, profit_total_abs=19.58, profit_total=0.01958,
            trades=[dict(pair=self.params['pair'], is_open=False, is_short=False, amount=2,
                open_rate=100, close_rate=110, leverage=2, stake_amount=100,
                fee_open=0.001, fee_close=0.001, funding_fees=0, profit_abs=19.58,
                open_timestamp=START+3600000, close_timestamp=START+7200000, exit_reason='roi',
                orders=[dict(ft_is_entry=True, ft_order_side='buy', amount=2, safe_price=100,
                             order_filled_timestamp=START+3600000),
                        dict(ft_is_entry=False, ft_order_side='sell', amount=2, safe_price=110,
                             order_filled_timestamp=START+7200000)])])
        self.obj._autonomy_fields = lambda *args: {}
        result = self.obj._execute_freqtrade_min_backtest('future108', self.params)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(self.obj.upload_evidence.call_count, 2)
        capsule_path = Path(self.obj.upload_evidence.call_args_list[0].args[1])
        final = json.loads(Path(result['evidence_file']).read_bytes())
        report = final['structured_backtest_result']['native_execution_conformance']['report']
        self.assertEqual(report['fee_observation'], 'RECONCILED_ACTUAL_LEGS')
        self.assertEqual(final['structured_backtest_result']['native_profit_fields']['profit_total_abs'], '19.58')
        self.assertEqual(report, artifact.recompute_native_execution(capsule_path.read_bytes(), self.params,
            final['structured_backtest_result'], artifact.execution_window(self.backtest)))

    def test_paired_main_custody_actual_caller_positive_and_claim_mismatch(self):
        self.params['require_cashflow_worker_identity'] = dict(version='1.1.23.108',
            source_hash='a'*64, package_hash='b'*64, manifest_identity_hash='c'*64)
        evidence = self.run_actual()
        capsule = self.capsule()
        inbox = self.root/'03_evidence/inbox'
        inbox.mkdir(parents=True)
        (inbox/'synthetic-native.zip').write_bytes(capsule)
        runtime = dict(worker_version='1.1.23.108', runtime_instance_id=self.obj._runtime_instance_id,
            **{key:self.params['require_cashflow_worker_identity'][key]
               for key in ('package_hash','source_hash','manifest_identity_hash')})
        att = dict(attestation_status='VERIFIED', runtime_identity_match=True,
            authenticated_scope='node_bound', conflicts=[], runtime_identity=runtime,
            lineage=dict(task_id='future108', claim_id='syntheticclaim'))
        index = dict(task_id='future108', producer_attestation=att, kernel_commit_seq=30)
        source = dict(task_id='future108', evidence_type=artifact.ARCHIVE_TYPE, producer_attestation=att,
            content_sha256=artifact.sha(capsule), kernel_commit_seq=20, stored_as='synthetic-native.zip')
        claim = dict(claim_id='syntheticclaim', _v8_commit_seq=10)
        main = load('actual_main_custody108', ROOT.parent/'candidate/native_execution_result_custody.py')
        replay = main.recompute_received(evidence, index, [source], self.params, claim, self.root)
        self.assertTrue(replay['hub_recomputed'])
        self.assertFalse(replay['formal_acceptance'])
        bad = copy.deepcopy(source)
        bad['producer_attestation']['lineage']['claim_id'] = 'other-claim'
        with self.assertRaisesRegex(ValueError, 'source_receipt_missing'):
            main.recompute_received(evidence, index, [bad], self.params, claim, self.root)
        (inbox/'synthetic-native.zip').write_bytes(capsule+b'changed')
        with self.assertRaisesRegex(ValueError, 'received_bytes_mutated'):
            main.recompute_received(evidence, index, [source], self.params, claim, self.root)

    def test_forbidden_capsule_config_and_duplicate_members_rejected(self):
        self.run_actual()
        capsule = self.capsule()
        for name in ('config.json', 'stats.json'):
            output = io.BytesIO(capsule)
            with zipfile.ZipFile(output, 'a') as archive:
                archive.writestr(name, b'SECRET_NEVER_ACCEPT')
            with self.subTest(name=name), self.assertRaisesRegex(artifact.SourceError, 'exact_members'):
                artifact.read_capsule(output.getvalue())

    def test_same_bytes_no_native_zip_second_read_hash_claim(self):
        result = self.run_actual()
        capsule = self.capsule()
        source, _ = artifact.read_capsule(capsule)
        self.assertEqual(source['worker_observed_native_zip_sha256'], artifact.sha(self.path.read_bytes()))
        self.assertEqual(source['native_zip_hash_scope'], 'worker_observed_not_recomputed_from_filtered_capsule')
        self.assertNotEqual(artifact.sha(capsule), source['worker_observed_native_zip_sha256'])
        self.assertEqual(result['structured_backtest_result']['native_execution_conformance']['report']['capsule_sha256'],
                         artifact.sha(capsule))


class BalanceInherited(prior.InitialBalanceTests):
    def test_patch_changes_only_target_method_and_does_not_touch_economic_tail(self):
        before = prior.source_methods(OLD/'local_worker_client.py')
        after = prior.source_methods(ROOT/'local_worker_client.py')
        self.assertEqual(set(after)-set(before), {'_native_execution_conformance'})
        self.assertEqual({name for name in before if before[name] != after[name]},
                         {'_run_structured_backtest', 'capabilities'})
        old = prior.mill.function((OLD/'local_worker_client.py').read_text(), prior.mill.RUN)
        new = prior.mill.function((ROOT/'local_worker_client.py').read_text(), prior.mill.RUN)
        self.assertEqual(ast.dump(ast.Module(body=old.body[:2], type_ignores=[])),
                         ast.dump(ast.Module(body=new.body[:2], type_ignores=[])))


class DiagnosticsInherited(prior.InheritedDiagnostics):
    def test_cashflow_and_worker_nonrecovery_methods_unchanged(self):
        before = prior.source_methods(OLD/'local_worker_client.py')
        after = prior.source_methods(ROOT/'local_worker_client.py')
        for name in before:
            if name not in {'_run_structured_backtest', 'capabilities'}:
                self.assertEqual(before[name], after[name], name)
        self.assertEqual((OLD/'qf_research_cashflow.py').read_bytes(), (ROOT/'qf_research_cashflow.py').read_bytes())


class ReleaseInherited(prior.ReleaseScopeTests):
    def test_full_106_source_helpers_recovery_ids_and_capabilities_unchanged(self):
        manifest = json.loads((OLD/'local-worker-client_windows_v1_v107_manifest.json').read_bytes())
        for item in manifest['files']:
            if item['path'] != 'local_worker_client.py':
                self.assertEqual(artifact.sha((ROOT/item['path']).read_bytes()), item['sha256'])
        old = prior.load('old107identity_for108', OLD/'local_worker_client.py')
        oldobj, newobj = old.LocalWorker.__new__(old.LocalWorker), worker.LocalWorker.__new__(worker.LocalWorker)
        self.assertEqual(set(newobj.capabilities())-set(oldobj.capabilities()), {artifact.CAPABILITY})
        self.assertEqual(set(oldobj.capabilities())-set(newobj.capabilities()), set())
        self.assertEqual(newobj.supported_task_types(), oldobj.supported_task_types())
        self.assertEqual(worker.VERSION, '1.1.23.108')


def suite():
    output = unittest.TestSuite()
    for cls in (NativeTests, BalanceInherited, DiagnosticsInherited, prior.InheritedDecimalAndRounding):
        output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    for name in unittest.defaultTestLoader.getTestCaseNames(prior.inherited.previous.RecoveryTests):
        if name != 'test_embedded_strategy_hash_and_native_config_match_original':
            output.addTest(prior.inherited.previous.RecoveryTests(name))
    for cls in (prior.inherited.previous.legacy.CashflowTests, prior.inherited.previous.legacy.LoaderTests):
        output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    for name in ('test_no_promotion_even_valid_development_cashflows',
                 'test_worker_pipeline_success_and_mismatch_status_gate',
                 'test_worker_pipeline_unknown_fee_and_parser_failure'):
        output.addTest(prior.inherited.previous.legacy.WorkerIntegrationTests(name))
    output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ReleaseInherited))
    return output
