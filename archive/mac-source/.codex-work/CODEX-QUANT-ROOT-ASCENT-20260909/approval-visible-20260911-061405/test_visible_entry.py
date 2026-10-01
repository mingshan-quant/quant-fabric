"""Isolated launch UX tests. SSH is replaced, so no review or approval executes."""
import ast
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import time
import unittest

BASE = Path(__file__).resolve().parent
SCRIPT = BASE / 'Open_Hub_Hermes.command'
MOCK = '''#!/usr/bin/env python3
import json,os,sys
with open(os.environ['SSH_TEST_LOG'],'a') as f:f.write(json.dumps(sys.argv[1:])+'\\n')
if '--probe' in sys.argv[-1]:
 print('MOCK HUB IDENTITY: NO NETWORK OR MODEL')
 sys.exit(int(os.environ.get('SSH_TEST_FAILURE','0')))
print('MOCK LAUNCH ONLY: NO APPROVAL, NETWORK OR MODEL')
'''


class EntryTests(unittest.TestCase):
    def run_mock(self, response=None, fail=False, tty=True):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            fake = folder / 'ssh'
            fake.write_text(MOCK)
            fake.chmod(0o700)
            log = folder / 'calls.jsonl'
            env = dict(os.environ, PATH=str(folder) + os.pathsep + os.environ['PATH'],
                       SSH_TEST_LOG=str(log), SSH_TEST_FAILURE='1' if fail else '0')
            if not tty:
                p = subprocess.run(['zsh', str(SCRIPT)], input=b'\n', capture_output=True, env=env, timeout=3)
                return p.returncode, [], p.stdout.decode()
            master, slave = pty.openpty()
            p = subprocess.Popen(['zsh', str(SCRIPT)], stdin=slave, stdout=slave, stderr=slave, env=env)
            os.close(slave)
            output = b''
            try:
                until = time.monotonic() + 3
                while time.monotonic() < until:
                    if select.select([master], [], [], .05)[0]:
                        try: output += os.read(master, 65536)
                        except OSError: break
                    if '首次命令只核对冻结清单'.encode() in output or p.poll() is not None:
                        break
                if not fail:
                    self.assertIn('首次命令只核对冻结清单'.encode(), output)
                    time.sleep(.2)
                    before = [json.loads(row) for row in log.read_text().splitlines()]
                    self.assertEqual(len(before), 1)
                    self.assertIn('--probe', before[0][-1])
                    self.assertIsNone(p.poll())
                    if response is not None:
                        # Only the fake SSH process can be reached in these fixtures.
                        os.write(master, response)
                    else:
                        p.terminate()
                p.wait(timeout=3)
                calls = [json.loads(row) for row in log.read_text().splitlines()] if log.exists() else []
                return p.returncode, calls, output.decode(errors='replace')
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
                os.close(master)

    def test_noninteractive_input_cannot_launch(self):
        code, calls, _ = self.run_mock(tty=False)
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])

    def test_without_readiness_no_model_launch(self):
        _, calls, _ = self.run_mock()
        self.assertEqual(len(calls), 1)

    def test_identity_failure_no_model_launch(self):
        code, calls, _ = self.run_mock(fail=True)
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 1)

    def test_nonempty_input_cancels(self):
        code, calls, _ = self.run_mock(b'cancel\n')
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)

    def test_fixture_readiness_only_starts_one_mock_session(self):
        code, calls, _ = self.run_mock(b'\n')
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertIn('-tt', calls[1])
        self.assertNotIn('--probe', calls[1][-1])

    def test_unchanged_guard_no_approval_injection(self):
        source = (BASE / 'launch_attended_review.py').read_text()
        ast.parse(source)
        self.assertIn('69b6bc06069a5b63575d6cafbdd45486d4a36b4cc039c8af3f7985c10d0bee9f', source)
        for forbidden in ('child.stdin', 'communicate(input=', '--yolo', 'approval_callback=', 'stdin='):
            self.assertNotIn(forbidden, source)
        self.assertIn('guard.A = Path(__file__).resolve().parent', source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
