"""qf-live status: the frozen window, local counts, heartbeat diagnostics, switch and maintenance reads."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from executor import live_ctl as L

NOW = datetime(2026, 12, 16, 3, 0, 0, tzinfo=timezone.utc)
PACKAGE = '1' * 64
RUN = 'live-' + 'a' * 32
REVISION = 'e' * 64
PIN = 'f' * 64


def z(moment):
    return moment.isoformat().replace('+00:00', 'Z')


class FrozenWindow(unittest.TestCase):
    def test_the_window_is_half_past_six_to_half_past_seven_tokyo(self):
        day = datetime(2026, 12, 15, tzinfo=timezone.utc)
        for hour, minute, second, inside in ((21, 30, 0, True), (22, 29, 59, True), (22, 30, 0, False), (21, 29, 59, False),
                                             (22, 0, 0, True), (6, 30, 0, False), (0, 0, 0, False)):
            moment = day.replace(hour=hour, minute=minute, second=second)
            with self.subTest(utc=moment.time()):
                self.assertIs(L.frozen_window(moment), inside)
        tokyo = timezone(timedelta(hours=9))
        self.assertTrue(L.frozen_window(datetime(2026, 12, 16, 6, 30, tzinfo=tokyo)))
        self.assertFalse(L.frozen_window(datetime(2026, 12, 16, 7, 30, tzinfo=tokyo)))


class Command(unittest.TestCase):
    def test_commands_run_with_a_fixed_environment_and_timeout(self):
        calls = []
        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            return type('R', (), {'returncode': 0, 'stdout': b'ok'})()
        with patch.object(L.subprocess, 'run', side_effect=run):
            self.assertEqual(L.command(['/usr/bin/systemctl', 'stop', 'x.service']).stdout, b'ok')
            L.command(['/usr/bin/systemctl', 'show', 'x.service'])
            L.command(['/usr/bin/systemctl'])
        self.assertEqual([kw['timeout'] for _, kw in calls], [120, 45, 45])
        self.assertEqual(calls[0][1]['env'], {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C.UTF-8'})
        self.assertEqual((calls[0][1]['stdout'], calls[0][1]['stderr']), (L.subprocess.PIPE, L.subprocess.PIPE))

    def test_a_failed_command_is_unknown(self):
        for code in (1, -9, 255):
            with patch.object(L.subprocess, 'run', return_value=type('R', (), {'returncode': code})()):
                with self.subTest(code=code), self.assertRaisesRegex(ValueError, '^qf_live_command_unknown_inspect$'):
                    L.command(['/usr/bin/true'])


class Counts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        (self.base / 'state').mkdir()
        self.db = self.base / 'state/trades.live.sqlite'

    def build(self, trades=(1, 0, 1), orders=(0, 1, 1, 1)):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY, is_open INTEGER)')
            c.execute('CREATE TABLE orders(id INTEGER PRIMARY KEY, ft_is_open INTEGER)')
            c.executemany('INSERT INTO trades(is_open) VALUES(?)', [(v,) for v in trades])
            c.executemany('INSERT INTO orders(ft_is_open) VALUES(?)', [(v,) for v in orders])

    def test_the_four_counts_come_from_one_read(self):
        self.build()
        self.assertEqual(L.trade_counts(self.base), {'trade_count': 3, 'order_count': 4, 'open_trade_count': 2,
                                                     'open_order_count': 3})
        before = self.db.read_bytes()
        L.trade_counts(self.base)
        self.assertEqual(self.db.read_bytes(), before)

    def test_an_empty_database_counts_zero(self):
        self.build((), ())
        self.assertEqual(set(L.trade_counts(self.base).values()), {0})

    def test_the_database_must_be_a_plain_file(self):
        with self.assertRaisesRegex(ValueError, '^qf_live_count_database_unavailable$'):
            L.trade_counts(self.base)
        self.db.mkdir()
        with self.assertRaisesRegex(ValueError, '^qf_live_count_database_unavailable$'):
            L.trade_counts(self.base)
        self.db.rmdir()
        other = self.base / 'other.sqlite'
        with closing(sqlite3.connect(other)):
            pass
        os.symlink(other, self.db)
        with self.assertRaisesRegex(ValueError, '^qf_live_count_database_unavailable$'):
            L.trade_counts(self.base)

    def test_a_virtual_table_is_not_a_count_source(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            try:
                c.execute('CREATE VIRTUAL TABLE trades USING fts5(is_open)')
            except sqlite3.OperationalError:
                self.skipTest('fts5 is not built in')
            c.execute('CREATE TABLE orders(id INTEGER, ft_is_open INTEGER)')
        with self.assertRaisesRegex(ValueError, '^qf_live_count_schema$'):
            L.trade_counts(self.base)

    def test_both_tables_must_be_real_tables(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE trades(id INTEGER, is_open INTEGER)')
        with self.assertRaisesRegex(ValueError, '^qf_live_count_schema$'):
            L.trade_counts(self.base)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE VIEW orders AS SELECT 1 AS ft_is_open')
        with self.assertRaisesRegex(ValueError, '^qf_live_count_schema$'):
            L.trade_counts(self.base)
        self.db.unlink()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE orders(id INTEGER, ft_is_open INTEGER)')
            c.execute('CREATE VIEW trades AS SELECT 1 AS is_open')
        with self.assertRaisesRegex(ValueError, '^qf_live_count_schema$'):
            L.trade_counts(self.base)


class PrefetchView(unittest.TestCase):
    PENDING = {'state': 'UNKNOWN_PENDING', 'pair': 'BTC/USDT:USDT', 'boundary': 3_600_000 * 490000, 'request_id': 'a' * 32}
    LIMITED = {'state': 'RATE_LIMITED', 'until_ms': 1, 'status': 429}
    GONE = {'state': 'STATUS_UNAVAILABLE'}

    def test_plain_states_pass_only_alone(self):
        for state in ('CLEAR', 'STATUS_UNAVAILABLE', 'UNCONFIGURED'):
            with self.subTest(state=state):
                self.assertEqual(L.history_prefetch_view({'state': state}), {'state': state})
                self.assertEqual(L.history_prefetch_view({'state': state, 'pair': 'x'}), self.GONE)
        for value in (None, [], 'CLEAR', {}, {'state': 1}, {'state': 'OTHER'}, {'state': 'clear'}):
            with self.subTest(value=value):
                self.assertEqual(L.history_prefetch_view(value), self.GONE)

    def test_a_pending_request_is_bounded(self):
        got = L.history_prefetch_view(self.PENDING)
        self.assertEqual(got, self.PENDING)
        self.assertIsNot(got, self.PENDING)
        self.assertEqual(L.history_prefetch_view(dict(self.PENDING, pair='x' * 128))['pair'], 'x' * 128)
        self.assertEqual(L.history_prefetch_view(dict(self.PENDING, boundary=3_600_000))['boundary'], 3_600_000)
        for change in (dict(pair=''), dict(pair='x' * 129), dict(pair='a\nb'), dict(pair=None), dict(boundary=0),
                       dict(boundary=-3_600_000), dict(boundary=3_600_001), dict(boundary=1800000), dict(boundary=3_600_000.0),
                       dict(boundary=True), dict(request_id='A' * 32), dict(request_id='a' * 31), dict(request_id='a' * 33),
                       dict(request_id=None), dict(extra=1)):
            with self.subTest(change=change):
                self.assertEqual(L.history_prefetch_view(dict(self.PENDING, **change)), self.GONE)
        missing = dict(self.PENDING)
        del missing['request_id']
        self.assertEqual(L.history_prefetch_view(missing), self.GONE)

    def test_a_rate_limit_is_bounded(self):
        for status in (403, 418, 429, 503):
            self.assertEqual(L.history_prefetch_view(dict(self.LIMITED, status=status))['status'], status)
        for until in (0, 2 ** 63 - 1):
            self.assertEqual(L.history_prefetch_view(dict(self.LIMITED, until_ms=until))['until_ms'], until)
        got = L.history_prefetch_view(self.LIMITED)
        self.assertEqual(got, self.LIMITED)
        self.assertIsNot(got, self.LIMITED)
        for change in (dict(until_ms=-1), dict(until_ms=2 ** 63), dict(until_ms=1.0), dict(until_ms=None),
                       dict(status=500), dict(status=429.0), dict(status='429'), dict(extra=1)):
            with self.subTest(change=change):
                self.assertEqual(L.history_prefetch_view(dict(self.LIMITED, **change)), self.GONE)


class Reads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = L.Controller(self.root, clock=lambda: NOW, run=None, reader_factory=object)
        self.c.cfg.mkdir(parents=True)
        self.files = {}
        self.calls = []

        def read(path, owner, limit=None):
            self.calls.append((Path(path), owner, limit))
            key = Path(path)
            if key not in self.files:
                raise FileNotFoundError(path)
            value = self.files[key]
            if isinstance(value, Exception):
                raise value
            return json.loads(json.dumps(value))
        p = patch.object(L, 'read_fixed', side_effect=read)
        p.start()
        self.addCleanup(p.stop)
        self.base = self.root / '14_ledgers/research_live_consumer_v1' / PACKAGE

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{}')
        self.files[path] = value


class SwitchAndMaintenance(Reads):
    def test_an_absent_switch_reads_as_off(self):
        self.assertEqual(self.c.state(), {'schema_version': 1, 'enabled': False, 'manage_existing': False, 'phase': 'OFF'})
        self.assertEqual(self.calls, [])

    def test_the_switch_is_root_owned_and_typed(self):
        good = {'schema_version': 1, 'enabled': True, 'manage_existing': False, 'phase': 'ON'}
        self.put(self.c.switch, good)
        self.assertEqual(self.c.state(), good)
        self.assertEqual(self.calls[-1][:2], (self.c.switch, 0))
        for change in (dict(schema_version=2), dict(schema_version=None), dict(enabled=1), dict(manage_existing='no'),
                       dict(enabled=None)):
            self.files[self.c.switch] = dict(good, **change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, '^qf_live_switch_fields$'):
                self.c.state()

    def selected(self, **change):
        body = {'selected_package_sha256': PACKAGE,
                'preflight': {'schema': 'native_live_maintenance_ft11_v1', 'generation_sha256': PIN, 'run_id': RUN,
                              'package_sha256': PACKAGE}}
        body['preflight'].update(change.pop('preflight', {}))
        body.update(change)
        return body

    def test_no_runtime_config_means_no_maintenance(self):
        self.assertIsNone(self.c.maintenance_generation({'run_id': RUN, 'package_sha256': PACKAGE}))

    def test_a_maintenance_generation_is_bound_to_the_switch(self):
        value = {'run_id': RUN, 'package_sha256': PACKAGE}
        config = self.c.cfg / 'native_live_runtime.json'
        for schema in ('native_live_maintenance_ft11_v1', 'native_live_retirement_ft11_v1'):
            self.put(config, self.selected(preflight={'schema': schema}))
            self.assertEqual(self.c.maintenance_generation(value), PIN)
        self.assertEqual(self.calls[-1], (config, 0, 50000))
        for body in (self.selected(preflight={'schema': 'native_live_ft10_v1'}), dict(self.selected(), preflight={}),
                     {'selected_package_sha256': PACKAGE}, {}):
            self.files[config] = body
            with self.subTest(body=body):
                self.assertIsNone(self.c.maintenance_generation(value))
        for body in (self.selected(preflight={'generation_sha256': PIN.upper()}), self.selected(preflight={'generation_sha256': None}),
                     self.selected(preflight={'generation_sha256': PIN[:-1]}), self.selected(selected_package_sha256='2' * 64),
                     self.selected(preflight={'run_id': 'live-' + 'b' * 32}), self.selected(preflight={'package_sha256': '2' * 64})):
            self.files[config] = body
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, '^qf_live_maintenance_selection_changed$'):
                self.c.maintenance_generation(value)

    def test_the_worker_switch_copies_only_its_five_fields(self):
        written = []
        with patch.object(L, 'atomic', side_effect=lambda path, body, mode: written.append((path, body, mode))):
            self.c.worker_switch({'schema_version': 1, 'enabled': True, 'source_commit': 'c' * 40, 'run_id': RUN,
                                  'package_sha256': PACKAGE, 'phase': 'ON', 'manage_existing': True})
            self.c.worker_switch({'schema_version': 1, 'enabled': False})
            self.c.worker_switch({'schema_version': 1, 'enabled': False, 'package_sha256': ''})
        self.assertEqual(written, [(self.base / 'control/owner_live_switch.json',
                                    {'schema_version': 1, 'enabled': True, 'source_commit': 'c' * 40, 'run_id': RUN,
                                     'package_sha256': PACKAGE}, 0o444)])


class Status(Reads):
    DEFAULT = {'requested_enabled': True, 'manage_existing': True, 'phase': 'ON', 'source_commit': 'c' * 40,
               'actual_loaded_live': False, 'new_entries_allowed': False, 'reconciliation': 'UNKNOWN', 'run_id': RUN,
               'trade_count': 'UNKNOWN', 'order_count': 'UNKNOWN', 'open_trade_count': 'UNKNOWN', 'open_order_count': 'UNKNOWN'}
    COUNTS = {'trade_count': 4, 'order_count': 6, 'open_trade_count': 1, 'open_order_count': 0}

    def setUp(self):
        super().setUp()
        self.switch = {'schema_version': 1, 'enabled': True, 'manage_existing': True, 'phase': 'ON',
                       'source_commit': 'c' * 40, 'run_id': RUN, 'package_sha256': PACKAGE}
        self.gate = {'run_id': RUN, 'package_sha256': PACKAGE, 'valid_until': z(NOW + timedelta(seconds=10)),
                     'observed_at': z(NOW - timedelta(seconds=5)), 'new_entries_allowed': True, 'reconciliation': 'PASS',
                     'live_rule_revision_sha256': REVISION}
        self.loaded = {'run_id': RUN, 'package_sha256': PACKAGE, 'dry_run': False, 'exchange_credentials_present': True,
                       'freqtrade_version': '2026.10', 'process_start_ticks': 77, 'started_at': z(NOW - timedelta(hours=1))}
        self.heartbeat = {'at': z(NOW - timedelta(seconds=3)), 'run_id': RUN, 'process_start_ticks': 77,
                          'live_rule_inputs': {'revision_sha256': REVISION, 'members': []},
                          'history_prefetch': {'state': 'CLEAR'}}
        p = patch.object(L, 'trade_counts', return_value=dict(self.COUNTS))
        self.counts = p.start()
        self.addCleanup(p.stop)

    def status(self):
        self.put(self.c.switch, self.switch)
        self.put(self.base / 'control/entry_gate.json', self.gate)
        self.put(self.base / 'state/loaded_runtime.json', self.loaded)
        self.put(self.base / 'state/guardian_heartbeat.json', self.heartbeat)
        return self.c.status()

    def full(self):
        return dict(self.DEFAULT, actual_loaded_live=True, new_entries_allowed=True, reconciliation='PASS', engine='2026.10',
                    source_at=self.gate['observed_at'], live_rule_revision_sha256=REVISION,
                    live_rule_inputs=self.heartbeat['live_rule_inputs'], history_prefetch={'state': 'CLEAR'}, **self.COUNTS)

    def test_no_package_reports_only_the_switch(self):
        del self.switch['package_sha256']
        self.assertEqual(self.status(), self.DEFAULT)

    def test_a_bound_fresh_worker_reports_everything(self):
        self.assertEqual(self.status(), self.full())
        self.counts.assert_called_once_with(self.base)
        owners = {path.name: owner for path, owner, _ in self.calls}
        self.assertEqual(owners, {'live_switch.json': 0, 'entry_gate.json': 0, 'loaded_runtime.json': 65532,
                                  'guardian_heartbeat.json': 65532})

    def test_a_stale_gate_keeps_the_loaded_facts_only(self):
        for until in (NOW, NOW - timedelta(seconds=1)):
            self.gate['valid_until'] = z(until)
            with self.subTest(until=until):
                got = self.status()
                self.assertEqual(got, dict(self.DEFAULT, actual_loaded_live=True, engine='2026.10',
                                           source_at=self.gate['observed_at'], **self.COUNTS))

    def test_any_identity_mismatch_unbinds(self):
        for holder, field in (('gate', 'run_id'), ('gate', 'package_sha256'), ('loaded', 'run_id'), ('loaded', 'package_sha256')):
            self.setUp()
            getattr(self, holder)[field] = 'other'
            with self.subTest(holder=holder, field=field):
                got = self.status()
                self.assertEqual((got['actual_loaded_live'], got['new_entries_allowed'], got['reconciliation'], got['trade_count']),
                                 (False, False, 'UNKNOWN', 'UNKNOWN'))
                self.assertNotIn('live_rule_inputs', got)

    def test_a_dry_or_keyless_worker_is_not_live(self):
        self.loaded['dry_run'] = True
        got = self.status()
        self.assertEqual((got['actual_loaded_live'], got['trade_count'], got['new_entries_allowed']), (False, 'UNKNOWN', True))
        self.setUp()
        self.loaded['dry_run'] = None
        self.assertFalse(self.status()['actual_loaded_live'])
        self.setUp()
        self.loaded['exchange_credentials_present'] = 1
        got = self.status()
        self.assertEqual((got['actual_loaded_live'], got['trade_count']), (False, 4))

    def test_counts_need_a_live_run_and_a_hex_package(self):
        del self.switch['run_id'], self.gate['run_id'], self.loaded['run_id']
        got = self.status()
        self.assertEqual((got['actual_loaded_live'], got['trade_count']), (True, 'UNKNOWN'))
        self.counts.assert_not_called()

    def test_entries_need_the_gate_to_allow_them(self):
        for allowed in (False, None, 1):
            self.gate['new_entries_allowed'] = allowed
            with self.subTest(allowed=allowed):
                self.assertFalse(self.status()['new_entries_allowed'])

    def test_an_unexpected_maintenance_pin_unbinds(self):
        self.loaded['live_maintenance_sha256'] = PIN
        self.assertFalse(self.status()['actual_loaded_live'])

    def maintenance(self):
        self.put(self.c.cfg / 'native_live_runtime.json',
                 {'selected_package_sha256': PACKAGE, 'preflight': {'schema': 'native_live_maintenance_ft11_v1',
                  'generation_sha256': PIN, 'run_id': RUN, 'package_sha256': PACKAGE}})
        self.loaded.update(live_maintenance_sha256=PIN, freqtrade_version='2026.11')
        self.gate.update(live_maintenance_sha256=PIN, live_maintenance_process_start_ticks=77)

    def test_a_maintenance_worker_is_live_but_takes_no_entries(self):
        self.maintenance()
        got = self.status()
        self.assertEqual((got['actual_loaded_live'], got['new_entries_allowed'], got['reconciliation'],
                          got['live_maintenance_sha256'], got['engine']), (True, False, 'PASS', PIN, '2026.11'))
        self.gate['observed_at'] = self.loaded['started_at']
        self.assertTrue(self.status()['actual_loaded_live'])

    def test_a_maintenance_worker_must_be_this_process(self):
        changes = [('loaded', dict(freqtrade_version='2026.10')), ('gate', dict(live_maintenance_sha256='0' * 64)),
                   ('loaded', dict(process_start_ticks=0)), ('loaded', dict(process_start_ticks='77')),
                   ('gate', dict(live_maintenance_process_start_ticks=78)),
                   ('gate', dict(observed_at=z(NOW - timedelta(hours=1, seconds=1)))),
                   ('gate', dict(valid_until=z(NOW)))]
        for holder, change in changes:
            self.setUp()
            self.maintenance()
            if change.get('process_start_ticks') is not None and holder == 'loaded':
                self.gate['live_maintenance_process_start_ticks'] = change['process_start_ticks']
                self.heartbeat['process_start_ticks'] = change['process_start_ticks']
            getattr(self, holder).update(change)
            with self.subTest(holder=holder, change=change):
                got = self.status()
                self.assertFalse(got['actual_loaded_live'])
                self.assertEqual(got['live_maintenance_sha256'], PIN)
        self.setUp()
        self.maintenance()
        self.loaded['process_start_ticks'] = True
        self.gate['live_maintenance_process_start_ticks'] = True
        self.heartbeat['process_start_ticks'] = True
        self.assertFalse(self.status()['actual_loaded_live'])

    def test_heartbeat_diagnostics_need_a_fresh_beat_from_this_process(self):
        for age, kept in ((0, True), (20, True), (20.5, False), (-1, False)):
            self.setUp()
            self.heartbeat['at'] = z(NOW - timedelta(seconds=age))
            with self.subTest(age=age):
                got = self.status()
                self.assertEqual('live_rule_inputs' in got, kept)
                self.assertEqual('history_prefetch' in got, kept)
        for change in (dict(run_id='live-' + 'b' * 32), dict(process_start_ticks=78)):
            self.setUp()
            self.heartbeat.update(change)
            with self.subTest(change=change):
                got = self.status()
                self.assertNotIn('live_rule_inputs', got)
                self.assertNotIn('history_prefetch', got)
                self.assertTrue(got['new_entries_allowed'])

    def test_rule_inputs_must_name_the_gate_revision(self):
        for inputs in ({'revision_sha256': 'd' * 64}, [REVISION], None):
            self.setUp()
            self.heartbeat['live_rule_inputs'] = inputs
            with self.subTest(inputs=inputs):
                got = self.status()
                self.assertNotIn('live_rule_inputs', got)
                self.assertEqual(got['history_prefetch'], {'state': 'CLEAR'})
        self.setUp()
        del self.gate['live_rule_revision_sha256']
        got = self.status()
        self.assertNotIn('live_rule_revision_sha256', got)
        self.assertNotIn('live_rule_inputs', got)

    def test_prefetch_needs_a_live_run_id_and_real_ticks(self):
        self.heartbeat['history_prefetch'] = {'state': 'RATE_LIMITED', 'until_ms': 5, 'status': 418}
        self.assertEqual(self.status()['history_prefetch'], self.heartbeat['history_prefetch'])
        self.setUp()
        self.heartbeat['history_prefetch'] = {'state': 'CLEAR', 'secret': 'x'}
        self.assertEqual(self.status()['history_prefetch'], {'state': 'STATUS_UNAVAILABLE'})
        self.setUp()
        del self.heartbeat['history_prefetch']
        self.assertNotIn('history_prefetch', self.status())
        for run in ('dry-' + 'a' * 32, 'live-' + 'A' * 32, 'live-' + 'a' * 31):
            self.setUp()
            for holder in (self.switch, self.gate, self.loaded, self.heartbeat):
                holder['run_id'] = run
            with self.subTest(run=run):
                got = self.status()
                self.assertNotIn('history_prefetch', got)
                self.assertIn('live_rule_inputs', got)
        for ticks in (0, -1, 77.0):
            self.setUp()
            self.loaded['process_start_ticks'] = self.heartbeat['process_start_ticks'] = ticks
            with self.subTest(ticks=ticks):
                got = self.status()
                self.assertNotIn('history_prefetch', got)
                self.assertIn('live_rule_inputs', got)

    def test_an_unreadable_heartbeat_leaves_the_rest(self):
        self.put(self.c.switch, self.switch)
        self.put(self.base / 'control/entry_gate.json', self.gate)
        self.put(self.base / 'state/loaded_runtime.json', self.loaded)
        got = self.c.status()
        self.assertEqual(got, {k: v for k, v in self.full().items() if k not in ('live_rule_inputs', 'history_prefetch')})
        self.heartbeat['at'] = 'soon'
        got = self.status()
        self.assertTrue(got['new_entries_allowed'])
        self.assertNotIn('history_prefetch', got)

    def test_an_unreadable_gate_or_runtime_reports_unknown(self):
        for name, error in (('control/entry_gate.json', OSError('gone')), ('state/loaded_runtime.json', ValueError('bad')),
                            ('control/entry_gate.json', KeyError('x'))):
            self.setUp()
            self.status()
            self.files[self.base / name] = error
            with self.subTest(name=name, error=error):
                self.assertEqual(self.c.status(), self.DEFAULT)
        self.setUp()
        del self.gate['valid_until']
        self.assertEqual(self.status(), self.DEFAULT)
        self.setUp()
        self.counts.side_effect = sqlite3.OperationalError('locked')
        got = self.status()
        self.assertEqual(got['trade_count'], 'UNKNOWN')
        self.assertTrue(got['actual_loaded_live'])
        self.assertNotIn('live_rule_inputs', got)


if __name__ == '__main__':
    unittest.main()
