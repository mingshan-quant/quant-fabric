"""The last check before a rule decision's request, result, offer or publication (#1167).

LiveAccountRoot.require_decision_endorsed reads the guardian heartbeat twice.
If the first one carries a renewed validation receipt, it proves the renewal is
equivalent to the plan's basis (archived netted pairs, or the stored target's
envelopes), then the second, latest heartbeat must still be this process, fresh,
before the deadline, for the same revision, boundary and decision, and hold a
retained validation that is the basis or the proven renewal.

Each condition is broken alone while the rest stays valid.  The validation
replay is a stand-in; the gate and consumer reads use small sqlite files.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from executor.position_policy import NET_VALIDATION_ENVELOPE  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

RUN, SCOPE, TICKS = 'run-1', 'scope-a', 4242
DECISION, BASIS, RENEWED, TARGETS = '2' * 64, '3' * 64, '5' * 64, '6' * 64
BOUNDARY = '2026-12-15T06:00:00Z'
NOW = datetime(2026, 12, 15, 6, 0, 30, tzinfo=timezone.utc)
PAIRS = {'ETH/USDT:USDT': '0.5', 'BTC/USDT:USDT': '0.5'}
AMOUNTS = {'ETH/USDT:USDT': '10'}


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


def heartbeat(validation=BASIS, **over):
    body = {'run_id': RUN, 'process_start_ticks': TICKS, 'at': at(-5),
            'live_rule_inputs': {'revision_sha256': None,
                                 'decision': {'state': 'SIGNALS_EVALUATED', 'decision_sha256': DECISION,
                                              'boundary': BOUNDARY,
                                              'native_validation': {'state': 'NATIVE_VALIDATION_RETAINED',
                                                                    'validation_sha256': validation}}}}
    body.update(over)
    return body


class RequireDecisionEndorsed(unittest.TestCase):

    def setUp(self, *, netted=False):
        self.clock = NOW
        self.revision = {'validation_weights': {'method': NET_VALIDATION_ENVELOPE if netted else 'EQUAL'}}
        self.revision_raw = json.dumps(self.revision).encode()
        self.plan = {'run_id': RUN, 'revision_sha256': sha256(self.revision_raw), 'decision_sha256': DECISION,
                     'boundary': BOUNDARY, 'valid_until': at(30), 'validation_basis_sha256': BASIS,
                     'targets_sha256': TARGETS}
        self.loaded = {'run_id': RUN, 'process_start_ticks': TICKS}
        self.first = heartbeat()
        self.latest = heartbeat()
        for beat in (self.first, self.latest):
            beat['live_rule_inputs']['revision_sha256'] = self.plan['revision_sha256']
        self.decision = {'decision_sha256': DECISION}
        self.receipt_pairs = dict(PAIRS)
        self.amounts = dict(AMOUNTS)
        self.reads = []

        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.consumer_path = Path(work.name) / 'consumer.sqlite3'
        self.gate_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.gate_db.close)
        consumer_db = sqlite3.connect(self.consumer_path, isolation_level=None)
        # Register every close before any statement can fail.
        self.addCleanup(consumer_db.close)
        for db in (self.gate_db, consumer_db):
            db.executescript('''
                CREATE TABLE live_rule_validation_inputs(scope TEXT, run_id TEXT, validation_sha256 TEXT, body TEXT);
                CREATE TABLE live_rule_net_targets(scope TEXT, run_id TEXT, targets_sha256 TEXT, body TEXT);
            ''')
        consumer_db.close()

        def connect():
            connection = sqlite3.connect(self.consumer_path)
            self.addCleanup(connection.close)
            return connection

        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.gate = SimpleNamespace(scope=SCOPE)
        account.consumer = SimpleNamespace(connect=connect)
        account.base = Path(work.name)
        account.owner = 0
        account.uid = 65532
        account.clock = lambda: self.clock
        account._native_rule_validation = Mock(side_effect=self.native_validation)
        self.account = account
        for name, value in (('read_fixed', Mock(side_effect=self.read_fixed)),
                            ('read_fixed_bytes', Mock(side_effect=self.read_fixed_bytes))):
            started = patch.object(L, name, value)
            started.start()
            self.addCleanup(started.stop)

    def native_validation(self, loaded, decision, status, revision):
        self.assertEqual((loaded, decision, revision), (self.loaded, self.decision, self.revision))
        self.assertEqual(status, self.first['live_rule_inputs']['decision'])
        return None, json.dumps({'pairs': self.receipt_pairs}), self.amounts

    def read_fixed(self, path, owner, limit):
        self.assertEqual((path.parent, owner), (self.account.base / 'state', 65532))
        self.reads.append(path.name)
        if path.name == 'live_rule_decision.json':
            return self.decision
        self.assertEqual(path.name, 'guardian_heartbeat.json')
        return self.first if self.reads.count(path.name) == 1 else self.latest

    def read_fixed_bytes(self, path, owner, limit):
        self.assertEqual(path, self.account.base / 'control' / 'rule-revisions' / (self.plan['revision_sha256']
                                                                                  + '.json'))
        self.assertEqual(owner, 0)
        self.reads.append('revision')
        return self.revision_raw

    def renew(self):
        self.first['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = RENEWED
        self.latest['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = RENEWED

    def archive(self, db=None, *, pairs=PAIRS, basis=BASIS, envelopes=AMOUNTS, targets=TARGETS, run=RUN):
        connection = db or sqlite3.connect(self.consumer_path, isolation_level=None)
        try:
            connection.execute('INSERT INTO live_rule_validation_inputs VALUES (?,?,?,?)',
                               (SCOPE, run, basis, json.dumps({'pairs': pairs})))
            connection.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?)',
                               (SCOPE, run, targets, json.dumps({'validation_envelopes': envelopes})))
        finally:
            if db is None:
                connection.close()

    def endorse(self, connection=None, **kwargs):
        return self.account.require_decision_endorsed(self.loaded, self.plan, connection, **kwargs)

    def assertRefused(self, error='live_net_worker_decision_changed', **kwargs):
        with self.assertRaisesRegex(ContractError, error):
            self.endorse(**kwargs)

    # -- the latest heartbeat --------------------------------------------------

    def test_accepts_the_same_decision(self):
        self.assertIsNone(self.endorse())
        self.assertEqual(self.reads, ['guardian_heartbeat.json', 'guardian_heartbeat.json'])

    def test_timed_exit_has_its_own_rules(self):
        self.plan['timed_exit'] = {'kind': 'horizon'}
        self.latest['run_id'] = 'run-2'
        self.assertIsNone(self.endorse())
        self.assertEqual(self.reads, [])

    def test_latest_heartbeat_must_be_this_process_and_decision(self):
        changes = {
            'run': lambda b: b.__setitem__('run_id', 'run-2'),
            'ticks': lambda b: b.__setitem__('process_start_ticks', TICKS + 1),
            'revision': lambda b: b['live_rule_inputs'].__setitem__('revision_sha256', '9' * 64),
            'state': lambda b: b['live_rule_inputs']['decision'].__setitem__('state', 'DECIDED'),
            'decision': lambda b: b['live_rule_inputs']['decision'].__setitem__('decision_sha256', '9' * 64),
            'boundary': lambda b: b['live_rule_inputs']['decision'].__setitem__('boundary', '2026-12-15T06:01:00Z'),
            'validation state': lambda b: b['live_rule_inputs']['decision']['native_validation'].__setitem__(
                'state', 'NATIVE_VALIDATION_PENDING'),
            'validation pin': lambda b: b['live_rule_inputs']['decision']['native_validation'].__setitem__(
                'validation_sha256', '9' * 64),
            'no decision': lambda b: b['live_rule_inputs'].pop('decision'),
            'no inputs': lambda b: b.pop('live_rule_inputs'),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change(self.latest)
                self.assertRefused()

    def test_without_a_basis_validation_is_not_required(self):
        self.plan['validation_basis_sha256'] = None
        self.latest['live_rule_inputs']['decision'].pop('native_validation')
        self.first['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = RENEWED
        self.assertIsNone(self.endorse())
        self.assertEqual(self.reads, ['guardian_heartbeat.json', 'guardian_heartbeat.json'])
        self.latest['run_id'] = 'run-2'
        self.assertRefused()

    def test_heartbeat_age_window(self):
        for age, accepted in ((-1, False), (0, True), (20, True), (21, False)):
            with self.subTest(age=age):
                self.setUp()
                self.latest['at'] = at(-age)
                if accepted:
                    self.assertIsNone(self.endorse())
                else:
                    self.assertRefused()

    def test_deadline_is_the_earlier_of_plan_and_caller(self):
        cases = ((None, 29, True), (None, 30, False),
                 (NOW + timedelta(seconds=10), 9, True), (NOW + timedelta(seconds=10), 10, False),
                 (NOW + timedelta(seconds=40), 29, True), (NOW + timedelta(seconds=40), 30, False))
        for deadline, offset, accepted in cases:
            with self.subTest(deadline=deadline, offset=offset):
                self.setUp()
                self.clock = NOW + timedelta(seconds=offset)
                self.latest['at'] = stamp(self.clock)
                kwargs = {} if deadline is None else {'deadline': deadline}
                if accepted:
                    self.assertIsNone(self.endorse(**kwargs))
                else:
                    self.assertRefused(**kwargs)

    # -- a renewed validation receipt ----------------------------------------

    def test_unchanged_or_missing_renewal_needs_no_proof(self):
        for first in (BASIS, None):
            with self.subTest(first=first):
                self.setUp()
                self.first['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = first
                self.assertIsNone(self.endorse())
                self.assertNotIn('live_rule_decision.json', self.reads)
        self.setUp()
        self.first['live_rule_inputs'] = None
        self.assertIsNone(self.endorse())

    def test_renewal_proven_by_the_stored_target_envelopes(self):
        self.renew()
        self.archive()
        self.assertIsNone(self.endorse())
        self.assertEqual(self.reads, ['guardian_heartbeat.json', 'live_rule_decision.json', 'revision',
                                      'guardian_heartbeat.json'])
        # The latest heartbeat may still show the basis itself.
        self.setUp()
        self.first['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = RENEWED
        self.archive()
        self.assertIsNone(self.endorse())

    def test_renewal_proven_by_the_archived_netted_pairs(self):
        self.setUp(netted=True)
        self.renew()
        self.archive()
        self.assertIsNone(self.endorse())

    def test_unproven_renewal_is_refused(self):
        for netted in (False, True):
            cases = {
                'nothing stored': {},
                'other amounts': {'envelopes': {'ETH/USDT:USDT': '11'}, 'pairs': {'ETH/USDT:USDT': '1'}},
                'other run': {'run': 'run-2'},
                'other basis or targets': {'basis': '8' * 64, 'targets': '8' * 64},
            }
            for name, archived in cases.items():
                with self.subTest(netted=netted, case=name):
                    self.setUp(netted=netted)
                    self.renew()
                    if archived:
                        self.archive(**archived)
                    self.assertRefused('live_net_worker_validation_changed')

    def test_netted_and_ordinary_rules_check_their_own_store(self):
        for netted in (False, True):
            with self.subTest(netted=netted):
                self.setUp(netted=netted)
                self.renew()
                # Only the other kind's record matches.
                if netted:
                    self.archive(pairs={'ETH/USDT:USDT': '1'})
                else:
                    self.archive(envelopes={'ETH/USDT:USDT': '11'})
                self.assertRefused('live_net_worker_validation_changed')

    def test_renewal_is_read_from_the_given_connection(self):
        self.renew()
        self.archive(self.gate_db)
        self.assertIsNone(self.endorse(self.gate_db))
        self.setUp()
        self.renew()
        self.archive(self.gate_db)
        self.assertRefused('live_net_worker_validation_changed')
        self.setUp()
        self.renew()
        self.archive()
        self.assertRefused('live_net_worker_validation_changed', connection=self.gate_db)

    def test_renewal_needs_this_revision_and_decision(self):
        for change in ('revision bytes', 'decision'):
            with self.subTest(change=change):
                self.setUp()
                self.renew()
                self.archive()
                if change == 'revision bytes':
                    self.revision_raw += b' '
                else:
                    self.decision = {'decision_sha256': '9' * 64}
                self.assertRefused()
                self.account._native_rule_validation.assert_not_called()

    def test_latest_validation_must_be_basis_or_proven_renewal(self):
        self.renew()
        self.archive()
        self.latest['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = '7' * 64
        self.assertRefused()
        # A renewal seen only in the latest heartbeat was never proven.
        self.setUp()
        self.latest['live_rule_inputs']['decision']['native_validation']['validation_sha256'] = RENEWED
        self.archive()
        self.assertRefused()


if __name__ == '__main__':
    unittest.main()
