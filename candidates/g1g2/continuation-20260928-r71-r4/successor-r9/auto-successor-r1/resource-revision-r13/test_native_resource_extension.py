"""No model, credentials, systemd, production writes or signing in these tests."""
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).with_name('native_resource_extension.py')
spec = importlib.util.spec_from_file_location('resource_extension_tested', MODULE)
X = importlib.util.module_from_spec(spec)
spec.loader.exec_module(X)


class ResourceBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.now = datetime.now(timezone.utc)
        self.here = self.root / 'reports/resource'
        self.state = self.root / '09_configs/research_settlement_receiver_state'
        self.event = self.state / 'original-event'
        self.revision = self.state / 'resource-revisions/r13-20260930/revision.json'
        self.previous = self.state / 'resource-revisions/r12-20260930/revision.json'
        self.put(self.previous, {'old_debits': 9, 'unused_runtime_purpose': True})
        self.source = self.here / 'RECEIVED.txt'
        self.config = self.here / 'baseline-config.json'
        self.manifest = self.here / 'manifest.json'
        self.put(self.source, b'new direct Owner resource-revision instruction\n')
        self.put(self.config, {'authorization': {'native_max_calls': 6},
                             'expires_at': (self.now + timedelta(days=2)).isoformat()})
        self.put(self.manifest, {'frozen': True})
        self.patches = [patch.object(X, key, value) for key, value in {
            'ROOT': self.root, 'HERE': self.here, 'STATE': self.state, 'EVENT': self.event,
            'REVISION': self.revision, 'SOURCE_PIN': self.digest(self.source),
            'PREVIOUS': self.previous, 'PREVIOUS_PIN': self.digest(self.previous),
            'CONFIG_PIN': self.digest(self.config), 'MANIFEST': self.manifest, 'MANIFEST_PIN': self.digest(self.manifest)}.items()]
        for item in self.patches:
            item.start()
        history = []
        for index in range(11):
            historical_run = {7: 'consumer-migration-r9-qual', 8: 'consumer-migration-r10-qual', 9: 'consumer-migration-r11-qual', 10: 'consumer-migration-r12-qual'}.get(index, f'historical-{index}')
            intent = self.event / f'repairs/historical-{index}/native-attempts/acceptor/launch-intent.json'
            receipt = self.here / f'old-{index}.json'
            self.put(intent, {'unit': 'qf-native-' + historical_run, 'authorization_ref': 'original-auth', 'status': 'FAILED_OR_UNKNOWN_KEPT'})
            self.put(receipt, {'schema': 'native-run/v1',
                'binding': {'run_id': historical_run, 'authorization_ref': 'original-auth',
                    'source_id': 'existing-hermes-governance-acceptor', 'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909'},
                'execution': {'origin': 'observed_process', 'reason': 'exited', 'raw_complete': True, 'native_exit_code': 1}})
            history.append({'intent': X.reference(intent), 'receipt': X.reference(receipt)})
        self.value = {'schema_version': 'native_resource_extension_v2',
            'at': self.now.isoformat(),
            'source': X.reference(self.source), 'baseline_config': X.reference(self.config),
            'manifest': X.reference(self.manifest), 'historical_debits': history,
            'expires_at': (self.now + timedelta(hours=6)).isoformat(),
            'limits': {'historical_debits': 11, 'additional_calls': 2, 'global_total': 13,
                       'parallel': 1, 'paid_retries': 0, 'max_turns': 48, 'per_native_seconds': 450},
            'supersedes_unused_purpose': {'revision': X.reference(self.previous),
                'purpose': 'consumer-migration-r12-runtime-qual', 'debit_status': 'NEVER_RESERVED_NOT_REFUNDED'},
            'purposes': X.RUNS, 'runtime_inputs': []}
        for name in X.INPUT_NAMES:
            path = self.here / name
            if not path.exists():
                self.put(path, b'isolated runtime input')
            self.value['runtime_inputs'].append(X.reference(path))
        self.patches.append(patch.object(X, 'BASE', self.root / 'reports'))
        self.patches[-1].start()
        deployer = X.BASE / 'finite-migration-r13/deploy_accepted.py'
        self.put(deployer, b'isolated deployer')
        self.value['runtime_inputs'].append(X.reference(deployer))
        self.put(self.revision, self.value)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.directory.cleanup()

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())

    def digest(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def validate(self):
        return X.validate_revision(self.root, self.value, self.now)

    def test_exact_ten_consumed_debits_kept(self):
        self.assertEqual(len(self.validate()[1]), 11)
        with patch.object(X, 'MANIFEST_PIN', 'PENDING_R13_MANIFEST_SHA256_MAIN_FREEZE'):
            with self.assertRaisesRegex(ValueError, 'r13_manifest_pin_pending'):
                self.validate()

    def test_missing_one_or_all_old_debits_rejected(self):
        for item in self.value['historical_debits']:
            (self.root / item['intent']['path']).unlink()
            with self.assertRaises(ValueError):
                self.validate()

    def test_old_debit_mutation_rejected(self):
        path = self.root / self.value['historical_debits'][0]['intent']['path']
        self.put(path, {'unit': 'changed'})
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_owner_source_rejected(self):
        self.value['source']['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.validate()

    def test_cap_or_retry_or_concurrency_increase_rejected(self):
        for key in ('historical_debits', 'additional_calls', 'global_total', 'paid_retries', 'parallel', 'max_turns', 'per_native_seconds'):
            old = self.value['limits'][key]
            self.value['limits'][key] = old + 1
            with self.assertRaises(ValueError):
                self.validate()
            self.value['limits'][key] = old

    def test_expired_or_parent_extended_rejected(self):
        for expiry in (self.now - timedelta(seconds=1), self.now + timedelta(days=3)):
            self.value['expires_at'] = expiry.isoformat()
            with self.assertRaises(ValueError):
                self.validate()

    def test_unknown_renamed_extra_debit_rejected(self):
        self.put(self.event / 'repairs/renamed/native-attempts/acceptor/launch-intent.json', {'unit': 'qf-native-other'})
        with self.assertRaises(ValueError):
            self.validate()
        with patch.object(X.subprocess, 'run') as systemctl:
            systemctl.return_value.stdout = 'qf-settlement-r13-resource-eligibility.service loaded active running\n'
            X.require_quiet('eligibility')
            systemctl.return_value.stdout = 'qf-settlement-r12-resource-eligibility.service loaded active running\n'
            with self.assertRaisesRegex(ValueError, 'other_native_or_settlement_work'):
                X.require_quiet('eligibility')

    def test_exact_extra_has_same_global_counter_and_revision(self):
        run = X.RUNS['eligibility']
        path = self.event / 'repairs' / run.removesuffix('-qual') / 'native-attempts/acceptor/launch-intent.json'
        self.put(path, {'unit': 'qf-native-' + run, 'authorization_ref': 'manifest-sha256:' + X.MANIFEST_PIN,
                       'resource_revision': X.reference(self.revision)})
        self.assertEqual(len(self.validate()[1]), 12)
        runtime = X.RUNS['runtime']
        other = self.event / 'repairs' / runtime.removesuffix('-qual') / 'native-attempts/acceptor/launch-intent.json'
        self.put(other, {'unit': 'qf-native-' + runtime, 'authorization_ref': 'manifest-sha256:' + X.MANIFEST_PIN,
                         'resource_revision': X.reference(self.revision)})
        self.assertEqual(len(self.validate()[1]), 13)
        value = json.loads(path.read_bytes())
        value['resource_revision']['sha256'] = '0' * 64
        self.put(path, value)
        with self.assertRaises(ValueError):
            self.validate()

    def test_nonterminal_old_capture_rejected(self):
        row = self.value['historical_debits'][0]
        path = self.root / row['receipt']['path']
        self.put(path, {'execution': {'origin': 'synthetic', 'raw_complete': True, 'native_exit_code': 0}})
        row['receipt'] = X.reference(path)
        with self.assertRaises(ValueError):
            self.validate()

    def test_physical_symlink_rejected(self):
        alias = self.here / 'alias'
        alias.symlink_to(self.source)
        with self.assertRaises(ValueError):
            X.checked(alias)

    def test_runtime_closure_cannot_be_omitted_or_duplicated(self):
        saved = list(self.value['runtime_inputs'])
        self.value['runtime_inputs'] = saved[:-1]
        with self.assertRaises(ValueError):
            self.validate()
        self.value['runtime_inputs'] = saved + saved[:1]
        with self.assertRaises(ValueError):
            self.validate()
        self.value['runtime_inputs'] = saved
        alias = self.here / 'manifest-alias.json'
        self.put(alias, self.manifest.read_bytes())
        self.value['manifest'] = X.reference(alias)
        with self.assertRaisesRegex(ValueError, 'resource_revision_purpose'):
            self.validate()

    def test_alias_baseline_and_extended_six_hour_window_rejected(self):
        alias = self.here / 'same-content-alternate-config.json'
        self.put(alias, self.config.read_bytes())
        self.value['baseline_config'] = X.reference(alias)
        with self.assertRaises(ValueError):
            self.validate()
        self.value['baseline_config'] = X.reference(self.config)
        self.value['expires_at'] = (self.now + timedelta(hours=7)).isoformat()
        with self.assertRaises(ValueError):
            self.validate()

    def test_expired_observation_identity_only_does_not_grant_launch(self):
        self.value['expires_at'] = (self.now - timedelta(seconds=1)).isoformat()
        self.assertEqual(len(X.validate_revision(self.root, self.value, self.now, allow_expired=True)[1]), 11)
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_historical_run_and_running_reason_rejected(self):
        row = self.value['historical_debits'][0]
        path = self.root / row['receipt']['path']
        original = json.loads(path.read_bytes())
        for field, bad in (('run_id', 'wrong'), ('reason', 'running')):
            value = json.loads(json.dumps(original))
            value['binding' if field == 'run_id' else 'execution'][field] = bad
            self.put(path, value)
            row['receipt'] = X.reference(path)
            with self.assertRaises(ValueError):
                self.validate()

    def test_reserved_old_runtime_cannot_be_superseded_or_refunded(self):
        old = self.event / 'repairs/consumer-migration-r12-runtime/native-attempts/acceptor/launch-intent.json'
        self.put(old, {'unit': 'qf-native-consumer-migration-r12-runtime-qual'})
        with self.assertRaisesRegex(ValueError, 'superseded_runtime_has_debit'):
            self.validate()

    def test_predecessor_revision_mutation_rejected(self):
        self.put(self.previous, {'altered': True})
        with self.assertRaises(ValueError):
            self.validate()


    def timeout_fixture(self):
        row = self.value['historical_debits'][9]
        intent = self.event / 'repairs/consumer-migration-r11/native-attempts/acceptor/launch-intent.json'
        old_intent = self.root / row['intent']['path']
        self.put(intent, json.loads(old_intent.read_bytes()))
        old_intent.unlink()
        row['intent'] = X.reference(intent)
        receipt_path = self.root / row['receipt']['path']
        receipt = json.loads(receipt_path.read_bytes())
        receipt['execution'].update(reason='timeout', native_exit_code=-9)
        self.put(receipt_path, receipt)
        row['receipt'] = X.reference(receipt_path)
        terminal_path = self.here / 'original-r11-terminal-reconciliation.json'
        record = {
            'schema_version': 'native_terminal_reconciliation_v1',
            'intent': row['intent'], 'receipt': row['receipt'],
            'native_unit': 'qf-native-consumer-migration-r11-qual.service',
            'native_deadline_at': (self.now - timedelta(seconds=10)).isoformat(),
            'observed_at': (self.now - timedelta(seconds=1)).isoformat(),
            'systemd': {'ActiveState': 'failed', 'ExecMainStatus': 124, 'ExecMainCode': 1},
            'active_jobs': [], 'terminal_status': 'TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE',
            'acceptance': False, 'native_retry_allowed': False}
        self.bind_terminal(row, terminal_path, record)
        return row, receipt_path, terminal_path, record

    def bind_terminal(self, row, path, record):
        self.put(path, record)
        row['terminal_reconciliation'] = X.reference(path)
        self.put(self.manifest, {'files': [row['terminal_reconciliation']]})
        X.MANIFEST_PIN = self.digest(self.manifest)
        self.value['manifest'] = X.reference(self.manifest)

    def test_known_timeout_preserved_with_manifest_bound_terminal_record(self):
        row, receipt_path, path, record = self.timeout_fixture()
        original = receipt_path.read_bytes()
        self.assertEqual(len(self.validate()[1]), 11)
        self.assertEqual(receipt_path.read_bytes(), original)
        for state in ('failed', 'inactive'):
            record['systemd']['ActiveState'] = state
            self.bind_terminal(row, path, record)
            self.validate()
        self.assertEqual(json.loads(original)['execution']['native_exit_code'], -9)
        self.assertFalse(record['acceptance'])

    def test_timeout_missing_attestation_or_unknown_running_raw_rejected(self):
        row, receipt_path, path, record = self.timeout_fixture()
        ref = row.pop('terminal_reconciliation')
        with self.assertRaisesRegex(ValueError, 'terminal_reference_required'):
            self.validate()
        row['terminal_reconciliation'] = ref
        original = json.loads(receipt_path.read_bytes())
        for key, bad in (('origin', 'synthetic'), ('raw_complete', False),
                         ('reason', 'running'), ('reason', 'unknown'),
                         ('native_exit_code', 0), ('native_exit_code', True)):
            value = json.loads(json.dumps(original))
            value['execution'][key] = bad
            self.put(receipt_path, value)
            row['receipt'] = X.reference(receipt_path)
            record['receipt'] = row['receipt']
            self.bind_terminal(row, path, record)
            with self.assertRaises(ValueError):
                self.validate()

    def test_timeout_requires_failed_inactive_exit124_code1_and_no_job(self):
        row, receipt_path, path, record = self.timeout_fixture()
        for key, bad in (('ActiveState', 'active'), ('ActiveState', 'activating'),
                         ('ActiveState', 'deactivating'), ('ActiveState', 'unknown'),
                         ('ExecMainStatus', 0), ('ExecMainStatus', 124.0),
                         ('ExecMainCode', True), ('ExecMainCode', 0)):
            altered = json.loads(json.dumps(record))
            altered['systemd'][key] = bad
            self.bind_terminal(row, path, altered)
            with self.assertRaisesRegex(ValueError, 'systemd_not_terminal'):
                self.validate()
        for jobs in (None, ['qf-native-consumer-migration-r11-qual.service']):
            altered = dict(record, active_jobs=jobs)
            self.bind_terminal(row, path, altered)
            with self.assertRaisesRegex(ValueError, 'systemd_not_terminal'):
                self.validate()

    def test_timeout_reference_unit_times_and_success_promotion_rejected(self):
        row, receipt_path, path, record = self.timeout_fixture()
        mutations = [('native_unit', 'qf-native-other.service'),
                     ('intent', dict(row['intent'], sha256='0' * 64)),
                     ('receipt', dict(row['receipt'], sha256='0' * 64)),
                     ('observed_at', (self.now + timedelta(seconds=1)).isoformat()),
                     ('observed_at', (self.now - timedelta(seconds=20)).isoformat()),
                     ('observed_at', self.now.replace(tzinfo=None).isoformat()),
                     ('native_deadline_at', self.now.replace(tzinfo=None).isoformat()),
                     ('terminal_status', 'SUCCESS'), ('acceptance', True),
                     ('native_retry_allowed', True)]
        for key, bad in mutations:
            altered = dict(record, **{key: bad})
            self.bind_terminal(row, path, altered)
            with self.assertRaises(ValueError):
                self.validate()

    def test_timeout_mutation_unsigned_ref_or_duplicate_manifest_ref_rejected(self):
        row, receipt_path, path, record = self.timeout_fixture()
        self.put(path, dict(record, acceptance=True))
        with self.assertRaises(ValueError):
            self.validate()
        self.bind_terminal(row, path, record)
        for refs in ([], [row['terminal_reconciliation']] * 2,
                     [dict(row['terminal_reconciliation'], sha256='0' * 64)]):
            self.put(self.manifest, {'files': refs})
            X.MANIFEST_PIN = self.digest(self.manifest)
            self.value['manifest'] = X.reference(self.manifest)
            with self.assertRaisesRegex(ValueError, 'terminal_manifest_binding'):
                self.validate()


if __name__ == '__main__':
    unittest.main()
