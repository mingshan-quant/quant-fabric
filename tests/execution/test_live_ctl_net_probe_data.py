"""qf-live net_probe_data: identity, the original live writer, its signed rule revision, the entry gate on both
sides of the data check, and the observation lifetime."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor import live_ctl as L
from executor.account_gate_v1 import encoded, stamp
from producer.contract_v1 import canonical, sha256

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
RUN = 'live-' + 'a' * 32
PACKAGE = 'b' * 64
SOURCE = 'c' * 40
DIGEST = 'd' * 64
PLAN = 'e' * 64
SCOPE = encoded(['LIVE', 'binance', 'net-fixture'])
REQUIRED = {'producer/contract_v1.py', 'producer/cost_quote_window_v2.py',
            'executor/intake_v1.py', 'executor/native_prepare_profile.py'}


class NetProbeData(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.c = L.Controller(self.tmp / 'root', clock=self.tick, run=None, reader_factory=object)
        self.times = []
        self.config = canonical(dict(timeframe='4h', tradable_balance_ratio=99))
        self.writer = dict(run_id=RUN, package_sha256=PACKAGE, config_sha256=sha256(self.config),
                           account_gate_scope=dict(source_commit=SOURCE, environment='LIVE', exchange='binance',
                                                   account_id='net-fixture'))
        self.selected = dict(enabled=True, manage_existing=True, phase='ON', run_id=RUN,
                             package_sha256=PACKAGE, source_commit=SOURCE)
        self.states = []
        self.runtime = dict(selected_package_sha256=PACKAGE,
                            preflight=dict(schema='native_current_LIVE_runtime_v1', package_sha256=PACKAGE, run_id=RUN))
        self.runtimes = []
        self.db = self.tmp / 'consumer.sqlite'
        self.directory = self.tmp / 'packages'
        self.base = self.directory / PACKAGE
        self.control = self.base / 'control/entry_gate.json'
        with closing_connect(self.db) as c:
            c.executescript('''CREATE TABLE runs (digest, run_id, status, started, record);
                CREATE TABLE live_rule_publications (scope, run_id, revision, revision_sha256);
                CREATE TABLE live_rule_revisions (scope, revision, revision_sha256, body);''')
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (PACKAGE, RUN, 'RUNNING', 'x', json.dumps(self.writer)))
        self.blobs = {self.base / 'input/config.json': self.config}
        self.pin = self.publish(3, dict(writer_run_id=RUN, writer_package_sha256=PACKAGE, revision=3, rules=[]))
        self.gate = dict(run_id=RUN, package_sha256=PACKAGE, observed_at=stamp(NOW),
                         valid_until=stamp(NOW + timedelta(seconds=60)), reconciliation='PASS',
                         live_rule_execution='SIGNED_NET_TARGET_V1', live_rule_revision_sha256=self.pin)
        self.gates = []
        self.data = dict(kind='fixture', package_valid_until=stamp(NOW + timedelta(days=1)))
        self.reads, self.byte_reads, self.events = [], [], []
        self.consumer = SimpleNamespace(directory=self.directory, connect=self.connect,
                                        _authoritative=Mock(side_effect=lambda record: self.writer),
                                        verify_net_probe_data=Mock(side_effect=self.verify))
        self.active = Mock(return_value=True)
        self.entry = Mock(return_value=None)

        @contextmanager
        def publisher(source, kind, required):
            self.events.append(('publisher', source, kind, frozenset(required)))
            try:
                yield self.consumer, None
            finally:
                self.events.append(('publisher_closed',))

        def read_fixed(path, owner, limit):
            self.reads.append((path, owner, limit))
            if path == self.control:
                return dict(self.gates.pop(0) if self.gates else self.gate)
            if path == self.c.cfg / 'native_live_runtime.json':
                return json.loads(json.dumps(self.runtimes.pop(0) if self.runtimes else self.runtime))
            raise AssertionError(path)

        def read_bytes(path, owner, limit):
            self.byte_reads.append((path, owner, limit))
            return self.blobs[path]

        def state():
            return dict(self.states.pop(0) if self.states else self.selected)
        for target, value in ((patch.object(self.c, 'holdout_custody_ready',
                                            side_effect=lambda d: self.events.append(('custody', d))), None),
                              (patch.object(self.c, '_admission_publisher', publisher), None),
                              (patch.object(self.c, 'state', side_effect=state), None),
                              (patch.object(self.c, 'lock', side_effect=AssertionError('no transition lock')), None),
                              (patch.object(L, 'read_fixed', read_fixed), None),
                              (patch('executor.account_native_client.read_fixed_bytes', read_bytes), None),
                              (patch('executor.account_native_client.net_activation_enabled', self.active), None),
                              (patch('executor.account_native_client.check_entry_control', self.entry), None)):
            target.start()
            self.addCleanup(target.stop)

    def tick(self):
        return self.times.pop(0) if self.times else NOW

    def connect(self):
        connection = sqlite3.connect(self.db)
        self.addCleanup(connection.close)
        return connection

    def verify(self, *args, **kwargs):
        self.events.append(('verify',))
        return self.data

    def publish(self, revision, rule, *, scope=SCOPE, run=RUN, body=None, blob=None, pin=None):
        raw = canonical(rule)
        pin = pin or sha256(raw)
        with closing_connect(self.db) as c:
            c.execute('INSERT INTO live_rule_publications VALUES(?,?,?,?)', (scope, run, revision, pin))
            if body is not False:
                c.execute('INSERT INTO live_rule_revisions VALUES(?,?,?,?)',
                          (scope, revision, pin, raw.decode() if body is None else body))
        self.blobs[self.base / 'control/rule-revisions' / (pin + '.json')] = raw if blob is None else blob
        return pin

    def probe(self, pin=None, **identity):
        args = dict(source=SOURCE, digest=DIGEST, plan_sha256=PLAN, expected_run=RUN,
                    expected_revision=pin or self.pin)
        args.update(identity)
        return self.c.net_probe_data(**args)

    def refused(self, reason, pin=None, **identity):
        with self.assertRaises(ValueError) as caught:
            self.probe(pin, **identity)
        self.assertEqual(str(caught.exception), 'qf_live_' + reason)

    def expected(self, gate, at, until):
        observation = dict(schema='qf.live.net-probe-observation.v2', state='NET_PROBE_DATA_VERIFIED',
                           data_sha256=sha256(canonical(self.data)), data=self.data, checked_at=stamp(at),
                           observation_valid_until=stamp(until), gate_sha256=sha256(encoded(gate).encode()))
        return dict(observation, observation_sha256=sha256(canonical(observation)))

    def test_a_current_writer_with_its_signed_revision_yields_a_bound_observation(self):
        later, last = NOW + timedelta(seconds=2), NOW + timedelta(seconds=4)
        self.times = [NOW, later, last]
        self.assertEqual(self.probe(), self.expected(self.gate, last, NOW + timedelta(seconds=20)))
        custody = self.c.root / '14_ledgers/research_live_consumer_v1/live_entry_receipts'
        self.assertEqual(self.events, [('custody', custody), ('publisher', SOURCE, 'probe', frozenset(REQUIRED)),
                                       ('verify',), ('publisher_closed',)])
        self.consumer.verify_net_probe_data.assert_called_once_with(DIGEST, PLAN, self.writer, self.pin,
                                                                    timeframe='4h', now=later)
        self.consumer._authoritative.assert_called_once_with(self.writer)
        self.assertEqual(self.entry.call_args_list, [((self.writer, self.gate), dict(now=NOW)),
                                                     ((self.writer, self.gate), dict(now=last))])
        self.assertEqual(self.active.call_args_list, [((self.control, 0, self.writer),)] * 2)
        runtime = self.c.cfg / 'native_live_runtime.json'
        self.assertEqual(self.reads, [(runtime, 0, 50000), (self.control, 0, 50000), (runtime, 0, 50000),
                                      (self.control, 0, 50000), (runtime, 0, 50000)])
        revision = self.base / 'control/rule-revisions' / (self.pin + '.json')
        self.assertEqual(self.byte_reads, [(revision, 0, 4_000_000), (self.base / 'input/config.json', 0, 50000),
                                           (revision, 0, 4_000_000)])

    def test_every_identity_must_be_exact_before_custody_is_checked(self):
        for field, value in (('source', 'c' * 39), ('source', 'c' * 41), ('source', 'C' * 40),
                             ('digest', 'd' * 63), ('digest', 'D' * 64), ('plan_sha256', 'e' * 65),
                             ('plan_sha256', 'g' * 64), ('expected_revision', 'f' * 63),
                             ('expected_revision', 'F' * 64), ('expected_run', 'live-' + 'a' * 31),
                             ('expected_run', 'live-' + 'A' * 32), ('expected_run', 'paper-' + 'a' * 32),
                             ('expected_run', 'live-' + 'a' * 33)):
            with self.subTest(field=field, value=value):
                self.events.clear()
                identity = {field: value}
                pin = identity.pop('expected_revision', None)
                self.refused('net_probe_identity', pin, **identity)
                self.assertEqual(self.events, [])

    def test_the_selection_must_be_the_enabled_running_original_writer(self):
        for change in (dict(enabled=False), dict(enabled=1), dict(manage_existing=False), dict(manage_existing=1),
                       dict(phase='WAIT_TEST_FLAT'), dict(run_id='live-' + 'f' * 32), dict(package_sha256='B' * 64),
                       dict(package_sha256='b' * 63)):
            with self.subTest(change=change):
                self.states = [dict(self.selected, **change)]
                self.events.clear()
                self.refused('rule_original_live_writer_required')
                self.assertNotIn(('verify',), self.events)
                self.assertIn(('publisher_closed',), self.events)

    def test_the_runtime_must_be_the_ordinary_live_runtime_of_that_writer(self):
        for change in (dict(selected_package_sha256='f' * 64),
                       dict(preflight=dict(self.runtime['preflight'], schema='native_live_maintenance_ft11_v1')),
                       dict(preflight=dict(self.runtime['preflight'], package_sha256='f' * 64)),
                       dict(preflight=dict(self.runtime['preflight'], run_id='live-' + 'f' * 32))):
            with self.subTest(change=change):
                self.runtimes = [dict(self.runtime, **change)]
                self.refused('rule_original_ordinary_runtime_required')
        self.consumer.verify_net_probe_data.assert_not_called()

    def rows(self, *rows):
        with closing_connect(self.db) as c:
            c.execute('DELETE FROM runs')
            c.executemany('INSERT INTO runs VALUES(?,?,?,?,?)', rows)

    def test_exactly_one_active_run_must_be_the_running_writer(self):
        record = json.dumps(self.writer)
        writer = (PACKAGE, RUN, 'RUNNING', 'x', record)
        for rows in ([], [(PACKAGE, RUN, 'STARTING', 'x', record)], [('f' * 64, RUN, 'RUNNING', 'x', record)],
                     [(PACKAGE, 'live-' + 'f' * 32, 'RUNNING', 'x', record)],
                     [writer, ('f' * 64, RUN, 'STARTING', 'x', record)], [writer, writer]):
            with self.subTest(rows=rows):
                self.rows(*rows)
                self.refused('rule_original_live_writer_required')
        self.consumer.verify_net_probe_data.assert_not_called()
        self.rows(writer, ('f' * 64, RUN, 'STOPPED', 'x', record), ('f' * 64, RUN, 'FAILED', 'x', record))
        self.assertEqual(self.probe()['state'], 'NET_PROBE_DATA_VERIFIED')

    def test_the_writer_record_must_still_bind_the_selected_source(self):
        self.writer = dict(self.writer, account_gate_scope=dict(self.writer['account_gate_scope'],
                                                                source_commit='9' * 40))
        self.refused('rule_original_source_changed')
        self.consumer.verify_net_probe_data.assert_not_called()

    def test_the_newest_publication_for_this_scope_and_run_must_be_the_expected_revision(self):
        rule = dict(writer_run_id=RUN, writer_package_sha256=PACKAGE, revision=4, rules=[])
        newer = self.publish(4, rule)
        self.refused('net_probe_original_rule_revision_required')
        self.gate = dict(self.gate, live_rule_revision_sha256=newer)
        self.assertEqual(self.probe(newer)['state'], 'NET_PROBE_DATA_VERIFIED')
        self.publish(9, dict(rule, revision=9), scope=encoded(['LIVE', 'binance', 'other']))
        self.publish(8, dict(rule, revision=8), run='live-' + 'f' * 32)
        self.assertEqual(self.probe(newer)['state'], 'NET_PROBE_DATA_VERIFIED')
        missing_body = self.publish(10, dict(rule, revision=10), body=False)
        self.refused('net_probe_original_rule_revision_required', missing_body)
        with closing_connect(self.db) as c:
            c.execute('DELETE FROM live_rule_publications')
        self.refused('net_probe_original_rule_revision_required', newer)
        self.assertEqual(self.consumer.verify_net_probe_data.call_count, 2)

    def test_the_revision_file_must_match_the_ledger_and_bind_the_writer(self):
        rule = dict(writer_run_id=RUN, writer_package_sha256=PACKAGE, revision=4, rules=[])
        cases = (dict(rule=rule, blob=canonical(dict(rule, rules=[1]))),
                 dict(rule=rule, body=canonical(dict(rule, rules=[2])).decode()),
                 dict(rule=rule, pin='9' * 64, blob=None),
                 dict(rule=dict(rule, writer_run_id='live-' + 'f' * 32)),
                 dict(rule=dict(rule, writer_package_sha256='f' * 64)))
        for revision, case in enumerate(cases, start=4):
            with self.subTest(case=case):
                case = dict(case)
                pin = self.publish(revision, dict(case.pop('rule'), revision=revision), **case)
                self.refused('net_probe_original_rule_revision_changed', pin)
        self.consumer.verify_net_probe_data.assert_not_called()

    def test_the_writer_must_not_change_while_the_gate_is_observed(self):
        self.states = [self.selected, dict(self.selected, source_commit='9' * 40)]
        self.refused('net_probe_original_writer_changed')
        self.runtimes = [self.runtime, dict(self.runtime, extra=1)]
        self.refused('net_probe_original_writer_changed')

        def starting(record):
            with closing_connect(self.db) as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', ('f' * 64, RUN, 'STARTING', 'x', record))
            return self.writer
        self.consumer._authoritative.side_effect = lambda record: starting(json.dumps(record))
        self.refused('net_probe_original_writer_changed')
        self.consumer.verify_net_probe_data.assert_not_called()

    def test_the_gate_must_carry_the_signed_net_revision_without_maintenance_or_retirement(self):
        for change in (dict(reconciliation='FAIL'), dict(live_rule_execution='LEGACY'),
                       dict(live_rule_execution=None), dict(live_rule_revision_sha256='9' * 64),
                       dict(live_maintenance_sha256='9' * 64), dict(live_retirement=True),
                       dict(live_retirement_hold='held'), dict(live_retirement_error='error')):
            with self.subTest(change=change):
                self.gates = [dict(self.gate, **change)]
                self.refused('net_probe_original_rule_revision_required')
        self.active.return_value = False
        self.refused('net_probe_original_rule_revision_required')
        self.consumer.verify_net_probe_data.assert_not_called()
        self.active.return_value = True
        self.gates = [dict(self.gate, live_maintenance_sha256='', live_retirement=False, live_retirement_hold=None)]
        self.assertEqual(self.probe()['state'], 'NET_PROBE_DATA_VERIFIED')

    def test_a_stale_entry_control_stops_before_the_data_check(self):
        self.entry.side_effect = ValueError('stale')
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.probe()
        self.consumer.verify_net_probe_data.assert_not_called()

    def test_the_config_must_be_the_one_the_writer_was_started_with(self):
        self.blobs[self.base / 'input/config.json'] = canonical(dict(timeframe='5m'))
        self.refused('net_probe_original_config_changed')
        self.consumer.verify_net_probe_data.assert_not_called()

    def test_the_gate_is_observed_again_after_the_data_check(self):
        self.consumer.verify_net_probe_data.side_effect = lambda *a, **k: (
            self.gates.append(dict(self.gate, reconciliation='FAIL')), self.data)[1]
        self.refused('net_probe_original_rule_revision_required')
        self.assertEqual(self.entry.call_count, 2)
        moved = dict(self.gate, note='second \u00e9')
        self.consumer.verify_net_probe_data.side_effect = lambda *a, **k: (self.gates.append(moved), self.data)[1]
        self.assertEqual(self.probe(), self.expected(moved, NOW, NOW + timedelta(seconds=20)))

    def test_the_observation_lives_until_the_earliest_package_gate_or_twenty_second_limit(self):
        for data_until, gate_until, observed, until in (
                (NOW + timedelta(seconds=5), NOW + timedelta(seconds=60), NOW, NOW + timedelta(seconds=5)),
                (NOW + timedelta(days=1), NOW + timedelta(seconds=7), NOW, NOW + timedelta(seconds=7)),
                (NOW + timedelta(days=1), NOW + timedelta(seconds=60), NOW - timedelta(seconds=15),
                 NOW + timedelta(seconds=5)),
                (NOW + timedelta(microseconds=1), NOW + timedelta(seconds=60), NOW, NOW + timedelta(microseconds=1))):
            with self.subTest(until=until):
                self.data = dict(self.data, package_valid_until=stamp(data_until))
                self.gate = dict(self.gate, valid_until=stamp(gate_until), observed_at=stamp(observed))
                self.assertEqual(self.probe(), self.expected(self.gate, NOW, until))
        for data_until, gate_until, observed in ((NOW, NOW + timedelta(seconds=60), NOW),
                                                  (NOW + timedelta(days=1), NOW, NOW),
                                                  (NOW + timedelta(days=1), NOW + timedelta(seconds=60),
                                                   NOW - timedelta(seconds=20))):
            with self.subTest(expired=(data_until, gate_until, observed)):
                self.data = dict(self.data, package_valid_until=stamp(data_until))
                self.gate = dict(self.gate, valid_until=stamp(gate_until), observed_at=stamp(observed))
                self.refused('net_probe_observation_expired')


@contextmanager
def closing_connect(path):
    connection = sqlite3.connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


if __name__ == '__main__':
    unittest.main()
