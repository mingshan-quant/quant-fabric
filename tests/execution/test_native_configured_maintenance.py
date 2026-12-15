"""Native supervisor configuration helpers: which supervisor a saved preflight selects (_configured_supervisor) and the
previous live runtime a maintenance generation must name (_maintenance_previous_runtime)."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

PACKAGE = 'b' * 64
PIN = 'd' * 64
RUN = 'live-' + 'a' * 32


class Configured(unittest.TestCase):
    def setUp(self):
        self.consumer = object()
        self.made = Mock(return_value='supervisor')
        for name, value in (('NativeSupervisor', self.made),
                            ('NativeLimits', lambda **kwargs: SimpleNamespace(**kwargs)),
                            ('EXECUTION_ENVIRONMENT', 'LIVE')):
            p = patch.object(N, name, value)
            p.start()
            self.addCleanup(p.stop)

    def configure(self, preflight):
        return N._configured_supervisor(self.consumer, {'limits': {'uid': 7}, 'preflight': preflight})

    def refused(self, reason, preflight):
        with self.assertRaises(ContractError) as caught:
            self.configure(preflight)
        self.assertEqual(str(caught.exception), reason)
        self.made.assert_not_called()

    def test_an_ordinary_preflight_builds_a_plain_supervisor(self):
        for environment in ('TEST', 'LIVE'):
            for schema in ('native_freqtrade_preflight_v1', 'native_current_TEST_runtime_v1', 'native_current_LIVE_runtime_v1', None):
                with self.subTest(environment=environment, schema=schema), patch.object(N, 'EXECUTION_ENVIRONMENT', environment):
                    self.made.reset_mock()
                    self.assertEqual(self.configure({'schema': schema}), 'supervisor')
                    self.made.assert_called_once_with(self.consumer, SimpleNamespace(uid=7), net_worker=None)
        self.made.reset_mock()
        self.assertEqual(self.configure({}), 'supervisor')
        self.made.assert_called_once_with(self.consumer, SimpleNamespace(uid=7), net_worker=None)

    def test_a_net_worker_needs_the_live_current_runtime(self):
        worker = 'e' * 64
        self.assertEqual(self.configure({'schema': 'native_current_LIVE_runtime_v1', 'live_net_worker_sha256': worker}),
                         'supervisor')
        self.made.assert_called_once_with(self.consumer, SimpleNamespace(uid=7), net_worker=worker)
        self.made.reset_mock()
        for schema in ('native_current_TEST_runtime_v1', 'native_freqtrade_preflight_v1', None):
            with self.subTest(schema=schema):
                self.refused('native_live_net_worker_configuration_scope', {'schema': schema, 'live_net_worker_sha256': worker})
        with patch.object(N, 'EXECUTION_ENVIRONMENT', 'TEST'):
            self.refused('native_live_net_worker_configuration_scope',
                         {'schema': 'native_current_LIVE_runtime_v1', 'live_net_worker_sha256': worker})

    def test_each_generation_schema_builds_a_maintenance_supervisor(self):
        for schema in N.LIVE_GENERATION_SCHEMAS:
            with self.subTest(schema=schema):
                self.made.reset_mock()
                preflight = {'schema': schema, 'generation_sha256': PIN, 'live_net_worker_sha256': 'e' * 64}
                self.assertEqual(self.configure(preflight), 'supervisor')
                self.made.assert_called_once_with(self.consumer, SimpleNamespace(uid=7), maintenance=PIN,
                                                  maintenance_schema=schema)

    def test_a_maintenance_generation_needs_live_and_a_full_hash(self):
        schema = N.LIVE_MAINTENANCE_SCHEMA
        for pin in (None, PIN.upper(), PIN[:63], PIN + '0', 1):
            with self.subTest(pin=pin):
                self.refused('native_live_maintenance_start_scope', {'schema': schema, 'generation_sha256': pin})
        self.refused('native_live_maintenance_start_scope', {'schema': schema})
        with patch.object(N, 'EXECUTION_ENVIRONMENT', 'TEST'):
            self.refused('native_live_maintenance_start_scope', {'schema': schema, 'generation_sha256': PIN})


class PreviousRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.consumer = SimpleNamespace(directory=Path(tmp.name))
        self.control = self.consumer.directory / PACKAGE / 'control'
        (self.control / ('live-maintenance-' + PIN)).mkdir(parents=True)
        self.prior = {'schema': 'native_current_LIVE_runtime_v1', 'run_id': RUN, 'plan_sha256': 'c' * 64, 'value': 1}
        self.previous = {'selected_package_sha256': PACKAGE, 'limits': {}, 'preflight': self.prior}
        self.attempt = {'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE', 'run_id': RUN, 'package_sha256': PACKAGE,
                        'plan_sha256': 'c' * 64, 'preflight_sha256': N.sha256(N._json(self.prior))}
        self.reads = []
        p = patch.object(N, '_read', side_effect=self.fake_read)
        p.start()
        self.addCleanup(p.stop)
        self.save()

    def fake_read(self, path, maximum=50000, **kwargs):
        self.reads.append((Path(path), maximum))
        return Path(path).read_bytes()

    def save(self, previous=None, attempt=None, previous_raw=None, attempt_raw=None):
        self.previous_raw = N._json(self.previous if previous is None else previous) if previous_raw is None else previous_raw
        self.attempt_raw = N._json(self.attempt if attempt is None else attempt) if attempt_raw is None else attempt_raw
        (self.control / ('live-maintenance-' + PIN) / 'previous_runtime.json').write_bytes(self.previous_raw)
        (self.control / 'native_current_start_attempt.json').write_bytes(self.attempt_raw)
        self.cfg = {'selected_package_sha256': PACKAGE,
                    'preflight': {'run_id': RUN, 'previous_config_sha256': N.sha256(self.previous_raw),
                                  'previous_start_attempt_sha256': N.sha256(self.attempt_raw)}}

    def run_check(self, cfg=None):
        return N._maintenance_previous_runtime(self.consumer, self.cfg if cfg is None else cfg, PIN)

    def refused(self, reason, cfg=None):
        with self.assertRaises(ContractError) as caught:
            self.run_check(cfg)
        self.assertEqual(str(caught.exception), reason)

    def test_the_named_previous_runtime_is_returned_byte_for_byte(self):
        self.assertEqual(self.run_check(), self.previous_raw)
        self.assertEqual(self.reads, [(self.control / ('live-maintenance-' + PIN) / 'previous_runtime.json', 50000),
                                      (self.control / 'native_current_start_attempt.json', 50000)])

    def test_the_previous_selection_must_be_the_live_runtime_of_this_package_and_run(self):
        reason = 'native_live_maintenance_previous_selection'
        cfg = dict(self.cfg, preflight=dict(self.cfg['preflight'], previous_config_sha256='9' * 64))
        self.refused(reason, cfg)
        cfg = dict(self.cfg, preflight=dict(self.cfg['preflight'], run_id='live-' + '9' * 32))
        self.refused(reason, cfg)
        for previous in (dict(self.previous, selected_package_sha256='9' * 64),
                         dict(self.previous, preflight=dict(self.prior, schema='native_current_TEST_runtime_v1')),
                         dict(self.previous, preflight=dict(self.prior, run_id='live-' + '9' * 32)),
                         {k: v for k, v in self.previous.items() if k != 'selected_package_sha256'},
                         {k: v for k, v in self.previous.items() if k != 'preflight'}):
            with self.subTest(previous=previous):
                self.save(previous=previous)
                self.refused(reason)

    def test_the_previous_start_attempt_must_name_the_same_plan_and_preflight(self):
        reason = 'native_live_maintenance_previous_start_identity'
        cfg = dict(self.cfg, preflight=dict(self.cfg['preflight'], previous_start_attempt_sha256='9' * 64))
        self.refused(reason, cfg)
        for change in (dict(schema_version=2), dict(reason='LIVE_MAINTENANCE'), dict(run_id='live-' + '9' * 32),
                       dict(package_sha256='9' * 64), dict(plan_sha256='9' * 64), dict(preflight_sha256='9' * 64),
                       dict(extra=1)):
            with self.subTest(change=change):
                self.save(attempt=dict(self.attempt, **change))
                self.refused(reason)
        self.save(attempt_raw=json.dumps(self.attempt, indent=1).encode())
        self.assertEqual(self.run_check(), self.previous_raw)


if __name__ == '__main__':
    unittest.main()
