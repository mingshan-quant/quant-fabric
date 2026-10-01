import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import mac_handoff_pull as pull
import verify_mac_changed_revision as v
from publication_contract import ContractError, MISSION, digest, write_json
from test_publication import content_for

HERE = Path(__file__).resolve().parent


class ChangedRevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE / 'runtime', prefix='mac-verify-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.entry = self.root / 'note.md'
        self.first = pull.render(content_for(1), 'VERIFIED_HUB_HANDOFF', 'baseline')
        self.second = pull.render(content_for(2), 'VERIFIED_HUB_HANDOFF', 'changed')
        self.target = {'revision': 2, 'sha256': digest(content_for(2))}
        self.entry.write_bytes(self.first)
        self.state = {'mission': MISSION, 'entry_sha256': digest(self.first),
                      'remote_revision': 1, 'remote_sha256': digest(content_for(1))}
        write_json(self.root / 'pull-state.json', self.state)
        write_json(self.root / 'last-run.json', {'status': 'UNCHANGED'})
        for owner, name, value in [(pull, 'ENTRY', self.entry), (pull, 'STATE_DIR', self.root),
                                    (v, 'ARM', self.root / 'arm.json'), (v, 'REPORT', self.root / 'report.json')]:
            context = patch.object(owner, name, value); context.start(); self.addCleanup(context.stop)
        context = patch.object(v, 'expected', return_value=self.target)
        context.start(); self.addCleanup(context.stop)
        with patch.object(v, 'agent_state', return_value={'state': 'not running', 'runs': '7'}):
            v.arm()

    def test_waiting_never_kickstarts_or_changes_note(self):
        with patch.object(pull, 'ssh_read', return_value={'status': 'UNCHANGED', 'revision': 1,
                                                        'host_identity_verified': True}), patch.object(v, 'kick_and_wait') as kick:
            result = v.verify()
        self.assertEqual(result['status'], 'WAITING_FOR_MAIN_DEPLOY')
        kick.assert_not_called()
        self.assertEqual(self.entry.read_bytes(), self.first)

    def test_changed_and_repeat_path(self):
        calls = []
        def run():
            calls.append(1)
            if len(calls) == 1:
                self.entry.write_bytes(self.second)
                self.state.update(entry_sha256=digest(self.second), remote_revision=2,
                                  remote_sha256=self.target['sha256'])
                write_json(self.root / 'pull-state.json', self.state)
                receipt = {'status': 'UPDATED', 'remote_sha256': self.target['sha256'], 'remote_revision': 2}
            else:
                receipt = {'status': 'UNCHANGED', 'transferred_bytes': 0}
            write_json(self.root / 'last-run.json', receipt)
            return {'after': {'last exit code': '0'}}
        with patch.object(pull, 'ssh_read', return_value={**self.target, 'host_identity_verified': True}), patch.object(v, 'kick_and_wait', run):
            result = v.verify()
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(len(calls), 2)
        self.assertTrue(result['changed_revision_background_verified'])

    def test_agent_timeout_not_counted_as_changed_write(self):
        with patch.object(pull, 'ssh_read', return_value={**self.target, 'host_identity_verified': True}), patch.object(v, 'kick_and_wait', return_value={'after': {'last exit code': '124'}}) as kick:
            result = v.verify()
        self.assertEqual(result['status'], 'CHANGED_WRITE_FAILED')
        self.assertFalse(result['changed_revision_background_verified'])
        self.assertEqual(kick.call_count, 1)

    def test_changed_before_controlled_run_is_not_false_attribution(self):
        self.entry.write_bytes(self.second)
        with patch.object(pull, 'ssh_read', return_value={**self.target, 'host_identity_verified': True}), patch.object(v, 'kick_and_wait') as kick:
            with self.assertRaisesRegex(ContractError, 'NOTE_CHANGED_BEFORE'): v.verify()
        kick.assert_not_called()

    def test_arm_dedup_preserves_original_baseline(self):
        original = v.ARM.read_bytes()
        with patch.object(v, 'agent_state', return_value={'state': 'not running', 'runs': '9'}):
            self.assertEqual(v.arm()['status'], 'ALREADY_ARMED')
        self.assertEqual(v.ARM.read_bytes(), original)

    def test_changed_target_not_rearmed_silently(self):
        other = {'revision': 3, 'sha256': digest(content_for(3))}
        with patch.object(v, 'expected', return_value=other), patch.object(v, 'agent_state', return_value={}):
            with self.assertRaisesRegex(ContractError, 'ARM_CONFLICT'): v.arm()

    def test_explicit_retarget_preserves_original_baseline(self):
        before = json.loads(v.ARM.read_text())
        target = {'revision': 3, 'sha256': digest(content_for(3))}
        with patch.object(v, 'expected', return_value=target), patch.object(v, 'agent_state', return_value={}):
            self.assertEqual(v.arm(retarget=True)['status'], 'RETARGETED_UNCHANGED_BASELINE')
        after = json.loads(v.ARM.read_text())
        self.assertEqual(after['baseline_state'], before['baseline_state'])
        self.assertEqual(after['armed_at'], before['armed_at'])
        self.assertEqual(after['previous_target'], before['target'])
        self.assertEqual(self.entry.read_bytes(), self.first)

    def test_retarget_rejects_baseline_advance(self):
        self.entry.write_bytes(self.second)
        self.state.update(entry_sha256=digest(self.second), remote_revision=2, remote_sha256=self.target['sha256'])
        write_json(self.root / 'pull-state.json', self.state)
        target = {'revision': 3, 'sha256': digest(content_for(3))}
        with patch.object(v, 'expected', return_value=target), patch.object(v, 'agent_state', return_value={}):
            with self.assertRaisesRegex(ContractError, 'RETARGET_BASELINE'): v.arm(retarget=True)

    def test_kick_response_timeout_reconciles_without_resubmit(self):
        states = [{'state': 'not running', 'runs': '7'}, {'state': 'running', 'runs': '8'},
                  {'state': 'not running', 'runs': '8', 'last exit code': '0'}]
        with patch.object(v, 'agent_state', side_effect=states), patch.object(v.time, 'sleep'), \
                patch.object(v.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['kickstart'], 5)) as kick:
            result = v.kick_and_wait()
        self.assertTrue(result['kickstart_response_timed_out'])
        self.assertTrue(result['reconciled_without_resubmit'])
        self.assertEqual(result['after']['runs'], '8')
        kick.assert_called_once()

    def test_kick_timeout_without_run_advance_is_bounded_failure(self):
        with patch.object(v, 'agent_state', return_value={'state': 'not running', 'runs': '7'}), \
                patch.object(v.time, 'sleep'), patch.object(v.time, 'monotonic', return_value=0), \
                patch.object(v.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['kickstart'], 5)) as kick:
            with self.assertRaisesRegex(ContractError, 'WAIT_BUDGET_EXCEEDED'): v.kick_and_wait()
        kick.assert_called_once()

    def test_kick_refused_does_not_poll_or_resubmit(self):
        with patch.object(v, 'agent_state', return_value={'state': 'not running', 'runs': '7'}) as state, \
                patch.object(v.subprocess, 'run', return_value=Mock(returncode=3)) as kick:
            with self.assertRaisesRegex(ContractError, 'KICKSTART_FAILED'): v.kick_and_wait()
        state.assert_called_once()
        kick.assert_called_once()


if __name__ == '__main__':
    unittest.main()
