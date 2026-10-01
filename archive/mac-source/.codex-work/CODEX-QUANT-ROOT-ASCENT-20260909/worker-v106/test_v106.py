"""Private synthetic source/audit diagnostics; no live/original research reads."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import qf_original_export_recovery as recovery
import qf_original_export_audit as audit
import qf_research_cashflow as cashflow
import local_worker_client as worker

spec = importlib.util.spec_from_file_location('v105_fixtures_read_only', ROOT.parent/'worker-v105/test_v105.py')
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
sys.path.insert(0, str(ROOT))
old_native_json = previous.native_json


def realistic_native_json(zero=False):
    native = json.loads(old_native_json(zero))
    native['strategy']['Control'].update(stake_amount=40, max_open_trades=1,
        max_open_trades_setting=1, starting_balance=10000)
    return json.dumps(native).encode()


# Only this private module's synthetic factory changes; sealed files do not.
previous.native_json = realistic_native_json


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.f = previous.RecoveryTests()
        original = tempfile.TemporaryDirectory
        with patch.object(tempfile, 'TemporaryDirectory', lambda *a, **kw: original(dir=ROOT)):
            self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.f.request['original_params']['max_open_trades'] = 1
        self.f.request['original_params_sha256'] = recovery.fingerprint(self.f.request['original_params'])
        old = self.f.export
        self.f.export = old.parent/'backtest-result-2026-09-09_08-15-40.zip'
        old.with_suffix('.meta.json').rename(self.f.export.with_suffix('.meta.json'))
        old.unlink()
        self.write_zip()
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        self.artifact_root = self.f.work/'research_input_artifacts'/recovery.ORIGINAL_TASK/'synthetic-1'
        self.paths = {
            'input_manifest': self.artifact_root/'manifest.json',
            'input_materialization': self.artifact_root/'.materialization.json',
            'input_bundle': self.artifact_root/'transport.zip',
            'input_component': self.artifact_root/'data/rows.json',
            'metadata_bundle': self.f.metadata_root/'bundle.json',
            'metadata_runtime_audit': self.f.metadata_root/'runtime_audit.json',
            'export_metadata': self.f.export.with_suffix('.meta.json'),
            'local_task_error': self.f.work/'error_archive'/('error_2026-09-09T08-15-43_'+recovery.ORIGINAL_TASK+'.json'),
        }

    def write_zip(self, omit=None, config=None):
        with zipfile.ZipFile(self.f.export, 'w') as archive:
            archive.writestr(self.f.export.stem+'.json', json.dumps(self.f.native_data))
            if omit != 'native_config':
                archive.writestr(self.f.export.stem+'_config.json', json.dumps(config or self.f.native_config))
            if omit != 'embedded_strategy':
                archive.writestr(self.f.export.stem+'_Control.py', self.f.strategy_raw)
        os.utime(self.f.export, (recovery.END-1, recovery.END-1))

    def fail(self, request=None):
        with self.assertRaises(recovery.RecoveryError) as caught:
            self.f.run_recovery(request or self.f.request)
        error = caught.exception
        self.assertIsNotNone(error.diagnostic)
        raw = json.dumps(error.diagnostic)
        self.assertNotIn(str(self.f.root), raw)
        self.assertNotIn('SECRET', raw)
        self.assertNotIn('traceback', raw)
        self.assertFalse(error.diagnostic['audit_validated'])
        self.assertFalse(error.diagnostic['recovery_allowed'])
        return error

    def test_successful_inventory_and_recovery_unchanged(self):
        original = self.f.export.read_bytes()
        inventory = self.f.run_recovery(self.f.request)
        self.assertEqual(len(inventory['original_exports']), 1)
        self.assertNotIn('recovery_diagnostic', inventory)
        self.assertNotIn('diagnostic_inventory', inventory)
        self.assertNotIn('source_bodies_base64', inventory['original_exports'][0]['original_execution_audit'])
        recovered = self.f.run_recovery(self.f.recover_request())
        self.assertEqual(recovered['original_export_raw'], original)
        self.assertEqual(recovered['original_export_sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.f.export.read_bytes(), original)

    def test_each_missing_retained_file_has_exact_role_and_errno(self):
        for role, path in self.paths.items():
            if role == 'local_task_error':
                continue
            with self.subTest(role=role):
                raw = path.read_bytes(); path.unlink()
                try:
                    error = self.fail()
                    self.assertEqual(error.code, 'original_export_'+role+'_file_not_found')
                    self.assertEqual(error.diagnostic['stage'], 'source_read')
                    self.assertEqual(error.diagnostic['source_role'], role)
                    self.assertEqual(error.diagnostic['exception_class'], 'FileNotFoundError')
                    self.assertEqual(error.diagnostic['errno'], 2)
                    self.assertEqual(len(error.diagnostic_inventory), 1)
                    item = error.diagnostic_inventory[0]
                    self.assertEqual(item['basename'], self.f.export.name)
                    self.assertEqual(item['sha256'], hashlib.sha256(self.f.export.read_bytes()).hexdigest())
                    self.assertEqual(set(item), {'basename','bytes','sha256','discovery_only','audit_validated','recovery_allowed'})
                    self.assertTrue(item['discovery_only'])
                    self.assertFalse(item['audit_validated']); self.assertFalse(item['recovery_allowed'])
                finally:
                    path.write_bytes(raw)

    def test_missing_original_error_keeps_explicit_validation_code(self):
        self.paths['local_task_error'].unlink()
        error = self.fail()
        self.assertEqual(error.code, 'original_local_task_error_missing_or_ambiguous')
        self.assertEqual(error.diagnostic['source_role'], 'local_task_error')
        self.assertEqual(error.diagnostic['stage'], 'source_select')

    def test_missing_original_directory_has_no_candidate(self):
        self.f.task_dir.rename(self.f.root/'retained-no-scan')
        error = self.fail()
        self.assertEqual(error.diagnostic['stage'], 'directory_validation')
        self.assertEqual(error.diagnostic['exception_class'], 'FileNotFoundError')
        self.assertEqual(error.diagnostic_inventory, [])

    def test_bad_json_and_encoding_roles_are_redacted(self):
        for raw, expected in ((b'{SECRET', 'JSONDecodeError'), (b'\xffSECRET', 'UnicodeError')):
            self.paths['metadata_runtime_audit'].write_bytes(raw)
            error = self.fail()
            self.assertEqual(error.diagnostic['stage'], 'source_parse')
            self.assertEqual(error.diagnostic['source_role'], 'metadata_runtime_audit')
            self.assertEqual(error.diagnostic['exception_class'], expected)

    def test_timestamp_parse_is_not_hidden_or_echoed(self):
        path = self.paths['metadata_runtime_audit']
        value = json.loads(path.read_bytes()); value['installed_at'] = 'SECRET_INVALID_TIME'
        path.write_text(json.dumps(value))
        error = self.fail()
        self.assertEqual(error.diagnostic['source_role'], 'metadata_runtime_audit')
        self.assertEqual(error.diagnostic['exception_class'], 'ValueError')

    def test_missing_zip_members_have_finite_key_missing_code(self):
        for role in ('native_config', 'embedded_strategy'):
            self.write_zip(omit=role)
            error = self.fail()
            self.assertEqual(error.code, 'original_export_'+role+'_key_missing')
            self.assertEqual(error.diagnostic['stage'], 'zip_member_read')
            self.assertEqual(error.diagnostic['source_role'], role)
            self.assertEqual(error.diagnostic['exception_class'], 'KeyError')

    def test_decimal_resolved_setting_error_reports_role(self):
        self.f.native_data['strategy']['Control']['stake_amount'] = 'SECRET_NOT_DECIMAL'
        self.write_zip()
        error = self.fail()
        self.assertEqual(error.code, 'original_export_invalid_decimal')
        self.assertEqual(error.diagnostic['source_role'], 'native_resolved_settings')
        self.assertEqual(error.diagnostic['exception_class'], 'CashflowError')

    def test_original_config_overrides_do_not_impersonate_resolved_settings(self):
        self.write_zip(config=dict(self.f.native_config, stake_amount=0, max_open_trades=0, fee=0))
        inventory = self.f.run_recovery(self.f.request)
        binding = inventory['original_exports'][0]['original_execution_audit']
        self.assertEqual(binding['native_config_scope'], 'original_config_before_cli_overrides')
        self.assertEqual(binding['native_execution_settings']['stake_amount'], '40')
        self.assertEqual(binding['native_execution_settings']['max_open_trades_setting'], '1')
        self.f.audit_pins = inventory['original_exports'][0]['local_audit_pins']
        recovered = self.f.run_recovery(self.f.recover_request())
        cash = cashflow.build_cashflow_evidence(recovered['export_data'], 'Control', recovered['original_params'])
        self.assertEqual(cash['status'], 'VALID')
        self.assertEqual(cash['trades'][0]['fee_open_rate'], '0.0005')

    def test_resolved_setting_not_pair_capped_max_and_balance_observed_not_fabricated(self):
        self.f.request['original_params'].update(max_open_trades=7, initial_balance=1000)
        self.f.request['original_params_sha256'] = recovery.fingerprint(self.f.request['original_params'])
        self.f.native_data['strategy']['Control'].update(max_open_trades=1, max_open_trades_setting=7)
        self.write_zip(config=dict(self.f.native_config, stake_amount=0, max_open_trades=0))
        binding = self.f.run_recovery(self.f.request)['original_exports'][0]['original_execution_audit']
        settings = binding['native_execution_settings']
        self.assertEqual(settings['max_open_trades'], '1')
        self.assertEqual(settings['max_open_trades_setting'], '7')
        self.assertEqual(settings['starting_balance'], '10000')
        self.assertEqual(settings['requested_initial_balance'], '1000')
        self.assertFalse(settings['starting_balance_matches_requested'])
        json.dumps(binding, allow_nan=False)

    def test_wrong_resolved_setting_or_missing_native_field_remains_rejected(self):
        original = copy.deepcopy(self.f.native_data)
        for field in ('stake_amount', 'max_open_trades_setting'):
            self.f.native_data = copy.deepcopy(original)
            self.f.native_data['strategy']['Control'][field] = 999
            self.write_zip()
            error = self.fail()
            self.assertEqual(error.code, 'original_native_resolved_settings_mismatch')
            self.assertEqual(error.diagnostic['source_role'], 'native_resolved_settings')
        self.f.native_data = copy.deepcopy(original)
        del self.f.native_data['strategy']['Control']['starting_balance']
        self.write_zip()
        self.assertEqual(self.fail().code, 'original_resolved_setting_missing')

    def test_original_config_market_and_embedded_strategy_still_fail_closed(self):
        self.write_zip(config=dict(self.f.native_config, trading_mode='spot'))
        self.assertEqual(self.fail().code, 'original_native_config_identity_mismatch')
        self.f.strategy_raw = b'CHANGED'
        self.write_zip()
        self.assertEqual(self.fail().code, 'original_embedded_strategy_hash_mismatch')

    def test_recovery_preserves_balance_mismatch_and_actual_fee_accounting(self):
        self.f.request['original_params']['initial_balance'] = 1000
        self.f.request['original_params_sha256'] = recovery.fingerprint(self.f.request['original_params'])
        self.write_zip(config=dict(self.f.native_config, stake_amount=0, max_open_trades=0, fee=0))
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        instance = self.f.handler_worker()
        instance._runtime_instance_id = 'SYNTHETIC-106'
        instance._current_claim_context['worker_generation'] = instance._runtime_instance_id
        instance._local_package_identity = Mock(return_value={'worker_version':'1.1.23.106'})
        instance.upload_evidence = Mock(return_value={'status':'stored','file_id':'SYNTHETIC'})
        request = self.f.recover_request()
        before = copy.deepcopy(request)
        result = instance.execute_task(self.f.handler_task(instance, request))
        self.assertEqual(result['status'], 'success')
        body = json.loads(Path(result['evidence_file']).read_bytes())
        settings = body['original_execution_audit']['native_execution_settings']
        self.assertEqual(settings['starting_balance'], '10000')
        self.assertFalse(settings['starting_balance_matches_requested'])
        self.assertEqual(body['accounting_status'], 'VALID')
        self.assertEqual(before, request)
        self.assertFalse(any(body['promotion_decision'].values()))
        instance._run_process.assert_not_called()

    def test_wrong_actual_trade_fee_is_not_replaced_by_base_or_task_fee(self):
        self.f.native_data['strategy']['Control']['trades'][0]['fee_open'] = '0.0009'
        self.write_zip(config=dict(self.f.native_config, fee=0.0005))
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        recovered = self.f.run_recovery(self.f.recover_request())
        report = cashflow.build_cashflow_evidence(recovered['export_data'], 'Control', recovered['original_params'])
        self.assertNotEqual(report['status'], 'VALID')
        self.assertEqual(recovered['export_data']['strategy']['Control']['trades'][0]['fee_open'], '0.0009')

    def test_permission_and_programming_errors_never_echo_messages(self):
        for injected, expected, errno in ((PermissionError(13, 'SECRET C:\\protected'), 'PermissionError', 13),
                (NameError('SECRET unknown name'), 'NameError', None),
                (KeyError('SECRET missing key'), 'KeyError', None),
                (RuntimeError('SECRET raw message'), 'Exception', None)):
            with patch.object(audit, 'read_original', side_effect=injected) as read:
                error = self.fail()
            self.assertEqual(error.diagnostic['source_role'], 'local_task_error')
            self.assertEqual(error.diagnostic['exception_class'], expected)
            self.assertEqual(error.diagnostic['errno'], errno)
            self.assertEqual(read.call_count, 1)

    def test_future_or_link_export_has_no_diagnostic_inventory(self):
        os.utime(self.f.export, (recovery.END+100, recovery.END+100))
        error = self.fail()
        self.assertEqual(error.code, 'recovery_export_outside_original_execution')
        self.assertEqual(error.diagnostic_inventory, [])
        self.f.export.unlink()
        target = self.f.root/'never-read'; target.write_bytes(b'SECRET')
        self.f.export.symlink_to(target)
        error = self.fail()
        self.assertEqual(error.code, 'recovery_link_forbidden')
        self.assertEqual(error.diagnostic_inventory, [])

    def test_recover_failure_never_exposes_diagnostic_inventory(self):
        request = self.f.recover_request()
        self.paths['metadata_bundle'].unlink()
        error = self.fail(request)
        self.assertEqual(error.diagnostic_inventory, [])

    def test_real_handler_failure_writer_is_failed_no_archive_no_engine(self):
        instance = self.f.handler_worker()
        instance._runtime_instance_id = 'SYNTHETIC-106'
        instance._current_claim_context['worker_generation'] = instance._runtime_instance_id
        instance._local_package_identity = Mock(return_value={'worker_version': '1.1.23.106'})
        instance._runtime_source_hash = hashlib.sha256((ROOT/'local_worker_client.py').read_bytes()).hexdigest()
        uploads = []
        instance.upload_evidence = lambda task, path, kind: uploads.append(kind) or {'status':'stored','file_id':'SYNTHETIC'}
        self.paths['metadata_bundle'].unlink()
        result = instance.execute_task(self.f.handler_task(instance, self.f.request))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(uploads, ['freqtrade_original_export_recovery'])
        body = json.loads(Path(result['evidence_file']).read_bytes())
        self.assertFalse(body['status_ok']); self.assertFalse(body['economic_rerun'])
        self.assertEqual(body['structured_backtest_result'], {})
        self.assertNotIn('original_exports', body)
        self.assertEqual(body['recovery_diagnostic']['source_role'], 'metadata_bundle')
        self.assertFalse(body['diagnostic_inventory'][0]['recovery_allowed'])
        instance._run_process.assert_not_called(); instance._run_structured_backtest.assert_not_called()

    def test_cashflow_and_worker_nonrecovery_methods_unchanged(self):
        self.assertEqual((ROOT/'qf_research_cashflow.py').read_bytes(),
                         (ROOT.parent/'worker-v105/qf_research_cashflow.py').read_bytes())
        def methods(path):
            cls = next(n for n in ast.parse(path.read_bytes()).body
                       if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
            return {n.name: ast.dump(n, include_attributes=False) for n in cls.body if isinstance(n, ast.FunctionDef)}
        before = methods(ROOT.parent/'worker-v105/local_worker_client.py')
        after = methods(ROOT/'local_worker_client.py')
        self.assertEqual(set(before), set(after))
        self.assertEqual({n for n in before if before[n] != after[n]}, {'_execute_freqtrade_original_export_recovery'})


if __name__ == '__main__':
    unittest.main()
