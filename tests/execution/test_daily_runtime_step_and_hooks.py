"""DailyNativeRuntime step, registered-entry confirmation, managed exits and hooks.

A step syncs the command, ticks the controller with the original writer,
finalizes a proved no-create and continues an exit only after a known
terminal partial, with a position left and no entry pending. The
strategy's entry confirmation for a registered daily entry accepts only
the dispatched request of the current slot at exactly the planned market
quantity, and refuses on any error. An engine exit of a daily trade
goes through the daily exit chain for the whole remaining amount. The
hooks install only with the daily opt-in, whose inputs must match the
binding's hashes. Each case changes one input against doubles.
"""
import contextvars
import hashlib
import json
import os
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.daily_native_bridge as bridge
from executor.daily_native_bridge import DailyNativeRuntime
from executor.daily_probe_ctl import Blocked, encoded

ENTRY, EXIT = 'qf-dp-entry', 'qf-dp-exit'
PAIR = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)


class Refused(Exception):
    pass


def runtime(db=None):
    rt = DailyNativeRuntime.__new__(DailyNativeRuntime)
    rt.lease = Mock()
    rt.clock = lambda: NOW
    rt.guard = Mock(db=db)
    rt.binding = dict(run_id='R1')
    rt.config = dict(mode='LIVE')
    rt.journal = Mock(context=contextvars.ContextVar('request', default=None))
    rt.controller = Mock()
    rt.writer = Mock(last=None)
    return rt


class Step(unittest.TestCase):
    def setUp(self):
        self.rt = runtime()
        self.rt.sync_command = Mock()
        self.rt.finalize_no_create = Mock(side_effect=lambda r: r)
        self.result = dict(status='IDLE')
        self.rt.controller.tick.side_effect = lambda writer, now: self.result
        self.view = dict(orders={EXIT: dict(status='TERMINAL_PARTIAL')}, position_amount='1.5',
                         pending_entry=False)

    def test_step_ticks_with_the_original_writer_and_finalizes(self):
        calls = []
        self.rt.sync_command.side_effect = lambda: calls.append('sync')
        self.rt.writer._snapshot.side_effect = lambda: calls.append('snapshot')
        self.rt.controller.tick.side_effect = lambda writer, now: calls.append(('tick', writer, now)) or self.result
        self.rt.finalize_no_create.side_effect = lambda r: calls.append(('finalize', r)) or dict(status='FINAL')
        self.assertEqual(self.rt.step(), dict(status='FINAL'))
        self.assertEqual(calls, ['sync', 'snapshot', ('tick', self.rt.writer, NOW), ('finalize', self.result)])
        self.rt.lease.verify.assert_called_once_with()

    def test_failed_association_snapshot_does_not_stop_the_tick(self):
        self.rt.writer._snapshot.side_effect = Blocked('native_entry_mapping_unknown')
        self.assertEqual(self.rt.step(), self.result)

    def test_no_attached_bot_is_refused(self):
        self.rt.writer = None
        with self.assertRaisesRegex(Blocked, '^native_bot_not_attached$'):
            self.rt.step()
        self.rt.sync_command.assert_not_called()

    def test_known_terminal_partial_exit_continues_for_the_remaining_position(self):
        for status in ('EXIT_TERMINAL_RECONCILIATION_REQUIRED', 'EXIT_PENDING'):
            for order in ('TERMINAL_PARTIAL', 'CANCELED', 'EXPIRED', 'REJECTED'):
                with self.subTest(status=status, order=order):
                    self.setUp()
                    self.result = dict(status=status, exit_id=EXIT, pair=PAIR)
                    self.view['orders'][EXIT]['status'] = order
                    self.rt.writer.last = self.view
                    self.rt.step()
                    self.rt.writer.exit_once.assert_called_once_with(
                        client_id=EXIT, pair=PAIR, amount='1.5', reduce_only=True)

    def test_exit_does_not_continue_otherwise(self):
        cases = dict(
            other_status=('status', 'EXIT_INTENT'),
            unknown_order=('order', 'UNKNOWN'),
            open_order=('order', 'PARTIALLY_FILLED'),
            filled=('order', 'FILLED'),
            no_order=('orders', {}),
            no_position=('position_amount', '0'),
            pending_entry=('pending_entry', True),
            no_view=('view', None))
        for name, (field, value) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.result = dict(status='EXIT_PENDING', exit_id=EXIT, pair=PAIR)
                self.rt.writer.last = self.view
                if field == 'status':
                    self.result['status'] = value
                elif field == 'order':
                    self.view['orders'][EXIT]['status'] = value
                elif field == 'view':
                    self.rt.writer.last = None
                else:
                    self.view[field] = value
                self.rt.step()
                self.rt.writer.exit_once.assert_not_called()


