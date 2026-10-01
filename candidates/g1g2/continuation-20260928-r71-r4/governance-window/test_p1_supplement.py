#!/usr/bin/env python3
"""Affected-delta evidence; service outcomes are explicit local models, not Hub claims."""
from contextlib import redirect_stderr
import fcntl
import hashlib
import importlib.util
import io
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


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


W = module('delta_window', HERE / 'governance_window.py')
C = module('delta_collector', HERE / 'collect_dependencies.py')
OLD = module('retained_tests', HERE / 'test_governance_window.py')
H = W.load(HERE.parent / 'site_window.py', W.SITE_SHA, 'site_receipts_only')
OBSERVATIONS = []


class DeltaTests(unittest.TestCase):
    def fixture(self):
        temp = tempfile.TemporaryDirectory(prefix='delta-fixture-', dir=HERE)
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def service_model(self, root, mutated, restore=True, probe=True):
        obj = W.Window.__new__(W.Window)
        states = {'cron': False, 'daemon': True, 'api': True, 'tls': True}
        events = []
        def systemctl(op, *args, **kwargs):
            events.append([op, *args])
            if op == 'stop':
                raise RuntimeError('model-stop-failed')
            if op == 'start':
                if restore:
                    states.update({k: True for k in states})
                    return ''
                states['tls'] = True
                raise RuntimeError('model-start-failed')
            unit = args[0]
            return '\n'.join(['ActiveState=' + ('active' if states[unit] else 'inactive'),
                'SubState=' + ('running' if states[unit] else 'dead'),
                'MainPID=' + ('123456' if states[unit] else '0'), 'ControlPID=0', 'Job='])
        obj.H = SimpleNamespace(UNITS=list(states), systemctl=systemctl, PYTHON=sys.executable,
            consumers=lambda names: [{'pid': 123456}] if any(states.values()) else [], active_tasks=lambda: [])
        obj.names, obj.mutated, obj.output = {'source'}, mutated, root
        obj.check_locks = lambda: None
        obj.unchanged = lambda: events.append(['exact-trace'])
        obj.exact = lambda: events.append(['exact-baseline'])
        obj.drained = lambda: None
        obj.probe, obj.scripts = root / 'not-executed-probe.py', root / 'not-executed-scripts'
        obj.a = SimpleNamespace(bundle_root=str(root))
        def command(*args):
            events.append(['baseline-probe-model'])
            if not probe:
                raise ValueError('model-baseline-probe-failed')
            return {'status': 'FROZEN_FIXTURE_BEHAVIOR_OK'}
        obj.command = command
        obj.save = lambda name, data: H.save(root / name, data)
        return obj, states, events

    def handback(self, obj, error):
        raw = io.StringIO()
        with redirect_stderr(raw):
            value = obj.failure_handback(error)
        saved = json.loads((obj.output / 'failure-handback.json').read_bytes())
        self.assertEqual(saved, value)
        OBSERVATIONS.append({'case': self.id(), 'receipt': saved, 'raw_stderr': raw.getvalue()})
        return value

    def test_F1_coherent_baseline_restore_is_not_reported_stopped(self):
        obj, states, events = self.service_model(self.fixture(), False)
        receipt = self.handback(obj, RuntimeError('initial-partial-stop'))
        self.assertEqual(receipt['status'], 'COHERENT_PREMUTATION_BASELINE_RESTORED')
        self.assertTrue(receipt['parent_release_permitted'])
        self.assertFalse(receipt['final']['verified_stopped'])
        self.assertEqual(sum(x[0] == 'stop' for x in events), 1)
        self.assertTrue(all(states.values()))

    def test_F1_failed_restoration_requires_Main_control(self):
        obj, _, _ = self.service_model(self.fixture(), False, probe=False)
        receipt = self.handback(obj, RuntimeError('initial-partial-stop'))
        self.assertEqual(receipt['status'], 'UNKNOWN_OR_PARTIAL_MAIN_RETAINS_CONTROL')
        self.assertFalse(receipt['parent_release_permitted'])
        self.assertIsNotNone(receipt['restoration_error'])

    def test_F2_both_errors_state_and_no_live_code_rollback(self):
        obj, _, events = self.service_model(self.fixture(), True, restore=False)
        with self.assertRaises(RuntimeError) as error:
            obj.restart()
        receipt = self.handback(obj, error.exception)
        self.assertEqual(receipt['restart_errors']['start']['error'], 'model-start-failed')
        self.assertEqual(receipt['restart_errors']['refence_stop']['error'], 'model-stop-failed')
        self.assertEqual(receipt['final']['services']['tls']['ActiveState'], 'active')
        self.assertFalse(receipt['parent_release_permitted'])
        self.assertNotIn(['baseline-probe-model'], events)
        self.assertEqual(sum(x[0] == 'stop' for x in events), 2)

    def test_complete_stop_is_distinct_durable_handback(self):
        obj, states, _ = self.service_model(self.fixture(), True)
        states.update({k: False for k in states})
        receipt = self.handback(obj, RuntimeError('previous-failure'))
        self.assertEqual(receipt['status'], 'DURABLE_EXISTING_STOP_VERIFIED')
        self.assertTrue(receipt['parent_release_permitted'])

    def test_original_drain_conditions_are_not_weakened(self):
        obj, states, _ = self.service_model(self.fixture(), True)
        states.update({k: False for k in states})
        def undrained():
            raise ValueError('recorded_old_pid_still_present')
        obj.drained = undrained
        receipt = self.handback(obj, RuntimeError('previous-failure'))
        self.assertFalse(receipt['parent_release_permitted'])
        self.assertIn('original_full_drain_check', receipt['final']['errors'])

    def test_real_parent_flocks_survive_failed_child_exit(self):
        root = self.fixture()
        fds = []
        try:
            paths = [root / 'existing-observer.lock', root / 'existing-orchestrator.lock']
            for path in paths:
                path.write_bytes(b'original')
                fd = os.open(path, os.O_RDONLY)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fds.append(fd)
            child = subprocess.run([sys.executable, '-I', '-B', '-c',
                'import os,sys; [os.close(int(x)) for x in sys.argv[1:]]; sys.exit(17)',
                *map(str, fds)], pass_fds=fds, capture_output=True)
            self.assertEqual(child.returncode, 17)
            results = []
            for path in paths:
                result = subprocess.run([sys.executable, '-I', '-B', '-c',
                    'import fcntl,sys; f=open(sys.argv[1],"rb"); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)',
                    str(path)], capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b'BlockingIOError', result.stderr)
                results.append({'exit': result.returncode, 'stderr': result.stderr.decode()})
            OBSERVATIONS.append({'case': self.id(), 'child_exit': child.returncode,
                                 'parent_still_holds_both': results})
        finally:
            for fd in fds:
                os.close(fd)

    def test_AST_transitive_dependency_without_executing_sources(self):
        root = self.fixture()
        scripts, candidate = root / 'scripts', root / 'candidate'
        scripts.mkdir()
        candidate.mkdir()
        raw = b'raise RuntimeError("must never execute")\nimport controller\n'
        (candidate / 'candidate.py').write_bytes(raw)
        (scripts / 'controller.py').write_text('import recovery\n')
        (scripts / 'recovery.py').write_text('raise RuntimeError("also must never execute")\n')
        candidates = {'candidate.py': hashlib.sha256(raw).hexdigest()}
        files, edges = C.collect(scripts, candidate, candidates, {}, {})
        self.assertEqual(set(files), {'controller.py', 'recovery.py'})
        ref = {'path': str(root / 'original-trace'), 'sha256': '0' * 64}
        document = {'schema_version': 'governance_candidate_import_closure_v1',
            'scripts_prefix': str(scripts), 'original_trace': ref, 'candidate_hashes': candidates,
            'governance_tool_sha256': W.GOVERNANCE_SHA, 'files': files}
        manifest = root / 'supplement.json'
        manifest.write_text(json.dumps(document))
        digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
        self.assertEqual(len(W.supplemental_records(manifest, digest, scripts, ref, candidates)), 2)
        (scripts / 'recovery.py').write_text('# drift\n')
        with self.assertRaisesRegex(ValueError, 'source_or_reference_changed'):
            W.supplemental_records(manifest, digest, scripts, ref, candidates)
        OBSERVATIONS.append({'case': self.id(), 'edges': edges, 'native_execution': False})

    def test_AST_bound_and_relative_import_fail_closed(self):
        root = self.fixture()
        source = root / 'candidate.py'
        source.write_text('import dependency\n')
        (root / 'dependency.py').write_text('pass\n')
        pins = {'candidate.py': hashlib.sha256(source.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(ValueError, 'AST_closure_file_bound_exceeded'):
            C.collect(root, root, pins, {}, {}, max_files=1)
        source.write_text('from . import dependency\n')
        pins[source.name] = hashlib.sha256(source.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'relative_import_requires_explicit_package_review'):
            C.collect(root, root, pins, {}, {})

    def test_actual_pinned_governance_symbolic_dict_keys_are_AST_only(self):
        raw = W.pinned(HERE.parent / 'governance/deploy_delta.py', W.GOVERNANCE_SHA)
        pins = C.literal_pins(raw)
        self.assertEqual(set(pins['AFTER']), W.NAMES)
        self.assertEqual(set(pins['BEFORE']), W.NAMES - {W.NEW})
        self.assertEqual(len(pins['PROTECTED']), 2)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DeltaTests)
    for name in ('test_candidate_overlay_mount_plan_preserves_host_and_omits_untraced',
                 'test_candidate_overlay_rejects_unbound_changes',
                 'test_candidate_overlay_bounded_and_no_path_traversal',
                 'test_candidate_preflight_mode_never_enters_attended_path'):
        suite.addTest(OLD.WindowTests(name))
    log = HERE / 'p1-supplement-tests-r3.txt'
    with log.open('x') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    report = {'status': 'LOCAL_DELTA_TESTS_PASSED' if result.wasSuccessful() else 'LOCAL_DELTA_TESTS_FAILED',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'hashes': {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in
                   ('governance_window.py', 'collect_dependencies.py', 'test_p1_supplement.py')},
        'observations': OBSERVATIONS, 'service_states': 'explicit local test doubles; no systemctl invoked',
        'real_process_evidence': 'parent flock remains held after inherited child FD close and failed exit',
        'platform': sys.platform, 'Linux_parent_proc_fd_check_tested': False,
        'Hub_or_native_business_tested': False, 'acceptance': False,
        'prior_source_hash_records': 'preserved without rewriting'}
    with (HERE / 'p1-supplement-tests-r3.json').open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'observations'}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
