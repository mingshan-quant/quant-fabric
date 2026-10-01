"""Temporary-root behavior only, with all process and network operations blocked."""
import contextlib
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import settlement_relay as R
import repair_deploy as D

HERE = Path(__file__).resolve().parent
BASE = next(p for p in (HERE.parent, HERE.parents[1]) if (p / 'deploy.py').is_file())
spec = importlib.util.spec_from_file_location('old_deploy_test', BASE / 'deploy.py')
OLD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(OLD)


class RepairRelay(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / R.STATE).mkdir(parents=True, mode=0o700)
        self.directory = self.root / R.STATE / D.EVENT
        self.repair = self.directory / 'repairs/repair-r1'
        self.base = self.root / D.TARGET
        self.report = self.root / D.HB / 'events' / D.EVENT
        self.original = {
            'schema_version': 'research_settlement_receiver_v1', 'enabled': True,
            'runner': self.write('10_scripts/old_runner.py', b'# old runner\n'),
            'reports': D.HB + '/events', 'expires_at': '2100-01-01T00:00:00+00:00',
            'authorization': {'native_max_calls': 6, 'automatic_paid_retries': 0, 'parallel': 1},
            'max_events': 3, 'eligible_predecessors': [], 'include_registered_descendants': True,
            'pinned_inputs': []}
        self.original['pinned_inputs'] = [self.original['runner']]
        self.write(R.CONFIG, self.original)
        self.write(self.directory / 'config.json', self.original)
        self.failure = {'status': 'FAILURE_PRESERVED_NO_MODEL_RETRY', 'error': 'ValueError:finite_allocation:decision_identity'}
        self.write(self.directory / 'completion.json', self.failure)
        self.write(self.directory / 'event.json', {'event_id': D.EVENT})
        self.write(self.directory / 'launch-intent.json', {'event_id': D.EVENT})
        self.write(self.report / 'intake/choices.json', {'decision_id': 'original-oversized'})
        self.write(self.directory / 'native-attempts/governance/capture-binding.json', {'binding': 'old-capture'})
        self.write(D.RELAY, b'# original relay\n')
        for name, digest in [('OLD_CONFIG', R.sha(R.raw(self.root / R.CONFIG))),
                             ('OLD_RELAY', R.sha(R.raw(self.root / D.RELAY))),
                             ('FAILURE', R.sha(R.raw(self.directory / 'completion.json'))),
                             ('CHOICES', R.sha(R.raw(self.report / 'intake/choices.json')))]:
            patch = mock.patch.object(D, name, digest)
            patch.start()
            self.addCleanup(patch.stop)
        self.files = {name: ('# fixture ' + name + '\n').encode() for name in
                      ('settlement_relay.py', 'settlement_runner.py', 'settlement_choices_contract.py')}
        for name, data in self.files.items():
            self.write(self.base / name, data)
        self.write(self.base / 'package-manifest.json', {'files': {k: R.sha(v) for k, v in self.files.items()}})
        # Absolute production flock must never be touched by an offline test.
        self.lock = mock.patch.object(R, 'locked', side_effect=lambda _: contextlib.nullcontext())
        self.lock.start()
        self.addCleanup(self.lock.stop)
        for target in ('subprocess.run', 'subprocess.Popen', 'socket.socket.connect', 'os.system'):
            patch = mock.patch(target, side_effect=AssertionError('No real process/network in tests'))
            patch.start()
            self.addCleanup(patch.stop)
        self.active_state = 'active'
        self.run = mock.Mock(side_effect=self.command)
        self.legacy_query = mock.Mock(return_value=subprocess.CompletedProcess([], 0,
                                    'LoadState=loaded\nActiveState=inactive\n', ''))

    def write(self, path, value):
        path = path if isinstance(path, Path) else self.root / path
        self.assertTrue(path.is_relative_to(self.root))
        path.parent.mkdir(parents=True, exist_ok=True)
        data = value if isinstance(value, bytes) else R.encoded(value)
        path.write_bytes(data)
        return {'path': str(path.relative_to(self.root)), 'sha256': R.sha(data)}

    def command(self, argv, **kwargs):
        if argv[0] == 'systemctl':
            return subprocess.CompletedProcess(argv, 0, self.active_state, '')
        self.assertEqual(argv[0], 'systemd-run')
        return subprocess.CompletedProcess(argv, 0, 'submitted', '')

    def deploy(self):
        receipt = D.apply(self.root, self.base, OLD, query=self.legacy_query)
        self.config = R.decode(R.raw(self.root / R.CONFIG))
        return receipt

    def pending(self):
        return R.repair_pending(self.root, self.config, self.run)

    def test_versioned_deploy_preserves_old_failure_pins_and_total(self):
        self.deploy()
        self.assertEqual(R.decode(R.raw(self.directory / 'config.json')), self.original)
        self.assertEqual(R.decode(R.raw(self.directory / 'completion.json')), self.failure)
        self.assertEqual(self.config['max_events'], 2)
        self.assertEqual(self.config['authorization'], self.original['authorization'])
        self.assertEqual(self.config['expires_at'], self.original['expires_at'])
        for ref in self.original['pinned_inputs'] + self.config['pinned_inputs']:
            R.checked(self.root, ref)
        self.assertFalse(self.run.called)

    def test_original_observer_reconcile_launches_once_and_dedups_restart(self):
        self.deploy()
        with mock.patch.object(R, 'event', side_effect=AssertionError('Repair before event selection')):
            first = R.reconcile(self.root, self.run)
            second = R.reconcile(self.root, self.run)
        self.assertEqual(first['status'], 'EXPLICIT_REPAIR_SUBMITTED')
        self.assertEqual(second['status'], 'EXPLICIT_REPAIR_RUNNING')
        launches = [c for c in self.run.call_args_list if c.args[0][0] == 'systemd-run']
        self.assertEqual(len(launches), 1)
        argv = launches[0].args[0]
        self.assertIn(str(self.root / D.RUNNER), argv)
        self.assertIn(str(self.directory / 'config.json'), argv)
        self.assertIn('--repair-instruction', argv)
        self.assertEqual(R.decode(R.raw(self.repair / 'launch-intent.json'))['trigger'], 'NATURAL_OBSERVER')

    def test_recovery_custody_is_bounded_not_unbounded_relaunch(self):
        self.deploy()
        self.pending()
        self.active_state = 'inactive'
        self.assertEqual(self.pending()['status'], 'EXPLICIT_REPAIR_SUBMITTED')
        self.assertEqual(self.pending()['status'], 'EXPLICIT_REPAIR_SUBMITTED')
        self.assertEqual(self.pending()['status'], 'REPAIR_RECOVERY_LIMIT')
        self.assertEqual(len(list(self.repair.glob('recovery-[12].json'))), 2)

    def test_timeout_preserved_and_not_immediately_resubmitted(self):
        self.deploy()
        self.run.side_effect = subprocess.TimeoutExpired(['systemd-run'], 20)
        self.assertEqual(self.pending()['status'], 'REPAIR_SUBMISSION_UNKNOWN')
        self.run.side_effect = self.command
        self.assertEqual(self.pending()['status'], 'EXPLICIT_REPAIR_RUNNING')

    def test_repaired_registration_enables_descendant_without_mutating_old(self):
        self.deploy()
        policy = {'path': 'fixture/new-policy.json', 'sha256': 'a' * 64}
        registration = self.write(self.repair / 'registration-result.json', {'policy': policy})
        self.write(self.repair / 'completion.json', {'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER',
            'repair_instruction': self.config['repair_instructions'][0], 'registration': registration})
        self.assertIsNone(self.pending())
        self.assertTrue(R.delegated(self.root, self.config, policy))
        self.assertEqual(R.decode(R.raw(self.directory / 'completion.json')), self.failure)
        self.assertFalse(self.run.called)

    def test_failed_correction_cannot_trigger_paid_replay(self):
        self.deploy()
        self.write(self.repair / 'completion.json', {'status': 'FAILURE_PRESERVED_NO_MODEL_RETRY',
                    'repair_instruction': self.config['repair_instructions'][0]})
        self.assertEqual(self.pending()['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.pending()['completion_path'], str(self.repair / 'completion.json'))
        self.assertFalse(self.run.called)

    def test_tampered_config_or_instruction_or_completion_fails_closed(self):
        self.deploy()
        for key, value in [('max_events', 3), ('expires_at', '2101-01-01T00:00:00+00:00')]:
            bad = copy.deepcopy(self.config)
            bad[key] = value
            with self.assertRaises(ValueError):
                R.repair_pending(self.root, bad, self.run)
        original = R.raw(self.repair / 'instruction.json')
        self.write(self.repair / 'instruction.json', b'{}')
        with self.assertRaises(ValueError):
            self.pending()
        self.write(self.repair / 'instruction.json', original)
        self.write(self.repair / 'completion.json', {'repair_instruction': {}})
        with self.assertRaises(ValueError):
            self.pending()
        self.assertFalse(self.run.called)

    def test_rollback_restores_original_behavior_without_removing_history(self):
        self.deploy()
        self.assertEqual(D.rollback(self.root, self.base, OLD)['status'], 'ORIGINAL_CONTROL_RESTORED')
        self.assertEqual(R.decode(R.raw(self.root / R.CONFIG)), self.original)
        self.assertEqual(R.raw(self.root / D.RELAY), b'# original relay\n')
        self.assertEqual(R.decode(R.raw(self.directory / 'completion.json')), self.failure)
        self.assertTrue((self.repair / 'instruction.json').exists())
        self.assertIsNone(R.repair_pending(self.root, self.original, self.run))
        self.assertFalse(self.run.called)

    def test_rollback_refuses_after_natural_launch(self):
        self.deploy()
        self.pending()
        with self.assertRaisesRegex(ValueError, 'same_scope_reconciliation'):
            D.rollback(self.root, self.base, OLD)

    def test_unfinished_legacy_wrapper_blocks_before_any_switch(self):
        self.write(self.root / R.STATE / ('a' * 64) / 'launch-intent.json', {'event_id': 'a' * 64})
        with self.assertRaisesRegex(ValueError, 'legacy_writer_not_terminal'):
            self.deploy()
        self.assertEqual(R.decode(R.raw(self.root / R.CONFIG)), self.original)
        self.assertFalse((self.root / D.RUNNER).exists())
        self.assertFalse((self.repair / 'instruction.json').exists())

    def test_completed_but_active_legacy_wrapper_blocks(self):
        self.legacy_query.return_value = subprocess.CompletedProcess([], 0,
                                        'LoadState=loaded\nActiveState=active\n', '')
        with self.assertRaisesRegex(ValueError, 'legacy_writer_can_still_run'):
            self.deploy()
        self.assertFalse((self.root / D.RUNNER).exists())

    def test_unknown_legacy_state_blocks_and_collected_unit_is_allowed(self):
        self.legacy_query.return_value = subprocess.CompletedProcess([], 1, '', 'permission denied')
        with self.assertRaisesRegex(ValueError, 'legacy_writer_can_still_run'):
            self.deploy()
        self.legacy_query.return_value = subprocess.CompletedProcess([], 4,
                                        'LoadState=not-found\nActiveState=inactive\n', '')
        self.deploy()
        self.assertFalse(self.run.called)

    def test_legacy_recovery_units_are_also_drained(self):
        self.write(self.directory / 'recovery-1.json', {'native_retry': False})
        self.legacy_query.side_effect = [subprocess.CompletedProcess([], 0,
             'LoadState=loaded\nActiveState=inactive\n', ''), subprocess.CompletedProcess([], 0,
             'LoadState=loaded\nActiveState=activating\n', '')]
        with self.assertRaisesRegex(ValueError, 'legacy_writer_can_still_run'):
            self.deploy()
        self.assertIn('-recovery-1.service', self.legacy_query.call_args.args[0][2])

    def test_rollback_rejects_drift_between_snapshot_and_replace(self):
        self.deploy()
        real = OLD.replace
        drift = b'# unrelated post-preflight edit\n'
        def change_after_config(path, before, after):
            real(path, before, after)
            if path == self.root / R.CONFIG:
                (self.root / D.RELAY).write_bytes(drift)
        with mock.patch.object(OLD, 'replace', side_effect=change_after_config):
            with self.assertRaisesRegex(ValueError, 'deployment_cas'):
                D.rollback(self.root, self.base, OLD)
        self.assertEqual(R.raw(self.root / D.RELAY), drift)
        self.assertFalse((self.base / 'rollback.json').exists())

    def test_repeated_rollback_preserves_exact_original_receipt(self):
        self.deploy()
        first = D.rollback(self.root, self.base, OLD)
        raw = R.raw(self.base / 'rollback.json')
        with mock.patch.object(R, 'now', return_value='2101-01-01T00:00:00Z'):
            second = D.rollback(self.root, self.base, OLD)
        self.assertEqual(first, second)
        self.assertEqual(raw, R.raw(self.base / 'rollback.json'))

    def test_rollback_receipt_postcommit_recovery(self):
        self.deploy()
        real = R.freeze
        def fault(path, value):
            real(path, value)
            if path.name == 'rollback.json':
                raise OSError('after rollback receipt commit')
        with mock.patch.object(R, 'freeze', side_effect=fault):
            with self.assertRaisesRegex(OSError, 'after rollback receipt'):
                D.rollback(self.root, self.base, OLD)
        raw = R.raw(self.base / 'rollback.json')
        D.rollback(self.root, self.base, OLD)
        self.assertEqual(R.raw(self.base / 'rollback.json'), raw)

    def test_partial_commit_failure_restores_control_and_leaves_candidate_audit(self):
        count = 0
        real = OLD.replace
        def fault(path, before, after):
            nonlocal count
            count += 1
            real(path, before, after)
            if count == 2:
                raise OSError('post-rename failure')
        with mock.patch.object(OLD, 'replace', side_effect=fault):
            with self.assertRaisesRegex(OSError, 'post-rename'):
                self.deploy()
        self.assertEqual(R.decode(R.raw(self.root / R.CONFIG)), self.original)
        self.assertEqual(R.raw(self.root / D.RELAY), b'# original relay\n')
        self.assertFalse((self.repair / 'instruction.json').exists())

    def test_compensated_apply_retry_keeps_fresh_preflight_history(self):
        count = 0
        real = OLD.replace
        def fault(path, before, after):
            nonlocal count
            count += 1
            real(path, before, after)
            if count == 2:
                raise OSError('after config rename')
        with mock.patch.object(R, 'now', return_value='2099-01-01T00:00:00+00:00'):
            with mock.patch.object(OLD, 'replace', side_effect=fault):
                with self.assertRaisesRegex(OSError, 'after config rename'):
                    self.deploy()
        first = {p.name: p.read_bytes() for p in (self.base / 'legacy-writer-preflights').glob('*.json')}
        self.assertEqual(len(first), 1)
        self.assertEqual(R.decode(R.raw(self.root / R.CONFIG)), self.original)
        with mock.patch.object(R, 'now', return_value='2099-01-01T00:00:01+00:00'):
            receipt = self.deploy()
        self.assertEqual(self.legacy_query.call_count, 2)
        after = {p.name: p.read_bytes() for p in (self.base / 'legacy-writer-preflights').glob('*.json')}
        self.assertEqual(len(after), 2)
        self.assertTrue(all(after[name] == raw for name, raw in first.items()))
        proof = R.decode(R.checked(self.root, receipt['legacy_writer_preflight']))
        self.assertEqual(proof['at_utc'], '2099-01-01T00:00:01+00:00')
        self.assertFalse(self.run.called)


if __name__ == '__main__':
    unittest.main()
