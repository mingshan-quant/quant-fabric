"""DailyNativeRuntime gates on the way to one original create call.

An entry is authorized only under the current enabled command, with no
entry block and an open guard. The command is synced into the controller
once per command id. Before create, a daily entry passes the final entry
gate, the shared account and the engine's own validation, and each local
refusal proves that nothing was created; a non-daily entry on a shared
account is closed unless the original strategy owns it. The create call
itself holds the protected command lock shared, so a disable waits for it,
and reports its outcome to the account permit. Reduce-only orders and
calls outside a daily request pass straight through. Each case changes
one input against doubles for the journal, guard, account and engine.
"""
import contextvars
import fcntl
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import DailyNativeRuntime
from executor.daily_probe_ctl import Blocked
import executor.position_policy as position_policy

ENTRY = 'qf-dp-entry'
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)


class Refused(Exception):
    pass


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        rt = DailyNativeRuntime.__new__(DailyNativeRuntime)
        rt.lease = Mock()
        rt.guard = Mock(db=self.root / 'guard.sqlite3')
        rt.guard.allow.return_value = (True, None)
        rt.clock = lambda: NOW
        rt.binding = dict(run_id='R1')
        rt.config = dict(capital_usdt='105', mode='LIVE', window=dict(valid_until='2026-12-03T01:00:00Z'))
        rt.account = None
        rt.entry_block_reason = None
        rt.command_id = 'cmd-1'
        self.cmd = dict(command_id='cmd-1', enabled=True, issued_at='2026-11-30T00:00:00Z',
                        config_sha256='CFG', native_run_id='R1')
        rt.command = Mock(side_effect=lambda: dict(self.cmd))
        rt.controller = Mock()
        self.context = contextvars.ContextVar('request', default=None)
        rt.journal = Mock(context=self.context)
        rt._original_before = Mock(return_value='VALIDATED')
        rt.prove_no_create = Mock(return_value=True)
        rt.writer = Mock()
        rt.command_path = self.root / 'daily_enable.json'
        rt.control_owner = os.getuid()
        self.rt = rt

    def in_request(self, fn, *a, **kw):
        token = self.context.set(ENTRY)
        try:
            return fn(*a, **kw)
        finally:
            self.context.reset(token)


class Authorize(Base):
    def test_current_enabled_command_and_open_guard_authorize(self):
        self.assertIsNone(self.rt.authorize_entry())
        self.rt.lease.verify.assert_called_once_with()
        self.rt.guard.allow.assert_called_once_with(now=NOW)

    def test_each_closed_condition_refuses(self):
        cases = dict(disabled=('cmd', dict(enabled=False)), enabled_as_one=('cmd', dict(enabled=1)),
                     other_command=('cmd', dict(command_id='cmd-2')), blocked=('block', 'held'),
                     guard_closed=('guard', (False, 'day_loss')))
        for name, (kind, value) in cases.items():
            with self.subTest(name):
                self.setUp()
                if kind == 'cmd':
                    self.cmd.update(value)
                elif kind == 'block':
                    self.rt.entry_block_reason = value
                else:
                    self.rt.guard.allow.return_value = value
                with self.assertRaisesRegex(Blocked, '^native_daily_entry_disabled_or_guard_closed$'):
                    self.rt.authorize_entry()


class Sync(Base):
    def test_new_enabled_command_enables_the_controller_once(self):
        self.rt.command_id = None
        self.rt.sync_command()
        self.rt.controller.enable.assert_called_once_with(
            owner_confirm=True, now=datetime(2026, 11, 30, tzinfo=timezone.utc),
            readiness=dict(mode='LIVE', execution_path='freqtrade_native', config_sha256='CFG',
                           native_run_id='R1', receipt_id='cmd-1', valid_until='2026-12-03T01:00:00Z'))
        self.assertEqual(self.rt.command_id, 'cmd-1')
        self.rt.sync_command()
        self.rt.controller.enable.assert_called_once()
        self.rt.controller.disable.assert_not_called()

    def test_disabled_command_disables(self):
        self.cmd.update(command_id='cmd-2', enabled=False)
        self.rt.sync_command()
        self.rt.controller.disable.assert_called_once_with(now=NOW)
        self.rt.controller.enable.assert_not_called()
        self.assertEqual(self.rt.command_id, 'cmd-2')

    def test_unreadable_command_disables_and_forgets_it(self):
        self.rt.command.side_effect = Blocked('protected_control')
        self.rt.sync_command()
        self.rt.controller.disable.assert_called_once_with(now=NOW)
        self.assertIsNone(self.rt.command_id)


