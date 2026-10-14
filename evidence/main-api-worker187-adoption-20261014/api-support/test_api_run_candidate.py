"""Affected loader and process-binding regressions; no application imports."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).absolute().parent
OUT = HERE / 'api-candidate'


def load(name, source):
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load('api_producer_transaction_candidate_test', HERE / 'deploy_api_producer_profile.py')
        cls.original, cls.Host, cls.Transaction, _, _, _, cls.receipt = cls.adapter.configure(OUT)
        cls.profile = json.loads((OUT / 'run/profile.json').read_bytes())
        cls.helper = load('api_producer_RUN_profile_test', OUT / 'run/runtime/research_run_profile.py')

    def test_full_profile_retains_original_role_bounds(self):
        pins = self.helper.contract(self.profile, self.profile['profiles']['control'])
        self.assertEqual(len(pins), 87)
        total = 0
        for name, pin in pins.items():
            raw = (OUT / 'run/runtime' / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin)
            total += len(raw)
        self.assertEqual(total, 2060014)
        self.assertEqual(self.receipt['roles'], {'control': 31, 'material': 24, 'result': 32})

    def test_owner_delta_preserves_each_distinct_consumer(self):
        for label, before in (('API_and_daemon_next', 'consumer_owner_scope.json'), ('observer', 'observer_owner_scope.json')):
            original = json.loads((OUT / 'preimages' / before).read_bytes())
            new = json.loads((OUT / self.receipt['owners'][label]['local']).read_bytes())
            main = '/opt/quant-fabric/06_services/cloud-hub-api/main.py'
            new['entrypoints'][main] = original['entrypoints'][main]
            new['import_modules']['main']['sha256'] = original['import_modules']['main']['sha256']
            self.assertEqual(original, new)

    def test_plain_and_TLS_launchers_both_import_ASGI(self):
        for name in ('run.sh', 'run-tls.sh'):
            raw = (OUT / 'launchers' / name).read_text()
            self.assertIn('-- main:app', raw)
            self.assertIn('--entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn', raw)
        self.assertIn('--port 18081', (OUT / 'launchers/run.sh').read_text())
        self.assertIn('--port 18443', (OUT / 'launchers/run-tls.sh').read_text())

    def process(self, index, new, change=None):
        expected = self.original.api_binding(index, new)
        argv = ['python', str(Path(expected['--profile']).parent / 'runtime/research_run_bootstrap.py')]
        for key, value in expected.items():
            if key != 'tail':
                argv.extend([key, value])
        if expected['tail']:
            argv.extend(['--', *expected['tail']])
        if change:
            change(argv)
        with patch.object(self.original, 'read', return_value=('\0'.join(argv) + '\0').encode()):
            return self.Host(None).proc_binding({'Id': self.original.APIS[index], 'MainPID': '123'})

    def test_plain_and_TLS_original_and_new_proc_bindings(self):
        for index in (0, 1):
            for new in (False, True):
                self.assertEqual(self.process(index, new), self.original.api_binding(index, new))

    def test_duplicate_binding_refuses(self):
        with self.assertRaises(self.original.Refuse):
            self.process(0, True, lambda argv: argv.extend(['--profile', '/foreign/profile.json']))

    def test_wrong_bootstrap_refuses(self):
        with self.assertRaises(self.original.Refuse):
            self.process(0, True, lambda argv: argv.__setitem__(1, '/foreign/research_run_bootstrap.py'))

    def test_wrong_port_does_not_match_expected_binding(self):
        observed = self.process(0, True, lambda argv: argv.__setitem__(argv.index('--port') + 1, '9999'))
        self.assertNotEqual(observed, self.original.api_binding(0, True))

    def test_original_transaction_run_and_recovery_are_inherited(self):
        for method in ('run', 'rollback', 'observe', 'resume_coherent_after_recovery_abort'):
            self.assertIs(getattr(self.Transaction, method), getattr(self.original.Transaction, method))
        self.assertIs(self.Host.workers, self.original.Host.workers)
        self.assertIs(self.Host.no_window_claims, self.original.Host.no_window_claims)

    def test_aligned_cut_uses_new_heartbeat_without_weakening_freshness(self):
        clock = [1000.0]
        class Host:
            def workers(inner):
                from datetime import datetime, timezone
                stamp = 966 if clock[0] < 1028 else 1028
                return {'timestamp': datetime.fromtimestamp(stamp, timezone.utc).isoformat()}
        class Journal:
            def event(inner, *args, **kwargs):
                pass
        def sleep(seconds):
            clock[0] += seconds
        transaction = self.Transaction(Host(), Journal(), None, None, {},
                                       sleep=sleep, clock=lambda: clock[0], wall=lambda: clock[0])
        with patch.object(self.original.Transaction, 'preflight', return_value=None):
            transaction.preflight()
        self.assertEqual(clock[0], 1028)
        self.assertEqual(self.original.timestamp(transaction.initial_heartbeat['timestamp']), 1028)

    def test_missing_aligned_heartbeat_refuses_before_service_action(self):
        clock = [1000.0]
        class Host:
            def workers(inner):
                from datetime import datetime, timezone
                return {'timestamp': datetime.fromtimestamp(clock[0] - 30, timezone.utc).isoformat()}
        class Journal:
            def event(inner, *args, **kwargs):
                pass
        def sleep(seconds):
            clock[0] += seconds
        transaction = self.Transaction(Host(), Journal(), None, None, {},
                                       sleep=sleep, clock=lambda: clock[0], wall=lambda: clock[0])
        with patch.object(self.original.Transaction, 'preflight', return_value=None):
            with self.assertRaisesRegex(self.original.Refuse, 'fresh_heartbeat_cut_unavailable_no_stop'):
                transaction.preflight()

    def test_read_or_journal_delay_cannot_accept_a_late_cut(self):
        from datetime import datetime, timezone
        for delayed_operation in ('read', 'journal'):
            clock = [1000.0]
            class Host:
                def workers(inner):
                    if delayed_operation == 'read':
                        clock[0] += 76
                    return {'timestamp': datetime.fromtimestamp(clock[0], timezone.utc).isoformat()}
            class Journal:
                def event(inner, event, **kwargs):
                    if delayed_operation == 'journal' and event == 'heartbeat_cut_ready_observation':
                        clock[0] += 76
            transaction = self.Transaction(Host(), Journal(), None, None, {},
                                           sleep=lambda seconds: None, clock=lambda: clock[0], wall=lambda: clock[0])
            with patch.object(self.original.Transaction, 'preflight', return_value=None):
                with self.assertRaisesRegex(self.original.Refuse, 'fresh_heartbeat_cut_unavailable_no_stop'):
                    transaction.preflight()

    def test_original_API_definitions_are_preserved(self):
        old = ast.parse((OUT / 'preimages/main.py').read_bytes())
        new = ast.parse((OUT / 'main.py').read_bytes())
        added = {'DFiniteEffectV2Request', 'finite_D_effect_v2_register', 'finite_D_effect_v2_readback', 'finite_D_current_mediated_cut'}
        remaining = [n for n in new.body if getattr(n, 'name', None) not in added]
        self.assertEqual(ast.dump(old), ast.dump(ast.Module(body=remaining, type_ignores=[])))


if __name__ == '__main__':
    unittest.main()
