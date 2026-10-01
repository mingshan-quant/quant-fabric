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
        self.revision = self.state / 'resource-revisions/r11-20260930/revision.json'
        self.previous = self.state / 'resource-revisions/r10-20260930/revision.json'
        self.put(self.previous, {'old_debits': 8, 'unused_runtime_purpose': True})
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
        for index in range(9):
            historical_run = {7: 'consumer-migration-r9-qual', 8: 'consumer-migration-r10-qual'}.get(index, f'historical-{index}')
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
            'limits': {'historical_debits': 9, 'additional_calls': 2, 'global_total': 11,
                       'parallel': 1, 'paid_retries': 0, 'max_turns': 48, 'per_native_seconds': 450},
            'supersedes_unused_purpose': {'revision': X.reference(self.previous),
                'purpose': 'consumer-migration-r10-runtime-qual', 'debit_status': 'NEVER_RESERVED_NOT_REFUNDED'},
            'purposes': X.RUNS, 'runtime_inputs': []}
        for name in X.INPUT_NAMES:
            path = self.here / name
            if not path.exists():
                self.put(path, b'isolated runtime input')
            self.value['runtime_inputs'].append(X.reference(path))
        self.patches.append(patch.object(X, 'BASE', self.root / 'reports'))
        self.patches[-1].start()
        deployer = X.BASE / 'finite-migration-r11/deploy_accepted.py'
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

    def test_exact_nine_consumed_debits_kept(self):
        self.assertEqual(len(self.validate()[1]), 9)
        with patch.object(X, 'MANIFEST_PIN', 'PENDING_R11_MANIFEST_SHA256_MAIN_FREEZE'):
            with self.assertRaisesRegex(ValueError, 'r11_manifest_pin_pending'):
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
            systemctl.return_value.stdout = 'qf-settlement-r11-resource-eligibility.service loaded active running\n'
            X.require_quiet('eligibility')
            systemctl.return_value.stdout = 'qf-settlement-r10-resource-eligibility.service loaded active running\n'
            with self.assertRaisesRegex(ValueError, 'other_native_or_settlement_work'):
                X.require_quiet('eligibility')

    def test_exact_extra_has_same_global_counter_and_revision(self):
        run = X.RUNS['eligibility']
        path = self.event / 'repairs' / run.removesuffix('-qual') / 'native-attempts/acceptor/launch-intent.json'
        self.put(path, {'unit': 'qf-native-' + run, 'authorization_ref': 'manifest-sha256:' + X.MANIFEST_PIN,
                       'resource_revision': X.reference(self.revision)})
        self.assertEqual(len(self.validate()[1]), 10)
        runtime = X.RUNS['runtime']
        other = self.event / 'repairs' / runtime.removesuffix('-qual') / 'native-attempts/acceptor/launch-intent.json'
        self.put(other, {'unit': 'qf-native-' + runtime, 'authorization_ref': 'manifest-sha256:' + X.MANIFEST_PIN,
                         'resource_revision': X.reference(self.revision)})
        self.assertEqual(len(self.validate()[1]), 11)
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
        self.assertEqual(len(X.validate_revision(self.root, self.value, self.now, allow_expired=True)[1]), 9)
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
        old = self.event / 'repairs/consumer-migration-r10-runtime/native-attempts/acceptor/launch-intent.json'
        self.put(old, {'unit': 'qf-native-consumer-migration-r10-runtime-qual'})
        with self.assertRaisesRegex(ValueError, 'superseded_runtime_has_debit'):
            self.validate()

    def test_predecessor_revision_mutation_rejected(self):
        self.put(self.previous, {'altered': True})
        with self.assertRaises(ValueError):
            self.validate()


if __name__ == '__main__':
    unittest.main()
