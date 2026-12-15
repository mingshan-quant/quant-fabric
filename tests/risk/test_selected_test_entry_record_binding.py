"""Binding tests for AccountGate.selected_test_entry_record.

A TEST-mode entry choice names one prepared DRYRUN package. The gate returns
that package's stored record only on a TEST gate with no incident, only for a
row of the same digest that is PREPARED under the chosen run, and only when
the record's mode, run, package, digest and expiry all match the choice and
the record has not expired. Anything else, including a malformed record or
choice, gives None.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import AccountGate, digest, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

NOW = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
PKG = 'a' * 64


class SelectedTestEntryRecord(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.gate = self.make_gate('TEST')
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.record = {'mode': 'DRYRUN', 'run_id': 'r1', 'package_sha256': PKG,
                       'expires_at': stamp(NOW + timedelta(minutes=5))}

    def make_gate(self, mode, **kwargs):
        policy = dynamic_policy() if mode == 'LIVE' else dict(LEGACY_POLICY)
        return AccountGate(self.path, environment=mode, exchange='binance', account_id='fixture',
                           policy=policy, clock=lambda: NOW, **kwargs)

    def store(self, *, record=None, digest_=PKG, run_id='r1', status='PREPARED', raw=None):
        record = self.record if record is None else record
        self.db.execute('INSERT INTO runs VALUES (?,?,?,?)',
                        (digest_, run_id, status, raw if raw is not None else json.dumps(record)))

    def choice(self, **over):
        value = {'package_sha256': PKG, 'run_id': 'r1', 'prepared_sha256': digest(self.record),
                 'expires_at': self.record['expires_at']}
        value.update(over)
        return value

    def select(self, choice=None, now=NOW, gate=None):
        gate = self.gate if gate is None else gate
        return gate.selected_test_entry_record(self.db, self.choice() if choice is None else choice, now)

    def test_matching_prepared_record_is_returned(self):
        self.store()
        self.assertEqual(self.select(), self.record)

    def test_only_a_test_gate_without_incident_reads_a_choice(self):
        self.store()
        self.assertIsNone(self.select(gate=self.make_gate('LIVE')))
        self.assertIsNone(self.select(gate=self.make_gate('TEST', incident={'incident_id': 'x'})))
        for bad in (None, [self.choice()], 'choice'):
            with self.subTest(choice=bad):
                self.assertIsNone(self.gate.selected_test_entry_record(self.db, bad, NOW))

    def test_row_must_be_prepared_under_the_chosen_run(self):
        for name, row in (('no row', dict(digest_='b' * 64)), ('other run', dict(run_id='r2')),
                          ('not prepared', dict(status='RUNNING'))):
            with self.subTest(name):
                self.db.execute('DELETE FROM runs')
                self.store(**row)
                self.assertIsNone(self.select())

    def test_record_fields_must_match_the_choice(self):
        changes = {'mode': {'mode': 'LIVE'}, 'run': {'run_id': 'r2'}, 'package': {'package_sha256': 'b' * 64},
                   'expiry': {'expires_at': stamp(NOW + timedelta(minutes=6))}}
        for name, over in changes.items():
            with self.subTest(name):
                self.db.execute('DELETE FROM runs')
                record = dict(self.record, **over)
                self.store(record=record)
                # The choice keeps the original expiry but carries this record's digest,
                # so only the changed field can refuse it.
                self.assertIsNone(self.select(self.choice(prepared_sha256=digest(record))))
        self.db.execute('DELETE FROM runs')
        self.store()
        self.assertIsNone(self.select(self.choice(prepared_sha256='0' * 64)))
        self.assertIsNone(self.select(self.choice(expires_at=stamp(NOW + timedelta(minutes=6)))))

    def test_record_must_not_have_expired(self):
        self.store()
        expires = NOW + timedelta(minutes=5)
        self.assertEqual(self.select(now=expires - timedelta(microseconds=1)), self.record)
        self.assertIsNone(self.select(now=expires))

    def test_malformed_record_or_choice_gives_none(self):
        self.store(raw='not json')
        self.assertIsNone(self.select())
        self.db.execute('DELETE FROM runs')
        self.store(record={'mode': 'DRYRUN'})
        self.assertIsNone(self.select())
        self.db.execute('DELETE FROM runs')
        self.store()
        self.assertIsNone(self.select({'package_sha256': PKG}))
        self.assertIsNone(self.select(self.choice(expires_at='soon')))


if __name__ == '__main__':
    unittest.main()
