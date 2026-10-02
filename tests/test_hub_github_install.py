import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location('installer', Path(__file__).parents[1]/'deploy/hub_github/install.py')
i = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(i)
FIXTURE = '''import json, subprocess, os
from pathlib import Path
from datetime import datetime, timezone
def run_third_eye_consumer(root, python):
    pass
def main():
    now = datetime.now(timezone.utc)
    
    # Read latest self_question
    return
'''


class InstallTests(unittest.TestCase):
    def test_post_receipt_exception_and_crash_restore_binding_and_consumer_behavior(self):
        for hard_stop, change_source in ((False, True), (True, True), (False, False), (True, False)):
            with self.subTest(hard_stop=hard_stop, change_source=change_source), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                (root/'10_scripts').mkdir()
                observer = root/'10_scripts/hub_cognitive_observer.py'
                observer.write_text(FIXTURE)
                source, config = root/'source.py', root/'config.json'
                source.write_text('def probe(): return "old"\n')
                config.write_text('{"enabled":true,"production_execution":false}')
                initial = i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock')
                report = root/'04_reports/github_delivery_receiver_install'
                receipt = report/'receipt.json'
                original_receipt = receipt.read_bytes()
                original_code = (root/'10_scripts/hub_github_delivery.py').read_bytes()
                if change_source:
                    source.write_text('def probe(): return "new"\n')
                original_atomic = i.atomic
                def fail_after_receipt(path, raw, mode=0o600):
                    if not hard_stop and path.name.startswith('transaction-') and json.loads(raw).get('status') == 'COMMITTED':
                        raise OSError('injected commit journal failure')
                    original_atomic(path, raw, mode)
                    if hard_stop and path == receipt:
                        raise KeyboardInterrupt('injected hard stop after receipt')
                with mock.patch.object(i, 'atomic', side_effect=fail_after_receipt), self.assertRaises(KeyboardInterrupt if hard_stop else OSError):
                    i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock', initial['receiver_sha256'])
                if hard_stop:
                    binding = json.loads(receipt.read_text())
                    journal = report/('transaction-'+binding['transaction']+'.json')
                    self.assertEqual(i.recover(root, journal, root/'lock')['status'], 'RECOVERED_ROLLBACK')
                self.assertEqual(receipt.read_bytes(), original_receipt)
                self.assertEqual((root/'10_scripts/hub_github_delivery.py').read_bytes(), original_code)
                namespace = {}
                exec(observer.read_text(), namespace)
                runner = mock.Mock(return_value=mock.Mock(returncode=0, stdout='{"status":"COMPLETED","production_execution":false,"economic_evidence_created":false}'))
                self.assertEqual(namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)['status'], 'COMPLETED')
                runner.assert_called_once()

    def test_receiver_upgrade_and_cas_rollback_restore_behavior_and_guard_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'10_scripts').mkdir()
            observer = root/'10_scripts/hub_cognitive_observer.py'
            observer.write_text(FIXTURE)
            source, config = root/'source.py', root/'config.json'
            old = b'def probe(): return "old-custody"\n'
            new = b'def probe(): return "new-custody"\n'
            source.write_bytes(old)
            config.write_text('{"enabled":true,"production_execution":false}')
            installed = i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock')
            observer_identity = i.sha(observer.read_bytes())
            source.write_bytes(new)
            upgraded = i.install(root, source, config, observer_identity, root/'lock', i.sha(old))
            self.assertEqual(i.sha(observer.read_bytes()), observer_identity)
            namespace = {}
            exec((root/'10_scripts/hub_github_delivery.py').read_bytes(), namespace)
            self.assertEqual(namespace['probe'](), 'new-custody')
            source.write_bytes(old)
            rolled_back = i.install(root, source, config, observer_identity, root/'lock', i.sha(new))
            namespace = {}
            exec((root/'10_scripts/hub_github_delivery.py').read_bytes(), namespace)
            self.assertEqual(namespace['probe'](), 'old-custody')
            receipt = json.loads((root/'04_reports/github_delivery_receiver_install/receipt.json').read_text())
            self.assertEqual(receipt['receiver_sha256'], installed['receiver_sha256'])
            self.assertEqual(receipt['config_sha256'], installed['config_sha256'])
            self.assertEqual(receipt['observer_sha256'], upgraded['observer_sha256'])
            journal = json.loads((root/'04_reports/github_delivery_receiver_install'/
                                ('transaction-'+rolled_back['transaction']+'.json')).read_text())
            self.assertEqual(journal['status'], 'COMMITTED')

    def test_install_idempotency_and_functional_rollback(self):
        patched = i.patch(FIXTURE.encode())
        self.assertEqual(i.patch(patched), patched)
        self.assertEqual(i.remove_hook(patched), FIXTURE.encode())
        namespace = {}
        exec(i.remove_hook(patched), namespace)
        self.assertIsNone(namespace['main']())

    def test_layout_conflict(self):
        with self.assertRaisesRegex(ValueError, 'OBSERVER_LAYOUT_CHANGED'):
            i.patch(b'def main(): pass\n')

    def test_hook_invocation_is_early_and_failure_is_local(self):
        patched = i.patch(FIXTURE.encode()).decode()
        self.assertLess(patched.index(i.CALL), patched.index('# Read latest self_question'))
        namespace = {}
        exec(patched, namespace)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'09_configs/github-delivery').mkdir(parents=True)
            (root/'10_scripts').mkdir()
            (root/'09_configs/github-delivery/receiver.json').write_text('{}')
            (root/'10_scripts/hub_github_delivery.py').write_text('')
            report = root/'04_reports/github_delivery_receiver_install'
            report.mkdir(parents=True)
            (report/'receipt.json').write_text(json.dumps({'transaction': 'a'*64,
                'receiver_sha256': hashlib.sha256(b'').hexdigest(), 'config_sha256': hashlib.sha256(b'{}').hexdigest()}))
            (report/('transaction-'+'a'*64+'.json')).write_text('{"status":"COMMITTED"}')
            result = mock.Mock(returncode=1, stdout='{"status":"FAILED_CLOSED","production_execution":false,"economic_evidence_created":false}')
            runner = mock.Mock(return_value=result)
            outcome = namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)
            self.assertEqual(outcome['status'], 'FAILED_CLOSED')
            self.assertEqual(runner.call_args.kwargs['env']['QF_DELIVERY_TRIGGER'], 'hub_cognitive_observer')
            runner.side_effect = TimeoutError()
            self.assertEqual(namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)['status'],
                             'CONSUMER_FAILURE')

    def test_install_last_step_failure_restores_original_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'10_scripts').mkdir()
            observer = root/'10_scripts/hub_cognitive_observer.py'
            observer.write_text(FIXTURE)
            source = root/'source.py'
            source.write_text('print("only component")\n')
            config = root/'config.json'
            config.write_text('{"enabled":true,"production_execution":false}')
            real_atomic = i.atomic
            def fail_receipt(path, raw, mode=0o600):
                if path.name == 'receipt.json':
                    raise OSError('injected final receipt failure')
                return real_atomic(path, raw, mode)
            with mock.patch.object(i, 'atomic', side_effect=fail_receipt), self.assertRaises(OSError):
                i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock')
            self.assertEqual(observer.read_text(), FIXTURE)
            self.assertFalse((root/'10_scripts/hub_github_delivery.py').exists())
            self.assertFalse((root/'09_configs/github-delivery/receiver.json').exists())
            namespace = {}
            exec(observer.read_text(), namespace)
            self.assertIsNone(namespace['main']())

    def test_crashed_install_requires_recovery_then_restores_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'10_scripts').mkdir()
            observer = root/'10_scripts/hub_cognitive_observer.py'
            observer.write_text(FIXTURE)
            source = root/'source.py'
            source.write_text('print("custody only")\n')
            config = root/'config.json'
            config.write_text('{"enabled":true,"production_execution":false}')
            real_atomic = i.atomic
            def crash_after_activation(path, raw, mode=0o600):
                real_atomic(path, raw, mode)
                if path == observer:
                    raise KeyboardInterrupt('simulated hard stop')
            with mock.patch.object(i, 'atomic', side_effect=crash_after_activation), self.assertRaises(KeyboardInterrupt):
                i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock')
            namespace = {}
            exec(observer.read_text(), namespace)
            runner = mock.Mock()
            self.assertEqual(namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)['status'],
                             'CONSUMER_FAILURE')
            runner.assert_not_called()
            journal = next((root/'04_reports/github_delivery_receiver_install').glob('transaction-*.json'))
            original_journal = journal.read_bytes()
            with self.assertRaisesRegex(ValueError, 'PENDING_INSTALL_RECOVERY_REQUIRED'):
                i.install(root, source, config, i.sha(observer.read_bytes()), root/'lock')
            self.assertEqual(journal.read_bytes(), original_journal)
            self.assertEqual(i.recover(root, journal, root/'lock')['status'], 'RECOVERED_ROLLBACK')
            self.assertEqual(observer.read_text(), FIXTURE)
            namespace = {}
            exec(observer.read_text(), namespace)
            self.assertIsNone(namespace['main']())


if __name__ == '__main__':
    unittest.main()
