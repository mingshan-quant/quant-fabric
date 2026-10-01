"""Local-only deployment failure injection; never touches the actual Hub."""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('f2_f3_deploy', HERE / 'deploy.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='f2-f3-deploy-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.target, self.source, self.archive = (self.root / n for n in ('10_scripts', 'frozen', 'archive'))
        for path in (self.target, self.source, self.archive):
            path.mkdir()
        for name in deploy.BASE:
            shutil.copyfile(HERE / 'preimage' / name, self.target / name)
            shutil.copyfile(HERE / 'frozen' / name, self.source / name)
            os.chmod(self.target / name, 0o755 if name == deploy.ABSORBER else 0o644)
        self.locks = [self.root / name for name in deploy.LOCK_NAMES]
        for path in self.locks:
            path.touch()
        self.before = deploy.pair(self.target, deploy.BASE)
        for name in self.before:
            self.before[name]['atime_ns'] = (self.target / name).stat().st_atime_ns

    def run_deploy(self, **kwargs):
        return deploy.deploy_pair(self.target, self.source, self.archive, self.locks, **kwargs)

    def assert_old(self):
        result = deploy.pair(self.target, deploy.BASE)
        for name in deploy.BASE:
            self.assertEqual(result[name]['raw'], self.before[name]['raw'])
            for key in ('mode', 'uid', 'gid', 'mtime_ns', 'xattrs'):
                self.assertEqual(result[name][key], self.before[name][key], key)

    def test_default_check_writes_nothing_and_exact_small_capacity(self):
        report = self.run_deploy()
        self.assertEqual(report['status'], 'CHECKED_NOT_APPLIED')
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assertEqual(report['capacity']['old_source_bytes'], 64603)
        self.assertEqual(report['capacity']['new_source_bytes'], 76191)
        self.assertEqual(report['capacity']['source_growth_bytes'], 11588)
        self.assertLess(report['capacity']['required_peak_allowance_bytes'], 3 * 1024 * 1024)
        self.assert_old()

    def test_success_full_real_probe_preimage_pair_and_no_production_data(self):
        seen = []
        def checkpoint(stage):
            seen.append(stage)
            if stage == 'preimage_complete':
                archive = next(self.archive.iterdir())
                deploy.pair(archive / 'before', deploy.BASE)
                manifest = json.loads((archive / 'PREIMAGE.json').read_bytes())
                for name in deploy.BASE:
                    for key in deploy.METADATA_KEYS:
                        self.assertEqual(manifest[name][key], self.before[name][key])
            for path in self.locks:
                with path.open('rb') as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = self.run_deploy(apply=True, checkpoint=checkpoint)
        self.assertEqual(report['status'], 'DEPLOYED')
        self.assertEqual(report['after_probe']['new_successors'], 1)
        self.assertEqual(report['after_probe']['repeat_new'], 0)
        self.assertLess(report['after_probe']['fixture_bytes'], deploy.PROBE_LIMIT)
        self.assertEqual(report['before_probe']['baseline_gate_net'], 19.72)
        self.assertEqual(report['after_probe']['baseline_gate_net'], '19.44')
        deploy.pair(self.target, deploy.NEW)
        self.assertFalse((self.root / '14_ledgers').exists())
        self.assertFalse((self.root / '03_evidence').exists())
        self.assertTrue((Path(report['preimage']) / 'DEPLOYED.json').is_file())
        self.assertIn('switched:' + deploy.HELPER, seen)

    def test_first_switch_failure_restores_both_exact_and_probes_old(self):
        def fail(stage):
            if stage == 'switched:' + deploy.HELPER:
                raise RuntimeError('injected first rename failure')
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, checkpoint=fail)
        report = caught.exception.report
        self.assertEqual(report['status'], 'ROLLED_BACK')
        self.assertEqual(report['restored_probe']['status'], 'PASS')
        self.assertEqual(report['restored_probe']['baseline_gate_net'], 19.72)
        self.assert_old()

    def test_new_behavior_failure_restores_and_replays(self):
        phases = []
        def probe(target, old, phase, parent):
            phases.append(phase)
            result = deploy.run_probe(target, old, phase, parent)
            if phase == 'new':
                raise RuntimeError('injected new behavior rejection')
            return result
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, probe=probe)
        self.assertEqual(phases, ['old', 'new', 'old'])
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_restored_probe_failure_is_visible_not_successful_rollback(self):
        calls = []
        def probe(target, old, phase, parent):
            calls.append(phase)
            if len(calls) >= 2:
                raise RuntimeError('new or restored behavior failure')
            return deploy.run_probe(target, old, phase, parent)
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, probe=probe)
        self.assertEqual(calls, ['old', 'new', 'old'])
        self.assertEqual(caught.exception.report['status'], 'ROLLBACK_FAILED')
        self.assertTrue(caught.exception.report['rollback_errors'])
        self.assert_old()

    def test_restore_write_failure_attempts_other_file_and_is_visible(self):
        restored = []
        real = deploy.replace_file
        def restore(path, raw, metadata):
            restored.append(path.name)
            if path.name == deploy.HELPER:
                raise OSError('injected restore write failure')
            real(path, raw, metadata)
        def fail(stage):
            if stage == 'switched:' + deploy.HELPER:
                raise RuntimeError('first switch failure')
        with patch.object(deploy, 'replace_file', side_effect=restore), self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, checkpoint=fail)
        self.assertEqual(restored, list(deploy.BASE))
        self.assertEqual(caught.exception.report['status'], 'ROLLBACK_FAILED')
        self.assertIn('injected restore write failure', str(caught.exception.report))

    def test_cas_both_files_fail_before_writes(self):
        for name in deploy.BASE:
            with self.subTest(name=name):
                path = self.target / name
                before = path.read_bytes()
                path.write_bytes(before + b'\n')
                with self.assertRaisesRegex(RuntimeError, 'CAS/source mismatch'):
                    self.run_deploy(apply=True)
                path.write_bytes(before)
                self.assertEqual(list(self.archive.iterdir()), [])

    def test_source_tamper_is_not_deployed(self):
        path = self.source / deploy.ABSORBER
        path.write_bytes(path.read_bytes() + b'\n')
        with self.assertRaisesRegex(RuntimeError, 'CAS/source mismatch'):
            self.run_deploy(apply=True)
        self.assert_old()

    def test_cas_drift_after_preprobe_is_not_overwritten(self):
        def drift(stage):
            if stage == 'before_switch':
                path = self.target / deploy.HELPER
                path.write_bytes(path.read_bytes() + b'# concurrent change\n')
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, checkpoint=drift)
        self.assertEqual(caught.exception.report['status'], 'ABORTED_BEFORE_SWITCH')
        self.assertTrue((self.target / deploy.HELPER).read_bytes().endswith(b'# concurrent change\n'))

    def test_busy_lock_unwinds_without_partial_lock_or_write(self):
        with self.locks[-1].open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.run_deploy(apply=True)
        with deploy.consumer_locks(self.locks):
            pass
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assert_old()

    def test_duplicate_lock_inode_does_not_self_deadlock(self):
        alias = self.root / 'same-lock-inode'
        os.link(self.locks[0], alias)
        with deploy.consumer_locks(self.locks + [self.locks[0], alias]):
            pass

    def test_missing_lock_not_created(self):
        self.locks[0].unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_deploy(apply=True)
        self.assertFalse(self.locks[0].exists())
        self.assert_old()

    def test_low_space_fails_before_preimage(self):
        usage = shutil.disk_usage(self.target)
        with patch.object(deploy.shutil, 'disk_usage', return_value=usage._replace(free=1)):
            with self.assertRaisesRegex(RuntimeError, 'insufficient capacity'):
                self.run_deploy(apply=True)
        self.assertEqual(list(self.archive.iterdir()), [])

    def test_symlink_and_hardlinked_source_refused(self):
        path = self.target / deploy.HELPER
        path.unlink()
        path.symlink_to(HERE / 'preimage' / deploy.HELPER)
        with self.assertRaisesRegex(RuntimeError, 'symlink refused'):
            self.run_deploy(apply=True)
        path.unlink()
        os.link(self.source / deploy.HELPER, path)
        with self.assertRaisesRegex(RuntimeError, 'regular unlinked file'):
            self.run_deploy()

    def test_probe_receipt_failure_triggers_restore(self):
        real = deploy.create_file
        def fail(path, *args, **kwargs):
            if path.name == 'DEPLOYED.json':
                raise OSError('receipt full')
            return real(path, *args, **kwargs)
        with patch.object(deploy, 'create_file', side_effect=fail), self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_fixture_is_exact_existing_real_producer_report(self):
        mission = HERE.parents[2]
        spec = importlib.util.spec_from_file_location('fixture_producer', mission / 'worker-candidate/qf_research_cashflow.py')
        producer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(producer)
        inputs = json.loads((mission / 'independent-cashflow-check/synthetic_inputs.json').read_bytes())
        self.assertEqual(json.loads(deploy.CASHFLOW_JSON),
                         producer.build_cashflow_evidence(inputs['short'], 'SyntheticAccounting', inputs['params']))

    def test_partial_preimage_failure_never_switches(self):
        real = deploy.create_file
        def fail(path, *args, **kwargs):
            if path.parent.name == 'before' and path.name == deploy.ABSORBER:
                raise OSError('preimage write failed')
            return real(path, *args, **kwargs)
        with patch.object(deploy, 'create_file', side_effect=fail), self.assertRaisesRegex(OSError, 'preimage write'):
            self.run_deploy(apply=True)
        self.assert_old()

    def test_interrupt_after_switch_restores_and_probes(self):
        def interrupt(stage):
            if stage == 'switched:' + deploy.HELPER:
                raise KeyboardInterrupt('synthetic interruption')
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, checkpoint=interrupt)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assertEqual(caught.exception.report['restored_probe']['status'], 'PASS')
        self.assert_old()

    def test_extended_attributes_restored_exactly(self):
        deploy.xattr_write(self.target / deploy.HELPER, 'user.f2_f3_test', b'preimage\x00metadata')
        self.before = deploy.pair(self.target, deploy.BASE)
        def fail(stage):
            if stage == 'switched:' + deploy.HELPER:
                deploy.xattr_write(self.target / deploy.HELPER, 'user.f2_f3_extra', b'must disappear')
                raise RuntimeError('metadata rollback challenge')
        with self.assertRaises(deploy.DeploymentFailure) as caught:
            self.run_deploy(apply=True, checkpoint=fail)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_topology_drift_and_extra_schedules_fail_closed(self):
        caller = self.target / 'observer_candidate_bridge.py'
        caller.write_bytes(b'audited topology')
        scheduler = self.root / 'cron'
        scheduler.mkdir()
        (scheduler / 'unknown').write_text('* * * * * python observer_candidate_bridge.py\n')
        with patch.object(deploy, 'CALLERS', {caller.name: deploy.sha(caller.read_bytes())}):
            with self.assertRaisesRegex(RuntimeError, 'consumer schedule'):
                deploy.discover_locks(self.target, self.root, (scheduler,))
            caller.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError, 'consumer topology drift'):
                deploy.discover_locks(self.target, self.root, (scheduler,))

    def test_active_unlocked_consumer_aborts_without_preimage(self):
        proc = self.root / 'proc'
        (proc / '99999999').mkdir(parents=True)
        (proc / '99999999/cmdline').write_bytes(b'python\x00/opt/quant-fabric/10_scripts/' + deploy.ABSORBER.encode() + b'\x00')
        with self.assertRaisesRegex(RuntimeError, 'consumer process still present'):
            self.run_deploy(apply=True, quiescence=lambda: deploy.no_active_unlocked_consumers(proc))
        self.assert_old()
        self.assertEqual(list(self.archive.iterdir()), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