class OrdinaryEntry(Base):
    def test_ordinary_entry_waits_for_open_daily_intents(self):
        with closing(sqlite3.connect(self.rt.guard.db)) as c, c:
            c.execute('CREATE TABLE daily_native_intents(request_id TEXT, state TEXT)')
        self.assertTrue(self.rt.ordinary_entry_allowed())
        for state in ('BOUND', 'NO_CREATE', 'NO_FILL'):
            with closing(sqlite3.connect(self.rt.guard.db)) as c, c:
                c.execute('INSERT INTO daily_native_intents VALUES(?,?)', (state, state))
        self.assertTrue(self.rt.ordinary_entry_allowed())
        for state in ('DISPATCHED', 'CREATE_ATTEMPTED', 'UNKNOWN'):
            with self.subTest(state):
                with closing(sqlite3.connect(self.rt.guard.db)) as c, c:
                    c.execute('INSERT INTO daily_native_intents VALUES(?,?)', ('x-' + state, state))
                self.assertFalse(self.rt.ordinary_entry_allowed())
                with closing(sqlite3.connect(self.rt.guard.db)) as c, c:
                    c.execute('DELETE FROM daily_native_intents WHERE request_id=?', ('x-' + state,))


class BeforeCreate(Base):
    ORDER = dict(amount='0.1', rate='100')

    def before(self, kwargs=None, daily=True):
        kwargs = dict(self.ORDER if kwargs is None else kwargs)
        return self.in_request(self.rt.before_create, kwargs) if daily else self.rt.before_create(kwargs)

    def test_daily_entry_within_the_worst_fill_cap_reaches_the_engine(self):
        # 0.1 * 100 * 1.05 equals a tenth of 105.
        self.assertEqual(self.before(), 'VALIDATED')
        self.rt.lease.verify.assert_called()
        self.rt._original_before.assert_called_once_with(dict(self.ORDER))
        self.rt.prove_no_create.assert_not_called()

    def test_final_entry_gate_refusals_prove_no_create(self):
        cases = dict(
            worst_fill=('order', dict(amount='0.101', rate='100'), 'native_dry_worst_fill_cap'),
            disabled=('cmd', None, 'native_daily_entry_disabled_or_guard_closed'),
            reduce_only_one=('order', dict(amount='0.2', rate='100', reduceOnly=1), 'native_dry_worst_fill_cap'))
        for name, (kind, value, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                if kind == 'cmd':
                    self.cmd['enabled'] = False
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.before(value)
                self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE')
                self.rt._original_before.assert_not_called()

    def test_dynamic_entries_are_not_held_to_the_fixed_cap(self):
        self.rt.binding['account_policy'] = dict(schema_version=2)
        self.assertEqual(self.before(dict(amount='5', rate='100')), 'VALIDATED')

    def test_entry_sizing_profile_is_checked_at_submit(self):
        self.rt.binding['account_policy'] = dict(schema_version=2)
        self.rt.binding['account_gate_scope'] = dict(entry_sizing='MIN', account_policy='POLICY')
        with patch.object(position_policy, 'MINIMUM_ENTRY_SIZING', 'MIN'), \
                patch.object(position_policy, 'check_minimum_at_submit') as check:
            self.assertEqual(self.before(), 'VALIDATED')
            check.assert_called_once_with(self.rt.writer.bot, 'POLICY', dict(self.ORDER))
            check.side_effect = Blocked('below_minimum')
            with self.assertRaisesRegex(Blocked, '^below_minimum$'):
                self.before()
            self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE')
        self.rt.prove_no_create.reset_mock()
        self.rt.binding['account_gate_scope']['entry_sizing'] = 'OTHER'
        with patch.object(position_policy, 'MINIMUM_ENTRY_SIZING', 'MIN'):
            with self.assertRaisesRegex(Blocked, '^native_entry_sizing_profile$'):
                self.before()
        self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_ENTRY_GATE_BEFORE_CREATE')

    def test_reduce_only_and_non_daily_calls_skip_the_entry_gate(self):
        self.cmd['enabled'] = False
        self.assertEqual(self.before(dict(amount='9', rate='100', reduceOnly=True)), 'VALIDATED')
        self.assertEqual(self.before(dict(amount='9', rate='100'), daily=False), 'VALIDATED')
        self.rt.prove_no_create.assert_not_called()

    def test_shared_account_checks_the_daily_request(self):
        self.rt.account = Mock()
        self.assertEqual(self.before(), 'VALIDATED')
        self.rt.account.before_create.assert_called_once_with(ENTRY, dict(self.ORDER))
        self.rt.account.before_create.side_effect = Blocked('account_cap')
        with self.assertRaisesRegex(Blocked, '^account_cap$'):
            self.before()
        self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_SHARED_ACCOUNT_BEFORE_CREATE')
        self.rt._original_before.assert_called_once()

    def test_shared_account_non_blocked_error_is_not_proved(self):
        self.rt.account = Mock()
        self.rt.account.before_create.side_effect = RuntimeError('db')
        with self.assertRaises(RuntimeError):
            self.before()
        self.rt.prove_no_create.assert_not_called()

    def test_non_daily_entry_on_a_shared_account_needs_the_original_strategy(self):
        self.rt.account = Mock()
        cases = dict(no_role=(None, 'STRATEGY', False), diagnostic=('DIAGNOSTIC', 'STRATEGY', False),
                     daily_mode=('ORIGINAL_STRATEGY', 'DAILY', False), owned=('ORIGINAL_STRATEGY', 'STRATEGY', True))
        for name, (role, mode, ok) in cases.items():
            with self.subTest(name):
                self.rt.binding = dict(run_id='R1', account_gate_scope=dict(entry_mode=mode))
                if role:
                    self.rt.binding['account_execution_role'] = role
                if ok:
                    self.assertEqual(self.before(daily=False), 'VALIDATED')
                else:
                    with self.assertRaisesRegex(Blocked, '^shared_account_non_daily_entry_closed$'):
                        self.before(daily=False)
        self.rt.account.before_create.assert_not_called()
        self.rt.binding = dict(run_id='R1')
        self.assertEqual(self.before(dict(amount='1', rate='1', reduceOnly=True), daily=False), 'VALIDATED')

    def test_engine_validation_refusal_proves_no_create_for_daily_entries_only(self):
        self.rt._original_before.side_effect = Blocked('engine_says_no')
        with self.assertRaisesRegex(Blocked, '^engine_says_no$'):
            self.before()
        self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_NATIVE_VALIDATION_BEFORE_CREATE')
        for kwargs, daily in ((dict(amount='1', rate='1', reduceOnly=True), True), (None, False)):
            with self.subTest(daily=daily):
                self.rt.prove_no_create.reset_mock()
                with self.assertRaisesRegex(Blocked, '^engine_says_no$'):
                    self.before(kwargs, daily=daily)
                self.rt.prove_no_create.assert_not_called()
        self.rt._original_before.side_effect = RuntimeError('crash')
        self.rt.prove_no_create.reset_mock()
        with self.assertRaises(RuntimeError):
            self.before()
        self.rt.prove_no_create.assert_not_called()


class CreateLock(Base):
    def setUp(self):
        super().setUp()
        self.lock = self.rt.command_path.with_suffix('.lock')
        self.lock.write_bytes(b'')
        os.chmod(self.lock, 0o644)
        self.wrapped = Mock(return_value='CREATED')
        self.rt._original_wrap = Mock(return_value=self.wrapped)
        self.order = self.rt.wrap_create_order('ORIGINAL', blocked_error=Refused)
        self.rt._original_wrap.assert_called_once_with('ORIGINAL', blocked_error=Refused)

    def fds(self):
        return len(os.listdir('/proc/self/fd'))

    def create(self, daily=True, **kw):
        kwargs = dict(amount='0.1', **kw)
        return self.in_request(self.order, 'EX', **kwargs) if daily else self.order('EX', **kwargs)

    def test_daily_create_holds_the_lock_shared_and_reports_the_result(self):
        self.rt.account = Mock()
        seen = []
        def wrapped(exchange, **kw):
            fd = os.open(self.lock, os.O_RDONLY)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                seen.append((exchange, kw))
            finally:
                os.close(fd)
            return 'CREATED'
        self.wrapped.side_effect = wrapped
        before = self.fds()
        self.assertEqual(self.create(), 'CREATED')
        self.assertEqual(seen, [('EX', dict(amount='0.1'))])
        self.rt.account.returned.assert_called_once_with(ENTRY, 'CREATED')
        self.assertEqual(self.fds(), before)

    def test_reduce_only_and_non_daily_calls_do_not_take_the_lock(self):
        self.lock.unlink()
        self.rt.account = Mock()
        self.assertEqual(self.create(reduceOnly=True), 'CREATED')
        self.assertEqual(self.create(daily=False), 'CREATED')
        self.rt.account.returned.assert_not_called()

    def test_busy_lock_proves_no_create_and_never_calls_the_engine(self):
        fd = os.open(self.lock, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        before = self.fds()
        with self.assertRaises(Refused) as caught:
            self.create()
        self.assertEqual(str(caught.exception), 'final_command_lock_busy_before_create')
        self.rt.prove_no_create.assert_called_once_with(ENTRY, 'FINAL_COMMAND_LOCK_BUSY_BEFORE_CREATE')
        self.wrapped.assert_not_called()
        self.assertEqual(self.fds(), before)

    def test_unprotected_lock_file_is_refused(self):
        cases = dict(group_writable=0o664, world_writable=0o646)
        for name, mode in cases.items():
            with self.subTest(name):
                os.chmod(self.lock, mode)
                with self.assertRaises(Refused) as caught:
                    self.create()
                self.assertEqual(str(caught.exception), 'protected_command_lock')
        os.chmod(self.lock, 0o644)
        self.rt.control_owner = os.getuid() + 1
        with self.assertRaisesRegex(Refused, '^protected_command_lock$'):
            self.create()
        self.rt.control_owner = os.getuid()
        os.link(self.lock, self.root / 'second-name')
        with self.assertRaisesRegex(Refused, '^protected_command_lock$'):
            self.create()
        self.wrapped.assert_not_called()
        self.rt.prove_no_create.assert_not_called()

    def test_lock_must_be_a_regular_file_not_a_link(self):
        self.lock.unlink()
        self.lock.mkdir()
        with self.assertRaisesRegex(Refused, '^protected_command_lock$'):
            self.create()
        self.lock.rmdir()
        target = self.root / 'real.lock'
        target.write_bytes(b'')
        os.chmod(target, 0o644)
        self.lock.symlink_to(target)
        with self.assertRaises(OSError):
            self.create()
        self.wrapped.assert_not_called()

    def test_engine_failure_marks_the_permit_unknown(self):
        self.rt.account = Mock()
        self.wrapped.side_effect = RuntimeError('timeout')
        with self.assertRaises(RuntimeError):
            self.create()
        self.rt.account.unknown.assert_called_once_with(ENTRY)
        self.rt.account.returned.assert_not_called()
        self.wrapped.side_effect = Blocked('engine_refused')
        with self.assertRaises(Refused) as caught:
            self.create()
        self.assertEqual(str(caught.exception), 'engine_refused')
        self.assertEqual(self.rt.account.unknown.call_count, 2)


if __name__ == '__main__':
    unittest.main()
