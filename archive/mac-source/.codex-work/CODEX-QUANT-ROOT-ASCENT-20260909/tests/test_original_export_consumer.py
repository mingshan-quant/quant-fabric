"""Synthetic Worker writer -> pure Hub replay -> real canonical custody tests.

Run with python3 -B -m unittest discover -s <this directory>
    -p test_original_export_consumer.py -v
No production/remote paths or original research exports are read.
"""
import base64
import copy
from decimal import Decimal
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

BASE = Path(__file__).resolve().parents[1]
SCRATCH = Path(__file__).resolve().parent / 'consumer-test-fixtures'
sys.dont_write_bytecode = True


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Reuse the v106 module's realistic original-source factory, not its tests.
# Its private in-memory adaptation adds official resolved native fields; all
# temporary files are redirected below SCRATCH and neither sealed package changes.
v106_fixture = load('consumer_private_v106_fixture', BASE / 'worker-v106/test_v106.py')
fixture = v106_fixture.previous
sys.path.insert(0, str(BASE / 'candidate'))
import original_export_consumer as subject
import original_export_custody as custody

SOURCE_PINS = {name: hashlib.sha256((BASE / 'candidate' / name).read_bytes()).hexdigest()
               for name in ('original_export_consumer.py', 'original_export_custody.py')}
WORKER_PINS = {str(Path(directory)/name): hashlib.sha256((BASE/directory/name).read_bytes()).hexdigest()
               for directory, version in (('worker-v105', '105'), ('worker-v106', '106'))
               for name in ('local_worker_client.py', 'qf_research_cashflow.py',
                            'local-worker-client_windows_v1_v'+version+'.zip', 'HANDOFF.md', 'CAS_RECEIPT.json')}


