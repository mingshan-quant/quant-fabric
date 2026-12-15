"""DailyNativeRuntime construction and binding of the Freqtrade bot.

The runtime is built only for a config that matches its binding's
environment, run, role and hash, with a live binding carrying the shared
account scope, and over a guard database that is one regular file owned
by this user at its real path. It hooks the journal's create checks and
opens the account permit only for a scoped binding. A bot is attached
only when it runs in the binding's exchange mode with unlimited trades,
no position adjustment and no exchange stop, holding exchange keys for a
live run and none for a test run. Each case changes one input against
doubles for the controller, journal, lease and permit.
"""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as account_native_client
import executor.daily_native_bridge as bridge
from executor.daily_native_bridge import DailyNativeRuntime, NativeWriter
from executor.daily_probe_ctl import Blocked, encoded


def config_for(mode='TEST', run_id='R1'):
    return dict(mode=mode, native_run_id=run_id, slot_jst='09:30', capital_usdt='105')


def binding_for(config, mode='DRYRUN', scope=True, **change):
    binding = dict(run_id='R1', mode=mode, daily_execution_role='OWNER_DAILY_DIAGNOSTIC',
                   daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
    if scope:
        binding['account_gate_scope'] = dict(environment='LIVE' if mode == 'LIVE' else 'TEST',
                                             live_enabled=True)
    binding.update(change)
    return binding


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.db = self.dir / 'guard.sqlite3'
        sqlite3.connect(self.db).close()
        self.guard = Mock(db=str(self.db), state=str(self.dir / 'state'))
        self.doubles = {}
        for target, name in ((bridge, 'validate_config'), (bridge, 'WorkerLease'), (bridge, 'Controller'),
                             (bridge, 'DailyNativeIntents'), (account_native_client, 'WorkerPermit')):
            double = Mock(name=name)
            self.doubles[name] = double
            patcher = patch.object(target, name, double)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.journal = self.doubles['DailyNativeIntents'].return_value
        self.original_before = self.journal.before_create
        self.original_wrap = self.journal.wrap_create_order

    def build(self, config=None, binding=None, **kw):
        config = config or config_for()
        binding = binding or binding_for(config)
        return DailyNativeRuntime(config, binding, self.guard, 'LOCK', **kw)


class Construct(Base):
    def test_matching_config_builds_the_runtime(self):
        config = config_for()
        binding = binding_for(config)
        clock = Mock()
        runtime = self.build(config, binding, command_path='/c/enable.json', clock=clock, control_owner=7)
        self.doubles['validate_config'].assert_called_once_with(config)
        self.assertIs(runtime.config, config)
        self.assertEqual(runtime.binding, binding)
        self.assertIsNot(runtime.binding, binding)
        self.assertIs(runtime.guard, self.guard)
        self.assertIs(runtime.clock, clock)
        self.assertEqual(runtime.command_path, Path('/c/enable.json'))
        self.assertEqual(runtime.control_owner, 7)
        self.doubles['WorkerLease'].assert_called_once_with('LOCK', self.dir / 'state' / 'worker.lock')
        self.assertIs(runtime.lease, self.doubles['WorkerLease'].return_value)
        self.doubles['Controller'].assert_called_once_with(str(self.db), config, execution_path='FREQTRADE_NATIVE')
        self.assertIs(runtime.controller, self.doubles['Controller'].return_value)
        self.doubles['DailyNativeIntents'].assert_called_once_with(str(self.db), config, binding, clock=clock)
        self.assertIs(runtime.journal, self.journal)
        self.assertEqual((runtime.command_id, runtime.writer, runtime.entry_block_reason), (None, None, None))

    def test_defaults(self):
        runtime = self.build()
        self.assertEqual(runtime.command_path, Path('/control/daily_enable.json'))
        self.assertEqual(runtime.control_owner, 0)
        before = bridge.datetime.now(bridge.timezone.utc)
        now = runtime.clock()
        self.assertEqual(now.utcoffset().total_seconds(), 0)
        self.assertLessEqual(abs((now - before).total_seconds()), 5)
        self.assertIs(self.doubles['DailyNativeIntents'].call_args.kwargs['clock'], runtime.clock)

    def test_journal_create_checks_are_hooked(self):
        runtime = self.build()
        self.assertIs(runtime._original_before, self.original_before)
        self.assertIs(runtime._original_wrap, self.original_wrap)
        self.assertEqual(runtime.journal.before_create, runtime.before_create)
        self.assertEqual(runtime.journal.wrap_create_order, runtime.wrap_create_order)

    def test_no_create_table_is_created_once(self):
        self.build()
        self.build()
        with closing(sqlite3.connect(self.db)) as c:
            columns = [(r[1], r[2], r[3], r[5]) for r in c.execute('PRAGMA table_info(daily_native_no_create)')]
        self.assertEqual(columns, [('request_id', 'TEXT', 0, 1), ('body', 'TEXT', 1, 0)])

    def test_account_permit_only_for_a_scoped_binding(self):
        config = config_for()
        runtime = self.build(config, binding_for(config, scope=False))
        self.assertIsNone(runtime.account)
        self.doubles['WorkerPermit'].assert_not_called()
        binding = binding_for(config)
        clock = Mock()
        runtime = self.build(config, binding, clock=clock, control_owner=5)
        self.doubles['WorkerPermit'].assert_called_once_with(binding, self.guard, control_owner=5, clock=clock)
        self.assertIs(runtime.account, self.doubles['WorkerPermit'].return_value)

    def test_live_binding_builds_with_its_scope(self):
        config = config_for('LIVE')
        runtime = self.build(config, binding_for(config, 'LIVE'))
        self.assertIsNotNone(runtime.account)

    def test_config_must_match_the_binding(self):
        config = config_for()
        cases = dict(
            mode=(config_for('LIVE'), None, 'native_daily_environment_binding'),
            run=(config_for(run_id='R2'), None, 'native_daily_environment_binding'),
            role=(None, dict(daily_execution_role='OWNER'), 'explicit_daily_diagnostic_role_required'),
            no_role=(None, dict(daily_execution_role=None), 'explicit_daily_diagnostic_role_required'),
            hash=(None, dict(daily_config_sha256='0' * 64), 'daily_binding_hash_before_write'))
        for name, (other_config, change, reason) in cases.items():
            with self.subTest(name):
                binding = binding_for(config, **(change or {}))
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.build(other_config or config, binding)
        self.doubles['Controller'].assert_not_called()

    def test_hash_is_of_this_exact_config(self):
        config = config_for()
        binding = binding_for(config)
        changed = dict(config, capital_usdt='106')
        binding['daily_config_sha256'] = hashlib.sha256(encoded(changed).encode()).hexdigest()
        with self.assertRaisesRegex(Blocked, '^daily_binding_hash_before_write$'):
            self.build(config, binding)

    def test_live_binding_needs_the_shared_account_scope(self):
        config = config_for('LIVE')
        binding = binding_for(config, 'LIVE', scope=False)
        # Without a scope the environment itself refuses live.
        with self.assertRaises(ValueError):
            self.build(config, binding)
        with patch('executor.execution_environment.environment', return_value='LIVE'):
            with self.assertRaisesRegex(Blocked, '^native_live_daily_shared_account_required$'):
                self.build(config, binding)
            # A test binding with no scope still builds.
            test_config = config_for('LIVE')
            self.build(test_config, binding_for(test_config, scope=False))

    def test_invalid_config_is_refused_first(self):
        self.doubles['validate_config'].side_effect = Blocked('bad_config')
        with self.assertRaisesRegex(Blocked, '^bad_config$'):
            self.build()
        self.doubles['WorkerLease'].assert_not_called()

    def test_guard_database_must_be_one_regular_file_at_its_real_path(self):
        link = self.dir / 'link.sqlite3'
        link.symlink_to(self.db)
        hard = self.dir / 'hard.sqlite3'
        other = self.dir / 'other.sqlite3'
        sqlite3.connect(other).close()
        os.link(other, hard)
        folder = self.dir / 'folder.sqlite3'
        folder.mkdir()
        sub = self.dir / 'sub'
        sub.mkdir()
        fifo = self.dir / 'fifo.sqlite3'
        os.mkfifo(fifo)
        for name, path in dict(symlink=link, hard_link=hard, directory=folder, fifo=fifo,
                               dotted=sub / '..' / 'guard.sqlite3').items():
            with self.subTest(name):
                self.guard.db = str(path)
                with self.assertRaisesRegex(Blocked, '^physical_existing_guard_DB$'):
                    self.build()
        self.doubles['Controller'].assert_not_called()
        self.guard.db = str(self.dir / 'missing.sqlite3')
        with self.assertRaises(FileNotFoundError):
            self.build()

    def test_guard_database_owned_by_another_user_is_refused(self):
        real = os.getuid()
        with patch.object(bridge.os, 'getuid', return_value=real + 1):
            with self.assertRaisesRegex(Blocked, '^physical_existing_guard_DB$'):
                self.build()


class Attach(Base):
    def setUp(self):
        super().setUp()
        self.runtime = self.build()
        self.bot = self.bot_for(dry_run=True)

    @staticmethod
    def bot_for(dry_run, keys=None):
        bot = Mock()
        bot.config = dict(dry_run=dry_run, max_open_trades=-1, position_adjustment_enable=False,
                          exchange=dict(name='binance'))
        bot.exchange._config = dict(dry_run=dry_run, exchange=dict(name='binance'))
        bot.exchange._api = Mock(apiKey=None, secret=None) if keys is None else Mock(apiKey=keys[0], secret=keys[1])
        bot.strategy.order_types = dict(entry='market', exit='market')
        return bot

    def attach(self, bot=None, **kw):
        callbacks = dict(collect=Mock(), quotes=Mock(), trade_get=Mock(), commit=Mock(), exit_check=Mock())
        callbacks.update(kw)
        self.runtime.attach_bot(bot or self.bot, **callbacks)
        return callbacks

    def test_test_bot_is_attached_with_the_given_callbacks(self):
        callbacks = self.attach()
        writer = self.runtime.writer
        self.assertIsInstance(writer, NativeWriter)
        self.assertIs(writer.runtime, self.runtime)
        self.assertIs(writer.bot, self.bot)
        for name, value in callbacks.items():
            with self.subTest(name):
                self.assertIs(getattr(writer, name), value)

    def test_infinite_open_trades_is_unlimited(self):
        self.bot.config['max_open_trades'] = float('inf')
        self.attach()
        self.assertIsNotNone(self.runtime.writer)

    def refused(self, bot):
        self.runtime.writer = None
        with self.assertRaisesRegex(Blocked, '^native_single_environment_bound_bot_required$'):
            self.attach(bot)
        self.assertIsNone(self.runtime.writer)

    def test_test_bot_must_be_bound_to_one_test_environment(self):
        def change(fn):
            bot = self.bot_for(dry_run=True)
            fn(bot)
            return bot
        cases = dict(
            config_live=lambda b: b.config.update(dry_run=False),
            exchange_live=lambda b: b.exchange._config.update(dry_run=False),
            limited_trades=lambda b: b.config.update(max_open_trades=3),
            trades_missing=lambda b: b.config.pop('max_open_trades'),
            adjustment_on=lambda b: b.config.update(position_adjustment_enable=True),
            adjustment_missing=lambda b: b.config.pop('position_adjustment_enable'),
            exchange_stop=lambda b: b.strategy.order_types.update(stoploss_on_exchange=True),
            config_key=lambda b: b.config['exchange'].update(key='k'),
            config_secret=lambda b: b.config['exchange'].update(secret='s'),
            config_password=lambda b: b.config['exchange'].update(password='p'),
            config_uid=lambda b: b.config['exchange'].update(uid='u'),
            exchange_key=lambda b: b.exchange._config['exchange'].update(key='k'),
            exchange_uid=lambda b: b.exchange._config['exchange'].update(uid='u'))
        for name, fn in cases.items():
            with self.subTest(name):
                self.refused(change(fn))

    def test_empty_credentials_are_no_credentials(self):
        self.bot.config['exchange'].update(key='', secret=None)
        self.bot.exchange._config['exchange'].update(password='')
        self.attach()
        self.assertIsNotNone(self.runtime.writer)
        bot = self.bot_for(dry_run=True)
        bot.config.pop('exchange')
        bot.exchange._config.pop('exchange')
        self.attach(bot)
        self.assertIs(self.runtime.writer.bot, bot)

    def test_exchange_stop_off_is_allowed(self):
        self.bot.strategy.order_types['stoploss_on_exchange'] = False
        self.attach()
        self.assertIsNotNone(self.runtime.writer)


class AttachLive(Attach):
    def setUp(self):
        Base.setUp(self)
        config = config_for('LIVE')
        self.runtime = self.build(config, binding_for(config, 'LIVE'))
        self.bot = self.bot_for(dry_run=False, keys=('k', 's'))

    def test_test_bot_must_be_bound_to_one_test_environment(self):
        pass

    def test_empty_credentials_are_no_credentials(self):
        pass

    def test_live_bot_needs_exchange_keys_on_the_built_client(self):
        cases = dict(no_key=('', 's'), no_secret=('k', ''), none=(None, None))
        for name, keys in cases.items():
            with self.subTest(name):
                self.refused(self.bot_for(dry_run=False, keys=keys))
        bot = self.bot_for(dry_run=False, keys=('k', 's'))
        bot.exchange._api = None
        self.refused(bot)

    def test_live_keys_may_be_gone_from_the_config(self):
        # Freqtrade drops config keys after building the client.
        self.bot.config['exchange'].update(key='k', secret='s')
        self.attach()
        self.assertIsNotNone(self.runtime.writer)

    def test_live_bot_must_run_live(self):
        bot = self.bot_for(dry_run=True, keys=('k', 's'))
        self.refused(bot)
        bot = self.bot_for(dry_run=False, keys=('k', 's'))
        bot.exchange._config['dry_run'] = True
        self.refused(bot)
        bot = self.bot_for(dry_run=False, keys=('k', 's'))
        bot.config['position_adjustment_enable'] = None
        self.refused(bot)


if __name__ == '__main__':
    unittest.main()
