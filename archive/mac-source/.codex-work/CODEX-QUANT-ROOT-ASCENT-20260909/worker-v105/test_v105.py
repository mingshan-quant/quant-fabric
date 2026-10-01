import ast
import copy
from decimal import Decimal, localcontext
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import qf_research_cashflow as cf
import qf_original_export_recovery as recovery
import local_worker_client as worker


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


legacy = load('legacy_fixture', ROOT.parent / 'worker-tests/test_cashflow.py')
sys.path.insert(0, str(ROOT))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def native_json(zero=False):
    data = legacy.exported([] if zero else None)
    strategy = data['strategy']['Control']
    strategy['profit_total_abs'] = float(strategy['profit_total_abs'])
    strategy['profit_total'] = 0.0 if zero else .2279
    strategy['profit_total_pct'] = 0.0 if zero else 22.79
    return json.dumps(data).encode()


def rounding_trade(leverage=31):
    trade = legacy.trade(funding='0')
    amount, opening, closing = Decimal('.123'), Decimal('67890.1'), Decimal('67891')
    with localcontext() as context:
        context.prec = 100
        stake = (amount * opening / Decimal(leverage)).quantize(Decimal('1e-8'))
    trade.update(amount=str(amount), open_rate=str(opening), close_rate=str(closing),
                 stake_amount=str(stake), leverage=str(leverage),
                 profit_abs=str(amount * (closing - opening) - amount * (opening + closing) * Decimal('.0005')))
    for order, price in zip(trade['orders'], (opening, closing)):
        order.update(amount=str(amount), safe_price=str(price))
    return trade


class DecimalAndRoundingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.root = Path(self.tmp.name)
        self.worker = worker.LocalWorker.__new__(worker.LocalWorker)

    def tearDown(self):
        self.tmp.cleanup()

    def metrics(self, data, params=None):
        return self.worker._extract_backtest_metrics(data, 'Control', 'TEST/USDT:USDT',
                                                     '5m', '20260101-20260102', None,
                                                     {'stdout': '', 'stderr': ''}, params or legacy.params())

    def test_actual_raw_json_and_zip_loader_metrics_final_writer(self):
        for zero in (False, True):
            for zipped in (False, True):
                with self.subTest(zero=zero, zipped=zipped):
                    path = self.root / ('native.zip' if zipped else 'native.json')
                    raw = native_json(zero)
                    if zipped:
                        with zipfile.ZipFile(path, 'w') as archive:
                            archive.writestr('native.json', raw)
                    else:
                        path.write_bytes(raw)
                    original = path.read_bytes()
                    data = self.worker._load_backtest_export_json(path, True)
                    self.assertIsInstance(data['strategy']['Control']['profit_total'], Decimal)
                    metrics = self.metrics(data)
                    self.assertEqual(metrics['trade_cashflow_evidence']['status'], 'VALID')
                    output = self.root / 'actual-evidence.json'
                    self.worker._safe_write_json(output, {'structured_backtest_result': metrics})
                    written = json.loads(output.read_bytes())['structured_backtest_result']
                    for field in ('profit_total_abs', 'profit_total', 'profit_total_pct'):
                        self.assertEqual(written['native_profit_fields'][field],
                                         str(data['strategy']['Control'][field]))
                    self.assertEqual(path.read_bytes(), original)

    def test_high_precision_exponent_null_and_omission_are_lossless(self):
        raw = native_json().decode().replace('0.2279', '1.234567890123456789012345E-7')
        data = cf.load_export_bytes(raw.encode())
        expected = data['strategy']['Control']['profit_total']
        fields = self.metrics(data)['native_profit_fields']
        self.assertEqual(Decimal(fields['profit_total']), expected)
        self.assertEqual(fields['profit_total'], str(expected))
        self.assertEqual(cf.native_profit_fields_for_json({'profit_total': None}), {'profit_total': None})
        self.assertEqual(cf.native_profit_fields_for_json({}), {})
        self.assertEqual(cf.native_profit_fields_for_json({'profit_total': Decimal('-0.000')}),
                         {'profit_total': '-0.000'})

    def test_no_global_default_str_or_raw_native_rewrite(self):
        with self.assertRaises(TypeError):
            self.worker._safe_write_json(self.root / 'unsupported.json', {'unrelated': Decimal('1.2')})
        with self.assertRaises(TypeError):
            self.worker._safe_write_json(self.root / 'unsupported.json', {'unrelated': object()})
        for value in (Decimal('NaN'), Decimal('Infinity')):
            with self.assertRaises(cf.CashflowError):
                cf.native_profit_fields_for_json({'profit_total_abs': value})

    def test_native_rounding_31_97_and_controls(self):
        for leverage in (1, 3, 7, 30, 31, 37, 75, 97, 99, 100, 1000):
            row = rounding_trade(leverage)
            report = cf.build_cashflow_evidence(legacy.exported([row]), 'Control', legacy.params())
            self.assertEqual(report['status'], 'VALID', (leverage, report['errors']))
            trade = report['trades'][0]
            self.assertEqual(Decimal(trade['stake_notional_tolerance']), Decimal('5e-9') * leverage)
            self.assertLessEqual(abs(Decimal(trade['stake_notional_delta'])), Decimal(trade['stake_notional_tolerance']))
            self.assertEqual(report['native_profit_abs_tolerance'], '0.0000001')

    def test_stake_interval_overflow_and_profit_error_still_rejected(self):
        for leverage in (31, 97, 1000):
            row = rounding_trade(leverage)
            row['stake_amount'] = str(Decimal(row['stake_amount']) + Decimal('1e-8'))
            bad = cf.build_cashflow_evidence(legacy.exported([row]), 'Control', legacy.params())
            self.assertEqual(bad['status'], 'MISMATCH')
            self.assertIn('stake_leverage_notional', bad['errors'][0]['field'])
            row = rounding_trade(leverage)
            row['profit_abs'] = str(Decimal(row['profit_abs']) + Decimal('0.00000011'))
            bad = cf.build_cashflow_evidence(legacy.exported([row]), 'Control', legacy.params())
            self.assertEqual(bad['status'], 'MISMATCH')
            self.assertIn('native_trade_mismatch', [error['code'] for error in bad['errors']])

    def test_no_guessed_order_quantity_precision(self):
        row = rounding_trade()
        row['orders'][0]['amount'] = str(Decimal(row['amount']) + Decimal('1e-12'))
        bad = cf.build_cashflow_evidence(legacy.exported([row]), 'Control', legacy.params())
        self.assertFalse(bad['valid'])
        self.assertIn('orders[0].amount', bad['errors'][0]['field'])

    def test_low_decimal_context_is_deterministic(self):
        data = legacy.exported([rounding_trade()])
        expected = cf.build_cashflow_evidence(data, 'Control', legacy.params())
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(cf.build_cashflow_evidence(data, 'Control', legacy.params()), expected)

    def test_unrelated_download_writer_and_decision_ast_unchanged(self):
        def functions(path):
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.FunctionDef)}
        before = functions(ROOT.parent / 'worker-transport/local_worker_client.py')
        after = functions(ROOT / 'local_worker_client.py')
        for name in ('_safe_write_json', '_download_url_to_file', '_prepare_research_input_artifact',
                     '_run_structured_backtest', '_decision_from_structured_backtest', '_flush_evidence_outbox',
                     'upload_evidence', '_upload_evidence_once', '_finalize_light_evidence'):
            self.assertEqual(before[name], after[name], name)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.root = Path(self.tmp.name)
        self.results = self.root / 'backtest_results'
        self.task_dir = self.results / 'quant_fabric_structured' / recovery.ORIGINAL_TASK
        self.task_dir.mkdir(parents=True)
        self.work = self.root / 'work'
        self.work.mkdir()
        self.export = self.task_dir / ('backtest-result-' + recovery.ORIGINAL_TASK + '.zip')
        params = legacy.params()
        self.strategy_raw = b'class Control: pass\n'
        params.update(strategy='Control', timeframe='5m', strategy_artifact_sha256=sha(self.strategy_raw),
                      strategy_contract_sha256='b'*64, execution_contract_sha256='c'*64,
                      research_input_artifact=dict(source_mode='hub_prepared_offline',
                                                   bundle_sha256='d'*64, manifest_sha256='e'*64))
        params['candidate_id'] = 'synthetic'
        artifact = params['research_input_artifact']
        artifact.update(artifact_id='synthetic', artifact_version='1', research_identity={'candidate_id': 'synthetic'})
        artifact_root = self.work / 'research_input_artifacts' / recovery.ORIGINAL_TASK / 'synthetic-1'
        (artifact_root / 'data').mkdir(parents=True)
        (artifact_root / 'data/rows.json').write_bytes(b'[]')
        (artifact_root / 'transport.zip').write_bytes(b'SYNTHETIC-ORIGINAL-INPUT')
        artifact['bundle_sha256'] = sha(b'SYNTHETIC-ORIGINAL-INPUT')
        manifest = dict(artifact_id='synthetic', artifact_version='1', research_identity=artifact['research_identity'],
                        components=[dict(artifact_path='data/rows.json', sha256=sha(b'[]'))])
        raw_manifest = json.dumps(manifest).encode()
        artifact['manifest_sha256'] = sha(raw_manifest)
        (artifact_root / 'manifest.json').write_bytes(raw_manifest)
        (artifact_root / '.materialization.json').write_text(json.dumps(dict(
            task_id=recovery.ORIGINAL_TASK, consumer_node='local-01', bundle_sha256=artifact['bundle_sha256'],
            manifest_sha256=artifact['manifest_sha256'], artifact_id='synthetic', artifact_version='1')))
        error_root = self.work / 'error_archive'
        error_root.mkdir()
        (error_root / ('error_2026-09-09T08-15-43_' + recovery.ORIGINAL_TASK + '.json')).write_text(json.dumps(dict(
            task_id=recovery.ORIGINAL_TASK, error='Object of type Decimal is not JSON serializable',
            timestamp='2026-09-09T08:15:43Z',
            traceback='_execute_freqtrade_min_backtest _finalize_light_evidence _safe_write_json')))
        bundle_raw = json.dumps({'exchange': {'freqtrade_version_expected': '2026.8'}}).encode()
        contract = {'bundle_sha256': sha(bundle_raw), 'freqtrade_version_expected': '2026.8'}
        contract['execution_contract_sha256'] = recovery.fingerprint(contract)
        params['deterministic_validator_metadata'] = contract
        seed = '\x00'.join((str(self.task_dir), contract['bundle_sha256'], contract['execution_contract_sha256']))
        self.metadata_root = self.results / '.qf_meta' / sha(seed.encode())[:24]
        self.metadata_root.mkdir(parents=True)
        (self.metadata_root / 'bundle.json').write_bytes(bundle_raw)
        (self.metadata_root / 'runtime_audit.json').write_text(json.dumps(dict(
            status='installed', installed_at='2026-09-09T08:15:25Z', bundle_sha256=contract['bundle_sha256'],
            contract_sha256=contract['execution_contract_sha256'], freqtrade_version='2026.8',
            network_block='ccxt_sync_and_async_fetch_for_binanceusdm')))
        self.native_data = json.loads(native_json())
        self.native_data['strategy']['Control'].update(strategy_name='Control', timeframe='5m',
            timerange=params['timerange'], backtest_run_start_ts=int(recovery.START + 2),
            backtest_run_end_ts=int(recovery.END))
        self.native_config = dict(trading_mode='futures', stake_currency='USDT', stake_amount=params['stake_amount'],
                                  exchange={'pair_whitelist': [params['pair']]})
        with zipfile.ZipFile(self.export, 'w') as archive:
            archive.writestr(self.export.stem + '.json', json.dumps(self.native_data))
            archive.writestr(self.export.stem + '_config.json', json.dumps(self.native_config))
            archive.writestr(self.export.stem + '_Control.py', self.strategy_raw)
        self.export.with_suffix('.meta.json').write_text(json.dumps({'Control': dict(
            run_id='f'*64, timeframe='5m', backtest_start_time=int(recovery.START + 2))}))
        os.utime(self.export, (recovery.END - 1, recovery.END - 1))
        self.request = dict(schema_version=recovery.SCHEMA, operation='inventory',
                            original_custody=dict(recovery.ORIGINAL, runtime_instance_id='SYNTHETIC-104'),
                            original_params=params, original_params_sha256=recovery.fingerprint(params),
                            original_identity=dict(strategy_artifact_sha256=params['strategy_artifact_sha256'],
                                strategy_contract_sha256='b'*64, execution_contract_sha256='c'*64,
                                input_bundle_sha256=artifact['bundle_sha256'], input_manifest_sha256=artifact['manifest_sha256']), strategy='Control')
        self.audit_pins = self.run_recovery(self.request)['original_exports'][0]['local_audit_pins']

    def tearDown(self):
        self.tmp.cleanup()

    def recover_request(self):
        request = copy.deepcopy(self.request)
        request.update(operation='recover', export_basename=self.export.name, export_sha256=sha(self.export.read_bytes()),
                       local_audit_pins=self.audit_pins)
        return request

    def run_recovery(self, request):
        return recovery.recover_original_export(request, self.results, 'local-01', self.work)

    def test_inventory_exact_directory_then_hash_pinned_recovery(self):
        protected = self.results / 'protected_OOS.json'
        protected.write_bytes(b'NEVER-READ')
        original = self.export.read_bytes()
        inventory = self.run_recovery(self.request)
        self.assertEqual(len(inventory['original_exports']), 1)
        self.assertEqual(inventory['structured_backtest_result'], {})
        self.assertNotIn('source_bodies_base64', inventory['original_exports'][0]['original_execution_audit'])
        recovered = self.run_recovery(self.recover_request())
        self.assertEqual(recovered['original_export_raw'], original)
        self.assertEqual(recovered['original_export_sha256'], sha(original))
        self.assertEqual(self.export.read_bytes(), original)
        self.assertEqual(recovered['original_custody']['worker_version'], '1.1.23.104')
        self.assertEqual(recovered['original_identity'], self.request['original_identity'])

    def test_path_or_identity_changes_fail_before_read(self):
        changes = []
        for key in ('claim_id', 'task_id', 'result_sha256', 'worker_source_sha256', 'worker_version'):
            request = copy.deepcopy(self.request)
            request['original_custody'][key] = 'OTHER'
            changes.append(request)
        request = copy.deepcopy(self.request)
        request['path'] = '/protected/OOS'
        changes.append(request)
        request = self.recover_request()
        request['export_basename'] = '../protected_OOS.json'
        changes.append(request)
        request = copy.deepcopy(self.request)
        request['original_params']['fee'] = 0
        changes.append(request)
        request = copy.deepcopy(self.request)
        request['original_identity']['execution_contract_sha256'] = 'f'*64
        changes.append(request)
        for request in changes:
            with patch.object(recovery, 'read_original', side_effect=AssertionError('must not read')):
                with self.assertRaises(recovery.RecoveryError):
                    self.run_recovery(request)

    def test_wrong_export_hash_and_wrong_strategy_rejected(self):
        request = self.recover_request()
        request['export_sha256'] = '0'*64
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_export_hash_mismatch$'):
            self.run_recovery(request)
        data = copy.deepcopy(self.native_data)
        data['strategy']['Wrong'] = data['strategy'].pop('Control')
        with zipfile.ZipFile(self.export, 'w') as archive:
            archive.writestr(self.export.stem + '.json', json.dumps(data))
            archive.writestr(self.export.stem + '_config.json', json.dumps(self.native_config))
            archive.writestr(self.export.stem + '_Control.py', self.strategy_raw)
        os.utime(self.export, (recovery.END - 1, recovery.END - 1))
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_native_execution_dimensions_mismatch$'):
            self.run_recovery(self.recover_request())

    def test_symlink_hardlink_timestamp_and_size_exclusions(self):
        request = self.recover_request()
        target = self.root / 'protected'
        target.write_bytes(b'NO')
        self.export.unlink()
        self.export.symlink_to(target)
        with self.assertRaisesRegex(recovery.RecoveryError, '^recovery_link_forbidden$'):
            self.run_recovery(request)
        self.export.unlink()
        os.link(target, self.export)
        with self.assertRaisesRegex(recovery.RecoveryError, '^recovery_regular_single_link_file_required$'):
            self.run_recovery(request)
        self.export.unlink()
        self.export.write_bytes(b'oversized')
        with self.assertRaisesRegex(recovery.RecoveryError, '^recovery_export_outside_original_execution$'):
            self.run_recovery(request)
        os.utime(self.export, (recovery.END, recovery.END))
        with patch.object(recovery, 'MAX_EXPORT_BYTES', 2):
            with self.assertRaisesRegex(recovery.RecoveryError, '^recovery_export_byte_limit$'):
                self.run_recovery(request)

    def test_bounded_inventory_and_redacted_errors(self):
        for index in range(65):
            (self.task_dir / ('ignored-' + str(index))).touch()
        with self.assertRaisesRegex(recovery.RecoveryError, '^recovery_inventory_entry_limit$'):
            self.run_recovery(self.request)
        with patch.object(recovery, 'read_original', side_effect=OSError('secret-token=DO-NOT-EMIT')):
            with self.assertRaises(recovery.RecoveryError) as caught:
                self.run_recovery(self.recover_request())
        self.assertNotIn('secret', str(caught.exception))

    def handler_worker(self, task_id='SYNTHETIC-RECOVERY'):
        instance = worker.LocalWorker.__new__(worker.LocalWorker)
        instance.node_id = 'local-01'
        instance.work_dir = self.work
        instance.evidence_dir = self.root / 'evidence'
        instance.evidence_dir.mkdir(exist_ok=True)
        instance._freqtrade_layout = Mock(return_value={'backtest_results_path': self.results})
        instance._runtime_source_hash = sha((ROOT / 'local_worker_client.py').read_bytes())
        instance._runtime_instance_id = 'SYNTHETIC-105'
        instance._local_package_identity = Mock(return_value={'worker_version': '1.1.23.105'})
        instance._autonomy_fields = Mock(return_value={})
        instance._run_structured_backtest = Mock(side_effect=AssertionError('no rerun'))
        instance._run_process = Mock(side_effect=AssertionError('no engine'))
        instance.config = {'current_task': task_id, 'upload_max_retries': 1}
        instance._current_claim_context = dict(task_id=task_id, claim_id='SYNTHETIC-CLAIM-' + task_id,
                                              lease_token='SYNTHETIC-LEASE-NOT-FOR-EVIDENCE',
                                              worker_generation=instance._runtime_instance_id)
        instance._active_task_state_path = self.work / 'active_task_state.json'
        instance._write_runtime_identity = Mock()
        instance.logger = Mock()
        instance.load_valve = Mock()
        instance.load_valve.current_mode.value = 'idle'
        return instance

    def handler_task(self, instance, request=None):
        return dict(instance._current_claim_context,
                    task_type='freqtrade_original_export_recovery',
                    params=self.recover_request() if request is None else request)

    def test_actual_handler_writer_and_upload_preserve_old_identity_no_engine(self):
        instance = self.handler_worker()
        original = self.export.read_bytes()
        uploaded = []
        def upload(task, path, kind):
            uploaded.append((task, Path(path).read_bytes(), kind))
            return {'status': 'stored', 'file_id': 'SYNTHETIC:' + str(len(uploaded))}
        instance.upload_evidence = upload
        result = instance.execute_task(self.handler_task(instance))
        self.assertEqual(result['status'], 'success')
        self.assertEqual(uploaded[0][1], original)
        self.assertEqual(uploaded[0][0], 'SYNTHETIC-RECOVERY')
        self.assertEqual(uploaded[0][2], 'freqtrade_original_export_archive')
        evidence = json.loads(Path(result['evidence_file']).read_bytes())
        self.assertFalse(evidence['economic_rerun'])
        self.assertEqual(evidence['original_custody']['worker_version'], '1.1.23.104')
        self.assertEqual(evidence['original_custody']['result_commit_sequence'], 2566)
        self.assertEqual(evidence['recovery_worker_identity']['worker_version'], '1.1.23.105')
        self.assertEqual(evidence['accounting_status'], 'VALID')
        self.assertEqual(evidence['recovery_maintenance_claim'], {
            'task_id': 'SYNTHETIC-RECOVERY', 'claim_id': 'SYNTHETIC-CLAIM-SYNTHETIC-RECOVERY',
            'worker_generation': 'SYNTHETIC-105'})
        self.assertNotIn('SYNTHETIC-LEASE-NOT-FOR-EVIDENCE', json.dumps(evidence))
        self.assertEqual(self.export.read_bytes(), original)
        instance._run_process.assert_not_called()
        instance._run_structured_backtest.assert_not_called()

    def test_r2_original_task_rejected_before_recovery_read_or_upload(self):
        for operation in ('inventory', 'recover'):
            instance = self.handler_worker(recovery.ORIGINAL_TASK)
            task = self.handler_task(instance, self.request if operation == 'inventory' else self.recover_request())
            instance.upload_evidence = Mock(side_effect=AssertionError('no upload'))
            with patch.object(recovery, 'recover_original_export', side_effect=AssertionError('no read')) as read:
                result = instance.execute_task(task)
            self.assertEqual(result['details']['failure_reason'], 'recovery_new_task_required')
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['evidence_count'], 0)
            self.assertFalse(result['details']['recovery_read_started'])
            read.assert_not_called()
            instance._freqtrade_layout.assert_not_called()
            instance.upload_evidence.assert_not_called()

    def test_r2_claim_generation_and_actual_context_required_before_reads(self):
        cases = ('missing_task', 'missing_context', 'wrong_type', 'wrong_task', 'wrong_current_task',
                 'wrong_params', 'old_claim', 'old_generation', 'current_equals_original_generation',
                 'missing_claim', 'missing_lease', 'missing_generation',
                 'task_claim_mismatch', 'task_lease_mismatch', 'task_generation_mismatch', 'context_task_mismatch')
        for case in cases:
            with self.subTest(case=case):
                instance = self.handler_worker()
                task = self.handler_task(instance)
                request = task['params']
                if case == 'missing_task':
                    task = None
                elif case == 'missing_context':
                    instance._current_claim_context = {}
                elif case == 'wrong_type':
                    task['task_type'] = 'freqtrade_min_backtest'
                elif case == 'wrong_task':
                    task['task_id'] = 'OTHER'
                elif case == 'wrong_current_task':
                    instance.config['current_task'] = 'OTHER'
                elif case == 'wrong_params':
                    task['params'] = {}
                elif case == 'old_claim':
                    task['claim_id'] = instance._current_claim_context['claim_id'] = recovery.ORIGINAL['claim_id']
                elif case == 'old_generation':
                    task['worker_generation'] = instance._current_claim_context['worker_generation'] = 'SYNTHETIC-104'
                elif case == 'current_equals_original_generation':
                    request['original_custody']['runtime_instance_id'] = 'SYNTHETIC-105'
                elif case.startswith('missing_'):
                    key = {'missing_claim': 'claim_id', 'missing_lease': 'lease_token',
                           'missing_generation': 'worker_generation'}[case]
                    task[key] = instance._current_claim_context[key] = ''
                elif case.startswith('task_'):
                    key = {'task_claim_mismatch': 'claim_id', 'task_lease_mismatch': 'lease_token',
                           'task_generation_mismatch': 'worker_generation'}[case]
                    task[key] = 'OTHER'
                else:
                    instance._current_claim_context['task_id'] = 'OTHER'
                instance.upload_evidence = Mock(side_effect=AssertionError('no upload'))
                with patch.object(recovery, 'recover_original_export', side_effect=AssertionError('no read')) as read:
                    result = instance._execute_freqtrade_original_export_recovery('SYNTHETIC-RECOVERY', request, task=task)
                self.assertEqual(result['status'], 'failed')
                self.assertEqual(result['evidence_count'], 0)
                self.assertNotIn('SYNTHETIC-LEASE', json.dumps(result))
                read.assert_not_called()
                instance._freqtrade_layout.assert_not_called()
                instance.upload_evidence.assert_not_called()

    def actual_upload_worker(self, task_id, submitted):
        instance = self.handler_worker(task_id)
        instance.immunity = Mock()
        instance.immunity.is_duplicate_evidence.side_effect = lambda path: sha(Path(path).read_bytes()) in submitted
        instance.immunity.validate_evidence.return_value = True
        instance.immunity.mark_evidence_submitted.side_effect = lambda path: submitted.add(sha(Path(path).read_bytes()))
        instance.hub_valve = Mock()
        instance.hub_valve.should_push.return_value = True
        instance._upload_evidence_once = Mock(return_value={'status': 'stored', 'file_id': 'SYNTHETIC-HUB-RECEIPT'})
        return instance

    def test_r2_actual_cross_task_duplicate_archive_is_not_complete(self):
        submitted = set()
        first = self.actual_upload_worker('SYNTHETIC-RECOVERY-FIRST', submitted)
        first_result = first.execute_task(self.handler_task(first))
        self.assertEqual(first_result['status'], 'success')
        self.assertEqual(first._upload_evidence_once.call_count, 2)
        second = self.actual_upload_worker('SYNTHETIC-RECOVERY-SECOND', submitted)
        result = second.execute_task(self.handler_task(second))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['details']['failure_reason'], 'original_archive_current_claim_receipt_missing')
        self.assertEqual(result['details']['original_archive_upload'],
                         {'status': 'skipped_duplicate', 'evidence_id': 'duplicate_local'})
        self.assertEqual(second._upload_evidence_once.call_count, 1)
        self.assertEqual(second._upload_evidence_once.call_args.args[0], 'SYNTHETIC-RECOVERY-SECOND')
        self.assertEqual(second._upload_evidence_once.call_args.args[2], 'freqtrade_original_export_recovery')
        evidence = json.loads(Path(result['evidence_file']).read_bytes())
        self.assertEqual(evidence['result_status'], 'partial')
        self.assertFalse(evidence['status_ok'])
        self.assertEqual(evidence['recovery_maintenance_claim']['claim_id'], second._current_claim_context['claim_id'])

    def test_r2_final_evidence_local_duplicate_is_not_complete(self):
        instance = self.actual_upload_worker('SYNTHETIC-RECOVERY', set())
        instance.immunity.is_duplicate_evidence.side_effect = lambda path: Path(path).suffix == '.json'
        result = instance.execute_task(self.handler_task(instance, self.request))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['details']['failure_reason'], 'recovery_evidence_current_claim_receipt_missing')
        self.assertEqual(json.loads(Path(result['evidence_file']).read_bytes())['result_status'], 'partial')
        instance._upload_evidence_once.assert_not_called()

    def test_r2_failed_archive_cause_preserved_when_final_evidence_deduplicated(self):
        instance = self.actual_upload_worker('SYNTHETIC-RECOVERY', set())
        instance.immunity.is_duplicate_evidence.side_effect = lambda path: True
        result = instance.execute_task(self.handler_task(instance))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['details']['failure_reason'], 'original_archive_current_claim_receipt_missing')
        instance._upload_evidence_once.assert_not_called()

    def test_r2_duplicate_sentinels_never_count_as_receipts(self):
        for upload in ({'status': 'skipped_duplicate', 'file_id': 'prior'},
                       {'status': 'stored', 'evidence_id': 'duplicate_local'},
                       {'status': 'stored', 'file_id': 'duplicate_local'},
                       {'status': 'queued_outbox'}, None, {}):
            self.assertFalse(worker.LocalWorker._original_export_recovery_upload_ok(upload))
        self.assertTrue(worker.LocalWorker._original_export_recovery_upload_ok({'status': 'stored', 'file_id': 'receipt'}))

    def test_original_audit_tamper_runtime_or_input_rejected(self):
        request = self.recover_request()
        audit_path = self.metadata_root / 'runtime_audit.json'
        before = audit_path.read_bytes()
        audit = json.loads(before)
        audit['freqtrade_version'] = 'CURRENT-INSTALL'
        audit_path.write_text(json.dumps(audit))
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_native_runtime_version_mismatch$'):
            self.run_recovery(request)
        audit_path.write_bytes(before)
        audit['freqtrade_version'] = '2026.8'
        audit['untrusted_extra'] = 'changed'
        audit_path.write_text(json.dumps(audit))
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_local_audit_pin_mismatch$'):
            self.run_recovery(request)
        audit_path.write_bytes(before)
        component = self.work / 'research_input_artifacts' / recovery.ORIGINAL_TASK / 'synthetic-1/data/rows.json'
        component.write_bytes(b'[1]')
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_input_component_hash_mismatch$'):
            self.run_recovery(request)

    def test_missing_error_or_native_metadata_no_timestamp_only_fallback(self):
        request = self.recover_request()
        error = self.work / 'error_archive' / ('error_2026-09-09T08-15-43_' + recovery.ORIGINAL_TASK + '.json')
        original = error.read_bytes()
        error.unlink()
        with self.assertRaisesRegex(recovery.RecoveryError, '^original_local_task_error_missing_or_ambiguous$'):
            self.run_recovery(request)
        error.write_bytes(original)
        self.export.with_suffix('.meta.json').unlink()
        with self.assertRaises(recovery.RecoveryError):
            self.run_recovery(request)

    def test_embedded_strategy_hash_and_native_config_match_original(self):
        for kind in ('strategy', 'config'):
            with zipfile.ZipFile(self.export, 'w') as archive:
                archive.writestr(self.export.stem + '.json', json.dumps(self.native_data))
                config = dict(self.native_config, stake_amount=999) if kind == 'config' else self.native_config
                archive.writestr(self.export.stem + '_config.json', json.dumps(config))
                archive.writestr(self.export.stem + '_Control.py', b'OTHER' if kind == 'strategy' else self.strategy_raw)
            os.utime(self.export, (recovery.END - 1, recovery.END - 1))
            code = 'original_embedded_strategy_hash_mismatch' if kind == 'strategy' else 'original_native_config_economics_mismatch'
            with self.assertRaisesRegex(recovery.RecoveryError, '^' + code + '$'):
                self.run_recovery(self.recover_request())

    def test_official_2026_8_native_timestamp_filename_in_exact_task_directory(self):
        old_meta = self.export.with_suffix('.meta.json').read_bytes()
        self.export.with_suffix('.meta.json').unlink()
        self.export.unlink()
        self.export = self.task_dir / 'backtest-result-2026-09-09_08-15-40.zip'
        with zipfile.ZipFile(self.export, 'w') as archive:
            archive.writestr(self.export.stem + '.json', json.dumps(self.native_data))
            archive.writestr(self.export.stem + '_config.json', json.dumps(self.native_config))
            archive.writestr(self.export.stem + '_Control.py', self.strategy_raw)
        self.export.with_suffix('.meta.json').write_bytes(old_meta)
        os.utime(self.export, (recovery.END - 1, recovery.END - 1))
        inventory = self.run_recovery(self.request)
        self.assertEqual(inventory['original_exports'][0]['basename'], self.export.name)
        self.audit_pins = inventory['original_exports'][0]['local_audit_pins']
        self.assertEqual(self.run_recovery(self.recover_request())['original_export_sha256'], sha(self.export.read_bytes()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
