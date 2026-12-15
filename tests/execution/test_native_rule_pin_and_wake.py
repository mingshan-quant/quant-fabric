"""Native supervisor: the slow-round rule pin and the committed live-entry wake hint, case by case."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from executor import freqtrade_native_supervisor as n
from executor.account_native_client import atomic

PACKAGE = '1' * 64
RUN = 'live-' + '2' * 32
NOW = datetime(2026, 12, 16, 1, 0, 0, tzinfo=timezone.utc)


def z(moment):
    return moment.isoformat().replace('+00:00', 'Z')


class Wake(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name).resolve() / 'state'
        self.state.mkdir(mode=0o755)
        os.chmod(self.state, 0o755)
        self.record = {'run_id': RUN, 'package_sha256': PACKAGE,
                       'account_gate_scope': {'source_commit': 'a' * 40, 'signal_ttl_seconds': 60}}
        self.intent = dict(run_id=RUN, package_sha256=PACKAGE, execution_version='a' * 40, intent_id='intent',
                           client_order_id='original-id', signal_at=z(NOW))
        self.db = self.state / 'entry_attempts.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE account_native_requests(client_id TEXT, body TEXT, phase TEXT)')
        os.chmod(self.db, 0o644)

    def add(self, body, phase='REQUESTED', client=None):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('INSERT INTO account_native_requests VALUES(?,?,?)',
                      (client or body['client_order_id'], json.dumps(body), phase))

    def publish(self, document):
        atomic(self.state / 'account_request.json', document)

    def slot(self, *, previous=None, answered=None, now=NOW + timedelta(seconds=1)):
        return n._committed_live_entry_slot(self.state, self.record, os.getuid(), previous, answered, now)

    def ready(self):
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.add(self.intent)

    def test_the_committed_head_wakes(self):
        self.ready()
        self.assertEqual(self.slot(), NOW)

    def test_the_hint_document_has_exactly_its_two_fields(self):
        self.add(self.intent)
        for document in ({'schema_version': 1, 'intent': self.intent, 'extra': 1}, {'intent': self.intent},
                         {'schema_version': 2, 'intent': self.intent}, {'schema_version': True, 'intent': self.intent},
                         {'schema_version': 1.0, 'intent': self.intent}, {'schema_version': '1', 'intent': self.intent},
                         [1, self.intent]):
            with self.subTest(document=document):
                self.publish(document)
                self.assertIsNone(self.slot())
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.assertEqual(self.slot(), NOW)

    def test_each_identity_field_must_match_alone(self):
        for change in (dict(run_id='live-' + '3' * 32), dict(package_sha256='9' * 64), dict(execution_version='b' * 40)):
            with closing(sqlite3.connect(self.db)) as c, c:
                c.execute('DELETE FROM account_native_requests')
            changed = dict(self.intent, **change)
            self.add(changed)
            with self.subTest(change=change):
                self.publish({'schema_version': 1, 'intent': changed})
                self.assertIsNone(self.slot())
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('DELETE FROM account_native_requests')
        self.add(self.intent)
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.assertIsNone(self.slot(answered='intent'))
        self.assertEqual(self.slot(answered='other'), NOW)

    def test_the_slot_window_and_the_previous_slot(self):
        self.ready()
        self.assertEqual(self.slot(now=NOW), NOW)
        self.assertEqual(self.slot(now=NOW + timedelta(seconds=59, microseconds=999999)), NOW)
        self.assertIsNone(self.slot(now=NOW + timedelta(seconds=60)))
        self.assertIsNone(self.slot(now=NOW - timedelta(microseconds=1)))
        self.assertIsNone(self.slot(previous=NOW))
        self.assertIsNone(self.slot(previous=NOW + timedelta(seconds=1)))
        self.assertEqual(self.slot(previous=NOW - timedelta(microseconds=1)), NOW)

    def test_the_queue_head_must_be_this_exact_request(self):
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.assertIsNone(self.slot())
        self.add(self.intent, client='other-id')
        self.assertIsNone(self.slot())

    def test_only_the_oldest_request_is_the_head(self):
        later = dict(self.intent, client_order_id='later-id', intent_id='later')
        self.add(self.intent)
        self.add(later)
        self.publish({'schema_version': 1, 'intent': later})
        self.assertIsNone(self.slot())
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.assertEqual(self.slot(), NOW)

    def test_the_stored_body_must_equal_the_hint(self):
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.add(dict(self.intent, intent_id='changed'), client='original-id')
        self.assertIsNone(self.slot())

    def test_an_outstanding_order_blocks_every_head(self):
        self.ready()
        for phase in ('ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN'):
            with self.subTest(phase=phase):
                with closing(sqlite3.connect(self.db)) as c, c:
                    c.execute("DELETE FROM account_native_requests WHERE phase!='REQUESTED'")
                self.add(dict(self.intent, client_order_id='x'), phase=phase)
                self.assertIsNone(self.slot())
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE account_native_requests SET phase='FILLED' WHERE phase!='REQUESTED'")
        self.assertEqual(self.slot(), NOW)

    def test_an_unreadable_hint_or_queue_is_ignored(self):
        self.ready()
        os.chmod(self.db, 0o664)
        self.assertIsNone(self.slot())
        os.chmod(self.db, 0o644)
        self.assertEqual(self.slot(), NOW)
        self.publish({'schema_version': 1, 'intent': dict(self.intent, signal_at='2026-12-16 01:00:00')})
        self.assertIsNone(self.slot())
        self.publish({'schema_version': 1, 'intent': {k: v for k, v in self.intent.items() if k != 'run_id'}})
        self.assertIsNone(self.slot())
        self.db.unlink()
        self.publish({'schema_version': 1, 'intent': self.intent})
        self.assertIsNone(self.slot())


class RulePin(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.s = n.NativeSupervisor.__new__(n.NativeSupervisor)
        self.s.consumer = type('C', (), {'directory': self.root})()
        self.record = {'run_id': RUN, 'package_sha256': PACKAGE}
        self.rules = [
            dict(package_sha256='a' * 64, source_at=z(NOW - timedelta(hours=2)), expires_at=z(NOW - timedelta(seconds=121))),
            dict(package_sha256='b' * 64, source_at=z(NOW - timedelta(hours=2)), expires_at=z(NOW - timedelta(hours=1))),
            dict(package_sha256='c' * 64, source_at=z(NOW - timedelta(hours=1)), expires_at=z(NOW + timedelta(seconds=61)))]
        self.pin = self.write()
        p = patch.object(n, '_read', side_effect=lambda path, maximum: Path(path).read_bytes())
        self.read = p.start()
        self.addCleanup(p.stop)

    def write(self, **body):
        raw = json.dumps(dict({'writer_run_id': RUN, 'writer_package_sha256': PACKAGE, 'rules': self.rules}, **body)).encode()
        pin = hashlib.sha256(raw).hexdigest()
        folder = self.root / PACKAGE / 'control' / 'rule-revisions'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (pin + '.json')).write_bytes(raw)
        return pin

    def prior(self, **change):
        return dict({'live_rule_revision_sha256': self.pin, 'run_id': RUN, 'package_sha256': PACKAGE,
                     'observed_at': z(NOW - timedelta(seconds=5)), 'reconciliation': 'PASS',
                     'live_rule_exit_only_packages': ['a' * 64, 'b' * 64]}, **change)

    def pin_for(self, prior, now=NOW):
        return self.s._slow_round_rule_pin(self.record, prior, now)

    def test_a_fresh_matching_pin_keeps_its_scope_time(self):
        self.assertEqual(self.pin_for(self.prior()), z(NOW - timedelta(seconds=5)))
        self.read.assert_called_once_with(self.root / PACKAGE / 'control' / 'rule-revisions' / (self.pin + '.json'),
                                          maximum=4_000_000)
        carried = self.prior(reconciliation='FAIL', live_rule_scope_observed_at=z(NOW - timedelta(seconds=30)))
        self.assertEqual(self.pin_for(carried), z(NOW - timedelta(seconds=30)))

    def test_the_pin_must_name_this_generation(self):
        for prior in (None, [], 'x', self.prior(live_rule_revision_sha256=None), self.prior(live_rule_revision_sha256=self.pin.upper()),
                      self.prior(live_rule_revision_sha256=self.pin[:-1]), self.prior(run_id='live-' + '3' * 32),
                      self.prior(package_sha256='9' * 64)):
            with self.subTest(prior=str(prior)[:60]):
                self.assertIsNone(self.pin_for(prior))
        prior = self.prior()
        del prior['run_id']
        self.assertIsNone(self.pin_for(prior))

    def test_the_gate_must_be_at_most_twenty_seconds_old(self):
        for age, kept in ((0, True), (20, True), (20.000001, False), (-0.000001, False)):
            prior = self.prior(observed_at=z(NOW - timedelta(seconds=age)))
            with self.subTest(age=age):
                self.assertEqual(self.pin_for(prior) is not None, kept)
        self.assertIsNone(self.pin_for(self.prior(observed_at='2026-12-16 00:59:55')))

    def test_the_scope_time_must_be_at_most_105_seconds_old(self):
        for age, kept in ((105, True), (105.000001, False), (0, True), (-0.000001, False)):
            prior = self.prior(reconciliation='UNVERIFIED', live_rule_scope_observed_at=z(NOW - timedelta(seconds=age)))
            with self.subTest(age=age):
                self.assertEqual(self.pin_for(prior), z(NOW - timedelta(seconds=age)) if kept else None)
        self.assertIsNone(self.pin_for(self.prior(reconciliation='UNVERIFIED')))
        self.assertEqual(self.pin_for(self.prior(live_rule_scope_observed_at=z(NOW - timedelta(hours=1)))),
                         z(NOW - timedelta(seconds=5)))

    def test_the_revision_file_must_match_the_pin_and_this_writer(self):
        path = self.root / PACKAGE / 'control' / 'rule-revisions' / (self.pin + '.json')
        path.write_bytes(path.read_bytes() + b' ')
        self.assertIsNone(self.pin_for(self.prior()))
        for body in (dict(writer_run_id='live-' + '3' * 32), dict(writer_package_sha256='9' * 64), dict(rules={'a': 1}),
                     dict(rules=None)):
            with self.subTest(body=body):
                self.assertIsNone(self.pin_for(self.prior(live_rule_revision_sha256=self.write(**body))))
        self.read.side_effect = n.ContractError('native_read_changed_or_large')
        self.assertIsNone(self.pin_for(self.prior()))

    def test_no_rule_may_be_near_its_expiry(self):
        for offset, kept in ((-121, True), (-120, False), (0, False), (60, False), (61, True)):
            self.rules[2] = dict(self.rules[2], expires_at=z(NOW + timedelta(seconds=offset)))
            prior = self.prior(live_rule_revision_sha256=self.write(), live_rule_exit_only_packages=['b' * 64])
            with self.subTest(offset=offset):
                self.assertEqual(self.pin_for(prior) is not None, kept)

    def test_the_kept_scope_is_sorted_unique_and_already_expired(self):
        good = self.prior()
        self.assertIsNotNone(self.pin_for(dict(good, live_rule_exit_only_packages=[])))
        missing = dict(good)
        del missing['live_rule_exit_only_packages']
        self.assertIsNotNone(self.pin_for(missing))
        for scope in (['b' * 64, 'a' * 64], ['a' * 64, 'a' * 64], ['c' * 64], ['d' * 64], [1], ('a' * 64,), 'a' * 64, None):
            with self.subTest(scope=scope):
                self.assertIsNone(self.pin_for(dict(good, live_rule_exit_only_packages=scope)))

    def test_a_rule_that_never_started_is_not_expired(self):
        self.rules.append(dict(package_sha256='e' * 64, source_at=z(NOW - timedelta(hours=1)), expires_at=z(NOW - timedelta(hours=1))))
        pin = self.write()
        self.assertIsNone(self.pin_for(self.prior(live_rule_revision_sha256=pin, live_rule_exit_only_packages=['e' * 64])))
        self.rules[-1] = dict(self.rules[-1], source_at=z(NOW - timedelta(hours=1, microseconds=1)))
        pin = self.write()
        self.assertIsNotNone(self.pin_for(self.prior(live_rule_revision_sha256=pin, live_rule_exit_only_packages=['e' * 64])))


if __name__ == '__main__':
    unittest.main()
