"""Local synthetic tests only: no Hub, network, model, signer or register."""
import ast
from contextlib import redirect_stderr
import io
import time
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('recovery_candidate_r6', HERE / 'recover.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
REAL_CAPTURE = h.capture
FIELDS = ('consumer_migration_scope', 'consumer_owner_scope', 'original_source_pins',
    'candidate_sources', 'launcher_plan', 'scoped_review_resource',
    'scoped_review_resource_reference', 'history_unchanged')


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/tmp')
        self.root = Path(self.temp.name).resolve()
        self.here = self.root / 'recovery'
        self.deploy = self.root / 'deployment'
        self.here.mkdir(); self.deploy.mkdir()
        self.stack = []
        for key, value in {'ROOT': self.root, 'BASE': self.root / 'base',
                'HERE': self.here, 'DEPLOY': self.deploy, 'EXPECTED': self.here}.items():
            item = patch.object(h, key, value); item.start(); self.stack.append(item)

    def tearDown(self):
        for item in reversed(self.stack):
            item.stop()
        self.temp.cleanup()

    def put(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body if isinstance(body, bytes) else h.encoded(body))
        return path

    def preflight(self):
        return dict(status='EXISTING_FT_BASELINE24_IMPORTS_PASS', python='3.11.15',
            numpy='2.4.6', pandas='3.0.5', loaded_source_count=24, model_calls=0,
            source={'path': 'base/predecessor-source-r35/review/manifest.json',
                'sha256': 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'},
            active_root_sha256='d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68')

    def test_dependency_and_source_projection(self):
        value = self.preflight(); h.validate_preflight(value)
        for key in value:
            bad = copy.deepcopy(value); bad[key] = None
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.validate_preflight(bad)

    def test_actual_mirrored_failed_files_exact(self):
        actual = HERE.parent / 'deployment'
        for name, pin in h.FAILED.items():
            self.assertEqual(h.sha((actual / name).read_bytes()), pin)
        for name, pin in h.ORIGINAL.items():
            self.assertEqual(h.sha((actual / name).read_bytes()), pin)
        self.assertEqual(h.sha((actual / 'review/manifest.json').read_bytes()), h.SOURCE_PIN)
        self.assertEqual(h.sha((actual / 'accepted/actor-receipt.json').read_bytes()), h.ACTOR_PIN)

    def test_frozen_R5_all_six_files_preserved(self):
        pins = {'recover.py': '9494be9f2fc92f21ae9f25caac115d81371912905bcaaccbd21c12ae7e0055b0',
            'test_recovery.py': '4ba4475a8eb18aeee0c04b462c484a5dff667a9c3befa3f551a82e79007e63db',
            'README.md': '0cd302e7c2f4f70eb6c137fff026d9bb731453b1b9a0e7f77726e04a70d6bb1f',
            'tests.raw.txt': '35e583977074ff0c46d0f2794f361ba9b847272a7181bea91a30fc94f2732183',
            'HANDOFF.md': '648d8e626fd2c69277e52f1e0df2d1ccbb76ba30ae8d008b961c938d140c0e39',
            'SHA256SUMS': 'a20992fe59ba0f9285fa20ecd998c7fdb1ee908db28c22daa1787b490af39a0f'}
        for name, pin in pins.items():
            self.assertEqual(h.sha((HERE.parent / 'deployment-recovery-r5' / name).read_bytes()), pin)

    def test_helper_delta_exact_only_requested_lifecycle_boundary_and_R6_custody(self):
        original = (HERE.parent / 'deployment-recovery-r5/recover.py').read_text()
        expected = original.replace('deployment-recovery-r5', 'deployment-recovery-r6').replace(
            'recovery_r5:', 'recovery_r6:').replace('-runtime-recovery-r5', '-runtime-recovery-r6')
        expected = expected.replace('    old, started = {}, False\n',
            '    old, started = {}, False\n    owner_stop_attempted = False\n')
        expected = expected.replace('            R.stop_owners()\n',
            '            owner_stop_attempted = True\n            R.stop_owners()\n')
        expected = expected.replace('            D.guarded_recovery(U, R, old, changed, registry, before, after, started, error)\n',
            '            if owner_stop_attempted:\n                D.guarded_recovery(U, R, old, changed, registry, before, after, started, error)\n')
        self.assertEqual((HERE / 'recover.py').read_text(), expected)

    def test_actual_mirrored_custody_gate(self):
        actual = HERE.parent / 'deployment'
        record = json.loads((actual / 'review/runtime-exit.json').read_bytes())
        def refs(p):
            return record['stdout' if p.name == 'runtime.stdout' else 'stderr']
        with patch.object(h, 'DEPLOY', actual), patch.object(h, 'reference', side_effect=refs):
            h.failed_custody()

    def test_mutated_failure_rejected(self):
        name, pin = next(iter(h.FAILED.items()))
        self.put(self.deploy / name, b'changed old failure')
        with self.assertRaisesRegex(ValueError, 'failed_history_immutable'):
            h.failed_custody()

    def test_only_interpreter_changes(self):
        original = [str(self.root / '06_services/cloud-hub-api/venv/bin/python'),
            '-B', 'bootstrap', '--scope', 'original-scope', '--owner-scope',
            'original-owner', '--entry', str(self.deploy / 'runtime_probe.py'), '--']
        result = h.run_command(NS(probe_command=lambda _: list(original)), None, Path('/existing/FT/python'))
        self.assertEqual(result[1:], original[1:]); self.assertEqual(result[0], '/existing/FT/python')

    def test_wrong_original_command_rejected(self):
        with self.assertRaises(ValueError):
            h.run_command(NS(probe_command=lambda _: ['other', '--']), None, Path('/FT/python'))

    def test_existing_interpreter_pin(self):
        p = self.put(self.root / 'python', b'existing interpreter'); p.chmod(0o700)
        fact = h.interpreter(p, h.sha(p.read_bytes()))
        self.assertEqual(fact['real_path'], str(p))
        with self.assertRaises(ValueError): h.interpreter(p, '0' * 64)

    def test_symlink_interpreter_retains_invoked_venv_path(self):
        p = self.put(self.root / 'binary', b'python'); p.chmod(0o700)
        link = self.root / 'venv-python'; link.symlink_to(p)
        fact = h.interpreter(link, h.sha(p.read_bytes()))
        self.assertEqual(fact['invoked_path'], str(link)); self.assertEqual(fact['real_path'], str(p))

    def test_exclusive_custody_no_overwrite(self):
        path = self.here / 'run/attempt.json'; h.exclusive(path, {'first': True})
        old = path.read_bytes()
        with self.assertRaises(FileExistsError): h.exclusive(path, {'first': False})
        self.assertEqual(path.read_bytes(), old)

    def test_own_scope_and_symlink_rejected(self):
        with self.assertRaises(ValueError): h.exclusive(self.root / 'outside', {})
        link = self.here / 'link'; link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError): h.exclusive(link / 'outside', {})

    def test_capture_success_and_reentry(self):
        path, value = h.capture('runtime', [sys.executable, '-B', '-c', 'import json;print(json.dumps({"ok": True}))'], os.environ.copy())
        self.assertTrue(value['ok']); self.assertEqual(json.loads(path.read_bytes())['returncode'], 0)
        with self.assertRaises(FileExistsError): h.capture('runtime', [], {})

    def test_nonzero_keeps_raw_streams_and_exit(self):
        with self.assertRaises(ValueError):
            h.capture('runtime', [sys.executable, '-B', '-c', 'import sys;print("actual raw");print("error",file=sys.stderr);sys.exit(1)'], os.environ.copy())
        record = json.loads((self.here / 'run/runtime-exit.json').read_bytes())
        self.assertEqual(record['returncode'], 1); self.assertTrue(record['no_retry'])
        self.assertEqual((self.here / 'run/runtime.stdout').read_bytes(), b'actual raw\n')
        self.assertEqual(record['stderr'], h.reference(self.here / 'run/runtime.stderr'))

    def test_timeout_custody(self):
        with patch.object(h.subprocess, 'run', side_effect=subprocess.TimeoutExpired('mock', 240)):
            with self.assertRaises(ValueError): h.capture('runtime', ['mock'], {})
        record = json.loads((self.here / 'run/runtime-exit.json').read_bytes())
        self.assertTrue(record['timeout']); self.assertIsNone(record['returncode'])

    def test_spawn_failure_custody(self):
        with patch.object(h.subprocess, 'run', side_effect=OSError('synthetic')):
            with self.assertRaises(OSError): h.capture('runtime', ['mock'], {})
        self.assertEqual(json.loads((self.here / 'run/runtime-exit.json').read_bytes())['exception'], 'OSError')

    def commit_fixture(self):
        actor = self.put(self.deploy / 'accepted/actor.json', {'signature': {'path': 'signature'}, 'registry_readback': {'path': 'event'}})
        self.put(self.root / 'signature', b'signed-copy'); self.put(self.root / 'event', b'event-copy')
        self.put(self.deploy / 'review/manifest.json', b'original57')
        probe = self.put(self.here / 'run/runtime-exit.json', {'returncode': 0})
        candidate = self.put(self.deploy / 'runtime/reopen-descriptor.json', b'held')
        for name in h.FAILED: self.put(self.deploy / name, b'old-failed-preserved')
        for name in ('test_recovery.py', 'tests.raw.txt', 'README.md'): self.put(self.here / name, b'local-review')
        U = NS(ref=h.reference, raw=h.raw, checked=lambda ref: h.raw(self.root / ref['path']), owner_observation=lambda _: {'healthy': True})
        manifest = dict(manifest_id='original57', files=[], receiver_source_factory_dependency='PENDING',
            **{key: {'original': key} for key in FIELDS})
        proof = dict(status=h.STATUS, verify_only=False, dispatch=False, raw_evidence_unchanged=True,
            material_reopen_enabled=False, prospective_reopen=h.reference(candidate),
            source_manifest=h.reference(self.deploy / 'review/manifest.json'), model_calls=0, economic_executions=0)
        return U, manifest, actor, probe, proof

    def test_commit_eight_scopes_and_receipt_last(self):
        U, manifest, actor, probe, proof = self.commit_fixture()
        previous = {name: (self.deploy / name).read_bytes() for name in h.FAILED}
        observed = []; actual = h.exclusive
        def record(path, value):
            if path.name == 'deployment.json':
                self.assertTrue((self.deploy / 'runtime-review/manifest.json').exists())
                self.assertFalse(path.exists()); observed.append('receipt-last')
            actual(path, value)
        with patch.object(h, 'reference', side_effect=lambda p: {'path': 'helper' if p == HERE / 'recover.py' else str(p.relative_to(self.root)), 'sha256': h.sha(p.read_bytes())}), \
                patch.object(U, 'ref', side_effect=lambda p: h.reference(p)), patch.object(h, 'exclusive', side_effect=record):
            result = h.commit(U, None, manifest, actor, probe, proof, {'status': 'ok'}, {'real_path': '/FT/python'})
        runtime = json.loads((self.deploy / 'runtime-review/manifest.json').read_bytes())
        for key in FIELDS: self.assertEqual(runtime[key], manifest[key])
        self.assertEqual(observed, ['receipt-last']); self.assertTrue(result['held'])
        self.assertFalse(runtime['recovery_layer']['new_native_purpose'])
        for name, body in previous.items(): self.assertEqual((self.deploy / name).read_bytes(), body)

    def test_existing_runtime_target_never_replaced(self):
        U, manifest, actor, probe, proof = self.commit_fixture()
        p = self.put(self.deploy / 'runtime-review/manifest.json', b'prior target')
        with self.assertRaises(ValueError): h.commit(U, None, manifest, actor, probe, proof, {}, {})
        self.assertEqual(p.read_bytes(), b'prior target')

    def test_verify_only_not_owner_success(self):
        U, manifest, actor, probe, proof = self.commit_fixture(); proof['verify_only'] = True
        with self.assertRaises(ValueError): h.commit(U, None, manifest, actor, probe, proof, {'status': 'ok'}, {})

    def main_fixture(self, failure=None):
        self.put(self.deploy / 'review/manifest.json', b'original57')
        self.put(self.deploy / 'accepted/actor-receipt.json', b'original-actor')
        self.put(self.deploy / 'review/rollback-1790848200794886605.json', b'old-rollback')
        target = self.put(self.root / '10_scripts/source.py', b'baseline')
        registry = self.put(self.root / '09_configs/research_programs_v1.json', b'before')
        self.put(self.deploy / 'accepted/consumer_migration.json', b'original-envelope')
        locks = [self.put(self.root / ('lock' + str(i)), b'') for i in range(4)]
        events = []
        def atomic(p, body, *args):
            events.append('write:' + p.name)
            if failure == 'source' and p == target: raise OSError('source failure')
            p.write_bytes(body)
        def stop():
            events.append('stop')
            if failure == 'stop': raise OSError('stop failure')
        def health(*args):
            events.append('health')
            if failure == 'health': raise OSError('health failure')
            return {'status': 'ok'}
        R = NS(stop_owners=stop, atomic=atomic, command=lambda *args: None,
            owner_readiness_budget=lambda: 1, start_owners_serialized=health)
        U = NS(retained_helpers=lambda: R, ref=h.reference, raw=h.raw)
        P = NS(quiescent=lambda *args: events.append('quiescent'))
        plan = ({}, {target: b'candidate'}, b'before', b'held-after', b'original-envelope')
        calls = [0]
        def transition(*args):
            calls[0] += 1
            if failure == 'post-drain' and calls[0] == 3: raise ValueError('CAS changed')
            return plan
        def recovery(U, R, old, changed, reg, before, after, started, error):
            events.append('recover:' + str(started))
            if started:
                for path, row in old.items(): path.write_bytes(row[0])
                reg.write_bytes(before)
        D = NS(helpers=lambda: (P, U), transition=transition, lock_paths=lambda: locks,
            require=h.require, guarded_recovery=recovery)
        def capture(label, command, env):
            events.append(label)
            if failure == label: raise ValueError('synthetic ' + label)
            return self.here / 'run/exit.json', self.preflight() if label == 'preflight' else dict(
                status=h.STATUS, dispatch=False, raw_evidence_unchanged=True, material_reopen_enabled=False)
        def commit(*args):
            events.append('commit')
            if failure == 'commit': raise OSError('receipt failure')
            return {'held': True}
        patches = [patch.object(h.sys, 'platform', 'linux'), patch.object(h.sys, 'argv',
            ['recover', '--python', '/existing/FT/python', '--python-sha256', 'pin']),
            patch.object(h, 'original', return_value=D), patch.object(h, 'failed_custody'),
            patch.object(h, 'interpreter', return_value={'sha256': 'pin'}),
            patch.object(h, 'capture', side_effect=capture), patch.object(h, 'run_command', return_value=['mock']),
            patch.object(h, 'commit', side_effect=commit), patch('builtins.print')]
        for p in patches: p.start(); self.stack.append(p)
        return target, registry, events

    def test_main_preflight_before_owner_stop_and_write(self):
        target, registry, events = self.main_fixture(); h.main()
        self.assertLess(events.index('preflight'), events.index('stop'))
        self.assertLess(events.index('stop'), events.index('write:source.py'))
        self.assertEqual(registry.read_bytes(), b'held-after'); self.assertEqual(target.read_bytes(), b'candidate')

    def test_main_attempt_reentry_rejected(self):
        self.main_fixture(); h.main()
        with self.assertRaises(ValueError): h.main()

    def test_main_preflight_failure_no_deployment_writes(self):
        target, registry, events = self.main_fixture('preflight')
        with self.assertRaises(ValueError): h.main()
        self.assertNotIn('stop', events); self.assertEqual(target.read_bytes(), b'baseline')
        self.assertEqual(registry.read_bytes(), b'before'); self.assertNotIn('recover:False', events)

    def failure_phase(self, phase):
        target, registry, events = self.main_fixture(phase)
        with self.assertRaises((ValueError, OSError)): h.main()
        self.assertEqual(target.read_bytes(), b'baseline'); self.assertEqual(registry.read_bytes(), b'before')
        self.assertTrue(any(x.startswith('recover:') for x in events))
        self.assertTrue((self.here / 'run/attempt.json').exists())

    def test_stop_failure_delegates_original_recovery(self): self.failure_phase('stop')
    def test_post_drain_CAS_failure_delegates_original_recovery(self): self.failure_phase('post-drain')
    def test_source_failure_delegates_original_recovery(self): self.failure_phase('source')
    def test_runtime_failure_delegates_original_recovery(self): self.failure_phase('runtime')
    def test_health_failure_delegates_original_recovery(self): self.failure_phase('health')
    def test_receipt_failure_delegates_original_recovery(self): self.failure_phase('commit')

    def retained_recovery(self):
        """Exact pinned original AST; only external effects stay synthetic."""
        D = h.original.return_value
        P, U = D.helpers(); R = U.retained_helpers()
        original = HERE.parent / 'deployment/deploy.py'
        retained = HERE.parent.parent.parent / 'rollout-r18/retained/deploy_accepted.py'
        self.assertEqual(h.sha(original.read_bytes()), h.ORIGINAL['deploy.py'])
        self.assertEqual(h.sha(retained.read_bytes()), '2565b1c8f6f1b108313e9724cc7db698f2278bbb7e304526dc22589973ef25fa')
        def extract(path, names, namespace):
            tree = ast.parse(path.read_bytes())
            nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
            self.assertEqual({n.name for n in nodes}, set(names))
            exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
            return namespace
        ns = {'raw': h.raw, 'atomic': lambda *a: R.atomic(*a),
            'stop_owners': lambda: R.stop_owners(), 'restore_files': lambda *a: R.restore_files(*a),
            'command': lambda *a: R.command(*a),
            'start_owners_serialized': lambda *a: R.start_owners_serialized(*a),
            'owner_readiness_budget': R.owner_readiness_budget,
            'OUT': self.here / 'run', 'time': time, 'encoded': h.encoded, 'json': json, 'sys': sys}
        extract(retained, ['recover_after_failure', 'restore_files'], ns)
        R.restore_files = ns['restore_files']; R.recover_after_failure = ns['recover_after_failure']
        guard = extract(original, ['guarded_recovery'], {'require': h.require})['guarded_recovery']
        spy = patch.object(D, 'guarded_recovery', wraps=guard).start()
        self.addCleanup(patch.stopall)
        return R, spy

    def test_real_retained_preflight_failure_zero_lifecycle_with_stream_custody(self):
        target, registry, events = self.main_fixture('preflight')
        database = self.put(self.root / 'database.db', b'UNCHANGED_DB')
        R, spy = self.retained_recovery()
        def capture(label, command, env):
            return REAL_CAPTURE(label, [sys.executable, '-B', '-c',
                'import sys;print("preflight failed",file=sys.stderr);sys.exit(1)'], os.environ.copy())
        with patch.object(h, 'capture', side_effect=capture), self.assertRaises(ValueError):
            h.main()
        self.assertEqual(spy.call_count, 0)
        self.assertFalse(any(x in ('stop', 'health') or x.startswith('write:') for x in events))
        self.assertEqual(target.read_bytes(), b'baseline'); self.assertEqual(registry.read_bytes(), b'before')
        self.assertEqual(database.read_bytes(), b'UNCHANGED_DB')
        exit_record = json.loads((self.here / 'run/preflight-exit.json').read_bytes())
        self.assertEqual(exit_record['returncode'], 1); self.assertFalse(exit_record['timeout'])
        self.assertTrue((self.here / 'run/attempt.json').exists())
        self.assertFalse(list((self.here / 'run').glob('rollback-*.json')))

    def test_real_retained_validation_failure_zero_lifecycle(self):
        target, registry, events = self.main_fixture()
        R, spy = self.retained_recovery()
        with patch.object(h, 'validate_preflight', side_effect=ValueError('validation')), self.assertRaises(ValueError):
            h.main()
        self.assertEqual(spy.call_count, 0); self.assertNotIn('stop', events); self.assertNotIn('health', events)
        self.assertEqual(target.read_bytes(), b'baseline'); self.assertEqual(registry.read_bytes(), b'before')

    def test_real_retained_interpreter_drift_zero_lifecycle(self):
        target, registry, events = self.main_fixture()
        R, spy = self.retained_recovery()
        with patch.object(h, 'interpreter', side_effect=[{'sha256': 'pin'}, {'sha256': 'drift'}]), self.assertRaises(ValueError):
            h.main()
        self.assertEqual(spy.call_count, 0); self.assertNotIn('stop', events); self.assertNotIn('health', events)
        self.assertEqual(target.read_bytes(), b'baseline'); self.assertEqual(registry.read_bytes(), b'before')

    def test_real_retained_partial_stop_failure_recovers_original_owners(self):
        target, registry, events = self.main_fixture()
        database = self.put(self.root / 'database.db', b'UNCHANGED_DB')
        R, spy = self.retained_recovery(); calls = [0]
        def stop():
            calls[0] += 1; events.append('stop')
            if calls[0] == 1: raise OSError('partial stop')
        R.stop_owners = stop
        with redirect_stderr(io.StringIO()), self.assertRaises(OSError): h.main()
        self.assertEqual(spy.call_count, 1); self.assertEqual(calls[0], 2); self.assertIn('health', events)
        record = json.loads(next((self.here / 'run').glob('rollback-*.json')).read_bytes())
        self.assertFalse(record['writes_started']); self.assertFalse(record['database_restored'])
        self.assertEqual(record['status'], 'AFFECTED_CODE_AND_OWNERS_RESTORED')
        self.assertEqual(database.read_bytes(), b'UNCHANGED_DB')

    def test_real_retained_postwrite_failure_guarded_restore_no_DB(self):
        target, registry, events = self.main_fixture('runtime')
        database = self.put(self.root / 'database.db', b'UNCHANGED_DB')
        R, spy = self.retained_recovery()
        with redirect_stderr(io.StringIO()), self.assertRaises(ValueError): h.main()
        self.assertEqual(spy.call_count, 1); self.assertEqual(target.read_bytes(), b'baseline')
        self.assertEqual(registry.read_bytes(), b'before'); self.assertEqual(database.read_bytes(), b'UNCHANGED_DB')
        record = json.loads(next((self.here / 'run').glob('rollback-*.json')).read_bytes())
        self.assertTrue(record['writes_started']); self.assertFalse(record['database_restored'])
        self.assertEqual(record['recovery_errors'], {})


if __name__ == '__main__':
    unittest.main(verbosity=2)