class Consumer(unittest.TestCase):
    def setUp(self):
        original_temp = tempfile.TemporaryDirectory

        def private_temp(*args, **kwargs):
            kwargs['dir'] = SCRATCH
            return original_temp(*args, **kwargs)

        self.f = fixture.RecoveryTests()
        with patch.object(tempfile, 'TemporaryDirectory', private_temp):
            self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.root = self.f.root
        self.old_identity = dict(version='1.1.23.104', source_hash=fixture.recovery.ORIGINAL['worker_source_sha256'],
                                package_hash=fixture.recovery.ORIGINAL['worker_package_sha256'],
                                manifest_identity_hash='c'*64)
        params = self.f.request['original_params']
        params.update(strategy_class='Control', max_open_trades=1, initial_balance=1000,
                      research_program_id='carry-cashflow-development-20260909-v6',
                      require_cashflow_worker_identity=self.old_identity)
        self.f.request['original_params_sha256'] = custody.digest(params)
        self.f.native_config.update(max_open_trades=0, stake_amount=0, dry_run_wallet=10000)
        self.f.native_config.pop('fee', None)
        self.f.native_data['strategy']['Control'].update(profit_total=0.002279, profit_total_pct=0.2279)
        self.write_native_fixture()
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        self.request = self.f.recover_request()
        self.instance = self.f.handler_worker(custody.TASK_PREFIX+'recover-001')
        self.instance._runtime_instance_id = 'SYNTHETIC-106'
        self.instance._current_claim_context['worker_generation'] = self.instance._runtime_instance_id
        self.instance._runtime_source_hash = WORKER_PINS['worker-v106/local_worker_client.py']
        self.instance._local_package_identity = Mock(return_value={'worker_version':'1.1.23.106'})
        self.instance.upload_evidence = Mock(return_value={'status': 'stored', 'file_id': 'SYNTHETIC-RECEIPT'})
        result = self.instance.execute_task(self.f.handler_task(self.instance, self.request))
        self.assertEqual(result['status'], 'success', result)
        self.document = json.loads(Path(result['evidence_file']).read_bytes())
        self.archive = self.f.export.read_bytes()

    def refresh_recovery(self):
        self.f.request['original_params_sha256'] = custody.digest(self.f.request['original_params'])
        self.write_native_fixture()
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        self.request = self.f.recover_request()
        result = self.instance.execute_task(self.f.handler_task(self.instance, self.request))
        self.assertEqual(result['status'], 'success', result)
        self.document = json.loads(Path(result['evidence_file']).read_bytes())
        self.archive = self.f.export.read_bytes()

    def write_native_fixture(self, native_raw=None):
        with zipfile.ZipFile(self.f.export, 'w') as archive:
            archive.writestr(self.f.export.stem+'.json', native_raw or json.dumps(self.f.native_data))
            archive.writestr(self.f.export.stem+'_config.json', json.dumps(self.f.native_config))
            archive.writestr(self.f.export.stem+'_Control.py', self.f.strategy_raw)
        os.utime(self.f.export, (fixture.recovery.END-1, fixture.recovery.END-1))

    def replay(self, document=None, archive=None, request=None):
        return subject.recompute_original(self.document if document is None else document,
                                          self.archive if archive is None else archive,
                                          self.request if request is None else request)

    def changed_source(self, name, mutate):
        document, request = copy.deepcopy(self.document), copy.deepcopy(self.request)
        audit = document['original_execution_audit']
        raw = base64.b64decode(audit['source_bodies_base64'][name])
        value = raw if name == 'embedded_strategy' else json.loads(raw)
        changed = mutate(value)
        raw = changed if isinstance(changed, bytes) else json.dumps(changed).encode()
        audit['source_bodies_base64'][name] = base64.b64encode(raw).decode()
        audit['source_sha256'][name] = request['local_audit_pins'][name] = subject.sha(raw)
        document['recovery_request_sha256'] = custody.digest(request)
        return document, request

    def replace_archive_member(self, name, raw):
        output = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.archive)) as old, zipfile.ZipFile(output, 'w') as new:
            for info in old.infolist():
                new.writestr(info.filename, raw if info.filename == name else old.read(info))
        archive = output.getvalue()
        request, document = copy.deepcopy(self.request), copy.deepcopy(self.document)
        document['original_export_sha256'] = request['export_sha256'] = subject.sha(archive)
        document['recovery_request_sha256'] = custody.digest(request)
        return document, archive, request

    def test_actual_native_decimal_writer_and_cashflow_parity(self):
        before = (copy.deepcopy(self.document), bytes(self.archive), copy.deepcopy(self.request))
        native = fixture.cf.load_export_bytes(self.archive, True)
        self.assertIsInstance(native['strategy']['Control']['profit_total'], Decimal)
        fields = self.document['structured_backtest_result']['native_profit_fields']
        self.assertEqual(fields['profit_total'], '0.002279')
        self.assertEqual(fields['profit_total_pct'], '0.2279')
        expected = fixture.cf.build_cashflow_evidence(native, 'Control', self.request['original_params'])
        self.assertEqual(expected['status'], 'VALID')
        self.assertEqual(expected, self.replay())
        self.assertEqual(expected, self.document['structured_backtest_result']['trade_cashflow_evidence'])
        self.assertEqual(before, (self.document, self.archive, self.request))
        self.instance._run_process.assert_not_called()
        self.instance._run_structured_backtest.assert_not_called()

    def test_high_precision_native_summary_uses_selected_serializer(self):
        raw = json.dumps(self.f.native_data).replace('"profit_total": 0.002279',
              '"profit_total": 2.279000000000000000123E-3').encode()
        self.write_native_fixture(raw)
        self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
        request = self.f.recover_request()
        result = self.instance.execute_task(self.f.handler_task(self.instance, request))
        document = json.loads(Path(result['evidence_file']).read_bytes())
        self.assertEqual(document['structured_backtest_result']['native_profit_fields']['profit_total'],
                         '0.002279000000000000000123')
        self.assertEqual(subject.recompute_original(document, self.f.export.read_bytes(), request)['status'], 'VALID')
        with self.assertRaises(TypeError):
            fixture.worker.LocalWorker._safe_write_json(self.instance, self.root/'forbidden.json', {'unrelated': Decimal('1.2')})

    def test_zero_short_and_native_stake_rounding_recompute_parity(self):
        for rows in ([], [fixture.legacy.trade(short=True)], [fixture.rounding_trade(31)],
                     [fixture.rounding_trade(97)]):
            with self.subTest(rows=len(rows), leverage=rows[0]['leverage'] if rows else None):
                native = fixture.legacy.exported(rows)
                native['strategy']['Control'].update({key: self.f.native_data['strategy']['Control'][key]
                    for key in ('strategy_name', 'timeframe', 'timerange',
                                'backtest_run_start_ts', 'backtest_run_end_ts',
                                'stake_amount', 'max_open_trades_setting', 'max_open_trades', 'starting_balance')})
                native['strategy']['Control']['profit_total_abs'] = float(native['strategy']['Control']['profit_total_abs'])
                self.write_native_fixture(json.dumps(native).encode())
                self.f.audit_pins = self.f.run_recovery(self.f.request)['original_exports'][0]['local_audit_pins']
                request = self.f.recover_request()
                result = self.instance.execute_task(self.f.handler_task(self.instance, request))
                self.assertEqual(result['status'], 'success', result)
                document = json.loads(Path(result['evidence_file']).read_bytes())
                cash = subject.recompute_original(document, self.f.export.read_bytes(), request)
                self.assertEqual(cash['status'], 'VALID')
                self.assertEqual(cash, document['structured_backtest_result']['trade_cashflow_evidence'])

    def test_native_export_version_cannot_contradict_original_runtime(self):
        native = copy.deepcopy(self.f.native_data)
        native['strategy']['Control']['freqtrade_version'] = '2030.1-NOT-ORIGINAL'
        document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
        self.f.export.write_bytes(archive)
        os.utime(self.f.export, (fixture.recovery.END-1, fixture.recovery.END-1))
        with self.assertRaisesRegex(fixture.recovery.RecoveryError, 'original_export_runtime_version_mismatch'):
            self.f.run_recovery(self.f.recover_request())
        with self.assertRaises(ValueError, msg='original Worker rejects an explicit native-version mismatch'):
            self.replay(document, archive, request)

    def test_native_export_cannot_add_another_strategy(self):
        native = copy.deepcopy(self.f.native_data)
        native['strategy']['OtherResearch'] = copy.deepcopy(native['strategy']['Control'])
        document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
        self.f.export.write_bytes(archive)
        os.utime(self.f.export, (fixture.recovery.END-1, fixture.recovery.END-1))
        with self.assertRaisesRegex(fixture.recovery.RecoveryError, 'original_export_strategy_mismatch'):
            self.f.run_recovery(self.f.recover_request())
        with self.assertRaises(ValueError, msg='original Worker requires exactly the pinned strategy'):
            self.replay(document, archive, request)

    def test_wrong_archive_hash_rejected(self):
        with self.assertRaisesRegex(ValueError, 'original_archive_pin'):
            self.replay(archive=self.archive+b'changed')

    def test_interpreted_profit_scalar_is_bound_to_native_float_projection(self):
        for value in ('999999', None, True, 'NaN', float('inf')):
            with self.subTest(value=value):
                document = copy.deepcopy(self.document)
                document['structured_backtest_result']['profit_total_abs'] = value
                with self.assertRaises(ValueError):
                    self.replay(document=document)
        document = copy.deepcopy(self.document)
        del document['structured_backtest_result']['profit_total_abs']
        with self.assertRaises(ValueError):
            self.replay(document=document)

    def test_wrong_source_bytes_without_repin_rejected(self):
        for name in self.request['local_audit_pins']:
            with self.subTest(name=name):
                document = copy.deepcopy(self.document)
                document['original_execution_audit']['source_bodies_base64'][name] = base64.b64encode(b'CHANGED').decode()
                with self.assertRaisesRegex(ValueError, 'audit_source_bytes:'+name):
                    self.replay(document=document)

    def test_missing_or_extra_sources_rejected(self):
        for extra in (False, True):
            document = copy.deepcopy(self.document)
            bodies = document['original_execution_audit']['source_bodies_base64']
            if extra:
                bodies['other_research'] = 'e30='
            else:
                del bodies['local_task_error']
            with self.assertRaisesRegex(ValueError, 'audit_source_set'):
                self.replay(document=document)

    def test_wrong_params_without_request_rebind_rejected(self):
        request = copy.deepcopy(self.request)
        request['original_params']['fee'] = 0
        with self.assertRaisesRegex(ValueError, 'recovered_document_scope'):
            self.replay(request=request)

    def test_wrong_original_binding_and_supplied_cashflow_rejected(self):
        for key in ('original_custody', 'original_identity', 'original_params_sha256'):
            document = copy.deepcopy(self.document)
            document[key] = 'CHANGED'
            with self.assertRaisesRegex(ValueError, 'recovered_original_binding'):
                self.replay(document=document)
        document = copy.deepcopy(self.document)
        document['structured_backtest_result']['trade_cashflow_evidence']['totals']['fees'] = '0'
        with self.assertRaisesRegex(ValueError, 'independent_recompute_not_equal_received'):
            self.replay(document=document)

    def test_rehashed_embedded_strategy_still_requires_original_strategy_hash(self):
        document, request = self.changed_source('embedded_strategy', lambda value: b'class Changed: pass\n')
        with self.assertRaisesRegex(ValueError, 'original_strategy_bytes'):
            self.replay(document=document, request=request)

    def test_rehashed_wrong_base_config_market_rejected(self):
        # Original config predates CLI overrides. The retired fee/stake/max
        # equality assertion was a fixture-scope error, not an economic gate.
        for key, value in (('trading_mode', 'spot'), ('stake_currency', 'BTC')):
            with self.subTest(key=key):
                document, request = self.changed_source('native_config', lambda config: dict(config, **{key: value}))
                with self.assertRaisesRegex(ValueError, 'native_config_market'):
                    self.replay(document=document, request=request)

    def test_base_config_fee_absent_or_different_does_not_replace_cli_or_native(self):
        for base_fee in (None, 0, .01):
            with self.subTest(base_fee=base_fee):
                self.f.native_config.pop('fee', None)
                if base_fee is not None:
                    self.f.native_config['fee'] = base_fee
                self.refresh_recovery()
                cash = self.replay()
                self.assertEqual(cash['status'], 'VALID')
                self.assertEqual(cash['trades'][0]['fee_open_rate'], '0.0005')
                binding = self.document['original_execution_audit']
                self.assertEqual(binding['native_config_scope'], 'original_config_before_cli_overrides')
                self.assertEqual(binding['native_execution_settings']['stake_amount'], '40')
                self.assertEqual(binding['native_execution_settings'], subject.resolved_execution_settings(
                    fixture.cf.load_export_bytes(self.archive, True)['strategy']['Control'], self.request['original_params']))

    def test_wrong_resolved_stake_or_max_setting_rejected(self):
        for key in ('stake_amount', 'max_open_trades_setting'):
            with self.subTest(key=key):
                native = copy.deepcopy(self.f.native_data)
                native['strategy']['Control'][key] = 999
                document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
                with self.assertRaisesRegex(ValueError, 'native_resolved_setting:'+key):
                    self.replay(document, archive, request)

    def test_pair_capped_max_is_not_the_original_max_open_setting(self):
        self.f.request['original_params']['max_open_trades'] = 7
        self.f.native_data['strategy']['Control'].update(max_open_trades=1, max_open_trades_setting=7)
        self.refresh_recovery()
        self.assertEqual(self.replay()['status'], 'VALID')
        settings = self.document['original_execution_audit']['native_execution_settings']
        self.assertEqual(settings['max_open_trades'], '1')
        self.assertEqual(settings['max_open_trades_setting'], '7')

    def test_impossible_native_pair_cap_rejected_after_rehash(self):
        for value in (-1, 0.5, 2):
            with self.subTest(value=value):
                native = copy.deepcopy(self.f.native_data)
                native['strategy']['Control']['max_open_trades'] = value
                document, archive, request = self.replace_archive_member(
                    self.f.export.stem+'.json', json.dumps(native).encode())
                document['original_execution_audit']['native_execution_settings']['max_open_trades'] = str(value)
                with self.assertRaisesRegex(ValueError, 'native_resolved_pair_cap'):
                    self.replay(document, archive, request)

    def test_wrong_actual_trade_fee_rejected_despite_matching_base_config_fee(self):
        self.f.native_config['fee'] = 0.0005
        self.refresh_recovery()
        for key in ('fee_open', 'fee_close'):
            native = copy.deepcopy(self.f.native_data)
            native['strategy']['Control']['trades'][0][key] = '0.0009'
            document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
            with self.assertRaisesRegex(ValueError, 'independent_recompute_not_equal_received'):
                self.replay(document, archive, request)

    def test_actual_starting_balance_mismatch_remains_observation_not_rejection(self):
        before = copy.deepcopy(self.request)
        self.assertEqual(self.replay()['status'], 'VALID')
        settings = self.document['original_execution_audit']['native_execution_settings']
        self.assertEqual(settings['starting_balance'], '10000')
        self.assertEqual(settings['requested_initial_balance'], '1000')
        self.assertFalse(settings['starting_balance_matches_requested'])
        self.assertEqual(settings['initial_balance_scope'], 'observed_only_no_original_cli_injection_proven')
        self.assertEqual(self.request, before)
        hub, _, _, _ = self.canonical_fixture()
        cash, reference = subject.recovered_outcome({'program_id':'carry-cashflow-development-20260909-v6'}, hub)
        self.assertEqual(cash['status'], 'VALID')
        self.assertEqual(reference['native_execution_settings'], settings)
        self.assertFalse(reference['new_economic_execution'])
        self.assertFalse(reference['formal_acceptance'])

    def test_supplied_resolved_balance_cannot_overwrite_native_actual_balance(self):
        document = copy.deepcopy(self.document)
        document['original_execution_audit']['native_execution_settings']['starting_balance'] = '1000'
        with self.assertRaisesRegex(ValueError, 'resolved_execution_settings_binding'):
            self.replay(document=document)

    def test_native_resolved_nonfinite_values_rejected(self):
        for key in ('stake_amount', 'max_open_trades_setting', 'max_open_trades', 'starting_balance'):
            native = copy.deepcopy(self.f.native_data)
            native['strategy']['Control'][key] = 'NaN'
            document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
            with self.assertRaises(ValueError):
                self.replay(document, archive, request)

    def test_native_zip_config_and_strategy_must_equal_audit_bodies(self):
        for name, raw in ((self.f.export.stem+'_Control.py', b'OTHER'),
                          (self.f.export.stem+'_config.json', b'{}')):
            document, archive, request = self.replace_archive_member(name, raw)
            with self.assertRaisesRegex(ValueError, 'native_zip_audit_(binding|size)'):
                self.replay(document, archive, request)

    def test_rehashed_future_audit_and_error_times_rejected(self):
        for name, key in (('metadata_runtime_audit', 'installed_at'), ('local_task_error', 'timestamp')):
            document, request = self.changed_source(name, lambda value: dict(value, **{key: '2030-01-01T00:00:00Z'}))
            with self.assertRaisesRegex(ValueError, 'original_time_and_error'):
                self.replay(document=document, request=request)

    def test_rehashed_future_native_run_time_rejected(self):
        native = copy.deepcopy(self.f.native_data)
        native['strategy']['Control']['backtest_run_end_ts'] = 2000000000
        document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
        with self.assertRaisesRegex(ValueError, 'native_original_execution_identity'):
            self.replay(document, archive, request)

    def test_rehashed_native_strategy_name_rejected(self):
        native = copy.deepcopy(self.f.native_data)
        native['strategy']['Control']['strategy_name'] = 'Changed'
        document, archive, request = self.replace_archive_member(self.f.export.stem+'.json', json.dumps(native).encode())
        with self.assertRaisesRegex(ValueError, 'native_original_execution_identity'):
            self.replay(document, archive, request)

    def test_partial_or_rerun_document_rejected(self):
        for key, value in (('status_ok', False), ('operation', 'inventory'), ('engine_started', True),
                           ('economic_rerun', True), ('external_fetch_allowed', True)):
            document = copy.deepcopy(self.document); document[key] = value
            with self.assertRaisesRegex(ValueError, 'recovered_document_scope'):
                self.replay(document=document)

    def canonical_fixture(self, archive_attestation=None, include_archive=True):
        hub = self.root/'synthetic-hub'
        (hub/'14_ledgers').mkdir(parents=True)
        (hub/'03_evidence/inbox').mkdir(parents=True)
        connection = sqlite3.connect(hub/'14_ledgers/v8_canonical_core.sqlite3')
        self.addCleanup(connection.close)
        connection.execute('CREATE TABLE outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')

        def store(name, value, sequence):
            connection.execute('INSERT INTO outbox VALUES(?,?,?,0)',
                (str(hub/'14_ledgers'/f'{name}.jsonl'), json.dumps(value), sequence))
            connection.commit()

        original = dict(task_id=custody.ORIGINAL_TASK, status='failed', claim_id=custody.OLD_CLAIM,
                        params=self.request['original_params'])
        old_runtime = dict(self.old_identity, worker_version='1.1.23.104', runtime_instance_id='SYNTHETIC-104')
        result = dict(task_id=custody.ORIGINAL_TASK, status='failed', _v8_commit_seq=2566,
            _v8_commit_sha256=custody.ORIGINAL_RESULT_SHA, result_id=fixture.recovery.ORIGINAL['result_id'],
            summary='Object of type Decimal is not JSON serializable', producer_attestation=dict(
                attestation_status='VERIFIED', runtime_identity_match=True, authenticated_scope='node_bound',
                conflicts=[], lineage=dict(claim_id=custody.OLD_CLAIM), runtime_identity=old_runtime))
        store('tasks', original, 2565); store('results', result, 2566)
        receipt = json.loads((BASE/'worker-v106/CAS_RECEIPT.json').read_bytes())
        identity = dict(version='1.1.23.106', source_hash=receipt['source_sha256'],
                        package_hash=receipt['package_sha256'], manifest_identity_hash=receipt['manifest_identity_sha256'])
        task = dict(self.f.handler_task(self.instance, self.request), recovery_worker_identity=identity,
                    _v8_commit_seq=2700)
        store('tasks', task, 2700)
        runtime = dict(identity, worker_version='1.1.23.106', runtime_instance_id=task['worker_generation'])
        indexes = []
        for kind, raw, filename, seq in (
            (custody.TYPE, json.dumps(self.document).encode(), 'recovery.json', 2702),
            ('freqtrade_original_export_archive', self.archive, 'original.zip', 2701)):
            if kind.endswith('_archive') and not include_archive:
                continue
            (hub/'03_evidence/inbox'/filename).write_bytes(raw)
            att = dict(attestation_status='VERIFIED', runtime_identity_match=True, authenticated_scope='node_bound',
                       conflicts=[], lineage=dict(task_id=task['task_id'], claim_id=task['claim_id']), runtime_identity=runtime)
            if kind.endswith('_archive') and archive_attestation:
                archive_attestation(att)
            index = dict(evidence_type=kind, evidence_id='SYNTHETIC-'+filename, stored_as=filename,
                         content_sha256=subject.sha(raw), task_id=task['task_id'], node_id='local-01',
                         producer_attestation=att)
            store('evidence_index', index, seq)
            indexes.append(dict(index, kernel_commit_seq=seq))
        return hub, connection, task, indexes

    def test_authenticated_archive_consumer_end_to_end_without_canonical_writes(self):
        hub, connection, task, indexes = self.canonical_fixture()
        before = connection.execute('SELECT * FROM outbox').fetchall()
        program = {'program_id': 'carry-cashflow-development-20260909-v6'}
        cash, reference = subject.recovered_outcome(program, hub)
        self.assertEqual(cash, self.replay())
        self.assertEqual(reference['maintenance_task_id'], task['task_id'])
        self.assertEqual(reference['original_execution_task_id'], custody.ORIGINAL_TASK)
        self.assertFalse(reference['new_economic_execution'])
        self.assertFalse(reference['formal_acceptance'])
        self.assertTrue(reference['hub_arithmetic_recomputed'])
        self.assertEqual(before, connection.execute('SELECT * FROM outbox').fetchall())

    def test_missing_current_claim_archive_receipt_rejected(self):
        hub, _, _, _ = self.canonical_fixture(include_archive=False)
        with self.assertRaisesRegex(ValueError, 'archive_current_claim_receipt_missing'):
            subject.recovered_outcome({'program_id': 'carry-cashflow-development-20260909-v6'}, hub)

    def test_archive_missing_authentication_rejected_by_real_custody_reader(self):
        hub, _, _, _ = self.canonical_fixture(lambda att: att.update(attestation_status='UNVERIFIED'))
        with self.assertRaisesRegex(ValueError, 'new_claim_binding'):
            subject.recovered_outcome({'program_id': 'carry-cashflow-development-20260909-v6'}, hub)

    def test_archive_old_claim_not_reused_for_new_maintenance(self):
        hub, _, _, _ = self.canonical_fixture(lambda att: att['lineage'].update(claim_id=custody.OLD_CLAIM))
        with self.assertRaisesRegex(ValueError, 'archive_current_claim_receipt_missing'):
            subject.recovered_outcome({'program_id': 'carry-cashflow-development-20260909-v6'}, hub)

    def test_archive_runtime_and_generation_rejected(self):
        hub, _, _, indexes = self.canonical_fixture()
        history = custody.task_rows(hub, self.instance.config['current_task'])
        archive_index = next(v for v in indexes if v['evidence_type'].endswith('_archive'))
        for key in ('source_hash', 'package_hash', 'manifest_identity_hash', 'runtime_instance_id'):
            bad = copy.deepcopy(archive_index)
            bad['producer_attestation']['runtime_identity'][key] = 'WRONG'
            with self.assertRaisesRegex(ValueError, 'new_runtime_identity'):
                custody.read_received(hub, bad, history, 'freqtrade_original_export_archive')

    def test_archive_preclaim_order_and_bytes_hash_rejected(self):
        hub, _, _, indexes = self.canonical_fixture()
        history = custody.task_rows(hub, self.instance.config['current_task'])
        archive_index = next(v for v in indexes if v['evidence_type'].endswith('_archive'))
        bad = dict(archive_index, kernel_commit_seq=2699)
        with self.assertRaisesRegex(ValueError, 'new_claim_order'):
            custody.read_received(hub, bad, history, 'freqtrade_original_export_archive')
        bad = dict(archive_index, content_sha256='0'*64)
        with self.assertRaisesRegex(ValueError, 'received_bytes_hash_or_size'):
            custody.read_received(hub, bad, history, 'freqtrade_original_export_archive')

    def test_received_request_cannot_replace_original_canonical_params(self):
        hub, connection, task, _ = self.canonical_fixture()
        task = copy.deepcopy(task)
        task['params']['original_params']['fee'] = 0
        connection.execute("DELETE FROM outbox WHERE ledger_path LIKE '%tasks.jsonl' AND commit_seq=2700")
        connection.execute('INSERT INTO outbox VALUES(?,?,?,0)',
                           (str(hub/'14_ledgers/tasks.jsonl'), json.dumps(task), 2700))
        connection.commit()
        with self.assertRaisesRegex(ValueError, 'recovery_original_params_changed'):
            subject.recovered_outcome({'program_id': 'carry-cashflow-development-20260909-v6'}, hub)

    def test_sealed_worker_release_unchanged(self):
        for name, expected in WORKER_PINS.items():
            self.assertEqual(hashlib.sha256((BASE/name).read_bytes()).hexdigest(), expected, name)


if __name__ == '__main__':
    print(json.dumps({'candidate_source_pins_at_import': SOURCE_PINS, 'worker_source_pins': WORKER_PINS}, indent=2))
    unittest.main()