class ConfirmRegisteredEntry(unittest.TestCase):
    PROOF = dict(slot='2026-12-01T01:00:00Z', mode='LIVE')

    def setUp(self):
        self.rt = runtime()
        self.rt.authorize_entry = Mock()
        self.rt.command = Mock(return_value='CMD')
        self.guard_context = contextvars.ContextVar('guard', default=None)
        self.rt.guard.context = self.guard_context
        self.context = dict(daily_request_id=ENTRY, client_id=ENTRY, kind='ENTRY', signal_at='SIGNAL',
                            position_plan=dict(leverage='2', amount='0.1', daily_diagnostic=dict(self.PROOF)),
                            order_plan=dict(amount='0.1', notional='10', ordertype='market'))
        self.cycle = dict(status='ENTRY_INTENT', slot=self.PROOF['slot'], pair=PAIR)
        self.rt.writer._cycle.side_effect = lambda request: self.cycle
        self.intent = dict(state='DISPATCHED')
        self.rt.journal.lookup.side_effect = lambda request: self.intent
        self.kwargs = dict(pair=PAIR, rate=100, entry_tag=ENTRY, side='long', order_type='market', amount=0.1)
        self.registered = patch.object(bridge, 'registered_daily_entry', return_value=dict(self.PROOF))
        self.proof = self.registered.start()
        self.addCleanup(self.registered.stop)
        self.original = Mock(return_value='ORIGINAL')

    def confirm(self, request=ENTRY):
        token = self.rt.journal.context.set(request)
        guard = self.guard_context.set(self.context)
        try:
            return self.rt.confirm_registered_entry(self.original, **self.kwargs)
        finally:
            self.guard_context.reset(guard)
            self.rt.journal.context.reset(token)

    def test_dispatched_entry_of_the_current_slot_at_the_planned_quantity_is_confirmed(self):
        self.assertIs(self.confirm(), True)
        self.rt.authorize_entry.assert_called_once_with()
        self.proof.assert_called_once_with(self.rt.binding, self.rt.config, 'CMD', client_id=ENTRY,
                                           pair=PAIR, slot='SIGNAL', now=NOW)
        self.rt.writer._cycle.assert_called_once_with(ENTRY)
        self.original.assert_not_called()

    def test_outside_a_daily_request_the_strategy_decides(self):
        self.assertEqual(self.confirm(request=None), 'ORIGINAL')
        self.original.assert_called_once_with(**self.kwargs)

    def test_guard_context_of_another_request_is_refused(self):
        for field, value in (('daily_request_id', 'other'), ('client_id', 'other'), ('kind', 'EXIT'), (None, None)):
            with self.subTest(field=field):
                self.setUp()
                if field is None:
                    self.context = ['not', 'a', 'dict']
                else:
                    self.context[field] = value
                self.assertIs(self.confirm(), False)
                self.rt.authorize_entry.assert_not_called()

    def test_each_mismatch_is_refused(self):
        cases = dict(
            no_intent=lambda: setattr(self, 'intent', None),
            intent_bound=lambda: self.intent.update(state='BOUND'),
            other_proof=lambda: self.context['position_plan'].update(daily_diagnostic=dict(slot='x')),
            cycle_not_waiting=lambda: self.cycle.update(status='ENTRY_PENDING'),
            cycle_other_slot=lambda: self.cycle.update(slot='2026-11-30T01:00:00Z'),
            other_tag=lambda: self.kwargs.update(entry_tag='other'),
            other_pair=lambda: self.cycle.update(pair='BNB/USDT:USDT'),
            short=lambda: self.kwargs.update(side='short'),
            limit_order=lambda: self.kwargs.update(order_type='limit'),
            limit_plan=lambda: (self.kwargs.update(order_type='limit'), self.context['order_plan'].update(ordertype='limit')),
            plan_amounts_differ=lambda: self.context['position_plan'].update(amount='0.2'),
            above_notional=lambda: self.context['order_plan'].update(notional='9.99'),
            zero_rate=lambda: self.kwargs.update(rate=0),
            zero_amount=lambda: (self.context['order_plan'].update(amount='0'),
                                 self.context['position_plan'].update(amount='0'), self.kwargs.update(amount=0.0)),
            other_quantity=lambda: self.kwargs.update(amount=0.1000001),
            not_authorized=lambda: setattr(self.rt.authorize_entry, 'side_effect', Blocked('closed')),
            not_registered=lambda: setattr(self.proof, 'side_effect', Blocked('daily_window_closed')),
            no_cycle=lambda: setattr(self.rt.writer._cycle, 'side_effect', Blocked('existing_daily_cycle_required')))
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.assertIs(self.confirm(), False)

    def test_notional_bound_is_inclusive(self):
        self.context['order_plan']['notional'] = '10'
        self.assertIs(self.confirm(), True)


