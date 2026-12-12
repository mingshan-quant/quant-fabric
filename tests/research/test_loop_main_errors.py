"""Real CLI process boundaries; inert iteration/SideWork, actual locks and state."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

CHILD = r'''"""Owned synthetic child: execute the real loop.py __main__ and --once path.

Only iteration and SideWork are replaced at main's call boundary. The actual
CLI exception handler, main(), core lock and state observation remain real.
"""
from pathlib import Path
import json
import runpy
import sys

repo, root, case = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
root.mkdir(parents=True, exist_ok=False)
sys.path.insert(0, str(repo))
sys.path.insert(0, str(repo/'core/producer'))
import supply_core as S

S.atomic(root/'freeze/rules.json', {'ranges': {'in_sample': '20250601-20260228'}})
S.atomic(root/'state/continuation.json', {'historical_field': 'PRESERVE_ORIGINAL'})
events = []

class InertSideWork:
    def __init__(self, actual_root):
        if Path(actual_root).resolve() != root:
            raise RuntimeError('fixture_root_changed')
        events.append('worker_init')
    def start(self):
        events.append('worker_start')
    def close(self):
        events.append('worker_close')

def iteration(actual_root):
    if Path(actual_root).resolve() != root:
        raise RuntimeError('fixture_root_changed')
    events.append('iteration')
    if case == 'body_blocking':
        raise BlockingIOError('SYNTHETIC_BODY_CORE_IO')
    if case == 'body_value':
        raise ValueError('SYNTHETIC_NON_LOCK_ERROR')
    if case == 'progress_then_wait' and events.count('iteration') == 1:
        return 'PROGRESS'
    return 'WAIT_FROZEN_RANGE'

target = repo/'core/producer/loop.py'
patched = False
def main_boundary(frame, event, arg):
    global patched
    if event == 'call' and frame.f_code.co_filename == str(target) and frame.f_code.co_name == 'main':
        frame.f_globals['iteration'] = iteration
        frame.f_globals['SideWork'] = InertSideWork
        patched = True
        sys.settrace(None)
    return main_boundary

held = None
if case == 'existing_lock':
    held = S.lock(root/'state/.core-loop.lock', wait=False)
    held.__enter__()
sys.argv = [str(target), '--root', str(root), '--once']
sys.settrace(main_boundary)
try:
    runpy.run_path(str(target), run_name='__main__')
except SystemExit as exc:
    code = exc.code if type(exc.code) is int else 1
finally:
    sys.settrace(None)
    if held is not None:
        held.__exit__(None, None, None)
    with S.lock(root/'state/.core-loop.lock', wait=False):
        released = True
    state = S.load(root/'state/continuation.json')
    observation = {'case': case, 'actual_loop_path': str(target),
        'actual_main_and_cli_entry_executed': True, 'optimized': bool(sys.flags.optimize),
        'main_boundary_injection_executed': patched, 'events': events,
        'loop_lock_reacquired_after_exit': released, 'state': state,
        'engine_calls': 0, 'network_calls': 0, 'production_effect': False}
    (root/'PROCESS_OBSERVATION.json').write_text(json.dumps(observation, sort_keys=True)+'\n')
raise SystemExit(code)
'''

class MainErrorBoundary(unittest.TestCase):
    def run_case(self, case):
        evidence = os.environ.get("QF_F1_PROCESS_EVIDENCE")
        if evidence:
            folder = Path(evidence)/case
            folder.mkdir(parents=True, exist_ok=False)
        else:
            temporary = tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            folder = Path(temporary.name)
        script = folder/"child.py"
        script.write_text(CHILD)
        root = folder/"inert-runtime"
        argv = [sys.executable, "-I", "-B", *(["-O"] if sys.flags.optimize else []),
                str(script), str(Path(__file__).resolve().parents[1]), str(root), case]
        process = subprocess.run(argv, capture_output=True, timeout=30)
        (folder/"PROCESS.stdout").write_bytes(process.stdout)
        (folder/"PROCESS.stderr").write_bytes(process.stderr)
        (folder/"PROCESS_RECEIPT.json").write_text(json.dumps({"argv": argv,
            "exit_code": process.returncode, "stdout_bytes": len(process.stdout),
            "stdout_sha256": hashlib.sha256(process.stdout).hexdigest(),
            "stderr_bytes": len(process.stderr),
            "stderr_sha256": hashlib.sha256(process.stderr).hexdigest()}, sort_keys=True)+"\n")
        self.assertTrue((root/"PROCESS_OBSERVATION.json").is_file(), process.stderr.decode())
        observation = json.loads((root/"PROCESS_OBSERVATION.json").read_bytes())
        self.assertTrue(observation["actual_main_and_cli_entry_executed"])
        self.assertTrue(observation["main_boundary_injection_executed"])
        self.assertTrue(observation["loop_lock_reacquired_after_exit"])
        self.assertEqual(observation["state"]["historical_field"], "PRESERVE_ORIGINAL")
        self.assertEqual(observation["engine_calls"], 0)
        self.assertEqual(observation["network_calls"], 0)
        self.assertEqual(observation["optimized"], bool(sys.flags.optimize))
        self.assertEqual(process.stderr, b"")
        return process, observation

    def test_body_blocking_io_is_visible_failure(self):
        process, observation = self.run_case("body_blocking")
        self.assertEqual(process.returncode, 1, process.stdout.decode())
        self.assertEqual(process.stdout, b"loop_error BlockingIOError\n")
        self.assertEqual(observation["state"]["action"], "LOOP_ERROR")
        self.assertEqual(observation["state"]["loop_error"], "BlockingIOError")
        self.assertEqual(observation["state"]["loop_error_reason"], "SYNTHETIC_BODY_CORE_IO")
        self.assertIn("checked_at", observation["state"])
        self.assertEqual(observation["events"], ["worker_init", "worker_start", "iteration", "worker_close"])

    def test_existing_outer_lock_retains_success_and_message(self):
        process, observation = self.run_case("existing_lock")
        self.assertEqual(process.returncode, 0)
        self.assertEqual(process.stdout, b"existing_loop_already_running\n")
        self.assertEqual(observation["events"], [])
        self.assertNotIn("loop_error", observation["state"])

    def test_other_error_keeps_original_cli_hard_failure(self):
        process, observation = self.run_case("body_value")
        self.assertEqual(process.returncode, 1)
        self.assertEqual(process.stdout, b"loop_error ValueError\n")
        self.assertNotIn("loop_error", observation["state"])
        self.assertEqual(observation["events"][-1], "worker_close")

    def test_once_wait_keeps_success_and_worker_cleanup(self):
        process, observation = self.run_case("wait")
        self.assertEqual((process.returncode, process.stdout), (0, b""))
        self.assertEqual(observation["events"], ["worker_init", "worker_start", "iteration", "worker_close"])
        self.assertNotIn("loop_error", observation["state"])

    def test_once_progress_keeps_drain_before_wait(self):
        process, observation = self.run_case("progress_then_wait")
        self.assertEqual((process.returncode, process.stdout), (0, b""))
        self.assertEqual(observation["events"], ["worker_init", "worker_start", "iteration", "iteration", "worker_close"])
        self.assertNotIn("loop_error", observation["state"])

if __name__ == "__main__":
    unittest.main()
