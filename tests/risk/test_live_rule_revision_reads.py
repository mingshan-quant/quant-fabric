"""The Worker's reads of Root-published rule revisions and their source members.

Covers WorkerPermit.live_rule_inputs, _read_rule_revision and verified_rule_members:
transaction and database binding, the current entry control, the revision pin and
its content binding, the per-run cursor chain, staging time, the eligible window and
content-addressed members. Synthetic files in a throwaway directory; no engine or order.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace as NS
import unittest

from executor.account_native_client import RULE_SOURCE_BYTES, WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded, stamp

NOW = datetime(2026, 11, 6, 9, 0, 10, tzinfo=timezone.utc)
RUN, PACKAGE = 'live-' + 'a' * 32, 'b' * 64


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        self.db = self.root / 'entry_attempts.sqlite3'
        sqlite3.connect(self.db).close()
        (self.root / 'rule-revisions').mkdir()
        (self.root / 'rule-sources').mkdir()
        self.control = self.root / 'entry_gate.json'
        self.permit = object.__new__(WorkerPermit)
        self.permit.environment = 'LIVE'
        self.permit.db = self.db
        self.permit.guard = NS(control=str(self.control))
        self.permit.owner = os.getuid()
        self.permit.binding = {'run_id': RUN, 'package_sha256': PACKAGE}
        self.permit.clock = lambda: NOW

    def write(self, path, raw, mode=0o644):
        path.write_bytes(raw)
        path.chmod(mode)
        return path

    def revision(self, number=1, previous=None, rules=None, raw=None, **fields):
        value = dict(schema_version=1, revision=number, writer_run_id=RUN, writer_package_sha256=PACKAGE,
                     staged_at=stamp(NOW - timedelta(seconds=5)), rules=rules if rules is not None else [])
        if previous is not None:
            value['previous_revision_sha256'] = previous
        value.update(fields)
        raw = raw if raw is not None else encoded(value).encode()
        pin = sha(raw)
        self.write(self.root / 'rule-revisions' / (pin + '.json'), raw)
        return pin

    def publish(self, pin, **fields):
        value = dict(run_id=RUN, package_sha256=PACKAGE, observed_at=stamp(NOW - timedelta(seconds=10)),
                     valid_until=stamp(NOW + timedelta(seconds=30)), live_rule_revision_sha256=pin)
        value.update(fields)
        self.write(self.control, encoded(value).encode())

    def inputs(self, db=None):
        connection = sqlite3.connect(db or self.db, isolation_level=None)
        try:
            connection.execute('BEGIN')
            result = self.permit.live_rule_inputs(connection)
            connection.execute('COMMIT')
            return result
        finally:
            connection.close()

    def cursor(self):
        with sqlite3.connect(self.db) as c:
            if not c.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_cursor'").fetchone():
                return []
            return sorted(c.execute('SELECT run_id,revision,revision_sha256 FROM live_rule_cursor').fetchall())

    def reset_cursor(self):
        with sqlite3.connect(self.db) as c:
            c.execute('DROP TABLE IF EXISTS live_rule_cursor')


class Binding(Base):
    def test_needs_live_and_an_open_transaction_on_the_worker_database(self):
        self.publish(self.revision())
        self.permit.environment = 'TEST'
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_transaction_required'):
            self.inputs()
        self.permit.environment = 'LIVE'
        connection = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(connection.close)
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_transaction_required'):
            self.permit.live_rule_inputs(connection)
        other = self.root / 'other.sqlite3'
        sqlite3.connect(other).close()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_original_db_required'):
            self.inputs(other)
        memory = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(memory.close)
        memory.execute('BEGIN')
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_original_db_required'):
            self.permit.live_rule_inputs(memory)

    def test_control_must_be_readable_current_and_bound(self):
        pin = self.revision()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_unreadable'):
            self.inputs()
        for fields in (dict(run_id='live-' + 'c' * 32), dict(package_sha256='c' * 64),
                       dict(observed_at=stamp(NOW + timedelta(seconds=1))), dict(valid_until=stamp(NOW)),
                       dict(observed_at=stamp(NOW - timedelta(seconds=21)))):
            with self.subTest(fields=fields), self.assertRaisesRegex(Blocked, 'stale_or_unbound'):
                self.publish(pin, **fields)
                self.inputs()
        self.publish(pin, observed_at=stamp(NOW - timedelta(seconds=20)))
        self.assertEqual(self.inputs()[0]['revision'], 1)
        for fields in (dict(observed_at='now'), dict(valid_until='soon')):
            with self.subTest(fields=fields), self.assertRaisesRegex(Blocked, 'revision_unreadable'):
                self.publish(pin, **fields)
                self.inputs()
        self.publish(pin)
        self.control.chmod(0o664)
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.inputs()

    def test_control_is_checked_again_after_the_revision_read(self):
        self.publish(self.revision())
        times = iter([NOW, NOW + timedelta(seconds=30)])
        self.permit.clock = lambda: next(times)
        with self.assertRaisesRegex(Blocked, 'stale_or_unbound'):
            self.inputs()
        self.assertEqual(self.cursor(), [])


class Revision(Base):
    def test_pin_must_be_lowercase_sha256(self):
        pin = self.revision()
        for bad in (None, pin.upper(), pin[:-1], pin + '0', 7):
            with self.subTest(bad=bad), self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_missing'):
                self.publish(bad)
                self.inputs()

    def test_revision_file_must_exist_match_its_pin_and_bind_this_run(self):
        self.publish('d' * 64)
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_unreadable'):
            self.inputs()
        pin = self.revision()
        path = self.root / 'rule-revisions' / (pin + '.json')
        self.write(path, path.read_bytes() + b' ')
        self.publish(pin)
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_binding'):
            self.inputs()
        for fields in (dict(schema_version=2), dict(schema_version='1'), dict(schema_version=1.0),
                       dict(revision=0), dict(revision='1'), dict(revision=1.0), dict(writer_run_id='x'),
                       dict(writer_package_sha256='c' * 64), dict(rules={}), dict(rules='x')):
            with self.subTest(fields=fields), self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_binding'):
                self.publish(self.revision(**fields))
                self.inputs()
        loose = b'{"schema_version": 1, "revision": 1}'
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_binding'):
            self.publish(self.revision(raw=loose))
            self.inputs()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_binding'):
            self.publish(self.revision(raw=b'[1]'))
            self.inputs()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_unreadable'):
            self.publish(self.revision(raw=b'{"a":'))
            self.inputs()
        with self.assertRaisesRegex(Blocked, 'account_duplicate_key'):
            self.publish(self.revision(raw=b'{"a":1,"a":2}'))
            self.inputs()

    def test_revision_files_are_owner_protected_and_bounded(self):
        pin = self.revision()
        self.publish(pin)
        path = self.root / 'rule-revisions' / (pin + '.json')
        path.chmod(0o646)
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.inputs()
        path.chmod(0o644)
        os.link(path, self.root / 'second-name')
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.inputs()
        (self.root / 'second-name').unlink()
        big = encoded(dict(schema_version=1, revision=1, writer_run_id=RUN, writer_package_sha256=PACKAGE,
                           staged_at=stamp(NOW), rules=[], pad='x' * 4_000_000)).encode()
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            self.publish(self.revision(raw=big))
            self.inputs()

    def test_staging_time_and_the_eligible_window(self):
        rules = [dict(name='at-start', source_at=stamp(NOW), expires_at=stamp(NOW + timedelta(seconds=1))),
                 dict(name='expired', source_at=stamp(NOW - timedelta(hours=1)), expires_at=stamp(NOW)),
                 dict(name='future', source_at=stamp(NOW + timedelta(microseconds=1)),
                      expires_at=stamp(NOW + timedelta(hours=1))),
                 dict(name='current', source_at='2026-11-06T17:00:00+09:00',
                      expires_at='2026-11-06T18:00:10.000001+09:00')]
        self.publish(self.revision(rules=rules, staged_at=stamp(NOW)))
        revision, eligible = self.inputs()
        self.assertEqual([r['name'] for r in eligible], ['at-start', 'current'])
        self.assertEqual(revision['rules'], rules)
        self.reset_cursor()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_future'):
            self.publish(self.revision(staged_at=stamp(NOW + timedelta(microseconds=1))))
            self.inputs()
        for broken in (dict(staged_at='later'), dict(rules=[dict(source_at=stamp(NOW))]),
                       dict(rules=[dict(expires_at=stamp(NOW))]), dict(rules=['x'])):
            with self.subTest(broken=broken), self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_unreadable'):
                self.reset_cursor()
                self.publish(self.revision(**broken))
                self.inputs()
        self.reset_cursor()
        with self.assertRaisesRegex(Blocked, 'timezone_required'):
            self.publish(self.revision(staged_at='2026-11-06T09:00:00'))
            self.inputs()


class Cursor(Base):
    def test_first_read_records_the_cursor_and_repeats_leave_it(self):
        pin = self.revision(number=4)
        self.publish(pin)
        self.inputs()
        self.assertEqual(self.cursor(), [(RUN, 4, pin)])
        self.inputs()
        self.assertEqual(self.cursor(), [(RUN, 4, pin)])

    def test_advance_follows_every_previous_pin_back_to_the_cursor(self):
        first = self.revision(number=1)
        self.publish(first)
        self.inputs()
        second = self.revision(number=2, previous=first)
        third = self.revision(number=3, previous=second)
        self.publish(third)
        self.inputs()
        self.assertEqual(self.cursor(), [(RUN, 3, third)])

    def test_regression_gap_and_fork_are_refused(self):
        first = self.revision(number=2)
        self.publish(first)
        self.inputs()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_regressed'):
            self.publish(self.revision(number=1))
            self.inputs()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_conflict'):
            self.publish(self.revision(number=2, rules=[], staged_at=stamp(NOW)))
            self.inputs()
        other = self.revision(number=2, staged_at=stamp(NOW - timedelta(seconds=1)))
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_conflict'):
            self.publish(self.revision(number=3, previous=other))
            self.inputs()
        skipped = self.revision(number=1)
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_gap_changed'):
            self.publish(self.revision(number=4, previous=self.revision(number=3, previous=skipped)))
            self.inputs()
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_revision_missing'):
            self.publish(self.revision(number=3))
            self.inputs()
        self.assertEqual(self.cursor(), [(RUN, 2, first)])

    def test_cursor_is_per_run(self):
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE live_rule_cursor (run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, '
                      'revision_sha256 TEXT NOT NULL)')
            c.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)', ('live-' + 'f' * 32, 9, 'e' * 64))
        pin = self.revision(number=1)
        self.publish(pin)
        self.inputs()
        self.assertEqual(self.cursor(), [(RUN, 1, pin), ('live-' + 'f' * 32, 9, 'e' * 64)])


class Members(Base):
    def blob(self, raw):
        pin = sha(raw)
        self.write(self.root / 'rule-sources' / (pin + '.blob'), raw)
        return pin

    def source(self, **pins):
        value = dict(strategy_sha256=self.blob(b'class S: pass\n'), params_sha256=self.blob(b'{}'),
                     config_fragment_sha256=self.blob(b'{"a":1}'))
        value.update(pins)
        return value

    def test_members_are_read_by_pin_in_order(self):
        sources = [self.source(), self.source(params_sha256=self.blob(b'{"p":2}'))]
        members = self.permit.verified_rule_members(sources)
        self.assertEqual(next(members), (sources[0], {'strategy.py': b'class S: pass\n', 'params.json': b'{}',
                                                      'config_fragment.json': b'{"a":1}'}))
        self.assertEqual(next(members)[1]['params.json'], b'{"p":2}')
        self.assertEqual(list(members), [])
        edge = b'x' * RULE_SOURCE_BYTES
        self.assertEqual(next(self.permit.verified_rule_members([self.source(strategy_sha256=self.blob(edge))]))[1][
            'strategy.py'], edge)

    def test_pins_files_and_content_must_match(self):
        good = self.source()
        for field in ('strategy_sha256', 'params_sha256', 'config_fragment_sha256'):
            for bad in (None, good[field].upper(), good[field][:-1], 1):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(Blocked, 'live_rule_worker_source_pin'):
                    list(self.permit.verified_rule_members([dict(good, **{field: bad})]))
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_source_unreadable'):
            list(self.permit.verified_rule_members([dict(good, params_sha256='9' * 64)]))
        self.write(self.root / 'rule-sources' / (good['params_sha256'] + '.blob'), b'{ }')
        with self.assertRaisesRegex(Blocked, 'live_rule_worker_source_changed'):
            list(self.permit.verified_rule_members([good]))
        big = b'x' * (RULE_SOURCE_BYTES + 1)
        with self.assertRaisesRegex(Blocked, 'account_protected_file'):
            list(self.permit.verified_rule_members([self.source(strategy_sha256=self.blob(big))]))

    def test_payloads_read_the_eligible_members_of_the_current_revision(self):
        source = dict(self.source(), source_at=stamp(NOW), expires_at=stamp(NOW + timedelta(hours=1)))
        later = dict(self.source(), source_at=stamp(NOW + timedelta(hours=1)), expires_at=stamp(NOW + timedelta(hours=2)))
        self.publish(self.revision(rules=[source, later]))
        connection = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(connection.close)
        connection.execute('BEGIN')
        revision, members = self.permit.live_rule_payloads(connection)
        self.assertEqual(revision['rules'], [source, later])
        self.assertEqual([m[0] for m in members], [source])


if __name__ == '__main__':
    unittest.main()