class ManagedExit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE daily_probe_cycles(cycle TEXT PRIMARY KEY, body TEXT)')
            c.execute('INSERT INTO daily_probe_cycles VALUES(?,?)', ('C1', json.dumps(
                dict(cycle='C1', entry_id=ENTRY, exit_id=EXIT, status='HOLDING'))))
        self.rt = runtime(self.db)
        self.saved = []
        @contextmanager
        def locked():
            yield 'LOCKED'
        self.rt.controller.locked.side_effect = locked
        self.rt.controller.save_cycle.side_effect = lambda c, cycle: self.saved.append((c, dict(cycle)))
        self.trade = SimpleNamespace(enter_tag=ENTRY, amount=1.5)
        self.original = Mock(return_value='EXITED')
        self.rt.writer._dispatch_exit.return_value = dict(state='BOUND')

    def exit(self, **kw):
        return self.rt.managed_exit(self.original, 'BOT', self.trade, 'LIMIT', 'CHECK', **kw)

    def test_daily_trade_exit_goes_through_the_daily_exit_chain(self):
        self.assertIs(self.exit(), True)
        self.assertEqual(self.saved, [('LOCKED', dict(cycle='C1', entry_id=ENTRY, exit_id=EXIT,
                                                      status='EXIT_INTENT', exit_dispatched=True))])
        cycle, trade, amount, callback = self.rt.writer._dispatch_exit.call_args.args
        self.assertEqual((cycle['status'], trade, amount), ('EXIT_INTENT', self.trade, 1.5))
        self.original.assert_not_called()
        self.assertEqual(callback(), 'EXITED')
        self.original.assert_called_once_with('BOT', self.trade, 'LIMIT', 'CHECK')

    def test_returned_or_bound_exit_is_reported_as_done(self):
        for state, done in (('ORDER_RETURNED', True), ('BOUND', True), ('DISPATCHED', False),
                            ('NO_CREATE', False), (None, False)):
            with self.subTest(state=state):
                self.rt.writer._dispatch_exit.return_value = dict(state=state) if state else {}
                self.assertIs(self.exit(), done)

    def test_full_remaining_amount_only(self):
        self.assertIs(self.exit(sub_trade_amt=1.5), True)
        self.assertEqual(self.rt.writer._dispatch_exit.call_args.args[2], 1.5)
        for kw, amount in ((dict(sub_trade_amt=1.0), 1.5), (dict(), 0)):
            with self.subTest(kw=kw, amount=amount):
                self.rt.writer._dispatch_exit.reset_mock()
                self.trade.amount = amount
                with self.assertRaisesRegex(Blocked, '^daily_managed_exit_full_remaining_only$'):
                    self.exit(**kw)
                self.rt.writer._dispatch_exit.assert_not_called()
                self.trade.amount = 1.5

    def test_other_trades_and_daily_calls_use_the_original_exit(self):
        self.trade.enter_tag = 'ordinary'
        self.assertEqual(self.exit(sub_trade_amt=0.5), 'EXITED')
        self.original.assert_called_once_with('BOT', self.trade, 'LIMIT', 'CHECK', sub_trade_amt=0.5)
        self.trade.enter_tag = ENTRY
        token = self.rt.journal.context.set(EXIT)
        try:
            self.assertEqual(self.exit(), 'EXITED')
        finally:
            self.rt.journal.context.reset(token)
        self.assertEqual(self.saved, [])
        self.rt.writer._dispatch_exit.assert_not_called()


