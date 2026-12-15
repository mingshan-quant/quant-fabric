"""Root opens worker SQLite only read-only and runs only as the TEST bridge.

connect_ro opens a database for Root only when its path is already resolved,
it is a regular file with one link, owned by the given owner and writable by
nobody else, and then opens the file itself read-only. native_time takes
only text and gives a UTC value with a zero offset. retained_scope names a
run's account from its own scope, or for the two pinned legacy runs only
from their exact record bytes. account_state_packages yields the packages of
other started runs of the same account. NativeAccountRoot itself starts only
for a DRYRUN TEST bridge run in its own role. Synthetic files and records
only; no key, network or order.
"""
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace as NS

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_ordinary_account_bridge as base  # noqa: E402
from executor import account_native_root as R  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402


class Reader(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    def database(self, name, mode=0o600):
        path = self.root / name
        with sqlite3.connect(path) as c:
            c.execute('CREATE TABLE t(x)')
            c.execute('INSERT INTO t VALUES(1)')
        path.chmod(mode)
        return path

    def refused(self, why, call):
        with self.assertRaisesRegex(ContractError, why):
            call()

    def test_reader_opens_a_private_or_read_only_shared_file(self):
        for mode in (0o600, 0o400, 0o640, 0o644, 0o444):
            with self.subTest(oct(mode)):
                path = self.database(f'ok{mode:o}.sqlite', mode)
                c = R.connect_ro(path, os.getuid())
                try:
                    self.assertEqual(c.execute('SELECT x FROM t').fetchall(), [(1,)])
                    self.assertEqual(c.execute('PRAGMA query_only').fetchone(), (1,))
                    self.assertEqual(c.execute('PRAGMA trusted_schema').fetchone(), (0,))
                    with self.assertRaises(sqlite3.OperationalError):
                        c.execute('INSERT INTO t VALUES(2)')
                    # The file itself is opened read-only: with query_only
                    # turned off again, a write is still refused as such.
                    c.execute('PRAGMA query_only=OFF')
                    with self.assertRaisesRegex(sqlite3.OperationalError, 'readonly'):
                        c.execute('INSERT INTO t VALUES(3)')
                finally:
                    c.close()
                with sqlite3.connect(path) as check:
                    self.assertEqual(check.execute('SELECT x FROM t').fetchall(), [(1,)])

    def test_reader_refuses_a_file_others_may_write(self):
        for mode in (0o620, 0o602, 0o660, 0o666):
            with self.subTest(oct(mode)):
                path = self.database(f'w{mode:o}.sqlite', mode)
                self.refused('account_original_SQLite_identity', lambda: R.connect_ro(path, os.getuid()))

    def test_reader_refuses_another_owner(self):
        path = self.database('owned.sqlite')
        self.refused('account_original_SQLite_identity', lambda: R.connect_ro(path, os.getuid() + 1))

    def test_reader_refuses_a_link_a_directory_or_an_unresolved_path(self):
        path = self.database('real.sqlite')
        (self.root / 'link.sqlite').symlink_to(path)
        os.link(path, self.root / 'second.sqlite')
        (self.root / 'folder.sqlite').mkdir()
        (self.root / 'via').symlink_to(self.root)
        cases = {
            'symbolic link': self.root / 'link.sqlite',
            'hard link': self.root / 'second.sqlite',
            'directory': self.root / 'folder.sqlite',
            'parent through a link': self.root / 'via' / 'owned_twice.sqlite',
            'dot dot': self.root / 'folder.sqlite' / '..' / 'real.sqlite',
        }
        self.database('owned_twice.sqlite')
        for name, target in cases.items():
            with self.subTest(name):
                self.refused('account_original_SQLite_identity', lambda: R.connect_ro(target, os.getuid()))
        (self.root / 'second.sqlite').unlink()
        R.connect_ro(path, os.getuid()).close()

    def test_native_time_takes_text_and_gives_utc(self):
        self.assertEqual(R.native_time('2026-10-24T00:00:00Z'), datetime(2026, 10, 24, tzinfo=timezone.utc))
        self.assertEqual(R.native_time('2026-10-24 00:00:00'), datetime(2026, 10, 24, tzinfo=timezone.utc))
        self.assertEqual(R.native_time('2026-10-24T09:00:00+09:00'), datetime(2026, 10, 24, tzinfo=timezone.utc))
        # Equal instants compare equal across offsets; the value itself is UTC.
        for text in ('2026-10-24T09:00:00+09:00', '2026-10-23T19:00:00-05:00', '2026-10-24T00:00:00Z',
                     '2026-10-24 00:00:00'):
            with self.subTest(text):
                value = R.native_time(text)
                self.assertEqual(value.utcoffset(), timedelta(0))
                self.assertEqual(value.isoformat(), '2026-10-24T00:00:00+00:00')
        for value in (None, 1792800000, datetime(2026, 10, 24, tzinfo=timezone.utc), b'2026-10-24'):
            with self.subTest(repr(value)):
                self.refused('account_native_time_missing', lambda: R.native_time(value))

    def test_retained_scope_reads_the_scope_or_a_pinned_legacy_record(self):
        record = dict(self.record)
        self.assertEqual(R.retained_scope(record, b''), '["TEST","binance","SYNTHETIC_SHARED"]')
        unknown = {k: v for k, v in record.items() if k != 'account_gate_scope'}
        self.assertIsNone(R.retained_scope(unknown, b'{}'))
        for rid in R._LEGACY_FOREIGN_RECORDS:
            legacy = dict(unknown, run_id=rid)
            for raw in (json.dumps(legacy), json.dumps(legacy).encode()):
                with self.subTest(rid=rid, kind=type(raw).__name__):
                    self.refused('account_legacy_ownership_record_changed', lambda: R.retained_scope(legacy, raw))

    def test_state_packages_are_other_started_runs_of_the_account(self):
        scope = self.record['account_gate_scope']

        def run(n, status, account='SYNTHETIC_SHARED', package=None):
            rid = 'dry-' + f'{n:032x}'
            r = dict(self.record, run_id=rid, package_sha256=package or f'{n:064x}',
                     account_gate_scope=dict(scope, account_id=account))
            with sqlite3.connect(self.consumer.db) as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                          (f'{n:064x}', rid, status, base.NOW.isoformat(), json.dumps(r).encode()))
            return r['package_sha256']

        stopped = run(1, 'STOPPED')
        run(2, 'PREPARED')
        run(3, 'RUNNING', account='OTHER_ACCOUNT')
        unverified = run(4, 'UNVERIFIED')
        self.assertEqual(list(R.account_state_packages(self.consumer, self.record)), [stopped, unverified])
        run(5, 'STOPPED', package='A' * 64)
        with self.assertRaisesRegex(ContractError, 'account_retained_package_path'):
            list(R.account_state_packages(self.consumer, self.record))

    def test_root_starts_only_for_a_dryrun_test_bridge_in_its_role(self):
        def start(record):
            return R.NativeAccountRoot(self.consumer, record, worker_uid=os.getuid(), clock=lambda: self.now)

        def changed(**fields):
            record = copy.deepcopy(self.record)
            record['account_gate_scope'].update(fields.pop('scope', {}))
            record.update(fields)
            return {k: v for k, v in record.items() if v is not None}

        self.assertEqual(start(changed()).entry_mode, 'STRATEGY')
        self.assertEqual(start(changed(adapter_status=None, scope={
            'adapter_status': 'TEST_DAILY_NATIVE_BRIDGE_V1'})).entry_mode, 'STRATEGY')
        self.assertEqual(start(changed(daily_config_sha256='c' * 64,
                                       daily_execution_role='OWNER_DAILY_DIAGNOSTIC')).entry_mode, 'STRATEGY')
        self.assertEqual(start(changed(scope={'entry_mode': 'DAILY'},
                                       daily_execution_role='OWNER_DAILY_DIAGNOSTIC')).entry_mode, 'DAILY')
        cases = {
            'live mode': changed(mode='LIVE'),
            'other environment': changed(scope={'environment': 'LIVE'}),
            'other adapter': changed(scope={'adapter_status': 'LIVE_NATIVE_BRIDGE'}),
            'strategy without its role': changed(account_execution_role='OTHER'),
            'strategy with a daily config but no daily role': changed(daily_config_sha256='c' * 64),
            'strategy with a daily config and another daily role': changed(
                daily_config_sha256='c' * 64, daily_execution_role='OTHER'),
            'daily without the daily role': changed(scope={'entry_mode': 'DAILY'}),
            'unknown entry mode': changed(scope={'entry_mode': 'OTHER'}),
        }
        for name, record in cases.items():
            with self.subTest(name):
                self.refused('account_original_TEST_daily_only', lambda: start(record))
