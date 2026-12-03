"""The existing net writer can delegate preparation without becoming a second writer."""
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from executor import native_development_custody as custody
from executor.live_first_entry_v1 import DEVELOPMENT


class NativeDevelopmentCustodyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.release = self.root / 'release'
        self.release.mkdir()
        self.profile = self.release / 'live-profile.json'
        self.receipt = self.root / 'receipt.json'
        self.receipt.write_text(json.dumps({'kind': DEVELOPMENT}))
        (self.release / 'SOURCE_MANIFEST.json').write_text('{}')
        self.db = self.root / 'ledger.sqlite3'
        self.db.touch()
        self.controller = Mock()
        self.controller.deployment.return_value = {'release_root': str(self.release), 'source_commit': 'a' * 40}
        self.supervisor = SimpleNamespace(consumer=SimpleNamespace(directory=self.root, db=self.db,
            _receipt_directory=Mock(), live_entry_receipt_path=lambda _: self.receipt),
            limits=SimpleNamespace(uid=65532))
        self.writer = {'package_sha256': 'b' * 64, 'run_id': 'live-' + 'c' * 32}
        self.candidate = 'd' * 64

    def schedule(self, profile=None):
        custody.schedule_development(self.supervisor, self.controller, self.writer, self.candidate,
                                    self.profile if profile is None else profile)

    def test_matching_development_is_spawned_once_without_waiting(self):
        with patch.object(custody.subprocess, 'Popen') as start:
            self.schedule()
            self.schedule()
        start.assert_called_once()
        command = start.call_args.args[0]
        self.assertTrue(command[2].endswith('/native_development_custody.py'))
        self.assertEqual(command[3:8], [str(self.release), 'a' * 40, 'b' * 64, self.writer['run_id'], self.candidate])
        start.return_value.poll.assert_not_called()
        start.return_value.wait.assert_not_called()

    def test_wrong_kind_profile_or_existing_original_never_spawns(self):
        with patch.object(custody.subprocess, 'Popen') as start:
            self.schedule(self.root / 'wrong-profile.json')
            self.receipt.write_text(json.dumps({'kind': 'other-authorization'}))
            self.schedule()
            self.receipt.write_text(json.dumps({'kind': DEVELOPMENT}))
            (self.root / self.candidate).mkdir()
            self.schedule()
        start.assert_not_called()

    def test_poll_keeps_running_process_pending_and_backs_off_its_failure(self):
        process = Mock()
        process.poll.side_effect = [None, -14]
        self.supervisor._development_prepare = (process, self.candidate)
        with patch.object(custody, 'monotonic', side_effect=[30, 37]):
            custody.poll_development(self.supervisor)
            self.assertIsNotNone(self.supervisor._development_prepare)
            with self.assertLogs(custody.__name__, level='WARNING'):
                custody.poll_development(self.supervisor)
        self.assertIsNone(self.supervisor._development_prepare)
        with patch.object(custody.subprocess, 'Popen') as start:
            self.schedule()
            start.assert_not_called()
            with patch.object(custody, 'monotonic', return_value=157):
                custody.poll_development(self.supervisor)
            self.schedule()
            start.assert_called_once()

    def test_replenishment_leaves_account_loop_free_while_preparation_is_running(self):
        from executor import native_test_rotation as rotation

        process = Mock()
        process.poll.return_value = None
        self.supervisor._development_prepare = (process, self.candidate)
        with patch.object(rotation, '_candidates') as candidates:
            rotation._replenish_signed_net(self.supervisor, self.writer, self.root, datetime.now(timezone.utc))
        process.poll.assert_not_called()
        candidates.assert_not_called()

    def test_one_failed_dispatch_leaves_the_next_deferred_package_eligible(self):
        from executor import account_native_client, live_account_v1, live_ctl, native_test_rotation

        other = 'e' * 64

        def defer_candidates(*args, prepare_custodied, **kwargs):
            prepare_custodied(self.candidate, self.profile)
            prepare_custodied(other, self.profile)
            return iter(())

        with (patch.object(live_account_v1, 'LiveAccountRoot') as account,
              patch.object(live_ctl, 'Controller'),
              patch.object(native_test_rotation, '_live_profiles', return_value=(self.profile, None, None)),
              patch.object(native_test_rotation, '_candidates', side_effect=defer_candidates),
              patch.object(account_native_client, 'read_fixed', return_value={'new_entries_allowed': True}),
              patch.object(custody, 'schedule_development', side_effect=[OSError('first failed'), True]) as dispatch,
              self.assertLogs(native_test_rotation.__name__, level='WARNING')):
            account.return_value.enabled.return_value = True
            account.return_value.previously_published_rules.return_value = set()
            native_test_rotation._replenish_signed_net(
                self.supervisor, self.writer, self.root, datetime.now(timezone.utc))
        self.assertEqual([call.args[3] for call in dispatch.call_args_list], [self.candidate, other])
        self.assertIn(self.candidate, self.supervisor._development_prepare_retry_after)

    def test_publisher_rechecks_selection_namespace_and_receipt_before_prepare(self):
        from executor import account_native_client, freqtrade_consumer, live_ctl, native_prepare_profile
        from producer.contract_v1 import ContractError

        writer, run = self.writer['package_sha256'], self.writer['run_id']
        selected = dict(phase='ON', enabled=True, manage_existing=True, package_sha256=writer, run_id=run)
        gate = dict(run_id=run, reconciliation='PASS', new_entries_allowed=True,
                    live_rule_execution='SIGNED_NET_TARGET_V1')
        raw = self.receipt.read_bytes()
        receipt_pin = sha256(raw).hexdigest()
        original = self.supervisor.consumer
        original.intake = Mock()
        original.connect = Mock()
        self.controller._admission_publisher.return_value = nullcontext((original, self.profile))
        cases = (
            ('off', {'enabled': False}, {}, [], receipt_pin, 'original_writer_changed'),
            ('closed', {}, {'new_entries_allowed': False}, [], receipt_pin, 'original_writer_changed'),
            ('new run', {'run_id': 'live-new'}, {}, [], receipt_pin, 'original_writer_changed'),
            ('second writer', {}, {}, [('x', 'live-x', 'RUNNING')], receipt_pin, 'original_writer_changed'),
            ('existing SQL', {}, {}, [(self.candidate, 'live-q', 'PREPARED')], receipt_pin, 'existing_result_inspect'),
            ('unknown folder', {}, {}, [], receipt_pin, 'existing_result_inspect'),
            ('receipt changed', {}, {}, [], 'f' * 64, 'original_receipt_changed'),
            ('originals match', {}, {}, [], receipt_pin, None),
        )
        for label, selection_changes, gate_changes, extra, pin, error in cases:
            with self.subTest(label=label), closing(sqlite3.connect(':memory:')) as db:
                db.execute('CREATE TABLE runs (digest,run_id,status)')
                db.executemany('INSERT INTO runs VALUES (?,?,?)', [(writer,run,'RUNNING'), *extra])
                original.connect.return_value = nullcontext(db)
                self.controller.state.return_value = dict(selected, **selection_changes)
                unknown = self.root / self.candidate
                if label == 'unknown folder':
                    unknown.mkdir()
                with (patch.object(live_ctl, 'Controller', return_value=self.controller),
                      patch.object(account_native_client, 'read_fixed', return_value=dict(gate, **gate_changes)),
                      patch.object(native_prepare_profile, 'protected', return_value=raw),
                      patch.object(sys, 'path', sys.path[:]),
                      patch.object(freqtrade_consumer.Consumer, 'prepare', return_value={
                          'live_entry_admission': {'receipt_sha256': receipt_pin}}) as prepare):
                    args = self.release, 'a' * 40, writer, run, self.candidate, pin
                    if error:
                        with self.assertRaisesRegex(ContractError, error):
                            custody.prepare_from_publisher(*args)
                        prepare.assert_not_called()
                    else:
                        self.assertEqual(custody.prepare_from_publisher(*args), {'prepared': self.candidate})
                        prepare.assert_called_once()
                if unknown.exists():
                    unknown.rmdir()


if __name__ == '__main__':
    unittest.main()