class Hooks(unittest.TestCase):
    def test_without_opt_in_nothing_is_installed(self):
        self.assertEqual(bridge.install_before_original_hooks(None, 'EX', 'BOT'),
                         dict(installed=False, reason='NO_DAILY_OPT_IN'))
        bot_class = type('Bot', (), dict(execute_trade_exit='ORIGINAL'))
        self.assertIsNone(bridge.install_after_original_hooks(None, bot_class, blocked_error=Refused))
        self.assertEqual(bot_class.execute_trade_exit, 'ORIGINAL')

    def test_before_hooks_associate_the_runtime_journal(self):
        rt = Mock()
        with patch.object(bridge, 'install_association', return_value='INSTALLED') as install:
            self.assertEqual(bridge.install_before_original_hooks(rt, 'EX', 'BOT'), 'INSTALLED')
        install.assert_called_once_with('EX', 'BOT', rt.journal, activate=True)

    def test_after_hook_routes_exits_and_converts_blocks(self):
        def original(bot, trade, limit, check, **kw):
            return 'ORIGINAL'
        bot_class = type('Bot', (), dict(execute_trade_exit=original))
        rt = Mock()
        rt.managed_exit.return_value = True
        bridge.install_after_original_hooks(rt, bot_class, blocked_error=Refused)
        self.assertEqual(bot_class.execute_trade_exit.__name__, 'original')
        bot = bot_class()
        self.assertIs(bot.execute_trade_exit('T', 'L', 'C', sub_trade_amt=1), True)
        rt.managed_exit.assert_called_once_with(original, bot, 'T', 'L', 'C', sub_trade_amt=1)
        rt.managed_exit.side_effect = Blocked('daily_managed_exit_full_remaining_only')
        with self.assertRaises(Refused) as caught:
            bot.execute_trade_exit('T', 'L', 'C')
        self.assertEqual(str(caught.exception), 'daily_managed_exit_full_remaining_only')
        self.assertIsNone(caught.exception.__cause__)
        rt.managed_exit.side_effect = RuntimeError('db')
        with self.assertRaises(RuntimeError):
            bot.execute_trade_exit('T', 'L', 'C')


class PrepareTestBridge(unittest.TestCase):
    CONFIG = dict(mode='TEST', capital_usdt='100')
    SCOPE = dict(environment='TEST', entry_mode='DAILY')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.input = Path(tmp.name).resolve() / 'input'
        self.input.mkdir()
        self.write('daily_config.json', self.CONFIG)
        self.binding = dict(daily_config_sha256=hashlib.sha256(encoded(self.CONFIG).encode()).hexdigest())
        self.made = patch.object(bridge, 'DailyNativeRuntime', return_value='RUNTIME')
        self.runtime = self.made.start()
        self.addCleanup(self.made.stop)

    def write(self, name, value):
        p = self.input / name
        p.write_text(json.dumps(value))
        os.chmod(p, 0o644)

    def prepare(self):
        return bridge.prepare_test_bridge(self.binding, 'GUARD', 'LOCK', input_root=self.input,
                                          control_root=Path('/ctl'), control_owner=os.getuid())

    def test_missing_opt_in_is_a_no_op(self):
        self.assertIsNone(bridge.prepare_test_bridge(dict(run_id='R1'), 'GUARD', 'LOCK',
                                                     input_root=Path('/nonexistent')))
        self.runtime.assert_not_called()

    def test_daily_input_must_match_the_binding_hash(self):
        self.assertEqual(self.prepare(), 'RUNTIME')
        self.runtime.assert_called_once_with(self.CONFIG, self.binding, 'GUARD', 'LOCK',
                                             command_path=Path('/ctl/daily_enable.json'),
                                             control_owner=os.getuid())
        self.write('daily_config.json', dict(self.CONFIG, capital_usdt='101'))
        with self.assertRaisesRegex(Blocked, '^daily_input_hash$'):
            self.prepare()

    def test_account_scope_input_must_equal_the_binding_and_its_hash(self):
        self.binding.update(account_gate_scope=self.SCOPE,
                            account_gate_config_sha256=hashlib.sha256(encoded(self.SCOPE).encode()).hexdigest())
        self.write('account_gate_config.json', self.SCOPE)
        self.assertEqual(self.prepare(), 'RUNTIME')
        cases = dict(
            other_file=lambda: self.write('account_gate_config.json', dict(self.SCOPE, entry_mode='STRATEGY')),
            other_hash=lambda: self.binding.update(account_gate_config_sha256='0' * 64),
            other_binding=lambda: self.binding.update(account_gate_scope=dict(self.SCOPE, environment='LIVE')))
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                self.binding.update(account_gate_scope=dict(self.SCOPE),
                                    account_gate_config_sha256=hashlib.sha256(encoded(self.SCOPE).encode()).hexdigest())
                self.write('account_gate_config.json', self.SCOPE)
                change()
                with self.assertRaisesRegex(Blocked, '^account_input_hash_or_scope$'):
                    self.prepare()
                self.runtime.assert_not_called()

    def test_inputs_must_be_protected_files(self):
        os.chmod(self.input / 'daily_config.json', 0o664)
        with self.assertRaisesRegex(Blocked, '^protected_control_file$'):
            self.prepare()


if __name__ == '__main__':
    unittest.main()
