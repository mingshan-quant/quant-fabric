"""The existing net writer can delegate preparation without becoming a second writer."""
from datetime import datetime, timezone
import json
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
            _receipt_directory=Mock(), live_entry_receipt_path=lambda _: self.receipt))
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


if __name__ == '__main__':
    unittest.main()
