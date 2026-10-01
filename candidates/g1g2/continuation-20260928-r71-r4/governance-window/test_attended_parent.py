#!/usr/bin/env python3
"""Real local processes/flocks; synthetic children and Main resolution, no services."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
OBSERVATIONS = []


class ParentTests(unittest.TestCase):
    def scenario(self, child_code, timeout, expected_event):
        with tempfile.TemporaryDirectory(prefix='parent-fixture-', dir=HERE) as name:
            root = Path(name)
            locks = [root / 'observer.lock', root / 'orchestrator.lock']
            for path in locks:
                path.write_bytes(b'existing')
            driver = '''import importlib.util,sys
from pathlib import Path
spec=importlib.util.spec_from_file_location("keeper",sys.argv[1])
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
root=Path(sys.argv[2])
module.run_session(root/"control",[root/"observer.lock",root/"orchestrator.lock"],
    [sys.executable,"-I","-B","-c",sys.argv[3]],float(sys.argv[4]),{"test":"synthetic-child-no-services"})
'''
            with (root / 'parent.stdout').open('wb') as stdout, (root / 'parent.stderr').open('wb') as stderr:
                parent = subprocess.Popen([sys.executable, '-I', '-B', '-c', driver,
                    str(HERE / 'attended_parent.py'), str(root), child_code, str(timeout)],
                    stdout=stdout, stderr=stderr, start_new_session=True)
                try:
                    expected = root / 'control' / ('002-' + expected_event + '.json')
                    deadline = time.monotonic() + 8
                    while not expected.exists() and time.monotonic() < deadline and parent.poll() is None:
                        time.sleep(0.01)
                    self.assertTrue(expected.exists(), (root / 'parent.stderr').read_text())
                    self.assertIsNone(parent.poll())
                    owner = json.loads((root / 'control/owner.json').read_bytes())
                    contentions = []
                    for path in locks:
                        child = subprocess.run([sys.executable, '-I', '-B', '-c',
                            'import fcntl,sys; f=open(sys.argv[1],"rb"); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)',
                            str(path)], capture_output=True)
                        self.assertNotEqual(child.returncode, 0)
                        self.assertIn(b'BlockingIOError', child.stderr)
                        contentions.append(child.stderr.decode())
                    # Missing Main resolution must not release on a bare signal.
                    os.kill(parent.pid, signal.SIGUSR1)
                    deadline = time.monotonic() + 3
                    rejected = root / 'control/003-resolution-rejected.json'
                    while not rejected.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertTrue(rejected.exists())
                    self.assertIsNone(parent.poll())
                    evidence = root / 'synthetic-Main-resolution-evidence.json'
                    evidence.write_text('{"scope":"local control fixture, not a real service qualification"}\n')
                    resolution = {'owner': owner, 'action': 'RELEASE_AFTER_MAIN_RESOLUTION',
                        'state': 'VERIFIED_STOPPED', 'evidence': {'path': str(evidence),
                        'sha256': hashlib.sha256(evidence.read_bytes()).hexdigest()}}
                    (root / 'control/resolution.json').write_text(json.dumps(resolution))
                    os.kill(parent.pid, signal.SIGUSR1)
                    self.assertEqual(parent.wait(timeout=5), 0)
                    self.assertTrue((root / 'control/release.json').is_file())
                    for path in locks:
                        child = subprocess.run([sys.executable, '-I', '-B', '-c',
                            'import fcntl,sys; f=open(sys.argv[1],"rb"); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)',
                            str(path)], capture_output=True)
                        self.assertEqual(child.returncode, 0)
                    OBSERVATIONS.append({'case': self.id(), 'child_event': json.loads(expected.read_bytes()),
                        'raw_stdout': (root / 'parent.stdout').read_text(),
                        'raw_stderr': (root / 'parent.stderr').read_text(), 'real_contentions': contentions})
                finally:
                    if parent.poll() is None:
                        os.killpg(parent.pid, signal.SIGKILL)
                        parent.wait(timeout=3)

    def test_failed_child_retains_locks_until_Main_resolution(self):
        self.scenario('raise SystemExit(17)', 2, 'child-ended')

    def test_success_also_requires_Main_resolution(self):
        self.scenario('print("synthetic child, no service action")', 2, 'child-ended')

    def test_timeout_only_kills_child_and_retains_parent(self):
        self.scenario('import time; time.sleep(30)', 0.2, 'handoff-required')


if __name__ == '__main__':
    with (HERE / 'parent-tests-r1.txt').open('x') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(ParentTests))
    report = {'status': 'LOCAL_PARENT_CONTROL_PASSED' if result.wasSuccessful() else 'FAILED',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'parent_sha256': hashlib.sha256((HERE / 'attended_parent.py').read_bytes()).hexdigest(),
        'test_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'observations': OBSERVATIONS, 'Hub_systemd_or_actual_business_tested': False,
        'real_processes_and_flocks': True, 'Main_resolution': 'synthetic control fixture only', 'acceptance': False}
    with (HERE / 'parent-tests-r1.json').open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'observations'}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
