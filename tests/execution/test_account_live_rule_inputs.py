"""The Worker reads the Root-published live rule revision it may trade on.

Only a LIVE Worker inside a transaction on its own database may read. The
entry control pins one revision by content hash; the revision file must
hash to that pin both as bytes and as canonical JSON, be schema 1 of this
run and package, and carry a positive integer revision and a rule list.
A per-run cursor stored in the same transaction remembers the last
revision used: a later read may only move forward along the chain of
previous-revision hashes, one step at a time, ending at the remembered
pin. A revision staged in the future is refused; a rule is eligible from
its source time up to, not including, its expiry, judged at the second
reading of the clock. Members are read by content hash and checked.
Synthetic values only; no exchange, key or order.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded, stamp

NOW = datetime(2026, 12, 1, 0, 0, 30, tzinfo=timezone.utc)
PACKAGE = 'c' * 64
CONTROL = Path('/state/control/entry_gate.json')
REVISIONS = CONTROL.parent / 'rule-revisions'
SOURCES = CONTROL.parent / 'rule-sources'
BINDING = 'live_rule_worker_revision_binding'
UNREADABLE = 'live_rule_worker_revision_unreadable'


def raw_of(value):
    return encoded(value).encode()


def pin_of(raw):
    return hashlib.sha256(raw).hexdigest()


class LiveRuleInputs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'worker.sqlite'
        worker = WorkerPermit.__new__(WorkerPermit)
        worker.environment = 'LIVE'
        worker.binding = dict(run_id='R1', package_sha256=PACKAGE)
        worker.db = self.db
        worker.guard = type('Guard', (), dict(control=str(CONTROL)))()
        worker.owner = 7
        self.times = []
        worker.clock = self.clock
        self.worker = worker
        self.files = {}
        self.control = {}
        self.checks = []
        for name, side in (('read_fixed', self.read_control), ('read_fixed_bytes', self.read_bytes),
                           ('check_entry_control', self.check_control)):
            patcher = patch.object(client, name, side_effect=side)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.connection = self.open()

    def open(self, path=None):
        connection = sqlite3.connect(str(path or self.db), isolation_level=None)
        self.addCleanup(connection.close)
        connection.execute('BEGIN')
        return connection

    def clock(self):
        return self.times.pop(0) if self.times else NOW

    def read_control(self, path, owner, limit):
        self.assertEqual((path, owner, limit), (CONTROL, 7, 50_000))
        if isinstance(self.control, BaseException):
            raise self.control
        return dict(self.control)

    def read_bytes(self, path, owner, limit):
        self.assertEqual(owner, 7)
        self.reads.append((path, limit))
        value = self.files[path]
        if isinstance(value, BaseException):
            raise value
        return value

    def check_control(self, binding, control, *, now):
        self.assertIs(binding, self.worker.binding)
        self.checks.append(now)
        if self.refuse_check and len(self.checks) == self.refuse_check:
            raise Blocked('entry_closed')

    reads = None
    refuse_check = 0

    def rule(self, name, start=-60, end=60):
        return dict(name=name, source_at=stamp(NOW + timedelta(seconds=start)),
                    expires_at=stamp(NOW + timedelta(seconds=end)))

    def revision(self, number=1, previous=None, rules=None, **change):
        value = dict(schema_version=1, revision=number, writer_run_id='R1', writer_package_sha256=PACKAGE,
                     staged_at=stamp(NOW - timedelta(seconds=5)),
                     rules=[self.rule('a')] if rules is None else rules)
        if previous is not None:
            value['previous_revision_sha256'] = previous
        value.update(change)
        return value

    def publish(self, value, raw=None):
        raw = raw_of(value) if raw is None else raw
        pin = pin_of(raw)
        self.files[REVISIONS / (pin + '.json')] = raw
        return pin

    def pin(self, pin):
        self.control = dict(live_rule_revision_sha256=pin)
        return pin

    def read(self, connection=None):
        self.reads = []
        self.checks = []
        return self.worker.live_rule_inputs(connection or self.connection)

    def refused(self, why, connection=None):
        with self.assertRaises(Blocked) as caught:
            self.read(connection)
        self.assertEqual(str(caught.exception), why)

    def cursor(self, connection=None, run='R1'):
        return (connection or self.connection).execute(
            'SELECT revision,revision_sha256 FROM main.live_rule_cursor WHERE run_id=?', (run,)).fetchone()

    def test_only_a_live_worker_in_a_transaction_on_its_own_database_reads(self):
        self.pin(self.publish(self.revision()))
        self.worker.environment = 'TEST'
        self.refused('live_rule_worker_transaction_required')
        self.worker.environment = 'LIVE'
        idle = sqlite3.connect(str(self.db), isolation_level=None)
        self.addCleanup(idle.close)
        self.refused('live_rule_worker_transaction_required', idle)
        other = self.open(self.db.with_name('other.sqlite'))
        self.refused('live_rule_worker_original_db_required', other)
        memory = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(memory.close)
        memory.execute('BEGIN')
        self.refused('live_rule_worker_original_db_required', memory)
        self.assertEqual(self.read_fixed.call_count, 0)
        revision, eligible = self.read()
        self.assertEqual(revision['revision'], 1)

    def test_the_pinned_revision_is_read_by_hash_and_its_eligible_rules_returned(self):
        rules = [self.rule('starts_now', start=0), self.rule('ends_now', start=-60, end=0),
                 self.rule('later', start=1), self.rule('open', start=-60, end=1)]
        value = self.revision(rules=rules)
        pin = self.pin(self.publish(value))
        revision, eligible = self.read()
        self.assertEqual(revision, value)
        self.assertEqual([rule['name'] for rule in eligible], ['starts_now', 'open'])
        self.assertEqual(self.reads, [(REVISIONS / (pin + '.json'), 4_000_000)])
        self.assertEqual(self.checks, [NOW, NOW])
        self.assertEqual(self.cursor(), (1, pin))
        self.assertIsNone(self.cursor(run='R2'))

    def test_eligibility_and_staging_use_the_second_clock_reading(self):
        later = NOW + timedelta(seconds=30)
        rules = [self.rule('expired_meanwhile', end=10), self.rule('begun_meanwhile', start=20, end=90)]
        self.pin(self.publish(self.revision(rules=rules, staged_at=stamp(NOW + timedelta(seconds=25)))))
        self.times = [NOW, later]
        revision, eligible = self.read()
        self.assertEqual(self.checks, [NOW, later])
        self.assertEqual([rule['name'] for rule in eligible], ['begun_meanwhile'])

    def test_a_revision_staged_after_now_is_refused(self):
        self.pin(self.publish(self.revision(staged_at=stamp(NOW + timedelta(seconds=1)))))
        self.refused('live_rule_worker_revision_future')
        self.assertIsNone(self.cursor())
        self.pin(self.publish(self.revision(staged_at=stamp(NOW))))
        self.read()

    def test_a_closed_entry_control_stops_the_read(self):
        self.pin(self.publish(self.revision()))
        for refuse in (1, 2):
            with self.subTest(check=refuse):
                self.refuse_check = refuse
                self.refused('entry_closed')
                self.assertEqual(len(self.checks), refuse)
        self.assertIsNone(self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name='live_rule_cursor'").fetchone() and self.cursor())

    def test_the_control_must_pin_a_lowercase_sha256(self):
        good = self.publish(self.revision())
        for control in ({}, dict(live_rule_revision_sha256=None), dict(live_rule_revision_sha256=good.upper()),
                        dict(live_rule_revision_sha256=good[:-1]), dict(live_rule_revision_sha256=good + '0'),
                        dict(live_rule_revision_sha256=good + '\n')):
            with self.subTest(control=control):
                self.control = control
                self.refused('live_rule_worker_revision_missing')
                self.assertEqual(self.reads, [])

    def test_an_unreadable_control_or_revision_is_one_refusal(self):
        pin = self.pin(self.publish(self.revision()))
        for error in (OSError('gone'), ValueError('bad'), KeyError('k'), TypeError('t')):
            with self.subTest(control=error):
                self.control = error
                self.refused(UNREADABLE)
        self.control = Blocked('account_protected_file')
        self.refused('account_protected_file')
        self.pin(pin)
        for error in (OSError('gone'), FileNotFoundError('gone')):
            with self.subTest(revision=error):
                self.files[REVISIONS / (pin + '.json')] = error
                self.refused(UNREADABLE)
        self.files[REVISIONS / (pin + '.json')] = Blocked('account_file_bound')
        self.refused('account_file_bound')
        self.pin(self.publish(None, raw=b'{"schema_version":'))
        self.refused(UNREADABLE)
        self.pin(self.publish(None, raw=b'{"a":1,"a":1}'))
        self.refused('account_duplicate_key')
        self.pin(self.publish(None, raw=b'{"a":NaN}'))
        self.refused('account_nonfinite')

    def test_the_revision_must_bind_this_run_package_and_pin(self):
        cases = dict(schema_two=self.revision(schema_version=2), schema_bool=self.revision(schema_version=True),
                     schema_text=self.revision(schema_version='1'), revision_zero=self.revision(number=0),
                     revision_negative=self.revision(number=-1), revision_bool=self.revision(number=True),
                     revision_float=self.revision(number=1.0), other_run=self.revision(writer_run_id='R2'),
                     other_package=self.revision(writer_package_sha256='d' * 64),
                     rules_dict=self.revision(rules={}), rules_tuple_text=self.revision(rules='[]'))
        no_run = self.revision()
        del no_run['writer_run_id']
        no_rules = self.revision()
        del no_rules['rules']
        cases.update(no_run=no_run, no_rules=no_rules)
        for name, value in cases.items():
            with self.subTest(name):
                self.pin(self.publish(value))
                self.refused(BINDING)
                self.assertIsNone(self.cursor()) if self.connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='live_rule_cursor'").fetchone() else None
        for raw in (b'[1]', b'"text"', b'1'):
            with self.subTest(raw=raw):
                self.pin(self.publish(None, raw=raw))
                self.refused(BINDING)

    def test_bytes_and_canonical_json_must_both_hash_to_the_pin(self):
        value = self.revision()
        pin = self.pin(self.publish(value))
        self.files[REVISIONS / (pin + '.json')] = raw_of(self.revision(number=2))
        self.refused(BINDING)
        spaced = encoded(value).replace(',', ', ').encode()
        self.pin(self.publish(value, raw=spaced))
        self.refused(BINDING)
        self.pin(pin)
        self.files[REVISIONS / (pin + '.json')] = spaced
        self.refused(BINDING)
        self.pin(self.publish(value))
        self.assertEqual(self.read()[0], value)

    def test_a_missing_field_in_the_revision_or_a_rule_is_unreadable(self):
        no_stage = self.revision()
        del no_stage['staged_at']
        no_expiry = self.revision(rules=[dict(name='x', source_at=stamp(NOW))])
        bad_time = self.revision(rules=[dict(name='x', source_at='soon', expires_at=stamp(NOW))])
        text_rule = self.revision(rules=['rule'])
        for value in (no_stage, no_expiry, bad_time, text_rule, self.revision(staged_at='later')):
            with self.subTest(value=value):
                self.pin(self.publish(value))
                self.refused(UNREADABLE)

    def test_the_same_revision_is_read_again_without_moving_the_cursor(self):
        pin = self.pin(self.publish(self.revision()))
        self.read()
        self.connection.execute('COMMIT')
        self.connection.execute('BEGIN')
        before = self.connection.total_changes
        self.read()
        self.assertEqual(self.cursor(), (1, pin))
        self.assertEqual(self.connection.total_changes, before)
        self.assertEqual(self.reads, [(REVISIONS / (pin + '.json'), 4_000_000)])

    def test_a_later_revision_must_chain_back_to_the_remembered_pin(self):
        first = self.pin(self.publish(self.revision()))
        self.read()
        second = self.publish(self.revision(2, first))
        third = self.pin(self.publish(self.revision(3, second)))
        revision, _ = self.read()
        self.assertEqual(revision['revision'], 3)
        self.assertEqual(self.cursor(), (3, third))
        self.assertEqual(self.reads, [(REVISIONS / (third + '.json'), 4_000_000),
                                      (REVISIONS / (second + '.json'), 4_000_000),
                                      (REVISIONS / (first + '.json'), 4_000_000)])
        self.assertEqual(self.cursor(run='R2'), None)

    def test_one_step_forward_updates_the_cursor(self):
        first = self.pin(self.publish(self.revision()))
        self.read()
        second = self.pin(self.publish(self.revision(2, first)))
        self.read()
        self.assertEqual(self.cursor(), (2, second))
        self.assertEqual(self.connection.execute('SELECT count(*) FROM main.live_rule_cursor').fetchone(), (1,))

    def test_a_regressed_gapped_or_forked_chain_is_refused(self):
        first = self.publish(self.revision())
        second = self.publish(self.revision(2, first))
        self.pin(second)
        self.read()
        self.pin(first)
        self.refused('live_rule_worker_revision_regressed')
        fork = self.publish(self.revision(2, first, rules=[]))
        self.pin(fork)
        self.refused('live_rule_worker_revision_conflict')
        jump = self.pin(self.publish(self.revision(4, second)))
        self.refused('live_rule_worker_revision_gap_changed')
        other_first = self.publish(self.revision(rules=[self.rule('b')]))
        other_second = self.publish(self.revision(2, other_first))
        self.pin(self.publish(self.revision(3, other_second)))
        self.refused('live_rule_worker_revision_conflict')
        self.pin(self.publish(self.revision(3)))
        self.refused('live_rule_worker_revision_missing')
        self.pin(self.publish(self.revision(3, 'e' * 64)))
        self.files[REVISIONS / ('e' * 64 + '.json')] = FileNotFoundError('gone')
        self.refused(UNREADABLE)
        self.assertEqual(self.cursor(), (2, second))
        self.assertTrue(jump)

    def test_another_run_keeps_its_own_cursor(self):
        first = self.pin(self.publish(self.revision()))
        self.read()
        self.worker.binding = dict(run_id='R2', package_sha256=PACKAGE)
        other = self.pin(self.publish(self.revision(5, writer_run_id='R2')))
        self.read()
        self.assertEqual(self.cursor(), (1, first))
        self.assertEqual(self.cursor(run='R2'), (5, other))


class RuleMembers(unittest.TestCase):
    NAMES = (('strategy.py', 'strategy_sha256'), ('params.json', 'params_sha256'),
             ('config_fragment.json', 'config_fragment_sha256'))

    def setUp(self):
        worker = WorkerPermit.__new__(WorkerPermit)
        worker.guard = type('Guard', (), dict(control=str(CONTROL)))()
        worker.owner = 7
        self.worker = worker
        self.files = {}
        self.reads = []
        patcher = patch.object(client, 'read_fixed_bytes', side_effect=self.read_bytes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read_bytes(self, path, owner, limit):
        self.reads.append((path, owner, limit))
        value = self.files[path]
        if isinstance(value, BaseException):
            raise value
        return value

    def source(self, tag):
        source = dict(name=tag)
        for name, field in self.NAMES:
            raw = (tag + ':' + name).encode()
            pin = pin_of(raw)
            self.files[SOURCES / (pin + '.blob')] = raw
            source[field] = pin
        return source

    def members(self, *sources):
        return list(self.worker.verified_rule_members(list(sources)))

    def refused(self, why, *sources):
        with self.assertRaises(Blocked) as caught:
            self.members(*sources)
        self.assertEqual(str(caught.exception), why)

    def test_each_member_is_read_by_its_own_hash(self):
        a, b = self.source('a'), self.source('b')
        result = self.members(a, b)
        self.assertEqual([source for source, _ in result], [a, b])
        self.assertEqual(result[1][1], {'strategy.py': b'b:strategy.py', 'params.json': b'b:params.json',
                                        'config_fragment.json': b'b:config_fragment.json'})
        self.assertEqual(list(result[0][1]), ['strategy.py', 'params.json', 'config_fragment.json'])
        self.assertEqual(self.reads[:3], [(SOURCES / (a[field] + '.blob'), 7, client.RULE_SOURCE_BYTES)
                                          for _, field in self.NAMES])
        self.assertEqual(client.RULE_SOURCE_BYTES, 1_000_000)
        self.assertEqual(self.members(), [])

    def test_members_are_read_only_as_they_are_consumed(self):
        bad = self.source('bad')
        bad['params_sha256'] = None
        stream = self.worker.verified_rule_members([self.source('a'), bad])
        self.assertEqual(self.reads, [])
        source, files = next(stream)
        self.assertEqual(source['name'], 'a')
        self.assertEqual(len(self.reads), 3)
        with self.assertRaises(Blocked):
            next(stream)

    def test_a_missing_malformed_or_changed_member_is_refused(self):
        for field in ('strategy_sha256', 'params_sha256', 'config_fragment_sha256'):
            for value in (None, 'A' * 64, 'a' * 63, 'a' * 65, 7):
                with self.subTest(field=field, value=value):
                    source = self.source('x')
                    source[field] = value
                    self.refused('live_rule_worker_source_pin', source)
            with self.subTest(field=field, missing=True):
                source = self.source('x')
                del source[field]
                self.refused('live_rule_worker_source_pin', source)
            with self.subTest(field=field, changed=True):
                source = self.source('x')
                self.files[SOURCES / (source[field] + '.blob')] = b'changed'
                self.refused('live_rule_worker_source_changed', source)
            for error in (OSError('gone'), ValueError('v'), KeyError('k'), TypeError('t')):
                with self.subTest(field=field, error=error):
                    source = self.source('x')
                    self.files[SOURCES / (source[field] + '.blob')] = error
                    self.refused('live_rule_worker_source_unreadable', source)
            with self.subTest(field=field, blocked=True):
                source = self.source('x')
                self.files[SOURCES / (source[field] + '.blob')] = Blocked('account_file_bound')
                self.refused('account_file_bound', source)

    def test_payloads_read_the_inputs_then_their_members(self):
        a = self.source('a')
        revision = dict(revision=1)
        with patch.object(WorkerPermit, 'live_rule_inputs', return_value=(revision, [a])) as inputs:
            result = self.worker.live_rule_payloads('connection')
        inputs.assert_called_once_with('connection')
        self.assertIs(result[0], revision)
        self.assertEqual(result[1], [(a, {'strategy.py': b'a:strategy.py', 'params.json': b'a:params.json',
                                          'config_fragment.json': b'a:config_fragment.json'})])


if __name__ == '__main__':
    unittest.main()
