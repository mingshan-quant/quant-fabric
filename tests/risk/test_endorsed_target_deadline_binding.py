"""A net-target deadline is endorsed only by a heartbeat that still shows the same decision.

LiveAccountRoot._endorsed_target_deadline reads the latest guardian heartbeat
and requires it to be this process, for the same revision, boundary, decision
and validation as the status prepare started from.  It then returns the
earliest of the control, decision, venue and heartbeat deadlines, and refuses
when the clock is before the newer observation or at or past that deadline.
Each condition is broken alone while the rest stays valid.
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

RUN, TICKS, PIN = 'run-1', 4242, '1' * 64
NOW = datetime(2026, 12, 15, 6, 0, 30, tzinfo=timezone.utc)


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


def status():
    return {'state': 'SIGNALS_EVALUATED', 'decision_sha256': '2' * 64, 'boundary': '2026-12-15T06:00:00Z',
            'native_validation': {'state': 'NATIVE_VALIDATION_RETAINED', 'validation_sha256': '3' * 64}}


class EndorsedTargetDeadline(unittest.TestCase):

    def setUp(self):
        self.clock = NOW
        self.loaded = {'run_id': RUN, 'process_start_ticks': TICKS}
        self.status = status()
        self.heartbeat = {'run_id': RUN, 'process_start_ticks': TICKS, 'at': at(-5),
                          'live_rule_inputs': {'revision_sha256': PIN, 'decision': status()}}
        self.control = {'valid_until': at(40)}
        self.decision = {'valid_until': at(50)}
        self.source = {'observed_at': at(-3)}
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.uid = 65532
        account.clock = lambda: self.clock
        self.account = account
        self.state = Path('/nonexistent/state')
        started = patch.object(L, 'read_fixed', Mock(side_effect=self.read_fixed))
        started.start()
        self.addCleanup(started.stop)

    def read_fixed(self, path, owner, limit):
        self.assertEqual((path, owner), (self.state / 'guardian_heartbeat.json', 65532))
        return self.heartbeat

    def deadline(self):
        return self.account._endorsed_target_deadline(self.state, self.loaded, PIN, self.control, self.decision,
                                                      self.status, self.source)

    def latest(self):
        return self.heartbeat['live_rule_inputs']['decision']

    def test_returns_the_earliest_deadline(self):
        # heartbeat at -5 and venue at -3 both end 20 s later; the venue's is later, so the heartbeat's wins.
        self.assertEqual(self.deadline(), NOW + timedelta(seconds=15))
        cases = {'control': at(10), 'decision': at(11), 'venue': None}
        for name, value in cases.items():
            with self.subTest(earliest=name):
                self.setUp()
                if name == 'control':
                    self.control['valid_until'] = value
                    expected = NOW + timedelta(seconds=10)
                elif name == 'decision':
                    self.decision['valid_until'] = value
                    expected = NOW + timedelta(seconds=11)
                else:
                    self.source['observed_at'] = at(-8)
                    expected = NOW + timedelta(seconds=12)
                self.assertEqual(self.deadline(), expected)

    def test_heartbeat_must_show_the_same_decision(self):
        changes = {
            'run': lambda: self.heartbeat.__setitem__('run_id', 'run-2'),
            'ticks': lambda: self.heartbeat.__setitem__('process_start_ticks', TICKS + 1),
            'revision': lambda: self.heartbeat['live_rule_inputs'].__setitem__('revision_sha256', '9' * 64),
            'state': lambda: self.latest().__setitem__('state', 'DECIDED'),
            'boundary': lambda: self.latest().__setitem__('boundary', '2026-12-15T06:01:00Z'),
            'decision': lambda: self.latest().__setitem__('decision_sha256', '9' * 64),
            'validation pin': lambda: self.latest()['native_validation'].__setitem__('validation_sha256', '9' * 64),
            'validation state': lambda: self.latest()['native_validation'].__setitem__('state', 'PENDING'),
            'validation gone': lambda: self.latest().pop('native_validation'),
            'no inputs': lambda: self.heartbeat.pop('live_rule_inputs'),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                with self.assertRaisesRegex(ContractError, 'live_net_worker_decision_changed'):
                    self.deadline()

    def test_status_without_validation_matches_heartbeat_without_validation(self):
        self.status.pop('native_validation')
        self.latest().pop('native_validation')
        self.assertEqual(self.deadline(), NOW + timedelta(seconds=15))
        self.latest()['native_validation'] = {'state': 'NATIVE_VALIDATION_RETAINED'}
        with self.assertRaisesRegex(ContractError, 'live_net_worker_decision_changed'):
            self.deadline()

    def test_clock_must_be_after_both_observations_and_before_the_deadline(self):
        cases = (
            ('before heartbeat', dict(heartbeat=1), False),
            ('before venue', dict(source=1), False),
            ('at the newer observation', dict(source=0), True),
            ('just before deadline', dict(clock=14), True),
            ('at deadline', dict(clock=15), False),
        )
        for name, case, accepted in cases:
            with self.subTest(case=name):
                self.setUp()
                if 'heartbeat' in case:
                    self.heartbeat['at'] = at(case['heartbeat'])
                if 'source' in case:
                    self.source['observed_at'] = at(case['source'])
                if 'clock' in case:
                    self.clock = NOW + timedelta(seconds=case['clock'])
                if accepted:
                    self.assertGreater(self.deadline(), self.clock)
                else:
                    with self.assertRaisesRegex(ContractError, 'live_net_original_account_basis_changed'):
                        self.deadline()


if __name__ == '__main__':
    unittest.main()
