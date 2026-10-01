#!/usr/bin/env python3
"""Local control-flow/filesystem tests, never business qualification."""
import ast
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('window_under_test', HERE / 'governance_window.py')
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)


class InjectedFailure(Exception):
    pass


class ControlOnly:
    """Transition recorder, NOT a substitute for native business outcomes."""
    def __init__(self, *fail):
        self.fail = list(fail)
        self.events = []

    def event(self, value):
        self.events.append(value)
        if value in self.fail:
            self.fail.remove(value)
            raise InjectedFailure(value)

    def stop(self): self.event('stop')
    def drained(self): self.event('drained')
    def baseline(self, label): self.event('baseline:' + label)
    def delta(self, op, phase): self.event(op + ':' + phase)
    def native(self, phase): self.event('native:' + phase)
    def qualified(self): self.event('qualified')
    def restart(self): self.event('restart')
    def failure(self, exc, dirty, stopped, rollback_failed):
        self.event('failure:' + str(dirty))
    def recovery_failure(self, exc): self.event('recovery-failure')


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix='fixture-', dir=HERE) as name:
        yield Path(name)


class WindowTests(unittest.TestCase):
    def failing(self, *points):
        ops = ControlOnly(*points)
        with self.assertRaises(InjectedFailure):
            W.attended(ops)
        return ops.events

    def test_order_only_not_business_success(self):
        ops = ControlOnly()
        W.attended(ops)
        self.assertEqual(ops.events, ['stop', 'drained', 'baseline:before-deploy', 'deploy:drill',
            'native:drill', 'rollback:drill', 'baseline:after-drill', 'deploy:production',
            'native:production', 'qualified', 'restart'])

    def test_stop_or_drain_failure_never_restarts(self):
        for fail in ('stop', 'drained'):
            with self.subTest(fail=fail):
                events = self.failing(fail)
                self.assertNotIn('restart', events)
                self.assertNotIn('deploy:drill', events)

    def test_premutation_failure_revalidates_baseline(self):
        events = self.failing('baseline:before-deploy')
        self.assertEqual(events[-3:], ['failure:None', 'baseline:failure-restored', 'restart'])

    def test_first_deploy_failure_already_counts_as_mutation(self):
        events = self.failing('deploy:drill')
        self.assertEqual(events[-4:], ['failure:drill', 'rollback:drill', 'baseline:failure-restored', 'restart'])

    def test_native_failure_requires_real_tool_rollback_before_restart(self):
        for phase in ('drill', 'production'):
            with self.subTest(phase=phase):
                events = self.failing('native:' + phase)
                self.assertEqual(events[-4:], ['failure:' + phase, 'rollback:' + phase,
                                              'baseline:failure-restored', 'restart'])

    def test_planned_rollback_failure_keeps_fence_without_retry(self):
        events = self.failing('rollback:drill')
        self.assertEqual(events.count('rollback:drill'), 1)
        self.assertNotIn('restart', events)

    def test_recovery_failure_never_restarts(self):
        events = self.failing('native:production', 'rollback:production')
        self.assertEqual(events[-1], 'recovery-failure')
        self.assertNotIn('restart', events)

    def test_failed_baseline_probe_cannot_release_fence(self):
        events = self.failing('native:drill', 'baseline:failure-restored')
        self.assertNotIn('restart', events)

    def test_failure_receipt_write_error_keeps_fence(self):
        events = self.failing('native:drill', 'failure:drill')
        self.assertNotIn('restart', events)

    def test_restart_failure_refences(self):
        calls = []
        def control(*argv, **kwargs):
            calls.append(argv[0])
            if argv[0] == 'start':
                raise InjectedFailure('partial-start')
        obj = W.Window.__new__(W.Window)
        obj.H = SimpleNamespace(UNITS=['existing-unit'], systemctl=control)
        obj.drained = lambda: calls.append('drained')
        with self.assertRaises(InjectedFailure):
            obj.restart()
        self.assertEqual(calls, ['drained', 'start', 'stop', 'drained'])

    def test_output_and_transactions_reject_dangling_symlinks(self):
        with fixture() as root:
            site, tools = root / 'site', root / 'tools'
            site.mkdir()
            tools.mkdir()
            output = site / 'window-test-01'
            txns = W.new_paths(site, tools / 'deploy_delta.py', output)
            self.assertEqual(txns['drill'].parent, tools)
            txns['drill'].symlink_to(root / 'absent')
            with self.assertRaisesRegex(ValueError, 'transaction_must_be_absent'):
                W.new_paths(site, tools / 'deploy_delta.py', output)
            txns['drill'].unlink()
            output.symlink_to(root / 'absent')
            with self.assertRaisesRegex(ValueError, 'output_must_be_absent'):
                W.new_paths(site, tools / 'deploy_delta.py', output)

    def test_existing_locks_real_contention_identity_and_no_creation(self):
        with fixture() as root:
            lock = root / 'existing.lock'
            lock.write_bytes(b'existing-lock-bytes')
            before = lock.stat().st_ino
            with W.existing_locks([lock]) as check:
                child = subprocess.run([sys.executable, '-I', '-B', '-c',
                    'import fcntl,sys; f=open(sys.argv[1],"rb"); '
                    'fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)', str(lock)], capture_output=True)
                self.assertNotEqual(child.returncode, 0)
                self.assertIn(b'BlockingIOError', child.stderr)
                check()
            self.assertEqual(lock.stat().st_ino, before)
            self.assertEqual(lock.read_bytes(), b'existing-lock-bytes')
            with self.assertRaises(FileNotFoundError):
                with W.existing_locks([root / 'missing.lock']):
                    self.fail('missing lock created')
            self.assertFalse((root / 'missing.lock').exists())

    def test_trace_retains_original_and_rejects_unknown_source(self):
        with fixture() as root:
            script = root / 'supply.py'
            original = hashlib.sha256(b'old').hexdigest()
            material = hashlib.sha256(b'material').hexdigest()
            final = hashlib.sha256(b'final').hexdigest()
            trace = {'parse_errors': [], 'api_main_reaches_material': True,
                     'records': {'supply': {'path': str(script), 'sha256': original}}}
            gov = {'before': {script.name: material}, 'after': {script.name: final}}
            script.write_bytes(b'material')
            result = W.trace_readback(trace, root, {script.name: material}, gov)
            self.assertEqual(result['supply']['original_sha256'], original)
            self.assertEqual(trace['records']['supply']['sha256'], original)
            script.write_bytes(b'final')
            with self.assertRaises(ValueError):
                W.trace_readback(trace, root, {script.name: material}, gov)
            W.trace_readback(trace, root, {script.name: material}, gov, True)
            script.write_bytes(b'unknown')
            with self.assertRaisesRegex(ValueError, 'unqualified_consumer_source_change'):
                W.trace_readback(trace, root, {script.name: material}, gov, True)

    def test_prepare_child_refuses_unisolated_real_subprocess(self):
        result = subprocess.run([sys.executable, '-I', '-B', str(HERE / 'governance_window.py'),
            '--_prepare', '--root', str(HERE), '--bindings', str(HERE / 'absent'),
            '--bindings-sha256', '0' * 64, '--allocation-sha256', '0' * 64], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'OS_network_namespace_required', result.stderr)

    def test_native_audit_real_subprocess_denies_side_effects(self):
        with fixture() as root:
            code = '''import importlib.util,sys
from pathlib import Path
spec=importlib.util.spec_from_file_location("guard",sys.argv[1])
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
import socket,subprocess
sys.addaudithook(module.deny_native_side_effects)
denied=[]
for name,call in [("write",lambda:Path(sys.argv[2]).write_text("forbidden")),
                  ("socket",lambda:socket.socket()),
                  ("child",lambda:subprocess.run([sys.executable,"-c","pass"]))]:
    try: call()
    except (ValueError,PermissionError): denied.append(name)
assert denied==["write","socket","child"],denied
print("audit-denials-passed")
'''
            target = root / 'must-not-exist'
            result = subprocess.run([sys.executable, '-I', '-B', '-c', code,
                str(HERE / 'governance_window.py'), str(target)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(target.exists())
            self.assertIn(b'audit-denials-passed', result.stdout)

    def test_candidate_overlay_mount_plan_preserves_host_and_omits_untraced(self):
        with fixture() as root:
            scripts, candidates = root / '10_scripts', root / 'candidate'
            scripts.mkdir()
            candidates.mkdir()
            original = b'# original known source\n'
            replacement = b'# synthetic candidate source\n'
            old_sha = hashlib.sha256(original).hexdigest()
            new_sha = hashlib.sha256(replacement).hexdigest()
            (scripts / 'known.py').write_bytes(original)
            (scripts / 'untraced.py').write_bytes(b'# must not be included\n')
            (candidates / 'known.py').write_bytes(replacement)
            (candidates / W.NEW).write_bytes(replacement)
            rows = {'known': {'path': str(scripts / 'known.py'), 'current_sha256': old_sha}}
            plan = W.candidate_overlay(scripts, rows, {'known.py': old_sha, W.NEW: None},
                {'known.py': new_sha, W.NEW: new_sha}, candidates)
            self.assertEqual(set(plan['files']), {'known.py', W.NEW})
            self.assertEqual(plan['files'][W.NEW]['source'], str(candidates / W.NEW))
            argv = W.overlay_arguments(plan)
            self.assertEqual(argv[:2], ['--tmpfs', str(scripts)])
            self.assertEqual(argv[-2:], ['--remount-ro', str(scripts)])
            self.assertEqual(argv.count('--ro-bind'), 2)
            self.assertEqual((scripts / 'known.py').read_bytes(), original)
            self.assertFalse((scripts / W.NEW).exists())
            self.assertNotIn('untraced.py', plan['files'])

    def test_candidate_overlay_rejects_unbound_changes(self):
        with fixture() as root:
            path = root / 'known.py'
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'source_or_reference_changed'):
                W.candidate_overlay(root, {}, {'known.py': '0' * 64}, {}, root)

    def test_candidate_overlay_bounded_and_no_path_traversal(self):
        with fixture() as root:
            with self.assertRaisesRegex(ValueError, 'bounded_overlay_file_count_exceeded'):
                W.candidate_overlay(root, {}, {f'x{i}.py': '0' * 64
                    for i in range(W.MAX_OVERLAY_FILES + 1)}, {}, root)
            with self.assertRaisesRegex(ValueError, 'invalid_candidate_filename'):
                W.candidate_overlay(root, {}, {}, {'../outside.py': '0' * 64}, root)

    def test_candidate_preflight_mode_never_enters_attended_path(self):
        for apply, fail in ((False, False), (False, True), (True, True)):
            with self.subTest(apply=apply, fail=fail), fixture() as root:
                obj = W.Window.__new__(W.Window)
                events = []
                obj.a = SimpleNamespace(apply=apply, candidate_preflight=not apply)
                obj.output = root / 'output'
                obj.before, obj.old_pids, obj.req, obj.inputs, obj.txns = {}, [], {}, [], {}
                obj.precheck = lambda: events.append('precheck')
                obj.save = lambda *args: events.append('evidence')
                obj.H = SimpleNamespace(LOCKS=[root / 'must-not-acquire'])
                def preflight():
                    events.append('candidate-preflight')
                    if fail:
                        raise InjectedFailure('candidate-qualification-failed')
                obj.candidate_preflight = preflight
                if fail:
                    with self.assertRaises(InjectedFailure):
                        obj.run()
                else:
                    result = obj.run()
                    self.assertFalse(result['services_paused'])
                    self.assertFalse(result['production_code_changed'])
                self.assertEqual(events, ['precheck', 'evidence', 'candidate-preflight'])
                self.assertFalse((root / 'must-not-acquire').exists())

    def test_no_registration_or_dispatch_calls(self):
        tree = ast.parse((HERE / 'governance_window.py').read_bytes())
        calls = [node.func for node in ast.walk(tree) if isinstance(node, ast.Call)]
        names = {node.attr if isinstance(node, ast.Attribute) else node.id
                 for node in calls if isinstance(node, (ast.Attribute, ast.Name))}
        self.assertIn('prepare_registration', names)
        self.assertFalse(names & {'register_successor06', 'finish_readback', 'initial_material',
                                  'replace_checked', 'dispatch', 'create_task'})
        self.assertEqual(W.SITE_SHA, hashlib.sha256((HERE.parent / 'site_window.py').read_bytes()).hexdigest())
        self.assertEqual(W.PRIMITIVES_SHA, hashlib.sha256((HERE.parent / 'material-deployment/deploy_material.py').read_bytes()).hexdigest())
        self.assertEqual(W.PROBE_SHA, hashlib.sha256((HERE.parent / 'material-deployment/probe_material.py').read_bytes()).hexdigest())
        self.assertEqual(W.GOVERNANCE_SHA, hashlib.sha256((HERE.parent / 'governance/deploy_delta.py').read_bytes()).hexdigest())


if __name__ == '__main__':
    with (HERE / 'local-failure-tests.txt').open('w') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(WindowTests))
    report = {'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'status': 'LOCAL_CONTROL_TESTS_PASSED' if result.wasSuccessful() else 'LOCAL_TESTS_FAILED',
        'window_sha256': hashlib.sha256((HERE / 'governance_window.py').read_bytes()).hexdigest(),
        'test_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'reviewed_inputs': {'site_window': W.SITE_SHA, 'deploy_delta': W.GOVERNANCE_SHA,
                            'deploy_material': W.PRIMITIVES_SHA, 'probe_material': W.PROBE_SHA},
        'platform': sys.platform, 'network': 'OS_DENIED', 'writes': 'governance-window only',
        'control_flow_faults': 'explicit test doubles; not native business qualification',
        'real_subprocess_checks': ['existing flock contention', 'unisolated prepare refusal',
                                   'native audit write/socket/child denials'],
        'actual_bindings_tested': False, 'Hub_tested': False, 'Linux_bwrap_tested': False,
        'material_acceptance': False, 'governance_acceptance': False}
    (HERE / 'local-failure-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)
