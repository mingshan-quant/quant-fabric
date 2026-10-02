import importlib.util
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
            result = mock.Mock(returncode=1, stdout='{"status":"FAILED_CLOSED"}')
            runner = mock.Mock(return_value=result)
            outcome = namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)
            self.assertEqual(outcome['status'], 'FAILED_CLOSED')
            self.assertEqual(runner.call_args.kwargs['env']['QF_DELIVERY_TRIGGER'], 'hub_cognitive_observer')
            runner.side_effect = TimeoutError()
            self.assertEqual(namespace['run_github_delivery_consumer'](root, 'python3', runner=runner)['status'],
                             'CONSUMER_FAILURE')


if __name__ == '__main__':
    unittest.main()
